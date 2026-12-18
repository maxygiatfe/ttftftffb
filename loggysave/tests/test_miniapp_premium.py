import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from bot import web as api
from bot.db import Base, User, Payment, PLANS, Promo, UserPromo


class Request(dict):
    async def json(self):
        return self.body


def test_miniapp_premium(monkeypatch):
    async def run():
        db = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with db.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(db, expire_on_commit=False)
        monkeypatch.setattr(api, "Session", sessions)
        async with sessions() as s:
            s.add_all([User(id=1), User(id=2, premium_forever=True),
                       Promo(code="WIN25", percent=20), UserPromo(user_id=1, code="WIN25")])
            await s.commit()
        bot = AsyncMock()
        bot.create_invoice_link.return_value = "https://t.me/$test"
        r = Request(uid=1)
        r.app = {api.BOT_KEY: bot}
        offers = json.loads((await api.api_plans(r)).body)
        assert [p["code"] for p in offers["plans"]] == list(PLANS)
        assert offers["discount"] == 20
        r.body = {"plan": "month", "stars": 200}
        assert (await api.api_invoice(r)).status == 409
        bot.create_invoice_link.assert_not_called()
        r.body["stars"] = 160
        data = json.loads((await api.api_invoice(r)).body)
        args = bot.create_invoice_link.call_args.kwargs
        assert args["currency"] == "XTR" and args["prices"][0].amount == 160
        assert args["payload"] == f"pay:{data['id']}"
        r.query = {"id": str(data["id"])}
        assert json.loads((await api.api_invoice_status(r)).body)["status"] == "pending"
        async with sessions() as s:
            p = await s.get(Payment, data["id"])
            assert p.user_id == 1 and p.promo_code == "WIN25" and p.plan == "month"
            assert not (await s.get(User, 1)).is_premium
            p.status = "paid"
            await s.commit()
        assert json.loads((await api.api_invoice_status(r)).body)["status"] == "paid"
        r["uid"] = 2
        with pytest.raises(web.HTTPNotFound):
            await api.api_invoice_status(r)
        assert (await api.api_invoice(r)).status == 409
        r.body["plan"] = "invalid"
        with pytest.raises(web.HTTPBadRequest):
            await api.api_invoice(r)
        await db.dispose()
    asyncio.run(run())
