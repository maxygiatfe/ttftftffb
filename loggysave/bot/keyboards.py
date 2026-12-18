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
        [btn("Подключить FoxySave", cb="start:how", style="primary", icon="HOW")],
        [btn("Посмотреть пример", cb="start:example", icon="HISTORY")],
        [btn("Foxy Premium", cb="premium:start", icon="PREMIUM"),
         btn("Поддержка", cb="menu:support", icon="TOOLS")],
        *docs_rows(),
    ])


def disconnected_kb():
    return kb([[btn("Подключить заново", cb="start:how", style="primary", icon="HOW")],
               [btn("Главное меню", cb="menu:main", icon="BACK")]])


def back_start_kb():
    return kb([[btn("Назад", cb="start:back", icon="BACK")]])


def guide_kb(retry=False):
    return kb([
        [btn("Открыть настройки", url="tg://settings/edit", style="primary", icon="TOOLS")],
        [btn("Проверить ещё раз" if retry else "Проверить подключение", cb="start:check", style="success", icon="OK")],
        *([[btn("Инструкция", cb="start:how", icon="HOW"), btn("Поддержка", cb="menu:support", icon="TOOLS")]] if retry else []),
        [btn("Назад", cb="start:back", icon="BACK")],
    ])


def chats_button():
    return (
        btn("Мои чаты", web_app=WebAppInfo(url=WEBAPP_URL), style="primary", icon="CHATS")
        if WEBAPP_URL
        else btn("Мои чаты", cb="chats", style="primary", icon="CHATS")
    )


def main_kb(u):
    return kb([
        [chats_button()],
        [btn("Профиль", cb="menu:profile", icon="PROFILE"), btn("Мой статус", cb="menu:status", icon="STATUS")],
        [btn("Foxy Premium", cb="premium:menu", icon="PREMIUM"), btn("Друзья", cb="menu:ref", icon="PROMO")],
        [btn("Ещё", cb="menu:more", icon="COMMANDS"), btn("Поддержка", cb="menu:support", icon="TOOLS")],
    ])


def profile_kb(u):
    rows = []
    for label, key in (("Удаления", "deleted"), ("Правки", "edited")):
        enabled = getattr(u, "notify_" + key)
        rows.append([btn(label + (" · вкл." if enabled else " · выкл."), cb="toggle:" + key)])
    enabled = u.renewal_enabled is not False
    rows.append([btn("Продление · " + ("напоминать" if enabled else "выкл."),
                     cb="renew:off" if enabled else "renew:on",icon="NOTIFY")])
    if not u.connected:
        rows.append([btn("Подключить чаты", cb="start:how", style="primary")])
    return kb(rows + [[btn("Назад", cb="menu:main", icon="BACK")]])


def back_menu_kb():
    return kb([[btn("Назад", cb="menu:main", icon="BACK")]])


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
    rows.append([btn("Назад", cb=back, icon="BACK")])
    return kb(rows)
