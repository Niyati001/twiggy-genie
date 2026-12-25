import asyncio
import json
from pathlib import Path
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db import async_session_maker, engine
from app.models import Base, Restaurant, Dish

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


async def seed():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    restaurants_data = json.loads((DATA_DIR / "restaurants.json").read_text(encoding="utf-8"))
    dishes_data = json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8"))

    async with async_session_maker() as db:  # type: AsyncSession
        # one query per table, then batched inserts (merge() was one round trip per row)
        have_r = set((await db.scalars(select(Restaurant.id))).all())
        have_d = set((await db.scalars(select(Dish.id))).all())
        for r in restaurants_data:
            obj = Restaurant(
                id=r["id"],
                name=r["name"],
                city=r["city"],
                cuisine=r["cuisine"],
                description=r.get("description", ""),
                lat=r.get("lat", 0.0),
                lng=r.get("lng", 0.0),
                rating=float(r.get("rating", 4.0)),
                open_hours=r.get("open_hours", "10:00-23:00"),
                is_open=bool(r.get("is_open", True)),
                price_band=int(r.get("price_band", 2)),
            )
            if obj.id not in have_r:
                db.add(obj)

        await db.flush()  # restaurants first (foreign key)

        for d in dishes_data:
            veg_type = str(d.get("veg_type", "veg")).lower()
            obj = Dish(
                id=d["id"],
                restaurant_id=d["restaurant_id"],
                name=d["name"],
                veg_type=veg_type,
                is_veg=(veg_type == "veg"),
                contains_egg=(veg_type in ("egg", "eggetarian")),
                is_jain=bool(d.get("jain_friendly", False)),
                spice_level=int(d.get("spice_level", 2)),
                allergens=[a.strip().lower() for a in d.get("allergens", [])],
                price=int(d["price"]),
                prep_mins=int(d.get("prep_minutes", 15)),
                rating=float(d.get("rating", 4.0)),
            )
            if obj.id not in have_d:
                db.add(obj)

        await db.commit()
    print(f"Seeded {len(restaurants_data)} restaurants and {len(dishes_data)} dishes.")


if __name__ == "__main__":
    asyncio.run(seed())