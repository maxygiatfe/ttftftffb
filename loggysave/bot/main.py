import asyncio
import logging
import time

from aiogram import BaseMiddleware, Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, MenuButtonCommands

import os

from . import secure
from .config import ADMIN_IDS, BOT_TOKEN, CRYPTO_TOKEN, DATABASE_URL, ROLLYPAY_ENABLED, ROLLYPAY_SIGNING_SECRET, SENTRY_DSN
from .db import Session, User, engine, init_db
from .handlers import admin, benefits, business, features, gifts, messages, payments, user
from .handlers import status, support
from .maintenance import media_cache_step, retention_step, supervised
from .media import load_file_ids
from .emoji import te
from .shop import crypto_watcher, rollypay_watcher, seed_promos
from .web import start_web

BAN_TTL = 15  # секунд: бан/разбан вступает в силу с такой задержкой, зато без запроса к БД на каждый апдейт
_ban_cache: dict[int, tuple[bool, float]] = {}


class BanMiddleware(BaseMiddleware):
    """Заблокированные пользователи (/ban) бота не слышат. Для бизнес-событий бан проверяется в handlers.messages.get_owner."""

    async def __call__(self, handler, event, data):
        tg_user = data.get("event_from_user")
        if tg_user and tg_user.id not in ADMIN_IDS:
            t = time.monotonic()
            hit = _ban_cache.get(tg_user.id)
            if hit is None or t - hit[1] > BAN_TTL:
                async with Session() as s:
                    u = await s.get(User, tg_user.id)
                hit = (bool(u and u.banned), t)
                if len(_ban_cache) > 20000:
                    _ban_cache.clear()
                _ban_cache[tg_user.id] = hit
            if hit[0]:
                return None
        return await handler(event, data)


def init_sentry() -> None:
    if not SENTRY_DSN:
        return
    try:
        import sentry_sdk
        sentry_sdk.init(dsn=SENTRY_DSN, traces_sample_rate=0.0)
        logging.getLogger(__name__).info("Sentry подключён")
    except ImportError:
        logging.getLogger(__name__).warning("SENTRY_DSN задан, но пакет sentry-sdk не установлен")


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    init_sentry()
    if not secure.ENABLED:
        logging.getLogger(__name__).warning("ENCRYPT_KEY не задан: переписки хранятся в базе открытым текстом")
    await init_db()
    await load_file_ids()
    await messages.refresh_mute_cache()
    await seed_promos()
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.message.outer_middleware(BanMiddleware())
    dp.callback_query.outer_middleware(BanMiddleware())
    dp.include_routers(admin.router, business.router, messages.router, payments.router, status.router, support.router, benefits.router, gifts.router, features.router, user.router)
    await bot.set_my_commands([BotCommand(command="start", description="Открыть FoxySave")])
    await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    web_runner = await start_web(bot)
    await bot.delete_webhook(drop_pending_updates=False)
    if DATABASE_URL.startswith("sqlite") and os.getenv("RAILWAY_ENVIRONMENT"):
        # SQLite на Railway стирается при каждом деплое: пользователи «забывают» подключение
        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(admin_id, f"{te('WARN', '⚠️')} Бот работает на SQLite: данные пропадут при деплое. Добавь PostgreSQL в Railway и привяжи DATABASE_URL.")
            except Exception:
                pass
    background = [  # храним ссылки, иначе сборщик мусора может убить задачи
        asyncio.create_task(supervised(bot, "статусы профиля", lambda: status.refresh_statuses(bot), 60)),
        asyncio.create_task(supervised(bot, "напоминания Premium", lambda: benefits.scheduled(bot), 3600)),
        asyncio.create_task(supervised(bot, "итоги недели", lambda: benefits.scheduled(bot,weekly=True), 3600)),
        asyncio.create_task(supervised(bot, "срок хранения данных", retention_step, 6 * 3600)),
        asyncio.create_task(supervised(bot, "очистка кэша медиа", media_cache_step, 1800)),
        asyncio.create_task(supervised(bot, "кэш мутов", messages.refresh_mute_cache, 60)),
    ]
    if CRYPTO_TOKEN:
        background.append(asyncio.create_task(crypto_watcher(bot)))
    if ROLLYPAY_ENABLED:
        background.append(asyncio.create_task(rollypay_watcher(bot)))
        if not ROLLYPAY_SIGNING_SECRET:
            logging.getLogger(__name__).warning("RollyPay: не задан ROLLYPAY_SIGNING_SECRET, вебхуки отклоняются (оплаты ловит только опрос раз в минуту)")
    # business_connection / business_message / deleted_business_messages подхватятся автоматически
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types(), close_bot_session=False)
    finally:
        for task in background:
            task.cancel()
        await asyncio.gather(*background, return_exceptions=True)
        await web_runner.cleanup()
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    try:  # uvloop заметно ускоряет сетевой ввод-вывод (только Linux/macOS)
        import uvloop
        uvloop.install()
    except ImportError:
        pass
    asyncio.run(main())
