import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from bot.db import Base, User
from bot.handlers import status


def test_status_schedule():
    assert status.status_label("sleep", datetime(2026, 1, 1, 2)) == "Сплю"
    assert status.status_label("sleep", datetime(2026, 1, 1, 12)) == "Онлайн"
    assert status.status_label("time", datetime(2026, 1, 1, 12, 34)) == "12:34"
    assert status.status_label("custom:В отпуске") == "В отпуске"


def test_status_preserves_and_restores_name(monkeypatch):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(status, "Session", sessions)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with sessions() as s:
                s.add(User(id=7, connected=True, connection_id="test", rights={"can_edit_name": False}))
                await s.commit()
            bot = SimpleNamespace(get_business_connection=AsyncMock(return_value=SimpleNamespace(
                user=SimpleNamespace(id=7, first_name="Александр", last_name="Иванов"),
                is_enabled=True, rights=SimpleNamespace(model_dump=lambda **kwargs: {"can_edit_name": True}))),
                set_business_account_name=AsyncMock())
            await status.apply_status(bot, 7, "custom:Отдыхаю")
            assert bot.set_business_account_name.call_args.kwargs["first_name"] == "Александр · Отдыхаю"
            await status.apply_status(bot, 7, "custom:Работаю")
            assert bot.set_business_account_name.call_args.kwargs["first_name"] == "Александр · Работаю"
            await status.apply_status(bot, 7, "custom:Работаю", refresh=True)
            assert bot.set_business_account_name.await_count == 2
            await status.apply_status(bot, 7, None)
            assert bot.set_business_account_name.call_args.kwargs == {
                "business_connection_id": "test", "first_name": "Александр", "last_name": "Иванов"}
            async with sessions() as s:
                u = await s.get(User, 7)
                u.rights = {}
                await s.commit()
            bot.get_business_connection.return_value.rights = SimpleNamespace(model_dump=lambda **kwargs: {})
            with pytest.raises(ValueError, match="Изменять имя"):
                await status.apply_status(bot, 7, "time")
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_main_menu_replaces_autoreply():
    from bot.keyboards import main_kb
    buttons = [button for row in main_kb(User(id=1)).inline_keyboard for button in row]
    assert any(b.callback_data == "menu:status" for b in buttons)
    assert not any(b.callback_data == "menu:autoreply" for b in buttons)
