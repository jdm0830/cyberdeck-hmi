# fb HMI — next session

Start here. `docs/fb-roadmap.md` is the track-by-track status; this is the
working queue and the context you'd otherwise have to re-derive.

## Where things stand (2026-07-26)

The deck **boots into the fb HMI**. `deploy/fb-hmi.service` is installed and
enabled on `root@192.168.220.151`; `cyberdeck-tui.service` is disabled with its
file kept as the fallback. Confirmed on glass this session: the HMI comes up,
and **the idle screensaver trips and renders** (D1 signed off by the user).

Everything through Track F is built: screens, terminal, input (A1–A3), deck
actions, Bluetooth, all 8 settings pages, the screensaver, and backgroundable
tool runs. Branch `perf/no-scroll-spi-panel`, PR #2, at `8ff8223`.

**Not yet confirmed on glass:** the settings pages themselves, theme recolour,
and the BG/reattach flow. Worth one deliberate pass.

## 1. BUG — Esc in the terminal types instead of going back

**Reported by the user on glass.** With a real keyboard attached, pressing Esc
inside the HMI terminal sends `\x1b` to the child instead of leaving the
terminal. There is no keyboard-only way out — Back is currently touch, the
controller's B button, or soft-key 0.

This is deliberate today and the comment says so — `src/fb/runtime.py:565`, in
`_handle_terminal` (`src/fb/runtime.py:545`):

```python
elif isinstance(event, Key):
    self.terminal.send(key_to_bytes(event))  # everything (incl. Esc) → PTY
```

`Back` closes the terminal; `Key(esc)` does not. `key_to_bytes` maps `esc` →
`b"\x1b"` via `_NAMED_BYTES` (`src/fb/input.py:261`).

The user's framing: *"that one button we might want to hold onto"* — i.e.
reserve Esc for the HMI rather than pass it through.

**Recommended fix.** Make bare Esc mean Back, and keep a literal ESC reachable:

- `Ctrl+[` **already** produces `0x1b` through the existing code path
  (`ord("[") & 0x1F == 0x1B`, `src/fb/input.py:283-286`) — so nothing new is
  needed to send a real ESC to vim/less/htop. Document it in the terminal's
  bottom-bar hint.
- So: in `_handle_terminal`, treat `Key(keysym="esc", ctrl=False, alt=False)` as
  Back, and let everything else (including `Ctrl+[` and `Alt+…`, which prefixes
  ESC at `input.py:287`) continue to the PTY.

**Alternative if that proves annoying in practice:** double-Esc within ~500ms
backs out, single Esc passes through. More forgiving for heavy vim use, but it
needs a timer in the runtime and it delays every single Esc — try the simple
version first and see whether it actually bites.

Either way: **update the terminal's `thint` text** (`src/fb/terminal.py`,
region `thint`) so the rule is visible on the panel, and add a runtime test
alongside the existing terminal tests in `tests/test_fb_runtime.py`.

## 2. REQUEST — edit a command before running it

Today `run:<cat>:<tool>` goes straight from the tool detail screen to a spawned
PTY: `Runtime._open_terminal` → `command_source` → `catalog.tool_command`
(`src/fb/catalog.py:98`) → `_launch_terminal`. The command is fixed by the
toolkit entry; you cannot add a target, a flag, or an interface.

That makes most of the recon tools much less useful on the device — `nmap` with
no argument, `tcpdump` on the wrong interface.

**Shape of the work:** an edit step between the tool screen and the spawn — a
prefilled command line the user can modify, then Enter/RUN.

- **With a keyboard** this is small: a text region + a cursor, `Key` events
  editing a buffer, Enter spawns. Reuse the terminal's monospace renderer.
- **Without a keyboard** it needs **B3 (the on-screen keyboard)**, which is
  already on the roadmap. These two should be built together — B3's line-entry
  overlay *is* the command editor, and it also covers host/password prompts.
- Consider remembering the last-used argument per tool (a small store next to
  `prefs.json`) so a repeat scan is one tap.

## 3. REQUEST — boot animation

Play the Jack/matrix rain as a splash while the HMI starts, instead of the
panel jumping from black to the menu.

**This is nearly free** — `src/fb/screensaver.py` already has everything:
`RainField` (with `load_jack_mask` for the skull cutout) and a proven
full-frame blit path at a capped frame rate. Sketch:

- In `runtime.main()`, before `runtime.show(entry, push=False)`, run a short
  `RainField` loop (~1.5–2s, `skull` mode) then fall through to the menu.
- Gate it on a pref so it can be turned off — extend
  `ScreensaverConfig`, or add a sibling `BootConfig`, in `src/services/prefs.py`.
  Note `src/models.py` already has an unrelated `SplashConfig`/`BootConfig` for
  the Textual app; don't confuse the two.
- Keep it **interruptible**: any input event should skip straight to the menu.
  Nobody wants to sit through an animation twice.
- Frame budget is not a concern — the rain composes at **177 fps** on this deck
  (measured), and the screensaver runs at a deliberate 10.

## 4. Still open from the roadmap

- **C2 — controls toggles.** The last surface in the HMI that only logs.
  `panels.controls_screen` already shows live radio state; `ctl:*` has no
  dispatch branch. Needs a confirm for the ones that can drop the deck's own
  link (Wi-Fi, airplane).
- **B2 — terminal scrollback** (`pyte.HistoryScreen`).
- **B3 — on-screen keyboard** — see §2, build with the command editor.
- **E2 — reboot test.** Boot-start is configured but has never been proven by an
  actual reboot with someone watching the panel.
- **E3 — retire fbterm** from the boot path; update `deploy/README.md`.

## 5. Known-external, not ours

- **`deck-input.service` ordering cycle.** It declares both
  `WantedBy=multi-user.target` and `After=multi-user.target`, so systemd drops a
  job every boot — **buttons/joystick do not auto-start**. `fb-hmi.service`
  dodges it (`Wants=` with no `After=`), but the daemon itself still needs
  `After=multi-user.target` → `basic.target`. The file belongs to
  **a7s-cyberdeck**; the user has not authorised editing it.
- **AIC8800 BT/WiFi combo radio hard-hangs the deck.** Confirmed again this
  session (a held BT-keyboard key). Not the fb path — the HMI survives 183k
  synthetic nav events/s. Tracked separately.

## 6. Gotchas that will cost you an hour otherwise

- **A dark panel means nothing is running, not that the panel slept.**
  `FBIOBLANK` returns `EINVAL` on this driver and `/sys/class/graphics/fb0/blank`
  sits at `4` forever, yet direct writes paint fine. `FrameBuffer.unblank()`
  suppresses the `OSError`, so the failure is invisible.
- **An enabled-but-inactive unit after boot = a systemd ordering cycle.** Check
  `journalctl -b | grep -i "ordering cycle"` *first*.
- **`fb0` memory ≠ glass.** Reading back `/dev/fb0` proves you drew, never that
  the user can see it. Render previews to PNG and ask.
- **High-frequency partial-width blits wedge the fbtft kernel.** Keep frequent
  repaints full-width; see `error:fbtft-partial-blit-wedge`.
- The deck's IP has moved three times (.196 → .239 → .151). Confirm it before a
  deploy session.
- Deploy: `git archive HEAD | ssh root@192.168.220.151 'tar -x -C /opt/cyberdeck-tui'`,
  then `systemctl restart fb-hmi.service`.
- Ruff needs `RUFF_CACHE_DIR=/tmp/...` (repo `.ruff_cache` is root-owned).
  `tests/test_install_wizard.py::test_dns_and_nettools_present` fails for
  unrelated reasons — ignore it.
- **No AI attribution in commit messages** (hard user rule).
