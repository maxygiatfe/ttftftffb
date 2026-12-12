from bot.db import User
from bot.keyboards import main_kb


def test_main_menu_has_seven_buttons_without_settings_or_documents():
    buttons = [b for row in main_kb(User(id=1)).inline_keyboard for b in row]
    assert len(buttons) == 7
    callbacks = {b.callback_data for b in buttons}
    assert "menu:more" in callbacks
    assert not callbacks.intersection({"menu:commands", "menu:important", "menu:achievements", "menu:lang",
                                       "toggle:deleted", "toggle:edited", "menu:autoreply"})
    assert all(b.url is None for b in buttons)
