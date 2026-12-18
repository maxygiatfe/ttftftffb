import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from bot.db import Base, SavedMessage
from bot.stats import activity_days
from bot.web import api_activity


def test_activity():
    async def run():
        db = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with db.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(db)() as session:
            now = datetime(2026, 3, 30, 8)
            # Helsinki, local midnight after transition to summer time.
            for i, (uid, at) in enumerate([(7, datetime(2026, 3, 29, 20, 59)),
                                           (7, datetime(2026, 3, 29, 21)),
                                           (8, now), (7, now + timedelta(hours=1)),
                                           (7, now - timedelta(days=31))]):
                session.add(SavedMessage(owner_id=uid, chat_id=3, message_id=i, sender_id=4,
                                         is_outgoing=i == 1, date=at, text="ignored"))
            await session.commit()
            rows = await activity_days(session, 7, ZoneInfo("Europe/Helsinki"), now)
            assert len(rows) == 30
            assert rows[-1] == {"date": "2026-03-30", "incoming": 0, "outgoing": 1}
            assert rows[-2]["incoming"] == 1
            assert sum(r["incoming"] + r["outgoing"] for r in rows) == 2
            assert not any(r["incoming"] + r["outgoing"] for r in await activity_days(session, 9, ZoneInfo("UTC"), now))
        await db.dispose()
    asyncio.run(run())


def test_activity_premium():
    response = asyncio.run(api_activity({"owner": SimpleNamespace(is_premium=False)}))
    assert response.status == 403
