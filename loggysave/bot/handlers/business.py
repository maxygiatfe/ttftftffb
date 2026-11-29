from aiogram import Bot, Router
from aiogram.types import BusinessConnection

from .. import keyboards as k
from .. import texts
from ..config import BANNER
from ..db import Session, touch_user
from ..media import send_photo

router = Router()


@router.business_connection()
async def on_connection(conn: BusinessConnection, bot: Bot):
    rights: dict = {}
    if getattr(conn, "rights", None):
        rights = conn.rights.model_dump(exclude_none=True)
    elif getattr(conn, "can_reply", None) is not None:  # старые версии aiogram
        rights = {"can_reply": conn.can_reply}

    async with Session() as s:
        u = await touch_user(s, conn.user)
        u.connected = conn.is_enabled
        u.connection_id = conn.id
        u.rights = rights
        await s.commit()

    if conn.is_enabled:
        await send_photo(bot, conn.user_chat_id, BANNER, texts.CONNECTED, k.main_kb(u))
    else:
        await bot.send_message(conn.user_chat_id, texts.DISCONNECTED)
