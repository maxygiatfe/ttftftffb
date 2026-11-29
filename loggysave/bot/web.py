"""Веб-сервер мини-аппа «Мои чаты»: статика + JSON API с проверкой подписи Telegram."""
import hashlib
import hmac
import json
import logging
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qsl

from aiogram import Bot
from aiohttp import web
from sqlalchemy import func, select

from .config import BOT_TOKEN, BOT_USERNAME, PORT, WEBAPP_DIR
from .db import BusinessChat, MessageVersion, SavedMessage, Session, User

log = logging.getLogger(__name__)
CACHE = Path(tempfile.gettempdir()) / "loggysave_media"
EXT = {"photo": ".jpg", "video": ".mp4", "voice": ".ogg", "audio": ".mp3",
       "video_note": ".mp4", "animation": ".mp4", "sticker": ".webp", "document": ".bin"}


# ───────────── авторизация ─────────────

def validate_init_data(init_data: str, max_age: int = 86400 * 2) -> dict | None:
    """Проверка подписи initData по документации Telegram Mini Apps."""
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        got = pairs.pop("hash", None)
        if not got:
            return None
        check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, got):
            return None
        if time.time() - int(pairs.get("auth_date", "0")) > max_age:
            return None
        return json.loads(pairs["user"])
    except Exception:
        return None


@web.middleware
async def auth_mw(request: web.Request, handler):
    if request.path.startswith("/api/"):
        init = request.headers.get("X-Init-Data") or request.query.get("auth", "")
        user = validate_init_data(init)
        if not user:
            return web.json_response({"error": "auth"}, status=401)
        request["uid"] = user["id"]
    return await handler(request)


def iso(dt) -> str | None:
    return dt.isoformat() + "Z" if dt else None


async def premium_owner(request: web.Request) -> User | None:
    async with Session() as s:
        u = await s.get(User, request["uid"])
    return u if u and u.is_premium else None


def locked() -> web.Response:
    return web.json_response({"error": "premium"}, status=403)


# ───────────── API ─────────────

async def api_me(request: web.Request):
    async with Session() as s:
        u = await s.get(User, request["uid"])
    return web.json_response({
        "premium": bool(u and u.is_premium),
        "label": u.premium_label if u else "Premium не активен",
        "connected": bool(u and u.connected),
        "bot": BOT_USERNAME,
    })


async def api_chats(request: web.Request):
    if not await premium_owner(request):
        return locked()
    uid = request["uid"]
    async with Session() as s:
        chats = (await s.execute(
            select(BusinessChat).where(BusinessChat.owner_id == uid)
            .order_by(BusinessChat.updated_at.desc()).limit(300)
        )).scalars().all()
        last_ids = select(func.max(SavedMessage.id)).where(SavedMessage.owner_id == uid).group_by(SavedMessage.chat_id)
        lasts = {m.chat_id: m for m in (await s.execute(
            select(SavedMessage).where(SavedMessage.id.in_(last_ids)))).scalars().all()}
        dels = dict((await s.execute(
            select(SavedMessage.chat_id, func.count()).where(
                SavedMessage.owner_id == uid, SavedMessage.deleted_at.is_not(None)
            ).group_by(SavedMessage.chat_id))).all())
    out = []
    for c in chats:
        m = lasts.get(c.chat_id)
        out.append({
            "id": c.chat_id, "name": c.name, "username": c.username, "updated": iso(c.updated_at),
            "deleted": dels.get(c.chat_id, 0),
            "last": None if m is None else {
                "type": m.content_type, "text": (m.text or "")[:120], "out": m.is_outgoing,
                "date": iso(m.date), "deleted": m.deleted_at is not None,
            },
        })
    return web.json_response({"chats": out})


async def api_messages(request: web.Request):
    if not await premium_owner(request):
        return locked()
    uid = request["uid"]
    q = request.query
    chat_id = int(q.get("chat_id", "0"))
    limit = min(int(q.get("limit", "50")), 100)
    before = int(q["before"]) if q.get("before") else None
    async with Session() as s:
        stmt = select(SavedMessage).where(SavedMessage.owner_id == uid, SavedMessage.chat_id == chat_id)
        if before:
            stmt = stmt.where(SavedMessage.id < before)
        rows = (await s.execute(stmt.order_by(SavedMessage.id.desc()).limit(limit))).scalars().all()
        rows.reverse()
        ids = [r.id for r in rows]
        counts = {}
        if ids:
            counts = dict((await s.execute(
                select(MessageVersion.message_pk, func.count())
                .where(MessageVersion.message_pk.in_(ids)).group_by(MessageVersion.message_pk))).all())
    return web.json_response({
        "more": len(rows) == limit,
        "messages": [{
            "id": r.id, "out": r.is_outgoing, "type": r.content_type, "text": r.text,
            "media": bool(r.file_id), "date": iso(r.date), "edited": r.edited_at is not None,
            "deleted": r.deleted_at is not None, "versions": counts.get(r.id, 0),
        } for r in rows],
    })


async def api_history(request: web.Request):
    if not await premium_owner(request):
        return locked()
    pk = int(request.query.get("id", "0"))
    async with Session() as s:
        row = await s.get(SavedMessage, pk)
        if not row or row.owner_id != request["uid"]:
            return web.json_response({"error": "not_found"}, status=404)
        vers = (await s.execute(
            select(MessageVersion).where(MessageVersion.message_pk == pk).order_by(MessageVersion.id))).scalars().all()
    return web.json_response({"items": [v.text for v in vers] + [row.text]})


async def api_file(request: web.Request):
    if not await premium_owner(request):
        return locked()
    pk = int(request.query.get("id", "0"))
    async with Session() as s:
        row = await s.get(SavedMessage, pk)
    if not row or row.owner_id != request["uid"] or not row.file_id:
        return web.Response(status=404)
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{row.id}{EXT.get(row.content_type, '.bin')}"
    if not path.exists():
        try:
            await request.app["bot"].download(row.file_id, destination=path)
        except Exception:
            log.warning("не удалось скачать файл сообщения %s (возможно, больше 20 МБ)", pk)
            return web.Response(status=404)
    return web.FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})


# ───────────── статика ─────────────

async def index(_request: web.Request):
    return web.FileResponse(WEBAPP_DIR / "index.html", headers={"Cache-Control": "no-cache"})


async def health(_request: web.Request):
    return web.Response(text="ok")


async def start_web(bot: Bot) -> web.AppRunner:
    app = web.Application(middlewares=[auth_mw])
    app["bot"] = bot
    app.router.add_get("/", index)
    app.router.add_get("/healthz", health)
    app.router.add_get("/api/me", api_me)
    app.router.add_get("/api/chats", api_chats)
    app.router.add_get("/api/messages", api_messages)
    app.router.add_get("/api/history", api_history)
    app.router.add_get("/api/file", api_file)
    app.router.add_static("/static", WEBAPP_DIR, show_index=False)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    log.info("мини-апп слушает порт %s", PORT)
    return runner
