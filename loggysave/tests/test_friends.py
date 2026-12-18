import asyncio
from unittest.mock import AsyncMock
from datetime import datetime

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from bot import shop
from bot.db import Base, User, Payment


def test_bonus_log(monkeypatch):
    async def run():
        db = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with db.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        maker = async_sessionmaker(db, expire_on_commit=False)
        monkeypatch.setattr(shop, "Session", maker)
        monkeypatch.setattr(shop, "REF_BONUS_DAYS", 7)
        async with maker() as s:
            s.add_all([User(id=1), User(id=2, referred_by=1),
                       User(id=3, referred_by=1, ref_rewarded=True),
                       User(id=4, referred_by=1, ref_rewarded=True,
                            ref_reward_days=3, ref_reward_at=datetime(2023,1,1)),
                       User(id=5, referred_by=9, ref_rewarded=True,
                            ref_reward_days=42, ref_reward_at=datetime(2024,1,1))])
            for i in [1,2]:
                s.add(Payment(id=i, user_id=2, amount=50, currency="XTR", method="stars", plan="week"))
            await s.commit()
        bot = AsyncMock()
        assert await shop.activate(bot,1)
        assert not await shop.activate(bot,1)
        monkeypatch.setattr(shop, "REF_BONUS_DAYS", 14)
        assert await shop.activate(bot,2)
        async with maker() as s:
            assert await shop.ref_stats(s,1)==dict(invited=3,paid=3,bonus_days=10,legacy=1)
            first=await shop.referral_history(s,1,limit=1)
            assert first["next"]==1 and first["items"][0]["days"]==7
            assert set(first["items"][0])=={"date","days"}
            assert first["items"][0]["date"]==(await s.get(Payment,1)).paid_at.isoformat()+"Z"
            last=await shop.referral_history(s,1,offset=1)
            assert last["next"] is None and last["items"][0]["days"]==3
            assert not (await shop.referral_history(s,2))["items"]
        await db.dispose()
    asyncio.run(run())


def test_legacy_columns():
    from sqlalchemy import create_engine, text
    from bot.db import _add_missing_columns
    db = create_engine("sqlite://")
    with db.begin() as conn:
        conn.execute(text("CREATE TABLE users (id BIGINT PRIMARY KEY, ref_rewarded BOOLEAN)"))
        conn.execute(text("INSERT INTO users VALUES (22, 1)"))
        _add_missing_columns(conn)
        _add_missing_columns(conn)
        assert conn.execute(text("SELECT ref_rewarded, ref_reward_at, ref_reward_days FROM users")).one() == (1, None, None)
    db.dispose()
