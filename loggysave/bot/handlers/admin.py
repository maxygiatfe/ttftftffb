import asyncio
import html
import logging
import platform
import secrets
from hashlib import sha256
import time
from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import BaseFilter, Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy import func, or_, select

from .. import secure, analytics, config
from ..media import send_photo
from ..config import ADMIN_IDS, BOT_USERNAME, CRYPTO_TOKEN, PRIVACY_URL, SUPPORT_CONTACT, TERMS_URL, WEBAPP_URL
from ..db import (PLANS, Payment, Promo, SavedMessage, Session, User, engine, find_user, grant_premium, now,
                  revoke_premium)
from ..emoji import te
from ..keyboards import btn, kb
from ..shop import norm_code, revoke_purchase

log = logging.getLogger(__name__)
STARTED = now()
PAGE = 8


class IsAdmin(BaseFilter):
    async def __call__(self, event) -> bool:
        return bool(event.from_user and event.from_user.id in ADMIN_IDS)


router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())


class Form(StatesGroup):
    give = State()
    revoke = State()
    find = State()
    dm = State()           # сообщение конкретному пользователю
    promo_new = State()    # создание промокода
    source = State()
    bc_msg = State()       # ждём сообщение для рассылки
    bc_confirm = State()   # подтверждение рассылки


# ───────────── общие куски ─────────────

def panel_kb():
    return kb([
        [btn("Статистика", cb="adm:stats", style="primary", icon="STATS"), btn("Платежи", cb="adm:pay:0", style="primary", icon="STARS")],
        [btn("Выручка", cb="adm:report:7", icon="CARD"), btn("Источники", cb="adm:sources:30:0", icon="PROMO")],
        [btn("Пользователи", cb="adm:us:all:0", icon="PROFILE"), btn("Найти", cb="adm:find", icon="CHATS")],
        [btn("Рассылка", cb="adm:bc", style="success", icon="NOTIFY"), btn("Промокоды", cb="adm:promos", icon="PROMO")],
        [btn("Выдать Premium", cb="adm:give", style="success", icon="PLUS"), btn("Забрать Premium", cb="adm:revoke", style="danger", icon="MINUS")],
        [btn("Система", cb="adm:sys", icon="TOOLS"), btn("Команды", cb="adm:cmds", icon="COMMANDS")],
    ])


def back_panel_row():
    return [btn("В панель", cb="adm:cancel", style="danger", icon="BACK")]


def plans_kb():
    rows = [[btn(title, cb=f"adm:plan:{code}", style="success")] for code, (title, _d, _s) in PLANS.items()]
    rows.append([btn("Отмена", cb="adm:cancel", style="danger")])
    return kb(rows)


CANCEL_KB = kb([[btn("Отмена", cb="adm:cancel", style="danger")]])
PANEL = f"{te('TOOLS', '🛠')} <b>Админ-панель FoxySave</b>\n\nВыберите раздел."
COMMANDS = (
    f"{te('COMMANDS', '📋')} <b>Команды админа</b>\n\n"
    "/admin — панель\n"
    "/user &lt;id|@username&gt; — карточка пользователя\n"
    "/give &lt;id|@username&gt; &lt;week|month|year|forever&gt;\n"
    "/revoke &lt;id|@username&gt;\n"
    "/ban, /unban &lt;id|@username&gt;\n"
    "/promo_add &lt;код&gt; &lt;процент&gt; [лимит], /promo_del &lt;код&gt;, /promos\n"
    "/refund &lt;номер платежа&gt; — вернуть звёзды\n"
    "/broadcast &lt;текст&gt; — быстрая рассылка всем\n"
    "/emojiid — узнать ID премиум-эмодзи\n"
    "/ping — скорость ответа Telegram и базы"
)


def esc(s) -> str:
    return html.escape(str(s or ""))


def prem_expr():
    """Активный Premium (NULL в базе не ломает условие)."""
    return or_(User.premium_forever.is_(True), func.coalesce(User.premium_until, datetime(1970, 1, 1)) > now())


def card(u: User) -> str:
    uname = f"@{esc(u.username)}" if u.username else "—"
    return (
        f"<b>{esc(u.first_name) or 'Без имени'}</b> {uname}\nID <code>{u.id}</code>\n"
        f"{u.premium_label}\nПодключён: {'да' if u.connected else 'нет'}"
        + (f"\n{te('NOADS', '🚫')} Заблокирован" if u.banned else "")
    )


async def notify(bot: Bot, uid: int, text: str):
    try:
        await bot.send_message(uid, text)
    except Exception:
        pass


async def edit(c: CallbackQuery, text: str, markup=None):
    try:
        await c.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as e:
        if "not modified" not in str(e):
            raise


@router.message(Command("ping"))
async def ping(m: Message, bot: Bot):
    """Замер скорости: ответ Telegram API, запрос в базу и задержка цикла событий (для сравнения регионов и проверки оптимизаций)."""
    t = time.perf_counter()
    await bot.get_me()
    tg = (time.perf_counter() - t) * 1000
    t = time.perf_counter()
    async with Session() as s:
        await s.execute(select(1))
    db = (time.perf_counter() - t) * 1000
    t = time.perf_counter()
    await asyncio.sleep(0)
    loop = (time.perf_counter() - t) * 1000
    await m.answer(f"<b>Пинг</b>\nTelegram API: <b>{tg:.0f} мс</b>\nБаза данных: <b>{db:.0f} мс</b>\n"
                   f"Цикл событий: {loop:.1f} мс\nuvloop: {'да' if 'uvloop' in type(asyncio.get_running_loop()).__module__ else 'нет'}")


@router.message(Command("emojiid"))
async def emoji_ids(m: Message):
    """ID премиум-эмодзи: пришлите /emojiid и сразу эмодзи, либо ответьте командой на сообщение с ними."""
    found = []
    for msg in (m, m.reply_to_message):
        if msg is None:
            continue
        text = msg.text or msg.caption or ""
        for e in (msg.entities or msg.caption_entities or []):
            if e.type == "custom_emoji" and e.custom_emoji_id:
                found.append((e.custom_emoji_id, e.extract_from(text)))
    if not found:
        return await m.answer("Не нашёл премиум-эмодзи. Отправьте <code>/emojiid</code> и сразу после него нужные эмодзи, "
                              "или ответьте этой командой на сообщение, где они есть.")
    seen, lines = set(), []
    for eid, ch in found:
        if eid not in seen:
            seen.add(eid)
            lines.append(f'<tg-emoji emoji-id="{eid}">{html.escape(ch)}</tg-emoji> <code>{eid}</code>')
    await m.answer("ID премиум-эмодзи:\n\n" + "\n".join(lines[:40]))


@router.message(Command("admin"))
async def admin(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(await dashboard(), reply_markup=panel_kb())


@router.callback_query(F.data == "adm:cancel")
async def cancel(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await edit(c, await dashboard(), panel_kb())
    await c.answer()


@router.callback_query(F.data == "adm:cmds")
async def cmds(c: CallbackQuery):
    await edit(c, COMMANDS, kb([back_panel_row()]))
    await c.answer()


# ───────────── статистика ─────────────

def periods(section, days):
    suffix = ":0" if section == "sources" else ""
    return [btn(label, cb=f"adm:{section}:{n}{suffix}", style="primary" if days==n else None)
            for n,label in analytics.PERIODS.items()]


def stats_keys():
    return kb([periods("report", None), [btn("Источники", cb="adm:sources:30:0"),
               btn("Обновить", cb="adm:stats", icon="STATS")], back_panel_row()])


async def dashboard():
    async with Session() as s:
        since = analytics.day_start(now(),1)
        total, active, new = (await s.execute(select(
            func.count(User.id),analytics.tally(prem_expr()),analytics.tally(User.created_at >= since)
        ))).one()
        revenue = await analytics.payments(s, Payment.paid_at >= since)
    return (PANEL.split("\n")[0] + f"\n\nПользователи · <b>{total}</b>   Premium · <b>{active}</b>"
            f"\n\n<b>Сегодня</b> · {config.TZ}\nНовых пользователей · {new}\n"
            f"Оплаты · {analytics.money(revenue)}")


async def stats_text():
    async with Session() as s:
        return await analytics.overview(s)


@router.callback_query(F.data == "adm:stats")
async def stats(c: CallbackQuery):
    await c.answer()
    await edit(c, await stats_text(), stats_keys())


@router.message(Command("stats"))
async def stats_cmd(m: Message):
    await m.answer(await stats_text(), reply_markup=stats_keys())


def report_keys(days):
    return kb([periods("report",days), [btn("Источники",cb=f"adm:sources:{days}:0"),
               btn("Обзор",cb="adm:stats")], back_panel_row()])


@router.callback_query(F.data.regexp(r"^adm:report:(0|1|7|30)$"))
async def report(c: CallbackQuery):
    await c.answer()
    days = int(c.data.split(":")[2])
    async with Session() as s:
        text = await analytics.report(s, days)
    await edit(c, text, report_keys(days))


def pager(prefix, page, more):
    nav = []
    if page:
        nav.append(btn("‹ Назад", cb=f"{prefix}:{page-1}"))
    if more:
        nav.append(btn("Далее ›", cb=f"{prefix}:{page+1}"))
    return [nav] if nav else []


def source_keys(days, page, more):
    return kb([periods("sources",days), *pager(f"adm:sources:{days}",page,more),
               [btn("Создать ссылку",cb="adm:source",icon="PLUS",style="success"),
                btn("Выручка",cb=f"adm:report:{days}")],back_panel_row()])


@router.callback_query(F.data.regexp(r"^adm:sources:(0|1|7|30):[0-9]{1,6}$"))
async def acquisition(c: CallbackQuery):
    await c.answer()
    days, page = map(int,c.data.split(":")[2:])
    async with Session() as s:
        text, more = await analytics.sources(s,days,page)
    await edit(c,text,source_keys(days,page,more))


@router.callback_query(F.data == "adm:source")
async def ask_tag(c: CallbackQuery, state: FSMContext):
    await state.set_state(Form.source)
    await edit(c, "Пришлите короткую метку площадки, например <code>winter_post</code>. "
               "До 32 латинских букв, цифр, дефисов или подчёркиваний.", CANCEL_KB)
    await c.answer()


@router.message(Form.source)
async def link_from_tag(m: Message, state: FSMContext):
    tag = analytics.source_tag((m.text or "").strip())
    if not tag:
        return await m.answer("Проверьте метку. Пример · <code>winter_post</code>", reply_markup=CANCEL_KB)
    await state.clear()
    await m.answer(f"<b>Ссылка для публикации</b>\n\n<code>https://t.me/{esc(BOT_USERNAME)}?start=src_{tag}</code>\n\n"
                   "В отчёте учитываются только первые регистрации. Одинаковые метки объединяются.",
                   reply_markup=kb([[btn("Источники",cb="adm:sources:30:0")],back_panel_row()]))



# ───────────── система ─────────────

@router.callback_query(F.data == "adm:sys")
async def system(c: CallbackQuery):
    db = engine.dialect.name
    up = now() - STARTED
    ok = lambda v: "да" if v else "нет"  # noqa: E731
    warn = f"\n{te('WARN', '⚠️')} SQLite: база пропадёт при деплое. Подключите PostgreSQL." if db == "sqlite" else ""
    text = (
        f"{te('TOOLS', '🛠')} <b>Система</b>\n\n"
        f"Бот: @{esc(BOT_USERNAME)}\nАптайм: {up.days} д {up.seconds // 3600} ч {up.seconds % 3600 // 60} мин\n"
        f"Python {platform.python_version()}\n\n"
        f"База: {db}{warn}\nШифрование текстов: {ok(secure.ENABLED)}\n"
        f"CryptoBot подключён: {ok(CRYPTO_TOKEN)}\nМини-апп (WEBAPP_URL): {ok(WEBAPP_URL)}\n"
        f"Контакт поддержки: {esc(SUPPORT_CONTACT) or 'не задан'}\n"
        f"Политика: {ok(PRIVACY_URL)} · Соглашение: {ok(TERMS_URL)}"
    )
    await edit(c, text, kb([[btn("Обновить", cb="adm:sys", icon="TOOLS")], back_panel_row()]))
    await c.answer()


# ───────────── пользователи ─────────────

FILTERS = {"all": "Все", "premium": "Premium", "connected": "Подкл.", "banned": "Блок"}


def user_filter(kind: str):
    return {"all": [], "premium": [prem_expr()], "connected": [User.connected.is_(True)], "banned": [User.banned.is_(True)]}[kind]


@router.callback_query(F.data.startswith("adm:us:"))
async def users_list(c: CallbackQuery):
    _, _, kind, page = c.data.split(":")
    page = int(page)
    if kind not in FILTERS:
        return await c.answer()
    async with Session() as s:
        total = await s.scalar(select(func.count()).select_from(User).where(*user_filter(kind))) or 0
        pages = max(1, -(-total // PAGE))
        page = min(max(page, 0), pages - 1)
        rows = (await s.execute(select(User).where(*user_filter(kind)).order_by(User.created_at.desc())
                                .offset(page * PAGE).limit(PAGE))).scalars().all()
    buttons = [[btn(f"{(u.first_name or 'Без имени')[:16]}{(' @' + u.username) if u.username else ''} · {u.id}", cb=f"adm:u:{u.id}")]
               for u in rows]
    chips = [btn(label, cb=f"adm:us:{key}:0", style="primary" if key == kind else None) for key, label in FILTERS.items()]
    nav = []
    if page > 0:
        nav.append(btn("◀", cb=f"adm:us:{kind}:{page - 1}"))
    if page < pages - 1:
        nav.append(btn("▶", cb=f"adm:us:{kind}:{page + 1}"))
    text = f"{te('PROFILE', '👥')} <b>Пользователи</b> · {FILTERS[kind]}: {total}\nСтраница {page + 1} из {pages}"
    await edit(c, text, kb([chips, *buttons, *([nav] if nav else []), back_panel_row()]))
    await c.answer()


async def user_view(uid: int):
    async with Session() as s:
        u = await s.get(User, uid)
        if u is None:
            return None, None
        saved = await s.scalar(select(func.count()).select_from(SavedMessage).where(SavedMessage.owner_id == uid)) or 0
        caught = await s.scalar(select(func.count()).select_from(SavedMessage).where(
            SavedMessage.owner_id == uid, SavedMessage.deleted_at.is_not(None))) or 0
        pays = (await s.execute(select(Payment).where(Payment.user_id == uid).order_by(Payment.id.desc()).limit(3))).scalars().all()
    pay_lines = "\n".join(f"#{p.id} · {PLANS[p.plan][0] if p.plan in PLANS else p.plan} · {p.status}" for p in pays) or "нет"
    text = (f"{card(u)}\nС нами с {u.created_at:%d.%m.%Y}\n"
            f"Сохранено сообщений: {saved} (удалённых: {caught})\nПоследние платежи:\n{pay_lines}")
    rows = [
        [btn("Выдать Premium", cb=f"adm:ug:{uid}", style="success", icon="PLUS"), btn("Забрать", cb=f"adm:ur:{uid}", style="danger", icon="MINUS")],
        [btn("Написать", cb=f"adm:um:{uid}", icon="NOTIFY")],
    ]
    if uid not in ADMIN_IDS:
        rows[1].append(btn("Разблокировать" if u.banned else "Заблокировать", cb=f"adm:ub:{uid}", style="success" if u.banned else "danger"))
    rows.append([btn("К списку", cb="adm:us:all:0"), *back_panel_row()])
    return text, kb(rows)


async def show_user(c: CallbackQuery, uid: int, note: str = ""):
    text, markup = await user_view(uid)
    if text is None:
        return await c.answer("Пользователь не найден", show_alert=True)
    await edit(c, (note + "\n\n" if note else "") + text, markup)


@router.callback_query(F.data.regexp(r"^adm:u:\d+$"))
async def user_open(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_user(c, int(c.data.split(":")[2]))
    await c.answer()


@router.message(Command("user"))
async def user_cmd(m: Message, command: CommandObject):
    async with Session() as s:
        u = await find_user(s, command.args or "")
    if u is None:
        return await m.answer("Формат: /user &lt;id|@username&gt;")
    text, markup = await user_view(u.id)
    await m.answer(text, reply_markup=markup)


@router.callback_query(F.data.regexp(r"^adm:ug:\d+$"))
async def user_give(c: CallbackQuery):
    uid = int(c.data.split(":")[2])
    rows = [[btn(title, cb=f"adm:ugp:{uid}:{code}", style="success")] for code, (title, _d, _s) in PLANS.items()]
    rows.append([btn("Назад", cb=f"adm:u:{uid}", style="danger", icon="BACK")])
    await edit(c, "Выберите тариф:", kb(rows))
    await c.answer()


@router.callback_query(F.data.startswith("adm:ugp:"))
async def user_give_apply(c: CallbackQuery, bot: Bot):
    _, _, uid, plan = c.data.split(":")
    uid = int(uid)
    if plan not in PLANS:
        return await c.answer()
    async with Session() as s:
        u = await s.get(User, uid)
        if u is None:
            return await c.answer("Пользователь не найден", show_alert=True)
        grant_premium(u, plan)
        await s.commit()
    await notify(bot, uid, f"{te('GIFT', '🎁')} Вам выдан Premium: {PLANS[plan][0]}")
    await show_user(c, uid, f"{te('OK', '✅')} Выдано: {PLANS[plan][0]}")
    await c.answer()


@router.callback_query(F.data.regexp(r"^adm:ur:\d+$"))
async def user_revoke(c: CallbackQuery, bot: Bot):
    uid = int(c.data.split(":")[2])
    async with Session() as s:
        u = await s.get(User, uid)
        if u is None:
            return await c.answer("Пользователь не найден", show_alert=True)
        revoke_premium(u)
        await s.commit()
    await notify(bot, uid, "Ваш Premium был отключён администратором.")
    await show_user(c, uid, f"{te('OK', '✅')} Premium снят")
    await c.answer()


@router.callback_query(F.data.regexp(r"^adm:ub:\d+$"))
async def user_ban(c: CallbackQuery):
    uid = int(c.data.split(":")[2])
    if uid in ADMIN_IDS:
        return await c.answer("Админа блокировать нельзя", show_alert=True)
    async with Session() as s:
        u = await s.get(User, uid)
        if u is None:
            return await c.answer("Пользователь не найден", show_alert=True)
        u.banned = not u.banned
        await s.commit()
    await show_user(c, uid, f"{te('OK', '✅')} {'Заблокирован' if u.banned else 'Разблокирован'}")
    await c.answer()


@router.callback_query(F.data.regexp(r"^adm:um:\d+$"))
async def user_dm(c: CallbackQuery, state: FSMContext):
    await state.set_state(Form.dm)
    await state.update_data(uid=int(c.data.split(":")[2]))
    await edit(c, "Пришлите сообщение для пользователя (текст, фото, файл — что угодно).", CANCEL_KB)
    await c.answer()


@router.message(Form.dm)
async def user_dm_send(m: Message, state: FSMContext, bot: Bot):
    uid = (await state.get_data()).get("uid")
    await state.clear()
    try:
        await bot.copy_message(uid, m.chat.id, m.message_id)
        note = f"{te('OK', '✅')} Отправлено"
    except Exception as e:
        note = f"Не удалось отправить: {esc(e)}"
    text, markup = await user_view(uid)
    await m.answer(f"{note}\n\n{text}", reply_markup=markup)


# ───────────── поиск и выдача по ID ─────────────

@router.callback_query(F.data.in_({"adm:give", "adm:revoke", "adm:find"}))
async def ask_user(c: CallbackQuery, state: FSMContext):
    st = {"adm:give": Form.give, "adm:revoke": Form.revoke, "adm:find": Form.find}[c.data]
    await state.set_state(st)
    await edit(c, "Пришлите ID или @username пользователя.", CANCEL_KB)
    await c.answer()


@router.message(Form.give)
async def give_pick(m: Message, state: FSMContext):
    async with Session() as s:
        u = await find_user(s, m.text or "")
        if u is None and (m.text or "").strip().isdigit():
            u = User(id=int(m.text.strip()))  # выдать можно и тому, кто ещё не запускал бота
            s.add(u)
            await s.commit()
    if u is None:
        return await m.answer("Не нашёл такого пользователя. Пришлите числовой ID.", reply_markup=CANCEL_KB)
    await state.update_data(uid=u.id)
    await m.answer(f"{card(u)}\n\nВыберите тариф:", reply_markup=plans_kb())


@router.callback_query(F.data.startswith("adm:plan:"))
async def give_apply(c: CallbackQuery, state: FSMContext, bot: Bot):
    plan = c.data.split(":")[2]
    uid = (await state.get_data()).get("uid")
    if not uid or plan not in PLANS:
        return await c.answer("Сначала выберите пользователя", show_alert=True)
    async with Session() as s:
        u = await s.get(User, uid)
        grant_premium(u, plan)
        await s.commit()
    await state.clear()
    await edit(c, f"{te('OK', '✅')} Выдано: {PLANS[plan][0]}\n\n{card(u)}", panel_kb())
    await notify(bot, uid, f"{te('GIFT', '🎁')} Вам выдан Premium: {PLANS[plan][0]}")
    await c.answer()


@router.message(Form.revoke)
async def revoke_apply(m: Message, state: FSMContext, bot: Bot):
    async with Session() as s:
        u = await find_user(s, m.text or "")
        if u is None:
            return await m.answer("Не нашёл такого пользователя.", reply_markup=CANCEL_KB)
        revoke_premium(u)
        await s.commit()
    await state.clear()
    await m.answer(f"{te('OK', '✅')} Premium снят\n\n{card(u)}", reply_markup=panel_kb())
    await notify(bot, u.id, "Ваш Premium был отключён администратором.")


@router.message(Form.find)
async def find_apply(m: Message, state: FSMContext):
    async with Session() as s:
        u = await find_user(s, m.text or "")
    await state.clear()
    if u is None:
        return await m.answer("Не нашёл такого пользователя.", reply_markup=panel_kb())
    text, markup = await user_view(u.id)
    await m.answer(text, reply_markup=markup)


@router.message(Command("give"))
async def give_cmd(m: Message, command: CommandObject, bot: Bot):
    args = (command.args or "").split()
    if len(args) != 2 or args[1] not in PLANS:
        return await m.answer("Формат: /give &lt;id|@username&gt; &lt;week|month|year|forever&gt;")
    async with Session() as s:
        u = await find_user(s, args[0])
        if u is None and args[0].isdigit():
            u = User(id=int(args[0]))
            s.add(u)
        if u is None:
            return await m.answer("Не нашла такого пользователя.")
        grant_premium(u, args[1])
        await s.commit()
    await m.answer(f"{te('OK', '✅')} Выдано: {PLANS[args[1]][0]}\n\n{card(u)}")
    await notify(bot, u.id, f"{te('GIFT', '🎁')} Вам выдан Premium: {PLANS[args[1]][0]}")


@router.message(Command("revoke"))
async def revoke_cmd(m: Message, command: CommandObject, bot: Bot):
    async with Session() as s:
        u = await find_user(s, command.args or "")
        if u is None:
            return await m.answer("Формат: /revoke &lt;id|@username&gt;\n/promo_add &lt;код&gt; &lt;процент&gt; [лимит], /promo_del &lt;код&gt;, /promos")
        revoke_premium(u)
        await s.commit()
    await m.answer(f"{te('OK', '✅')} Premium снят\n\n{card(u)}")
    await notify(bot, u.id, "Ваш Premium был отключён администратором.")


# ───────────── промокоды ─────────────

def promos_text(items: list[Promo]) -> str:
    if not items:
        return "Промокодов пока нет."
    lines = [
        f"<code>{p.code}</code> −{p.percent}% · использовано {p.used}/{p.max_uses or '∞'} · {'вкл' if p.active else 'выкл'}"
        for p in items
    ]
    return "<b>Промокоды</b>\n\n" + "\n".join(lines)


async def all_promos() -> list[Promo]:
    async with Session() as s:
        return list((await s.execute(select(Promo).order_by(Promo.code))).scalars().all())


def promo_id(code):
    return sha256(code.encode()).hexdigest()[:20]


async def promos_view(page=0):
    items = await all_promos()
    page = min(page, max(0,(len(items)-1)//PAGE))
    group = items[page*PAGE:(page+1)*PAGE]
    rows = [[btn(f"{p.code} · −{p.percent}% · {p.used}/{p.max_uses or '∞'}",
                 cb=f"adm:pc:{page}:{promo_id(p.code)}",style="success" if p.active else None)] for p in group]
    rows += pager("adm:promos",page,len(items)>(page+1)*PAGE)
    rows += [[btn("Создать промокод", cb="adm:pn", style="success", icon="PLUS")],back_panel_row()]
    return (f"{te('PROMO','🎟')} <b>Промокоды · {len(items)}</b>\n\n"
            "Выберите код, чтобы посмотреть оплаты или изменить его статус.", kb(rows))


@router.callback_query(F.data.regexp(r"^adm:promos(:[0-9]{1,6})?$"))
async def promos_cb(c: CallbackQuery, state: FSMContext):
    await state.clear()
    page = int(c.data.split(":")[2]) if c.data.count(":")==2 else 0
    await edit(c, *await promos_view(page))
    await c.answer()


@router.callback_query(F.data.regexp(r"^adm:(pc|enable|disable):[0-9]{1,6}:[a-f0-9]{20}$"))
async def promo_detail(c: CallbackQuery):
    _,action,page,key = c.data.split(":")
    code = next((p.code for p in await all_promos() if promo_id(p.code)==key), None)
    if code is None:
        return await c.answer("Код не найден",show_alert=True)
    async with Session() as s:
        promo = await s.get(Promo,code)
        if action!="pc":
            promo.active = action=="enable"
            await s.commit()
        rev = await analytics.payments(s, Payment.promo_code==code)
    next_action = "disable" if promo.active else "enable"
    text = (f"<b>{esc(code)}</b> · −{promo.percent}%\n"
            f"Использовано · {promo.used}/{promo.max_uses or '∞'}\n"
            f"Статус · {'включён' if promo.active else 'выключен'}\n\n"
            f"<b>Оплаты с кодом за всё время</b>\n{analytics.money(rev)}")
    await edit(c,text,kb([[btn("Выключить" if promo.active else "Включить",
                    cb=f"adm:{next_action}:{page}:{key}",style="danger" if promo.active else "success")],
                    [btn("Все промокоды",cb=f"adm:promos:{page}")],back_panel_row()]))
    await c.answer()


@router.callback_query(F.data.startswith("adm:pt:"))
async def promo_toggle(c: CallbackQuery):
    code = c.data[len("adm:pt:"):]
    async with Session() as s:
        p = await s.get(Promo, code)
        if p is None:
            return await c.answer("Промокод не найден", show_alert=True)
        p.active = not p.active
        await s.commit()
    text, markup = await promos_view()
    await edit(c, text, markup)
    await c.answer("Включён" if p.active else "Выключен")


@router.callback_query(F.data == "adm:pn")
async def promo_new(c: CallbackQuery, state: FSMContext):
    await state.set_state(Form.promo_new)
    await edit(c, "Пришлите промокод в формате:\n<code>КОД ПРОЦЕНТ [ЛИМИТ]</code>\nнапример: <code>NY2027 20 100</code>\n"
                  "(процент от 1 до 99, лимит необязателен)", CANCEL_KB)
    await c.answer()


@router.message(Form.promo_new)
async def promo_new_apply(m: Message, state: FSMContext):
    args = (m.text or "").split()
    if (len(args) not in (2,3) or len(norm_code(args[0]))>64 or not args[1].isdecimal()
            or len(args[1])>2 or not 1 <= int(args[1]) <= 99
            or (len(args)==3 and (not args[2].isdecimal() or len(args[2])>9))):
        return await m.answer("Не понял. Формат: <code>КОД ПРОЦЕНТ [ЛИМИТ]</code>, процент от 1 до 99.", reply_markup=CANCEL_KB)
    code, pct = norm_code(args[0]), int(args[1])
    limit = int(args[2]) if len(args) > 2 and args[2].isdigit() else 0
    async with Session() as s:
        p = await s.get(Promo, code)
        if p:
            p.percent, p.max_uses, p.active = pct, limit, True
        else:
            s.add(Promo(code=code, percent=pct, max_uses=limit, used=0, active=True))
        await s.commit()
    await state.clear()
    text, markup = await promos_view()
    await m.answer(f"{te('OK', '✅')} Промокод <code>{esc(code)}</code>: −{pct}%, лимит {limit or '∞'}\n\n{text}", reply_markup=markup)


@router.message(Command("promos"))
async def promos_cmd(m: Message):
    text, keys = await promos_view()
    await m.answer(text, reply_markup=keys)


@router.message(Command("promo_add"))
async def promo_add(m: Message, command: CommandObject):
    args = (command.args or "").split()
    if (len(args) not in (2,3) or len(norm_code(args[0]))>64 or not args[1].isdecimal()
            or len(args[1])>2 or not 1 <= int(args[1]) <= 99
            or (len(args)==3 and (not args[2].isdecimal() or len(args[2])>9))):
        return await m.answer("Формат: /promo_add &lt;код&gt; &lt;процент 1-99&gt; [лимит использований]")
    code, pct = norm_code(args[0]), int(args[1])
    limit = int(args[2]) if len(args) > 2 and args[2].isdigit() else 0
    async with Session() as s:
        p = await s.get(Promo, code)
        if p:
            p.percent, p.max_uses, p.active = pct, limit, True
        else:
            s.add(Promo(code=code, percent=pct, max_uses=limit, used=0, active=True))
        await s.commit()
    await m.answer(f"{te('OK', '✅')} Промокод <code>{esc(code)}</code>: −{pct}%, лимит {limit or '∞'}")


@router.message(Command("promo_del"))
async def promo_del(m: Message, command: CommandObject):
    async with Session() as s:
        p = await s.get(Promo, norm_code(command.args or ""))
        if p is None:
            return await m.answer("Такого промокода нет.")
        p.active = False
        await s.commit()
    await m.answer(f"{te('OK', '✅')} Промокод <code>{esc(p.code)}</code> отключён")


# ───────────── блокировка ─────────────

async def set_ban(m: Message, command: CommandObject, value: bool):
    async with Session() as s:
        u = await find_user(s, command.args or "")
        if u is None:
            return await m.answer(f"Формат: /{'ban' if value else 'unban'} &lt;id|@username&gt;")
        if u.id in ADMIN_IDS:
            return await m.answer("Админа блокировать нельзя.")
        u.banned = value
        await s.commit()
    await m.answer(f"{te('OK', '✅')} {'Заблокирован' if value else 'Разблокирован'}\n\n{card(u)}")


@router.message(Command("ban"))
async def ban_cmd(m: Message, command: CommandObject):
    await set_ban(m, command, True)


@router.message(Command("unban"))
async def unban_cmd(m: Message, command: CommandObject):
    await set_ban(m, command, False)



# ───────────── платежи ─────────────

PAY_STATUS = {"pending": "ожидает", "paid": "оплачен", "expired": "истёк", "refunded": "возврат"}


def pay_amount(p: Payment) -> str:
    if p.method == "stars":
        return f"{int(p.amount)} {te('STARS', '⭐')}"
    return f"{p.amount:.0f} ₽" if p.currency == "RUB" else f"${p.amount:.2f}"


def plan_title(code: str) -> str:
    return PLANS[code][0] if code in PLANS else code


@router.callback_query(F.data.startswith("adm:pay:"))
async def payments_list(c: CallbackQuery):
    page = int(c.data.split(":")[2])
    async with Session() as s:
        total = await s.scalar(select(func.count()).select_from(Payment)) or 0
        pending = await s.scalar(select(func.count()).select_from(Payment).where(Payment.status == "pending")) or 0
        pages = max(1, -(-total // PAGE))
        page = min(max(page, 0), pages - 1)
        rows = (await s.execute(select(Payment).order_by(Payment.id.desc()).offset(page * PAGE).limit(PAGE))).scalars().all()
    lines = [f"#{p.id} · {p.created_at:%d.%m %H:%M} · <code>{p.user_id}</code> · {plan_title(p.plan)} · {pay_amount(p)} · {PAY_STATUS.get(p.status, p.status)}"
             for p in rows] or ["Платежей пока нет."]
    nums = [btn(f"#{p.id}", cb=f"adm:p:{p.id}") for p in rows]
    nav = []
    if page > 0:
        nav.append(btn("◀", cb=f"adm:pay:{page - 1}"))
    if page < pages - 1:
        nav.append(btn("▶", cb=f"adm:pay:{page + 1}"))
    text = (f"{te('STARS', '💰')} <b>Платежи</b> · всего {total}, ожидают оплаты {pending}\n"
            f"Страница {page + 1} из {pages}\n\n" + "\n".join(lines) + "\n\nНажмите номер, чтобы открыть платёж.")
    keyboard = [nums[i:i + 4] for i in range(0, len(nums), 4)]
    await edit(c, text, kb([*keyboard, *([nav] if nav else []), back_panel_row()]))
    await c.answer()


@router.callback_query(F.data.regexp(r"^adm:p:\d+$"))
async def payment_open(c: CallbackQuery):
    pid = int(c.data.split(":")[2])
    async with Session() as s:
        p = await s.get(Payment, pid)
    if p is None:
        return await c.answer("Платёж не найден", show_alert=True)
    text = (
        f"{te('STARS', '💰')} <b>Платёж #{p.id}</b>\n\nПользователь: <code>{p.user_id}</code>\nТариф: {plan_title(p.plan)}\n"
        f"Сумма: {pay_amount(p)} ({p.method})\nСтатус: {PAY_STATUS.get(p.status, p.status)}\n"
        f"Создан: {p.created_at:%d.%m.%Y %H:%M}\n" + (f"Оплачен: {p.paid_at:%d.%m.%Y %H:%M}\n" if p.paid_at else "")
        + (f"Получатель подарка · <code>{p.gift_to}</code>\n" if p.gift_to else "")
        + (f"Промокод: {esc(p.promo_code)}\n" if p.promo_code else "")
    )
    rows = []
    if p.method == "stars" and p.status == "paid" and p.external_id:
        rows.append([btn("Вернуть звёзды", cb=f"adm:rf:{p.id}", style="danger")])
    rows.append([btn("Пользователь", cb=f"adm:u:{p.user_id}", icon="PROFILE"), btn("К платежам", cb="adm:pay:0", style="danger", icon="BACK")])
    await edit(c, text, kb(rows))
    await c.answer()


@router.callback_query(F.data.regexp(r"^adm:rf:\d+$"))
async def refund_ask(c: CallbackQuery):
    pid = int(c.data.split(":")[2])
    await edit(c, f"Вернуть звёзды по платежу #{pid}? Оплаченный им срок Premium будет снят. Отменить это нельзя.",
               kb([[btn("Да, вернуть", cb=f"adm:rfy:{pid}", style="danger")], [btn("Отмена", cb=f"adm:p:{pid}", style="success")]]))
    await c.answer()


async def do_refund(bot: Bot, pid: int) -> tuple[bool, str]:
    async with Session() as s:
        p = await s.scalar(select(Payment).where(Payment.id == pid).with_for_update())
        if p is None or p.method != "stars" or p.status != "paid" or not p.external_id:
            return False, "Платёж не найден, оплачен не звёздами или уже возвращён."
        try:
            await bot.refund_star_payment(user_id=p.user_id, telegram_payment_charge_id=p.external_id)
        except Exception as e:
            return False, f"Telegram не вернул звёзды: {esc(e)}"
        p.status = "refunded"
        u = await s.scalar(select(User).where(User.id == (p.gift_to or p.user_id)).with_for_update())
        if u and p.plan in PLANS:
            revoke_purchase(u, p)
        await s.commit()
    await notify(bot, p.user_id, "Платёж возвращён, оплаченный им срок Premium снят.")
    return True, f"Платёж #{pid} возвращён, оплаченный срок Premium снят."


@router.callback_query(F.data.regexp(r"^adm:rfy:\d+$"))
async def refund_do(c: CallbackQuery, bot: Bot):
    pid = int(c.data.split(":")[2])
    ok, msg = await do_refund(bot, pid)
    await edit(c, f"{te('OK', '✅') if ok else te('WARN', '⚠️')} {msg}", kb([[btn("К платежам", cb="adm:pay:0", style="danger", icon="BACK")]]))
    await c.answer()


@router.message(Command("refund"))
async def refund_cmd(m: Message, command: CommandObject, bot: Bot):
    arg = (command.args or "").strip()
    if not arg.isdigit():
        return await m.answer("Формат: /refund &lt;номер платежа&gt;. Только оплата звёздами. Оплаченный этим платежом срок Premium будет снят.")
    ok, msg = await do_refund(bot, int(arg))
    await m.answer(f"{te('OK', '✅') if ok else te('WARN', '⚠️')} {msg}")


# ───────────── рассылка ─────────────

AUDIENCES = {"all": "Все", "premium": "С Premium", "free": "Без Premium",
             "connected": "Подключили бота", "notconnected": "Не подключили"}
BC = {"running": False, "stop": False}


def aud_where(kind: str):
    base = [User.banned.is_not(True)]
    if kind == "premium":
        return base + [prem_expr()]
    if kind == "free":
        return base + [~prem_expr()]
    if kind == "connected":
        return base + [User.connected.is_(True)]
    if kind == "notconnected":
        return base + [User.connected.is_not(True)]
    return base


async def aud_count(s, kind: str) -> int:
    return await s.scalar(select(func.count()).select_from(User).where(*aud_where(kind))) or 0


@router.callback_query(F.data == "adm:bc")
async def bc_start(c: CallbackQuery, state: FSMContext):
    await state.clear()
    async with Session() as s:
        counts = {k: await aud_count(s, k) for k in AUDIENCES}
    rows = [[btn(f"{label} · {counts[k]}", cb=f"adm:bca:{k}", style="success" if k == "all" else None)]
            for k, label in AUDIENCES.items()]
    rows.append(back_panel_row())
    await edit(c, f"{te('NOTIFY', '📣')} <b>Рассылка</b>\n\nКому отправить? Заблокированным сообщения не уходят.", kb(rows))
    await c.answer()


@router.callback_query(F.data.startswith("adm:bca:"))
async def bc_audience(c: CallbackQuery, state: FSMContext):
    kind = c.data.split(":")[2]
    if kind not in AUDIENCES:
        return await c.answer()
    await state.clear()
    await state.set_state(Form.bc_msg)
    await state.update_data(audience=kind)
    await edit(c, f"Аудитория: <b>{AUDIENCES[kind]}</b>\n\nПришлите сообщение для рассылки: текст, фото, видео, файл. "
                  "Можно прислать своё фото с подписью или выбрать готовый баннер ниже.", banner_keys())
    await c.answer()


BANNERS = {"main": ("FoxySave", config.BANNER), "premium": ("Premium", config.PAY_BANNER),
           "friends": ("Друзья", config.FRIENDS_BANNER)}


def banner_keys():
    return kb([[btn(title, cb="adm:art:"+key) for key,(title,_) in BANNERS.items()],
               [btn("Отмена",cb="adm:cancel",icon="BACK")]])


@router.callback_query(Form.bc_msg, F.data.startswith("adm:art:"))
async def pick_banner(c: CallbackQuery,state: FSMContext):
    key = c.data.split(":")[-1]
    if key not in BANNERS:
        return await c.answer()
    await state.update_data(art=key)
    await edit(c, f"<b>Баннер · {BANNERS[key][0]}</b>\n\nПришлите подпись до 1024 символов. "
               "Перед отправкой вы увидите результат.",banner_keys())
    await c.answer()


BC_LINKS = {"none": "Без кнопки", "premium": "Foxy Premium", "start": "Открыть бота"}
if WEBAPP_URL:
    BC_LINKS["app"] = "Мои чаты"


def broadcast_markup(link):
    if link=="none":
        return None
    if link=="app":
        from ..keyboards import chats_button
        return kb([[chats_button()]])
    suffix = "?start=premium" if link=="premium" else "?start=welcome"
    return kb([[btn(BC_LINKS[link],url=f"https://t.me/{BOT_USERNAME}{suffix}",style="primary")]])


def broadcast_controls(token,kind,n,link):
    rows = [[btn(BC_LINKS[key],cb=f"adm:cta:{token}:{key}",
                 style="primary" if key==link else None) for key in pair]
            for pair in (list(BC_LINKS)[:2],list(BC_LINKS)[2:])]
    if n:
        rows.append([btn(f"Отправить ({n})", cb=f"adm:bcgo:{token}",style="success")])
    rows.extend([[btn("Изменить сообщение",cb=f"adm:bca:{kind}")],
                 [btn("Отмена",cb="adm:cancel",style="danger")]])
    return kb(rows)


async def bc_preview(m: Message, state: FSMContext, bot: Bot, src_chat: int, src_msg: int, kind: str, link="none"):
    try:
        frozen = await bot.copy_message(m.chat.id, src_chat, src_msg, reply_markup=broadcast_markup(link))
    except Exception as e:
        return await m.answer(f"Не получилось показать предпросмотр: {esc(e)}", reply_markup=CANCEL_KB)
    await bc_controls(m,state,frozen.message_id,kind,link)


async def bc_controls(m,state,preview_id,kind,link):
    async with Session() as s:
        n = await aud_count(s, kind)
    token = secrets.token_hex(6)
    await state.set_data(dict(audience=kind,src_chat=m.chat.id,src_msg=preview_id,link=link,token=token))
    await state.set_state(Form.bc_confirm)
    await m.answer(f"<b>Предпросмотр · {AUDIENCES[kind]}</b>\nПолучателей сейчас · {n}\n"
                   f"Кнопка · {BC_LINKS[link]}\n\nВыберите кнопку или подтвердите отправку.",
                   reply_markup=broadcast_controls(token,kind,n,link))


@router.callback_query(Form.bc_confirm, F.data.startswith("adm:cta:"))
async def change_cta(c: CallbackQuery,state: FSMContext,bot: Bot):
    data = await state.get_data()
    parts = c.data.split(":")
    if len(parts)!=4 or parts[2]!=data.get("token") or parts[3] not in BC_LINKS:
        return await c.answer("Откройте последний предпросмотр", show_alert=True)
    await c.answer()
    await bc_preview(c.message,state,bot,data["src_chat"],data["src_msg"],data["audience"],parts[3])


@router.message(Form.bc_msg)
async def bc_got(m: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    kind = data.get("audience")
    if kind not in AUDIENCES:
        return await m.answer("Заново выберите аудиторию в /admin.")
    if data.get("art"):
        if not m.text or len(m.text.encode("utf-16-le"))//2>1024:
            return await m.answer("Нужен текст подписи до 1024 символов.",reply_markup=CANCEL_KB)
        sent = await send_photo(bot,m.chat.id,BANNERS[data["art"]][1],m.html_text)
        await bc_controls(m,state,sent.message_id,kind,"none")
        return
    await bc_preview(m, state, bot, m.chat.id, m.message_id, kind)


@router.message(Command("broadcast"))
async def broadcast_cmd(m: Message, command: CommandObject, state: FSMContext, bot: Bot):
    text = (command.args or "").strip()
    if not text:
        return await m.answer("Формат: /broadcast &lt;текст&gt;. Для фото, файлов и выбора аудитории откройте «Рассылка» в /admin.")
    try:
        sent = await m.answer(text)
    except Exception:
        return await m.answer("Не получилось разобрать разметку. Проверьте теги и попробуйте ещё раз.")
    await bc_preview(m, state, bot, sent.chat.id, sent.message_id, "all")


def bc_report(kind: str, total: int, ok: int, blocked: int, fail: int, done: bool) -> str:
    head = f"{te('OK', '✅')} Рассылка завершена" if done else f"{te('NOTIFY', '📣')} Рассылка идёт…"
    return (f"{head}\n\nАудитория: {AUDIENCES[kind]}\nДоставлено: {ok} из {total}\n"
            f"Заблокировали бота: {blocked}\nОшибки: {fail}")


async def run_broadcast(bot: Bot, chat_id: int, status_id: int, kind: str, src_chat: int, src_msg: int, link: str) -> None:
    ok = blocked = fail = 0
    total = 0
    stop_kb = kb([[btn("Остановить", cb="adm:bcstop", style="danger")]])
    try:
        async with Session() as s:
            ids = list((await s.execute(select(User.id).where(*aud_where(kind)))).scalars().all())
        total = len(ids)
        for i, uid in enumerate(ids, 1):
            if BC["stop"]:
                break
            for _attempt in range(3):
                try:
                    await bot.copy_message(uid, src_chat, src_msg, reply_markup=broadcast_markup(link))
                    ok += 1
                    break
                except TelegramRetryAfter as e:
                    await asyncio.sleep(e.retry_after + 1)
                except TelegramForbiddenError:
                    blocked += 1
                    break
                except Exception:
                    fail += 1
                    break
            else:
                fail += 1
            if i % 25 == 0:
                try:
                    await bot.edit_message_text(bc_report(kind, total, ok, blocked, fail, False), chat_id=chat_id,
                                                message_id=status_id, reply_markup=stop_kb)
                except Exception:
                    pass
            await asyncio.sleep(0.05)  # ~20 сообщений в секунду, в пределах лимитов Telegram
    except Exception:
        log.exception("ошибка рассылки")
    finally:
        BC["running"] = False
    stopped = "\n\nОстановлено вручную." if BC["stop"] else ""
    final = bc_report(kind, total, ok, blocked, fail, True) + stopped
    try:
        await bot.edit_message_text(final, chat_id=chat_id, message_id=status_id, reply_markup=kb([back_panel_row()]))
    except Exception:
        await notify(bot, chat_id, final)


@router.callback_query(F.data.startswith("adm:bcgo"))
async def bc_go(c: CallbackQuery, state: FSMContext, bot: Bot):
    d = await state.get_data()
    if (await state.get_state() != Form.bc_confirm.state or not d.get("token")
            or c.data != "adm:bcgo:"+d["token"] or c.message.chat.id != d["src_chat"]):
        return await c.answer("Предпросмотр устарел. Откройте последний.", show_alert=True)
    if BC["running"]:
        return await c.answer("Рассылка уже идёт", show_alert=True)
    BC.update(running=True,stop=False)
    try:
        await state.clear()
        await edit(c, f"{te('NOTIFY','📣')} Рассылка запущена…",
                   kb([[btn("Остановить",cb="adm:bcstop",style="danger")]]))
        asyncio.create_task(run_broadcast(bot,c.message.chat.id,c.message.message_id,
                                          d["audience"],d["src_chat"],d["src_msg"],d["link"]))
    except Exception:
        BC["running"] = False
        raise
    await c.answer()


@router.callback_query(F.data == "adm:bcstop")
async def bc_stop(c: CallbackQuery):
    BC["stop"] = True
    await c.answer("Останавливаю…")
