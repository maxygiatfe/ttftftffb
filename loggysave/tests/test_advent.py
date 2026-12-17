"""Адвент-календарь: награды, одна дверца в день, срок Premium, вне декабря, бан."""
import asyncio
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from bot import advent
from bot.config import TZ
from bot.db import Base, User, now


def D(day, month=12):
    return datetime(2026, month, day, 12, 0, tzinfo=TZ)


def _run(coro_fn):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            maker = async_sessionmaker(engine, expire_on_commit=False)
            async with maker() as s:
                s.add(User(id=1))
                s.add(User(id=2, banned=True))
                await s.commit()
            return await coro_fn(maker)
        finally:
            await engine.dispose()
    return asyncio.run(run())


def test_rewards():
    assert advent.reward_for(5) == 1
    assert advent.reward_for(24) == 3
    assert advent.reward_for(31) == 7


def test_today_info():
    assert advent.today_info(D(17)) == (2026, 17)
    assert advent.today_info(D(17, 11)) == (2026, 0)


def test_open_once_and_extends_premium():
    async def go(maker):
        async with maker() as s:
            r1 = await advent.open_today(s, 1, D(24))
        async with maker() as s:
            r2 = await advent.open_today(s, 1, D(24))
        async with maker() as s:
            u = await s.get(User, 1)
            st = await advent.advent_state(s, 1, D(25))
        return r1, r2, u, st
    r1, r2, u, st = _run(go)
    assert r1["status"] == "ok" and r1["reward"] == 3
    assert r2["status"] == "already"
    assert 2.9 < (u.premium_until - now()).total_seconds() / 86400 <= 3
    d = {x["day"]: x["state"] for x in st["doors"]}
    assert d[24] == "opened" and d[25] == "today" and d[26] == "locked" and d[3] == "missed"
    assert st["opened"] == 1 and st["total_days"] == 3


def test_closed_and_banned():
    async def go(maker):
        async with maker() as s:
            a = await advent.open_today(s, 1, D(10, 11))
        async with maker() as s:
            b = await advent.open_today(s, 2, D(10))
        async with maker() as s:
            c = await advent.open_today(s, 99, D(10))
        return a, b, c
    a, b, c = _run(go)
    assert a["status"] == "closed" and b["status"] == "unavailable" and c["status"] == "unavailable"
