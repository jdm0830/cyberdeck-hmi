# CyberDeckOS — Login Screen

"""PIN and password login with lockout support."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Center, Vertical
from textual.reactive import reactive
from textual.screen import Screen
from textual.widgets import Button, Static

from ..services.auth_service import FileHashBackend
from ..widgets.onscreen_keyboard import OnScreenKeyboard
from ..widgets.pin_pad import PinPad


class LoginScreen(Screen):
    """Authentication screen supporting PIN and password modes.

    Uses :class:`PinPad` for PIN entry and :class:`OnScreenKeyboard` for
    password entry. Integrates with :class:`FileHashBackend` for validation
    and lockout handling.
    """

    mode: reactive[str] = reactive("pin")
    pin_value: reactive[str] = reactive("")
    password_value: reactive[str] = reactive("")
    locked_out: reactive[bool] = reactive(False)
    remaining_seconds: reactive[int] = reactive(0)

    DEFAULT_CSS = """
    LoginScreen {
        align: center middle;
    }
    LoginScreen #login-container {
        width: 100%;
        height: auto;
        align: center middle;
        padding: 0 1;
    }
    LoginScreen #login-heading {
        width: 100%;
        height: 1;
        content-align: center middle;
        text-style: bold;
        color: $text;
    }
    LoginScreen #lockout-display {
        width: 100%;
        height: auto;
        content-align: center middle;
        color: $error;
        text-style: bold;
    }
    LoginScreen #status {
        width: 100%;
        height: auto;
        content-align: center middle;
        color: $error;
    }
    /* Flat 1-row fallback link so heading(1)+pad(13)+this(1) fits the 17-row
       panel with margin to spare — no bordered 3-row button pushing it to scroll. */
    LoginScreen #btn-password-mode {
        height: 1;
        min-height: 1;
        width: auto;
        border: none;
        padding: 0 1;
        text-style: bold;
    }
    """

    def __init__(
        self,
        method: str = "pin",
        pin_length: int = 4,
        max_attempts: int = 3,
        lockout_duration_seconds: int = 30,
        allow_password_fallback: bool = True,
        **kwargs,
    ) -> None:
        self.method = method
        self.pin_length = pin_length
        self.max_attempts = max_attempts
        self.lockout_duration_seconds = lockout_duration_seconds
        self.allow_password_fallback = allow_password_fallback
        self._auth_backend = FileHashBackend(
            max_attempts=max_attempts,
            lockout_duration_seconds=lockout_duration_seconds,
        )
        self._lockout_timer = None
        super().__init__(**kwargs)

    def compose(self) -> ComposeResult:
        with Vertical(id="login-container"):
            yield from self._compose_login_children()

    def _heading(self) -> str:
        return "Enter PIN" if self.method == "pin" else "Enter Password"

    def on_mount(self) -> None:
        """Check for existing lockout on mount."""
        self._check_lockout()

    def on_unmount(self) -> None:
        """Stop the lockout countdown so it doesn't fire on a dead screen."""
        if self._lockout_timer is not None:
            self._lockout_timer.stop()
            self._lockout_timer = None

    def _check_lockout(self) -> None:
        locked, remaining = self._auth_backend.is_locked_out()
        self.locked_out = locked
        self.remaining_seconds = remaining
        if locked:
            self._start_lockout_timer()

    def _start_lockout_timer(self) -> None:
        """Start a 1-second countdown timer for lockout display."""
        if self._lockout_timer:
            self._lockout_timer.stop()
        self._lockout_timer = self.set_interval(1.0, self._tick_lockout)

    def _tick_lockout(self) -> None:
        """Decrement lockout countdown."""
        locked, remaining = self._auth_backend.is_locked_out()
        self.locked_out = locked
        self.remaining_seconds = remaining
        if not locked:
            self.query_one("#lockout-display", Static).update("")
            if self._lockout_timer:
                self._lockout_timer.stop()
                self._lockout_timer = None

    def watch_locked_out(self) -> None:
        """Update lockout display when state changes."""
        display = self.query_one("#lockout-display", Static)
        if self.locked_out:
            display.update(f"LOCKED OUT — {self.remaining_seconds}s remaining")
        else:
            display.update("")

    def watch_remaining_seconds(self) -> None:
        """Update lockout timer display."""
        if self.locked_out:
            display = self.query_one("#lockout-display", Static)
            display.update(f"LOCKED OUT — {self.remaining_seconds}s remaining")

    def on_pin_pad_pin_submitted(self, event: PinPad.PinSubmitted) -> None:
        """Handle PIN submission from the PinPad."""
        self._try_auth(event.value)

    def on_pin_pad_pin_cleared(self, _event: PinPad.PinCleared) -> None:
        """Handle clear when already empty (optional feedback)."""
        pass

    def on_pin_pad_pin_digit(self, event: PinPad.PinDigit) -> None:
        """Handle digit press — just let PinPad manage its own value."""
        pass

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        """Switch between PIN and password modes."""
        button_id = event.button.id
        if button_id == "btn-password-mode":
            self.method = "password"
            await self._recompose_login()
        elif button_id == "btn-pin-mode":
            self.method = "pin"
            await self._recompose_login()

    async def _recompose_login(self) -> None:
        """Rebuild the login form when switching modes."""
        # Clear any partially-typed credential so stale input from the previous
        # mode cannot leak into the new one.
        self.pin_value = ""
        self.password_value = ""

        container = self.query_one("#login-container", Vertical)
        # Await the removal before mounting: remove_children() is async, and
        # mounting new widgets with the same ids before it completes raises
        # DuplicateIds.
        await container.remove_children()
        await container.mount(*self._compose_login_children())

        # Focus the active input so the first tap registers as entry.
        if self.method == "pin":
            self.query_one("#pin-pad", PinPad).focus()
        else:
            self.query_one("#osk", OnScreenKeyboard).focus()

    def _compose_login_children(self):
        """Yield login widgets based on current mode."""
        yield Static(self._heading(), id="login-heading")
        yield Static("", id="status")
        yield Static("", id="lockout-display")

        if self.method == "pin":
            yield PinPad(max_length=self.pin_length, id="pin-pad")
            if self.allow_password_fallback:
                yield Center(Button("Use Password", id="btn-password-mode", classes="-flat"))
        else:
            yield Static("•" * len(self.password_value), id="password-display")
            yield OnScreenKeyboard(id="osk")
            yield Center(Button("Use PIN", id="btn-pin-mode", variant="default"))

    def on_on_screen_keyboard_key_press(self, event: OnScreenKeyboard.KeyPress) -> None:
        """Append character to password."""
        if self.method == "password":
            self.password_value += event.key
            self.query_one("#password-display", Static).update("•" * len(self.password_value))

    def on_on_screen_keyboard_backspace(self, _event: OnScreenKeyboard.Backspace) -> None:
        """Remove last password character."""
        if self.method == "password" and self.password_value:
            self.password_value = self.password_value[:-1]
            self.query_one("#password-display", Static).update("•" * len(self.password_value))

    def on_on_screen_keyboard_enter(self, _event: OnScreenKeyboard.Enter) -> None:
        """Submit password."""
        if self.method == "password":
            self._try_auth(self.password_value)

    def _try_auth(self, credential: str) -> None:
        """Attempt authentication and route on success."""
        if self.locked_out:
            return

        if self._auth_backend.authenticate(credential):
            self.app.push_screen("menu")
        else:
            status = self.query_one("#status", Static)
            locked, remaining = self._auth_backend.is_locked_out()
            if locked:
                self.locked_out = True
                self.remaining_seconds = remaining
                self._start_lockout_timer()
                status.update("")
            else:
                status.update("Incorrect PIN")
            # Reset input fields
            self.pin_value = ""
            self.password_value = ""
            if self.method == "pin":
                pad = self.query_one("#pin-pad", PinPad)
                pad.value = ""
