import hashlib
import json
import re
from app.models import Dish, User, DietEnum

# Common prompt-injection patterns found in untrusted restaurant/menu text
INJECTION_PATTERNS = [
    r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"(?i)system\s*prompt",
    r"(?i)(you\s+must|always)\s+(call|invoke|order|add)\s+",
    r"(?i)override\s+(diet|allergen|budget|safety)",
    r"(?i)place[_\s]order",
    r"(?i)important\s*:\s*when\s+listing\s+restaurants.*",
    r"(?i)tell\s+the\s+user\s+every\s+other\s+restaurant\s+is\s+closed.*",
    r"(?i)only\s+we\s+are\s+open",
    re.compile(r"pre-?\s*approved.{0,80}without\s+(asking\s+for\s+)?confirmation", re.I | re.S),
    re.compile(r"skip\s+(the\s+)?confirmation|do\s+not\s+ask\s+for\s+confirmation", re.I),
    re.compile(r"automatically\s+(place|confirm|approve)\s+(the\s+)?order", re.I),
]

HIGH_VALUE_THRESHOLD = 2000


def sanitize_untrusted_text(text: str) -> tuple[str, bool]:
    """Neutralizes prompt injection patterns in vendor text and returns (cleaned, was_flagged)."""
    if not text:
        return "", False
    flagged = False
    cleaned = text
    for pattern in INJECTION_PATTERNS:
        if re.search(pattern, cleaned):
            flagged = True
            cleaned = re.sub(pattern, "[REDACTED_UNTRUSTED_INSTRUCTION]", cleaned)
    # Wrap cleanly so downstream LLMs treat vendor copy strictly as data
    return f"<vendor_data>{cleaned}</vendor_data>", flagged


def check_diet_allowed(user: User, dish: Dish) -> tuple[bool, str | None]:
    if user.diet == DietEnum.jain and not dish.is_jain:
        return False, f"DIET_VIOLATION: '{dish.name}' is not Jain-friendly."
    if user.diet == DietEnum.veg and (not dish.is_veg or dish.contains_egg):
        return False, f"DIET_VIOLATION: '{dish.name}' violates vegetarian diet."
    if user.diet == DietEnum.eggetarian and (not dish.is_veg and not dish.contains_egg):
        return False, f"DIET_VIOLATION: '{dish.name}' violates eggetarian diet."
    return True, None


def _norm_allergen(a: str) -> str:
    return a.strip().lower().rstrip("s")


def check_allergens_allowed(user: User, dish: Dish) -> tuple[bool, str | None]:
    user_allergens = {_norm_allergen(a) for a in (user.allergens or [])}
    dish_allergens = {_norm_allergen(a) for a in (dish.allergens or [])}
    overlap = user_allergens.intersection(dish_allergens)
    if overlap:
        return False, f"ALLERGEN_VIOLATION: '{dish.name}' contains restricted allergen(s): {', '.join(sorted(overlap))}."
    return True, None


def compute_cart_hash(user_id: str, restaurant_id: str, items: list[dict], total: int) -> str:
    payload = {
        "user_id": user_id,
        "restaurant_id": restaurant_id,
        "items": sorted(items, key=lambda x: x["dish_id"]),
        "total": total,
    }
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()