"""Подарки через личную ссылку. Получатель фиксируется до выставления счёта."""
import secrets
from html import escape
from urllib.parse import urlencode

from aiogram import F, Router
from aiogram.types import LabeledPrice
from sqlalchemy import select

from .. import keyboards as k
from ..config import BOT_USERNAME, FRIENDS_BANNER, PAY_BANNER
from ..db import PLANS, Payment, Session, User, touch_user
from ..emoji import te
from ..media import send_photo, show
from ..pricing import stars_price

router = Router()
TERMS = ("week", "month", "year")


def invite_screen(token):
    link = f"https://t.me/{BOT_USERNAME}?start=gift_{token}"
    share = "https://t.me/share/url?" + urlencode({"url":link, "text":"Моя ссылка для подарка Foxy Premium"})
    return (FRIENDS_BANNER, f"{te('GIFT','🎁')} <b>Premium в подарок</b>\n\n"
            "Хотите подарить подписку? Попросите друга открыть «Ещё» → «Подарки» и прислать свою ссылку. "
            "Откройте её и выберите срок.\n\n"
            f"<b>Ваша ссылка для получения подарков</b>\n<code>{link}</code>\n\n"
            "По ссылке видно ваше имя. Доступа к перепискам она не даёт.",
            k.kb([[k.btn("Поделиться моей ссылкой",url=share,icon="GIFT",style="primary")],
                  [k.btn("Заменить ссылку",cb="gift:reset",icon="SHIELD")],
                  [k.btn("Назад",cb="menu:more",icon="BACK")]]))


@router.callback_query(F.data.in_({"menu:gifts","gift:reset"}))
async def invite(c):
    async with Session() as s:
        u = await touch_user(s,c.from_user)
        if not u.gift_token or c.data=="gift:reset":
            u.gift_token = secrets.token_urlsafe(16)
        await s.commit()
    await show(c,*invite_screen(u.gift_token))
    await c.answer("Старая ссылка отключена" if c.data=="gift:reset" else None)


def eligible(u, payer):
    return bool(u and u.id != payer and not u.banned and not u.premium_forever)


def choices(friend):
    rows = [[k.btn(f"{PLANS[p][0]} · {stars_price(p)} Stars",cb=f"gift:buy:{p}:{friend.gift_token}",
                   icon="STARS",style="primary")] for p in TERMS]
    rows.append([k.btn("В меню",cb="menu:main",icon="BACK")])
    name = escape(friend.first_name or "Пользователь")
    return (PAY_BANNER, f"{te('GIFT','🎁')} <b>Подарить Foxy Premium</b>\n\n"
            f"Получатель · <b>{name}</b>\n\nВыберите срок. Если Premium уже активен, дни добавятся к остатку. "
            "Разовая оплата в Telegram Stars без промокода. Проверьте получателя перед оплатой.", k.kb(rows))


async def offer(m, token):
    async with Session() as s:
        friend = await s.scalar(select(User).where(User.gift_token==token)) if len(token)==22 else None
    if friend and friend.id==m.from_user.id:
        return await send_photo(m.bot,m.chat.id,*invite_screen(token))
    if not eligible(friend,m.from_user.id):
        return await m.answer("Подарок недоступен. Проверьте ссылку или уточните, нет ли у друга бессрочного Premium.",
                              reply_markup=k.back_menu_kb())
    await send_photo(m.bot,m.chat.id,*choices(friend))


@router.callback_query(F.data.regexp(r"^gift:buy:(week|month|year):[A-Za-z0-9_-]{22}$"))
async def invoice(c, bot):
    _,_,plan,token = c.data.split(":")
    amount = stars_price(plan)
    async with Session() as s:
        friend = await s.scalar(select(User).where(User.gift_token==token))
        if not eligible(friend,c.from_user.id):
            return await c.answer("Ссылка или получатель недоступны",show_alert=True)
        p = Payment(user_id=c.from_user.id, gift_to=friend.id, gift_token=token, plan=plan,
                    method="stars",amount=amount,currency="XTR")
        s.add(p)
        await s.commit()
    title = PLANS[plan][0]
    await c.answer()
    await bot.send_invoice(chat_id=c.from_user.id,title=f"Foxy Premium · {title}",
                           description=f"Подарок для {friend.first_name or 'друга'} · {PLANS[plan][1]} дн.",
                           payload=f"pay:{p.id}",provider_token="",currency="XTR",
                           prices=[LabeledPrice(label=f"Подарок · {title}",amount=amount)])
