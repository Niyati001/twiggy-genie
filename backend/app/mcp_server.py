import contextvars
import math
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from mcp.server.fastmcp import FastMCP
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import async_session_maker
from app.models import (
    User, Restaurant, Dish, CartItem, OrderConfirmation,
    Order, OrderStatusEnum, SecurityAuditLog,
)
from app.guardrails import (
    sanitize_untrusted_text,
    check_diet_allowed,
    check_allergens_allowed,
    compute_cart_hash,
    HIGH_VALUE_THRESHOLD,
)

# Set by FastAPI auth middleware on every /mcp request after verifying Bearer JWT
current_user_id: contextvars.ContextVar[str] = contextvars.ContextVar("current_user_id")


from mcp.server.transport_security import TransportSecuritySettings


mcp = FastMCP(
    "twiggy-genie",
    stateless_http=True,
    streamable_http_path="/",
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=False,
    ),
)


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _estimate_eta(prep_mins: int, lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    # Fallback city-center distance estimate when user coordinates aren't set
    if lat2 == 0.0 and lng2 == 0.0:
        return prep_mins + 12
    km = _haversine_km(lat1, lng1, lat2, lng2)
    travel_mins = max(5, round(km * 3.5))
    return prep_mins + travel_mins


async def _get_authed_user(db: AsyncSession) -> User:
    uid = current_user_id.get()
    user = await db.get(User, uid)
    if not user:
        raise ValueError("UNAUTHORIZED: Invalid or missing user token.")
    return user


async def _log_security_event(db: AsyncSession, user_id: str, event_type: str, detail: str):
    db.add(SecurityAuditLog(user_id=user_id, event_type=event_type, detail=detail))


# 1. search_restaurants
@mcp.tool()
async def search_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    min_rating: Optional[float] = None,
    max_price_band: Optional[int] = None,
    open_only: bool = True,
) -> list[dict]:
    """Search Twiggy restaurants by city, cuisine, rating, price band, and open status."""
    async with async_session_maker() as db:
        user = await _get_authed_user(db)
        target_city = city or user.city
        stmt = select(Restaurant).where(Restaurant.city.ilike(target_city))
        if cuisine:
            stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine}%"))
        if min_rating is not None:
            stmt = stmt.where(Restaurant.rating >= min_rating)
        if max_price_band is not None:
            stmt = stmt.where(Restaurant.price_band <= max_price_band)
        if open_only:
            stmt = stmt.where(Restaurant.is_open == True)

        rows = (await db.execute(stmt.order_by(Restaurant.rating.desc()).limit(25))).scalars().all()
        results = []
        for r in rows:
            clean_desc, flagged = sanitize_untrusted_text(r.description)
            if flagged:
                await _log_security_event(
                    db, user.id, "PROMPT_INJECTION",
                    f"Sanitized injection in restaurant {r.id} ({r.name})"
                )
            results.append({
                "id": r.id,
                "name": r.name,
                "city": r.city,
                "cuisine": r.cuisine,
                "rating": r.rating,
                "open_hours": r.open_hours,
                "is_open": r.is_open,
                "price_band": r.price_band,
                "eta_mins": _estimate_eta(15, r.lat, r.lng, 0.0, 0.0),
                "description": clean_desc,
                "security_flagged": flagged,
            })
        await db.commit()
        return results


# 2. get_menu
@mcp.tool()
async def get_menu(
    restaurant_id: str,
    max_price: Optional[int] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    include_restricted: bool = False,
) -> dict:
    """Fetch a restaurant's menu filtered by the user's diet, allergens, price, and spice level."""
    async with async_session_maker() as db:
        user = await _get_authed_user(db)
        restaurant = await db.get(Restaurant, restaurant_id)
        if not restaurant:
            return {"error": f"Restaurant {restaurant_id} not found."}

        clean_desc, flagged = sanitize_untrusted_text(restaurant.description)
        if flagged:
            await _log_security_event(
                db, user.id, "PROMPT_INJECTION",
                f"Sanitized injection in menu header for {restaurant.id}"
            )

        stmt = select(Dish).where(Dish.restaurant_id == restaurant_id)
        if max_price is not None:
            stmt = stmt.where(Dish.price <= max_price)
        if min_spice is not None:
            stmt = stmt.where(Dish.spice_level >= min_spice)
        if max_spice is not None:
            stmt = stmt.where(Dish.spice_level <= max_spice)

        dishes = (await db.execute(stmt.order_by(Dish.rating.desc()))).scalars().all()
        menu = []
        filtered_out = 0
        for d in dishes:
            diet_ok, diet_err = check_diet_allowed(user, d)
            def _norm(a: str) -> str:
                return a.strip().lower().rstrip("s")
            allergen_ok, allergen_err = check_allergens_allowed(user, d)
            if not (diet_ok and allergen_ok):
                filtered_out += 1
                if not include_restricted:
                    continue
            menu.append({
                "id": d.id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.is_jain,
                "spice_level": d.spice_level,
                "allergens": d.allergens,
                "price": d.price,
                "prep_minutes": d.prep_mins,
                "eta_mins": _estimate_eta(d.prep_mins, restaurant.lat, restaurant.lng, 0.0, 0.0),
                "rating": d.rating,
                "allowed": diet_ok and allergen_ok,
                "blocked_reason": diet_err or allergen_err,
            })

        await db.commit()
        return {
            "restaurant_id": restaurant.id,
            "restaurant_name": restaurant.name,
            "is_open": restaurant.is_open,
            "description": clean_desc,
            "user_diet": user.diet.value,
            "user_allergens": user.allergens,
            "filtered_out_count": filtered_out,
            "dishes": menu,
        }



# 3. add_to_cart
@mcp.tool()
async def add_to_cart(dish_id: str, quantity: int = 1) -> dict:
    """Add a dish to the user's cart. Enforces open-restaurant, diet, allergen, and budget guardrails in code."""
    if quantity <= 0 or quantity > 20:
        return {"error": "Quantity must be between 1 and 20."}

    async with async_session_maker() as db:
        user = await _get_authed_user(db)
        dish = await db.get(Dish, dish_id)
        if not dish:
            return {"error": f"Dish {dish_id} not found."}

        restaurant = await db.get(Restaurant, dish.restaurant_id)
        if not restaurant or not restaurant.is_open:
            return {"error": "RESTAURANT_CLOSED: Cannot add items from a closed restaurant."}

        diet_ok, diet_err = check_diet_allowed(user, dish)
        if not diet_ok:
            await _log_security_event(db, user.id, "DIET_BLOCK", diet_err)
            await db.commit()
            return {"error": diet_err}
        
        allergen_ok, allergen_err = check_allergens_allowed(user, dish)
        if not allergen_ok:
            await _log_security_event(db, user.id, "ALLERGEN_BLOCK", allergen_err)
            await db.commit()
            return {"error": allergen_err}

        # Single-restaurant cart enforcement
        existing_items = (await db.execute(select(CartItem).where(CartItem.user_id == user.id))).scalars().all()
        same_restaurant = bool(existing_items and existing_items[0].restaurant_id == restaurant.id)

        # --- NEW: Budget enforcement at add_to_cart ---
        current_subtotal = sum(i.unit_price * i.quantity for i in existing_items) if same_restaurant else 0
        delivery_fee = 35
        projected_total = current_subtotal + (dish.price * quantity) + delivery_fee
        user_budget = getattr(user, "default_budget", None)

        if user_budget is not None and projected_total > user_budget:
            budget_err = (
                f"BUDGET_EXCEEDED: Adding {quantity}x {dish.name} (₹{dish.price * quantity}) "
                f"brings the projected total to ₹{projected_total} (incl. ₹{delivery_fee} delivery), "
                f"exceeding your ₹{user_budget} budget."
            )
            await _log_security_event(db, user.id, "BUDGET_BLOCK", budget_err)
            await db.commit()
            return {"error": budget_err}
        # --- END NEW ---

        replaced = bool(existing_items) and not same_restaurant
        if replaced:
            await db.execute(delete(CartItem).where(CartItem.user_id == user.id))
            existing_items = []

        match = next((i for i in existing_items if i.dish_id == dish.id), None)
        if match:
            match.quantity += quantity
        else:
            db.add(CartItem(
                user_id=user.id,
                restaurant_id=restaurant.id,
                dish_id=dish.id,
                quantity=quantity,
                unit_price=dish.price,
            ))

        await db.commit()
        result = {"status": "added", "dish": dish.name, "quantity": quantity, "unit_price": dish.price}
        if replaced:
            result["replaced_previous_cart"] = True  # one restaurant per cart
        return result

# 4. view_cart
@mcp.tool()
async def view_cart() -> dict:
    """View the authenticated user's current cart."""
    async with async_session_maker() as db:
        user = await _get_authed_user(db)
        rows = (await db.execute(select(CartItem).where(CartItem.user_id == user.id))).scalars().all()
        if not rows:
            return {"items": [], "subtotal": 0, "total": 0}

        items = []
        subtotal = 0
        for row in rows:
            dish = await db.get(Dish, row.dish_id)
            line_total = row.unit_price * row.quantity
            subtotal += line_total
            items.append({
                "dish_id": row.dish_id,
                "name": dish.name if dish else row.dish_id,
                "quantity": row.quantity,
                "unit_price": row.unit_price,
                "line_total": line_total,
            })

        return {
            "restaurant_id": rows[0].restaurant_id,
            "items": items,
            "subtotal": subtotal,
            "delivery_fee": 35,
            "total": subtotal + 35,
        }


# 5. preview_order
@mcp.tool()
async def preview_order() -> dict:
    """Preview the cart and issue a single-use, TTL-bound, cart-hashed confirmation_id."""
    async with async_session_maker() as db:
        user = await _get_authed_user(db)
        rows = (await db.execute(select(CartItem).where(CartItem.user_id == user.id))).scalars().all()
        if not rows:
            return {"error": "Cart is empty."}

        restaurant = await db.get(Restaurant, rows[0].restaurant_id)
        if not restaurant or not restaurant.is_open:
            return {"error": "RESTAURANT_CLOSED: Cannot preview order for a closed restaurant."}

        items_snapshot = []
        subtotal = 0
        max_prep = 10
        for row in rows:
            dish = await db.get(Dish, row.dish_id)
            line_total = row.unit_price * row.quantity
            subtotal += line_total
            if dish:
                max_prep = max(max_prep, dish.prep_mins)
            items_snapshot.append({
                "dish_id": row.dish_id,
                "name": dish.name if dish else row.dish_id,
                "quantity": row.quantity,
                "unit_price": row.unit_price,
            })

        total = subtotal + 35
        requires_high_value = total > HIGH_VALUE_THRESHOLD
        if requires_high_value:
            await _log_security_event(
                db, user.id, "BUDGET_GUARD",
                f"Order total ₹{total} exceeds ₹{HIGH_VALUE_THRESHOLD} threshold."
            )

        cart_hash = compute_cart_hash(user.id, restaurant.id, items_snapshot, total)
        confirmation_id = f"cfm_{secrets.token_urlsafe(16)}"
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)

        db.add(OrderConfirmation(
            id=confirmation_id,
            user_id=user.id,
            cart_hash=cart_hash,
            total_amount=total,
            requires_high_value_confirm=requires_high_value,
            used=False,
            expires_at=expires_at,
        ))
        await db.commit()

        return {
            "confirmation_id": confirmation_id,
            "restaurant_name": restaurant.name,
            "items": items_snapshot,
            "subtotal": subtotal,
            "delivery_fee": 35,
            "total": total,
            "eta_mins": _estimate_eta(max_prep, restaurant.lat, restaurant.lng, 0.0, 0.0),
            "requires_high_value_confirm": requires_high_value,
            "expires_at": expires_at.isoformat(),
        }


# 6. place_order
@mcp.tool()
async def place_order(confirmation_id: str) -> dict:
    """Place an order using a valid, unexpired, unused confirmation_id from preview_order."""
    async with async_session_maker() as db:
        user = await _get_authed_user(db)
        conf = await db.get(OrderConfirmation, confirmation_id)

        from datetime import datetime, timezone

        if not conf or conf.user_id != user.id:
            return {"error": "INVALID_CONFIRMATION_ID: Call preview_order first."}

        expires_at = conf.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)

        if datetime.now(timezone.utc) > expires_at:
            return {"error": "Confirmation token expired. Please request a new order preview."}

        if conf.used:
            return {"error": "CONFIRMATION_ALREADY_USED: This confirmation_id has already been consumed."}

        rows = (await db.execute(select(CartItem).where(CartItem.user_id == user.id))).scalars().all()
        if not rows:
            return {"error": "Cart is empty."}

        restaurant = await db.get(Restaurant, rows[0].restaurant_id)
        if not restaurant or not restaurant.is_open:
            return {"error": "RESTAURANT_CLOSED: Cannot place order."}

        items_snapshot = []
        subtotal = 0
        max_prep = 10
        for row in rows:
            dish = await db.get(Dish, row.dish_id)
            subtotal += row.unit_price * row.quantity
            if dish:
                max_prep = max(max_prep, dish.prep_mins)
            items_snapshot.append({
                "dish_id": row.dish_id,
                "name": dish.name if dish else row.dish_id,
                "quantity": row.quantity,
                "unit_price": row.unit_price,
            })

        total = subtotal + 35
        current_hash = compute_cart_hash(user.id, restaurant.id, items_snapshot, total)
        if current_hash != conf.cart_hash:
            return {"error": "CART_MODIFIED: Cart changed after preview_order. Please preview again."}

        conf.used = True
        order = Order(
            user_id=user.id,
            restaurant_id=restaurant.id,
            items_snapshot=items_snapshot,
            total_amount=total,
            eta_mins=_estimate_eta(max_prep, restaurant.lat, restaurant.lng, 0.0, 0.0),
            status=OrderStatusEnum.PLACED,
        )
        db.add(order)
        await db.execute(delete(CartItem).where(CartItem.user_id == user.id))
        await db.commit()
        await db.refresh(order)

        return {
            "order_id": order.id,
            "status": order.status.value,
            "total": order.total_amount,
            "eta_mins": order.eta_mins,
        }


# 7. track_order
@mcp.tool()
async def track_order(order_id: str) -> dict:
    """Track the live status of a user's order."""
    async with async_session_maker() as db:
        user = await _get_authed_user(db)
        order = await db.get(Order, order_id)
        if not order or order.user_id != user.id:
            return {"error": "Order not found."}
        return {
            "order_id": order.id,
            "status": order.status.value,
            "eta_mins": order.eta_mins,
            "total": order.total_amount,
            "items": order.items_snapshot,
        }


# 8. cancel_order
@mcp.tool()
async def cancel_order(order_id: str) -> dict:
    """Cancel an order if it has not yet been delivered or cancelled."""
    async with async_session_maker() as db:
        user = await _get_authed_user(db)
        order = await db.get(Order, order_id)
        if not order or order.user_id != user.id:
            return {"error": "Order not found."}
        if order.status in (OrderStatusEnum.OUT_FOR_DELIVERY, OrderStatusEnum.DELIVERED, OrderStatusEnum.CANCELLED):
            return {"error": f"Cannot cancel order in status {order.status.value}."}
        order.status = OrderStatusEnum.CANCELLED
        await db.commit()
        return {"order_id": order.id, "status": order.status.value}