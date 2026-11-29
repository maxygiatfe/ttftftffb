import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, MenuButtonCommands

import os

from .config import ADMIN_IDS, BOT_TOKEN, CRYPTO_TOKEN, DATABASE_URL
from .db import init_db
from .handlers import admin, business, messages, payments, user
from .shop import crypto_watcher, seed_promos
from .web import start_web


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    await init_db()
    await seed_promos()
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_routers(admin.router, business.router, messages.router, payments.router, user.router)
    await bot.set_my_commands([BotCommand(command="start", description="Панель управления")])
    await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    await start_web(bot)
    await bot.delete_webhook(drop_pending_updates=False)
    if DATABASE_URL.startswith("sqlite") and os.getenv("RAILWAY_ENVIRONMENT"):
        # SQLite на Railway стирается при каждом деплое: пользователи «забывают» подключение
        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(admin_id, "⚠️ Бот работает на SQLite: данные пропадут при деплое. Добавь PostgreSQL в Railway и привяжи DATABASE_URL.")
            except Exception:
                pass
    if CRYPTO_TOKEN:
        asyncio.create_task(crypto_watcher(bot))
    # business_connection / business_message / deleted_business_messages подхватятся автоматически
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
