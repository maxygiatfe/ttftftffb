"""Чистые функции без базы и Telegram: удобно проверять отдельно."""
import html
from datetime import date

from .config import AI_ENABLED, CRYPTO_TOKEN, ROLLYPAY_ENABLED, ROLLYPAY_METHODS
from .emoji import te


_METHOD_LABEL = {"sbp": "СБП", "card": "банковские карты", "crypto": "криптовалюта"}


def pay_methods_text() -> str:
    """Какие способы оплаты реально включены (зависит от переменных окружения)."""
    parts = []
    if ROLLYPAY_ENABLED:
        parts += [_METHOD_LABEL[m] for m in ROLLYPAY_METHODS]
    parts.append("Telegram Stars")
    if CRYPTO_TOKEN and "криптовалюта" not in parts:
        parts.append("криптовалюта")
    return ", ".join(parts)


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(n) % 100
    if 11 <= n <= 14:
        return many
    n %= 10
    if n == 1:
        return one
    if 2 <= n <= 4:
        return few
    return many


def newyear_text(today: date) -> str:
    if today.month == 1 and today.day == 1:
        return f"{te('GIFT', '🎄')} С Новым годом!"
    d = (date(today.year + 1, 1, 1) - today).days
    return f"{te('GIFT', '🎄')} До Нового года {d} {plural(d, 'день', 'дня', 'дней')}"


def year_summary(st: dict, year: int) -> str:
    return (
        f"{te('GIFT', '🎁')} <b>Итоги {year} года</b>\n\n"
        f"Сообщений сохранено: {st['saved']}\n"
        f"— ваших: {st['mine']}\n"
        f"— от собеседников: {st['theirs']}\n"
        f"Удалённых поймано: {st['deleted']}\n"
        f"Правок поймано: {st['edits']}"
    )


def achievements(st: dict) -> list[tuple[str, str, int, int]]:
    """(название, как получить, сейчас, цель)"""
    return [
        ("Первое подключение", "подключите бота", int(bool(st["connected"])), 1),
        ("Первая сотня", "сохраните 100 сообщений", st["saved"], 100),
        ("Тысяча", "сохраните 1000 сообщений", st["saved"], 1000),
        ("Поймал удалённое", "увидьте удалённое сообщение", st["deleted"], 1),
        ("Охотник", "поймайте 25 удалённых", st["deleted"], 25),
        ("Ловец правок", "поймайте изменённое сообщение", st["edits"], 1),
        ("Библиотекарь", "добавьте 5 сообщений в «Мои важные»", st["bookmarks"], 5),
        ("Foxy Premium", "активируйте Premium", int(bool(st["premium"])), 1),
    ]


def achievements_text(items) -> str:
    done = sum(1 for _n, _h, cur, goal in items if cur >= goal)
    lines = []
    for name, hint, cur, goal in items:
        if cur >= goal:
            lines.append(f"{te('OK', '✅')} <b>{name}</b>")
        else:
            prog = f" ({cur}/{goal})" if goal > 1 else ""
            lines.append(f"{te('LOCK', '🔒')} {name}: {hint}{prog}")
    return f"{te('ACHIEVEMENTS', '🏆')} <b>Достижения: {done}/{len(items)}</b>\n\n<blockquote>" + "\n".join(lines) + "</blockquote>"


def paywall_text(kind: str, who: str, count: int = 1, type_label: str | None = None) -> str:
    """Уведомление для пользователя без Premium: факт удаления или правки виден, а сам текст скрыт."""
    if kind == "deleted":
        title = "Удалено сообщение" if count == 1 else f"Удалено сообщений: {count}"
        if type_label and count == 1:
            title += f" · {type_label}"
        head = te("TRASH", "🗑")
        hint = "Подключите Premium, чтобы увидеть сообщение" if count == 1 else "Подключите Premium, чтобы увидеть сообщения"
    else:
        title, head = "Изменено сообщение", te("EDIT", "✏️")
        hint = "Подключите Premium, чтобы увидеть, что было написано раньше"
    return (f"{head} <b>{title}</b>\n{te('PROFILE', '👤')} {who}\n\n"
            f"<blockquote>{te('LOCK', '🔒')} <b>Текст скрыт</b>\n{hint}</blockquote>")


def premium_text(rows: list[dict], pct: int = 0, code: str | None = None) -> str:
    """Экран Premium: что входит и цены сразу, в рублях и звёздах (rows из pricing.price_rows)."""
    lines = []
    for r in rows:
        rub = f"<b>{r['rub']} ₽</b>" if not pct else f"<s>{r['rub_base']}</s> <b>{r['rub']} ₽</b>"
        line = f"<b>{r['title']}</b>  {rub} · {r['stars']} {te('STARS', '⭐')}"
        if r["days"] and r["days"] >= 300:
            line += f" · ≈{round(r['rub'] / (r['days'] / 30))} ₽/мес"
        lines.append(line)
    head = "Тарифы" + (f" · скидка {pct}% по промокоду {html.escape(code or '')}" if pct else "")
    return (
        f"{te('PREMIUM', '🙂')} <b>Foxy Premium</b>\n\n"
        f"<blockquote>— {te('AUTOREPLY', '💬')} Архив переписок в «Моих чатах»\n"
        f"— {te('NOTIFY', '🔔')} Удалённые сообщения и история правок\n"
        f"— {te('PIN', '📌')} Закладки и команды в чатах</blockquote>\n\n"
        f"<b>{head}</b>\n<blockquote>" + "\n".join(lines) + "</blockquote>\n\n"
        f"{te('CARD', '💳')} Оплата: {pay_methods_text()}\n"
    )


def tariffs_text(plans: dict, usd: dict, rub: dict) -> str:
    """Тарифы в звёздах, рублях и долларах. plans: код -> (название, дней|None, звёзды)."""
    blocks = []
    for code, (title, days, stars) in plans.items():
        period = f"{days} {plural(days, 'день', 'дня', 'дней')}" if days else "бессрочно"
        blocks.append(
            f"<b>{title}</b> · {period}\n"
            f"{te('STARS', '⭐')} {stars}   ·   {rub[code]} ₽   ·   ${usd[code]:.2f}"
        )
    return (
        f"{te('PREMIUM', '🙂')} <b>Тарифы Foxy Premium</b>\n\n"
        "<blockquote>" + "\n\n".join(blocks) + "</blockquote>\n\n"
        f"{te('STARS', '⭐')} Оплата: {pay_methods_text()}.\n"
        "Вопросы по оплате: /paysupport"
    )


CHAT_CMD_RE = r"^\.(нг|итог|наша\s+стата|команды|мут|размут)\s*$"  # команды владельца в чатах


def commands_menu_text() -> str:
    return (
        f"{te('COMMANDS', '📋')} <b>КОМАНДЫ</b>\n\n"
        "<blockquote>Чтобы посмотреть команды прямо в чате, напишите в личной переписке <code>.команды</code></blockquote>\n\n"
        "Выберите, где нужна команда:"
    )


def chat_commands_text() -> str:
    return (
        f"{te('CHAT_CMDS', '💬')} <b>КОМАНДЫ В ЧАТАХ ЛС</b>\n\n"
        "<code>.нг</code> — сколько дней до Нового года\n\n"
        "<code>.итог</code> — ваши итоги года в FoxySave\n\n"
        "<code>.наша стата</code> — статистика этой переписки\n\n"
        "<code>.мут</code> — заглушить собеседника: в чате появится «Мут включён» с кнопкой «Выключить», "
        "а его новые сообщения будут сразу удаляться, бот в этом чате молчит. "
        "Нужны Premium и право «Удаление любых сообщений»\n\n"
        "<code>.размут</code> — снять мут\n\n"
        "<code>.команды</code> — прислать этот список вам в бот\n\n"
        "<blockquote>Команды пишите с точкой в начале, в личных сообщениях. Результат (кроме .команды) увидит и собеседник. "
        "Чтобы сама команда исчезала, выдайте боту право «удалять свои» сообщения.</blockquote>"
    )


def bot_commands_text() -> str:
    return (
        f"{te('BOT_CMDS', '🤖')} <b>КОМАНДЫ В БОТЕ</b>\n\n"
        "/start — главное меню\n"
        "/commands — список команд\n"
        "/tariffs — тарифы\n"
        "/paysupport — поддержка по оплате\n"
        "/privacy и /terms — документы\n"
        "/ref — пригласить друзей\n"
        "/export — выгрузить мои данные\n"
        "/delete_my_data — удалить мои данные\n\n"
        "<code>.итог</code> — личный итог года\n\n"
        "<code>.статистика</code> — ваша статистика\n\n"
        "<code>.неделя</code> или /week — дайджест недели\n\n"
        "<blockquote>Эти команды пишите прямо в чат с ботом.</blockquote>"
    )


def my_stats_text(st: dict) -> str:
    return (
        f"{te('STATS', '📊')} <b>Ваша статистика</b>\n\n"
        f"Сообщений сохранено: {st['saved']}\n"
        f"— ваших: {st['mine']}\n"
        f"— от собеседников: {st['theirs']}\n"
        f"Удалённых поймано: {st['deleted']}\n"
        f"Правок поймано: {st['edits']}\n"
        f"В «Мои важные»: {st['bookmarks']}"
    )


def chat_summary(st: dict) -> str:
    since = f"\nПереписка с {st['first']:%d.%m.%Y}" if st.get("first") else ""
    return (
        f"{te('STATS', '📊')} <b>Наша статистика</b>\n\n"
        f"Сообщений: {st['total']} (ваших {st['mine']}, собеседника {st['total'] - st['mine']})\n"
        f"Удалено: {st['deleted']} · изменено: {st['edits']}{since}"
    )


_BARS = "▁▂▃▄▅▆▇█"
_WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]


def sparkline(counts: list[int]) -> str:
    """Столбики по дням: ▁ (мало) … █ (максимум недели). Дни без сообщений: пустая точка."""
    top = max(counts, default=0)
    if top <= 0:
        return "·" * len(counts)
    return "".join("·" if c <= 0 else _BARS[min(len(_BARS) - 1, round(c / top * (len(_BARS) - 1)))] for c in counts)


def streak(counts: list[int]) -> int:
    """Сколько последних дней подряд были сообщения. Если сегодня ещё пусто, серия считается до вчера."""
    items = list(counts)
    if items and items[-1] == 0:
        items.pop()
    n = 0
    for c in reversed(items):
        if c <= 0:
            break
        n += 1
    return n


def week_digest(st: dict) -> str:
    """Дайджест недели (st из stats.weekly_stats). Только счётчики и имя собеседника, без текста сообщений."""
    days = st["days"]
    counts = [c for _d, c in days]
    if st["saved"] == 0 and not st["deleted"] and not st["edits"]:
        return (f"{te('STATS', '📊')} <b>Дайджест недели</b>\n\n"
                "За последние 7 дней сообщений не сохранено. Как только кто-то напишет, здесь появится сводка.")
    best_day, best = max(days, key=lambda x: x[1])
    lines = [
        f"{te('STATS', '📊')} <b>Дайджест недели</b>",
        "",
        f"<code>{sparkline(counts)}</code>",
        f"{days[0][0]:%d.%m} — {days[-1][0]:%d.%m}",
        "",
        f"Сохранено: <b>{st['saved']}</b>",
        f"Удалённых поймано: <b>{st['deleted']}</b>",
        f"Правок поймано: <b>{st['edits']}</b>",
        f"Самый живой день: <b>{_WEEKDAYS[best_day.weekday()]}</b> ({best})" if best else "Новых сообщений нет.",
    ]
    if st.get("top_chat"):
        _cid, n, name = st["top_chat"]
        lines.append(f"Больше всего переписки: <b>{html.escape(name) if name else 'без имени'}</b> ({n})")
    run = streak(counts)
    if run >= 2:
        lines.append(f"{te('FIRE', '🔥')} Серия: <b>{run} {plural(run, 'день', 'дня', 'дней')}</b> подряд")
    return "\n".join(lines)
