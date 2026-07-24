# fb HMI — consolidated roadmap to the finish line

Single source of truth for what's left. Supersedes the scattered plans
(`fb-hmi-next.md` = Phases 1–5 origin, `fb-hmi-terminal.md` = terminal handoff,
`fb-input.md` = input architecture). Update this as tracks close.

## Finish line (definition of done)

The deck **boots straight into the fb HMI**; every screen works on glass; tools
run in the fb terminal with real keyboard/joystick/button input; all actions
(power, controls, settings) actually execute; **fbterm + Textual are retired**
from the boot path (Textual kept present-but-disabled as documented fallback).

## Status snapshot (2026-07-24)

| Area | State |
|---|---|
| Engine / config / compositor / input(v1) / runtime (M1, P1–3) | ✅ done |
| Screens + pagination + icons + live status bar (Phase 4a–4d) | ✅ done, on glass |
| **Terminal** (PTY + pyte VT, framed by Back) | ✅ renders, full ANSI colour, 45×12, **crash fixed**, touch works |
| **Touch calibration** (`fb_touch_calibrate.py`) | ✅ built + calibrated on glass |
| **Input — host intent library** (A1: touch/controller/keyboard/pointer → intents) | ✅ built + tested (`src/fb/input.py`); keyboard→PTY (B1) wired |
| **Input — daemon + firmware** (A2/A3: serial protocol v2, uinput kbd+mouse) | ✅ code done in `a7s-cyberdeck/input/` (uncommitted); **deploy pending** (laptop flash + daemon swap, jointly) |
| **Deck actions** (C: power exec, net modes, soft-keys) | ✅ wired behind confirms (`deck_actions.py`) |
| CONTROLS screen + Settings sub-screens (set:*) | ⛔ empty placeholders — content build (→ Track D) |
| Phase 5 cutover (`fb-hmi.service`, retire fbterm) | ⛔ not started |

Pushed to PR #2: terminal + calibration (`fbecf30`, `3f7e417`), input docs
(`87c704c`), A1 intent library (`fc90e02`), deck actions C (`0e61776`).
a7s A2/A3 firmware/daemon: uncommitted (local-only repo, deploy-gated).

## Remaining tracks

### Track A — Unified input (the big new one) — see `fb-input.md`
- **A1. Host intent library** (`src/fb/input.py`): touch + keyboard + mouse →
  `Key/Nav/Scroll/Select/Back/Soft/Pointer`; joystick mode per screen; config-
  driven keycode map. *Deck-independent, unit-testable.* Lands `Key→PTY` for any
  keyboard immediately. **← recommended first build.**
- **A2. A7S daemon + protocol** (`a7s-cyberdeck/input/`): extend `Bn:D/U` → 8
  buttons + `E:+/-` + `J:x,y`; daemon emits uinput **keyboard + mouse**; bindings
  via `input-map.json` (hot-reload).
- **A3. RP2040 firmware v2** (`code_deck.py`): report the full control set.
- **A4. (optional, later)** SWD tap + OpenOCD for SBC-side reflash.
- Done-criteria: buttons=Soft/Select/Back, encoder=Scroll, joystick=Nav on glass;
  a keyboard types into the terminal.

### Track B — Terminal completion — see `fb-hmi-terminal.md`
- **B1. Keyboard → PTY** (needs A1): forward `Key` intents to `TerminalController.send()`.
- **B2. Scrollback**: `pyte.HistoryScreen` + `Nav`/`Scroll` to move through it.
- **B3. On-screen keyboard** (fallback when no keyboard): line-entry overlay
  (input field + compact QWERTY → sends line+CR). Covers command/host/password entry.
- Done-criteria: an interactive tool (htop) is usable; a capture tool scrolls.

### Track C — Wire the stubbed actions
- **C1. Power**: `runtime._confirm_power` currently logs "exec pending" — wire
  poweroff/reboot to the real service.
- **C2. Controls**: quick-controls toggles currently fall to `on_action` (None on
  deck → logged). Provide the `on_action` service impl on the deck path.
- **C3. Settings**: theme/colour via `ColorStore`, brightness via backlight
  service — confirm they persist + apply on glass.
- Done-criteria: every tap on every screen does the real thing, not a log line.

### Track D — Content polish
- **D1. Idle → Jack**: after N min idle, hand the loop to the `fb_matrix` rain
  renderer (import, don't shell out); any event restores the last screen;
  `unblank()` keeps ticking. (Deferred Phase-4d item.)
- **D2. Sweep** for any screen action / value still pointing at Textual-era code.

### Track E — Phase 5 cutover (needs user, on glass)
- **E1.** `fb-hmi.service` (WorkingDirectory, venv python, `-m src.fb.runtime`,
  Restart=on-failure); **unbind fbcon in `ExecStartPre`** to kill the vtcon
  rebind race. Enable in place of `cyberdeck-tui.service`; keep the Textual unit
  present-but-disabled as the fallback.
- **E2.** Reboot test with user watching: boots into HMI, input works, idle → Jack.
- **E3.** Retire fbterm from the boot path; update `deploy/README.md` + memory.
- Done-criteria = the finish line above.

## Dependency order

```
A1 ─┬─► B1 ─► B2 ─► B3
    └─► (A2 ─► A3 in a7s-cyberdeck, parallel)
C1/C2/C3  ── independent, can land anytime
D1/D2     ── independent
E (cutover) ── LAST; needs A1+B1, C*, and a green on-glass pass
```

## Immediate next actions (this repo, deck-independent)
1. **A1 host intent library** — biggest unlock, testable offline, feeds B1.
2. **C1–C3 action wiring** — small, removes "logged-only" stubs; makes the HMI
   feel finished independent of input hardware.

Cadence (unchanged): tests + ruff + preview per step; batch ONE on-glass confirm
per chunk; keep Textual bootable until E signs off. **On-glass gotchas:** fb0
persists last frame (repaint on exit); high-frequency partial-width blits wedge
the fbtft kernel — keep frequent repaints full-width (see
`error:fbtft-partial-blit-wedge`).
