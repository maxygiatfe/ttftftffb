"""Подсчёты по сохранённым перепискам владельца (достижения, итоги года)."""
from sqlalchemy import func, select

from .db import Bookmark, MessageVersion, SavedMessage


async def owner_stats(s, uid: int, since=None) -> dict:
    base = [SavedMessage.owner_id == uid]
    if since is not None:
        base.append(SavedMessage.date >= since)

    async def cnt(*where) -> int:
        return await s.scalar(select(func.count()).select_from(SavedMessage).where(*base, *where)) or 0

    saved = await cnt()
    mine = await cnt(SavedMessage.is_outgoing.is_(True))
    deleted = await cnt(SavedMessage.deleted_at.is_not(None), SavedMessage.is_outgoing.is_(False))
    edits = await s.scalar(
        select(func.count(func.distinct(MessageVersion.message_pk)))
        .select_from(MessageVersion).join(SavedMessage, SavedMessage.id == MessageVersion.message_pk)
        .where(*base, SavedMessage.is_outgoing.is_(False))
    ) or 0
    bookmarks = await s.scalar(select(func.count()).select_from(Bookmark).where(Bookmark.owner_id == uid)) or 0
    return {"saved": saved, "mine": mine, "theirs": saved - mine, "deleted": deleted, "edits": edits, "bookmarks": bookmarks}


async def chat_stats(s, owner_id: int, chat_id: int) -> dict:
    """Счётчики одной переписки (без содержимого сообщений)."""
    base = [SavedMessage.owner_id == owner_id, SavedMessage.chat_id == chat_id]

    async def cnt(*where) -> int:
        return await s.scalar(select(func.count()).select_from(SavedMessage).where(*base, *where)) or 0

    edits = await s.scalar(
        select(func.count(func.distinct(MessageVersion.message_pk)))
        .select_from(MessageVersion).join(SavedMessage, SavedMessage.id == MessageVersion.message_pk).where(*base)
    ) or 0
    return {
        "total": await cnt(),
        "mine": await cnt(SavedMessage.is_outgoing.is_(True)),
        "deleted": await cnt(SavedMessage.deleted_at.is_not(None)),
        "edits": edits,
        "first": await s.scalar(select(func.min(SavedMessage.date)).where(*base)),
    }
