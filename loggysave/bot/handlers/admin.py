from aiogram import Bot, F, Router
from aiogram.filters import BaseFilter, Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy import func, select

from ..config import ADMIN_IDS
from ..db import PLANS, Promo, Session, User, find_user, grant_premium, now, revoke_premium
from ..emoji import te
from ..keyboards import btn, kb
from ..shop import norm_code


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


def panel_kb():
    return kb([
        [btn("Статистика", cb="adm:stats", style="primary", icon="STATS")],
        [btn("Выдать Premium", cb="adm:give", style="success", icon="PLUS"), btn("Забрать Premium", cb="adm:revoke", style="danger", icon="MINUS")],
        [btn("Найти пользователя", cb="adm:find", icon="CHATS")],
        [btn("Промокоды", cb="adm:promos", icon="PROMO")],
    ])


def plans_kb():
    rows = [[btn(title, cb=f"adm:plan:{code}", style="success")] for code, (title, _d, _s) in PLANS.items()]
    rows.append([btn("Отмена", cb="adm:cancel", style="danger")])
    return kb(rows)


CANCEL_KB = kb([[btn("Отмена", cb="adm:cancel", style="danger")]])
PANEL = f"{te('TOOLS', '🛠')} <b>Админ-панель LoggySave</b>\n\nКоманды: /give &lt;id|@username&gt; &lt;week|month|year|forever&gt;, /revoke &lt;id|@username&gt;\n/promo_add &lt;код&gt; &lt;процент&gt; [лимит], /promo_del &lt;код&gt;, /promos"


def card(u: User) -> str:
    uname = f"@{u.username}" if u.username else "—"
    return (
        f"<b>{u.first_name or 'Без имени'}</b> {uname}\nID <code>{u.id}</code>\n"
        f"{u.premium_label}\nПодключён: {'да' if u.connected else 'нет'}"
    )


async def notify(bot: Bot, uid: int, text: str):
    try:
        await bot.send_message(uid, text)
    except Exception:
        pass


@router.message(Command("admin"))
async def admin(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(PANEL, reply_markup=panel_kb())


@router.callback_query(F.data == "adm:cancel")
async def cancel(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await c.message.edit_text(PANEL, reply_markup=panel_kb())
    await c.answer()


@router.callback_query(F.data == "adm:stats")
async def stats(c: CallbackQuery):
    async with Session() as s:
        count = lambda *w: s.scalar(select(func.count()).select_from(User).where(*w))  # noqa: E731
        total = await count()
        connected = await count(User.connected.is_(True))
        premium = await count((User.premium_forever.is_(True)) | (User.premium_until > now()))
        today = await count(User.created_at >= now().replace(hour=0, minute=0, second=0, microsecond=0))
    await c.message.edit_text(
        f"{te('STATS', '📊')} <b>Статистика</b>\n\nВсего: {total}\nПодключили бота: {connected}\n"
        f"С Premium: {premium}\nНовых сегодня: {today}",
        reply_markup=panel_kb(),
    )
    await c.answer()


@router.callback_query(F.data.in_({"adm:give", "adm:revoke", "adm:find"}))
async def ask_user(c: CallbackQuery, state: FSMContext):
    st = {"adm:give": Form.give, "adm:revoke": Form.revoke, "adm:find": Form.find}[c.data]
    await state.set_state(st)
    await c.message.edit_text("Пришли ID или @username пользователя.", reply_markup=CANCEL_KB)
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
        return await m.answer("Не нашла такого пользователя. Пришли числовой ID.", reply_markup=CANCEL_KB)
    await state.update_data(uid=u.id)
    await m.answer(f"{card(u)}\n\nВыбери тариф:", reply_markup=plans_kb())


@router.callback_query(F.data.startswith("adm:plan:"))
async def give_apply(c: CallbackQuery, state: FSMContext, bot: Bot):
    plan = c.data.split(":")[2]
    uid = (await state.get_data()).get("uid")
    if not uid:
        return await c.answer("Сначала выбери пользователя", show_alert=True)
    async with Session() as s:
        u = await s.get(User, uid)
        grant_premium(u, plan)
        await s.commit()
    await state.clear()
    await c.message.edit_text(f"{te('OK', '✅')} Выдано: {PLANS[plan][0]}\n\n{card(u)}", reply_markup=panel_kb())
    await notify(bot, uid, f"{te('GIFT', '🎁')} Вам выдан Premium: {PLANS[plan][0]}")
    await c.answer()


@router.message(Form.revoke)
async def revoke_apply(m: Message, state: FSMContext, bot: Bot):
    async with Session() as s:
        u = await find_user(s, m.text or "")
        if u is None:
            return await m.answer("Не нашла такого пользователя.", reply_markup=CANCEL_KB)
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
    await m.answer(card(u) if u else "Не нашла такого пользователя.", reply_markup=panel_kb())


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


@router.callback_query(F.data == "adm:promos")
async def promos_cb(c: CallbackQuery):
    text = promos_text(await all_promos()) + "\n\n/promo_add &lt;код&gt; &lt;процент&gt; [лимит]\n/promo_del &lt;код&gt;"
    await c.message.edit_text(text, reply_markup=panel_kb())
    await c.answer()


@router.message(Command("promos"))
async def promos_cmd(m: Message):
    await m.answer(promos_text(await all_promos()))


@router.message(Command("promo_add"))
async def promo_add(m: Message, command: CommandObject):
    args = (command.args or "").split()
    if len(args) < 2 or not args[1].isdigit() or not 1 <= int(args[1]) <= 99:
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
    await m.answer(f"{te('OK', '✅')} Промокод <code>{code}</code>: −{pct}%, лимит {limit or '∞'}")


@router.message(Command("promo_del"))
async def promo_del(m: Message, command: CommandObject):
    async with Session() as s:
        p = await s.get(Promo, norm_code(command.args or ""))
        if p is None:
            return await m.answer("Такого промокода нет.")
        p.active = False
        await s.commit()
    await m.answer(f"{te('OK', '✅')} Промокод <code>{p.code}</code> отключён")
