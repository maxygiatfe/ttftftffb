from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, Message

from .. import keyboards as k
from .. import texts
from ..config import BANNER, GUIDE
from ..db import Session, touch_user
from ..media import send_photo, show

router = Router()


@router.message(CommandStart())
async def start(m: Message):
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
    await show(c, BANNER, texts.PREMIUM, k.premium_kb(origin))
    await c.answer()


@router.callback_query(F.data.startswith("buy:") | (F.data == "promo"))
async def buy_stub(c: CallbackQuery):
    await c.answer("Оплата подключается на следующем шаге", show_alert=True)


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
    await c.answer("Мини-апп «Мои чаты» подключим на следующем этапе", show_alert=True)


@router.callback_query(F.data.startswith("soon:"))
async def soon(c: CallbackQuery):
    await c.answer("Скоро будет доступно", show_alert=True)
