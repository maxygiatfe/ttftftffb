"""Локальный просмотр мини-аппа с вымышленными данными, без токена и базы.

Запуск: python loggysave/tests/preview_webapp.py
Открыть: http://127.0.0.1:8091
Не используется production-сервером.
"""
import json
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import mimetypes

ROOT = Path(__file__).resolve().parents[1] / "webapp"
NOW = datetime.now(timezone.utc)


def date(minutes=0):
    return (NOW - timedelta(minutes=minutes)).isoformat()


CHATS = [
    {"id": 1, "name": "Анна Волкова", "username": "anna_example", "deleted": 2,
     "last": {"type": "text", "text": "Давай завтра в 10? Я забронирую столик", "date": date(4), "out": False, "deleted": False}},
    {"id": 2, "name": "Дизайн / Максим", "username": None, "deleted": 0,
     "last": {"type": "document", "text": "Финальная версия макета", "date": date(27), "out": True, "deleted": False}},
    {"id": 3, "name": "Алексей", "username": None, "deleted": 1,
     "last": {"type": "text", "text": "Код от двери — 2458", "date": date(80), "out": False, "deleted": True}},
    {"id": 4, "name": "Мария Соколова", "username": None, "deleted": 0,
     "last": {"type": "voice", "text": "", "date": date(180), "out": False, "deleted": False}},
    {"id": 5, "name": "Никита · Работа", "username": None, "deleted": 0,
     "last": {"type": "text", "text": "Спасибо, всё получил!", "date": date(1440), "out": True, "deleted": False}},
]
MESSAGES = [
    {"id": i, "text": text, "out": out, "deleted": deleted, "edited": edited,
     "star": i == 3, "versions": int(edited), "media": False, "type": "text", "date": date(15 - i)}
    for i, (text, out, deleted, edited) in enumerate([
        ("Привет! Как насчёт встретиться на выходных?", False, False, False),
        ("Отличная идея. Давай выберем место поближе к центру", True, False, False),
        ("Я знаю хорошую кофейню на Покровке. Отправлю адрес чуть позже", False, False, True),
        ("Покровка, 17. Вход со двора", False, True, False),
        ("Сохранил, спасибо. Буду вовремя", True, False, False),
        ("Давай завтра в 10? Я забронирую столик", False, False, False),
    ], 1)
]
ME = {"id": 42, "name": "Александр", "username": "alex_example", "premium": True,
      "connected": True, "forever": False, "until": (NOW + timedelta(days=25)).isoformat(),
      "bot": "foxysaveapp", "trial": {"available": False, "days": 3}, "ai_enabled": True,
      "settings": {"notify_deleted": True, "notify_edited": True, "autoreply_on": False, "autoreply_text": True, "ai_on": False},
      "stats": {"saved": 2847, "deleted": 124, "edits": 38, "bookmarks": 12},
      "referral": {"link": "https://t.me/foxysaveapp?start=ref_42", "bonus_per_invite": 7, "invited": 3, "paid": 1, "bonus_days": 7},
      "retention_days": 90, "links": {}}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlparse(self.path).path
        query = parse_qs(urlparse(self.path).query)
        if path.startswith("/api/"):
            if path == "/api/me":
                data = ME
            elif path == "/api/referrals":
                data = {**ME["referral"], "items": [{"date": date(1400), "days": 7}],
                        "legacy": 0, "next": None}
            elif path == "/api/activity":
                data = {"tz": "UTC", "days": [
                    {"date": (NOW - timedelta(days=i)).date().isoformat(),
                     "incoming": 20 + i * 7 % 46, "outgoing": 10 + i * 11 % 35}
                    for i in range(29, -1, -1)
                ]}
            elif path == "/api/plans":
                data = {"discount": 0, "plans": [
                    {"code": code, "title": title, "days": days, "base": price, "stars": price}
                    for code, title, days, price in [
                        ("week", "Неделя", 7, 50), ("month", "Месяц", 30, 200),
                        ("year", "Год", 365, 450), ("forever", "Навсегда", None, 1000)
                    ]
                ]}
            elif path == "/api/chats":
                data = {"same": True, "stamp": "preview"} if query.get("stamp") == ["preview"] else {
                    "chats": CHATS, "stamp": "preview",
                }
            elif path == "/api/events":
                mode = query.get("mode", ["all"])[0]
                items = [{**m, "key": str(m["id"]), "kind": "deleted" if m["deleted"] else "edited",
                          "previous": "Я знаю хорошую кофейню" if m["edited"] else "",
                          "chat_id": 1, "chat_name": CHATS[0]["name"]}
                         for m in reversed(MESSAGES) if m["edited"] or m["deleted"]]
                data = {"same": True} if query.get("stamp") == ["preview"] else {
                    "items": [m for m in items if mode in ("all", m["kind"])],
                    "stamp": "preview", "next": None,
                }
            elif path == "/api/messages":
                mode = query.get("mode", ["all"])[0]
                data = {"messages": [m for m in MESSAGES if mode == "all" or m.get(mode)],
                        "more": False, "stamp": "preview"}
            elif path == "/api/important":
                data = {"items": [{**MESSAGES[2], "chat_id": 1, "chat_name": "Анна Волкова"}]}
            elif path == "/api/history":
                data = {"items": ["Я знаю хорошую кофейню", MESSAGES[2]["text"]]}
            elif path == "/api/search":
                needle = query.get("q", [""])[0].lower()
                before = int(query.get("before", [len(MESSAGES) + 1])[0])
                chat_id = int(query.get("chat_id", [1])[0])
                # Маленькие порции для проверки перехода к старым сообщениям на демо-данных.
                rows = [m for m in reversed(MESSAGES) if chat_id == 1 and m["id"] < before]
                next_before = rows[2]["id"] if len(rows) > 3 else None
                data = {"results": [{**m, "chat_id": 1, "chat_name": "Анна Волкова", "snippet": m["text"],
                                     "hl": m["text"].lower().find(needle), "hl_len": len(needle)}
                                    for m in rows[:3] if needle in m["text"].lower()],
                        "partial": next_before is not None, "next_before": next_before}
            else:
                self.send_error(404)
                return
            self.respond(json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")
            return
        file = ROOT / ("index.html" if path == "/" else path.removeprefix("/static/"))
        if not file.resolve().is_relative_to(ROOT) or not file.is_file():
            self.send_error(404)
            return
        self.respond(file.read_bytes(), mimetypes.guess_type(file)[0] or "application/octet-stream")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        if self.path == "/api/settings":
            ME["settings"].update(body)
            self.respond(json.dumps(ME).encode(), "application/json")
        elif self.path == "/api/bookmark":
            message = next(m for m in MESSAGES if m["id"] == body["id"])
            message["star"] = not message["star"]
            self.respond(json.dumps({"star": message["star"]}).encode(), "application/json")
        else:
            self.send_error(404)

    def respond(self, body, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print("Preview only: http://127.0.0.1:8091", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8091), Handler).serve_forever()
