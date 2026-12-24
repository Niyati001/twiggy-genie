# In backend/app/db.py
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
DB_PATH = Path("/tmp/twiggy.db") if os.getenv("VERCEL") else BASE_DIR / "twiggy.db"
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH}"