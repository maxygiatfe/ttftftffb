import os
import tempfile
from datetime import timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.environ["BOT_TOKEN"]
BACKUP_BOT_USERNAME = os.getenv("BOT_USERNAME", "LoggySavebot").strip().lstrip("@") or "LoggySavebot"
BOT_USERNAME = os.getenv("PUBLIC_BOT_USERNAME", "foxysaveapp").strip().lstrip("@") or BACKUP_BOT_USERNAME
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x}
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()

_db = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///loggysave.db")
if _db.startswith("postgres://"):
    _db = _db.replace("postgres://", "postgresql+asyncpg://", 1)
elif _db.startswith("postgresql://"):
    _db = _db.replace("postgresql://", "postgresql+asyncpg://", 1)
DATABASE_URL = _db

ASSETS = Path(__file__).resolve().parent.parent / "assets"
BANNER = "banner.jpg"
PAY_BANNER = "pay.jpg"
GUIDE = "guide.jpg"
FRIENDS_BANNER = "friends.jpg"
PROFILE_BANNER = "profile.jpg"
SUPPORT_BANNER = "support.jpg"

# ---- оплата ----
CRYPTO_TOKEN = os.getenv("CRYPTOBOT_TOKEN", "").strip()          # токен из @CryptoBot → Crypto Pay
CRYPTO_ASSETS = os.getenv("CRYPTO_ASSETS", "USDT,TON").strip()   # какие монеты принимаем
CRYPTO_TESTNET = os.getenv("CRYPTO_TESTNET", "") == "1"          # 1 = тестовая сеть (@CryptoTestnetBot)
# цены в долларах для крипты (Stars-цены лежат в db.PLANS)
PRICES_USD = {"week": 1.1, "month": 3.3, "year": 6.6, "forever": 15.5}  # для оплаты криптой
# Цены в рублях (показываются в тарифах и на кнопках оплаты)
PRICES_RUB = {"week": 100, "month": 299, "year": 599, "forever": 1399}

# Документы (должны быть доступны всегда). Задайте свои страницы: чужие шаблоны по умолчанию не подставляются.
# Если ссылки не заданы, кнопки скрываются, а /privacy и /terms показывают встроенный текст.
PRIVACY_URL = os.getenv("PRIVACY_URL", "").strip()
TERMS_URL = os.getenv("TERMS_URL", "").strip()

SUPPORT_CONTACT = os.getenv("SUPPORT_CONTACT", "").strip()  # показывается в /paysupport, например @myname
SUPPORT_URL = f"https://t.me/{SUPPORT_CONTACT.lstrip('@')}" if SUPPORT_CONTACT else ""
PORT = int(os.getenv("PORT", "8080"))
WEBAPP_DIR = Path(__file__).resolve().parent.parent / "webapp"

# ---- часовой пояс для команд «.нг» и «.итог» ----
try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo(os.getenv("TZ_NAME", "Europe/Moscow"))
except Exception:  # нет базы часовых поясов: фиксированное UTC+3
    TZ = timezone(timedelta(hours=3))

# ---- хранение данных ----
# Сколько дней хранить сохранённые переписки (0 = бессрочно). «Мои важные» не удаляются.
RETENTION_DAYS_FREE = int(os.getenv("RETENTION_DAYS_FREE", "90"))
RETENTION_DAYS_PREMIUM = int(os.getenv("RETENTION_DAYS_PREMIUM", "0"))

# ---- кэш медиа мини-аппа ----
MEDIA_CACHE = Path(tempfile.gettempdir()) / "loggysave_media"
MEDIA_CACHE_MAX_MB = int(os.getenv("MEDIA_CACHE_MAX_MB", "500"))
MEDIA_CACHE_TTL_HOURS = int(os.getenv("MEDIA_CACHE_TTL_HOURS", "24"))

# ---- мониторинг (необязательно) ----
SENTRY_DSN = os.getenv("SENTRY_DSN", "").strip()

# ---- пробный период и рефералка ----
TRIAL_DAYS = int(os.getenv("TRIAL_DAYS", "3"))               # 0 = пробный период выключен
REF_BONUS_DAYS = int(os.getenv("REF_BONUS_DAYS", "7"))       # дней Premium пригласившему, когда приглашённый впервые оплатит; 0 = выключено

# ---- RollyPay (рубли: СБП, карты, крипта) ----
ROLLYPAY_API_KEY = os.getenv("ROLLYPAY_API_KEY", "").strip()                 # rpk_live_... из кабинета кассы
ROLLYPAY_SIGNING_SECRET = os.getenv("ROLLYPAY_SIGNING_SECRET", "").strip()   # секрет подписи вебхуков
ROLLYPAY_BASE_URL = os.getenv("ROLLYPAY_BASE_URL", "https://rollypay.io/api/v1").rstrip("/")
ROLLYPAY_TERMINAL_ID = os.getenv("ROLLYPAY_TERMINAL_ID", "").strip()         # необязательно: с API-ключом касса подставляется сама
ROLLYPAY_TEST = os.getenv("ROLLYPAY_TEST", "") == "1"                        # 1 = песочница: платежи без реальных денег
ROLLYPAY_ENABLED = bool(ROLLYPAY_API_KEY)
# Какие способы RollyPay показывать кнопками: sbp, card, crypto. По умолчанию только СБП:
# карты и крипта должны быть подключены к кассе. Если подключите, добавьте, например, ROLLYPAY_METHODS=sbp,card
ROLLYPAY_METHODS = [m for m in (x.strip() for x in os.getenv("ROLLYPAY_METHODS", "sbp").split(",")) if m in ("sbp", "card", "crypto")] or ["sbp"]

# ---- ИИ-автоответчик (Claude через Anthropic API) ----
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
AI_MODEL = os.getenv("AI_MODEL", "claude-haiku-5-5").strip()          # быстрая и недорогая модель
AI_ENABLED = False  # автоответчик и ИИ-ответы сняты с эксплуатации
AI_REPLY_PREFIX = os.getenv("AI_REPLY_PREFIX", "🤖 ")                 # метка, что отвечает ИИ (пусто = без метки)
AI_MAX_PER_HOUR = int(os.getenv("AI_MAX_PER_HOUR", "6"))              # ответов ИИ в один чат за час
AI_MAX_PER_DAY = int(os.getenv("AI_MAX_PER_DAY", "150"))              # ответов ИИ у одного владельца за сутки
AI_BUSY_MINUTES = int(os.getenv("AI_BUSY_MINUTES", "10"))             # если вы сами писали в чат недавно, ИИ молчит
