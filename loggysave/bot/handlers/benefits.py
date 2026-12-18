"""Итоги, награды и напоминания. Рассылки не включают имён и текста чатов."""
import asyncio
import logging
from datetime import timedelta, timezone

from aiogram import F, Router
from aiogram.filters import Command
from sqlalchemy import or_, select, update

from .. import keyboards as k
from ..config import BANNER, PAY_BANNER, PROFILE_BANNER, TZ
from ..db import Session, User, now, touch_user
from ..emoji import te
from ..helpers import achievements, achievements_text, week_digest
from ..media import send_photo, show
from ..pricing import stars_price
from ..shop import active_promo
from ..stats import owner_stats, weekly_stats

router = Router()
log = logging.getLogger(__name__)
TITLES = [(1,"Следопыт"), (3,"Хранитель"), (5,"Архивариус"), (8,"Легенда Foxy")]


def awards_screen(u, st):
    items = achievements(dict(st, connected=u.connected, premium=u.is_premium))
    count = sum(cur>=goal for _,_,cur,goal in items)
    rank = max([i for i,(goal,_) in enumerate(TITLES) if count>=goal], default=-1)
    title = TITLES[rank][1] if rank>=0 else None
    caption = achievements_text(items)
    rows = []
    if title:
        caption += f"\n\n{te('ACHIEVEMENTS','🏆')} Доступный титул · <b>{title}</b>"
        if u.award_title != title:
            rows.append([k.btn(f"В профиль · {title}",cb=f"award:{rank}",icon="PROFILE",style="primary")])
    if rank+1<len(TITLES):
        goal, name = TITLES[rank+1]
        caption += f"\nДо титула «{name}» осталось выполнить {goal-count} из списка."
    if u.award_title:
        rows.append([k.btn("Убрать титул",cb="award:off")])
    rows.append([k.btn("Профиль",cb="menu:profile",icon="PROFILE"),k.btn("Ещё",cb="menu:more",icon="BACK")])
    return PROFILE_BANNER,caption,k.kb(rows),rank


@router.callback_query((F.data=="menu:achievements") | F.data.regexp(r"^award:([0-3]|off)$"))
async def awards(c):
    async with Session() as s:
        u = await touch_user(s,c.from_user)
        st = await owner_stats(s,u.id)
        if c.data.startswith("award:"):
            _,_,_,rank = awards_screen(u,st)
            key = c.data.split(":")[1]
            if key!="off" and int(key)>rank:
                return await c.answer("Для этого титула пока не хватает достижений.",show_alert=True)
            u.award_title = None if key=="off" else TITLES[int(key)][1]
        await s.commit()
    await show(c,*awards_screen(u,st)[:3])
    await c.answer()


def week_screen(st, enabled):
    text = week_digest(dict(st,top_chat=None))
    text += f"\n\nПо понедельникам · {'включено' if enabled else 'выключено'}"
    rows = [[k.btn("Отключить итоги" if enabled else "Получать по понедельникам",
                   cb="week:off" if enabled else "week:on",icon="NOTIFY",style="primary")],
            [k.btn("Достижения",cb="menu:achievements",icon="ACHIEVEMENTS"),
             k.btn("Ещё",cb="menu:more",icon="BACK")]]
    return BANNER,text,k.kb(rows)


async def week_for(person,action=None):
    async with Session() as s:
        u = await touch_user(s,person)
        if action:
            u.digest_enabled = action=="week:on"
        await s.commit()
        st = await weekly_stats(s,u.id,TZ,include_top=False)
    return week_screen(st,u.digest_enabled)


@router.message(F.chat.type=="private", F.text.lower()==".неделя")
@router.message(Command("week"), F.chat.type=="private")
async def week_command(m):
    await send_photo(m.bot,m.chat.id,*await week_for(m.from_user))


@router.callback_query(F.data.in_({"menu:week","week:on","week:off"}))
async def week(c):
    await show(c,*await week_for(c.from_user,c.data if c.data.startswith("week:") else None))
    await c.answer()


def renewal_screen(u, pct=0):
    until = u.premium_until.replace(tzinfo=timezone.utc).astimezone(TZ)
    end = (u.premium_until+timedelta(days=30)).replace(tzinfo=timezone.utc).astimezone(TZ)
    price = stars_price("month",pct)
    offer = f"Скидка по вашему промокоду · {pct}%\n" if pct else ""
    text = (f"{te('PREMIUM','⭐')} <b>Последние сутки Premium</b>\n\n"
            f"Доступ до {until:%d.%m.%Y, %H:%M} ({TZ}). "
            "Затем просмотр архива и истории правок приостановится.\n\n"
            f"<blockquote>{offer}Ещё 30 дней · {price} Stars\n"
            f"Новый срок при продлении сейчас · {end:%d.%m.%Y}</blockquote>\n\n"
            "Остаток сохранится. Автоматического списания нет.")
    return PAY_BANNER,text,k.kb([
        [k.btn("Продлить на 30 дней",cb="buy:month",icon="PREMIUM",style="primary")],
        [k.btn("Другие тарифы",cb="premium:menu",icon="STARS")],
        [k.btn("Отключить напоминания",cb="renew:off",icon="NOTIFY")]])


@router.callback_query(F.data.in_({"renew:on","renew:off"}))
async def set_reminder(c):
    from ..texts import profile
    async with Session() as s:
        u = await touch_user(s,c.from_user)
        u.renewal_enabled = c.data=="renew:on"
        await s.commit()
    await show(c,PROFILE_BANNER,profile(u),k.profile_kb(u))
    await c.answer("Напоминания включены" if u.renewal_enabled else "Напоминания отключены")


async def scheduled(bot, weekly=False, clock=None):
    t = clock or now()
    local = t.replace(tzinfo=timezone.utc).astimezone(TZ)
    if weekly and (local.weekday()!=0 or not 10<=local.hour<20):
        return
    monday = local.replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc).replace(tzinfo=None)
    conditions = [User.banned.is_not(True)]
    if weekly:
        conditions.extend([User.digest_enabled.is_(True),User.connected.is_(True),
                           or_(User.digest_sent.is_(None),User.digest_sent<monday)])
    else:
        conditions.extend([User.renewal_enabled.is_not(False),User.premium_forever.is_not(True),
                           User.premium_until>t,User.premium_until<=t+timedelta(days=1),
                           or_(User.expiry_notified.is_(None),User.expiry_notified!=User.premium_until)])
    async with Session() as s:
        ids = (await s.scalars(select(User.id).where(*conditions))).all()
    for uid in ids:
        async with Session() as s:
            u = await s.scalar(select(User).where(User.id==uid,*conditions))
            if not u:
                continue
            if weekly:
                st = await weekly_stats(s,uid,TZ,now_utc=monday-timedelta(microseconds=1),include_top=False)
                screen = week_screen(st,True) if st["saved"] or st["deleted"] or st["edits"] else None
                claim = update(User).where(User.id==uid,*conditions).values(digest_sent=monday)
            else:
                promo = await active_promo(s,uid)
                screen = renewal_screen(u,promo.percent if promo else 0)
                claim = update(User).where(User.id==uid,*conditions,User.premium_until==u.premium_until).values(expiry_notified=u.premium_until)
            result = await s.execute(claim.execution_options(synchronize_session=False))
            await s.commit()
        if result.rowcount!=1 or not screen:
            continue
        try:
            await send_photo(bot,uid,*screen)
        except Exception:
            log.exception("не удалось отправить уведомление %s",uid)
        await asyncio.sleep(.075)
