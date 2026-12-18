"""Подготовка обращения в личную поддержку, без автоматической отправки сообщений."""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from .. import keyboards as k
from ..config import SUPPORT_BANNER as BANNER, SUPPORT_URL, TERMS_URL
from ..db import PLANS, Payment, Session
from ..emoji import te
from ..media import send_photo, show

router = Router()


def support_text(uid):
    return (
        f"{te('TOOLS', '🛠')} <b>Поддержка FoxySave</b>\n\n"
        "Чтобы мы быстрее помогли, отправьте одним обращением:\n\n"
        f"{te('PROFILE', '👤')} <b>Ваш ID:</b> <code>{uid}</code>\n"
        "По вопросу оплаты — также номер платежа из раздела «Мои платежи».\n\n"
        f"{te('COMMANDS', '📋')} <b>Подробное описание</b>\n"
        "Что произошло, когда и после каких действий. Укажите устройство.\n\n"
        f"{te('ANIM', '🎬')} <b>Видео с воспроизведением ошибки</b>\n"
        "Для технических проблем нужно видео экрана — скриншота недостаточно.\n\n"
        f"{te('WARN', '⚠️')} Ответим, как только сможем. Повторять обращение не нужно. "
        "Не присылайте пароли, коды входа и данные банковской карты."
    )


def support_kb():
    rows = []
    if SUPPORT_URL:
        rows.append([k.btn("Написать в поддержку", url=SUPPORT_URL, style="primary", icon="AUTOREPLY")])
    rows.append([k.btn("Мои платежи", cb="support:payments", icon="CARD"),
                 k.btn("Мой профиль", cb="menu:profile", icon="PROFILE")])
    rows.append([k.btn("Пользовательское соглашение", url=TERMS_URL, icon="SHIELD")]
                if TERMS_URL else [k.btn("Пользовательское соглашение", cb="support:terms", icon="SHIELD")])
    rows.append([k.btn("Назад", cb="menu:main", style="danger", icon="BACK")])
    return k.kb(rows)


@router.message(Command("support", "paysupport"))
async def support_command(m: Message):
    await send_photo(m.bot, m.chat.id, BANNER, support_text(m.from_user.id), support_kb())


@router.callback_query(F.data == "menu:support")
async def support_menu(c: CallbackQuery):
    await show(c, BANNER, support_text(c.from_user.id), support_kb())
    await c.answer()


@router.callback_query(F.data == "support:payments")
async def payments(c: CallbackQuery):
    import html
    labels = {"paid": "оплачен", "pending": "ожидает оплаты", "expired": "истёк", "refunded": "возвращён"}
    async with Session() as s:
        items = (await s.scalars(select(Payment).where(Payment.user_id == c.from_user.id)
                                .order_by(Payment.id.desc()).limit(5))).all()
    lines = [f"<code>#{p.id}</code> · {'Подарок · ' if p.gift_to else ''}{html.escape(PLANS.get(p.plan, (p.plan,))[0])} · "
             f"{html.escape(labels.get(p.status, p.status))}" for p in items]
    text = (f"{te('CARD', '💳')} <b>Мои платежи</b>\n\n" + ("\n".join(lines) if lines else "Платежей пока нет.")
            + f"\n\nВаш ID: <code>{c.from_user.id}</code>\nУкажите номер платежа в обращении по оплате.")
    await show(c, BANNER, text, k.kb([[k.btn("К поддержке", cb="menu:support", style="primary", icon="TOOLS")]]))
    await c.answer()


@router.callback_query(F.data == "support:terms")
async def terms(c: CallbackQuery):
    await show(c, BANNER, "<b>Пользовательское соглашение</b>\n\nСсылка на полный текст пока не настроена. "
               "Запросите действующие условия у поддержки перед оплатой.",
               k.kb([[k.btn("К поддержке", cb="menu:support", icon="BACK")]]))
    await c.answer()
