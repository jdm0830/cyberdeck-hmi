# fb HMI — the terminal / "run" problem (handoff)

**Read `docs/fb-hmi.md` (architecture + locked decisions) and
`.claude/.../memory/fb-hmi-pagination.md` + `fb-hmi-icons.md` first.** This doc
is specifically about the next chunk: **running tools / giving the HMI a
terminal**, because fbterm is a dead end and every tool `RUN` / interactive
action is currently a stub.

## Where we are (context for a fresh session)

Phase 4 of the direct-`/dev/fb0` HMI is **done and merged to `main`** — PR #2
(`perf/no-scroll-spi-panel` → `main`, merge `8a1adcb`); the branch is deleted and
new work starts from `origin/main`. The HMI is a real, navigable UI on glass:

- `src/fb/layout.py` — single geometry source (base→derived tokens, `$TOKEN`
  substitution in YAML, shared `chrome()` root/standard/nav). **Every screen
  recomputes from one token.**
- `src/fb/{framebuffer,canvas,compositor}.py` — fb0 owner, Pillow surface,
  region compositor. `Compositor` draws `fill` / `image` / **`text`** (monospace
  DejaVuSans, per-size font cache, alpha-composited & clipped) / **`icon`**
  (shareware pixel-art) and `render_region` dirty-rect blits.
- `src/fb/runtime.py` — the loop: load → expand → render → poll input →
  dispatch. Actions: `screen:X`, `back`, `page:*`, `cat:*`, `tool:*`, `pow:*`,
  `clip:*`, and **everything else falls through to `on_action` (None on deck →
  just logged)**. Live bindings + icon animation on `tick()`.
- `src/fb/{paginate,catalog,panels,modal,bindings,providers,icons}.py` +
  `screens/*.yaml` — grids, drill-down, service panels, the modal dialog, live
  status bar, icons.

**199 fb tests pass.** Deck confirmed on glass (green shareware UI, animated RSS
status icon, dynamic status bar).

## The problem

The whole point of the fb HMI was to **stop using fbterm** (it only renders bold
ANSI-8 colour, wedges in `fb_deferred_io_mkwrite` under repaint, and forces a
separate terminal stack — see `memory/task-fix-spi-display-driver.md` and
`deck-display-touch.md`). So we **cannot** "hand off to fbterm" to run a tool.

But tools are the point of the device. Right now:
- **Capture tools** (`toolkit.cap`, `terminal=False`) run to completion and
  produce finite text — on the Textual side these render in a linkified
  `CommandOutputScreen`. On the fb HMI **there is no equivalent yet** (the tool
  detail screen's `RUN` fires `run:<cat>:<tool>` → `on_action` → logged).
- **Interactive tools** (`toolkit.term`, `terminal=True` — htop, vim, nmtui,
  msfconsole…) need a real tty. The Textual `TerminalScreen` does
  `app.suspend()` to hand the tty to the child; that only works when a terminal
  owns the console (fbterm) and raises `SuspendNotSupported` headless. **The fb
  HMI owns `/dev/fb0` directly — there is no tty to hand over.**

## What the user wants

> "build our own simple terminal library that works with our HMI, or a sort of
> iframe to ssh with the consistent back button etc."

Both framings converge on the **same mechanism**: because the HMI owns the
framebuffer and the input devices, a terminal must be a **first-class HMI
screen/mode** — we render the terminal ourselves, framed by the usual chrome
(bottom-bar Back to kill/detach and return). The "iframe to ssh" is just this
mechanism with the child command being `ssh <host>` or a login shell instead of
a single tool.

## Recommended architecture — a PTY-backed VT emulator screen

```
 spawn tool/shell in a PTY  ──stdout──▶  VT parser (pyte)  ──▶  screen buffer
        ▲                                                        (cells: char + fg/bg/attrs)
        │ stdin (bytes)                                                   │
   input layer (evdev)  ◀── on-screen kbd / USB kbd                       ▼
                                                        Compositor: draw the cell grid
                                                        with the monospace font we already
                                                        have, inside a content region, with
                                                        chrome (Back = kill + pop).
```

- **PTY + child**: `pty.openpty()` / `pty.fork()` or `ptyprocess`; run the
  tool's `exec` (unwrap `bash -c "…"` like `catalog._clean_command`) or a shell.
  Reuse `src/services/process_runner.py` where it fits.
- **VT emulator**: use **`pyte`** (pure-Python, so it installs in the deck venv
  without a compiler — the evdev-style C-ext problem does NOT apply). `pyte`
  keeps a `Screen`/`HistoryScreen` of cells with fg/bg/bold/reverse; feed it the
  PTY output, then render `screen.buffer` to the framebuffer. This is the
  "simple library" — pyte for VT state, **our** compositor for pixels. Do NOT
  write a VT parser by hand.
  - Not yet installed: `~/.venv/bin/pip install pyte` on the deck (and add to
    `pyproject.toml`). Confirm it imports in the deck venv first.
- **Rendering**: extend the compositor (or a dedicated `src/fb/terminal.py`
  renderer) to paint a grid of character cells. Panel is 320×240; at ~6×12 px
  cells that's ~53×20 (the same grid the old fbterm/emulator used — see
  `memory/deck-emulator-2in8.md`). Only repaint dirty cells/rows (SPI is the
  budget — same discipline as `render_region`). A monospace font + our RGB565
  path already exist.
- **Chrome**: host it as a screen kind (or an overlay) with the bottom-bar
  **Back** = send SIGTERM/close the PTY and pop to the previous screen. This is
  the "consistent back button" the user asked for. Possibly a thin title too.
  *(Built, plus a **BG** button beside it — see "Backgrounding" below.)*
- **Wire `run:<cat>:<tool>`** in `runtime.dispatch` to open this terminal screen
  with the tool's command (mirror how `cat:`/`tool:` open built screens).

## The hard open questions (decide with the user)

> **Resolved since this was written** (see `docs/fb-roadmap.md` for the current
> state): Q1 both ways — evdev keyboards reach the PTY via `src/fb/input.py`, and
> `src/fb/editline.py` is the on-screen keyboard. Q3 (scrollback) is still open.

1. **Keyboard input — the biggest one.** The fb input layer
   (`src/fb/input.py`) currently emits **only** `TouchTap` + `ButtonPress`
   (up/down/enter/esc) from the 4-key `a7s-deck-buttons` device. **There is no
   text-key input path.** A terminal needs one of:
   - **Physical USB keyboard** via evdev: open the keyboard device, map
     keycodes→bytes (incl. ctrl/esc/arrows→escape seqs), write to the PTY. Best
     if a keyboard is attached. (The old fbterm read the keyboard; the input
     capability exists on the deck.)
   - **On-screen touch keyboard**: render a keyboard, taps→bytes. Needed for
     no-keyboard use. More work; small keys on 320px.
   - **Output-mostly**: many tools are capture-type (no input) or need only
     q/arrows. Could ship capture-view first (no keyboard) and add interactive
     input later.
   → **Recommend: start with capture-view (no keyboard) to prove the VT render
   path, then add USB-keyboard evdev input, then an on-screen keyboard.**
2. **Capture vs interactive.** Fastest win: render **capture** tools
   (`terminal=False`, finite output) in a scrollable VT/text screen — no PTY
   interactivity needed, just run and show output (paginate/scroll with the
   bottom bar, reuse the grid/scroll ideas). The `toolkit.cap` set + the
   Textual `CommandOutputScreen` (`src/screens/command_output.py`,
   linkified/tidied output) are the reference for what "good output" looks like.
3. **Scrolling.** The user deferred a scrolling test earlier ("not right now").
   A terminal needs scrollback; the HMI has no scroll primitive yet (we
   paginate). `pyte.HistoryScreen` gives scrollback; decide touch-drag vs
   button paging to move through it.
4. **SPI performance.** A full-screen character grid repainting every frame is
   exactly what wedged fbterm. Repaint **only dirty cells/rows**; batch a frame
   per PTY read, not per byte. Measure on glass (`deploy/fb_timing.py` style).
5. **Exit/lifecycle.** Back must reliably SIGTERM/kill the child, drain the PTY,
   restore the previous screen, and re-arm the HMI input loop.

## Backgrounding (built)

Back kills, which made the panel a hostage to any slow tool. The bottom bar now
also has **BG** (soft-key 1 does the same): the `TerminalController` stays alive
with `visible = False`, so `Runtime._pump_background` keeps reading its PTY and
advancing the pyte screen off-panel while the user navigates elsewhere.

- `Runtime.background` maps a **job id** (not a pid — a finished job outlives its
  pid and stays readable) to the controller; `MAX_BACKGROUND` caps it at 4,
  because each holds a PTY fd.
- The Jobs settings page merges those with the `run_detached` registry. Tapping a
  detached run fires `set:jobs:open:<id>` → `TerminalController.redraw()`, a full
  repaint of frame + every row from the emulator's current state.
- `pump()` is the same call in both states; only the blit is skipped when hidden,
  so a reattach can never show a stale screen.

## Reuse / references

- Rendering & fonts: `src/fb/compositor.py` (`_paint_text`, font cache),
  `src/fb/canvas.py`.
- Loop & dispatch: `src/fb/runtime.py` (add a terminal screen + `run:` action;
  `_show_built` pattern for opening dynamic screens; history restores built
  screens so a terminal frames cleanly with Back).
- Tool data & command shape: `src/toolkit.py` (`cap`/`term`, `terminal=`),
  `src/fb/catalog.py` (`_clean_command`, tool lookup).
- Old interactive path (what we're replacing): `src/screens/terminal.py`
  (`app.suspend()` handoff, `SuspendNotSupported`).
- Old capture path (what "good output" looks like):
  `src/screens/command_output.py`.
- Process spawning: `src/services/process_runner.py`.
- The old fbterm pty bridge (touch→SGR, keyboard in) for how input/pty was
  wired before: `deploy/cyberdeck_touchd.py`.

## Deck + workflow cheatsheet

- **Deck:** `root@192.168.220.151` (host `a7s`), ed25519 key (BatchMode works).
  Code at `/opt/cyberdeck-tui`, venv `.venv` (py3.13, Pillow, numpy). Panel
  **320×240, stride 640, RGB565**. `fb0 memory ≠ glass` — never validate the
  panel by reading fb0 over SSH; only the user's eyes are ground truth.
- **evdev/C-exts:** deck venv can't build C extensions;
  `python3-evdev` is symlinked into site-packages. **pyte is pure-Python** so it
  pip-installs fine — but confirm before relying on it.
- **Deploy:** `scp src/fb/*.py root@…:/opt/cyberdeck-tui/src/fb/` and
  `scp screens/*.yaml …/screens/`.
- **Run the HMI** (fbterm/Textual must be down; unbind fbcon):
  ```sh
  ssh root@192.168.220.151 'systemctl stop cyberdeck-tui.service fbrun 2>/dev/null; \
    for v in /sys/class/vtconsole/vtcon*; do case "$(cat $v/name 2>/dev/null)" in \
      *rame*buffer*) echo 0 > "$v/bind";; esac; done; \
    systemd-run --unit=fbrun --collect -p WorkingDirectory=/opt/cyberdeck-tui \
      /opt/cyberdeck-tui/.venv/bin/python -u -m src.fb.runtime --screen screens/menu.yaml'
  # logs: journalctl -u fbrun -n 20 --no-pager -o cat
  # restore Textual: systemctl stop fbrun && systemctl start cyberdeck-tui
  ```
- **Preview a screen** (no deck): `python -m deploy.fb_preview screens/<x>.yaml`
  (`--page N` for grids). `fb0 memory ≠ glass`, so always eyeball on-panel too.
- **Tests:** `.venv/bin/python -m pytest -q`. **Ruff:** prefix
  `RUFF_CACHE_DIR=/tmp/claude-1000/ruffcache` (repo `.ruff_cache` is root-owned).
  Pre-existing failure `test_dns_and_nettools_present` is unrelated — ignore.
- **Commits: NO AI attribution / Co-Authored-By (hard user rule).**
- Preview drawn icons / animations by rendering to PNG/GIF and `SendUserFile` —
  the user is particular about the look and reacts on sight (worth it).

## Suggested first milestones

1. **VT render path (no input):** add `src/fb/terminal.py` — pyte `Screen`,
   feed it fixed bytes, render the cell grid via the compositor into a content
   region with chrome. Unit-test the cell→pixel mapping. Prove on glass with a
   canned capture (e.g. `ip -br addr`).
2. **Capture tools end-to-end:** wire `run:<cat>:<tool>` for `terminal=False`
   tools → spawn, feed PTY output into the pyte screen, Back kills + pops.
3. **Keyboard input:** evdev keyboard → PTY stdin (ctrl/esc/arrows); then an
   interactive tool (htop) as the acceptance test.
4. **On-screen keyboard** (if no physical keyboard) + scrollback.
5. **"ssh iframe":** same screen with `ssh <host>` as the command; Back ends the
   session.

Keep Textual bootable (`systemctl start cyberdeck-tui`) as the fallback until
the terminal is real.
