from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from .config import WEBAPP_URL
from .db import PLANS
from .emoji import E


def btn(text, *, cb=None, style=None, url=None, web_app=None, icon=None) -> InlineKeyboardButton:
    """style: 'primary' | 'success' | 'danger' (цветные кнопки Bot API).
    icon: имя премиум-эмодзи из emoji.E (показывается перед текстом кнопки)."""
    extra = {"style": style} if style else {}
    if icon:
        extra["icon_custom_emoji_id"] = E[icon]
    return InlineKeyboardButton(text=text, callback_data=cb, url=url, web_app=web_app, **extra)


def kb(rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def start_kb():
    return kb([
        [btn("Установить бот на IOS", cb="start:ios", style="success", icon="IOS")],
        [btn("Установить бот на Android", cb="start:android", style="success", icon="ANDROID")],
        [btn("Как подключить?", cb="start:how", style="primary", icon="HOW")],
        [btn("Премиум", cb="premium:start", icon="PREMIUM")],
    ])


def back_start_kb():
    return kb([[btn("Назад", cb="start:back", style="danger", icon="BACK")]])


def guide_kb():
    return kb([
        [btn("Подключить", url="tg://settings/edit", style="success")],
        [btn("Назад", cb="start:back", style="danger", icon="BACK")],
    ])


def main_kb(u):
    chats = (
        btn("Мои чаты", web_app=WebAppInfo(url=WEBAPP_URL), style="primary", icon="CHATS")
        if WEBAPP_URL
        else btn("Мои чаты", cb="chats", style="primary", icon="CHATS")
    )

    def toggle(label, flag, data):
        return btn(label, cb=data, style="success" if flag else "danger", icon="ON" if flag else "OFF")

    return kb([
        [chats],
        [btn("Мой профиль", cb="menu:profile", icon="PROFILE"), btn("Язык", cb="menu:lang", icon="LANG")],
        [toggle("Удаления", u.notify_deleted, "toggle:deleted"), toggle("Изменения", u.notify_edited, "toggle:edited")],
        [btn("Автоответчик", cb="soon:autoreply", style="danger", icon="AUTOREPLY"), btn("Мой статус", cb="soon:status", style="danger", icon="STATUS")],
        [btn("Все команды (мут и др...)", cb="soon:commands", icon="COMMANDS")],
        [btn("Мои важные", cb="soon:important", icon="IMPORTANT"), btn("Достижения", cb="soon:achievements", icon="ACHIEVEMENTS")],
        [btn("Тот самый Премиум", cb="premium:menu", style="success", icon="PREMIUM")],
    ])


def back_menu_kb():
    return kb([[btn("Назад", cb="menu:main", style="danger", icon="BACK")]])


def premium_kb(origin: str, pct: int = 0):
    rows = []
    for code, (title, _days, stars) in PLANS.items():
        price = max(1, round(stars * (100 - pct) / 100))
        label = f"{title} — {price}" + (f" (−{pct}%)" if pct else "")
        rows.append([btn(label, cb=f"buy:{code}", style="primary", icon="STARS")])
    rows.append([btn("Промокод", cb="promo", icon="PROMO")])
    back = "start:back" if origin == "start" else "menu:main"
    rows.append([btn("Назад", cb=back, style="danger", icon="BACK")])
    return kb(rows)
