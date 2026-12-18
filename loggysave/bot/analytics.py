"""Админские отчёты. В базе время UTC без tzinfo, границы дней задаёт TZ."""
from datetime import timedelta, timezone
from html import escape
import re

from sqlalchemy import case, func, or_, select

from .config import TZ
from .db import Payment, User, SavedMessage, now
from .emoji import te

PERIODS = {1: "Сегодня", 7: "7 дней", 30: "30 дней", 0: "Всё время"}


def source_tag(tag):
    return tag.lower() if re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", tag or "") else None


def day_start(t, days):
    local = t.replace(tzinfo=timezone.utc).astimezone(TZ)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days-1)
    return start.astimezone(timezone.utc).replace(tzinfo=None)


def rate(n, total):
    return f"{100*n/total:.1f}%".replace(".", ",") if total else "—"


def tally(condition):
    return func.count(case((condition, 1)))


async def payments(s, *conditions):
    query = select(Payment.currency, func.count(), func.sum(Payment.amount)).where(
        Payment.status == "paid", *conditions).group_by(Payment.currency).order_by(Payment.currency)
    return (await s.execute(query)).all()


def money(rows):
    amounts = []
    for currency, count, value in rows:
        number = f"{value:,.2f}".replace(",", " ").replace(".", ",").removesuffix(",00")
        unit = {"XTR": "Stars", "USD": "USD", "RUB": "₽"}.get(currency, escape(currency))
        amounts.append(f"{number} {unit} ({count})")
    return " · ".join(amounts) or "Нет оплат"


async def overview(s, t=None):
    t = t or now()
    active = or_(User.premium_forever.is_(True), User.premium_until > t)
    buyers = select(Payment.user_id).where(Payment.status == "paid").distinct()
    total, connected, premium, paid, blocked, legacy = (await s.execute(select(
        func.count(User.id), tally(User.connected.is_(True)), tally(active),
        tally(User.id.in_(buyers)), tally(User.banned.is_(True)),
        tally(User.trial_used.is_(True) & User.trial_started_at.is_(None))
    ))).one()
    saved, deleted = (await s.execute(select(func.count(SavedMessage.id), func.count(SavedMessage.deleted_at)))).one()
    return (f"{te('STATS','📊')} <b>FoxySave · Обзор</b>\n\n"
            f"<b>{total}</b> пользователей · {connected} подключено\n"
            f"Сейчас с Premium · <b>{premium}</b> ({rate(premium,total)})\n"
            f"Покупали · <b>{paid}</b> ({rate(paid,total)})\nЗаблокировано · {blocked}\n\n"
            f"Сохранено сообщений · {saved}\nИз них удалено · {deleted}\n\n"
            f"<b>Оплаты за всё время</b>\n{money(await payments(s))}\n\n"
            "Premium включает пробный и подаренный доступ. Платежи со статусом возврата исключены."
            + (f"\n\nПробных периодов без даты начала · {legacy}. В конверсию они не входят." if legacy else ""))


async def report(s, days, t=None):
    t = t or now()
    since = day_start(t, days) if days else None

    def period(col):
        return col.between(since, t) if since else col <= t

    users, connected = (await s.execute(select(func.count(User.id), tally(User.connected.is_(True)))
                                       .where(period(User.created_at)))).one()
    converted = select(Payment.id).where(Payment.user_id == User.id, Payment.status == "paid",
        Payment.gift_to.is_(None), Payment.paid_at >= User.trial_started_at, Payment.paid_at <= t).exists()
    trials, paid = (await s.execute(select(func.count(User.id), tally(converted))
                                   .where(period(User.trial_started_at)))).one()
    rows = await payments(s, period(Payment.paid_at) if since else True)
    buyers = await s.scalar(select(func.count(func.distinct(Payment.user_id))).where(
        Payment.status == "paid", period(Payment.paid_at) if since else True))
    local = t.replace(tzinfo=timezone.utc).astimezone(TZ)
    title = PERIODS[days] + (f" · {since.replace(tzinfo=timezone.utc).astimezone(TZ):%d.%m}–{local:%d.%m}" if days>1 else "")
    return (f"{te('STATS','📊')} <b>{title}</b>\nНа {local:%d.%m, %H:%M} · {TZ}\n\n"
            f"<b>Регистрации</b> · {users}\nИз них подключены сейчас · {connected} ({rate(connected,users)})\n\n"
            f"<b>Пробный Premium → покупка</b>\nНачали · {trials}   Оплатили · {paid}\n"
            f"Конверсия · <b>{rate(paid,trials)}</b>\n"
            "Среди начавших за период учтены покупки после старта. Часть пробных периодов ещё идёт.\n\n"
            f"<b>Выручка до комиссий</b>\n{money(rows)}\nПокупателей · {buyers}\n"
            "В скобках число платежей. Возвраты исключены.")


async def sources(s, days, page=0, t=None):
    t = t or now()
    label = case((User.referred_by.is_not(None), "Приглашения"),
                 (User.source_tag.is_not(None), User.source_tag), else_="Без метки")
    buyers = select(Payment.user_id).where(Payment.status == "paid").distinct()
    q = select(label.label("channel"), func.count(User.id).label("total"),
               tally(User.connected.is_(True)), tally(User.id.in_(buyers)))
    if days:
        q = q.where(User.created_at.between(day_start(t,days), t))
    rows = (await s.execute(q.group_by(label).order_by(func.count(User.id).desc(), label)
                            .offset(page*10).limit(11))).all()
    lines = [f"<b>{escape(name)}</b>\n{n} · {connected} · {paid} ({rate(paid,n)})" for name,n,connected,paid in rows[:10]]
    return (f"{te('PROMO','🎟')} <b>Источники · {PERIODS[days]}</b>\n\n"
            "Новые пользователи · подключены сейчас · покупали (% от новых)\n\n"
            + ("\n\n".join(lines) or "Нет регистраций за этот период.")
            + "\n\nМетка сохраняется при первой регистрации. Старые регистрации без известного источника входят в «Без метки».", len(rows)>10)
