"""Дайджест недели: чистая логика и подсчёты по базе."""
import asyncio
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

TZ = timezone(timedelta(hours=3))


def test_sparkline():
    from bot.helpers import sparkline
    assert sparkline([0, 0, 0]) == "···"
    assert sparkline([0, 4, 8]) == "·▅█"
    assert len(sparkline([1, 2, 3, 4, 5, 6, 7])) == 7


def test_streak():
    from bot.helpers import streak
    assert streak([0, 1, 1, 1]) == 3
    assert streak([1, 1, 1, 0]) == 3      # сегодня ещё пусто: считаем до вчера
    assert streak([1, 0, 1, 1]) == 2
    assert streak([0, 0, 0]) == 0


def _stats(counts, top=("x", 5)):
    start = date(2026, 12, 11)
    return {"days": [(start + timedelta(days=i), c) for i, c in enumerate(counts)],
            "saved": sum(counts), "deleted": 2, "edits": 1, "top_chat": (1, top[1], top[0])}


def test_week_digest_text_and_escape():
    from bot.helpers import week_digest
    text = week_digest(_stats([0, 3, 9, 1, 0, 2, 4], top=("<b>Вася</b>", 7)))
    assert "Дайджест недели" in text and "Сохранено: <b>19</b>" in text
    assert "&lt;b&gt;Вася&lt;/b&gt;" in text and "<b>Вася</b>" not in text
    assert '<tg-emoji emoji-id="5834775782433492415">🔥</tg-emoji>' in text
    assert "11.12 — 17.12" in text
    assert "воскресенье" in text  # 13.12.2026 — воскресенье, там максимум


def test_week_digest_empty():
    from bot.helpers import week_digest
    assert "не сохранено" in week_digest({"days": [], "saved": 0, "deleted": 0, "edits": 0, "top_chat": None})


def test_weekly_stats_db():
    from bot.db import SavedMessage, Session, init_db
    from bot.stats import weekly_stats

    now_utc = datetime(2026, 12, 17, 12, 0)

    async def run():
        await init_db()
        async with Session() as s:
            def msg(i, chat, days_ago, out=False, **kw):
                s.add(SavedMessage(owner_id=1, chat_id=chat, message_id=i, sender_id=chat, sender_name=f"Chat{chat}",
                                   is_outgoing=out, text="t", date=now_utc - timedelta(days=days_ago), **kw))
            msg(1, 10, 0); msg(2, 10, 0); msg(3, 10, 1); msg(4, 20, 2)
            msg(5, 20, 3, deleted_at=now_utc - timedelta(days=1))
            msg(6, 10, 4, out=True)
            msg(7, 20, 30)                                 # вне окна
            msg(8, 30, 1, edited_at=now_utc - timedelta(days=1))
            await s.commit()
            return await weekly_stats(s, 1, TZ, now_utc=now_utc)

    st = asyncio.run(run())
    assert st["saved"] == 7
    assert st["days"][-1][1] == 2 and len(st["days"]) == 7
    assert st["deleted"] == 1 and st["edits"] == 1
    assert st["top_chat"][0] == 10 and st["top_chat"][1] == 4 and st["top_chat"][2] == "Chat10"
