# fb HMI — consolidated roadmap to the finish line

Single source of truth for what's left. Supersedes the scattered plans
(`fb-hmi-next.md` = Phases 1–5 origin, `fb-hmi-terminal.md` = terminal handoff,
`fb-input.md` = input architecture). Update this as tracks close.

**Picking the work back up? Read `docs/fb-next-session.md` first** — it carries
the live queue plus the gotchas that cost time.

## Finish line (definition of done)

The deck **boots straight into the fb HMI**; every screen works on glass; tools
run in the fb terminal with real keyboard/joystick/button input; all actions
(power, controls, settings) actually execute; **fbterm + Textual are retired**
from the boot path (Textual kept present-but-disabled as documented fallback).

## Status snapshot (2026-07-26)

| Area | State |
|---|---|
| Engine / config / compositor / input(v1) / runtime (M1, P1–3) | ✅ done |
| Screens + pagination + icons + live status bar (Phase 4a–4d) | ✅ done, on glass |
| **Terminal** (PTY + pyte VT, framed by Back) | ✅ renders, full ANSI colour, 45×12, **crash fixed**, touch works; bare Esc backs out, `Ctrl+[` sends a literal ESC |
| **Command editor + on-screen keyboard** (B3) | ✅ built (`src/fb/editline.py`); `run:` edits before it spawns, line remembered per tool |
| **Boot splash** (rain over startup) | ✅ built (`screensaver.play_boot_splash`), skippable, `prefs.boot_splash` |
| **Touch calibration** (`fb_touch_calibrate.py`) | ✅ built + calibrated on glass |
| **Input — host intent library** (A1: touch/controller/keyboard/pointer → intents) | ✅ built + tested (`src/fb/input.py`); keyboard→PTY (B1) wired |
| **Input — daemon + firmware** (A2/A3: serial protocol v2, uinput kbd+mouse) | ✅ **deployed and working on glass (2026-07-28)** — RP2040 flashed with v2, daemon swapped, both uinput devices enumerate. Encoder is on **GP12/GP13**, not GP9/GP10 as the schematic said; joystick axes needed `JOY_SWAP_XY` + `JOY_INVERT_Y`. |
| **Deck actions** (C: power exec, net modes, soft-keys) | ✅ wired behind confirms (`deck_actions.py`) |
| **Bluetooth page** (H: scan/pair/connect, status-bar rune) | ✅ paired + connected a BT keyboard on glass |
| **Settings sub-screens** (all 8 + live edits) | ✅ built (`src/fb/settings_panels.py`); **on-glass pass pending** |
| **Screensaver** (D1: idle → rain/Jack, dim, wake) | ✅ built (`src/fb/screensaver.py`), driven by `prefs.screensaver` |
| **Background jobs** (BG detach, reattach, Jobs page) | ✅ built; a long scan no longer pins the panel |
| CONTROLS quick toggles (`ctl:*`) | ✅ wired (C2) — confirm on Wi-Fi/airplane; volume inert (deck has no soundcard) |
| Phase 5 cutover (`fb-hmi.service`, retire fbterm) | 🔶 E1 done — the deck boots into the HMI; E2 (reboot test) and E3 (retire fbterm) open |
| **Buttons + joystick auto-start** (`deck-input.service`) | ✅ active on boot, `a7s-deck-buttons` enumerates, HMI logs `buttons=True` |

**All of the above is merged to `main`** — PR #2 (merge `8a1adcb`) closed out the
whole direct-framebuffer HMI, ending with `b0359d6` (command editor, boot splash,
terminal Esc). That PR ran long; **new work branches from `origin/main` and opens
its own PR.**
a7s A2/A3 firmware/daemon: uncommitted (local-only repo, deploy-gated).

## Settings pages — the contract

`screens/settings.yaml` tiles fire `screen:<page>`; `panels.screen_source`
delegates unknown names to `settings_panels.settings_screen`, so a page is built
from live state on every visit and Back/history work unchanged. **Editing** a
value is `set:<page>:<op>[:<arg>]` → `Runtime._handle_set`:

1. `settings_command(rest)` claims ops that need a real terminal (tailscale auth);
2. otherwise `settings_action(rest)` mutates the store and returns the page
   rebuilt, which `_reshow` repaints **preserving page + focus** (so cycling a
   binding on page 3 of the input map doesn't jump back to page 1);
3. a `theme:` op additionally makes the runtime re-read `fb-colors.json`, so a
   palette change lands on the same frame.

Every edit persists immediately — there is no Save button and therefore no way
to leave a page with unsaved changes. All eight pages write the same stores the
Textual UI reads (`prefs.json`, `theme.json`, `input-map.json`, backlight sysfs),
so the two UIs can't disagree.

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
- **B1. Keyboard → PTY**: ✅ `Key` intents reach `TerminalController.send()`. The
  one key the HMI keeps is a **bare Esc**, which backs out of the terminal — with
  a keyboard attached there was otherwise no way out at all (Back is touch, the
  controller's B, or soft-key 0). A literal ESC for vim/less/htop is `Ctrl+[`,
  which the existing control-combo path already renders as `0x1b`; the bottom bar
  advertises both (`terminal.KEY_HINT`). Modified Esc still passes through.
- **B2. Scrollback**: ✅ `pyte.HistoryScreen` (1000 lines) behind `Nav`/`Scroll`/`Select`.
  `ratio=1/rows` makes one `prev_page` move exactly ONE line, so the encoder gets
  line granularity and pages are built from it. Up/down step, left/right page,
  Select jumps to live, `Shift+PageUp/Down` from a keyboard (bare PageUp stays
  with the child — less/vim need it). The cursor is not painted over history, and
  the `-N ▲` hint clears when pyte snaps back to live on new output.
  **Caveat:** pyte snaps the view to the tail whenever output arrives, so you
  cannot hold position while a tool is actively printing.
- **B3. On-screen keyboard**: ✅ `src/fb/editline.py` — a full line editor with a
  three-layer keyboard (all of printable ASCII, enforced by a test). It is built
  as an ordinary *screen*, not a special input mode: keys are regions carrying
  `ed:` touch actions, so hit-testing, the focus ring and D-pad navigation all
  come from machinery that already existed. A real keyboard types into the same
  buffer, with left/right moving the caret rather than the focus ring.
  - `run:<cat>:<tool>` now opens it prefilled instead of spawning straight away —
    a catalogue command is a starting point, and `nmap` with no target is useless
    on a deck. RUN starts focused, so an argument-free tool is still one press.
  - The edited line is remembered per tool in
    `src/services/command_history.py` (separate from `prefs.json`: it's a usage
    trail naming hosts, not a setting) and prefills the field next time.
  - `EditSession.on_submit` is a plain callback, so the same editor is what a
    host prompt or a passphrase entry will use.
- Done-criteria: an interactive tool (htop) is usable; a capture tool scrolls.

### Track C — Wire the stubbed actions
- **C1. Power**: ✅ wired (`deck_actions.power_exec`, behind a confirm modal).
- **C2. Controls**: ✅ wired (`panels.ctl_action` + `Runtime._confirm_ctl`).
  `ctl:wifi` and `ctl:airplane` go behind a confirm — they reach the link the
  deck is administered over; `ctl:bluetooth` and `ctl:volume` are one tap.
  Each toggle rebuilds CONTROLS from a **fresh** read, so a radio that refuses
  to come up shows as still off instead of lying.
  - **Verified against the deck** (2026-07-26, kernel `6.18.19-edge-sun60iw2`):
    `rfkill` reports `phy0`/`wlan` + `hci0`/`bluetooth`, sysfs types match
    `_RFKILL_TYPES`, and the `wifi` / `bluetooth` / `all` write identifiers are
    all accepted (rc=0). The `--output-json` flag is **rejected** by this
    util-linux, but `radio_states()` reads sysfs first and tries `--json` before
    `--output-json`, so nothing depends on it.
  - **Volume is inert on this hardware, and not for a wiring reason: the deck has
    no soundcard** (`--- no soundcards ---`). `volume_backend()` returns
    `"amixer"` on `shutil.which` alone, so it claims a mixer it cannot attach —
    `set_volume` fails and `ctl_action` returns `None`, which the runtime shows
    as an "Unavailable" alert. Wiring is correct; the hardware is missing.
- **C3. Settings**: ✅ all eight pages built and wired (see the contract above);
  theme writes `theme.json` + `fb-colors.json` and applies live, brightness steps
  the backlight, clock/screensaver write `prefs.json`, the input map hot-reloads.
  Remaining: one on-glass pass (read-only backlight and `/etc/cyberdeck` writes
  behave differently as root on the deck than in dev).
- Done-criteria: every tap on every screen does the real thing, not a log line.

### Track D — Content polish
- **D1. Idle → Jack**: ✅ `src/fb/screensaver.py`. The rain renderer moved out of
  `deploy/fb_matrix.py` into `RainField` (the demo now imports it, so there's one
  copy); `Screensaver` is the controller the run loop drives. `prefs.screensaver`
  picks the mode (`matrix` = full-screen rain, `skull` = rain through the Jack
  cutout from `assets/jack.png`, `off` = disabled), the idle delay and the dim
  level — the same pref the Textual `IdleWatcher` reads. Any input wakes it and
  **that event is swallowed**, so the tap that wakes the deck can't also fire a
  tile. Frames are capped at `screensaver.FPS` (10) and pushed as full-frame
  blits — the safe write shape for fbtft.
- **D3. Boot splash**: ✅ `screensaver.play_boot_splash` runs the same rain once,
  at full brightness, over the gap between the HMI starting and its first screen.
  `prefs.boot_splash` (mode + seconds, edited on the Screensaver settings page)
  gates it; **any input skips it** on the next frame. Two things it must keep
  doing: the field is seeded `warm` (a cold grid never fills inside two seconds,
  and pre-*stepping* it would just move the black panel time around), and it
  paces itself with its own sleep rather than trusting `InputReader.poll` to
  block — `poll` returns instantly when no device is registered, which at boot is
  likely, and an unpaced full-frame loop is the fbtft flood that hangs the kernel.
- **D2. Sweep** for any screen action / value still pointing at Textual-era code.

### Track F — Background jobs (new, done)
A tool used to own the panel until it finished: **Back kills it**, so a ten-minute
scan meant staring at the deck. Now the terminal's bottom bar has **BG** beside
Back (soft-key 1 does the same):

- BG detaches the run — the `TerminalController` stays alive and the loop keeps
  pumping it, so the PTY and the VT emulator advance off-panel.
- The Jobs settings page lists detached runs (`run`/`done` badge); tapping one
  **reattaches** it, which is how you read the output of a scan you walked away
  from. Back inside kills and forgets it, so you always see what you're ending.
- Detached runs are keyed by a job id, not a pid: a finished job stays listed
  (its output is still readable) long after the kernel could have reused its pid.
- Capped at `runtime.MAX_BACKGROUND` (4) — each holds a PTY fd — and the status
  bar's jobs count spans both detached terminals and the `run_detached` registry.

### Track E — Phase 5 cutover (needs user, on glass)
- **E1.** ✅ `deploy/fb-hmi.service` — installed and enabled on the deck,
  `cyberdeck-tui.service` disabled (file kept as the documented fallback).
  `ExecStartPre` does **both** required steps (unbind fbcon **and** prime fb0
  with a direct `dd` write; either alone still hangs this bit-banged fbtft
  panel), `ExecStopPost` blacks the panel so a stale last frame can't masquerade
  as a live UI, `Restart=on-failure`. No tty plumbing: the HMI owns `/dev/fb0`
  and evdev directly, unlike the fbterm-based Textual unit.
  - **Boot-cycle gotcha that cost a session:** `deck-input.service` declares
    both `WantedBy=multi-user.target` and `After=multi-user.target`.
    `cyberdeck-tui.service` had `After=deck-input.service`, closing the loop —
    systemd "resolves" it by **silently deleting the UI's start job**, which is
    why nothing came up on boot (`journalctl -b | grep "ordering cycle"`).
    `fb-hmi.service` therefore uses `Wants=deck-input.service` with **no
    `After=`**, and should keep doing so — the declaration that caused the cycle
    is still in the a7s-cyberdeck file.
  - **No longer reproducing (2026-07-26).** The deck now boots clean:
    `deck-input.service` active, `a7s-deck-buttons` enumerated, HMI logging
    `buttons=True`, and `journalctl -b | grep -ci "ordering cycle"` = `0`.
    **Buttons and joystick do auto-start.** Check the grep before believing any
    older note that says otherwise.
- **E2.** ⛔ Reboot test with user watching. *(Partly earned: on 2026-07-26 the
  user confirmed the HMI up and the screensaver tripping on glass — but via a
  manual start, not an actual reboot.)*
- **E3.** ⛔ Retire fbterm from the boot path; update `deploy/README.md` + memory.
- Done-criteria = the finish line above.

**Panel-power red herring:** `FBIOBLANK` returns `EINVAL` on this driver and
`/sys/class/graphics/fb0/blank` is stuck at `4` (POWERDOWN) — yet direct writes
paint fine. `FrameBuffer.unblank()` wraps the ioctl in
`contextlib.suppress(OSError)`, so it is a **silent no-op on this panel**. A dark
panel here means *nothing is running*, not that the panel slept; don't chase the
blank flag.

## Dependency order

```
A1 ─┬─► B1 ─► B3 (done) ─► B2 (scrollback, open)
    └─► (A2 ─► A3 in a7s-cyberdeck, parallel)
C2        ── ✅ done (Track C closed)
D2        ── independent (D1, D3, F done)
E (cutover) ── LAST; needs A1+B1, C*, and a green on-glass pass
```

## Immediate next actions (this repo, deck-independent)
1. ~~**B2 scrollback**~~ — ✅ done 2026-07-28.
2. **On-glass pass** for settings + screensaver + BG jobs, the editor, the boot
   splash and the new CONTROLS toggles, then **E**.

Cadence (unchanged): tests + ruff + preview per step; batch ONE on-glass confirm
per chunk; keep Textual bootable until E signs off. **On-glass gotchas:** fb0
persists last frame (repaint on exit); high-frequency partial-width blits wedge
the fbtft kernel — keep frequent repaints full-width (see
`error:fbtft-partial-blit-wedge`).
