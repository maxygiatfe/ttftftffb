from html import escape

from .emoji import te
from .config import BACKUP_BOT_USERNAME, BOT_USERNAME

START = (
    f"<b>Привет! Я Фокси</b> {te('FOX', '🦊')}\n\n"
    "Я сохраняю новые сообщения и медиа из чатов, которые вы выберете. "
    "С Premium можно найти старую версию сообщения или прочитать сохранённую копию после удаления.\n\n"
    "Переписку до подключения я не увижу."
)

GUIDE = (
    f"{te('HOW', '💡')} <b>Подключение · 1 из 2</b>\n\n"
    "В настройках Telegram откройте «Автоматизация чатов» и добавьте бота. "
    "Нажмите на имя, чтобы скопировать его.\n\n"
    f"<code>@{escape(BOT_USERNAME)}</code>"
    + (f"\nЗапасное имя · <code>@{escape(BACKUP_BOT_USERNAME)}</code>"
       if BOT_USERNAME.lower() != BACKUP_BOT_USERNAME.lower() else "")
    + f"\n\n{te('SHIELD', '🛡')} Выберите только те чаты, которые хотите сохранять. "
    "Проверьте разрешения и сохраните настройки. Затем вернитесь сюда для проверки."
)

CONNECTED = (f"{te('FOX', '🦊')} <b>FoxySave подключён · 2 из 2</b>\n"
             "Новые сообщения из выбранных чатов будут появляться в архиве.")
MAIN = "<b>FoxySave</b> · Главное меню"


def home(u):
    name = escape(u.first_name or "друг")
    hint = ("Откройте «Мои чаты», чтобы найти переписку или посмотреть правки."
            if u.is_premium else "С Premium можно читать сохранённые сообщения и историю правок.")
    return f"<b>С возвращением, {name}!</b>\n\n{te('ON', '🟢')} Чаты подключены · {u.premium_label}\n\n{hint}"


def disconnected(premium: bool = False) -> str:
    return (
        "<b>FoxySave отключён</b>\n\nНовые сообщения больше не сохраняются. "
        "Уведомления и команды приостановлены. "
        + ("Ваш Premium остаётся активным. " if premium else "")
        + "Чтобы продолжить, подключите меня заново."
    )


RIGHTS = [
    ("can_reply", "отвечать"),
    ("can_read_messages", "отмечать прочитанным"),
    ("can_delete_sent_messages", "удалять свои сообщения"),
    ("can_delete_all_messages", "удалять любые сообщения"),
    ("can_edit_name", "менять имя"),
]


def profile(u) -> str:
    username = f" · @{escape(u.username)}" if u.username else ""
    conn = f"{te('ON', '🟢')} Чаты подключены" if u.connected else f"{te('OFF', '⚪')} Чаты отключены"
    rights = ", ".join(label for key, label in RIGHTS if (u.rights or {}).get(key))
    return (
        f"<b>{escape(u.first_name or 'Профиль')}{username}</b>\nID <code>{u.id}</code>\n\n"
        + (f"{te('ACHIEVEMENTS','🏆')} {escape(u.award_title)}\n" if u.award_title else "")
        + f"{conn}\n{u.premium_label}\n\n"
        + (f"<b>Разрешения Telegram</b>\n{rights or 'Нет дополнительных разрешений'}\n\n" if u.connected else "")
        + "<b>Уведомления</b>\nНажмите на кнопку, чтобы изменить настройку."
    )
