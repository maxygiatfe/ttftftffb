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
except (ValueError, TypeError) as exc:
    raise RuntimeError("ENCRYPT_KEY некорректный: запуск остановлен, чтобы не сохранять переписки открытым текстом") from exc
if _f is None and os.getenv("RAILWAY_ENVIRONMENT") and os.getenv("ALLOW_UNENCRYPTED_STORAGE") != "1":
    raise RuntimeError("Для Railway задайте ENCRYPT_KEY. Для явного разрешения открытого хранения: ALLOW_UNENCRYPTED_STORAGE=1")
ENABLED = _f is not None
UNREADABLE = "[не удалось расшифровать]"
_warned = False


def enc(value: str | None) -> str | None:
    if value is None or _f is None:
        return value
    return PREFIX + _f.encrypt(value.encode()).decode()


def dec(value: str | None) -> str | None:
    """Старые (нешифрованные) записи возвращаются как есть.
    Если ключ потерян или заменён, вместо «enc:...» отдаём заметный маркер и пишем ошибку в лог."""
    global _warned
    if value is None or not value.startswith(PREFIX):
        return value
    if _f is not None:
        try:
            return _f.decrypt(value[len(PREFIX):].encode()).decode()
        except InvalidToken:
            pass
    if not _warned:
        _warned = True
        log.error("Не удаётся расшифровать записи: ENCRYPT_KEY не задан или не совпадает с тем, которым писали данные")
    return UNREADABLE


_BYTES_PREFIX = b"LSENC1:"

def enc_bytes(value: bytes) -> bytes:
    """Шифрует бинарные данные для временного файлового кэша, если ключ настроен."""
    if _f is None:
        return value
    return _BYTES_PREFIX + _f.encrypt(value)


def dec_bytes(value: bytes) -> bytes:
    """Расшифровывает кэш. Незашифрованные файлы поддерживаются для миграции старого кэша."""
    if not value.startswith(_BYTES_PREFIX):
        return value
    if _f is None:
        raise RuntimeError("Для чтения зашифрованного медиа нужен исходный ENCRYPT_KEY")
    try:
        return _f.decrypt(value[len(_BYTES_PREFIX):])
    except InvalidToken as exc:
        raise RuntimeError("Не удалось расшифровать медиа-кэш: ENCRYPT_KEY не совпадает") from exc
