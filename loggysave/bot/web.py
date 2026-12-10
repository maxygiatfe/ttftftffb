"""Веб-сервер мини-аппа «Мои чаты»: статика + JSON API с проверкой подписи Telegram."""
import hashlib
import hmac
import json
import logging
import time
from collections import deque
from urllib.parse import parse_qsl

from aiogram import Bot
from aiohttp import web
from sqlalchemy import func, select

from .config import BOT_TOKEN, BOT_USERNAME, MEDIA_CACHE as CACHE, PORT, WEBAPP_DIR
from .db import BusinessChat, MessageVersion, SavedMessage, Session, User

log = logging.getLogger(__name__)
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


RATE_LIMIT = 120   # запросов к API в минуту на пользователя (опрос мини-аппа делает ~8 в минуту)
_hits: dict[int, deque] = {}


def rate_ok(uid: int) -> bool:
    t = time.monotonic()
    q = _hits.setdefault(uid, deque())
    while q and t - q[0] > 60:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        return False
    q.append(t)
    if len(_hits) > 5000:  # не даём словарю расти бесконечно
        for k in [k for k, v in _hits.items() if not v or t - v[-1] > 60]:
            _hits.pop(k, None)
    return True


@web.middleware
async def auth_mw(request: web.Request, handler):
    if request.path.startswith("/api/"):
        # initData только в заголовке: в URL он попадал бы в логи и в историю браузера
        user = validate_init_data(request.headers.get("X-Init-Data", ""))
        if not user:
            return web.json_response({"error": "auth"}, status=401)
        request["uid"] = user["id"]
        if not rate_ok(user["id"]):
            return web.json_response({"error": "rate"}, status=429, headers={"Retry-After": "30"})
    return await handler(request)


def qint(q, name: str, default: int = 0, lo: int | None = None, hi: int | None = None) -> int:
    """Целое число из query-параметра: мусор даёт 400, а не 500."""
    try:
        v = int(q.get(name, default))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text=f"bad {name}")
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


# ───────────── подписанные ссылки на файлы ─────────────
# Картинки и видео грузятся тегами <img>/<video>, заголовок туда не добавить. Вместо initData в URL
# выдаём короткоживущую ссылку на один конкретный файл.

_FILE_SECRET = hashlib.sha256(b"loggysave-file-link:" + BOT_TOKEN.encode()).digest()


def _file_sig(pk: int, owner_id: int, exp: int) -> str:
    return hmac.new(_FILE_SECRET, f"{pk}:{owner_id}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def file_url(pk: int, owner_id: int) -> str:
    exp = (int(time.time()) // 3600 + 3) * 3600  # ссылка живёт 2-3 часа и не меняется в течение часа (кэш браузера)
    return f"/f/{pk}/{exp}/{_file_sig(pk, owner_id, exp)}"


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


async def owner_stamp(s, uid: int, chat_id: int | None = None) -> str:
    """Дешёвый «отпечаток» состояния: если не изменился, клиенту не нужно слать и перерисовывать данные."""
    where = [SavedMessage.owner_id == uid]
    if chat_id is not None:
        where.append(SavedMessage.chat_id == chat_id)
    row = (await s.execute(select(
        func.max(SavedMessage.id), func.count(SavedMessage.deleted_at), func.max(SavedMessage.edited_at), func.count(),
    ).where(*where))).one()
    return ":".join(str(x) for x in row)


async def api_chats(request: web.Request):
    if not await premium_owner(request):
        return locked()
    uid = request["uid"]
    async with Session() as s:
        stamp = await owner_stamp(s, uid)
        if request.query.get("stamp") == stamp:
            return web.json_response({"same": True, "stamp": stamp})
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
    return web.json_response({"chats": out, "stamp": stamp})


async def api_messages(request: web.Request):
    if not await premium_owner(request):
        return locked()
    uid = request["uid"]
    q = request.query
    chat_id = qint(q, "chat_id")
    limit = qint(q, "limit", 50, 1, 100)
    before = qint(q, "before", 0, 0) or None
    async with Session() as s:
        stamp = None
        if before is None:  # отпечаток нужен только для свежей порции, не для подгрузки старых
            stamp = await owner_stamp(s, uid, chat_id)
            if q.get("stamp") == stamp:
                return web.json_response({"same": True, "stamp": stamp})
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
        "stamp": stamp,
        "messages": [{
            "id": r.id, "out": r.is_outgoing, "type": r.content_type, "text": r.text,
            "media": bool(r.file_id), "url": file_url(r.id, uid) if r.file_id else None,
            "date": iso(r.date), "edited": r.edited_at is not None,
            "deleted": r.deleted_at is not None, "versions": counts.get(r.id, 0),
        } for r in rows],
    })


async def api_history(request: web.Request):
    if not await premium_owner(request):
        return locked()
    pk = qint(request.query, "id")
    async with Session() as s:
        row = await s.get(SavedMessage, pk)
        if not row or row.owner_id != request["uid"]:
            return web.json_response({"error": "not_found"}, status=404)
        vers = (await s.execute(
            select(MessageVersion).where(MessageVersion.message_pk == pk).order_by(MessageVersion.id))).scalars().all()
    return web.json_response({"items": [v.text for v in vers] + [row.text]})


async def serve_file(request: web.Request):
    """Файл по подписанной ссылке /f/<id сообщения>/<срок>/<подпись>."""
    try:
        pk, exp = int(request.match_info["pk"]), int(request.match_info["exp"])
    except ValueError:
        return web.Response(status=404)
    if exp < time.time():
        return web.Response(status=403)
    async with Session() as s:
        row = await s.get(SavedMessage, pk)
    if not row or not row.file_id:
        return web.Response(status=404)
    if not hmac.compare_digest(_file_sig(pk, row.owner_id, exp), request.match_info["sig"]):
        return web.Response(status=403)
    if not rate_ok(-row.owner_id):  # общий лимит на скачивание файлов владельца
        return web.Response(status=429)
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{row.id}{EXT.get(row.content_type, '.bin')}"
    if not path.exists():
        try:
            tmp = path.with_suffix(".part")
            await request.app["bot"].download(row.file_id, destination=tmp)
            tmp.replace(path)
        except Exception:
            log.warning("не удалось скачать файл сообщения %s (возможно, больше 20 МБ)", pk)
            return web.Response(status=404)
    return web.FileResponse(path, headers={
        "Cache-Control": "private, max-age=3600",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox",
    })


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
    app.router.add_get("/f/{pk}/{exp}/{sig}", serve_file)
    app.router.add_static("/static", WEBAPP_DIR, show_index=False)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    log.info("мини-апп слушает порт %s", PORT)
    return runner
