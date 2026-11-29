"""Сохранение переписок из Business-подключений + уведомления об удалении/изменении."""
import html
import logging
from datetime import timezone

from aiogram import Bot, F, Router
from aiogram.types import BusinessMessagesDeleted, CallbackQuery, Message
from sqlalchemy import select

from .. import keyboards as k
from ..db import BusinessChat, MessageVersion, SavedMessage, Session, User, now, touch_user

router = Router()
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


async def save(s, owner: User, m: Message) -> SavedMessage:
    chat = await s.get(BusinessChat, (owner.id, m.chat.id))
    if chat is None:
        chat = BusinessChat(owner_id=owner.id, chat_id=m.chat.id)
        s.add(chat)
    chat.name = m.chat.full_name or ""
    chat.username = m.chat.username
    chat.updated_at = now()

    ctype, text, file_id = extract(m)
    sender = m.from_user
    row = SavedMessage(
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
    )
    s.add(row)
    await s.flush()
    return row


# ───────────────────────── обработчики событий ─────────────────────────

@router.business_message()
async def on_message(m: Message, bot: Bot):
    async with Session() as s:
        owner = await get_owner(s, bot, m.business_connection_id)
        if owner is None:
            return
        if await find_row(s, owner.id, m.chat.id, m.message_id) is None:
            await save(s, owner, m)
        await s.commit()


@router.edited_business_message()
async def on_edited(m: Message, bot: Bot):
    notify = None
    async with Session() as s:
        owner = await get_owner(s, bot, m.business_connection_id)
        if owner is None:
            return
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
                if not row.is_outgoing:
                    peer = await peer_info(s, owner.id, row.chat_id, row.sender_name)
                    notify = (peer, row.id, old, text)
        await s.commit()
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
        incoming = [r for r in rows if not r.is_outgoing]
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


def notif_kb(peer, hist_pk: int | None = None, premium: bool = False):
    row = [k.btn("Открыть чат", url=open_url(peer), style="success", icon="OPEN_CHAT")]
    if hist_pk:
        row.append(k.btn("История правок", cb=f"hist:{hist_pk}", style="danger", icon="HISTORY"))
    rows = [row]
    if premium:
        rows.append([k.btn("Открыть Premium", cb="premium:menu", style="primary", icon="PREMIUM")])
    return k.kb(rows)


async def safe_send(coro):
    try:
        await coro
    except Exception:
        log.exception("не удалось отправить уведомление")


async def notify_edited(bot: Bot, owner: User, peer, pk: int, old: str | None, new: str | None):
    if not owner.notify_edited:
        return
    who = who_html(peer)
    if not owner.is_premium:
        await safe_send(bot.send_message(
            owner.id,
            f"✏️ <b>Изменено сообщение</b>\n👤 {who}\n\nЧто было написано раньше, видно с Premium.",
            reply_markup=notif_kb(peer, premium=True),
            link_preview_options={"is_disabled": True},
        ))
        return
    await safe_send(bot.send_message(
        owner.id,
        f"✏️ <b>Изменено сообщение</b>\n👤 {who}\n\n<b>Было:</b>\n{quote(old)}<b>Стало:</b>\n{quote(new)}",
        reply_markup=notif_kb(peer, hist_pk=pk),
        link_preview_options={"is_disabled": True},
    ))


async def notify_deleted(bot: Bot, owner: User, peer, rows: list[SavedMessage], edited: set[int]):
    if not owner.notify_deleted or not rows:
        return
    who = who_html(peer)
    if not owner.is_premium:
        await safe_send(bot.send_message(
            owner.id,
            f"🗑 <b>Удалено сообщений: {len(rows)}</b>\n👤 {who}\n\nЧто в них было, видно с Premium.",
            reply_markup=notif_kb(peer, premium=True),
            link_preview_options={"is_disabled": True},
        ))
        return
    for r in rows:
        kb = notif_kb(peer, hist_pk=r.id if r.id in edited else None)
        head = f"🗑 <b>Удалено сообщение</b>\n👤 {who}"
        if r.file_id and r.content_type in SENDERS:
            cap = head + (f"\n\n{quote(r.text, 700)}" if r.text else "")
            await safe_send(getattr(bot, SENDERS[r.content_type])(owner.id, r.file_id, caption=cap, reply_markup=kb))
        elif r.file_id and r.content_type in NO_CAPTION:
            # кружки и стикеры без подписи: сначала медиа, под ним оформленное уведомление
            await safe_send(getattr(bot, NO_CAPTION[r.content_type])(owner.id, r.file_id))
            await safe_send(bot.send_message(owner.id, head, reply_markup=kb, link_preview_options={"is_disabled": True}))
        else:
            await safe_send(bot.send_message(
                owner.id, f"{head}\n\n{quote(r.text)}", reply_markup=kb, link_preview_options={"is_disabled": True}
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
    parts = [f"✏️ <b>История правок</b>\n👤 {who_html(peer)}\n"]
    if hidden:
        parts.append(f"<i>Ранние версии скрыты: {hidden}</i>\n")
    for j, text in enumerate(entries):
        i = hidden + j
        label = "Оригинал" if i == 0 else ("Сейчас" if i == total - 1 else f"Правка {i}")
        parts.append(f"<b>{label}</b>\n{quote(text, 400)}")
    await c.message.reply("\n".join(parts), reply_markup=notif_kb(peer), link_preview_options={"is_disabled": True})
    await c.answer()
