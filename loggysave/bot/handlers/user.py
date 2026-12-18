from urllib.parse import quote

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from .. import keyboards as k
from .. import texts, onboarding
from ..analytics import source_tag
from ..config import BANNER, FRIENDS_BANNER, PROFILE_BANNER, GUIDE, PAY_BANNER, REF_BONUS_DAYS, TRIAL_DAYS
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
    args = (command.args or "") if command else ""
    source = source_tag(args[4:]) if args.startswith("src_") else None
    ref = _parse_ref(command.args) if command else None  # ссылка-приглашение t.me/<бот>?start=ref_<id>
    async with Session() as s:
        u = await touch_user(s, m.from_user, ref=ref, source=source)
        await s.commit()
    if args.startswith("gift_"):
        from .gifts import offer
        return await offer(m,args[5:])
    await send_photo(m.bot, m.chat.id, BANNER, *landing(u))


def landing(u):
    return (texts.home(u), k.main_kb(u)) if u.connected else onboarding.welcome(u)


@router.callback_query(F.data.in_({"start:back", "menu:main", "start:check"}))
async def menu_main(c: CallbackQuery):
    async with Session() as s:
        u = await touch_user(s, c.from_user)
        await s.commit()
    if c.data == "start:check":
        await c.answer("Проверяю подключение…")
        await show(c, *await onboarding.check(c.bot, u))
        return
    await show(c, BANNER, *landing(u))
    await c.answer()


@router.callback_query(F.data == "start:example")
async def example(c: CallbackQuery):
    await show(c, *onboarding.example())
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


@router.callback_query(F.data.in_({"trial:start", "start:trial"}))
async def trial(c: CallbackQuery):
    async with Session() as s:
        current = await touch_user(s, c.from_user)
        if c.data == "start:trial" and not current.connected:
            return await c.answer("Сначала подключите чаты в Telegram.", show_alert=True)
        u = await start_trial(s, c.from_user.id)
        await s.commit()
    if u is None:
        return await c.answer("Пробный период уже использован или недоступен", show_alert=True)
    if u.connected:
        await show(c, *onboarding.activated(u))
    else:
        await show(c, BANNER, *landing(u))
    await c.answer("Premium включён")


# ───────── приглашения ─────────

async def ref_screen(uid: int):
    async with Session() as s:
        st = await ref_stats(s, uid)
    link = ref_link(uid)
    bonus = (f"Когда приглашённый впервые оплатит Premium, вы получите <b>+{REF_BONUS_DAYS} дн.</b> Premium."
             if REF_BONUS_DAYS > 0 else "Поделитесь ботом с друзьями.")
    text = (f"{te('GIFT', '🎁')} <b>Пригласить друзей</b>\n\n{bonus}\n\nВаша ссылка:\n<code>{link}</code>\n\n"
            f"Запустили бота по ссылке: <b>{st['invited']}</b>\nПолучено бонусов: <b>{st['paid']}</b>"
            + (f"\nНачислено: <b>{st['bonus_days']} дн.</b>" if REF_BONUS_DAYS > 0 or st["bonus_days"] else ""))
    if st["legacy"]:
        text += f"\nРанние бонусы без данных о сроке: {st['legacy']}. В сумму дней они не входят."
    share = "https://t.me/share/url?url=" + quote(link) + "&text=" + quote("FoxySave — личный архив переписок в Telegram")
    return text, k.kb([[k.btn("Подарки Premium",cb="menu:gifts",icon="GIFT")],
                       [k.btn("Поделиться ссылкой", url=share, style="success", icon="PROMO")],
                       [k.btn("Назад", cb="menu:main", style="danger", icon="BACK")]])


@router.callback_query(F.data == "menu:ref")
async def menu_ref(c: CallbackQuery):
    text, kb = await ref_screen(c.from_user.id)
    await show(c, FRIENDS_BANNER, text, kb)
    await c.answer()


@router.message(Command("ref"))
async def cmd_ref(m: Message):
    async with Session() as s:
        await touch_user(s, m.from_user)
        await s.commit()
    text, kb = await ref_screen(m.from_user.id)
    await send_photo(m.bot, m.chat.id, FRIENDS_BANNER, text, kb)


@router.callback_query(F.data == "menu:profile")
async def menu_profile(c: CallbackQuery):
    async with Session() as s:
        u = await touch_user(s, c.from_user)
        await s.commit()
    await show(c, PROFILE_BANNER, texts.profile(u), k.profile_kb(u))
    await c.answer()


@router.callback_query(F.data == "menu:lang")
async def menu_lang(c: CallbackQuery):
    await c.answer("Сейчас доступен только русский язык", show_alert=True)


@router.callback_query(F.data.in_({"toggle:deleted", "toggle:edited"}))
async def toggle(c: CallbackQuery):
    attr = "notify_deleted" if c.data.endswith("deleted") else "notify_edited"
    async with Session() as s:
        u = await touch_user(s, c.from_user)
        setattr(u, attr, not getattr(u, attr))
        await s.commit()
    await show(c, PROFILE_BANNER, texts.profile(u), k.profile_kb(u))
    await c.answer("Включено" if getattr(u, attr) else "Выключено")


@router.callback_query(F.data == "chats")
async def chats_stub(c: CallbackQuery):
    await c.answer("Мини-апп «Мои чаты» пока не настроена администратором", show_alert=True)


@router.callback_query(F.data.startswith("soon:"))
async def soon(c: CallbackQuery):
    await c.answer("Скоро будет доступно", show_alert=True)
