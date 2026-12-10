from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from .. import keyboards as k
from .. import texts
from ..config import BANNER, GUIDE
from ..db import Session, touch_user
from ..media import send_photo, show
from ..shop import active_promo

router = Router()


@router.message(CommandStart(deep_link=True, magic=F.args == "premium"))
async def start_premium(m: Message, state: FSMContext):
    """Ссылка из мини-аппа: t.me/<бот>?start=premium"""
    await state.clear()
    async with Session() as s:
        await touch_user(s, m.from_user)
        promo = await active_promo(s, m.from_user.id)
        await s.commit()
    await send_photo(m.bot, m.chat.id, BANNER, texts.PREMIUM, k.premium_kb("menu", promo.percent if promo else 0))


@router.message(CommandStart())
async def start(m: Message, state: FSMContext):
    await state.clear()
    async with Session() as s:
        u = await touch_user(s, m.from_user)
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
    await show(c, BANNER, texts.PREMIUM, k.premium_kb(origin, promo.percent if promo else 0))
    await c.answer()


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
