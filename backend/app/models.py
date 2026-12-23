import uuid
from datetime import datetime, timezone
from enum import Enum as PyEnum
from sqlalchemy import (
    String, Integer, Float, Boolean, DateTime, ForeignKey, JSON, Text, Enum
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class DietEnum(str, PyEnum):
    veg = "veg"
    jain = "jain"
    eggetarian = "eggetarian"
    nonveg = "nonveg"


class OrderStatusEnum(str, PyEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String, unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String)
    city: Mapped[str] = mapped_column(String, index=True)
    address: Mapped[str] = mapped_column(String, default="Default Address")
    diet: Mapped[DietEnum] = mapped_column(Enum(DietEnum), default=DietEnum.veg)
    allergens: Mapped[list[str]] = mapped_column(JSON, default=list)
    default_budget: Mapped[int] = mapped_column(Integer, default=500)
    is_eval_user: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, index=True)
    city: Mapped[str] = mapped_column(String, index=True)
    cuisine: Mapped[str] = mapped_column(String, index=True)
    rating: Mapped[float] = mapped_column(Float, default=4.0)
    open_hours: Mapped[str] = mapped_column(String, default="10:00-23:00")
    is_open: Mapped[bool] = mapped_column(Boolean, default=True)
    price_band: Mapped[int] = mapped_column(Integer, default=2)
    description: Mapped[str] = mapped_column(Text, default="")
    lat: Mapped[float] = mapped_column(Float, default=0.0)
    lng: Mapped[float] = mapped_column(Float, default=0.0)
    avg_prep_mins: Mapped[int] = mapped_column(Integer, default=20)
    dishes: Mapped[list["Dish"]] = relationship(back_populates="restaurant")


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(String, index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    veg_type: Mapped[str] = mapped_column(String, default="veg")
    price: Mapped[int] = mapped_column(Integer)  # in INR
    is_veg: Mapped[bool] = mapped_column(Boolean, default=True)
    is_jain: Mapped[bool] = mapped_column(Boolean, default=False)
    contains_egg: Mapped[bool] = mapped_column(Boolean, default=False)
    spice_level: Mapped[int] = mapped_column(Integer, default=2)
    allergens: Mapped[list[str]] = mapped_column(JSON, default=list)
    prep_mins: Mapped[int] = mapped_column(Integer, default=15)
    rating: Mapped[float] = mapped_column(Float, default=4.0)
    restaurant: Mapped["Restaurant"] = relationship(back_populates="dishes")


class CartItem(Base):
    __tablename__ = "cart_items"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price: Mapped[int] = mapped_column(Integer)


class OrderConfirmation(Base):
    """Single-use, TTL-bound, cart-hashed confirmation token."""
    __tablename__ = "order_confirmations"
    id: Mapped[str] = mapped_column(String, primary_key=True)  # opaque confirmation_id
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    cart_hash: Mapped[str] = mapped_column(String)
    total_amount: Mapped[int] = mapped_column(Integer)
    requires_high_value_confirm: Mapped[bool] = mapped_column(Boolean, default=False)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    items_snapshot: Mapped[list[dict]] = mapped_column(JSON)
    total_amount: Mapped[int] = mapped_column(Integer)
    eta_mins: Mapped[int] = mapped_column(Integer)
    status: Mapped[OrderStatusEnum] = mapped_column(Enum(OrderStatusEnum), default=OrderStatusEnum.PLACED)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SecurityAuditLog(Base):
    """Logs blocked diet/allergen attempts and sanitized prompt injections."""
    __tablename__ = "security_audit_logs"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String)  # PROMPT_INJECTION | ALLERGEN_BLOCK | DIET_BLOCK | BUDGET_GUARD
    detail: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)