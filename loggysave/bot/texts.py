from .config import BOT_USERNAME
from .emoji import te

START = "Сделаем это?"

GUIDE = (
    "1. Настройки профиля - tg://settings/edit\n\n"
    "2. \"Автоматизация чатов\"\n\n"
    f"3. В поиск <code>{BOT_USERNAME.lower()}</code> - добавить\n\n"
    "4. Дайте все права на сообщения"
)

PREMIUM = (
    f"{te('PREMIUM', '🙂')} <b>PREMIUM</b>\n\n"
    "<b>После покупки вам станет доступно:</b>\n\n"
    f"<blockquote>— {te('AUTOREPLY', '💬')} Сохранение ваших чатов и мини-апп «Мои чаты» с фото, видео и голосовыми\n"
    f"— {te('NOTIFY', '🔔')} Содержимое удалённых и изменённых сообщений, история правок\n"
    f"— {te('AUTOREPLY', '💬')} Автоответчик от вашего имени\n"
    f"— {te('PIN', '📌')} «Мои важные» и команды прямо в чатах\n"
    f"— {te('NOADS', '🚫')} Никакой рекламы и обязательных подписок</blockquote>\n\n"
    "<i>В разработке (в покупку пока не входит): ИИ-автоответчик и Telegram-статус.</i>"
)

CONNECTED = f"Бот успешно подключён {te('CLOVER', '🍀')}\n\nУправление ботом:"
DISCONNECTED = "Бот отключён. Чтобы подключить снова, откройте «Автоматизация чатов» в настройках Telegram."
MAIN = "Управление ботом:"

RIGHTS = [
    ("can_reply", "отвечать"),
    ("can_read_messages", "отмечать прочитанным"),
    ("can_delete_sent_messages", "удалять свои"),
    ("can_delete_all_messages", "удалять любые"),
    ("can_edit_name", "менять имя"),
]


def profile(u) -> str:
    uname = f"@{u.username}" if u.username else "—"
    conn = "Подключение активно" if u.connected else "Подключение не активно"
    lines = "\n".join(
        f"{te('ON', '🟢') if u.rights.get(k) else te('OFF', '🔴')} {label}" for k, label in RIGHTS
    )
    return (
        "<b>Мой профиль</b>\n\n"
        f"<blockquote>Имя {u.first_name}\n"
        f"Юзернейм {uname}\n"
        f"ID <code>{u.id}</code>\n"
        f"{u.premium_label}\n"
        f"{conn}</blockquote>\n\n"
        f"<b>Доступ, который вы выдали боту в настройках:</b>\n{lines}"
    )
