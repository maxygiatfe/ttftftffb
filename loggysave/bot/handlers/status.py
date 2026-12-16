"""Статус в имени Business-профиля. Исходное имя хранится отдельно."""
import html
from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from .. import keyboards as k
from ..config import BANNER, TZ
from ..db import Session, User
from ..emoji import te
from ..media import send_photo, show

router = Router()
MODES = {"social": "Скучаю / Общаюсь", "sleep": "Сплю / Онлайн", "time": "Время", "aesthetic": "Эстетика"}


class StatusForm(StatesGroup):
    custom = State()


def status_label(mode: str, moment=None) -> str:
    moment = moment or datetime.now(TZ)
    if mode == "social":
        return "Общаюсь" if 9 <= moment.hour < 23 else "Скучаю"
    if mode == "sleep":
        return "Онлайн" if 8 <= moment.hour < 23 else "Сплю"
    if mode == "time":
        return moment.strftime("%H:%M")
    if mode == "aesthetic":
        return "тише, чем кажется"
    if mode.startswith("custom:"):
        return mode[7:]
    raise ValueError("unknown status")


def status_screen(u):
    mode = u.profile_status if u else None
    current = html.escape(status_label(mode)) if mode else "не установлен"
    text = (f"{te('STATUS', '💬')} <b>МОЙ СТАТУС</b>\n\nТекущий статус: <b>{current}</b>\n\n"
            "Выбери автоматический статус или задай собственный.\n"
            "Формат: <b>Имя · Статус</b>.\n\n"
            "«Скучаю / Общаюсь»: общаюсь с 09:00 до 23:00.\n"
            "«Сплю / Онлайн»: онлайн с 08:00 до 23:00.\n"
            "Это расписание, не определение реального присутствия.\n"
            f"Часовой пояс: {html.escape(str(TZ))}.\n\n"
            "<i>Для работы нужно разрешение Business: изменять имя профиля.</i>")
    rows = [[k.btn(MODES[code], cb=f"status:set:{code}", style="primary", icon="STATUS")
             for code in ("social", "sleep")],
            [k.btn(MODES[code], cb=f"status:set:{code}", style="primary", icon="STATUS")
             for code in ("time", "aesthetic")],
            [k.btn("Свой статус", cb="status:custom", style="primary", icon="EDIT")]]
    if mode:
        rows.append([k.btn("Выключить статус", cb="status:off", style="danger", icon="OFF")])
    rows.append([k.btn("Назад", cb="menu:main", style="danger", icon="BACK")])
    return text, k.kb(rows)


async def apply_status(bot: Bot, uid: int, mode: str | None, refresh=False):
    async with Session() as s:
        u = await s.scalar(select(User).where(User.id == uid).with_for_update())
        if not u or u.banned or not u.connected or not u.connection_id:
            raise ValueError("Сначала подключите бота в «Автоматизации чатов».")
        if refresh and u.profile_status != mode:
            return u
        connection = None
        if not refresh or not (u.rights or {}).get("can_edit_name"):
            connection = await bot.get_business_connection(u.connection_id)
            if connection.user.id != uid or not connection.is_enabled:
                raise ValueError("Подключение Business не активно. Подключите бота заново.")
            u.rights = connection.rights.model_dump(exclude_none=True) if connection.rights else {}
        if not (u.rights or {}).get("can_edit_name"):
            await s.commit()
            raise ValueError("Включите право «Изменять имя профиля» в настройках Business-бота.")
        if mode is not None and u.status_base_first is None:
            connection = connection or await bot.get_business_connection(u.connection_id)
            u.status_base_first = connection.user.first_name
            u.status_base_last = connection.user.last_name or ""
        if u.status_base_first is None:
            return u
        first = u.status_base_first
        if mode is not None:
            first += " · " + status_label(mode)
        if len(first) > 64:
            raise ValueError("Имя вместе со статусом длиннее 64 символов. Сократите статус или имя.")
        if refresh and u.status_applied_name == first:
            return u
        await bot.set_business_account_name(business_connection_id=u.connection_id,
                                            first_name=first, last_name=u.status_base_last or "")
        u.profile_status = mode
        u.status_applied_name = first if mode is not None else None
        if mode is None:
            u.status_base_first = None
            u.status_base_last = None
        await s.commit()
        return u


@router.callback_query(F.data.in_({"menu:status", "soon:status"}))
async def status_menu(c: CallbackQuery, state: FSMContext):
    await state.clear()
    async with Session() as s:
        u = await s.get(User, c.from_user.id)
    await show(c, BANNER, *status_screen(u))
    await c.answer()


@router.callback_query(F.data == "status:custom")
async def custom(c: CallbackQuery, state: FSMContext):
    await state.set_state(StatusForm.custom)
    await show(c, BANNER, "Пришлите свой статус (до 32 символов). Он будет добавлен к имени через « · ».",
               k.kb([[k.btn("Отмена", cb="menu:status", style="danger", icon="BACK")]]))
    await c.answer()


@router.callback_query(F.data.startswith("status:set:") | (F.data == "status:off"))
async def set_status(c: CallbackQuery, bot: Bot):
    mode = c.data.split(":")[-1] if c.data != "status:off" else None
    if mode is not None and mode not in MODES:
        return await c.answer()
    try:
        u = await apply_status(bot, c.from_user.id, mode)
    except ValueError as exc:
        return await c.answer(str(exc), show_alert=True)
    except Exception:
        return await c.answer("Telegram не дал изменить имя. Проверьте права бота и попробуйте позже.", show_alert=True)
    await show(c, BANNER, *status_screen(u))
    await c.answer("Имя восстановлено" if mode is None else "Статус установлен")


@router.message(StatusForm.custom, F.text, ~F.text.startswith("/"))
async def save_custom(m: Message, state: FSMContext, bot: Bot):
    text = m.text.strip()
    if not text or len(text) > 32 or any(ord(ch) < 32 for ch in text):
        return await m.answer("Нужна одна строка от 1 до 32 символов.")
    try:
        u = await apply_status(bot, m.from_user.id, "custom:" + text)
    except ValueError as exc:
        return await m.answer(str(exc))
    except Exception:
        return await m.answer("Не удалось изменить имя. Проверьте право «Изменять имя профиля».")
    await state.clear()
    await send_photo(bot, m.chat.id, BANNER, *status_screen(u))


async def refresh_statuses(bot: Bot):
    from aiogram.exceptions import TelegramRetryAfter
    import asyncio
    import logging
    async with Session() as s:
        rows = (await s.execute(select(User.id, User.profile_status, User.status_base_first, User.status_applied_name).where(
            User.profile_status.in_(["social", "sleep", "time"]), User.connected.is_(True), User.banned.is_(False)
        ))).all()
    for uid, mode, base, applied in rows:
        try:
            if base is not None and applied == f"{base} · {status_label(mode)}":
                continue  # имя уже актуально: ни блокировки в базе, ни запроса в Telegram
            # Повторное применение также проверяет актуальные права и блокировку.
            await apply_status(bot, uid, mode, refresh=True)
            await asyncio.sleep(.1)
        except TelegramRetryAfter as exc:
            await asyncio.sleep(min(exc.retry_after, 60))
        except Exception:
            logging.getLogger(__name__).debug("Статус %s не обновлён", uid, exc_info=True)
