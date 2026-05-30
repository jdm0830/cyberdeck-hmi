"""Widget tests that require a running app (mount lifecycle, watchers)."""

from __future__ import annotations

import pytest
from textual.app import App
from textual.widgets import Button

from src.widgets.menu_button import ScrollIndicator
from src.widgets.onscreen_keyboard import OnScreenKeyboard


class _Mounts(App):
    def __init__(self, widget) -> None:
        self._widget = widget
        super().__init__()

    def compose(self):
        yield self._widget


def _key_id(ch: str) -> str:
    return f"#osk-key-{ord(ch)}"


@pytest.mark.asyncio
async def test_keyboard_mounts_and_layout_switch_rebuilds_rows():
    """BUG-09 + latent fixes: the keyboard mounts (the `layout` reactive used to
    shadow Textual's Widget.layout and crash), and switching to the numeric
    layout — whose keys ('.','-') were invalid ids — rebuilds rows correctly."""
    osk = OnScreenKeyboard(layout="qwerty")
    app = _Mounts(osk)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert osk.query_one(_key_id("q"), Button) is not None
        osk.kbd_layout = "numeric"
        await pilot.pause()
        assert len(osk.query(_key_id("q"))) == 0
        assert osk.query_one(_key_id("1"), Button) is not None
        # The previously id-invalid keys must now exist.
        assert osk.query_one(_key_id("."), Button) is not None
        assert osk.query_one(_key_id("-"), Button) is not None


@pytest.mark.asyncio
async def test_keyboard_keypress_emits_message():
    osk = OnScreenKeyboard(layout="qwerty")
    presses: list[str] = []

    class _Listener(_Mounts):
        def on_on_screen_keyboard_key_press(self, event) -> None:
            presses.append(event.key)

    app = _Listener(osk)
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.click(_key_id("a"))
        await pilot.pause()
        assert presses == ["a"]


@pytest.mark.asyncio
async def test_scroll_indicator_renders_arrows():
    """LOGIC-12 regression: ScrollIndicator.render() (not _render) drives output."""
    ind = ScrollIndicator()
    app = _Mounts(ind)
    async with app.run_test() as pilot:
        await pilot.pause()
        ind.update(show_up=True, show_down=True)
        await pilot.pause()
        rendered = ind.render()
        assert "▲" in rendered and "▼" in rendered
        ind.update(show_up=False, show_down=False)
        assert ind.render() == ""
