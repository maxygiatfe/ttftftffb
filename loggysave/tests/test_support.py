import re

from bot.handlers import support


def test_support_caption_fits_and_explains_request():
    text = support.support_text(1234567890)
    assert len(re.sub(r"<[^>]+>", "", text)) <= 1024
    assert "1234567890" in text and "Видео" in text and "номер платежа" in text
    assert '<tg-emoji emoji-id="' in text


def test_support_links_and_buttons(monkeypatch):
    monkeypatch.setattr(support, "SUPPORT_URL", "https://t.me/example_support")
    monkeypatch.setattr(support, "TERMS_URL", "")
    buttons = [b for row in support.support_kb().inline_keyboard for b in row]
    assert any(b.url == "https://t.me/example_support" for b in buttons)
    assert any(b.callback_data == "support:payments" for b in buttons)
    assert any(b.callback_data == "support:terms" for b in buttons)
