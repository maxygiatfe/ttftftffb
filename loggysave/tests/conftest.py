"""Тесты не используют секреты и production-базу из окружения или .env."""
import os

os.environ.update({
    "BOT_TOKEN": "123456:TEST",
    "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
    "ENCRYPT_KEY": "",
    "ALLOW_UNENCRYPTED_STORAGE": "1",
    "CRYPTOBOT_TOKEN": "",
    "ROLLYPAY_API_KEY": "",
    "ROLLYPAY_SIGNING_SECRET": "",
    "ROLLYPAY_TEST": "0",
    "ANTHROPIC_API_KEY": "",
    "TRIAL_DAYS": "3",
    "REF_BONUS_DAYS": "7",
    "ADMIN_IDS": "",
})
