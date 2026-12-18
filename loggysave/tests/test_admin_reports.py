import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy import text

from bot import analytics, db
from bot.handlers import admin
from bot.shop import start_trial


def test_reports(monkeypatch):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(db.Base.metadata.create_all)
        sessions = async_sessionmaker(engine,expire_on_commit=False)
        monkeypatch.setattr(admin,"Session",sessions)
        monkeypatch.setattr(analytics,"TZ",timezone(timedelta(hours=3)))
        t = datetime(2026,12,17,22,30)
        assert analytics.day_start(t,1)==datetime(2026,12,17,21)
        async with sessions() as s:
            assert "Нет оплат" in await analytics.report(s,1,t)
            for i in range(1,6):
                s.add(db.User(id=i,created_at=t-timedelta(hours=1),trial_used=True,
                    source_tag="launch" if i<=2 else None,referred_by=1 if i==3 else None,
                    trial_started_at=t-timedelta(minutes=40) if i<5 else None))
            for i,amt,curr,status,minutes in [
                (1,200,"XTR","paid",5),(1,299,"RUB","paid",10),(2,2.50,"USD","paid",5),
                (3,333,"XTR","refunded",1),(4,300,"RUB","pending",2),(4,100,"RUB","paid",120)]:
                s.add(db.Payment(user_id=i,method="test",plan="month",amount=amt,currency=curr,
                    status=status,paid_at=t-timedelta(minutes=minutes)))
            await s.commit()
            daily = await analytics.report(s,1,t)
            assert all(x in daily for x in ["50,0%","299 ₽","200 Stars","2,50 USD","Покупателей · 2"])
            assert "333" not in daily
            assert "399 ₽" in await analytics.report(s,7,t)
            assert "без даты начала · 1" in await analytics.overview(s,t)
            tags, more = await analytics.sources(s,30,t=t)
            assert "launch" in tags and "100,0%" in tags and "Приглашения" in tags and not more
            who = SimpleNamespace(id=6,username=None,first_name="A")
            u = await db.touch_user(s,who,source="one")
            await db.touch_user(s,who,source="two")
            assert u.source_tag=="one"
            assert (await start_trial(s,6)).trial_started_at
        assert "FoxySave" in await admin.dashboard()
        await engine.dispose()
    asyncio.run(run())


def test_legacy_upgrade():
    async def run():
        engine=create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.execute(text("create table users (id INTEGER PRIMARY KEY, trial_used BOOLEAN)"))
            await conn.execute(text("insert into users values (11,1)"))
            await conn.run_sync(db._add_missing_columns)
            await conn.run_sync(db._add_missing_columns)
            assert (await conn.execute(text("select trial_used,trial_started_at,source_tag from users"))).one()==(1,None,None)
        await engine.dispose()
    asyncio.run(run())


def test_broadcast_preview_and_wrong_confirmation(monkeypatch):
    async def run():
        bot = AsyncMock()
        bot.copy_message.return_value.message_id=55
        state = AsyncMock()
        m = AsyncMock()
        m.chat.id=88
        monkeypatch.setattr(admin,"aud_count",AsyncMock(return_value=4))
        await admin.bc_preview(m,state,bot,88,10,"premium","premium")
        data=state.set_data.await_args.args[0]
        assert data["src_msg"]==55 and data["audience"]=="premium"
        assert bot.copy_message.await_args.kwargs["reply_markup"].inline_keyboard[0][0].url.endswith("?start=premium")
        state.get_data.return_value=data
        state.get_state.return_value=admin.Form.bc_confirm.state
        c=SimpleNamespace(data="adm:bcgo:old",message=m,answer=AsyncMock())
        await admin.bc_go(c,state,bot)
        state.clear.assert_not_called()
        assert bot.copy_message.await_count==1 and not admin.BC["running"]
    asyncio.run(run())


def test_tags_and_buttons():
    assert analytics.source_tag("Post-1")=="post-1"
    assert not analytics.source_tag("bad tag")
    assert not analytics.source_tag("a"*33)
    assert len(admin.promo_id("ю"*64))==20
    assert admin.broadcast_markup("none") is None


def test_broadcast_uses_preview_and_excludes_blocked(monkeypatch):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(db.Base.metadata.create_all)
        sessions = async_sessionmaker(engine,expire_on_commit=False)
        monkeypatch.setattr(admin,"Session",sessions)
        monkeypatch.setattr(admin,"BC",dict(running=True,stop=False))
        async with sessions() as s:
            s.add_all([db.User(id=1), db.User(id=2,banned=True), db.User(id=3,premium_forever=True)])
            await s.commit()
        bot = AsyncMock()
        await admin.run_broadcast(bot,88,100,"free",88,55,"premium")
        bot.copy_message.assert_awaited_once()
        copy = bot.copy_message.await_args
        assert copy.args == (1,88,55)
        assert copy.kwargs["reply_markup"].inline_keyboard[0][0].url.endswith("?start=premium")
        assert not admin.BC["running"]
        await engine.dispose()
    asyncio.run(run())
