from aiogram import Bot, Router
from aiogram.types import BusinessConnection

from .. import keyboards as k
from .. import texts
from .. import onboarding
from ..db import Session, touch_user
from ..media import send_photo
from .messages import MUTED

router = Router()


@router.business_connection()
async def on_connection(conn: BusinessConnection, bot: Bot):
    rights = onboarding.rights_of(conn)
    async with Session() as s:
        u = await touch_user(s, conn.user)
        was_connected = bool(u.connected)
        # Позднее отключение старой связи не должно сбросить новую.
        if not conn.is_enabled and u.connection_id and u.connection_id != conn.id:
            return
        same = was_connected and u.connection_id == conn.id
        u.connected = conn.is_enabled
        u.connection_id = conn.id
        u.rights = rights
        await s.commit()

    if conn.is_enabled:
        if not same:
            await send_photo(bot, conn.user_chat_id, *onboarding.ready(u))
    else:
        for key in [key for key in MUTED if key[0] == conn.id]:  # без подключения мут работать не может
            MUTED.pop(key, None)
        if was_connected:  # не дублируем сообщение, если событие пришло повторно
            await bot.send_message(conn.user_chat_id, texts.disconnected(u.is_premium), reply_markup=k.disconnected_kb())
