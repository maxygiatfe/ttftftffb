import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from bot import db, shop
from bot.handlers import admin, benefits, gifts, payments


async def setup(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(db.Base.metadata.create_all)
    sessions = async_sessionmaker(engine,expire_on_commit=False)
    for mod in (admin, benefits, gifts, payments, shop):
        monkeypatch.setattr(mod,"Session",sessions)
    return engine,sessions


def test_gift_buy_activate_refund(monkeypatch):
    async def run():
        engine,sessions=await setup(monkeypatch)
        bot=AsyncMock()
        token="a"*22
        t=db.now()
        async with sessions() as s:
            s.add_all([db.User(id=1,premium_until=t+timedelta(days=12)),
                       db.User(id=2,premium_until=t+timedelta(days=6),referred_by=1,
                               first_name="Аня",gift_token=token)])
            await s.commit()
        c=SimpleNamespace(data="gift:buy:week:"+token,from_user=SimpleNamespace(id=1),answer=AsyncMock())
        await gifts.invoice(c,bot)
        args=bot.send_invoice.await_args.kwargs
        assert args["chat_id"]==1 and args["prices"][0].amount==50
        q=SimpleNamespace(invoice_payload=args["payload"],currency="XTR",total_amount=50,
                          from_user=c.from_user,answer=AsyncMock())
        await payments.pre_checkout(q)
        q.answer.assert_awaited_once_with(ok=True)
        sp=SimpleNamespace(invoice_payload=args["payload"],currency="XTR",total_amount=50,
                           telegram_payment_charge_id="charge")
        m=SimpleNamespace(from_user=c.from_user,successful_payment=sp)
        await payments.stars_paid(m,bot)
        await payments.stars_paid(m,bot)
        async with sessions() as s:
            friend=await s.get(db.User,2)
            assert friend.premium_until==t+timedelta(days=13) and not friend.ref_rewarded
            assert (await s.get(db.User,1)).premium_until==t+timedelta(days=12)
            db.grant_days(friend,30)
            await s.commit()
        assert (await admin.do_refund(bot,1))[0]
        assert not (await admin.do_refund(bot,1))[0]
        bot.refund_star_payment.assert_awaited_once_with(user_id=1,telegram_payment_charge_id="charge")
        async with sessions() as s:
            assert (await s.get(db.User,2)).premium_until==t+timedelta(days=36)
            assert (await s.get(db.User,1)).premium_until==t+timedelta(days=12)
        await engine.dispose()
    asyncio.run(run())


def test_unavailable_recipient_and_rotated_link(monkeypatch):
    async def run():
        engine,sessions=await setup(monkeypatch)
        async with sessions() as s:
            s.add(db.User(id=2,gift_token="b"*22))
            s.add(db.Payment(user_id=1,gift_to=2,method="stars",plan="month",currency="XTR",amount=200,gift_token="a"*22))
            await s.commit()
        q=SimpleNamespace(invoice_payload="pay:1",currency="XTR",total_amount=200,
                          from_user=SimpleNamespace(id=1),answer=AsyncMock())
        await payments.pre_checkout(q)
        assert not q.answer.await_args.kwargs["ok"]
        assert not gifts.eligible(db.User(id=2),2)
        assert not gifts.eligible(db.User(id=2,banned=True),1)
        assert not gifts.eligible(db.User(id=2,premium_forever=True),1)
        await engine.dispose()
    asyncio.run(run())


def test_scheduled_once_and_opt_in(monkeypatch):
    async def run():
        engine,sessions=await setup(monkeypatch)
        monkeypatch.setattr(benefits,"TZ",timezone.utc)
        send=AsyncMock()
        monkeypatch.setattr(benefits,"send_photo",send)
        t=datetime(2026,12,21,11)
        async with sessions() as s:
            s.add_all([db.User(id=1,connected=True,digest_enabled=True,premium_until=t+timedelta(hours=23)),
                       db.User(id=2,connected=True,premium_until=t+timedelta(days=3)),
                       db.User(id=3,connected=True,renewal_enabled=False,premium_until=t+timedelta(hours=6)),
                       db.User(id=4,connected=True,banned=True,digest_enabled=True,premium_until=t+timedelta(hours=1))])
            for owner in [1,2,3,4]:
                for i in [1,2]:
                    s.add(db.SavedMessage(owner_id=owner,chat_id=8,message_id=i,sender_id=8,
                           sender_name="private",text="private",date=t-timedelta(hours=24 if i==1 else 1)))
            await s.commit()
        for weekly in (False,False,True,True):
            await benefits.scheduled(AsyncMock(),weekly,t)
        assert send.await_count==2
        expiry,week=send.await_args_list
        assert expiry.args[1]==week.args[1]==1 and "200 Stars" in expiry.args[3]
        assert "Сохранено: <b>1</b>" in week.args[3] and "private" not in week.args[3]
        await engine.dispose()
    asyncio.run(run())


def test_awards_and_promo():
    u=db.User(id=1,connected=True,premium_until=db.now()+timedelta(hours=10))
    _,text,_,rank=benefits.awards_screen(u,dict(saved=1000,deleted=25,edits=1,bookmarks=5))
    assert rank==3 and "Легенда Foxy" in text
    assert "160 Stars" in benefits.renewal_screen(u,20)[1]
