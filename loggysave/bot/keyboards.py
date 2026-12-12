from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from .config import PRIVACY_URL, TERMS_URL, WEBAPP_URL
from .emoji import E
from .pricing import price_rows


def btn(text, *, cb=None, style=None, url=None, web_app=None, icon=None, fallback=None) -> InlineKeyboardButton:
    """style: 'primary' | 'success' | 'danger' (цветные кнопки Bot API).
    icon: имя премиум-эмодзи из emoji.E (показывается перед текстом кнопки).
    fallback: обычный эмодзи в тексте, пока для icon не задан ID."""
    extra = {"style": style} if style else {}
    if icon and E.get(icon):
        extra["icon_custom_emoji_id"] = E[icon]
    elif fallback:
        text = f"{fallback} {text}"
    return InlineKeyboardButton(text=text, callback_data=cb, url=url, web_app=web_app, **extra)


def kb(rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def docs_row():
    """Компактно, в одну строку (для длинных меню). Пустой список, если ссылки на документы не заданы."""
    row = []
    if PRIVACY_URL:
        row.append(btn("Политика", url=PRIVACY_URL, icon="SHIELD"))
    if TERMS_URL:
        row.append(btn("Соглашение", url=TERMS_URL, icon="COMMANDS"))
    return row


def docs_rows():
    """Отдельными кнопками: документы должны быть доступны пользователю всегда (если ссылки заданы)."""
    rows = []
    if PRIVACY_URL:
        rows.append([btn("Политика конфиденциальности", url=PRIVACY_URL, icon="SHIELD")])
    if TERMS_URL:
        rows.append([btn("Пользовательское соглашение", url=TERMS_URL, icon="COMMANDS")])
    return rows


def start_kb():
    return kb([
        [btn("Установить бот на IOS", cb="start:ios", style="success", icon="IOS")],
        [btn("Установить бот на Android", cb="start:android", style="success", icon="ANDROID")],
        [btn("Как подключить?", cb="start:how", style="primary", icon="HOW")],
        [btn("Премиум", cb="premium:start", icon="PREMIUM"), btn("Тарифы", cb="tariffs:start", icon="STARS")],
        *docs_rows(),
    ])


def disconnected_kb():
    """Под сообщением «Вы отключили меня»: те же три кнопки подключения, что и на старте."""
    return kb([
        [btn("Установить бот на IOS", cb="start:ios", style="success", icon="IOS")],
        [btn("Установить бот на Android", cb="start:android", style="success", icon="ANDROID")],
        [btn("Как подключить?", cb="start:how", style="primary", icon="HOW")],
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
        [btn("Автоответчик", cb="menu:autoreply", style="success" if u.autoreply_on else "danger", icon="AUTOREPLY"), btn("Мой статус", cb="soon:status", style="danger", icon="STATUS")],
        [btn("Все команды", cb="menu:commands", icon="COMMANDS")],
        [btn("Мои важные", cb="menu:important", icon="IMPORTANT"), btn("Достижения", cb="menu:achievements", icon="ACHIEVEMENTS")],
        [btn("Тот самый Премиум", cb="premium:menu", style="success", icon="PREMIUM")],
        [btn("Пригласить друзей", cb="menu:ref", icon="PROMO")],
        *([docs_row()] if docs_row() else []),
    ])


def back_menu_kb():
    return kb([[btn("Назад", cb="menu:main", style="danger", icon="BACK")]])


def premium_kb(origin: str, pct: int = 0, trial_days: int = 0):
    """Тарифы кнопками: цена в рублях и звёздах прямо на кнопке."""
    rows = []
    if trial_days:
        rows.append([btn(f"Попробовать бесплатно: {trial_days} дн.", cb="trial:start", style="success", icon="PREMIUM")])
    for r in price_rows(pct):
        label = f"{r['title']} · {r['rub']} ₽ · {r['stars']} Stars" + (f" (−{pct}%)" if pct else "")
        rows.append([btn(label, cb=f"buy:{r['code']}", style="primary", icon="CARD", fallback="💳")])
    rows.append([btn("Промокод", cb="promo", icon="PROMO")])
    rows.extend(docs_rows())
    back = "start:back" if origin == "start" else "menu:main"
    rows.append([btn("Назад", cb=back, style="danger", icon="BACK")])
    return kb(rows)
