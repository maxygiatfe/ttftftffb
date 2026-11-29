import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.environ["BOT_TOKEN"]
BOT_USERNAME = os.getenv("BOT_USERNAME", "LoggySavebot")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x}
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()

_db = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///loggysave.db")
if _db.startswith("postgres://"):
    _db = _db.replace("postgres://", "postgresql+asyncpg://", 1)
elif _db.startswith("postgresql://"):
    _db = _db.replace("postgresql://", "postgresql+asyncpg://", 1)
DATABASE_URL = _db

ASSETS = Path(__file__).resolve().parent.parent / "assets"
BANNER = "banner.png"   # баннер со скидкой: виден почти везде
GUIDE = "guide.png"     # инструкция подключения (4 шага)
