from urllib.parse import quote

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from .. import keyboards as k
from .. import texts
from ..config import BANNER, GUIDE, PAY_BANNER, REF_BONUS_DAYS, TRIAL_DAYS
from ..db import Session, User, touch_user
from ..emoji import te
from ..media import send_photo, show
from ..helpers import premium_text
from ..pricing import price_rows
from ..shop import active_promo, can_trial, ref_link, ref_stats, start_trial

router = Router()


@router.message(CommandStart(deep_link=True, magic=F.args == "premium"))
async def start_premium(m: Message, state: FSMContext):
    """Ссылка из мини-аппа: t.me/<бот>?start=premium"""
    await state.clear()
    async with Session() as s:
        u = await touch_user(s, m.from_user)
        promo = await active_promo(s, m.from_user.id)
        await s.commit()
    pct = promo.percent if promo else 0
    await send_photo(m.bot, m.chat.id, PAY_BANNER, premium_text(price_rows(pct), pct, promo.code if promo else None),
                     k.premium_kb("menu", pct, TRIAL_DAYS if can_trial(u) else 0))


def _parse_ref(args: str | None) -> int | None:
    if args and args.startswith("ref_") and args[4:].isdigit():
        return int(args[4:])
    return None


@router.message(CommandStart())
async def start(m: Message, state: FSMContext, command: CommandObject | None = None):
    await state.clear()
    ref = _parse_ref(command.args) if command else None  # ссылка-приглашение t.me/<бот>?start=ref_<id>
    async with Session() as s:
        u = await touch_user(s, m.from_user, ref=ref)
        await s.commit()
    if u.connected:
        # бот уже подключён: сразу панель управления
        await send_photo(m.bot, m.chat.id, BANNER, texts.MAIN, k.main_kb(u))
    else:
        await m.answer(texts.START, reply_markup=k.start_kb())


@router.callback_query(F.data == "start:back")
async def back_start(c: CallbackQuery):
    await c.message.delete()
    await c.message.answer(texts.START, reply_markup=k.start_kb())
    await c.answer()


@router.callback_query(F.data.in_({"start:ios", "start:android", "start:how"}))
async def guide(c: CallbackQuery):
    await show(c, GUIDE, texts.GUIDE, k.guide_kb())
    await c.answer()


@router.callback_query(F.data.startswith("premium:"))
async def premium(c: CallbackQuery):
    origin = c.data.split(":")[1]
    async with Session() as s:
        promo = await active_promo(s, c.from_user.id)
        u = await s.get(User, c.from_user.id)
    pct = promo.percent if promo else 0
    await show(c, PAY_BANNER, premium_text(price_rows(pct), pct, promo.code if promo else None),
               k.premium_kb(origin, pct, TRIAL_DAYS if can_trial(u) else 0))
    await c.answer()


@router.callback_query(F.data == "trial:start")
async def trial(c: CallbackQuery):
    async with Session() as s:
        await touch_user(s, c.from_user)
        u = await start_trial(s, c.from_user.id)
        await s.commit()
    if u is None:
        return await c.answer("Пробный период уже использован или недоступен", show_alert=True)
    await show(c, BANNER, f"{te('GIFT', '🎉')} <b>Пробный период на {TRIAL_DAYS} дн. включён</b>\n{u.premium_label}\n\n{texts.MAIN}", k.main_kb(u))
    await c.answer("Premium включён")


# ───────── приглашения ─────────

async def ref_screen(uid: int):
    async with Session() as s:
        st = await ref_stats(s, uid)
    link = ref_link(uid)
    bonus = (f"Когда приглашённый впервые оплатит Premium, вы получите <b>+{REF_BONUS_DAYS} дн.</b> Premium."
             if REF_BONUS_DAYS > 0 else "Поделитесь ботом с друзьями.")
    text = (f"{te('GIFT', '🎁')} <b>Пригласить друзей</b>\n\n{bonus}\n\nВаша ссылка:\n<code>{link}</code>\n\n"
            f"Перешли по ссылке: <b>{st['invited']}</b>\nОплатили Premium: <b>{st['paid']}</b>"
            + (f"\nНачислено: <b>{st['bonus_days']} дн.</b>" if REF_BONUS_DAYS > 0 else ""))
    share = "https://t.me/share/url?url=" + quote(link) + "&text=" + quote("Бот, который сохраняет удалённые и изменённые сообщения")
    return text, k.kb([[k.btn("Поделиться ссылкой", url=share, style="success", icon="PROMO")],
                       [k.btn("Назад", cb="menu:main", style="danger", icon="BACK")]])


@router.callback_query(F.data == "menu:ref")
async def menu_ref(c: CallbackQuery):
    text, kb = await ref_screen(c.from_user.id)
    await show(c, BANNER, text, kb)
    await c.answer()


@router.message(Command("ref"))
async def cmd_ref(m: Message):
    async with Session() as s:
        await touch_user(s, m.from_user)
        await s.commit()
    text, kb = await ref_screen(m.from_user.id)
    await m.answer(text, reply_markup=kb)


@router.callback_query(F.data == "menu:main")
async def menu_main(c: CallbackQuery):
    async with Session() as s:
        u = await touch_user(s, c.from_user)
        await s.commit()
    await show(c, BANNER, texts.MAIN, k.main_kb(u))
    await c.answer()


@router.callback_query(F.data == "menu:profile")
async def menu_profile(c: CallbackQuery):
    async with Session() as s:
        u = await touch_user(s, c.from_user)
        await s.commit()
    await show(c, BANNER, texts.profile(u), k.back_menu_kb())
    await c.answer()


@router.callback_query(F.data == "menu:lang")
async def menu_lang(c: CallbackQuery):
    await c.answer("Сейчас доступен только русский 🇷🇺", show_alert=True)


@router.callback_query(F.data.in_({"toggle:deleted", "toggle:edited"}))
async def toggle(c: CallbackQuery):
    attr = "notify_deleted" if c.data.endswith("deleted") else "notify_edited"
    async with Session() as s:
        u = await touch_user(s, c.from_user)
        setattr(u, attr, not getattr(u, attr))
        await s.commit()
    await show(c, BANNER, texts.MAIN, k.main_kb(u))
    await c.answer("Включено" if getattr(u, attr) else "Выключено")


@router.callback_query(F.data == "chats")
async def chats_stub(c: CallbackQuery):
    await c.answer("Мини-апп «Мои чаты» пока не настроена администратором", show_alert=True)


@router.callback_query(F.data.startswith("soon:"))
async def soon(c: CallbackQuery):
    await c.answer("Скоро будет доступно", show_alert=True)
