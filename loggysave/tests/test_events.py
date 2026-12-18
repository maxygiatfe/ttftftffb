import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest
from aiohttp import web
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from bot.db import Base, BusinessChat, MessageVersion, SavedMessage
from bot.events import event_page, parse_cursor
from bot.web import api_events


def test_private_event_history():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(engine)() as session:
            when = datetime(2026, 12, 18)
            for uid in [1, 2]:
                session.add(BusinessChat(owner_id=uid, chat_id=7, name=f"Chat{uid}"))
                session.add(SavedMessage(id=uid, owner_id=uid, chat_id=7, sender_id=7,
                                         message_id=3, text="C", deleted_at=when))
            await session.flush()
            for pk, value in [(1, "A"), (2, "private"), (1, "B")]:
                session.add(MessageVersion(message_pk=pk, text=value, created_at=when))
            await session.commit()
            first = await event_page(session, 1, limit=2)
            assert [i["kind"] for i in first["items"]] == ["deleted", "edited"]
            rest = await event_page(session, 1, before=parse_cursor(first["next"]), limit=2)
            assert rest["next"] is None
            edits = (await event_page(session, 1, "edited"))["items"]
            assert [(e["previous"], e["text"]) for e in edits] == [("B", "C"), ("A", "B")]
            assert edits == first["items"][1:] + rest["items"]
            assert all(e["chat_name"] == "Chat1" for e in edits)
            assert len((await event_page(session, 1, "deleted"))["items"]) == 1
            assert await event_page(session, 1, stamp=first["stamp"], limit=2) == {"same": True}
            assert not (await event_page(session, 9))["items"]
        await engine.dispose()
    asyncio.run(run())


def test_premium_gate_and_cursor():
    assert asyncio.run(api_events({"owner": SimpleNamespace(is_premium=False)})).status == 403
    for invalid in ("oops", "2026-12-01|1|-8", "2026-12-01|5|1"):
        with pytest.raises(ValueError):
            parse_cursor(invalid)
