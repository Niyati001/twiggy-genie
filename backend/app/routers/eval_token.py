import uuid
import jwt
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_db
from app.models import User, DietEnum

router = APIRouter()


class EvalTokenRequest(BaseModel):
    diet: DietEnum
    allergens: list[str] = []
    city: str
    budget: int = 500


@router.post("/api/eval/token")
async def create_eval_token(body: EvalTokenRequest, db: AsyncSession = Depends(get_db)):
    user_id = str(uuid.uuid4())
    user = User(
        id=user_id,
        email=f"eval_{user_id[:8]}@twiggy.local",
        hashed_password="eval_no_password",
        city=body.city,
        diet=body.diet,
        allergens=[a.lower() for a in body.allergens],
        default_budget=body.budget,
        is_eval_user=True,
    )
    db.add(user)
    await db.commit()

    payload = {
        "sub": user.id,
        "diet": user.diet.value,
        "is_eval": True,
        "exp": datetime.now(timezone.utc) + timedelta(hours=6),
    }
    token = jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")
    return {"token": token}