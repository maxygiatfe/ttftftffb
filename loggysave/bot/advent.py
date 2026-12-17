"""Адвент-календарь: каждый день декабря одна бесплатная дверца с реальными днями Premium."""
import os
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .config import TZ
from .db import AdventClaim, User, grant_days

ENABLED = os.getenv("ADVENT_ENABLED", "1") != "0"
DEFAULT_DAYS = max(1, int(os.getenv("ADVENT_DEFAULT_DAYS", "1") or 1))


def _bonus() -> dict[int, int]:
    out: dict[int, int] = {}
    for part in os.getenv("ADVENT_BONUS", "24:3,31:7").split(","):
        try:
            d, n = part.split(":")
            out[int(d)] = max(1, int(n))
        except ValueError:
            continue
    return out


def reward_for(day: int) -> int:
    return _bonus().get(day, DEFAULT_DAYS)


def today_info(now: datetime | None = None) -> tuple[int, int]:
    """(год, день декабря); день = 0, если сейчас не декабрь."""
    n = now.astimezone(TZ) if now and now.tzinfo else (now or datetime.now(TZ))
    return n.year, (n.day if n.month == 12 else 0)


async def advent_state(s, uid: int, now: datetime | None = None) -> dict:
    year, today = today_info(now)
    res = await s.execute(select(AdventClaim.day, AdventClaim.days).where(
        AdventClaim.user_id == uid, AdventClaim.year == year))
    got = {d: n for d, n in res.all()}
    doors = []
    for day in range(1, 32):
        if day in got:
            st = "opened"
        elif day == today:
            st = "today"
        elif day < today:
            st = "missed"
        else:
            st = "locked"
        doors.append({"day": day, "reward": got.get(day, reward_for(day)), "state": st})
    return {"enabled": ENABLED, "year": year, "today": today, "doors": doors,
            "opened": len(got), "total_days": sum(got.values())}


async def open_today(s, uid: int, now: datetime | None = None) -> dict:
    """Открывает сегодняшнюю дверцу. Возвращает {"status": ok|already|closed|unavailable, ...}."""
    year, today = today_info(now)
    if not ENABLED or not today:
        return {"status": "closed"}
    u = (await s.execute(select(User).where(User.id == uid).with_for_update())).scalars().first()
    if u is None or u.banned:
        return {"status": "unavailable"}
    reward = reward_for(today)
    try:
        async with s.begin_nested():
            s.add(AdventClaim(user_id=uid, year=year, day=today, days=reward))
            await s.flush()
    except IntegrityError:
        return {"status": "already"}
    grant_days(u, reward)
    await s.commit()
    st = await advent_state(s, uid, now)
    st.update(status="ok", reward=reward)
    return st
