"""Сохранение переписок из Business-подключений + уведомления об удалении/изменении."""
import asyncio
import html
import logging
import re
from datetime import datetime, timedelta, timezone

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.exceptions import TelegramRetryAfter
from aiogram.types import BusinessMessagesDeleted, CallbackQuery, Message
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .. import ai, helpers, keyboards as k
from ..config import (AI_BUSY_MINUTES, AI_ENABLED, AI_MAX_PER_DAY, AI_MAX_PER_HOUR, AI_REPLY_PREFIX, TZ)
from ..emoji import te
from ..db import (AiLog, AutoReplyLog, BusinessChat, MessageVersion, MutedChat, SavedMessage, Session, User, engine,
                  now, touch_user)
from ..maintenance import alert_admins
from ..stats import chat_stats, owner_stats

router = Router()

# ───────── быстрое удаление сообщений заглушённых собеседников ─────────
# Проверка идёт из памяти и самой первой (до базы), удаление запускается сразу и параллельно с остальной обработкой.
MUTED: dict[tuple[str, int], int] = {}   # (id бизнес-подключения, id чата) -> id владельца
MUTED_ALL: set[tuple[int, int]] = set()  # (id владельца, id чата) для всех заглушённых чатов: проверка без запроса в базу
_fast_tasks: set[asyncio.Task] = set()


async def refresh_mute_cache() -> None:
    """Список заглушённых чатов только тех владельцев, у кого мут сейчас реально работает (Premium и право на удаление)."""
    async with Session() as s:
        rows = (await s.execute(
            select(User, MutedChat.chat_id).join(MutedChat, MutedChat.owner_id == User.id)
            .where(User.connection_id.is_not(None), User.connected.is_(True), User.banned.is_not(True))
        )).all()
        everyone = {(o, c) for o, c in (await s.execute(select(MutedChat.owner_id, MutedChat.chat_id))).all()}
    fresh = {(u.connection_id, chat_id): u.id for u, chat_id in rows
             if u.is_premium and (u.rights or {}).get("can_delete_all_messages")}
    for key in [k for k in MUTED if k not in fresh]:  # не очищаем целиком: иначе на миг пропадёт мут у всех
        del MUTED[key]
    MUTED.update(fresh)
    MUTED_ALL.intersection_update(everyone)
    MUTED_ALL.update(everyone)


def cache_mute(owner: User, chat_id: int, on: bool) -> None:
    """Сразу обновляет кэш после .мут / .размут / кнопки, не дожидаясь периодического обновления."""
    (MUTED_ALL.add if on else MUTED_ALL.discard)((owner.id, chat_id))
    key = (owner.connection_id, chat_id)
    if on and owner.connection_id and owner.is_premium and (owner.rights or {}).get("can_delete_all_messages"):
        MUTED[key] = owner.id
    else:
        MUTED.pop(key, None)


async def _fast_delete(bot: Bot, conn_id: str, message_id: int) -> bool:
    for attempt in (1, 2):
        try:
            await bot.delete_business_messages(conn_id, [message_id])
            return True
        except TelegramRetryAfter as e:
            if attempt == 2:
                return False
            await asyncio.sleep(min(e.retry_after, 5))
        except Exception:
            return False
    return False


class MuteFastPath(BaseMiddleware):
    """Самый первый обработчик бизнес-сообщений: если собеседник заглушён, удаляем сообщение немедленно."""

    async def __call__(self, handler, event: Message, data):
        owner_id = MUTED.get((event.business_connection_id, event.chat.id))
        if owner_id is not None and event.from_user is not None and event.from_user.id != owner_id:
            task = asyncio.create_task(_fast_delete(data["bot"], event.business_connection_id, event.message_id))
            _fast_tasks.add(task)
            task.add_done_callback(_fast_tasks.discard)
            data["fast_kill"] = task
        return await handler(event, data)


router.business_message.outer_middleware(MuteFastPath())
router.edited_business_message.outer_middleware(MuteFastPath())
log = logging.getLogger(__name__)

MAX_TEXT = 3000
SENDERS = {
    "photo": "send_photo",
    "video": "send_video",
    "voice": "send_voice",
    "audio": "send_audio",
    "document": "send_document",
    "animation": "send_animation",
}
NO_CAPTION = {"video_note": "send_video_note", "sticker": "send_sticker"}
TYPE_LABEL = {"photo": "Фото", "video": "Видео", "voice": "Голосовое", "video_note": "Видеосообщение",
              "audio": "Аудио", "document": "Файл", "animation": "GIF", "sticker": "Стикер"}
MAX_SEPARATE = 5      # столько удалённых сообщений за раз показываем по одному, остальные одним списком
SUMMARY_LINES = 15


# ───────────────────────── разбор и сохранение ─────────────────────────

def extract(m: Message) -> tuple[str, str | None, str | None]:
    """-> (тип, текст/подпись, file_id)"""
    if m.text:
        return "text", m.text, None
    cap = m.caption
    if m.animation:  # раньше document: у гифок заполнены оба поля
        return "animation", cap, m.animation.file_id
    if m.photo:
        return "photo", cap, m.photo[-1].file_id
    if m.video:
        return "video", cap, m.video.file_id
    if m.video_note:
        return "video_note", None, m.video_note.file_id
    if m.voice:
        return "voice", cap, m.voice.file_id
    if m.audio:
        return "audio", cap, m.audio.file_id
    if m.document:
        return "document", cap, m.document.file_id
    if m.sticker:
        return "sticker", m.sticker.emoji, m.sticker.file_id
    return "other", cap, None


def utc(dt):
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


async def get_owner(s, bot: Bot, conn_id: str | None) -> User | None:
    """Владелец подключения. Заблокированного владельца бот не обслуживает (BanMiddleware сюда не доходит:
    в бизнес-событиях from_user это собеседник, а не владелец)."""
    owner = await _load_owner(s, bot, conn_id)
    return None if owner is not None and owner.banned else owner


async def _load_owner(s, bot: Bot, conn_id: str | None) -> User | None:
    if not conn_id:
        return None
    res = await s.execute(select(User).where(User.connection_id == conn_id))
    owner = res.scalars().first()
    if owner:
        if not owner.connected:  # самолечение: пришло событие, значит подключение живо
            try:
                conn = await bot.get_business_connection(conn_id)
                owner.connected = conn.is_enabled
                if getattr(conn, "rights", None):
                    owner.rights = conn.rights.model_dump(exclude_none=True)
            except Exception:
                pass
        return owner
    try:  # подключение появилось, пока бот был выключен
        conn = await bot.get_business_connection(conn_id)
    except Exception:
        return None
    owner = await touch_user(s, conn.user)
    owner.connected, owner.connection_id = conn.is_enabled, conn_id
    if getattr(conn, "rights", None):
        owner.rights = conn.rights.model_dump(exclude_none=True)
    return owner


async def find_row(s, owner_id: int, chat_id: int, message_id: int) -> SavedMessage | None:
    res = await s.execute(
        select(SavedMessage).where(
            SavedMessage.owner_id == owner_id,
            SavedMessage.chat_id == chat_id,
            SavedMessage.message_id == message_id,
        )
    )
    return res.scalars().first()


def _insert(table):
    """INSERT с поддержкой ON CONFLICT для обоих диалектов (PostgreSQL на проде, SQLite локально)."""
    return (pg_insert if engine.dialect.name == "postgresql" else sqlite_insert)(table)


async def save(s, owner: User, m: Message, need_row: bool = True) -> SavedMessage | None:
    """Сохраняет сообщение атомарно: параллельные апдейты (новое сообщение и его правка, повторная доставка)
    не падают на уникальном ключе, а просто не дублируют запись."""
    name, username = m.chat.full_name or "", m.chat.username
    chat_ins = _insert(BusinessChat).values(
        owner_id=owner.id, chat_id=m.chat.id, name=name, username=username, updated_at=now())
    await s.execute(chat_ins.on_conflict_do_update(
        index_elements=["owner_id", "chat_id"],
        set_={"name": name, "username": username, "updated_at": now()},
    ))

    ctype, text, file_id = extract(m)
    sender = m.from_user
    await s.execute(_insert(SavedMessage).values(
        owner_id=owner.id,
        chat_id=m.chat.id,
        message_id=m.message_id,
        sender_id=sender.id if sender else m.chat.id,
        sender_name=(sender.full_name if sender else m.chat.full_name) or "",
        is_outgoing=bool(sender and sender.id == owner.id),
        content_type=ctype,
        text=text,
        file_id=file_id,
        date=utc(m.date),
    ).on_conflict_do_nothing(index_elements=["owner_id", "chat_id", "message_id"]))
    return await find_row(s, owner.id, m.chat.id, m.message_id) if need_row else None


# ───────────────────────── обработчики событий ─────────────────────────

AUTOREPLY_COOLDOWN = timedelta(hours=12)
AI_DEBOUNCE = 3  # секунд ждём: человек часто пишет несколькими сообщениями подряд, отвечаем один раз на все
_ai_busy: set[tuple[int, int]] = set()


async def ai_prepare(s, owner: User, m: Message) -> dict | None:
    """Решает, отвечать ли ИИ, и резервирует ответ в лимите. Ничего не шлёт."""
    if not (AI_ENABLED and owner.ai_on and owner.is_premium):
        return None
    sender = m.from_user
    if sender is None or sender.id == owner.id or sender.is_bot or not (m.text and m.text.strip()):
        return None  # отвечаем только на текст живых людей, ботам нет (иначе возможна бесконечная переписка двух ботов)
    t = now()
    # владелец сам писал в этот чат недавно: не вмешиваемся (свои же ответы ИИ при этом не считаем)
    ai_ids = select(AiLog.message_id).where(AiLog.owner_id == owner.id, AiLog.chat_id == m.chat.id, AiLog.message_id.is_not(None))
    last_own = await s.scalar(select(func.max(SavedMessage.date)).where(
        SavedMessage.owner_id == owner.id, SavedMessage.chat_id == m.chat.id, SavedMessage.is_outgoing.is_(True),
        SavedMessage.message_id.not_in(ai_ids)))
    if last_own and t - last_own < timedelta(minutes=AI_BUSY_MINUTES):
        return None
    per_hour = await s.scalar(select(func.count()).select_from(AiLog).where(
        AiLog.owner_id == owner.id, AiLog.chat_id == m.chat.id, AiLog.created_at > t - timedelta(hours=1)))
    per_day = await s.scalar(select(func.count()).select_from(AiLog).where(
        AiLog.owner_id == owner.id, AiLog.created_at > t - timedelta(days=1)))
    if (per_hour or 0) >= AI_MAX_PER_HOUR or (per_day or 0) >= AI_MAX_PER_DAY:
        return None
    row = AiLog(owner_id=owner.id, chat_id=m.chat.id)
    s.add(row)
    await s.flush()
    return {"log_id": row.id, "owner_id": owner.id, "name": owner.first_name, "prompt": owner.ai_prompt}


async def _ai_history(owner_id: int, chat_id: int) -> list[tuple[bool, str]]:
    async with Session() as s:
        rows = (await s.execute(
            select(SavedMessage.is_outgoing, SavedMessage.text).where(
                SavedMessage.owner_id == owner_id, SavedMessage.chat_id == chat_id, SavedMessage.text.is_not(None),
                SavedMessage.deleted_at.is_(None),
            ).order_by(SavedMessage.id.desc()).limit(ai.CONTEXT_MESSAGES))).all()
    return [(bool(o), t) for o, t in reversed(rows)]


async def _ai_release(log_id: int) -> None:
    """Ответ не ушёл: возвращаем запись из лимита."""
    async with Session() as s:
        await s.execute(delete(AiLog).where(AiLog.id == log_id))
        await s.commit()


async def ai_respond(bot: Bot, chat_id: int, conn_id: str, job: dict) -> None:
    key = (job["owner_id"], chat_id)
    if key in _ai_busy:  # на предыдущее сообщение этого чата уже готовится ответ
        return await _ai_release(job["log_id"])
    _ai_busy.add(key)
    try:
        await asyncio.sleep(AI_DEBOUNCE)
        history = await _ai_history(job["owner_id"], chat_id)
        try:
            await bot.send_chat_action(chat_id, "typing", business_connection_id=conn_id)
        except Exception:
            pass
        text = await ai.generate(job["name"], job["prompt"], history)
        if not text:
            return await _ai_release(job["log_id"])
        from ..emoji import premium_service_text
        prefix = premium_service_text(html.escape(AI_REPLY_PREFIX))
        sent = await safe_send(lambda: bot.send_message(chat_id, prefix + html.escape(text), business_connection_id=conn_id))
        if sent is None:
            return await _ai_release(job["log_id"])
        async with Session() as s:
            row = await s.get(AiLog, job["log_id"])
            if row:
                row.message_id = sent.message_id
            await s.commit()
    except Exception as e:
        log.exception("ИИ-автоответчик: ошибка")
        await alert_admins(bot, "ai-error", f"⚠️ ИИ-автоответчик не сработал: {type(e).__name__}: {e}"[:500], cooldown=1800)
        await _ai_release(job["log_id"])
    finally:
        _ai_busy.discard(key)


async def autoreply_for(s, owner: User, m: Message) -> str | None:
    """Текст автоответа, если пора ответить собеседнику (не чаще раза в 12 часов на чат)."""
    if not (owner.autoreply_on and owner.autoreply_text and owner.is_premium):
        return None
    sender = m.from_user
    if sender is None or sender.id == owner.id or sender.is_bot:
        return None
    row = await s.get(AutoReplyLog, (owner.id, m.chat.id))
    if row and now() - row.sent_at < AUTOREPLY_COOLDOWN:
        return None
    if row is None:
        s.add(AutoReplyLog(owner_id=owner.id, chat_id=m.chat.id, sent_at=now()))
    else:
        row.sent_at = now()
    return owner.autoreply_text


@router.business_message(F.text.regexp(helpers.CHAT_CMD_RE, flags=re.IGNORECASE))
async def on_command(m: Message, bot: Bot):
    """Команды владельца прямо в чатах: .нг, .итог, .наша стата, .мут, .размут, .команды. Команда удаляется, вместо неё уходит результат."""
    to_owner, markup, private_warn = False, None, None
    async with Session() as s:
        owner = await get_owner(s, bot, m.business_connection_id)
        if owner is None or not m.from_user or m.from_user.id != owner.id:
            raise SkipHandler  # чужое сообщение: обычная обработка
        today = datetime.now(TZ).date()
        cmd = re.sub(r"\s+", " ", m.text.strip().lower())
        if cmd == ".нг":
            text = helpers.newyear_text(today)
        elif cmd == ".итог":
            st = await owner_stats(s, owner.id, since=datetime(today.year, 1, 1))
            text = helpers.year_summary(st, today.year)
        elif cmd == ".наша стата":
            text = helpers.chat_summary(await chat_stats(s, owner.id, m.chat.id))
        elif cmd in (".мут", ".размут"):
            on = cmd == ".мут"
            if on and not owner.is_premium:  # про Premium пишем только владельцу, не в чат
                text, to_owner = f"{te('WARN', '⚠️')} Команда <code>.мут</code> доступна с Premium.", True
            else:
                row = await s.get(MutedChat, (owner.id, m.chat.id))
                if on and row is None:
                    s.add(MutedChat(owner_id=owner.id, chat_id=m.chat.id))
                elif not on and row is not None:
                    await s.delete(row)
                text, markup = mute_view(on)
                cache_mute(owner, m.chat.id, on)
                if on and not (owner.rights or {}).get("can_delete_all_messages"):
                    private_warn = (f"{te('WARN', '⚠️')} Мут включён, но боту не выдано право «Удаление любых сообщений»: "
                                    "новые сообщения собеседника удаляться не будут. Включите его в «Автоматизация чатов».")
        else:  # .команды: список уходит только владельцу, в чат с собеседником ничего не пишем
            text, to_owner = helpers.chat_commands_text(), True
        await s.commit()
    if markup is not None:  # .мут / .размут: команда прямо в чате превращается в сообщение с кнопкой
        if private_warn:
            await safe_send(lambda: bot.send_message(owner.id, private_warn))
        if not await show_mute(bot, m, text, markup):
            log.error("не удалось показать результат .мут")
        return
    # сначала отправляем результат (если не вышло, команда останется в чате), потом удаляем команду
    try:
        try:
            await _send_command_result(bot, m, owner.id, text, to_owner)
        except Exception:  # например, не приняли премиум-эмодзи: пробуем без них
            await _send_command_result(bot, m, owner.id, re.sub(r"</?tg-emoji[^>]*>", "", text), to_owner)
    except Exception:
        return log.exception("не удалось отправить результат команды")
    try:
        await bot.delete_business_messages(m.business_connection_id, [m.message_id])
    except Exception:
        log.info("не удалось удалить команду (нужно право «удалять свои сообщения»)")


def mute_view(on: bool):
    """Сообщение в чате и красная/зелёная кнопка под ним."""
    if on:
        return (f"{te('OFF', '🔇')} <b>Мут включён.</b> Пользователь замучен.",
                k.kb([[k.btn("Выключить", cb="mute:off", style="danger")]]))
    return (f"{te('ON', '🔊')} <b>Мут выключен.</b> Пользователь размучен.",
            k.kb([[k.btn("Включить", cb="mute:on", style="success")]]))


async def show_mute(bot: Bot, m: Message, text: str, markup) -> bool:
    """Правит сообщение с командой прямо в чате. Если изменить нельзя, отправляет новое и удаляет команду.
    Если не приняли премиум-эмодзи, повторяет без них."""
    plain = re.sub(r"</?tg-emoji[^>]*>", "", text)
    for t in (text, plain):
        try:
            await bot.edit_message_text(t, business_connection_id=m.business_connection_id, chat_id=m.chat.id,
                                        message_id=m.message_id, reply_markup=markup)
            return True
        except Exception:
            continue
    for t in (text, plain):
        try:
            await bot.send_message(m.chat.id, t, business_connection_id=m.business_connection_id, reply_markup=markup)
        except Exception:
            continue
        try:
            await bot.delete_business_messages(m.business_connection_id, [m.message_id])
        except Exception:
            log.info("не удалось удалить команду (нужно право «удалять свои сообщения»)")
        return True
    return False


@router.callback_query(F.data.in_({"mute:on", "mute:off"}))
async def mute_button(c: CallbackQuery, bot: Bot):
    """Кнопка под сообщением «Мут включён»: нажать может только владелец чата."""
    msg = c.message
    conn_id = getattr(msg, "business_connection_id", None)
    if conn_id is None or getattr(msg, "chat", None) is None:
        return await c.answer("Не удалось определить чат", show_alert=True)
    on = c.data == "mute:on"
    async with Session() as s:
        owner = await get_owner(s, bot, conn_id)
        if owner is None or owner.id != c.from_user.id:
            return await c.answer("Эта кнопка только для владельца чата", show_alert=True)
        if on and not owner.is_premium:
            return await c.answer("Мут доступен с Premium", show_alert=True)
        row = await s.get(MutedChat, (owner.id, msg.chat.id))
        if on and row is None:
            s.add(MutedChat(owner_id=owner.id, chat_id=msg.chat.id))
        elif not on and row is not None:
            await s.delete(row)
        await s.commit()
    cache_mute(owner, msg.chat.id, on)
    text, markup = mute_view(on)
    for t in (text, re.sub(r"</?tg-emoji[^>]*>", "", text)):
        try:
            await msg.edit_text(t, reply_markup=markup)
            break
        except Exception:
            continue
    await c.answer("Мут включён" if on else "Мут выключен")


async def _send_command_result(bot: Bot, m: Message, owner_id: int, text: str, to_owner: bool) -> None:
    if to_owner:
        await bot.send_message(owner_id, text)
    else:
        await bot.send_message(m.chat.id, text, business_connection_id=m.business_connection_id)


def is_muted(owner_id: int, chat_id: int) -> bool:
    return (owner_id, chat_id) in MUTED_ALL  # из памяти, без запроса в базу


def _from_other(owner: User, m: Message) -> bool:
    return m.from_user is not None and m.from_user.id != owner.id


_mute_warned: dict[tuple[int, int], datetime] = {}


async def delete_muted(bot: Bot, owner: User, m: Message) -> None:
    """Мут собеседника: сообщение удаляется сразу. Нужно право «Удаление любых сообщений»."""
    if not (owner.rights or {}).get("can_delete_all_messages"):
        key, t = (owner.id, m.chat.id), now()
        if key not in _mute_warned or t - _mute_warned[key] > timedelta(hours=6):  # предупреждаем не чаще раза в 6 часов
            _mute_warned[key] = t
            await safe_send(lambda: bot.send_message(
                owner.id, f"{te('WARN', '⚠️')} Не могу удалить сообщение заглушённого собеседника: боту не выдано право "
                          "«Удаление любых сообщений». Включите его в «Автоматизация чатов»."))
        return
    await safe_send(lambda: bot.delete_business_messages(m.business_connection_id, [m.message_id]))


@router.business_message()
async def on_message(m: Message, bot: Bot, fast_kill: asyncio.Task | None = None):
    reply, job, kill = None, None, False
    async with Session() as s:
        owner = await get_owner(s, bot, m.business_connection_id)
        if owner is None:
            return
        await save(s, owner, m, need_row=False)  # нужна только запись, читать её обратно не надо
        if is_muted(owner.id, m.chat.id):
            kill = _from_other(owner, m) and owner.is_premium  # заглушённый собеседник: сообщение удаляем
        else:
            job = await ai_prepare(s, owner, m)
            if job is None:  # ИИ не отвечает: может сработать обычный автоответ
                reply = await autoreply_for(s, owner, m)
        await s.commit()
    if kill and not (fast_kill and await fast_kill):  # быстрый путь не сработал: пробуем обычным (заодно предупредим об отсутствии права)
        await delete_muted(bot, owner, m)
    if job:
        await ai_respond(bot, m.chat.id, m.business_connection_id, job)
    if reply:
        await safe_send(lambda: bot.send_message(
            m.chat.id, html.escape(reply), business_connection_id=m.business_connection_id))


@router.edited_business_message()
async def on_edited(m: Message, bot: Bot, fast_kill: asyncio.Task | None = None):
    notify = None
    async with Session() as s:
        owner = await get_owner(s, bot, m.business_connection_id)
        if owner is None:
            return
        kill = _from_other(owner, m) and owner.is_premium and is_muted(owner.id, m.chat.id)
        row = await find_row(s, owner.id, m.chat.id, m.message_id)
        if row is None:  # раньше не видели это сообщение
            await save(s, owner, m)
        else:
            _ctype, text, file_id = extract(m)
            old = row.text
            if file_id:
                row.file_id = file_id
            if old != text:
                s.add(MessageVersion(message_pk=row.id, text=old))
                row.text, row.edited_at = text, now()
                if not row.is_outgoing and not is_muted(owner.id, row.chat_id):
                    peer = await peer_info(s, owner.id, row.chat_id, row.sender_name)
                    notify = (peer, row.id, old, text)
        await s.commit()
    if kill and not (fast_kill and await fast_kill):
        await delete_muted(bot, owner, m)
    if notify:
        await notify_edited(bot, owner, *notify)


@router.deleted_business_messages()
async def on_deleted(ev: BusinessMessagesDeleted, bot: Bot):
    async with Session() as s:
        owner = await get_owner(s, bot, ev.business_connection_id)
        if owner is None:
            return
        res = await s.execute(
            select(SavedMessage).where(
                SavedMessage.owner_id == owner.id,
                SavedMessage.chat_id == ev.chat.id,
                SavedMessage.message_id.in_(ev.message_ids),
                SavedMessage.deleted_at.is_(None),
            )
        )
        rows = [r for r in res.scalars().all()]
        for r in rows:
            r.deleted_at = now()
        muted = is_muted(owner.id, ev.chat.id)
        incoming = [] if muted else [r for r in rows if not r.is_outgoing]
        edited = set()
        peer = None
        if incoming:
            peer = await peer_info(s, owner.id, ev.chat.id, incoming[0].sender_name or ev.chat.full_name)
            res = await s.execute(
                select(MessageVersion.message_pk).where(MessageVersion.message_pk.in_([r.id for r in incoming]))
            )
            edited = set(res.scalars().all())
        await s.commit()
    if incoming:
        await notify_deleted(bot, owner, peer, incoming, edited)


# ───────────────────────── оформление ─────────────────────────

def quote(text: str | None, limit: int = MAX_TEXT) -> str:
    text = (text or "").strip() or "—"
    if len(text) > limit:
        text = text[:limit] + "…"
    return f"<blockquote>{html.escape(text)}</blockquote>"


async def peer_info(s, owner_id: int, chat_id: int, fallback_name: str):
    """(chat_id, username, имя) собеседника."""
    row = await s.get(BusinessChat, (owner_id, chat_id))
    name = (row.name if row and row.name else fallback_name) or ""
    return chat_id, (row.username if row else None), name


def who_html(peer) -> str:
    chat_id, username, name = peer
    if username:
        label = f"{html.escape(name)} · @{html.escape(username)}" if name else f"@{html.escape(username)}"
        return label
    return f'<a href="tg://user?id={chat_id}">{html.escape(name or "Профиль собеседника")}</a>'


def open_url(peer) -> str:
    chat_id, username, _ = peer
    return f"https://t.me/{username}" if username else f"tg://user?id={chat_id}"


def notif_kb(peer, hist_pk: int | None = None, imp_pk: int | None = None):
    row = [k.btn("Открыть чат", url=open_url(peer), style="success", icon="OPEN_CHAT")]
    if hist_pk:
        row.append(k.btn("История правок", cb=f"hist:{hist_pk}", style="danger", icon="HISTORY"))
    rows = [row]
    if imp_pk:
        rows.append([k.btn("В важные", cb=f"imp:add:{imp_pk}", icon="IMPORTANT")])
    return k.kb(rows)


def paywall_kb(peer):
    """Под уведомлением без Premium: главная кнопка, затем «Открыть чат»."""
    return k.kb([
        [k.btn("Подключить Premium", cb="premium:menu", style="success", icon="PREMIUM")],
        [k.btn("Открыть чат", url=open_url(peer), icon="OPEN_CHAT")],
    ])


async def safe_send(make, tries: int = 3):
    """Отправка с повтором при flood-limit. make: функция без аргументов, возвращающая корутину."""
    for _ in range(tries):
        try:
            return await make()
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except Exception:
            log.exception("не удалось отправить уведомление")
            return None
    log.error("уведомление не отправлено: слишком много повторов из-за лимитов Telegram")
    return None


async def notify_edited(bot: Bot, owner: User, peer, pk: int, old: str | None, new: str | None):
    if not owner.notify_edited:
        return
    who = who_html(peer)
    if not owner.is_premium:
        await safe_send(lambda: bot.send_message(
            owner.id, helpers.paywall_text("edited", who), reply_markup=paywall_kb(peer),
            link_preview_options={"is_disabled": True},
        ))
        return
    await safe_send(lambda: bot.send_message(
        owner.id,
        f"{te('EDIT', '✏️')} <b>Изменено сообщение</b>\n{te('PROFILE', '👤')} {who}\n\n<b>Было:</b>\n{quote(old)}<b>Стало:</b>\n{quote(new)}",
        reply_markup=notif_kb(peer, hist_pk=pk, imp_pk=pk),
        link_preview_options={"is_disabled": True},
    ))


async def _send_deleted_one(bot: Bot, owner: User, peer, r: SavedMessage, edited: set[int]):
    who = who_html(peer)
    kb = notif_kb(peer, hist_pk=r.id if r.id in edited else None, imp_pk=r.id)
    head = f"{te('TRASH', '🗑')} <b>Удалено сообщение</b>\n{te('PROFILE', '👤')} {who}"

    def text_msg(extra: str = ""):
        return lambda: bot.send_message(owner.id, f"{head}{extra}\n\n{quote(r.text)}", reply_markup=kb,
                                        link_preview_options={"is_disabled": True})

    if r.file_id and r.content_type in SENDERS:
        cap = head + (f"\n\n{quote(r.text, 700)}" if r.text else "")
        sent = await safe_send(lambda: getattr(bot, SENDERS[r.content_type])(owner.id, r.file_id, caption=cap, reply_markup=kb))
        if sent is None:  # файл недоступен (например, устарел file_id): хотя бы текст не теряем
            await safe_send(text_msg(f"\n<i>({TYPE_LABEL.get(r.content_type, 'файл')} недоступно)</i>"))
    elif r.file_id and r.content_type in NO_CAPTION:
        # кружки и стикеры без подписи: сначала медиа, под ним оформленное уведомление
        await safe_send(lambda: getattr(bot, NO_CAPTION[r.content_type])(owner.id, r.file_id))
        await safe_send(lambda: bot.send_message(owner.id, head, reply_markup=kb, link_preview_options={"is_disabled": True}))
    else:
        await safe_send(text_msg())


def _summary_line(r: SavedMessage) -> str:
    t = (r.text or "").strip().replace("\n", " ")
    label = TYPE_LABEL.get(r.content_type)
    if t:
        t = t[:100] + ("…" if len(t) > 100 else "")
        return f"• {html.escape(t)}" + (f" <i>({label})</i>" if label else "")
    return f"• <i>{label or 'Сообщение'}</i>"


async def notify_deleted(bot: Bot, owner: User, peer, rows: list[SavedMessage], edited: set[int]):
    if not owner.notify_deleted or not rows:
        return
    who = who_html(peer)
    if not owner.is_premium:
        label = TYPE_LABEL.get(rows[0].content_type) if len(rows) == 1 else None  # тип (фото, голосовое) показываем, текст нет
        await safe_send(lambda: bot.send_message(
            owner.id, helpers.paywall_text("deleted", who, len(rows), label), reply_markup=paywall_kb(peer),
            link_preview_options={"is_disabled": True},
        ))
        return
    # первые несколько показываем по одному, массовое удаление сворачиваем в один список: так не упираемся в лимиты Telegram
    for r in rows[:MAX_SEPARATE]:
        await _send_deleted_one(bot, owner, peer, r, edited)
        await asyncio.sleep(0.1)
    rest = rows[MAX_SEPARATE:]
    if rest:
        lines = [_summary_line(r) for r in rest[:SUMMARY_LINES]]
        if len(rest) > SUMMARY_LINES:
            lines.append(f"…и ещё {len(rest) - SUMMARY_LINES}")
        await safe_send(lambda: bot.send_message(
            owner.id, f"{te('TRASH', '🗑')} <b>Ещё удалено: {len(rest)}</b>\n{te('PROFILE', '👤')} {who}\n\n<blockquote>" + "\n".join(lines) + "</blockquote>",
            reply_markup=notif_kb(peer), link_preview_options={"is_disabled": True},
        ))


@router.callback_query(F.data.startswith("hist:"))
async def history(c: CallbackQuery):
    pk = int(c.data.split(":")[1])
    async with Session() as s:
        owner = await s.get(User, c.from_user.id)
        row = await s.get(SavedMessage, pk)
        if not owner or not row or row.owner_id != owner.id:
            return await c.answer("Сообщение не найдено", show_alert=True)
        if not owner.is_premium:
            return await c.answer("История правок доступна с Premium", show_alert=True)
        res = await s.execute(
            select(MessageVersion).where(MessageVersion.message_pk == pk).order_by(MessageVersion.id)
        )
        entries = [v.text for v in res.scalars().all()] + [row.text]
        peer = await peer_info(s, owner.id, row.chat_id, row.sender_name)
    if len(entries) < 2:
        return await c.answer("Правок нет", show_alert=True)

    total, hidden = len(entries), 0
    if total > 8:
        hidden, entries = total - 8, entries[-8:]
    parts = [f"{te('EDIT', '✏️')} <b>История правок</b>\n{te('PROFILE', '👤')} {who_html(peer)}\n"]
    if hidden:
        parts.append(f"<i>Ранние версии скрыты: {hidden}</i>\n")
    for j, text in enumerate(entries):
        i = hidden + j
        label = "Оригинал" if i == 0 else ("Сейчас" if i == total - 1 else f"Правка {i}")
        parts.append(f"<b>{label}</b>\n{quote(text, 400)}")
    await c.message.reply("\n".join(parts), reply_markup=notif_kb(peer), link_preview_options={"is_disabled": True})
    await c.answer()
