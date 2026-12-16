"""Ускорения: индекс владельца подключения, сжатие JSON, лимит скачивания только для некэшированных файлов, статусы."""
import asyncio
import sys
import time
from pathlib import Path
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiohttp import web as aio_web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from bot import web
from bot.config import BOT_TOKEN
from bot.db import Base, SavedMessage, User, now
from test_core import _init_data


def test_connection_id_is_indexed():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
                names = await conn.run_sync(lambda c: {i["name"] for i in inspect(c).get_indexes("users")})
        finally:
            await engine.dispose()
        return names
    assert "ix_users_connection_id" in asyncio.run(run())


def test_big_json_is_gzipped_small_is_not():
    async def run():
        async def big(_r):
            return aio_web.json_response({"items": ["строка"] * 500})

        async def small(_r):
            return aio_web.json_response({"ok": True})

        async def owner_stub(_r):
            return aio_web.json_response({})

        app = aio_web.Application(middlewares=[web.auth_mw])
        app.router.add_get("/api/big", big)
        app.router.add_get("/api/small", small)
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        web.Session, old = sessions, web.Session
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            web._hits.clear()
            hdr = {"X-Init-Data": _init_data(BOT_TOKEN, {"id": 7}, int(time.time()))}
            async with TestClient(TestServer(app)) as client:
                r = await client.get("/api/big", headers=hdr)
                assert r.headers.get("Content-Encoding") == "gzip"
                assert len((await r.json())["items"]) == 500  # клиент распаковал без потерь
                r = await client.get("/api/small", headers=hdr)
                assert "Content-Encoding" not in r.headers
                assert await r.json() == {"ok": True}
                r = await client.get("/api/big", headers={**hdr, "Accept-Encoding": "identity"})
                assert "Content-Encoding" not in r.headers
        finally:
            web.Session = old
            await engine.dispose()
    asyncio.run(run())


def test_cached_file_is_not_rate_limited(tmp_path, monkeypatch):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(web, "Session", sessions)
        monkeypatch.setattr(web, "CACHE", tmp_path)
        monkeypatch.setattr(web, "RATE_LIMIT", 3)
        web._hits.clear()
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with sessions() as s:
                s.add_all([User(id=43, premium_until=now().replace(year=now().year + 1)),
                           SavedMessage(id=1, owner_id=43, chat_id=10, message_id=1, sender_id=43,
                                        file_id="fake", content_type="photo"),
                           SavedMessage(id=2, owner_id=43, chat_id=10, message_id=2, sender_id=43,
                                        file_id="fake2", content_type="photo")])
                await s.commit()

            async def download(_f, destination):
                destination.write_bytes(b"x")

            bot = SimpleNamespace(download=AsyncMock(side_effect=download))
            app = aio_web.Application(middlewares=[web.auth_mw])
            app[web.BOT_KEY] = bot
            app.router.add_get("/f/{pk}/{exp}/{sig}", web.serve_file)
            async with TestClient(TestServer(app)) as client:
                url = web.file_url(1, 43)
                statuses = [(await client.get(url)).status for _ in range(8)]  # 1 загрузка + 7 из кэша
                assert statuses == [200] * 8
                # новые (не кэшированные) файлы по-прежнему упираются в лимит
                web._hits.clear()
                for _ in range(3):
                    web.rate_ok(-43)
                assert (await client.get(web.file_url(2, 43))).status == 429
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_refresh_statuses_skips_up_to_date_names(monkeypatch):
    from bot.handlers import status

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(status, "Session", sessions)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            moment = status.status_label("aesthetic")
            async with sessions() as s:
                s.add_all([
                    User(id=1, connected=True, connection_id="c1", profile_status="time",
                         status_base_first="Аня", status_applied_name="Аня · 00:00"),          # устарело: нужно обновить
                    User(id=2, connected=True, connection_id="c2", profile_status="time",
                         status_base_first="Боря", status_applied_name="Боря · " + status.status_label("time")),  # актуально
                    User(id=3, connected=True, connection_id="c3", profile_status="aesthetic",
                         status_base_first="Вова", status_applied_name="Вова · " + moment),    # не в списке автообновления
                ])
                await s.commit()
            applied = []

            async def fake_apply(_bot, uid, mode, refresh=False):
                applied.append((uid, mode, refresh))

            monkeypatch.setattr(status, "apply_status", fake_apply)
            await status.refresh_statuses(object())
            return applied
        finally:
            await engine.dispose()

    applied = asyncio.run(run())
    assert applied == [(1, "time", True)]
