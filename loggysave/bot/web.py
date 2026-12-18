"""Веб-сервер мини-аппа «Мои чаты»: статика + JSON API с проверкой подписи Telegram."""
import asyncio
import hashlib
import hmac
import json
import logging
import time
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from collections import deque
from collections import OrderedDict
from io import BytesIO
from urllib.parse import parse_qsl

from aiogram import Bot
from aiogram.types import LabeledPrice
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiohttp import web
from aiohttp.web_response import ContentCoding
from sqlalchemy import func, select, update

from . import rollypay
from .advent import advent_state, open_today
from .config import (AI_ENABLED, BOT_TOKEN, BOT_USERNAME, MEDIA_CACHE as CACHE, PORT, PRIVACY_URL, REF_BONUS_DAYS,
                     RETENTION_DAYS_FREE, RETENTION_DAYS_PREMIUM, ROLLYPAY_SIGNING_SECRET, SUPPORT_URL, TERMS_URL,
                     TRIAL_DAYS, WEBAPP_DIR)
from .db import Bookmark, BusinessChat, MessageVersion, SavedMessage, Session, User
from .db import Payment, PLANS
from .pricing import stars_price
from .shop import active_promo, expire_stale_promo_payments
from .events import event_page, parse_cursor
from .shop import can_trial, process_rollypay_event, ref_link, ref_stats, referral_history, start_trial
from .stats import activity_days, owner_stats
from .config import TZ

log = logging.getLogger(__name__)
BOT_KEY = web.AppKey("bot", Bot)
EXT = {"photo": ".jpg", "video": ".mp4", "voice": ".ogg", "audio": ".mp3",
       "video_note": ".mp4", "animation": ".mp4", "sticker": ".webp", "document": ".bin"}


# ───────────── авторизация ─────────────

def validate_init_data(init_data: str, max_age: int = 86400 * 2) -> dict | None:
    """Проверка подписи initData по документации Telegram Mini Apps."""
    try:
        raw_pairs = parse_qsl(init_data, keep_blank_values=True)
        pairs = dict(raw_pairs)
        if len(pairs) != len(raw_pairs):
            return None
        got = pairs.pop("hash", None)
        if not got:
            return None
        check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, got):
            return None
        age = time.time() - int(pairs.get("auth_date", "0"))
        if age < -30 or age > max_age:
            return None
        user = json.loads(pairs["user"])
        if not isinstance(user, dict) or type(user.get("id")) is not int or user["id"] <= 0:
            return None
        return user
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
        async with Session() as s:
            owner = await s.get(User, user["id"])
            if owner is not None and owner.banned:
                return web.json_response({"error": "banned"}, status=403)
            request["owner"] = owner
    response = await handler(request)
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        if (type(response) is web.Response and isinstance(response.body, bytes) and len(response.body) > 1024
                and "gzip" in request.headers.get("Accept-Encoding", "")):
            response.enable_compression(ContentCoding.gzip)  # списки чатов и сообщений в JSON сжимаются в разы
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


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


def premium_owner(request: web.Request) -> bool:
    owner = request["owner"]
    return owner is not None and owner.is_premium


def locked() -> web.Response:
    return web.json_response({"error": "premium"}, status=403)


# ───────────── API ─────────────

async def read_json(request: web.Request) -> dict:
    try:
        data = await request.json()
    except Exception:
        raise web.HTTPBadRequest(text="bad json")
    if not isinstance(data, dict):
        raise web.HTTPBadRequest(text="bad json")
    return data


async def me_payload(s, u: User | None, uid: int) -> dict:
    premium = bool(u and u.is_premium)
    data = {
        "id": uid,
        "premium": premium,
        "label": u.premium_label if u else "Premium не активен",
        "until": iso(u.premium_until) if u and u.premium_until else None,
        "forever": bool(u and u.premium_forever),
        "connected": bool(u and u.connected),
        "bot": BOT_USERNAME,
        "name": (u.first_name if u else "") or "",
        "username": u.username if u else None,
        "trial": {"available": can_trial(u), "days": TRIAL_DAYS},
        "settings": {
            "notify_deleted": bool(u and u.notify_deleted),
            "notify_edited": bool(u and u.notify_edited),
            "autoreply_on": bool(u and u.autoreply_on),
            "autoreply_text": bool(u and u.autoreply_text),
            "ai_on": bool(u and u.ai_on),
        },
        "ai_enabled": AI_ENABLED,
        "retention_days": (RETENTION_DAYS_PREMIUM if premium else RETENTION_DAYS_FREE),
        "links": {"privacy": PRIVACY_URL, "terms": TERMS_URL, "support": SUPPORT_URL},
        "referral": {"link": ref_link(uid), "bonus_per_invite": REF_BONUS_DAYS, **await ref_stats(s, uid)},
    }
    if premium:
        data["stats"] = await owner_stats(s, uid)
    return data


async def api_me(request: web.Request):
    uid = request["uid"]
    async with Session() as s:
        return web.json_response(await me_payload(s, request["owner"], uid))


async def api_referrals(request: web.Request):
    uid = request["uid"]
    offset = qint(request.query, "offset")
    if not 0 <= offset < 2**31:
        raise web.HTTPBadRequest(text="bad offset")
    async with Session() as s:
        history = await referral_history(s, uid, offset)
        summary = await ref_stats(s, uid)
    return web.json_response({"link": ref_link(uid), "bonus_per_invite": REF_BONUS_DAYS,
                              **summary, **history})


async def api_activity(request: web.Request):
    if not premium_owner(request):
        return locked()
    name = request.query.get("tz", "")
    try:
        tz = ZoneInfo(name) if name and len(name) <= 64 else TZ
    except (ValueError, ZoneInfoNotFoundError):
        tz = TZ
    async with Session() as s:
        days = await activity_days(s, request["uid"], tz)
    return web.json_response({"days": days, "tz": str(tz)})


async def api_plans(request: web.Request):
    uid = request["uid"]
    async with Session() as s:
        promo = await active_promo(s, uid)
    pct = promo.percent if promo else 0
    return web.json_response({
        "discount": pct,
        "plans": [{"code": code, "title": title, "days": days, "base": base,
                   "stars": stars_price(code, pct)}
                  for code, (title, days, base) in PLANS.items()],
    })


async def api_invoice(request: web.Request):
    uid = request["uid"]
    body = await read_json(request)
    plan = body.get("plan")
    if not isinstance(plan, str) or plan not in PLANS:
        raise web.HTTPBadRequest(text="bad plan")
    async with Session() as s:
        owner = await s.get(User, uid)
        if not owner or owner.banned or owner.premium_forever:
            return web.json_response({"error": "unavailable"}, status=409)
        promo = await active_promo(s, uid)
        amount = stars_price(plan, promo.percent if promo else 0)
        if body.get("stars") != amount:
            return web.json_response({"error": "price_changed"}, status=409)
        payment = Payment(user_id=uid, plan=plan, method="stars", amount=amount,
                          currency="XTR", promo_code=promo.code if promo else None)
        s.add(payment)
        await s.flush()
        pid = payment.id
        if promo:
            await expire_stale_promo_payments(s, uid, pid)
        await s.commit()
    title, days, _ = PLANS[plan]
    try:
        url = await request.app[BOT_KEY].create_invoice_link(
            title=f"Foxy Premium · {title}",
            description=f"Доступ на {days} дн. Без автопродления." if days else "Бессрочный доступ к Premium.",
            payload=f"pay:{pid}", provider_token="", currency="XTR",
            prices=[LabeledPrice(label=f"Premium · {title}", amount=amount)], request_timeout=12)
    except Exception:
        log.warning("Не удалось создать счёт Stars для заказа %s", pid)
        async with Session() as s:
            await s.execute(update(Payment).where(Payment.id == pid, Payment.status == "pending")
                            .values(status="expired"))
            await s.commit()
        return web.json_response({"error": "invoice_failed"}, status=502)
    return web.json_response({"id": pid, "url": url})


async def api_invoice_status(request: web.Request):
    pid = qint(request.query, "id")
    if not 0 < pid < 2**63:
        raise web.HTTPBadRequest(text="bad id")
    async with Session() as s:
        status = await s.scalar(select(Payment.status).where(
            Payment.id == pid, Payment.user_id == request["uid"], Payment.method == "stars"))
    if not status:
        raise web.HTTPNotFound()
    return web.json_response({"status": status})


async def api_trial(request: web.Request):
    uid = request["uid"]
    async with Session() as s:
        u = await start_trial(s, uid)
        if u is None:
            return web.json_response({"error": "unavailable"}, status=409)
        await s.commit()
        return web.json_response(await me_payload(s, u, uid))


async def api_advent(request: web.Request):
    async with Session() as s:
        return web.json_response(await advent_state(s, request["uid"]))


async def api_advent_open(request: web.Request):
    uid = request["uid"]
    async with Session() as s:
        res = await open_today(s, uid)
    code = {"ok": 200, "already": 409, "closed": 409, "unavailable": 403}[res["status"]]
    return web.json_response(res if code == 200 else {"error": res["status"]}, status=code)


async def api_settings(request: web.Request):
    """Переключатели уведомлений из профиля мини-аппа."""
    body = await read_json(request)
    if any(key in body for key in ("autoreply_on", "ai_on", "autoreply_text", "ai_prompt")):
        raise web.HTTPBadRequest(text="autoreply removed")
    uid = request["uid"]
    async with Session() as s:
        u = await s.get(User, uid)
        if u is not None and u.banned:
            return web.json_response({"error": "banned"}, status=403)
        if u is None or not u.is_premium:
            return locked()
        for key in ("notify_deleted", "notify_edited"):
            if key in body:
                if type(body[key]) is not bool:
                    raise web.HTTPBadRequest(text=f"bad {key}")
                setattr(u, key, body[key])
        await s.commit()
        return web.json_response(await me_payload(s, u, uid))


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
    if not premium_owner(request):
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
        if not chats:
            return web.json_response({"chats": [], "stamp": stamp})
        chat_ids = [c.chat_id for c in chats]
        last_id = (select(SavedMessage.id)
                   .where(SavedMessage.owner_id == uid, SavedMessage.chat_id == BusinessChat.chat_id)
                   .order_by(SavedMessage.id.desc()).limit(1).correlate(BusinessChat).scalar_subquery())
        last_ids = select(last_id).where(BusinessChat.owner_id == uid, BusinessChat.chat_id.in_(chat_ids))
        lasts = {m.chat_id: m for m in (await s.execute(select(
            SavedMessage.chat_id, SavedMessage.content_type, SavedMessage.text, SavedMessage.is_outgoing,
            SavedMessage.date, SavedMessage.deleted_at,
        ).where(SavedMessage.id.in_(last_ids)))).all()}
        dels = dict((await s.execute(
            select(SavedMessage.chat_id, func.count()).where(
                SavedMessage.owner_id == uid, SavedMessage.chat_id.in_(chat_ids), SavedMessage.deleted_at.is_not(None)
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


PAGE = 50


async def api_messages(request: web.Request):
    if not premium_owner(request):
        return locked()
    uid = request["uid"]
    q = request.query
    chat_id = qint(q, "chat_id")
    limit = qint(q, "limit", PAGE, 1, 100)
    before = qint(q, "before", 0, 0) or None
    around = qint(q, "around", 0, 0) or None  # окно вокруг найденного сообщения (переход из поиска)
    base = (SavedMessage.owner_id == uid, SavedMessage.chat_id == chat_id)
    mode = q.get("mode", "all")
    filters = {"deleted": SavedMessage.deleted_at.is_not(None),
               "edited": SavedMessage.edited_at.is_not(None),
               "media": SavedMessage.file_id.is_not(None)}
    if mode != "all":
        if mode not in filters or around:
            return web.json_response({"error": "invalid_filter"}, status=400)
        base += (filters[mode],)
    async with Session() as s:
        stamp = None
        if before is None and around is None:  # отпечаток нужен только для свежей порции
            stamp = mode + ":" + await owner_stamp(s, uid, chat_id)
            if q.get("stamp") == stamp:
                return web.json_response({"same": True, "stamp": stamp})
        if around:
            older = (await s.execute(select(SavedMessage).where(*base, SavedMessage.id <= around)
                                     .order_by(SavedMessage.id.desc()).limit(30))).scalars().all()
            newer = (await s.execute(select(SavedMessage).where(*base, SavedMessage.id > around)
                                     .order_by(SavedMessage.id).limit(30))).scalars().all()
            more = len(older) == 30
            rows = list(reversed(older)) + list(newer)
        else:
            stmt = select(SavedMessage).where(*base)
            if before:
                stmt = stmt.where(SavedMessage.id < before)
            rows = (await s.execute(stmt.order_by(SavedMessage.id.desc()).limit(limit + 1))).scalars().all()
            more = len(rows) > limit
            rows = list(reversed(rows[:limit]))
        ids = [r.id for r in rows]
        counts, starred = {}, set()
        if ids:
            counts = dict((await s.execute(
                select(MessageVersion.message_pk, func.count())
                .where(MessageVersion.message_pk.in_(ids)).group_by(MessageVersion.message_pk))).all())
            starred = set((await s.execute(
                select(Bookmark.message_pk).where(Bookmark.owner_id == uid, Bookmark.message_pk.in_(ids)))).scalars().all())
    return web.json_response({
        "more": more,
        "stamp": stamp,
        "messages": [{
            "id": r.id, "out": r.is_outgoing, "type": r.content_type, "text": r.text,
            "media": bool(r.file_id), "url": file_url(r.id, uid) if r.file_id else None,
            "date": iso(r.date), "edited": r.edited_at is not None,
            "deleted_at": iso(r.deleted_at), "edited_at": iso(r.edited_at),
            "deleted": r.deleted_at is not None, "versions": counts.get(r.id, 0), "star": r.id in starred,
        } for r in rows],
    })


# ───────────── поиск ─────────────

SEARCH_LIMIT = 40      # сколько результатов отдаём
SEARCH_SCAN = 1000     # тексты зашифрованы: ограничиваем объём расшифровки за один запрос
SEARCH_BATCH = 200


def make_snippet(text: str, pos: int, n: int) -> tuple[str, int]:
    """Кусок текста вокруг найденного слова и позиция совпадения внутри куска."""
    text = text.replace("\n", " ")
    start = max(0, pos - 40)
    end = min(len(text), pos + n + 90)
    cut = ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")
    return cut, pos - start + (1 if start else 0)


async def api_search(request: web.Request):
    if not premium_owner(request):
        return locked()
    uid = request["uid"]
    q = request.query
    needle = q.get("q", "").strip()[:100].lower()
    cid = qint(q, "chat_id") if "chat_id" in q else None
    before = qint(q, "before", 0, 0, 2**63 - 1) or None
    if len(needle) < 2:
        return web.json_response({"results": [], "partial": False, "next_before": None})
    results, scanned, next_before = [], 0, None
    cols = (SavedMessage.id, SavedMessage.chat_id, SavedMessage.text, SavedMessage.content_type, SavedMessage.date,
            SavedMessage.is_outgoing, SavedMessage.deleted_at, SavedMessage.edited_at)
    base = select(*cols).where(SavedMessage.owner_id == uid, SavedMessage.text.is_not(None))
    if cid is not None:
        base = base.where(SavedMessage.chat_id == cid)
    async with Session() as s:
        while len(results) < SEARCH_LIMIT and scanned < SEARCH_SCAN:
            batch = min(SEARCH_BATCH, SEARCH_SCAN - scanned)
            stmt = base.where(SavedMessage.id < before) if before is not None else base
            rows = (await s.execute(stmt.order_by(SavedMessage.id.desc()).limit(batch + 1))).all()
            consumed = 0
            for r in rows[:batch]:
                consumed += 1
                scanned += 1
                before = r.id
                t = r.text or ""
                pos = t.lower().find(needle)
                if pos < 0:
                    continue
                snippet, hl = make_snippet(t, pos, len(needle))
                results.append({
                    "id": r.id, "chat_id": r.chat_id,
                    "type": r.content_type, "snippet": snippet, "hl": hl, "hl_len": len(needle),
                    "date": iso(r.date), "out": r.is_outgoing, "deleted": r.deleted_at is not None,
                    "edited": r.edited_at is not None,
                })
                if len(results) >= SEARCH_LIMIT:
                    break
            next_before = before if consumed < len(rows) else None
            if next_before is None:
                break
        if results:
            chat_ids = {r["chat_id"] for r in results}
            names = {chat_id: name or (f"@{username}" if username else "Без имени")
                     for chat_id, name, username in (await s.execute(
                         select(BusinessChat.chat_id, BusinessChat.name, BusinessChat.username)
                         .where(BusinessChat.owner_id == uid, BusinessChat.chat_id.in_(chat_ids)))).all()}
            for result in results:
                result["chat_name"] = names.get(result["chat_id"], "Без имени")
    return web.json_response({"results": results, "partial": next_before is not None, "next_before": next_before})


# ───────────── «Мои важные» ─────────────

MAX_BOOKMARKS = 500


async def api_events(request: web.Request):
    if not premium_owner(request):
        return locked()
    mode = request.query.get("mode", "all")
    if mode not in ("all", "edited", "deleted"):
        raise web.HTTPBadRequest(text="bad mode")
    try:
        before = parse_cursor(request.query.get("before"))
    except (ValueError, OverflowError):
        raise web.HTTPBadRequest(text="bad cursor")
    async with Session() as session:
        data = await event_page(session, request["uid"], mode, before,
                                stamp=request.query.get("stamp"))
    return web.json_response(data, headers={"Cache-Control": "no-store"})


async def api_important(request: web.Request):
    if not premium_owner(request):
        return locked()
    uid = request["uid"]
    async with Session() as s:
        rows = (await s.execute(
            select(Bookmark.id, SavedMessage).join(SavedMessage, SavedMessage.id == Bookmark.message_pk)
            .where(Bookmark.owner_id == uid).order_by(Bookmark.id.desc()).limit(200))).all()
        chats = {c.chat_id: (c.name, c.username) for c in (await s.execute(
            select(BusinessChat).where(BusinessChat.owner_id == uid))).scalars().all()}
    items = []
    for bid, m in rows:
        name, username = chats.get(m.chat_id, ("", None))
        items.append({
            "bid": bid, "id": m.id, "chat_id": m.chat_id, "chat_name": name or (f"@{username}" if username else m.sender_name or "Без имени"),
            "type": m.content_type, "text": (m.text or "")[:300], "date": iso(m.date), "out": m.is_outgoing,
            "deleted": m.deleted_at is not None,
        })
    return web.json_response({"items": items})


async def api_bookmark(request: web.Request):
    """Добавляет сообщение в «Мои важные» или убирает, если оно там уже есть."""
    if not premium_owner(request):
        return locked()
    uid = request["uid"]
    body = await read_json(request)
    try:
        pk = int(body.get("id"))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="bad id")
    async with Session() as s:
        await s.execute(select(User.id).where(User.id == uid).with_for_update())
        row = await s.get(SavedMessage, pk)
        if not row or row.owner_id != uid:
            return web.json_response({"error": "not_found"}, status=404)
        existing = (await s.execute(select(Bookmark).where(Bookmark.owner_id == uid, Bookmark.message_pk == pk))).scalars().first()
        if existing:
            await s.delete(existing)
            star = False
        else:
            if (await s.scalar(select(func.count()).select_from(Bookmark).where(Bookmark.owner_id == uid)) or 0) >= MAX_BOOKMARKS:
                return web.json_response({"error": "limit"}, status=409)
            s.add(Bookmark(owner_id=uid, message_pk=pk))
            star = True
        await s.commit()
    return web.json_response({"star": star})


async def api_history(request: web.Request):
    if not premium_owner(request):
        return locked()
    pk = qint(request.query, "id")
    async with Session() as s:
        row = await s.get(SavedMessage, pk)
        if not row or row.owner_id != request["uid"]:
            return web.json_response({"error": "not_found"}, status=404)
        vers = (await s.execute(
            select(MessageVersion).where(MessageVersion.message_pk == pk).order_by(MessageVersion.id))).scalars().all()
    return web.json_response({"items": [v.text for v in vers] + [row.text],
                              "dates": [iso(row.date)] + [iso(v.created_at) for v in vers]})


_download_locks = [asyncio.Lock() for _ in range(128)]

# Только в памяти: фотографии профиля не попадают в публичную статику.
_avatars = OrderedDict()
_avatar_slots = asyncio.Semaphore(4)
_avatar_locks = [asyncio.Lock() for _ in range(64)]


async def api_avatar(request: web.Request):
    uid = request["uid"]
    cid = qint(request.query, "chat_id", uid)
    owner = request["owner"]
    if owner is None:
        return web.Response(status=403)
    if cid != uid:
        if not owner.is_premium:
            return locked()
        async with Session() as s:
            if await s.scalar(select(BusinessChat.chat_id).where(
                BusinessChat.owner_id == uid, BusinessChat.chat_id == cid,
            )) is None:
                return web.Response(status=404)
    key = (uid, cid)
    async with _avatar_locks[cid % len(_avatar_locks)]:
        cached = _avatars.get(key)
        if cached and time.monotonic() < cached[0]:
            _avatars.move_to_end(key)
            _, image, transient = cached
        else:
            image, transient, ttl = None, False, 600
            try:
                async with _avatar_slots:
                    async with asyncio.timeout(15):
                        bot = request.app[BOT_KEY]
                        file_id = None
                        if cid > 0:
                            try:
                                photos = await bot.get_user_profile_photos(cid, limit=1)
                                file_id = photos.photos[0][0].file_id if photos.photos else None
                            except (TelegramBadRequest, TelegramForbiddenError):
                                file_id = None
                        if not file_id:  # фото скрыто настройками приватности или это группа/канал
                            try:
                                chat = await bot.get_chat(cid)
                                file_id = chat.photo.small_file_id if chat.photo else None
                            except (TelegramBadRequest, TelegramForbiddenError):
                                file_id = None
                        if file_id:
                            buffer = BytesIO()
                            await bot.download(file_id, destination=buffer)
                            if buffer.tell() <= 256 * 1024:
                                image = buffer.getvalue()
                ttl = 1800 if image else 900
            except TelegramRetryAfter as e:
                transient, ttl = True, min(max(int(e.retry_after), 5), 60)
            except Exception:  # сеть, таймаут, сбой Telegram: не запоминаем надолго, чтобы повторить
                log.debug("Фото профиля временно недоступно для чата %s", cid)
                transient, ttl = True, 15
            _avatars[key] = (time.monotonic() + ttl, image, transient)
            _avatars.move_to_end(key)
            while len(_avatars) > 512:
                _avatars.popitem(last=False)
    if not image:
        return web.Response(status=503 if transient else 404, headers={"Retry-After": "10"} if transient else None)
    return web.Response(body=image, content_type="image/jpeg", headers={"Cache-Control": "private, max-age=900"})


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
    async with Session() as s:
        owner = await s.get(User, row.owner_id)
        if owner is None or owner.banned or not owner.is_premium:
            return web.Response(status=403)
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{row.id}{EXT.get(row.content_type, '.bin')}"
    async with _download_locks[pk % len(_download_locks)]:
        if not path.exists():
            if not rate_ok(-row.owner_id):  # лимит на скачивание из Telegram; файлы из кэша отдаём без ограничений
                return web.Response(status=429)
            tmp = path.with_name(f"{row.id}-{uuid.uuid4().hex}.part")
            try:
                await request.app[BOT_KEY].download(row.file_id, destination=tmp)
                tmp.replace(path)
            except Exception:
                log.warning("не удалось скачать файл сообщения %s (возможно, больше 20 МБ)", pk)
                return web.Response(status=404)
            finally:
                tmp.unlink(missing_ok=True)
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


async def rollypay_webhook(request: web.Request):
    """Колбэки RollyPay. Подпись проверяется до любой обработки; на ошибки отвечаем 5xx, чтобы RollyPay повторил доставку."""
    body = await request.read()
    if not ROLLYPAY_SIGNING_SECRET:
        log.error("пришёл вебхук RollyPay, но ROLLYPAY_SIGNING_SECRET не задан")
        return web.Response(status=503, text="not configured")
    if not rollypay.verify_signature(body, request.headers.get("X-Timestamp", ""), request.headers.get("X-Signature", "")):
        log.warning("вебхук RollyPay с неверной подписью")
        return web.Response(status=403, text="Invalid signature")
    try:
        event = json.loads(body)
        if not isinstance(event, dict):
            raise ValueError
    except ValueError:
        return web.Response(status=400, text="bad json")
    try:
        note = await process_rollypay_event(request.app[BOT_KEY], event)
    except Exception:
        log.exception("ошибка обработки вебхука RollyPay")
        return web.Response(status=500, text="error")
    log.info("вебхук RollyPay %s: %s", event.get("event_type"), note)
    return web.Response(text="OK")


async def start_web(bot: Bot) -> web.AppRunner:
    app = web.Application(middlewares=[auth_mw])
    app[BOT_KEY] = bot
    app.router.add_get("/", index)
    app.router.add_get("/healthz", health)
    app.router.add_post("/webhooks/rollypay", rollypay_webhook)
    app.router.add_get("/api/me", api_me)
    app.router.add_get("/api/avatar", api_avatar)
    app.router.add_get("/api/referrals", api_referrals)
    app.router.add_get("/api/activity", api_activity)
    app.router.add_get("/api/plans", api_plans)
    app.router.add_post("/api/invoice", api_invoice)
    app.router.add_get("/api/invoice/status", api_invoice_status)
    app.router.add_post("/api/trial", api_trial)
    app.router.add_get("/api/advent", api_advent)
    app.router.add_post("/api/advent/open", api_advent_open)
    app.router.add_post("/api/settings", api_settings)
    app.router.add_get("/api/search", api_search)
    app.router.add_get("/api/events", api_events)
    app.router.add_get("/api/important", api_important)
    app.router.add_post("/api/bookmark", api_bookmark)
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
