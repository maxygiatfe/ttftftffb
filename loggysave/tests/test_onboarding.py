import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from bot import onboarding as flow
from bot.handlers import business, user
from bot.db import Base, User


def buttons(kb):
    return [b.callback_data for row in kb.inline_keyboard for b in row]


def test_welcome_and_trial_variants():
    u = User(id=77, first_name="<Аня>", connected=False)
    text, keys = flow.welcome(u)
    assert "&lt;Аня&gt;" in text and "start:example" in buttons(keys)
    assert "start:trial" not in buttons(flow.ready(u)[2])
    u.connected = True
    u.rights = {"can_reply": True, "can_delete_all_messages": False}
    _, text, keys = flow.ready(u)
    assert "отвечать" in text and "удалять любые" not in text
    assert "3 дня" in text and "start:trial" in buttons(keys) and not u.trial_used
    u.trial_used = True
    assert "start:trial" not in buttons(flow.ready(u)[2])
    u.premium_forever = True
    assert "premium:menu" not in buttons(flow.ready(u)[2])
    assert "start:trial" not in buttons(flow.ready(u)[2])


def test_no_false_success():
    async def run():
        u = User(id=31, connected=False)
        bot = AsyncMock()
        assert await flow.check(bot, u) == flow.waiting()
        bot.get_business_connection.assert_not_called()
        u.connection_id = "abc"
        bot.get_business_connection.side_effect = TimeoutError()
        assert await flow.check(bot, u) == flow.waiting(error=True)
        bot.get_business_connection.side_effect = None
        bot.get_business_connection.return_value = SimpleNamespace(id="abc", user=SimpleNamespace(id=32))
        assert await flow.check(bot, u) == flow.waiting(error=True)
    asyncio.run(run())


def test_connection_and_opt_in(monkeypatch):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        for mod in (flow, user, business):
            monkeypatch.setattr(mod, "Session", sessions)
        send = AsyncMock()
        monkeypatch.setattr(business, "send_photo", send)
        monkeypatch.setattr(user, "show", AsyncMock())
        who = SimpleNamespace(id=77, first_name="Аня", username=None)
        conn = SimpleNamespace(id="c1", user=who, user_chat_id=77, is_enabled=True, can_reply=True)
        bot = AsyncMock()
        bot.get_business_connection.return_value = conn
        await business.on_connection(conn, bot)
        await business.on_connection(conn, bot)
        send.assert_awaited_once()
        async with sessions() as s:
            u = await s.get(User, 77)
            assert u.connected and not u.is_premium and not u.trial_used
        assert "start:trial" in buttons((await flow.check(bot, u))[2])
        callback = SimpleNamespace(from_user=who, data="start:trial", answer=AsyncMock())
        await user.trial(callback)
        await user.trial(callback)
        user.show.assert_awaited_once()
        async with sessions() as s:
            u = await s.get(User, 77)
            assert u.trial_used and u.is_premium
        conn.is_enabled = False
        assert await flow.check(bot, u) == flow.waiting()
        async with sessions() as s:
            assert not (await s.get(User, 77)).connected
        await engine.dispose()
    asyncio.run(run())
