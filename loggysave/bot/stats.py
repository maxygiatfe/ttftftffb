"""Подсчёты по сохранённым перепискам владельца (достижения, итоги года)."""
from datetime import datetime, timedelta, timezone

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


async def weekly_stats(s, uid: int, tz, days: int = 7, now_utc: datetime | None = None) -> dict:
    """Дайджест за последние `days` дней (по часовому поясу tz). Содержимое сообщений не читается, только счётчики."""
    now_utc = now_utc or datetime.now(timezone.utc).replace(tzinfo=None)
    today = now_utc.replace(tzinfo=timezone.utc).astimezone(tz).date()
    first_day = today - timedelta(days=days - 1)
    since = datetime(first_day.year, first_day.month, first_day.day, tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)
    base = [SavedMessage.owner_id == uid, SavedMessage.date >= since]

    dates = (await s.execute(select(SavedMessage.date).where(*base).limit(200000))).scalars().all()
    per_day = {first_day + timedelta(days=i): 0 for i in range(days)}
    for d in dates:
        day = d.replace(tzinfo=timezone.utc).astimezone(tz).date()
        if day in per_day:
            per_day[day] += 1

    deleted = await s.scalar(select(func.count()).select_from(SavedMessage).where(
        SavedMessage.owner_id == uid, SavedMessage.deleted_at >= since, SavedMessage.is_outgoing.is_(False))) or 0
    edits = await s.scalar(select(func.count()).select_from(SavedMessage).where(
        SavedMessage.owner_id == uid, SavedMessage.edited_at >= since, SavedMessage.is_outgoing.is_(False))) or 0

    top = (await s.execute(
        select(SavedMessage.chat_id, func.count().label("n")).where(*base)
        .group_by(SavedMessage.chat_id).order_by(func.count().desc()).limit(1))).first()
    top_chat = None
    if top:
        name = await s.scalar(select(SavedMessage.sender_name).where(
            SavedMessage.owner_id == uid, SavedMessage.chat_id == top.chat_id, SavedMessage.is_outgoing.is_(False))
            .order_by(SavedMessage.id.desc()).limit(1))
        top_chat = (top.chat_id, top.n, name or "")

    return {"days": list(per_day.items()), "saved": sum(per_day.values()), "deleted": deleted, "edits": edits,
            "top_chat": top_chat}
