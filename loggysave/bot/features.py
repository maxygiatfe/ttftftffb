"""«Мои важные», достижения, автоответчик, список команд, приватность, поддержка оплаты, напоминания о Premium."""
import html
import json
import logging
import re
from datetime import datetime, timedelta

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, Message
from sqlalchemy import delete, select

from .. import keyboards as k
from .. import secure
from ..config import (AI_BUSY_MINUTES, AI_ENABLED, BANNER, PAY_BANNER, PRICES_RUB, PRICES_USD, PRIVACY_URL, RETENTION_DAYS_FREE, RETENTION_DAYS_PREMIUM,
                      SUPPORT_CONTACT, SUPPORT_URL, TERMS_URL, TZ)
from ..maintenance import purge_cached, supervised
from ..db import (PLANS, AiLog, AutoReplyLog, Bookmark, BusinessChat, MessageVersion, MutedChat, Payment, SavedMessage, Session, User,
                  now, touch_user)
from .. import ai as ai_mod
from ..emoji import te
from ..helpers import (achievements, achievements_text, bot_commands_text, chat_commands_text, commands_menu_text,
                       my_stats_text, tariffs_text, week_digest, year_summary)
from ..media import send_photo, show
from ..stats import owner_stats, weekly_stats

router = Router()
log = logging.getLogger(__name__)

AUTOREPLY_PREMIUM = True  # автоответчик только с Premium
DEFAULT_AUTOREPLY = "Привет! Сейчас я не могу ответить, напишу позже."
TYPE_LABEL = {"photo": "Фото", "video": "Видео", "voice": "Голосовое", "video_note": "Видеосообщение",
              "audio": "Аудио", "document": "Файл", "animation": "GIF", "sticker": "Стикер"}
PAY_STATUS = {"pending": "ожидает оплаты", "paid": "оплачен", "expired": "истёк", "refunded": "возвращён"}


def back_btn(cb: str = "menu:main"):
    return k.btn("Назад", cb=cb, style="danger", icon="BACK")


@router.callback_query(F.data == "menu:more")
async def more_menu(c: CallbackQuery):
    await show(c, BANNER, f"{te('COMMANDS', '📋')} <b>Ещё</b>\n\nСохранённое, достижения и полезные команды.", k.kb([
        [k.btn("Мои важные", cb="menu:important", icon="IMPORTANT")],
        [k.btn("Достижения", cb="menu:achievements", icon="ACHIEVEMENTS")],
        [k.btn("Дайджест недели", cb="menu:week", icon="STATS")],
        [k.btn("Все команды", cb="menu:commands", icon="COMMANDS")],
        [k.btn("Язык", cb="menu:lang", icon="LANG")],
        [back_btn()],
    ]))
    await c.answer()


# ───────────────────────── Мои важные ─────────────────────────

def snippet(row: SavedMessage, limit: int = 70) -> str:
    t = (row.text or "").strip().replace("\n", " ") or TYPE_LABEL.get(row.content_type, "Сообщение")
    return html.escape(t[:limit] + ("…" if len(t) > limit else ""))


async def important_view(uid: int):
    async with Session() as s:
        items = (await s.execute(
            select(Bookmark, SavedMessage).join(SavedMessage, SavedMessage.id == Bookmark.message_pk)
            .where(Bookmark.owner_id == uid).order_by(Bookmark.id.desc()).limit(6)
        )).all()
        names: dict[int, str] = {}
        if items:
            chats = (await s.execute(select(BusinessChat).where(
                BusinessChat.owner_id == uid, BusinessChat.chat_id.in_({m.chat_id for _b, m in items})))).scalars()
            names = {c.chat_id: c.name for c in chats}
    head = f"{te('IMPORTANT', '📣')} <b>Мои важные</b>"
    if not items:
        return (f"{head}\n\nПока пусто. Нажмите «В важные» под уведомлением об удалённом или изменённом сообщении.",
                k.kb([[back_btn()]]))
    lines, buttons = [], []
    for i, (b, m) in enumerate(items, 1):
        who = html.escape((names.get(m.chat_id) or m.sender_name or "Без имени")[:30])
        lines.append(f"<b>{i}. {who}</b> · {m.date:%d.%m %H:%M}\n{snippet(m)}")
        buttons.append(k.btn(f"Убрать {i}", cb=f"imp:del:{b.id}", style="danger"))
    rows = [buttons[i:i + 3] for i in range(0, len(buttons), 3)] + [[back_btn()]]
    return f"{head}\n\n" + "\n\n".join(lines), k.kb(rows)


@router.callback_query(F.data == "menu:important")
async def important(c: CallbackQuery):
    text, kb = await important_view(c.from_user.id)
    await show(c, BANNER, text, kb)
    await c.answer()


@router.callback_query(F.data.startswith("imp:add:"))
async def imp_add(c: CallbackQuery):
    pk = int(c.data.split(":")[2])
    async with Session() as s:
        row = await s.get(SavedMessage, pk)
        if not row or row.owner_id != c.from_user.id:
            return await c.answer("Сообщение не найдено", show_alert=True)
        exists = await s.scalar(select(Bookmark.id).where(Bookmark.owner_id == c.from_user.id, Bookmark.message_pk == pk))
        if exists:
            return await c.answer("Уже в «Мои важные»")
        s.add(Bookmark(owner_id=c.from_user.id, message_pk=pk))
        await s.commit()
    await c.answer("Добавлено в «Мои важные»")


@router.callback_query(F.data.startswith("imp:del:"))
async def imp_del(c: CallbackQuery):
    bid = int(c.data.split(":")[2])
    async with Session() as s:
        await s.execute(delete(Bookmark).where(Bookmark.id == bid, Bookmark.owner_id == c.from_user.id))
        await s.commit()
    text, kb = await important_view(c.from_user.id)
    await show(c, BANNER, text, kb)
    await c.answer("Убрано")


# ───────────────────────── Достижения ─────────────────────────

@router.callback_query(F.data == "menu:achievements")
async def achievements_menu(c: CallbackQuery):
    async with Session() as s:
        u = await touch_user(s, c.from_user)
        st = await owner_stats(s, u.id)
        await s.commit()
    st["connected"], st["premium"] = u.connected, u.is_premium
    await show(c, BANNER, achievements_text(achievements(st)), k.kb([[back_btn()]]))
    await c.answer()


# ───────────────────────── Команды ─────────────────────────

def commands_kb():
    return k.kb([
        [k.btn("Команды в чатах ЛС", cb="cmd:chats", icon="CHAT_CMDS")],
        [k.btn("Команды в боте", cb="cmd:bot", icon="BOT_CMDS")],
        [back_btn()],
    ])


async def week_text(uid: int) -> str:
    async with Session() as s:
        return week_digest(await weekly_stats(s, uid, TZ))


@router.callback_query(F.data == "menu:week")
async def week_menu(c: CallbackQuery):
    await show(c, BANNER, await week_text(c.from_user.id), k.kb([[back_btn("menu:more")]]))
    await c.answer()


@router.message(Command("week"))
async def week_cmd(m: Message):
    await m.answer(await week_text(m.from_user.id))


@router.callback_query(F.data == "menu:commands")
async def commands_menu(c: CallbackQuery):
    await show(c, BANNER, commands_menu_text(), commands_kb())
    await c.answer()


@router.callback_query(F.data.in_({"cmd:chats", "cmd:bot"}))
async def commands_section(c: CallbackQuery):
    text = chat_commands_text() if c.data == "cmd:chats" else bot_commands_text()
    await show(c, BANNER, text, k.kb([[back_btn("menu:commands")]]))
    await c.answer()


@router.message(Command("commands"))
async def commands_cmd(m: Message):
    await send_photo(m.bot, m.chat.id, BANNER, commands_menu_text(), commands_kb())


@router.message(F.chat.type == "private", F.text.regexp(r"^\.(итог|статистика|неделя)\s*$", flags=re.IGNORECASE))
async def dot_commands_in_bot(m: Message):
    """Команды прямо в чате с ботом: .итог и .статистика."""
    async with Session() as s:
        if m.text.strip().lower() == ".неделя":
            text = week_digest(await weekly_stats(s, m.from_user.id, TZ))
        elif m.text.strip().lower() == ".итог":
            year = datetime.now(TZ).year
            st = await owner_stats(s, m.from_user.id, since=datetime(year, 1, 1))
            text = year_summary(st, year)
        else:
            text = my_stats_text(await owner_stats(s, m.from_user.id))
    await m.answer(text)


@router.callback_query((F.data == "menu:autoreply") | F.data.startswith("ar:"))
async def removed_autoreply(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await c.answer("Автоответчик удалён. Используйте «Мой статус» в главном меню.", show_alert=True)


# Старые обработчики оставлены для совместимости кода; их callbacks перехвачены выше.

class AutoForm(StatesGroup):
    text = State()
    ai_prompt = State()


def autoreply_screen(u: User):
    state = "включён" if u.autoreply_on else "выключен"
    warn = ""
    if u.connected and u.rights and not u.rights.get("can_reply"):
        warn = f"\n\n{te('WARN', '⚠️')} Боту не выдано право «отвечать»: включите его в «Автоматизация чатов»."
    text = (
        f"{te('AUTOREPLY', '💬')} <b>Автоответчик {state}</b>\n\n"
        "Бот ответит от вашего имени, когда вам напишут, не чаще раза в 12 часов на чат.\n\n"
        f"<b>Текст ответа:</b>\n<blockquote>{html.escape(u.autoreply_text or DEFAULT_AUTOREPLY)}</blockquote>"
    )
    rows = [
        [k.btn("Выключить" if u.autoreply_on else "Включить", cb="ar:toggle",
               style="danger" if u.autoreply_on else "success", icon="ON" if u.autoreply_on else "OFF")],
        [k.btn("Изменить текст", cb="ar:edit", icon="AUTOREPLY")],
    ]
    if AI_ENABLED:
        ai_state = "включён" if u.ai_on else "выключен"
        text += (
            f"\n\n{te('AI', '🤖')} <b>ИИ-ответы {ai_state}</b>\n"
            "Вместо одного готового текста бот ведёт разговор сам, на основе последних сообщений и вашей инструкции. "
            f"Он отвечает с пометкой «ИИ», не вмешивается, если вы писали в чат за последние {AI_BUSY_MINUTES} минут, "
            "и молчит в чатах, где собеседник заглушён (<code>.мут</code>). Для ответа последние сообщения переписки "
            "отправляются в Anthropic (Claude API)."
        )
        if u.ai_on:
            text += f"\n<b>Инструкция:</b>\n<blockquote>{html.escape(u.ai_prompt or ai_mod.DEFAULT_PROMPT)}</blockquote>"
        rows += [
            [k.btn("Выключить ИИ" if u.ai_on else "Включить ИИ", cb="ar:ai",
                   style="danger" if u.ai_on else "success", icon="ON" if u.ai_on else "OFF")],
            [k.btn("Инструкция для ИИ", cb="ar:aiedit", icon="AI")],
        ]
    rows.append([back_btn()])
    return text + warn, k.kb(rows)


@router.callback_query(F.data == "menu:autoreply")
async def autoreply_menu(c: CallbackQuery):
    async with Session() as s:
        u = await touch_user(s, c.from_user)
        await s.commit()
    text, kb = autoreply_screen(u)
    await show(c, BANNER, text, kb)
    await c.answer()


@router.callback_query(F.data == "ar:toggle")
async def autoreply_toggle(c: CallbackQuery):
    async with Session() as s:
        u = await touch_user(s, c.from_user)
        if AUTOREPLY_PREMIUM and not u.is_premium and not u.autoreply_on:
            await s.commit()
            return await c.answer("Автоответчик доступен с Premium", show_alert=True)
        u.autoreply_on = not u.autoreply_on
        if not u.autoreply_text:
            u.autoreply_text = DEFAULT_AUTOREPLY
        await s.commit()
    text, kb = autoreply_screen(u)
    await show(c, BANNER, text, kb)
    await c.answer("Включено" if u.autoreply_on else "Выключено")


@router.callback_query(F.data == "ar:edit")
async def autoreply_edit(c: CallbackQuery, state: FSMContext):
    await state.set_state(AutoForm.text)
    await show(c, BANNER, "Пришлите новый текст автоответа (до 500 символов).",
               k.kb([[k.btn("Отмена", cb="ar:cancel", style="danger", icon="BACK")]]))
    await c.answer()


@router.callback_query(F.data == "ar:cancel")
async def autoreply_cancel(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await autoreply_menu(c)


@router.message(AutoForm.text, F.text, ~F.text.startswith("/"))
async def autoreply_save(m: Message, state: FSMContext):
    text = m.text.strip()
    if len(text) > 500:
        return await m.answer("Слишком длинно: до 500 символов. Пришлите текст покороче.")
    async with Session() as s:
        u = await touch_user(s, m.from_user)
        u.autoreply_text = text
        await s.commit()
    await state.clear()
    scr, kb = autoreply_screen(u)
    await send_photo(m.bot, m.chat.id, BANNER, scr, kb)


@router.callback_query(F.data == "ar:ai")
async def ai_toggle(c: CallbackQuery):
    if not AI_ENABLED:
        return await c.answer("ИИ-ответы сейчас недоступны", show_alert=True)
    async with Session() as s:
        u = await touch_user(s, c.from_user)
        if not u.is_premium and not u.ai_on:
            await s.commit()
            return await c.answer("ИИ-ответы доступны с Premium", show_alert=True)
        u.ai_on = not u.ai_on
        if u.ai_on and not u.ai_prompt:
            u.ai_prompt = ai_mod.DEFAULT_PROMPT
        await s.commit()
    text, kb = autoreply_screen(u)
    await show(c, BANNER, text, kb)
    await c.answer("ИИ включён" if u.ai_on else "ИИ выключен")


@router.callback_query(F.data == "ar:aiedit")
async def ai_edit(c: CallbackQuery, state: FSMContext):
    await state.set_state(AutoForm.ai_prompt)
    await show(c, BANNER,
               f"Опишите, как ИИ должен отвечать (до {ai_mod.MAX_PROMPT} символов). Например: «Я в отпуске до 20-го, "
               "по срочным вопросам пишите в почту. Отвечай дружелюбно и коротко».\n\n"
               "ИИ ничего не обещает за вас и всегда отвечает с пометкой «ИИ».",
               k.kb([[k.btn("Отмена", cb="ar:cancel", style="danger", icon="BACK")]]))
    await c.answer()


@router.message(AutoForm.ai_prompt, F.text, ~F.text.startswith("/"))
async def ai_prompt_save(m: Message, state: FSMContext):
    text = m.text.strip()
    if len(text) > ai_mod.MAX_PROMPT:
        return await m.answer(f"Слишком длинно: до {ai_mod.MAX_PROMPT} символов. Пришлите покороче.")
    async with Session() as s:
        u = await touch_user(s, m.from_user)
        u.ai_prompt = text
        await s.commit()
    await state.clear()
    scr, kb = autoreply_screen(u)
    await send_photo(m.bot, m.chat.id, BANNER, scr, kb)


# ───────────────────────── Приватность и данные ─────────────────────────

def _retention_text() -> str:
    parts = []
    if RETENTION_DAYS_FREE > 0:
        parts.append(f"без Premium переписки хранятся {RETENTION_DAYS_FREE} дн.")
    if RETENTION_DAYS_PREMIUM > 0:
        parts.append(f"с Premium: {RETENTION_DAYS_PREMIUM} дн.")
    elif RETENTION_DAYS_FREE > 0:
        parts.append("с Premium без срока")
    if not parts:
        return "Срок хранения не ограничен, пока вы не удалите данные сами."
    return "Срок хранения: " + ", ".join(parts) + ". Сообщения из «Мои важные» не удаляются автоматически."


@router.message(Command("privacy"))
async def privacy(m: Message):
    enc = "Тексты сообщений и имена собеседников в базе хранятся в зашифрованном виде.\n" if secure.ENABLED else ""
    await m.answer(
        "<b>Конфиденциальность</b>\n\n"
        "<b>Что хранит бот:</b> переписки из чатов, к которым вы подключили его через «Автоматизация чатов» "
        "(тексты, ссылки на файлы, время, имена и юзернеймы собеседников), историю правок и ваши настройки. "
        "Это значит, что сохраняются и сообщения ваших собеседников, а они об этом не уведомляются: "
        "используйте бота с учётом законов вашей страны и права собеседников на тайну переписки.\n"
        "<b>Зачем:</b> показать вам удалённые и изменённые сообщения и список «Мои чаты».\n"
        f"<b>Кто видит:</b> вы через бота и мини-апп. Техническая сторона базы доступна владельцу бота. {enc}"
        f"{_retention_text()}\n"
        + ("<b>ИИ-ответы:</b> если вы их включили, последние сообщения нужной переписки отправляются в Anthropic "
           "(Claude API) только для составления ответа. Выключить можно в разделе «Автоответчик».\n" if AI_ENABLED else "")
        + "Чаты, которые вы не подключали, бот не читает.\n\n"
        "Выгрузить свои данные: /export\n"
        "Удалить всё сохранённое: /delete_my_data",
        reply_markup=k.kb([[k.btn("Политика конфиденциальности", url=PRIVACY_URL, icon="SHIELD")]]) if PRIVACY_URL else None,
    )


@router.message(Command("terms"))
async def terms(m: Message):
    await m.answer("<b>Пользовательское соглашение</b>\n\nУсловия использования сервиса и оплаты.",
                   reply_markup=k.kb([[k.btn("Пользовательское соглашение", url=TERMS_URL, icon="COMMANDS")]]) if TERMS_URL else None)


def tariffs_screen():
    return tariffs_text(PLANS, PRICES_USD, PRICES_RUB)


@router.message(Command("tariffs"))
async def tariffs_cmd(m: Message):
    await m.answer(tariffs_screen(), reply_markup=k.kb(k.docs_rows()) if k.docs_rows() else None)


@router.callback_query(F.data.startswith("tariffs:"))
async def tariffs_cb(c: CallbackQuery):
    origin = c.data.split(":")[1]
    await show(c, PAY_BANNER, tariffs_screen(), k.kb([*k.docs_rows(), *([[k.btn("Поддержка", url=SUPPORT_URL)]] if SUPPORT_URL else []), [back_btn(f"premium:{origin}")]]))
    await c.answer()


@router.message(Command("delete_my_data"))
async def delete_my_data(m: Message):
    await m.answer(
        "Удалить все сохранённые переписки, историю правок и «Мои важные»? Это нельзя отменить. "
        "Сначала можно выгрузить данные: /export\n\n"
        "Premium, платежи и настройки останутся. Пока бот подключён, новые сообщения снова будут сохраняться.",
        reply_markup=k.kb([[k.btn("Да, удалить", cb="del:yes", style="danger")],
                           [k.btn("Отмена", cb="del:no", style="success")]]),
    )


@router.callback_query(F.data == "del:no")
async def delete_cancel(c: CallbackQuery):
    await c.message.edit_text("Ничего не удалено.")
    await c.answer()


@router.callback_query(F.data == "del:yes")
async def delete_confirm(c: CallbackQuery):
    uid = c.from_user.id
    async with Session() as s:
        mine = select(SavedMessage.id).where(SavedMessage.owner_id == uid)
        my_ids = set((await s.execute(mine)).scalars().all())
        await s.execute(delete(Bookmark).where(Bookmark.owner_id == uid))
        await s.execute(delete(MessageVersion).where(MessageVersion.message_pk.in_(mine)))
        res = await s.execute(delete(SavedMessage).where(SavedMessage.owner_id == uid))
        await s.execute(delete(BusinessChat).where(BusinessChat.owner_id == uid))
        await s.execute(delete(AutoReplyLog).where(AutoReplyLog.owner_id == uid))
        await s.execute(delete(MutedChat).where(MutedChat.owner_id == uid))
        await s.execute(delete(AiLog).where(AiLog.owner_id == uid))
        await s.commit()
    purge_cached(my_ids)  # скачанные для мини-аппа файлы тоже удаляем
    await c.message.edit_text(f"Готово. Удалено сообщений: {res.rowcount}.")
    await c.answer()


# ───────────────────────── Выгрузка данных ─────────────────────────

EXPORT_LIMIT = 50000


@router.message(Command("export"))
async def export_data(m: Message):
    """Файл JSON со всеми сохранёнными сообщениями пользователя (тексты и метаданные, без самих файлов)."""
    uid = m.from_user.id
    async with Session() as s:
        rows = (await s.execute(
            select(SavedMessage).where(SavedMessage.owner_id == uid).order_by(SavedMessage.id).limit(EXPORT_LIMIT + 1)
        )).scalars().all()
        truncated = len(rows) > EXPORT_LIMIT
        rows = rows[:EXPORT_LIMIT]
        ids = [r.id for r in rows]
        versions: dict[int, list] = {}
        for i in range(0, len(ids), 500):
            res = await s.execute(select(MessageVersion).where(MessageVersion.message_pk.in_(ids[i:i + 500])).order_by(MessageVersion.id))
            for v in res.scalars():
                versions.setdefault(v.message_pk, []).append({"text": v.text, "saved_at": v.created_at.isoformat()})
    if not rows:
        return await m.answer("Сохранённых сообщений пока нет.")
    data = {
        "exported_at": now().isoformat() + "Z",
        "truncated": truncated,
        "messages": [{
            "chat_id": r.chat_id, "message_id": r.message_id, "from": r.sender_name,
            "outgoing": r.is_outgoing, "type": r.content_type, "text": r.text,
            "date": r.date.isoformat(), "edited_at": r.edited_at.isoformat() if r.edited_at else None,
            "deleted_at": r.deleted_at.isoformat() if r.deleted_at else None,
            "previous_versions": versions.get(r.id, []),
        } for r in rows],
    }
    blob = json.dumps(data, ensure_ascii=False, indent=1).encode()
    await m.answer_document(BufferedInputFile(blob, filename="loggysave_export.json"),
                            caption=f"Сообщений в файле: {len(rows)}" + (f" (последние {EXPORT_LIMIT} не вошли)" if truncated else ""))


# ───────────────────────── Поддержка оплаты ─────────────────────────

@router.message(Command("paysupport"))
async def paysupport(m: Message):
    async with Session() as s:
        pays = (await s.execute(
            select(Payment).where(Payment.user_id == m.from_user.id).order_by(Payment.id.desc()).limit(3)
        )).scalars().all()
    lines = "\n".join(
        f"#{p.id} · {PLANS[p.plan][0] if p.plan in PLANS else p.plan} · {PAY_STATUS.get(p.status, p.status)}"
        for p in pays
    ) or "платежей пока нет"
    contact = html.escape(SUPPORT_CONTACT) if SUPPORT_CONTACT else "администратору бота"
    await m.answer(
        "<b>Поддержка по оплате</b>\n\n"
        f"Если деньги списались, а Premium не включился, или нужен возврат, напишите {contact} и укажите номер платежа.\n\n"
        f"<b>Ваши последние платежи:</b>\n{lines}",
        reply_markup=k.kb([[k.btn("Написать в поддержку", url=SUPPORT_URL)]]) if SUPPORT_URL else None,
    )


# ───────────────────────── Напоминание об окончании Premium ─────────────────────────

async def premium_reminder_once(bot: Bot) -> None:
    async with Session() as s:
        soon = now() + timedelta(days=3)
        users = (await s.execute(select(User).where(
            User.premium_forever.is_not(True), User.banned.is_not(True),
            User.premium_until.is_not(None), User.premium_until > now(), User.premium_until <= soon,
        ))).scalars().all()
        for u in users:
            if u.expiry_notified == u.premium_until:
                continue
            u.expiry_notified = u.premium_until  # помечаем сразу: даже если отправка не удалась, не спамим
            try:
                await bot.send_message(
                    u.id,
                    f"{te('PREMIUM', '🙂')} <b>Premium скоро закончится</b>\n\n"
                    f"Действует до {u.premium_until:%d.%m.%Y}. Продлите, чтобы бот не перестал показывать "
                    "удалённые и изменённые сообщения.",
                    reply_markup=k.kb([[k.btn("Продлить", cb="premium:menu", style="success", icon="PREMIUM")]]),
                )
            except Exception:
                log.info("не удалось отправить напоминание пользователю %s", u.id)
        await s.commit()


async def premium_reminder(bot: Bot) -> None:
    await supervised(bot, "напоминания о Premium", lambda: premium_reminder_once(bot), 3600)
