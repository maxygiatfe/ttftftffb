"""Цены, промокоды и активация Premium после оплаты (общая логика для Stars и крипты)."""
import logging
from datetime import timedelta

from aiogram import Bot
from sqlalchemy import func, or_, select, update

from . import crypto, keyboards as k
from .config import ADMIN_IDS, PRICES_USD
from .db import PLANS, Payment, Promo, Session, User, UserPromo, grant_premium, now
from .emoji import te
from .maintenance import supervised

CRYPTO_LOOKBACK = timedelta(days=7)  # счёт живёт час, но бот мог лежать: сверяем неделю, чтобы не потерять оплату

log = logging.getLogger(__name__)

# латиница, похожая на кириллицу: «HG2027» и «НГ2027» считаем одним кодом
_LOOKALIKE = str.maketrans("ABEKMHOPCTX", "АВЕКМНОРСТХ")


def norm_code(code: str) -> str:
    return code.strip().upper().translate(_LOOKALIKE)


def stars_price(plan: str, pct: int = 0) -> int:
    return max(1, round(PLANS[plan][2] * (100 - pct) / 100))


def usd_price(plan: str, pct: int = 0) -> float:
    return max(0.1, round(PRICES_USD[plan] * (100 - pct) / 100, 2))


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
        res = await s.execute(
            update(Payment).where(Payment.id == payment_id, Payment.status == "pending")
            .values(status="paid", paid_at=now())
        )
        if res.rowcount != 1:  # уже обработан другим вызовом
            await s.rollback()
            return False
        p = await s.get(Payment, payment_id)
        u = await s.get(User, p.user_id)
        if u is None:
            u = User(id=p.user_id)
            s.add(u)
        grant_premium(u, p.plan)
        if p.promo_code:
            promo_problem = not await consume_promo(s, p)
            up = await s.get(UserPromo, p.user_id)
            if up and up.code == p.promo_code:
                await s.delete(up)
        await s.commit()

    title = PLANS[p.plan][0]
    try:
        await bot.send_message(
            p.user_id,
            f"{te('GIFT', '🎉')} <b>Premium активирован</b>\n\nТариф: {title}\n{u.premium_label}",
            reply_markup=k.kb([[k.btn("Открыть панель", cb="menu:main", style="success", icon="PREMIUM")]]),
        )
    except Exception:
        log.exception("не удалось отправить подтверждение оплаты")
    amount = f"{int(p.amount)} ⭐" if p.method == "stars" else f"${p.amount:.2f}"
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, f"💰 Оплата: {p.user_id} · {title} · {amount} ({p.method})"
                                   + (f" · промо {p.promo_code}" if p.promo_code else "")
                                   + ("\n⚠️ Промокод уже был использован или лимит исчерпан: скидка прошла повторно." if promo_problem else ""))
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
