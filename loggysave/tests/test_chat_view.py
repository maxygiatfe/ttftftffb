import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from bot import web
from bot.db import Base, MessageVersion, SavedMessage


class Request(dict):
    def __init__(self, premium=True, **query):
        super().__init__(uid=1, owner=SimpleNamespace(is_premium=premium))
        self.query = query


def test_message_filter_access():
    for endpoint in [web.api_messages, web.api_history]:
        assert asyncio.run(endpoint(Request(premium=False))).status == 403
    for params in [dict(mode="unknown"), dict(mode="media", around=1)]:
        assert asyncio.run(web.api_messages(Request(**params))).status == 400


def test_filtered_archive_and_version_dates(monkeypatch):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(web, "Session", sessions)
        when = datetime(2026, 12, 18)
        async with sessions() as session:
            for n in range(1, 66):
                session.add(SavedMessage(id=n, owner_id=2 if n==64 else 1, chat_id=8 if n==65 else 7,
                    sender_id=7, message_id=n, date=when, text="После",
                    edited_at=when+timedelta(minutes=1) if n==1 else None,
                    deleted_at=when+timedelta(minutes=2) if n in [1,2,64,65] else None,
                    file_id="photo" if n in [1,64,65] else None))
            await session.flush()
            session.add(MessageVersion(message_pk=1,text="До",created_at=when+timedelta(minutes=1)))
            await session.commit()

        async def page(**query):
            return json.loads((await web.api_messages(Request(chat_id=7, **query))).text)
        recent = await page(limit=50)
        assert len(recent["messages"]) == 50 and recent["messages"][0]["id"] == 14
        deleted = await page(mode="deleted", stamp=recent["stamp"], limit=1)
        assert deleted["more"] and deleted["messages"][0]["id"] == 2
        older = await page(mode="deleted", before=2, limit=1)
        assert not older["more"] and older["messages"][0]["deleted_at"] == "2026-12-18T00:02:00Z"
        for mode in ["edited","media"]:
            data = await page(mode=mode)
            assert [r["id"] for r in data["messages"]] == [1]
            assert (await page(mode=mode, stamp=data["stamp"]))["same"]
        history = json.loads((await web.api_history(Request(id=1))).text)
        assert history["items"] == ["До","После"]
        assert history["dates"] == ["2026-12-18T00:00:00Z","2026-12-18T00:01:00Z"]
        assert (await web.api_history(Request(id=64))).status == 404
        await engine.dispose()
    asyncio.run(run())
