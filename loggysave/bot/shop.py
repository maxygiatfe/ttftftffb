"""Цены, промокоды и активация Premium после оплаты (общая логика для Stars и крипты)."""
import logging
import re
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from aiogram import Bot
from sqlalchemy import case, func, or_, select, update

from . import crypto, keyboards as k, rollypay
from .config import ADMIN_IDS, BOT_USERNAME, REF_BONUS_DAYS, ROLLYPAY_TEST, TRIAL_DAYS
from .db import PLANS, Payment, Promo, Session, User, UserPromo, grant_days, grant_premium, now, revoke_plan
from .emoji import te
from .maintenance import alert_admins, supervised
from .pricing import rub_price, stars_price, usd_price  # noqa: F401 (используются снаружи через shop)

CRYPTO_LOOKBACK = timedelta(days=7)  # счёт живёт час, но бот мог лежать: сверяем неделю, чтобы не потерять оплату

log = logging.getLogger(__name__)

# латиница, похожая на кириллицу: «HG2027» и «НГ2027» считаем одним кодом
_LOOKALIKE = str.maketrans("ABEKMHOPCTX", "АВЕКМНОРСТХ")


def norm_code(code: str) -> str:
    return code.strip().upper().translate(_LOOKALIKE)


async def seed_promos() -> None:
    async with Session() as s:
        if await s.get(Promo, norm_code("НГ2027")) is None:
            s.add(Promo(code=norm_code("НГ2027"), percent=27, max_uses=0, used=0, active=True))
            await s.commit()


async def check_promo(s, user_id: int, code: str) -> tuple[Promo | None, str]:
    """-> (промокод, причина отказа)"""
    p = await s.get(Promo, norm_code(code))
    if p is None or not p.active:
        return None, "Такого промокода нет."
    if p.max_uses and p.used >= p.max_uses:
        return None, "Лимит использований промокода исчерпан."
    done = await s.scalar(
        select(func.count()).select_from(Payment).where(
            Payment.user_id == user_id, Payment.promo_code == p.code, Payment.status == "paid"
        )
    )
    if done:
        return None, "Вы уже использовали этот промокод."
    return p, ""


async def active_promo(s, user_id: int) -> Promo | None:
    up = await s.get(UserPromo, user_id)
    if up is None:
        return None
    p, _ = await check_promo(s, user_id, up.code)
    return p


# ───────────── пробный период ─────────────

def can_trial(u: User | None) -> bool:
    """Пробный период один раз на аккаунт и только тем, у кого Premium ещё никогда не было."""
    return bool(
        TRIAL_DAYS > 0 and u is not None and not u.trial_used and not u.is_premium
        and u.premium_until is None and not u.premium_forever
    )


async def start_trial(s, uid: int) -> User | None:
    """Включает пробный период. Возвращает пользователя или None, если он не положен. Коммитит вызывающий."""
    u = await s.scalar(select(User).where(User.id == uid).with_for_update())
    if not can_trial(u) or u.banned:
        return None
    u.trial_used = True
    u.trial_started_at = now()
    grant_days(u, TRIAL_DAYS)
    return u


# ───────────── рефералка ─────────────

def ref_link(uid: int) -> str:
    return f"https://t.me/{BOT_USERNAME}?start=ref_{uid}"


async def ref_stats(s, uid: int) -> dict:
    invited, paid, days, known = (await s.execute(
        select(func.count(User.id), func.count(case((User.ref_rewarded.is_(True), 1))),
               func.sum(User.ref_reward_days), func.count(User.ref_reward_days))
        .where(User.referred_by == uid)
    )).one()
    return {"invited": invited, "paid": paid, "bonus_days": days or 0, "legacy": paid - known}


async def referral_history(s, uid: int, offset: int = 0, limit: int = 20) -> dict:
    """Возвращает только дату и дни бонуса, без данных приглашённых."""
    rows = (await s.execute(
        select(User.ref_reward_at, User.ref_reward_days)
        .where(User.referred_by == uid, User.ref_rewarded.is_(True),
               User.ref_reward_at.is_not(None), User.ref_reward_days.is_not(None))
        .order_by(User.ref_reward_at.desc(), User.id.desc()).offset(offset).limit(limit + 1)
    )).all()
    return {"items": [{"date": date.isoformat() + "Z", "days": days}
                      for date, days in rows[:limit]],
            "next": offset + limit if len(rows) > limit else None}


async def expire_stale_promo_payments(s, user_id: int, keep_id: int) -> None:
    """Новый счёт с промокодом отменяет старые неоплаченные счета Stars с промокодом: иначе одну скидку можно
    оплатить несколько раз. Крипто-счета не трогаем (их могли уже оплатить), их ловит проверка в activate()."""
    await s.execute(
        update(Payment).where(
            Payment.user_id == user_id, Payment.status == "pending", Payment.method == "stars",
            Payment.promo_code.is_not(None), Payment.id != keep_id,
        ).values(status="expired")
    )


async def consume_promo(s, p: Payment) -> bool:
    """Списывает использование промокода при оплате. False, если скидка уже была использована этим человеком
    или лимит исчерпан (деньги уже получены, Premium выдаём, но админа предупреждаем)."""
    again = await s.scalar(
        select(func.count()).select_from(Payment).where(
            Payment.user_id == p.user_id, Payment.promo_code == p.promo_code,
            Payment.status == "paid", Payment.id != p.id,
        )
    )
    if again:
        return False
    res = await s.execute(
        update(Promo).where(
            Promo.code == p.promo_code, or_(Promo.max_uses == 0, Promo.used < Promo.max_uses)
        ).values(used=Promo.used + 1)
    )
    return res.rowcount == 1


async def activate(bot: Bot, payment_id: int) -> bool:
    """Помечает платёж оплаченным и выдаёт Premium. Безопасно вызывать повторно."""
    promo_problem = False
    async with Session() as s:
        # Блокируем платёж и затем пользователей в одинаковом порядке: разные
        # оплаты одного владельца/пригласившего не должны терять продления.
        p = await s.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
        if p is None or p.status != "pending":
            return False
        referred_by = await s.scalar(select(User.referred_by).where(User.id == p.user_id))
        user_ids = sorted({p.user_id, p.gift_to or p.user_id, *([referred_by] if referred_by else [])})
        users = {u.id: u for u in (await s.execute(
            select(User).where(User.id.in_(user_ids)).order_by(User.id).with_for_update()
        )).scalars()}
        res = await s.execute(
            update(Payment).where(Payment.id == payment_id, Payment.status == "pending")
            .values(status="paid", paid_at=now())
        )
        if res.rowcount != 1:  # уже обработан другим вызовом
            await s.rollback()
            return False
        p = await s.get(Payment, payment_id)
        u = users.get(p.gift_to or p.user_id)
        if u is None:
            u = User(id=p.gift_to or p.user_id)
            s.add(u)
        grant_premium(u, p.plan)
        if p.gift_to:
            p.gift_end = u.premium_until
        inviter = None
        if not p.gift_to and REF_BONUS_DAYS > 0 and u.referred_by and not u.ref_rewarded:
            inviter = users.get(u.referred_by)
            if inviter is not None:
                grant_days(inviter, REF_BONUS_DAYS)
                u.ref_rewarded = True
                u.ref_reward_days = REF_BONUS_DAYS
                u.ref_reward_at = p.paid_at
        if p.promo_code:
            promo_problem = not await consume_promo(s, p)
            up = await s.get(UserPromo, p.user_id)
            if up and up.code == p.promo_code:
                await s.delete(up)
        await s.commit()

    if inviter is not None:
        try:
            await bot.send_message(
                inviter.id,
                f"{te('GIFT', '🎁')} <b>Ваш приглашённый оформил Premium</b>\n\nВам начислено {REF_BONUS_DAYS} дн. Premium. {inviter.premium_label}.",
            )
        except Exception:
            pass
    title = PLANS[p.plan][0]
    try:
        await bot.send_message(
            u.id,
            (f"{te('GIFT','🎁')} <b>Вам подарили Foxy Premium!</b>" if p.gift_to else
             f"{te('PREMIUM','⭐')} <b>Premium активирован</b>") + f"\n\nТариф: {title}\n{u.premium_label}",
            reply_markup=k.kb([[k.btn("Открыть панель", cb="menu:main", style="success", icon="PREMIUM")]]),
        )
    except Exception:
        log.exception("не удалось отправить подтверждение оплаты")
    if p.gift_to:
        try:
            await bot.send_message(p.user_id,f"{te('GIFT','🎁')} Подарок активирован · {title}. Платёж #{p.id}.")
        except Exception:
            log.exception("не удалось подтвердить подарок")
    amount = (f"{int(p.amount)} {te('STARS', '⭐')}" if p.method == "stars"
              else f"{p.amount:.0f} ₽" if p.currency == "RUB" else f"${p.amount:.2f}")
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, f"{te('STARS', '💰')} Оплата: {p.user_id} · {title} · {amount} ({p.method})"
                                   + (f" · промо {p.promo_code}" if p.promo_code else "")
                                    + (f"\n{te('WARN', '⚠️')} Промокод уже был использован или лимит исчерпан: скидка прошла повторно." if promo_problem else ""))
        except Exception:
            pass
    return True


async def check_crypto(bot: Bot, only_id: int | None = None) -> bool:
    """Сверяет неоплаченные крипто-счета с Crypto Pay. True, если что-то активировали."""
    async with Session() as s:
        q = select(Payment).where(
            Payment.method == "crypto", Payment.status == "pending", Payment.external_id.is_not(None),
            Payment.created_at > now() - CRYPTO_LOOKBACK,
        )
        if only_id:
            q = q.where(Payment.id == only_id)
        pays = list((await s.execute(q)).scalars().all())
    if not pays:
        return False
    status: dict[str, str | None] = {}
    for i in range(0, len(pays), 100):  # Crypto Pay отдаёт ограниченное число счетов за запрос
        items = await crypto.get_invoices([p.external_id for p in pays[i:i + 100]])
        status.update({str(it["invoice_id"]): it.get("status") for it in items})
    activated = False
    for p in pays:
        st = status.get(p.external_id)
        if st == "paid":
            activated |= await activate(bot, p.id)
        elif st == "expired":
            async with Session() as s:
                await s.execute(update(Payment).where(Payment.id == p.id, Payment.status == "pending").values(status="expired"))
                await s.commit()
    return activated


async def crypto_watcher(bot: Bot) -> None:
    await supervised(bot, "проверка крипто-платежей", lambda: check_crypto(bot), 15)


# ───────────── RollyPay (рубли) ─────────────

ROLLY_PENDING_DAYS = 3


def make_order_id(pid: int) -> str:
    """lg<id платежа>-<случайный хвост>: хвост защищает от повторов order_id, если база когда-нибудь сбросится."""
    return f"lg{pid}-{uuid.uuid4().hex[:8]}"


def parse_order_id(order_id: str | None) -> int | None:
    m = re.fullmatch(r"lg(\d+)-[0-9a-f]{8}", order_id or "")
    return int(m.group(1)) if m else None


def revoke_purchase(u, p):
    if not p.gift_to:
        return revoke_plan(u,p.plan)
    # Не вычитаем уже использованное время из последующих продлений.
    t = now()
    if p.gift_end and u.premium_until and p.gift_end > t:
        remainder = min(timedelta(days=PLANS[p.plan][1]), p.gift_end-t)
        u.premium_until -= remainder
        if u.premium_until <= t:
            u.premium_until = None


async def reverse_payment(bot: Bot, pid: int, why: str) -> None:
    """Возврат или чарджбек оплаченного платежа: снимаем оплаченный срок и сообщаем админам. Безопасно вызывать повторно."""
    async with Session() as s:
        res = await s.execute(update(Payment).where(Payment.id == pid, Payment.status == "paid").values(status="refunded"))
        if res.rowcount != 1:
            await s.rollback()
            return
        p = await s.get(Payment, pid)
        u = await s.scalar(select(User).where(User.id == (p.gift_to or p.user_id)).with_for_update())
        if u and p.plan in PLANS:
            revoke_purchase(u, p)
        await s.commit()
    try:
        await bot.send_message(p.user_id, "Платёж возвращён, оплаченный им срок Premium снят.")
    except Exception:
        pass
    await alert_admins(bot, f"reverse:{pid}", f"↩️ RollyPay: {why} по платежу #{pid} (пользователь {p.user_id}). Срок Premium снят.", cooldown=0)


async def apply_rollypay_status(bot: Bot, pid: int, status: str) -> bool:
    """Приводит наш платёж в соответствие со статусом в RollyPay. True, если активировали Premium."""
    if status == "paid":
        async with Session() as s:  # поздняя оплата: платёж мог уже истечь у нас
            await s.execute(update(Payment).where(Payment.id == pid, Payment.status == "expired").values(status="pending"))
            await s.commit()
        return await activate(bot, pid)
    if status in ("expired", "canceled"):
        async with Session() as s:
            await s.execute(update(Payment).where(Payment.id == pid, Payment.status == "pending").values(status="expired"))
            await s.commit()
        return False
    if status in ("refunded", "chargeback"):
        await reverse_payment(bot, pid, "возврат" if status == "refunded" else "чарджбек")
    return False


async def _notify_underpaid(bot: Bot, p: Payment, ev: dict) -> None:
    cp = ev.get("crypto_paid") or {}
    try:
        await bot.send_message(
            p.user_id,
            f"{te('WARN', '⚠️')} Пришла только часть суммы.\n"
            f"Осталось доплатить: {cp.get('crypto_remaining', '?')} {cp.get('crypto_currency', '')}"
            f" (≈ {cp.get('remaining', '?')} ₽) до {cp.get('top_up_until', 'конца срока')}.\n"
            "Доплачивать нужно на тот же адрес. Premium включится после полной оплаты.",
        )
    except Exception:
        pass


async def process_rollypay_event(bot: Bot, ev: dict) -> str:
    """Обрабатывает проверенный по подписи вебхук. Исключение = ответ 500, и RollyPay повторит доставку.
    Возвращает короткую пометку для лога."""
    if ev.get("test") and not ROLLYPAY_TEST:
        return "тестовый колбэк проигнорирован"
    pid = parse_order_id(ev.get("order_id"))
    status, rp_id = ev.get("status"), ev.get("payment_id")
    if pid is None:
        log.warning("RollyPay: неизвестный order_id %r", ev.get("order_id"))
        return "неизвестный order_id"
    async with Session() as s:
        p = await s.get(Payment, pid)
    if p is None or p.method != "rollypay":
        log.warning("RollyPay: платёж %s не найден", pid)
        return "платёж не найден"
    if not isinstance(rp_id, str) or not rp_id or (p.external_id and p.external_id != rp_id):
        await alert_admins(bot, f"rp-mismatch:{pid}", f"⚠️ RollyPay: payment_id не совпал со счётом #{pid} ({rp_id}). Разберитесь вручную.", cooldown=0)
        return "payment_id не совпал"

    if ev.get("event_type") == "payment.underpaid":
        await _notify_underpaid(bot, p, ev)
        return "недоплата"

    if status == "paid":
        try:
            same = (ev.get("currency") == "RUB"
                    and abs(Decimal(str(ev.get("amount"))) - Decimal(str(round(p.amount, 2)))) < Decimal("0.01"))
        except InvalidOperation:
            same = False
        if not same:
            await alert_admins(bot, f"rp-amount:{pid}",
                               f"⚠️ RollyPay: сумма оплаты не совпала со счётом #{pid} (пришло {ev.get('amount')} {ev.get('currency')}, ждали {p.amount:.2f} RUB). "
                               "Premium не выдан.", cooldown=0)
            return "сумма не совпала"
        # подтверждаем статус отдельным запросом к API (если он недоступен, вебхук получит 500 и придёт повторно)
        remote = await rollypay.get_payment(rp_id)
        if (remote.get("status") != "paid" or remote.get("order_id") != ev.get("order_id")
                or not remote_matches_payment(remote, p)):
            await alert_admins(bot, f"rp-unconfirmed:{pid}", f"⚠️ RollyPay: вебхук об оплате #{pid} не подтвердился запросом к API.", cooldown=0)
            return "не подтверждено API"

    if p.external_id is None and rp_id:
        async with Session() as s:
            await s.execute(update(Payment).where(Payment.id == pid, Payment.external_id.is_(None)).values(external_id=rp_id))
            await s.commit()
    await apply_rollypay_status(bot, pid, status)
    return f"статус {status}"


def remote_matches_payment(remote: dict, payment: Payment) -> bool:
    """Статуса paid недостаточно: сверяем сумму, валюту, режим и наш номер счёта."""
    try:
        amount = Decimal(str(remote.get("amount")))
        expected = Decimal(str(payment.amount)).quantize(Decimal("0.01"))
        return bool(
            amount.is_finite() and amount == expected
            and remote.get("currency", remote.get("payment_currency")) == payment.currency
            and parse_order_id(remote.get("order_id")) == payment.id
            and (not remote.get("test") or ROLLYPAY_TEST)
        )
    except (InvalidOperation, TypeError, ValueError):
        return False


async def check_rollypay(bot: Bot, only_id: int | None = None) -> bool:
    """Опрашивает RollyPay по неоплаченным счетам: подстраховка на случай, если вебхук не настроен или не дошёл."""
    async with Session() as s:
        q = select(Payment).where(
            Payment.method == "rollypay", Payment.status == "pending", Payment.external_id.is_not(None),
            Payment.created_at > now() - timedelta(days=ROLLY_PENDING_DAYS),
        )
        if only_id:
            q = q.where(Payment.id == only_id)
        pays = list((await s.execute(q.order_by(Payment.id.desc()).limit(50))).scalars().all())
    activated = False
    for p in pays:
        try:
            remote = await rollypay.get_payment(p.external_id)
            if remote.get("status") == "paid" and not remote_matches_payment(remote, p):
                await alert_admins(bot, f"rp-amount:{p.id}", f"⚠️ RollyPay: данные оплаты #{p.id} не совпали со счётом. Premium не выдан.")
                continue
            if remote.get("status") in ("paid", "expired", "canceled"):
                activated |= await apply_rollypay_status(bot, p.id, remote["status"])
        except Exception:
            if only_id:
                raise
            log.exception("RollyPay: не удалось проверить платёж %s", p.id)
    return activated


async def rollypay_watcher(bot: Bot) -> None:
    await supervised(bot, "проверка платежей RollyPay", lambda: check_rollypay(bot), 60)
