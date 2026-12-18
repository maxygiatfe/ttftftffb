"""Первые шаги. Подключение подтверждает Telegram, пробный период включает пользователь."""
from html import escape

from aiogram.exceptions import TelegramAPIError
from sqlalchemy import update

from . import keyboards as k, texts
from .config import BANNER, GUIDE, PAY_BANNER, TRIAL_DAYS
from .db import Session, User
from .emoji import te
from .helpers import plural
from .shop import can_trial


def rights_of(conn):
    if getattr(conn, "rights", None) is not None:
        return conn.rights.model_dump(exclude_none=True)
    return {"can_reply": conn.can_reply} if getattr(conn, "can_reply", None) is not None else {}


def welcome(u):
    name = escape((u.first_name or "").strip()[:64])
    title = texts.START.replace("Привет!", f"Привет, {name}!" if name else "Привет!", 1)
    if u.is_premium:
        title += f"\n\n{te('PREMIUM', '⭐')} {u.premium_label}"
    elif can_trial(u):
        title += "\n\n" + te("GIFT", "🎁") + " После подключения можно бесплатно попробовать Premium."
    return title, k.start_kb()


def example():
    return (BANNER,
            f"{te('HISTORY','🕘')} <b>Как работает архив</b>\n\n"
            "Представьте, что друг перенёс встречу и исправил сообщение. "
            "В истории правок вы увидите обе версии.\n\n"
            "<blockquote>10:12 · Оригинал\nВстречаемся в 18:00 у метро?\n\n"
            "10:15 · После правки\nВстречаемся в 19:00 у кафе?</blockquote>\n\n"
            "Это пример. Ваши чаты ещё не подключены.",
            k.kb([[k.btn("Подключить FoxySave", cb="start:how", style="primary", icon="HOW")],
                  [k.btn("Назад", cb="start:back", icon="BACK")]]))


def waiting(error=False):
    note = ("Не удалось подтвердить подключение. Проверьте настройки и попробуйте ещё раз."
            if error else "Пока нет подтверждения от Telegram. Проверьте, что добавили FoxySave, "
            "выбрали чаты и сохранили настройки.")
    return GUIDE, f"{te('HOW','💡')} <b>Проверка подключения</b>\n\n{note}", k.guide_kb(retry=True)


def ready(u):
    if not u.connected:
        return waiting()
    granted = [label for key, label in texts.RIGHTS if (u.rights or {}).get(key)]
    rights = "Могу " + ", ".join(granted) + "." if granted else "Среди проверенных разрешений нет активных."
    body = (texts.CONNECTED + "\n\n" + te("SHIELD", "🛡") + " <b>Разрешения</b>\n" + rights +
            "\n\nВыбор чатов и разрешения можно изменить в настройках Telegram.")
    rows = []
    if u.is_premium:
        body += f"\n\n{te('PREMIUM','⭐')} {u.premium_label}. Откройте «Мои чаты», когда придёт новое сообщение."
    elif can_trial(u):
        days = f"{TRIAL_DAYS} " + plural(TRIAL_DAYS, "день", "дня", "дней")
        body += f"\n\n{te('GIFT','🎁')} <b>Premium на {days} бесплатно</b>\nПробный период начнётся только после нажатия кнопки."
        rows.append([k.btn(f"Включить бесплатно на {days}", cb="start:trial", icon="GIFT", style="success")])
    else:
        body += "\n\nПросмотр архива и истории правок доступен с Premium."
        rows.append([k.btn("Foxy Premium", cb="premium:menu", icon="PREMIUM", style="primary")])
    if u.is_premium:
        rows.append([k.chats_button()])
    rows.append([k.btn("Главное меню", cb="menu:main", icon="COMMANDS"),
                 k.btn("Профиль", cb="menu:profile", icon="PROFILE")])
    return BANNER, body, k.kb(rows)


def activated(u):
    text = (f"{te('PREMIUM','⭐')} <b>{u.premium_label}</b>\n\n"
            "Когда в выбранном чате появится новое сообщение, откройте «Мои чаты». "
            "Нажмите на сообщение, чтобы добавить его в важные.")
    return PAY_BANNER, text, k.main_kb(u)


async def check(bot, u):
    cid = u.connection_id
    if not cid:
        return waiting()
    try:
        conn = await bot.get_business_connection(cid, request_timeout=6)
    except (TelegramAPIError, TimeoutError):
        return waiting(error=True)
    if conn.id != cid or conn.user.id != u.id:
        return waiting(error=True)
    async with Session() as s:
        # Не перезаписываем новое подключение ответом на старый запрос.
        await s.execute(update(User).where(User.id == u.id, User.connection_id == cid,
                                           User.connected == u.connected)
                        .values(connected=conn.is_enabled, rights=rights_of(conn)))
        await s.commit()
        current = await s.get(User, u.id)
        return ready(current) if current else waiting()
