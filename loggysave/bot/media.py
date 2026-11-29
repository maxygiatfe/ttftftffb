from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, FSInputFile, InputMediaPhoto, Message

from .config import ASSETS

_file_ids: dict[str, str] = {}  # после первой отправки шлём по file_id


def _media(name: str):
    return _file_ids.get(name) or FSInputFile(ASSETS / name)


def _remember(name: str, msg) -> None:
    if isinstance(msg, Message) and msg.photo:
        _file_ids[name] = msg.photo[-1].file_id


async def send_photo(bot: Bot, chat_id: int, name: str, caption: str, kb=None) -> Message:
    msg = await bot.send_photo(chat_id, _media(name), caption=caption, reply_markup=kb)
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
            if "not modified" not in str(e):
                raise
    else:
        await msg.delete()
        await send_photo(c.bot, msg.chat.id, name, caption, kb)
