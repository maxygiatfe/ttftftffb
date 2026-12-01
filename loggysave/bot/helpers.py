"""Чистые функции без базы и Telegram: удобно проверять отдельно."""
from datetime import date

from .emoji import te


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
        ("Тот самый Premium", "активируйте Premium", int(bool(st["premium"])), 1),
    ]


def achievements_text(items) -> str:
    done = sum(1 for _n, _h, cur, goal in items if cur >= goal)
    lines = []
    for name, hint, cur, goal in items:
        if cur >= goal:
            lines.append(f"✅ <b>{name}</b>")
        else:
            prog = f" ({cur}/{goal})" if goal > 1 else ""
            lines.append(f"🔒 {name}: {hint}{prog}")
    return f"{te('ACHIEVEMENTS', '🏆')} <b>Достижения: {done}/{len(items)}</b>\n\n<blockquote>" + "\n".join(lines) + "</blockquote>"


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
        f"{te('PREMIUM', '🙂')} <b>Тарифы LoggySave Premium</b>\n\n"
        "<blockquote>" + "\n\n".join(blocks) + "</blockquote>\n\n"
        f"{te('STARS', '⭐')} Telegram Stars и криптовалюта (CryptoBot). СБП и карты подключаются.\n"
        "Вопросы по оплате: /paysupport"
    )
