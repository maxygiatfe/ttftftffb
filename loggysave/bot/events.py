"""Лента по времени записи события, независимо от даты отправки сообщения."""
from datetime import datetime
from hashlib import sha256

from sqlalchemy import and_, literal, select, tuple_, union_all
from sqlalchemy.orm import aliased

from .db import BusinessChat as Chat, MessageVersion as Version, SavedMessage as Msg


def parse_cursor(value):
    if not value:
        return None
    date, kind, key = value.split("|")
    dt = datetime.fromisoformat(date)
    if dt.tzinfo or kind not in ("0", "1") or not 0 < int(key) < 2**63:
        raise ValueError
    return dt, int(kind), int(key)


async def event_page(session, uid, mode="all", before=None, limit=30, stamp=None):
    # Ключ включает вид события, поскольку две таблицы имеют независимые ID.
    edits = (select(Version.created_at.label("ts"), literal(0).label("kind"),
                    Version.id.label("eid"), Msg.id.label("mid"))
             .join_from(Version, Msg, Msg.id == Version.message_pk).where(Msg.owner_id == uid))
    deleted = (select(Msg.deleted_at.label("ts"), literal(1).label("kind"),
                      Msg.id.label("eid"), Msg.id.label("mid"))
               .where(Msg.owner_id == uid, Msg.deleted_at.is_not(None)))
    events = {"edited": edits, "deleted": deleted, "all": union_all(edits, deleted)}[mode].subquery()
    c = events.c
    query = select(events)
    if before:
        query = query.where(tuple_(c.ts, c.kind, c.eid) < before)
    query = query.order_by(c.ts.desc(), c.kind.desc(), c.eid.desc()).limit(limit + 1)
    rows = (await session.execute(query)).all()

    def key(r):
        return f"{r.ts.isoformat()}|{r.kind}|{r.eid}"

    fingerprint = sha256(",".join(key(r) for r in rows).encode()).hexdigest()
    if before is None and stamp == fingerprint:
        return {"same": True}
    result = {"items": [], "stamp": fingerprint,
              "next": key(rows[limit - 1]) if len(rows) > limit else None}
    if not rows:
        return result

    # Для правки «после» — сохранённый текст следующей версии или текущий текст.
    following = aliased(Version)
    candidate = aliased(Version)
    next_id = (select(candidate.id)
               .where(candidate.message_pk == Version.message_pk, candidate.id > Version.id)
               .order_by(candidate.id).limit(1).correlate(Version).scalar_subquery())
    # Не сдвигать окно, если между запросами пришли более свежие события.
    head = rows[0]
    page = query.where(tuple_(c.ts, c.kind, c.eid) <= (head.ts, head.kind, head.eid)).subquery()
    q = (select(page, Msg.chat_id, Msg.content_type, Msg.text, Msg.is_outgoing,
                Chat.name, Chat.username, Version.text.label("previous"),
                following.id.label("next_id"), following.text.label("after_text"))
         .select_from(page).join(Msg, and_(Msg.id == page.c.mid, Msg.owner_id == uid))
         .outerjoin(Chat, and_(Chat.owner_id == uid, Chat.chat_id == Msg.chat_id))
         .outerjoin(Version, and_(page.c.kind == 0, Version.id == page.c.eid, Version.message_pk == Msg.id))
         .outerjoin(following, following.id == next_id)
         .order_by(page.c.ts.desc(), page.c.kind.desc(), page.c.eid.desc()).limit(limit))
    for r in (await session.execute(q)).all():
        result["items"].append({
            "key": key(r), "id": r.mid, "chat_id": r.chat_id,
            "chat_name": r.name or ("@" + r.username if r.username else "Без имени"),
            "kind": "deleted" if r.kind else "edited", "date": r.ts.isoformat() + "Z",
            "type": r.content_type, "out": r.is_outgoing,
            "previous": (r.previous or "")[:500],
            "text": ((r.after_text if r.next_id is not None else r.text) or "")[:500],
        })
    return result
