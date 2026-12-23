import os

class Settings:
    JWT_SECRET: str = os.getenv("JWT_SECRET", "twiggy-dev-secret-change-in-prod")
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./twiggy.db")

settings = Settings()