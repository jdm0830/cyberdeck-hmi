# CyberDeckOS — Remaining Gaps

Status: **Post-Wave 3 + Wave 5 deployment artifacts complete.** All 78 tests pass, app boots and renders in Docker windowed mode. The build is functional; these are the last three items to close before calling it fully done.

---

## Gap 1 — Screen Transition Integration Tests Missing

**What exists now:** `tests/test_screens_smoke.py` covers instantiation for all 6 screens. These verify `__init__` and `compose` do not crash.

**What's missing:** No tests verify actual **screen transitions** inside a running Textual app:
- LoaderScreen → LoginScreen auto-transition after `duration_ms`
- LoginScreen → MenuScreen after correct PIN auth
- MenuScreen → ConfirmScreen modal → dismissal
- MenuScreen → TerminalScreen → back to MenuScreen on exit
- MenuScreen submenu navigation (root → child → back)

**Why it matters:** Textual's reactive lifecycle, `push_screen`/`dismiss`, and DOM queries are the most fragile parts of the codebase. Without integration tests, a future dependency upgrade (Textual 8.x → 9.x) could break navigation silently.

**What to write:** For each transition, mount the app via `run_test()`, trigger the event (timer, button press, PinSubmitted message), assert the active screen changed. Pattern:
```python
async with app.run_test() as pilot:
    await pilot.click("#menu-btn-sub")
    await pilot.pause()
    assert app.screen.name == "menu"  # still menu, but items changed
    assert app.screen.query_one("#menu-btn-child") is not None
```

**Effort:** ~15 minutes per transition; 6-8 transitions total.

---

## Gap 2 — KeyboardScreen Installed but Not Reachable

**What exists now:** `KeyboardScreen` is registered in `app.py` as `"keyboard"`. It accepts key presses, shows a password field, and authenticates via `FileHashBackend`.

**What's missing:** No navigation path in the app actually pushes the `"keyboard"` screen.
- `LoginScreen` has a "Use Password" button that switches to password mode inline (recomposes the login container), but it does **not** push the `"keyboard""` screen.
- `KeyboardScreen` was designed as a standalone fullscreen alternative to inline password entry.

**Why it matters:** The `KeyboardScreen` code is dead — it compiles, passes instantiation tests, but is never exercised in the real app. If it has bugs (CSS, message handlers, auth flow), we won't find them until someone tries to wire it up later.

**What to do — two options:**
1. **Simplest:** Keep password inline in `LoginScreen` (current behavior) and delete `KeyboardScreen` + `keyboard.py` to avoid dead code.
2. **Better:** Wire it up. In `LoginScreen.on_button_pressed` when switching to password mode, `app.switch_screen("keyboard")` instead of re-composing inline. On successful auth, `KeyboardScreen` pushes `"menu"`. On "Use PIN", switch back to `"login"`.

**Effort:** Option 1 = 2 minutes (delete). Option 2 = 10-15 minutes (refactor login flow).

---

## Gap 3 — LoginScreen Password Mode Recomposition Is Janky

**What exists now:** `LoginScreen._recompose_login()` removes all children from `#login-container` and re-mounts new ones when switching between PIN and password modes. This avoids keeping both widgets in the DOM simultaneously.

**What's wrong with it:**
- The `#pin-display` label still says "Enter PIN" even in password mode (should say "Enter Password").
- Focus management is manual (`self.query_one("#pin-pad", PinPad).focus()` in PIN mode, nothing in password mode).
- The `#status` and `#lockout-display` widgets are recreated on every mode switch, which clears any error messages (minor UX issue).
- `KeyboardScreen` is not used, so the inline password mode needs its own `OnScreenKeyboard` widget (which is what it does), but that keyboard widget is never given focus.

**Why it matters:** On a resistive touchscreen, the user taps "Use Password", then must tap the keyboard. If the keyboard doesn't have focus, the first tap may not register as a key press depending on Textual's focus model. Also, the label mismatch is a visual bug.

**What to fix:**
1. In `_compose_login_children()`, change the `#pin-display` Static label based on `self.mode`:
   - PIN mode → "Enter PIN"
   - Password mode → "Enter Password"
2. After recomposition in password mode, explicitly focus the `OnScreenKeyboard` or the `#password-display` Static.
3. Consider preserving `#status` across recomposition (optional — low impact).

**Effort:** ~10 minutes.

---

## Summary

| Gap | Risk if Left Open | Effort to Close |
|-----|------------------|-----------------|
| 1. Missing integration tests | Silent breakage on Textual upgrades | 1-2 hours |
| 2. KeyboardScreen unreachable | Dead code / hidden bugs | 2 minutes (delete) or 15 minutes (wire) |
| 3. Password mode UX roughness | User confusion on touchscreen | 10 minutes |

**Recommendation:** Close Gap 3 first (quick win, visible improvement), then decide on Gap 2 (delete vs wire). Gap 1 can wait until a Textual upgrade forces the issue — the smoke tests already catch compile/import regressions.
