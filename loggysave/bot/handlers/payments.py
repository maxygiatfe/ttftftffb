"""Покупка Premium: Telegram Stars, CryptoBot, RollyPay (рубли), промокоды."""
import html
import logging

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, LabeledPrice, Message, PreCheckoutQuery

from .. import crypto, keyboards as k, rollypay
from ..config import BOT_USERNAME, CRYPTO_TOKEN, PAY_BANNER, ROLLYPAY_ENABLED, ROLLYPAY_METHODS
from ..emoji import te
from ..db import PLANS, Payment, Session, UserPromo, User
from ..media import show
from ..maintenance import alert_admins
from ..shop import (activate, active_promo, check_crypto, check_promo, check_rollypay, expire_stale_promo_payments,
                    make_order_id, rub_price, stars_price, usd_price)

router = Router()
log = logging.getLogger(__name__)


class PromoForm(StatesGroup):
    code = State()


_METHOD_BTN = {"sbp": "СБП", "card": "Банковская карта", "crypto": "Криптовалюта"}


def method_kb(plan: str, pct: int = 0):
    """Способы оплаты: цена на каждой кнопке, СБП первой."""
    rows = []
    if ROLLYPAY_ENABLED:
        for m in ROLLYPAY_METHODS:
            if m == "crypto" and CRYPTO_TOKEN:
                continue  # крипта уже есть через CryptoBot
            rows.append([k.btn(f"{_METHOD_BTN[m]} · {rub_price(plan, pct)} ₽", cb=f"pay:rolly:{plan}:{m}",
                               style="primary", icon="CARD", fallback="💳")])
    rows.append([k.btn(f"Telegram Stars · {stars_price(plan, pct)}", cb=f"pay:stars:{plan}", style="primary", icon="STARS")])
    if CRYPTO_TOKEN:
        rows.append([k.btn(f"Криптовалюта · ${usd_price(plan, pct):.2f}", cb=f"pay:crypto:{plan}", style="primary",
                           icon="CRYPTO", fallback="💎")])
    rows.append([k.btn("Назад", cb="premium:menu", style="danger", icon="BACK")])
    return k.kb(rows)


def plan_text(plan: str, pct: int, code: str | None) -> str:
    title, days, base_stars = PLANS[plan]
    period = f" · {days} дн." if days else " · навсегда"
    stars, rub = stars_price(plan, pct), rub_price(plan, pct)

    def money(now, base, unit):
        return f"<s>{base}</s> <b>{now}</b> {unit}" if pct else f"<b>{now}</b> {unit}"

    lines = []
    if ROLLYPAY_ENABLED:
        lines.append(f"{te('CARD', '💳')} СБП: {money(rub, rub_price(plan), '₽')}")
    lines.append(f"{te('STARS', '⭐')} Telegram Stars: {money(stars, base_stars, '⭐')}")
    if CRYPTO_TOKEN:
        usd, usd_base = f"${usd_price(plan, pct):.2f}", f"${usd_price(plan):.2f}"
        lines.append(f"{te('CRYPTO', '💎')} Криптовалюта: " + (f"<s>{usd_base}</s> <b>{usd}</b>" if pct else f"<b>{usd}</b>"))
    promo = f"\n{te('PROMO', '🎟')} Скидка {pct}% по промокоду {html.escape(code or '')}" if pct else ""
    return (f"{te('PREMIUM', '🙂')} <b>Foxy Premium · {title}</b>{period}{promo}\n\n"
            "<blockquote>" + "\n".join(lines) + "</blockquote>\n\nВыберите способ оплаты:")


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
    pct = promo.percent if promo else 0
    await show(c, PAY_BANNER, plan_text(plan, pct, promo.code if promo else None), method_kb(plan, pct))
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
        title=f"Foxy Premium · {title}",
        description="Доступ ко всем функциям FoxySave",
        payload=f"pay:{pid}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=f"Foxy Premium {title}", amount=int(stars))],
    )
    await c.answer()


@router.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery):
    ok = False
    try:
        prefix, value = q.invoice_payload.split(":")
        if prefix != "pay":
            raise ValueError("bad payload")
        pid = int(value)
        async with Session() as s:
            p = await s.get(Payment, pid)
            ok = bool(p and p.status == "pending" and p.method == "stars"
                      and p.user_id == q.from_user.id and q.total_amount == int(p.amount)
                      and q.currency == p.currency == "XTR")
            if ok and p.gift_to:
                from .gifts import eligible
                friend = await s.get(User, p.gift_to)
                ok = eligible(friend,p.user_id) and bool(p.gift_token) and friend.gift_token == p.gift_token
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
        prefix, value = sp.invoice_payload.split(":")
        if prefix != "pay":
            raise ValueError("bad payload")
        pid = int(value)
    except Exception:
        return log.error("неизвестный payload оплаты: %s", sp.invoice_payload)
    async with Session() as s:
        p = await s.get(Payment, pid)
        if p is None:
            return log.error("платёж %s не найден", pid)
        if (p.user_id != m.from_user.id or int(p.amount) != sp.total_amount or p.method != "stars"
                or sp.currency != p.currency or (p.external_id and p.external_id != sp.telegram_payment_charge_id)):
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
async def pay_rolly(c: CallbackQuery, bot: Bot):
    parts = c.data.split(":")  # pay:rolly:<тариф>[:<способ>]
    plan = parts[2]
    method = parts[3] if len(parts) > 3 else ROLLYPAY_METHODS[0]
    if not ROLLYPAY_ENABLED or plan not in PLANS or method not in ROLLYPAY_METHODS:
        return await c.answer("Этот способ оплаты пока недоступен", show_alert=True)
    pid, rub = await create_payment(c.from_user.id, plan, "rollypay")
    try:
        res = await rollypay.create_payment(
            rub, make_order_id(pid), f"Foxy Premium: {PLANS[plan][0]}",
            redirect_url=f"https://t.me/{BOT_USERNAME}", metadata={"payment_id": pid, "user_id": c.from_user.id},
            method=method,
        )
        pay_url, rp_id = res["pay_url"], res["payment_id"]
    except Exception as e:
        log.exception("RollyPay: не удалось создать платёж")
        # точная причина (ответ RollyPay) уходит админам в Telegram, ключей в тексте нет
        await alert_admins(bot, "rp-create", f"⚠️ RollyPay: не удалось создать счёт (пользователь {c.from_user.id}, "
                           f"{PLANS[plan][0]}, {rub:.0f} ₽, способ {method}).\n{type(e).__name__}: {e}"[:700], cooldown=30)
        async with Session() as s:  # счёт не создан: не оставляем висеть
            p = await s.get(Payment, pid)
            p.status = "expired"
            await s.commit()
        return await c.answer("Не удалось создать счёт. Попробуйте позже или выберите другой способ.", show_alert=True)
    async with Session() as s:
        p = await s.get(Payment, pid)
        p.external_id = rp_id
        await s.commit()
    how = {"sbp": "Откроется страница с QR-кодом СБП: оплатите из приложения любого банка.",
           "card": "Откроется страница оплаты банковской картой.",
           "crypto": "Откроется страница оплаты криптовалютой."}[method]
    await c.message.answer(
        f"{te('CARD', '💳')} <b>Счёт на {rub:.0f} ₽</b>\nТариф: {PLANS[plan][0]}\n\n{how} "
        "Premium включится сам, обычно в течение минуты. Счёт действует около 30 минут.\n\n"
        "Если Premium не появился после оплаты, нажмите «Проверить оплату».",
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
        inv = await crypto.create_invoice(usd, f"Foxy Premium: {PLANS[plan][0]}", str(pid))
    except Exception:
        log.exception("createInvoice")
        async with Session() as s:
            p = await s.get(Payment, pid)
            p.status = "expired"
            await s.commit()
        return await c.answer("Не удалось создать счёт. Попробуйте позже.", show_alert=True)
    async with Session() as s:
        p = await s.get(Payment, pid)
        p.external_id = str(inv["invoice_id"])
        await s.commit()
    url = inv.get("bot_invoice_url") or inv.get("pay_url")
    await c.message.answer(
        f"{te('CRYPTO', '💎')} <b>Счёт на ${usd:.2f}</b>\nТариф: {PLANS[plan][0]}\n\n"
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
        f"{te('PROMO', '🎟')} Промокод <b>{html.escape(promo.code)}</b> применён: скидка {promo.percent}%.",
        reply_markup=k.kb([[k.btn("Выбрать тариф", cb="premium:menu", style="success", icon="PREMIUM")]]),
    )
