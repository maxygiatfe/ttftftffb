"""Регрессии безопасности. База и HTTP-сервер локальные, Telegram не вызывается."""
import asyncio
import importlib
import time
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp import web as aio_web
from aiohttp.test_utils import TestClient, TestServer
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from bot import secure, shop, web
from bot.config import BOT_TOKEN
from bot.db import Base, BusinessChat, Payment, SavedMessage, User, now
from test_core import _init_data


def test_service_emojis_use_existing_premium_ids():
    from bot.emoji import E, premium_service_text, te
    for symbol, name in [("⚠️", "WARN"), ("💰", "STARS"), ("⭐", "STARS"), ("🤖", "AI")]:
        assert E[name]
        assert premium_service_text(symbol) == te(name, symbol)
    ready = te("WARN", "⚠️")
    assert premium_service_text(ready) == ready


def test_payment_buttons_have_no_plain_stars():
    from bot.handlers.payments import method_kb
    for row in method_kb("month").inline_keyboard:
        for button in row:
            assert "⭐" not in button.text


def test_invalid_encryption_key_stops_startup(monkeypatch):
    with monkeypatch.context() as env:
        env.setenv("ENCRYPT_KEY", "invalid")
        with pytest.raises(RuntimeError, match="ENCRYPT_KEY"):
            importlib.reload(secure)
    importlib.reload(secure)


def test_railway_requires_explicit_storage_choice(monkeypatch):
    with monkeypatch.context() as env:
        env.setenv("ENCRYPT_KEY", "")
        env.setenv("RAILWAY_ENVIRONMENT", "production")
        env.delenv("ALLOW_UNENCRYPTED_STORAGE", raising=False)
        with pytest.raises(RuntimeError, match="Railway"):
            importlib.reload(secure)
        env.setenv("ALLOW_UNENCRYPTED_STORAGE", "1")
        assert not importlib.reload(secure).ENABLED
    importlib.reload(secure)


@pytest.mark.parametrize("user", [{}, [], {"id": True}, {"id": "42"}, {"id": -1}])
def test_auth_rejects_invalid_user(user):
    assert web.validate_init_data(_init_data(BOT_TOKEN, user, int(time.time()))) is None


def test_auth_rejects_future_and_duplicate_fields():
    assert web.validate_init_data(_init_data(BOT_TOKEN, {"id": 42}, int(time.time()) + 3600)) is None
    data = _init_data(BOT_TOKEN, {"id": 42}, int(time.time()))
    assert web.validate_init_data(data + "&auth_date=1") is None


@pytest.mark.parametrize("changes", [
    {"amount": "298"}, {"currency": "USD"}, {"amount": "NaN"},
    {"amount": "Infinity"}, {"test": True}, {"order_id": "lg2-abcdef12"},
])
def test_remote_payment_must_match_invoice(changes, monkeypatch):
    monkeypatch.setattr(shop, "ROLLYPAY_TEST", False)
    payment = Payment(id=1, amount=299, currency="RUB")
    remote = {"amount": "299.00", "currency": "RUB", "order_id": "lg1-abcdef12"}
    assert shop.remote_matches_payment(remote, payment)
    assert not shop.remote_matches_payment({**remote, **changes}, payment)


def test_cache_cleanup_keeps_active_download(tmp_path, monkeypatch):
    from bot import maintenance
    monkeypatch.setattr(maintenance, "MEDIA_CACHE", tmp_path)
    active = tmp_path / "1-unique.part"
    active.write_bytes(b"active")
    maintenance.clean_media_cache()
    assert active.read_bytes() == b"active"


def test_api_and_file_access_and_downloads(tmp_path, monkeypatch):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(web, "Session", sessions)
        monkeypatch.setattr(web, "CACHE", tmp_path)
        web._hits.clear()
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with sessions() as s:
                s.add_all([
                    User(id=42, premium_until=now() + timedelta(days=1), banned=True),
                    User(id=43, premium_until=now() + timedelta(days=1)),
                    SavedMessage(id=1, owner_id=43, chat_id=10, message_id=1,
                                 sender_id=43, file_id="fake", content_type="photo"),
                ])
                await s.commit()

            async def download(_file_id, destination):
                await asyncio.sleep(0.01)
                destination.write_bytes(b"photo")

            bot = SimpleNamespace(download=AsyncMock(side_effect=download))
            app = aio_web.Application(middlewares=[web.auth_mw])
            app[web.BOT_KEY] = bot
            app.router.add_get("/api/me", web.api_me)
            app.router.add_get("/api/avatar", web.api_avatar)
            app.router.add_post("/api/settings", web.api_settings)
            app.router.add_get("/f/{pk}/{exp}/{sig}", web.serve_file)
            async with TestClient(TestServer(app)) as client:
                def headers(uid):
                    return {"X-Init-Data": _init_data(BOT_TOKEN, {"id": uid}, int(time.time()))}

                response = await client.get("/api/me", headers=headers(42))
                assert response.status == 403
                assert (await response.json())["error"] == "banned"
                response = await client.get("/api/me")
                assert response.status == 401
                assert (await client.get("/api/avatar?chat_id=43")).status == 401
                assert (await client.get("/api/avatar?chat_id=999", headers=headers(43))).status == 404
                assert (await client.get("/api/avatar", headers=headers(42))).status == 403
                response = await client.get("/api/me", headers=headers(43))
                assert response.status == 200
                assert response.headers["Cache-Control"] == "no-store"
                response = await client.post("/api/settings", headers=headers(43), json={"ai_on": "false"})
                assert response.status == 400

                url = web.file_url(1, 43)
                responses = await asyncio.gather(client.get(url), client.get(url))
                assert [r.status for r in responses] == [200, 200]
                assert [await r.read() for r in responses] == [b"photo", b"photo"]
                assert bot.download.await_count == 1
                assert not list(tmp_path.glob("*.part"))
                async with sessions() as s:
                    owner = await s.get(User, 43)
                    owner.banned = True
                    await s.commit()
                assert (await client.get(url)).status == 403
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_archive_search_paginates_and_chat_previews_stay_scoped(monkeypatch):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(web, "Session", sessions)
        monkeypatch.setattr(web, "SEARCH_SCAN", 3)
        monkeypatch.setattr(web, "SEARCH_BATCH", 2)
        monkeypatch.setattr(web, "SEARCH_LIMIT", 1)
        web._hits.clear()
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with sessions() as s:
                s.add_all([
                    User(id=43, premium_forever=True),
                    BusinessChat(owner_id=43, chat_id=10, name="Чат"),
                    BusinessChat(owner_id=43, chat_id=20, name="Пустой чат"),
                    BusinessChat(owner_id=44, chat_id=10, name="Другой владелец"),
                ])
                for pk, owner, chat, text in [
                    (1, 43, 10, "старый адрес"), (2, 43, 99, "адрес из другого чата"),
                    (3, 43, 10, "новый адрес"), (4, 43, 10, "нет совпадения"),
                    (5, 43, 10, "ещё текст"), (6, 43, 10, "последнее сообщение"),
                    (7, 44, 10, "чужой адрес"),
                ]:
                    s.add(SavedMessage(id=pk, owner_id=owner, chat_id=chat, message_id=pk, sender_id=owner,
                                       text=text, deleted_at=now() if pk == 6 else None))
                await s.commit()

            monkeypatch.setattr(secure, "_f", Fernet(Fernet.generate_key()))
            async with sessions() as s:
                latest_match = await s.get(SavedMessage, 3)
                latest_match.text = "новый адрес (зашифрован)"
                await s.commit()

            app = aio_web.Application(middlewares=[web.auth_mw])
            app.router.add_get("/api/search", web.api_search)
            app.router.add_get("/api/chats", web.api_chats)
            headers = {"X-Init-Data": _init_data(BOT_TOKEN, {"id": 43}, int(time.time()))}
            async with TestClient(TestServer(app), headers=headers) as client:
                async def search(**params):
                    response = await client.get("/api/search", params={"q": "адрес", **params})
                    assert response.status == 200
                    return await response.json()

                page = await search()
                assert page == {"results": [], "partial": True, "next_before": 4}
                for expected in (3, 2, 1):
                    page = await search(before=page["next_before"])
                    assert [r["id"] for r in page["results"]] == [expected]
                assert page["next_before"] is None
                assert not page["partial"]
                page = await search(chat_id=10, before=3)
                assert [(r["id"], r["chat_name"]) for r in page["results"]] == [(1, "Чат")]
                assert page["next_before"] is None

                response = await client.get("/api/chats")
                assert response.status == 200
                data = await response.json()
                chats = {c["id"]: c for c in data["chats"]}
                assert chats.keys() == {10, 20}
                assert chats[10]["last"]["text"] == "последнее сообщение"
                assert chats[10]["deleted"] == 1
                assert chats[20]["last"] is None
                response = await client.get("/api/chats", params={"stamp": data["stamp"]})
                assert await response.json() == {"same": True, "stamp": data["stamp"]}
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_payment_activation_is_idempotent_and_additive(monkeypatch):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(shop, "Session", sessions)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with sessions() as s:
                s.add(User(id=42))
                for pid in (1, 2):
                    s.add(Payment(id=pid, user_id=42, plan="month", method="stars", amount=200, currency="XTR"))
                await s.commit()
            bot = SimpleNamespace(send_message=AsyncMock())
            assert await shop.activate(bot, 1)
            assert not await shop.activate(bot, 1)
            assert await shop.activate(bot, 2)
            async with sessions() as s:
                owner = await s.get(User, 42)
                assert (owner.premium_until - now()).days >= 59
                assert (await s.scalars(select(Payment.status))).all() == ["paid", "paid"]
        finally:
            await engine.dispose()
    asyncio.run(run())
