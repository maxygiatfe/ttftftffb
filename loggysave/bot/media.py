import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, FSInputFile, InputMediaPhoto, Message
from sqlalchemy import select

from .config import ASSETS
from .db import MediaId, Session

log = logging.getLogger(__name__)
_file_ids: dict[str, str] = {}  # после первой отправки шлём по file_id
_tasks: set[asyncio.Task] = set()


async def load_file_ids() -> None:
    """Подтягивает сохранённые file_id при старте: баннеры не загружаются заново после каждого перезапуска."""
    try:
        async with Session() as s:
            for row in (await s.execute(select(MediaId))).scalars():
                # Инструкцию всегда берём из assets/guide.png после деплоя,
                # чтобы Telegram не продолжал отдавать старый сохранённый file_id.
                if row.name == "guide.png":
                    continue
                _file_ids[row.name] = row.file_id
    except Exception:
        log.exception("не удалось загрузить file_id баннеров")


async def _persist(name: str, file_id: str) -> None:
    try:
        async with Session() as s:
            row = await s.get(MediaId, name)
            if row is None:
                s.add(MediaId(name=name, file_id=file_id))
            else:
                row.file_id = file_id
            await s.commit()
    except Exception:
        log.exception("не удалось сохранить file_id баннера")


def _media(name: str, fresh: bool = False):
    if not fresh and name in _file_ids:
        return _file_ids[name]
    return FSInputFile(ASSETS / name)


def _remember(name: str, msg) -> None:
    if isinstance(msg, Message) and msg.photo:
        fid = msg.photo[-1].file_id
        if _file_ids.get(name) != fid:
            _file_ids[name] = fid
            t = asyncio.create_task(_persist(name, fid))
            _tasks.add(t)
            t.add_done_callback(_tasks.discard)


async def send_photo(bot: Bot, chat_id: int, name: str, caption: str, kb=None) -> Message:
    try:
        msg = await bot.send_photo(chat_id, _media(name), caption=caption, reply_markup=kb)
    except TelegramBadRequest:
        if name not in _file_ids:
            raise
        _file_ids.pop(name, None)  # file_id устарел (например, сменили токен бота): грузим файл заново
        msg = await bot.send_photo(chat_id, _media(name, fresh=True), caption=caption, reply_markup=kb)
    _remember(name, msg)
    return msg


async def show(c: CallbackQuery, name: str, caption: str, kb=None) -> None:
    """Показывает экран с картинкой: редактирует текущее фото или заменяет текстовое сообщение."""
    msg = c.message
    if msg.photo:
        try:
            res = await msg.edit_media(InputMediaPhoto(media=_media(name), caption=caption), reply_markup=kb)
            _remember(name, res)
        except TelegramBadRequest as e:
            if "not modified" in str(e):
                return
            if name not in _file_ids:
                raise
            _file_ids.pop(name, None)
            res = await msg.edit_media(InputMediaPhoto(media=_media(name, fresh=True), caption=caption), reply_markup=kb)
            _remember(name, res)
    else:
        await msg.delete()
        await send_photo(c.bot, msg.chat.id, name, caption, kb)
