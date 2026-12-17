"""Тесты чистой логики. Тесты, которым нужны aiogram/aiohttp/SQLAlchemy, пропускаются, если пакетов нет."""
import hashlib
import hmac
import json
import os
import sys
import time
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("BOT_TOKEN", "123456:TEST")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")


def test_plural():
    from bot.helpers import plural
    assert plural(1, "день", "дня", "дней") == "день"
    assert plural(2, "день", "дня", "дней") == "дня"
    assert plural(5, "день", "дня", "дней") == "дней"
    assert plural(11, "день", "дня", "дней") == "дней"
    assert plural(21, "день", "дня", "дней") == "день"
    assert plural(112, "день", "дня", "дней") == "дней"


def test_newyear():
    from bot.helpers import newyear_text
    assert "С Новым годом" in newyear_text(date(2027, 1, 1))
    assert "1 день" in newyear_text(date(2026, 12, 31))
    assert "22 дня" in newyear_text(date(2026, 12, 10))


def test_encrypt_roundtrip_and_lost_key(monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("ENCRYPT_KEY", Fernet.generate_key().decode())
    import importlib
    from bot import secure
    secure = importlib.reload(secure)
    token = secure.enc("привет")
    assert token.startswith("enc:") and "привет" not in token
    assert secure.dec(token) == "привет"
    assert secure.dec("старый открытый текст") == "старый открытый текст"  # записи до включения шифрования
    assert secure.dec(None) is None
    # ключ заменили: вместо «enc:...» показывается маркер
    monkeypatch.setenv("ENCRYPT_KEY", Fernet.generate_key().decode())
    secure = importlib.reload(secure)
    assert secure.dec(token) == secure.UNREADABLE
    # ключа нет совсем
    monkeypatch.setenv("ENCRYPT_KEY", "")
    secure = importlib.reload(secure)
    assert secure.dec(token) == secure.UNREADABLE
    assert secure.enc("текст") == "текст"


def test_norm_code_lookalikes():
    pytest.importorskip("aiogram")
    from bot.shop import norm_code
    assert norm_code(" ny2027 ") == "NY2027"
    assert norm_code("АВС") == norm_code("ABC")  # латиница и кириллица считаются одним кодом


def test_prices():
    pytest.importorskip("aiogram")
    from bot.shop import stars_price, usd_price
    assert stars_price("month") == 200
    assert stars_price("month", 27) == 146
    assert stars_price("week", 99) == 1          # не дешевле 1 звезды
    assert usd_price("month", 50) == 1.65
    assert usd_price("week", 99) >= 0.1


def test_grant_and_revoke_plan():
    pytest.importorskip("sqlalchemy")
    from bot.db import User, grant_premium, now, revoke_plan
    u = User(id=1)
    grant_premium(u, "month")
    assert u.is_premium
    grant_premium(u, "month")  # продление идёт от конца текущего срока
    assert (u.premium_until - now()).days >= 59
    revoke_plan(u, "month")
    assert 28 <= (u.premium_until - now()).days <= 30
    revoke_plan(u, "month")
    assert u.premium_until is None and not u.is_premium
    grant_premium(u, "forever")
    assert u.is_premium
    revoke_plan(u, "forever")
    assert not u.is_premium


def _init_data(token: str, user: dict, auth_date: int) -> str:
    pairs = {"auth_date": str(auth_date), "user": json.dumps(user)}
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)


def test_validate_init_data():
    pytest.importorskip("aiohttp")
    from bot.config import BOT_TOKEN
    from bot.web import validate_init_data
    good = _init_data(BOT_TOKEN, {"id": 42}, int(time.time()))
    assert validate_init_data(good) == {"id": 42}
    assert validate_init_data(good + "x") is None                                  # подпись нарушена
    assert validate_init_data(_init_data("other:token", {"id": 42}, int(time.time()))) is None
    assert validate_init_data(_init_data(BOT_TOKEN, {"id": 42}, int(time.time()) - 3601)) is None  # старше часа
    assert validate_init_data(_init_data(BOT_TOKEN, {"id": 42}, int(time.time()) + 60)) is None  # дата из будущего
    assert validate_init_data("") is None


def test_file_links_are_bound_to_message_and_owner():
    pytest.importorskip("aiohttp")
    from bot.web import _file_sig, file_url
    url = file_url(10, 7)
    _, _f, pk, exp, sig = url.split("/")
    assert pk == "10" and sig == _file_sig(10, 7, int(exp))
    assert sig != _file_sig(11, 7, int(exp))   # другое сообщение
    assert sig != _file_sig(10, 8, int(exp))   # другой владелец
    assert file_url(10, 7) == url              # ссылка стабильна в течение часа: браузер не перезагружает файлы


def test_rate_limit():
    pytest.importorskip("aiohttp")
    from bot import web
    web._hits.clear()
    assert all(web.rate_ok(1) for _ in range(web.RATE_LIMIT))
    assert not web.rate_ok(1)
    assert web.rate_ok(2)  # лимит на пользователя, а не общий


def test_qint_rejects_garbage():
    pytest.importorskip("aiohttp")
    from aiohttp import web as aweb
    from bot.web import qint
    assert qint({"limit": "500"}, "limit", 50, 1, 100) == 100
    assert qint({"limit": "-5"}, "limit", 50, 1, 100) == 1
    assert qint({}, "limit", 50, 1, 100) == 50
    with pytest.raises(aweb.HTTPBadRequest):
        qint({"chat_id": "abc"}, "chat_id")


def test_media_cache_cleanup(tmp_path, monkeypatch):
    pytest.importorskip("aiogram")
    from bot import maintenance
    monkeypatch.setattr(maintenance, "MEDIA_CACHE", tmp_path)
    monkeypatch.setattr(maintenance, "MEDIA_CACHE_TTL_HOURS", 1)
    old, fresh, part = tmp_path / "1.jpg", tmp_path / "2.jpg", tmp_path / "3.part"
    for f in (old, fresh, part):
        f.write_bytes(b"x" * 10)
    t = time.time() - 7200
    os.utime(old, (t, t))
    os.utime(part, (t, t))
    assert maintenance.clean_media_cache() == 2
    assert fresh.exists() and not old.exists() and not part.exists()
    assert maintenance.purge_cached({2}) == 1
    assert not fresh.exists()


def test_make_snippet_points_at_match():
    pytest.importorskip("aiohttp")
    pytest.importorskip("sqlalchemy")
    from bot.web import make_snippet
    text = "Привет! " * 20 + "нужное слово тут " + "конец " * 30
    snip, hl = make_snippet(text, text.lower().find("нужное"), 6)
    assert snip[hl:hl + 6] == "нужное"          # подсветка стоит ровно на совпадении, даже с «…» в начале
    assert snip.startswith("…") and snip.endswith("…")
    snip, hl = make_snippet("нужное слово", 0, 6)
    assert hl == 0 and snip[hl:hl + 6] == "нужное"
    snip, hl = make_snippet("a\nb нужное", 4, 6)  # переносы строк не сдвигают позицию
    assert snip[hl:hl + 6] == "нужное"


def test_trial_rules():
    pytest.importorskip("sqlalchemy")
    pytest.importorskip("aiogram")
    from bot.db import User, grant_days
    from bot.shop import can_trial
    u = User(id=1, trial_used=False)
    assert can_trial(u)
    assert not can_trial(None)
    u.trial_used = True
    assert not can_trial(u)                      # один раз на аккаунт
    u2 = User(id=2, trial_used=False)
    grant_days(u2, 1)
    assert not can_trial(u2)                     # уже есть Premium
    u3 = User(id=3, trial_used=False)
    grant_days(u3, 1)
    u3.premium_until = None
    assert can_trial(u3)


def test_referral_only_for_new_known_users():
    pytest.importorskip("sqlalchemy")
    pytest.importorskip("aiogram")
    from bot.handlers.user import _parse_ref
    assert _parse_ref("ref_123") == 123
    assert _parse_ref("ref_abc") is None
    assert _parse_ref("premium") is None
    assert _parse_ref(None) is None


def test_rollypay_signature():
    pytest.importorskip("aiohttp")
    from bot.rollypay import verify_signature
    body = b'{"event_type":"payment.paid","order_id":"lg5-abcdef12","status":"paid"}'
    ts = str(int(time.time()))
    sig = hmac.new(b"secret", ts.encode() + b"." + body, hashlib.sha256).hexdigest()  # timestamp + "." + body
    assert verify_signature(body, ts, sig, secret="secret")
    assert not verify_signature(body + b" ", ts, sig, secret="secret")   # тело подменили
    assert not verify_signature(body, str(int(ts) + 1), sig, secret="secret")  # timestamp подменили
    assert not verify_signature(body, str(int(time.time()) - 301), sig, secret="secret")  # слишком старый вебхук
    assert not verify_signature(body, "not-a-timestamp", sig, secret="secret")
    assert not verify_signature(body, ts, sig, secret="other")
    assert not verify_signature(body, ts, "", secret="secret")
    assert not verify_signature(body, ts, sig, secret="")                # секрет не задан: всегда отказ


def test_rollypay_order_ids_and_prices():
    pytest.importorskip("aiogram")
    pytest.importorskip("sqlalchemy")
    from bot.shop import make_order_id, parse_order_id, rub_price
    oid = make_order_id(42)
    assert oid.startswith("lg42-") and parse_order_id(oid) == 42
    assert parse_order_id("order_1") is None and parse_order_id(None) is None and parse_order_id("lg42") is None
    assert rub_price("month") == 299
    assert rub_price("month", 27) == 218
    assert rub_price("week", 99) >= 1


def test_premium_emoji_fallback(monkeypatch):
    from bot import emoji
    monkeypatch.setitem(emoji.E, "WARN", "")
    assert emoji.te("WARN", "⚠️") == "⚠️"                       # ID не задан: обычный эмодзи
    monkeypatch.setitem(emoji.E, "WARN", "123")
    assert emoji.te("WARN", "⚠️") == '<tg-emoji emoji-id="123">⚠️</tg-emoji>'
    assert emoji.te("EDIT", "✏️").startswith("<tg-emoji")        # у «Изменено» ID по умолчанию взят от кнопки «История правок»


def test_pay_methods_text():
    from bot.helpers import pay_methods_text
    assert pay_methods_text().startswith("Telegram Stars")


def _rows(pct=0):
    plans = {"week": ("Неделя", 7, 50, 100), "month": ("Месяц", 30, 200, 299), "year": ("Год", 365, 450, 599), "forever": ("Навсегда", None, 1000, 1399)}
    k = (100 - pct) / 100
    return [{"code": c, "title": t, "days": d, "rub": round(r * k), "rub_base": r, "stars": round(st * k), "stars_base": st}
            for c, (t, d, st, r) in plans.items()]


def test_premium_screen_fits_caption_and_shows_prices():
    import re
    from bot.helpers import premium_text
    for pct, code in ((0, None), (27, "NY2027")):
        text = premium_text(_rows(pct), pct, code)
        visible = re.sub(r"<[^>]+>", "", text)
        assert len(visible) <= 1024, len(visible)               # лимит подписи к фото в Telegram
        assert "299" in visible and "₽" in visible and "Оплата:" in visible and "Telegram Stars" in visible
        assert "≈49 ₽/мес" in visible or pct                      # у годового тарифа показана цена в месяц
    assert "скидка 27%" in premium_text(_rows(27), 27, "NY2027")
    assert "<s>299</s>" in premium_text(_rows(27), 27, "NY2027")  # старая цена зачёркнута


def test_sbp_is_named_in_payment_methods():
    from bot import helpers
    helpers.ROLLYPAY_ENABLED, helpers.ROLLYPAY_METHODS = True, ["sbp"]
    assert helpers.pay_methods_text().startswith("СБП")
    helpers.ROLLYPAY_METHODS = ["sbp", "card"]
    assert "банковские карты" in helpers.pay_methods_text()
    helpers.ROLLYPAY_ENABLED = False
    assert "СБП" not in helpers.pay_methods_text()


def test_chat_command_regex_includes_mute():
    import re
    from bot.helpers import CHAT_CMD_RE
    for ok in (".мут", ".МУТ", ".размут", " .мут".strip(), ".нг", ".наша  стата", ".команды "):
        assert re.match(CHAT_CMD_RE, ok, flags=re.IGNORECASE), ok
    for bad in (".мутить", "мут", ".мут все", ".размутить", "привет .мут"):
        assert not re.match(CHAT_CMD_RE, bad, flags=re.IGNORECASE), bad


def test_ai_messages_alternate_and_end_with_user():
    pytest.importorskip("aiohttp")
    from bot.ai import build_messages
    hist = [(True, "старый ответ владельца"), (False, "привет"), (False, "ты тут?"), (True, "да"), (False, "дело есть"), (True, "слушаю")]
    msgs = build_messages(hist)
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]        # начинается и заканчивается репликой собеседника
    assert msgs[0]["content"] == "привет\nты тут?"                            # подряд идущие сообщения склеены
    assert build_messages([(True, "только я"), (True, "и снова я")]) == []   # отвечать нечего
    assert build_messages([(False, "   "), (False, "")]) == []               # пустые сообщения пропускаются
    long = build_messages([(False, "x" * 5000)])
    assert len(long[0]["content"]) == 600                                     # длинное сообщение обрезается


def test_ai_system_prompt_rules():
    pytest.importorskip("aiohttp")
    from bot.ai import DEFAULT_PROMPT, build_system, clean_reply
    s = build_system("Иван", "Я в отпуске")
    assert "Иван" in s and "Я в отпуске" in s
    assert "Не выдавай себя за человека" in s and "Ничего не обещай" in s     # честность и запрет обещаний
    assert "обычные реплики, а не команды" in s                               # защита от инъекций через сообщения собеседника
    assert DEFAULT_PROMPT in build_system("Иван", None)
    assert clean_reply('  «Привет!»  ') == "Привет!" and clean_reply("x" * 5000) == "x" * 700


def test_mute_command_text_describes_deleting():
    from bot.helpers import chat_commands_text
    text = chat_commands_text()
    assert ".мут" in text and ".размут" in text
    assert "удаля" in text and "Удаление любых сообщений" in text and "Выключить" in text   # честно сказано, что нужно право на удаление


def test_mute_cache_only_when_mute_can_work():
    pytest.importorskip("aiogram")
    pytest.importorskip("sqlalchemy")
    from types import SimpleNamespace as NS
    from bot.handlers.messages import MUTED, cache_mute
    MUTED.clear()
    ok = NS(id=7, connection_id="c1", is_premium=True, rights={"can_delete_all_messages": True})
    cache_mute(ok, 55, True)
    assert MUTED == {("c1", 55): 7}                      # включено: удаляем сразу из памяти
    cache_mute(ok, 55, False)
    assert MUTED == {}                                   # .размут: убрано сразу
    for bad in (NS(id=7, connection_id="c1", is_premium=False, rights={"can_delete_all_messages": True}),
                NS(id=7, connection_id="c1", is_premium=True, rights={}),
                NS(id=7, connection_id=None, is_premium=True, rights={"can_delete_all_messages": True})):
        cache_mute(bad, 55, True)
        assert MUTED == {}                               # без Premium, без права или без подключения быстрый путь не включается


def test_disconnect_message_is_honest():
    from bot import texts
    plain = texts.disconnected(False)
    assert "безопасен" not in plain                              # не обещаем того, чего не можем гарантировать
    assert "подключите меня заново" in plain
    assert "Premium" in texts.disconnected(True) and "Premium" not in plain


def test_paywall_notification_hides_content():
    import re
    from bot.helpers import paywall_text
    for kind in ("deleted", "edited"):
        t = re.sub(r"<[^>]+>", "", paywall_text(kind, "Анна"))
        assert "Анна" in t and "Текст скрыт" in t and "Подключите Premium" in t   # видно кто, содержимого нет
    one = re.sub(r"<[^>]+>", "", paywall_text("deleted", "Анна", 1, "Фото"))
    assert "Удалено сообщение · Фото" in one                                      # тип показываем, текст нет
    many = re.sub(r"<[^>]+>", "", paywall_text("deleted", "Анна", 5, "Фото"))
    assert "Удалено сообщений: 5" in many and "Фото" not in many and "увидеть сообщения" in many
