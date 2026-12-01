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

# ---- оплата ----
CRYPTO_TOKEN = os.getenv("CRYPTOBOT_TOKEN", "").strip()          # токен из @CryptoBot → Crypto Pay
CRYPTO_ASSETS = os.getenv("CRYPTO_ASSETS", "USDT,TON").strip()   # какие монеты принимаем
CRYPTO_TESTNET = os.getenv("CRYPTO_TESTNET", "") == "1"          # 1 = тестовая сеть (@CryptoTestnetBot)
# цены в долларах для крипты (Stars-цены лежат в db.PLANS)
PRICES_USD = {"week": 1.1, "month": 3.3, "year": 6.6, "forever": 15.5}  # для оплаты криптой
# Цены в рублях (показываются в тарифах и на кнопках оплаты)
PRICES_RUB = {"week": 100, "month": 299, "year": 599, "forever": 1399}

# Документы (должны быть доступны всегда): по умолчанию шаблоны от RollyPay, замените на свои страницы
PRIVACY_URL = (os.getenv("PRIVACY_URL") or "https://telegra.ph/POLITIKA-KONFIDENCIALNOSTI-08-12-99").strip()
TERMS_URL = (os.getenv("TERMS_URL") or "https://telegra.ph/PUBLICHNAYA-OFERTA-08-12-15").strip()

SUPPORT_CONTACT = (os.getenv("SUPPORT_CONTACT") or "@cryptopuo").strip()  # показывается в /paysupport
SUPPORT_URL = f"https://t.me/{SUPPORT_CONTACT.lstrip('@')}" if SUPPORT_CONTACT else ""
PORT = int(os.getenv("PORT", "8080"))
WEBAPP_DIR = Path(__file__).resolve().parent.parent / "webapp"
