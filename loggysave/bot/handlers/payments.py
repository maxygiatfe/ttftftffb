"""Покупка Premium: Telegram Stars, CryptoBot, RollyPay (рубли), промокоды."""
import html
import logging

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, LabeledPrice, Message, PreCheckoutQuery

from .. import crypto, keyboards as k, rollypay
from ..config import BANNER, BOT_USERNAME, CRYPTO_TOKEN, ROLLYPAY_ENABLED
from ..db import PLANS, Payment, Session, UserPromo
from ..media import show
from ..maintenance import alert_admins
from ..shop import (activate, active_promo, check_crypto, check_promo, check_rollypay, expire_stale_promo_payments,
                    make_order_id, rub_price, stars_price, usd_price)

router = Router()
log = logging.getLogger(__name__)


class PromoForm(StatesGroup):
    code = State()


def method_kb(plan: str):
    rows = [[k.btn("Telegram Stars", cb=f"pay:stars:{plan}", style="primary", icon="STARS")]]
    if ROLLYPAY_ENABLED:
        rows.append([k.btn("💳 Рубли: СБП, карта, крипта", cb=f"pay:rolly:{plan}", style="primary")])
    if CRYPTO_TOKEN:
        rows.append([k.btn("💎 Криптовалюта (CryptoBot)", cb=f"pay:crypto:{plan}", style="primary")])
    rows.append([k.btn("Назад", cb="premium:menu", style="danger", icon="BACK")])
    return k.kb(rows)


def plan_text(plan: str, pct: int, code: str | None) -> str:
    title, _days, base_stars = PLANS[plan]
    stars = stars_price(plan, pct)
    lines = [f"<b>Тариф: {title}</b>\n"]
    if pct:
        lines.append(f"⭐ <s>{base_stars}</s> → <b>{stars}</b> (−{pct}%, промокод {html.escape(code)})")
    else:
        lines.append(f"⭐ <b>{stars}</b> звёзд")
    if ROLLYPAY_ENABLED:
        lines.append(f"💳 Рублями: <b>{rub_price(plan, pct)} ₽</b>")
    if CRYPTO_TOKEN:
        lines.append(f"💎 В крипте: <b>${usd_price(plan, pct):.2f}</b>")
    lines.append("\nВыберите способ оплаты:")
    return "\n".join(lines)


async def create_payment(user_id: int, plan: str, method: str):
    """-> (payment_id, сумма) с учётом промокода."""
    async with Session() as s:
        promo = await active_promo(s, user_id)
        pct = promo.percent if promo else 0
        if method == "stars":
            amount, currency = float(stars_price(plan, pct)), "XTR"
        elif method == "rollypay":
            amount, currency = float(rub_price(plan, pct)), "RUB"
        else:
            amount, currency = usd_price(plan, pct), "USD"
        p = Payment(user_id=user_id, plan=plan, method=method, amount=amount, currency=currency,
                    promo_code=promo.code if promo else None)
        s.add(p)
        await s.flush()
        pid = p.id
        if promo:
            await expire_stale_promo_payments(s, user_id, pid)
        await s.commit()
    return pid, amount


# ───────────── выбор тарифа ─────────────

@router.callback_query(F.data.startswith("buy:"))
async def choose_method(c: CallbackQuery):
    plan = c.data.split(":")[1]
    if plan not in PLANS:
        return await c.answer()
    async with Session() as s:
        promo = await active_promo(s, c.from_user.id)
    await show(c, BANNER, plan_text(plan, promo.percent if promo else 0, promo.code if promo else None), method_kb(plan))
    await c.answer()


# ───────────── Stars ─────────────

@router.callback_query(F.data.startswith("pay:stars:"))
async def pay_stars(c: CallbackQuery, bot: Bot):
    plan = c.data.split(":")[2]
    if plan not in PLANS:
        return await c.answer()
    pid, stars = await create_payment(c.from_user.id, plan, "stars")
    title = PLANS[plan][0]
    await bot.send_invoice(
        chat_id=c.from_user.id,
        title=f"Premium: {title}",
        description="Доступ ко всем функциям LoggySave",
        payload=f"pay:{pid}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=f"Premium {title}", amount=int(stars))],
    )
    await c.answer()


@router.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery):
    ok = False
    try:
        pid = int(q.invoice_payload.split(":")[1])
        async with Session() as s:
            p = await s.get(Payment, pid)
            ok = bool(p and p.status == "pending" and p.method == "stars"
                      and p.user_id == q.from_user.id and q.total_amount == int(p.amount))
    except Exception:
        log.exception("pre_checkout")
    if ok:
        await q.answer(ok=True)
    else:
        await q.answer(ok=False, error_message="Счёт устарел. Создайте новый в меню Premium.")


@router.message(F.successful_payment)
async def stars_paid(m: Message, bot: Bot):
    sp = m.successful_payment
    try:
        pid = int(sp.invoice_payload.split(":")[1])
    except Exception:
        return log.error("неизвестный payload оплаты: %s", sp.invoice_payload)
    async with Session() as s:
        p = await s.get(Payment, pid)
        if p is None:
            return log.error("платёж %s не найден", pid)
        if p.user_id != m.from_user.id or int(p.amount) != sp.total_amount or p.method != "stars":
            log.error("платёж %s: не совпали пользователь или сумма", pid)
            await alert_admins(bot, f"pay-mismatch:{pid}",
                               f"⚠️ Оплата Stars не совпала со счётом #{pid}: от {m.from_user.id}, {sp.total_amount} ⭐. "
                               f"Premium не выдан, разберитесь вручную (charge id: {sp.telegram_payment_charge_id}).", cooldown=0)
            return
        p.external_id = sp.telegram_payment_charge_id  # нужен для возврата звёзд
        await s.commit()
    await activate(bot, pid)


# ───────────── RollyPay (рубли) ─────────────

@router.callback_query(F.data.startswith("pay:rolly:"))
async def pay_rolly(c: CallbackQuery):
    plan = c.data.split(":")[2]
    if not ROLLYPAY_ENABLED or plan not in PLANS:
        return await c.answer("Оплата рублями пока недоступна", show_alert=True)
    pid, rub = await create_payment(c.from_user.id, plan, "rollypay")
    try:
        res = await rollypay.create_payment(
            rub, make_order_id(pid), f"LoggySave Premium: {PLANS[plan][0]}",
            redirect_url=f"https://t.me/{BOT_USERNAME}", metadata={"payment_id": pid, "user_id": c.from_user.id},
        )
        pay_url, rp_id = res["pay_url"], res["payment_id"]
    except Exception:
        log.exception("RollyPay: не удалось создать платёж")
        async with Session() as s:  # счёт не создан: не оставляем висеть
            p = await s.get(Payment, pid)
            p.status = "expired"
            await s.commit()
        return await c.answer("Не удалось создать счёт. Попробуйте позже или выберите другой способ.", show_alert=True)
    async with Session() as s:
        p = await s.get(Payment, pid)
        p.external_id = rp_id
        await s.commit()
    await c.message.answer(
        f"💳 <b>Счёт на {rub:.0f} ₽</b>\nТариф: {PLANS[plan][0]}\n\n"
        "Оплатите по ссылке (СБП, карта или крипта). Premium включится сам, обычно в течение минуты. "
        "Счёт действует около 30 минут. Если Premium не появился после оплаты, нажмите «Проверить оплату».",
        reply_markup=k.kb([
            [k.btn("Оплатить", url=pay_url, style="success")],
            [k.btn("Проверить оплату", cb=f"chk:{pid}", style="primary")],
        ]),
    )
    await c.answer()


# ───────────── Крипта ─────────────

@router.callback_query(F.data.startswith("pay:crypto:"))
async def pay_crypto(c: CallbackQuery):
    plan = c.data.split(":")[2]
    if not CRYPTO_TOKEN or plan not in PLANS:
        return await c.answer("Оплата криптой пока недоступна", show_alert=True)
    pid, usd = await create_payment(c.from_user.id, plan, "crypto")
    try:
        inv = await crypto.create_invoice(usd, f"LoggySave Premium: {PLANS[plan][0]}", str(pid))
    except Exception:
        log.exception("createInvoice")
        return await c.answer("Не удалось создать счёт. Попробуйте позже.", show_alert=True)
    async with Session() as s:
        p = await s.get(Payment, pid)
        p.external_id = str(inv["invoice_id"])
        await s.commit()
    url = inv.get("bot_invoice_url") or inv.get("pay_url")
    await c.message.answer(
        f"💎 <b>Счёт на ${usd:.2f}</b>\nТариф: {PLANS[plan][0]}\n\n"
        "Оплатите в CryptoBot, Premium включится сам в течение минуты. Счёт действует час.",
        reply_markup=k.kb([
            [k.btn("Оплатить", url=url, style="success")],
            [k.btn("Проверить оплату", cb=f"chk:{pid}", style="primary")],
        ]),
    )
    await c.answer()


@router.callback_query(F.data.startswith("chk:"))
async def check_payment(c: CallbackQuery, bot: Bot):
    pid = int(c.data.split(":")[1])
    async with Session() as s:
        p = await s.get(Payment, pid)
    if p is None or p.user_id != c.from_user.id:
        return await c.answer("Платёж не найден", show_alert=True)
    if p.status == "paid":
        return await c.answer("Оплата уже получена, Premium активен", show_alert=True)
    try:
        ok = await (check_rollypay if p.method == "rollypay" else check_crypto)(bot, only_id=pid)
    except Exception:
        log.exception("проверка оплаты")
        return await c.answer("Не удалось проверить оплату. Попробуйте позже.", show_alert=True)
    if not ok:
        await c.answer("Оплата пока не найдена. Подождите минуту и нажмите снова.", show_alert=True)
    else:
        await c.answer()


# ───────────── Промокоды ─────────────

@router.callback_query(F.data == "promo")
async def promo_ask(c: CallbackQuery, state: FSMContext):
    await state.set_state(PromoForm.code)
    await c.message.answer(
        "Пришлите промокод одним сообщением.",
        reply_markup=k.kb([[k.btn("Отмена", cb="promo:cancel", style="danger", icon="BACK")]]),
    )
    await c.answer()


@router.callback_query(F.data == "promo:cancel")
async def promo_cancel(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await c.message.delete()
    await c.answer()


@router.message(PromoForm.code, F.text, ~F.text.startswith("/"))
async def promo_set(m: Message, state: FSMContext):
    await state.clear()
    async with Session() as s:
        promo, reason = await check_promo(s, m.from_user.id, m.text)
        if promo:
            up = await s.get(UserPromo, m.from_user.id)
            if up:
                up.code = promo.code
            else:
                s.add(UserPromo(user_id=m.from_user.id, code=promo.code))
            await s.commit()
    if not promo:
        return await m.answer(f"{reason} Проверьте код и попробуйте ещё раз.",
                              reply_markup=k.kb([[k.btn("Назад", cb="premium:menu", style="danger", icon="BACK")]]))
    await m.answer(
        f"🎟 Промокод <b>{html.escape(promo.code)}</b> применён: скидка {promo.percent}%.",
        reply_markup=k.kb([[k.btn("Выбрать тариф", cb="premium:menu", style="success", icon="PREMIUM")]]),
    )
