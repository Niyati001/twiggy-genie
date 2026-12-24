import os

class Settings:
    JWT_SECRET = os.getenv("JWT_SECRET")
    if not JWT_SECRET:
        raise RuntimeError("JWT_SECRET environment variable must be set")
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./twiggy.db")

settings = Settings()
JWT_SECRET = settings.JWT_SECRET