import os
from pathlib import Path
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

raw_url = os.getenv("DATABASE_URL")
if raw_url:
    # Neon gives postgresql://..., SQLAlchemy async needs postgresql+asyncpg://
    if raw_url.startswith("postgresql://"):
        raw_url = raw_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    elif raw_url.startswith("postgres://"):
        raw_url = raw_url.replace("postgres://", "postgresql+asyncpg://", 1)
    # asyncpg uses ?ssl=require instead of ?sslmode=require
    raw_url = raw_url.replace("sslmode=require", "ssl=require")
    DATABASE_URL = raw_url
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
    DB_PATH = Path("/tmp/twiggy.db") if os.getenv("VERCEL") else BASE_DIR / "twiggy.db"
    DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH}"

engine = create_async_engine(DATABASE_URL, echo=False, pool_pre_ping=True)
async_session_maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)