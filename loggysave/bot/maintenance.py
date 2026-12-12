"""Фоновые задачи: надзор за циклами с оповещением админов, срок хранения данных, очистка кэша медиа."""
import asyncio
import logging
import time
from datetime import datetime, timedelta

from aiogram import Bot
from sqlalchemy import delete, func, or_, select

from .config import (ADMIN_IDS, MEDIA_CACHE, MEDIA_CACHE_MAX_MB, MEDIA_CACHE_TTL_HOURS, RETENTION_DAYS_FREE,
                     RETENTION_DAYS_PREMIUM)
from .db import AiLog, Bookmark, MessageVersion, SavedMessage, Session, User, now
from .emoji import premium_service_text

log = logging.getLogger(__name__)
_last_alert: dict[str, float] = {}


async def alert_admins(bot: Bot, key: str, text: str, cooldown: int = 3600) -> None:
    """Сообщение админам, но не чаще раза в `cooldown` секунд для одного ключа."""
    t = time.monotonic()
    if t - _last_alert.get(key, -cooldown - 1) < cooldown:
        return
    _last_alert[key] = t
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, premium_service_text(text))
        except Exception:
            pass


async def supervised(bot: Bot, name: str, step, interval: float, alert_after: int = 5) -> None:
    """Вызывает step() каждые interval секунд. Ошибки не убивают цикл; после alert_after подряд идущих сбоев пишем админам."""
    fails = 0
    while True:
        try:
            await step()
            fails = 0
        except asyncio.CancelledError:
            raise
        except Exception as e:
            fails += 1
            log.exception("сбой фоновой задачи %s (подряд: %s)", name, fails)
            if fails >= alert_after:
                await alert_admins(bot, f"task:{name}", f"⚠️ Фоновая задача «{name}» не работает: {fails} сбоев подряд.\n{type(e).__name__}: {e}"[:500])
        await asyncio.sleep(interval)


# ───────────── кэш медиа ─────────────

def purge_cached(ids: set[int]) -> int:
    """Удаляет из кэша файлы указанных сообщений (например, при /delete_my_data)."""
    if not ids or not MEDIA_CACHE.exists():
        return 0
    n = 0
    for f in MEDIA_CACHE.iterdir():
        try:
            message_id = f.stem.split("-", 1)[0]
            if message_id.isdigit() and int(message_id) in ids:
                f.unlink()
                n += 1
        except OSError:
            pass
    return n


def clean_media_cache() -> int:
    """Удаляет файлы старше TTL, затем самые старые, пока размер кэша больше лимита."""
    if not MEDIA_CACHE.exists():
        return 0
    removed = 0
    files = []
    deadline = time.time() - MEDIA_CACHE_TTL_HOURS * 3600
    for f in MEDIA_CACHE.iterdir():
        try:
            st = f.stat()
        except OSError:
            continue
        if (f.suffix == ".part" and st.st_mtime < time.time() - 3600) or st.st_mtime < deadline:
            try:
                f.unlink()
                removed += 1
            except OSError:
                pass
        elif f.suffix != ".part":
            files.append((st.st_mtime, st.st_size, f))
    limit = MEDIA_CACHE_MAX_MB * 1024 * 1024
    total = sum(sz for _m, sz, _f in files)
    for _m, sz, f in sorted(files):
        if total <= limit:
            break
        try:
            f.unlink()
            total -= sz
            removed += 1
        except OSError:
            pass
    return removed


async def media_cache_step() -> None:
    n = await asyncio.to_thread(clean_media_cache)
    if n:
        log.info("кэш медиа: удалено файлов %s", n)


# ───────────── срок хранения переписок ─────────────

BATCH = 2000


def _premium_ids():
    return select(User.id).where(
        or_(User.premium_forever.is_(True), func.coalesce(User.premium_until, datetime(1970, 1, 1)) > now())
    )


async def _purge_older_than(cutoff: datetime, premium: bool) -> int:
    """Удаляет сохранённые сообщения старше cutoff у владельцев с Premium (premium=True) или без него. Закладки не трогаем."""
    total = 0
    while True:
        async with Session() as s:
            owner_cond = SavedMessage.owner_id.in_(_premium_ids()) if premium else SavedMessage.owner_id.not_in(_premium_ids())
            ids = list((await s.execute(
                select(SavedMessage.id).where(
                    SavedMessage.date < cutoff, owner_cond,
                    SavedMessage.id.not_in(select(Bookmark.message_pk)),
                ).limit(BATCH)
            )).scalars().all())
            if not ids:
                return total
            await s.execute(delete(MessageVersion).where(MessageVersion.message_pk.in_(ids)))
            await s.execute(delete(SavedMessage).where(SavedMessage.id.in_(ids)))
            await s.commit()
        await asyncio.to_thread(purge_cached, set(ids))
        total += len(ids)
        if len(ids) < BATCH:
            return total
        await asyncio.sleep(0.2)


async def retention_step() -> None:
    async with Session() as s:  # журнал ответов ИИ нужен только для часовых и суточных лимитов
        await s.execute(delete(AiLog).where(AiLog.created_at < now() - timedelta(days=3)))
        await s.commit()
    deleted = 0
    if RETENTION_DAYS_FREE > 0:
        deleted += await _purge_older_than(now() - timedelta(days=RETENTION_DAYS_FREE), premium=False)
    if RETENTION_DAYS_PREMIUM > 0:
        deleted += await _purge_older_than(now() - timedelta(days=RETENTION_DAYS_PREMIUM), premium=True)
    if deleted:
        log.info("срок хранения: удалено сообщений %s", deleted)
