"""Шифрование текстов сообщений в базе (Fernet). Без ENCRYPT_KEY всё хранится как раньше."""
import logging
import os

from cryptography.fernet import Fernet, InvalidToken

from . import config  # noqa: F401  (загружает .env)

log = logging.getLogger(__name__)
PREFIX = "enc:"
_key = os.getenv("ENCRYPT_KEY", "").strip()
try:
    _f = Fernet(_key.encode()) if _key else None
except Exception:  # неверный ключ: лучше работать без шифрования, чем упасть при старте
    log.error("ENCRYPT_KEY некорректный: шифрование отключено")
    _f = None
ENABLED = _f is not None


def enc(value: str | None) -> str | None:
    if value is None or _f is None:
        return value
    return PREFIX + _f.encrypt(value.encode()).decode()


def dec(value: str | None) -> str | None:
    """Старые (нешифрованные) записи возвращаются как есть."""
    if value is None or _f is None or not value.startswith(PREFIX):
        return value
    try:
        return _f.decrypt(value[len(PREFIX):].encode()).decode()
    except InvalidToken:
        return value
