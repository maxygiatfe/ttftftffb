import asyncio
import html
import re
from unittest.mock import AsyncMock

from bot import config, texts, keyboards
from bot.db import User
from bot.handlers.messages import notify_edited
from bot.handlers.user import landing
from bot.shop import ref_link


def test_foxy_landing():
    u = User(id=42, first_name="<Аня & К>", connected=False)
    assert landing(u)[1].inline_keyboard[0][0].callback_data == "start:how"
    u.connected = True
    assert "&lt;Аня &amp; К&gt;" in landing(u)[0]
    assert "&lt;Аня &amp; К&gt;" in texts.profile(u)
    assert "start:check" in [b.callback_data for row in keyboards.guide_kb().inline_keyboard for b in row]


def test_foxy_assets_and_links():
    for image in (config.BANNER, config.GUIDE, config.FRIENDS_BANNER, config.PROFILE_BANNER,
                  config.PAY_BANNER, config.SUPPORT_BANNER):
        assert (config.ASSETS / image).read_bytes().startswith(b"\xff\xd8")
    assert ref_link(42) == f"https://t.me/{config.BOT_USERNAME}?start=ref_42"
    assert config.BACKUP_BOT_USERNAME.lower() in texts.GUIDE.lower()


def test_long_edit_preview():
    bot = AsyncMock()
    u = User(id=42, notify_edited=True, premium_forever=True)
    asyncio.run(notify_edited(bot, u, (99, None, "Маша"), 1, "<" * 4096, "&" * 4096))
    msg = bot.send_message.await_args.args[1]
    visible = html.unescape(re.sub("<[^>]+>", "", msg))
    assert len(visible) <= 4096 and visible.count("…") == 2
    assert "До правки" in visible and "После правки" in visible


def test_premium_fox_and_status_icons():
    fox = '<tg-emoji emoji-id="5283051451889756068">🦊</tg-emoji>'
    assert fox in texts.START and fox in texts.CONNECTED
    user = User(id=42, connected=True)
    online = '<tg-emoji emoji-id="5372955137553743969">🟢</tg-emoji>'
    assert online in texts.home(user) and online in texts.profile(user)
    user.connected = False
    assert '<tg-emoji emoji-id="4949628832849068770">⚪</tg-emoji>' in texts.profile(user)


def test_edit_pencil_and_history_icons():
    from bot.helpers import paywall_text
    bot = AsyncMock()
    owner = User(id=42, notify_edited=True, premium_forever=True)
    asyncio.run(notify_edited(bot, owner, (99, None, "Маша"), 1, "До", "После"))
    call = bot.send_message.await_args
    pencil = '<tg-emoji emoji-id="5334673106202010226">✏️</tg-emoji>'
    assert pencil in call.args[1] and pencil in paywall_text("edited", "Маша")
    keys = call.kwargs["reply_markup"].inline_keyboard
    history = next(b for row in keys for b in row if b.callback_data == "hist:1")
    assert history.icon_custom_emoji_id == "5260471443015089915"
