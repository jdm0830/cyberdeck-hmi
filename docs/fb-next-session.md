# fb HMI — next session

Start here. `docs/fb-roadmap.md` is the track-by-track status; this is the
working queue and the context you'd otherwise have to re-derive.

## Where things stand (2026-07-26)

The deck **boots into the fb HMI**. `deploy/fb-hmi.service` is installed and
enabled on `root@192.168.220.151`; `cyberdeck-tui.service` is disabled with its
file kept as the fallback. Confirmed on glass: the HMI comes up, and the idle
screensaver trips and renders (D1 signed off by the user).

Everything through Track F is built: screens, terminal, input (A1–A3), deck
actions, Bluetooth, all 8 settings pages, the screensaver, and backgroundable
tool runs. Branch `perf/no-scroll-spi-panel`, PR #2.

**Last session closed the whole previous queue** — the terminal Esc bug, the
command editor (with B3, the on-screen keyboard) and the boot splash. All three
are code-complete and tested; **none of them has been seen on glass.**

## 1. The on-glass pass — this is the queue now

Nothing below is a bug; it is all "built but never touched by a human on the
actual panel". That backlog is now big enough to be the risk.

**Not yet confirmed on glass:** the settings pages, theme recolour, the BG/reattach
flow, **the command editor**, **the boot splash**, and **Esc-backs-out-of-the-
terminal**. Worth one deliberate deploy-and-drive session.

Things to actually check, in the order they'll bite:

- **Boot splash** — reboot and watch. It should rain for ~2s then land on the
  menu with no black frame between. Any button press should cut it short. If the
  panel instead wedges, suspect the pacing: see the note in `play_boot_splash`
  about `InputReader.poll` returning instantly with no devices registered.
- **The on-screen keyboard's key size.** 31×27 px is about 5.5 mm × 4.8 mm on the
  2.8" panel. It is navigable by joystick regardless, but if fingers can't hit it
  reliably the fix is fewer, larger keys per row — not a calibration hunt.
- **Esc in the terminal** with the BT keyboard: bare Esc backs out, `Ctrl+[`
  reaches vim. The bottom bar says so (`terminal.KEY_HINT`).
- **The editor's Jack/theme colours** under a non-default palette.

## 2. Still open from the roadmap

- **C2 — controls toggles.** The last surface in the HMI that only logs.
  `panels.controls_screen` already shows live radio state; `ctl:*` has no
  dispatch branch. Needs a confirm for the ones that can drop the deck's own
  link (Wi-Fi, airplane).
- **B2 — terminal scrollback** (`pyte.HistoryScreen`). The last piece of Track B.
- **E2 — reboot test.** Boot-start is configured but has never been proven by an
  actual reboot with someone watching the panel. The boot splash gives this a
  second reason to happen.
- **E3 — retire fbterm** from the boot path; update `deploy/README.md`.

## 3. Worth doing, not urgent

- **A command-history page.** `src/services/command_history.py` remembers the
  last line per tool, and nothing in the UI can see or clear it. It names hosts
  you scanned, so a "forget" button is the decent thing to build.
- **Argument presets.** The editor makes a repeat scan one press; what it doesn't
  do is offer *several* remembered lines per tool. The store is a dict keyed by
  `<cat>:<tool>` — widening the value to a small list is the obvious next step
  if the single slot turns out to be the wrong shape in practice.
- **`ed:del`** is dispatched but has no key on the panel (only the keyboard's
  Delete reaches it). Harmless; add a key if a layer ever gains room.

## 4. Known-external, not ours

- **`deck-input.service` ordering cycle.** It declares both
  `WantedBy=multi-user.target` and `After=multi-user.target`, so systemd drops a
  job every boot — **buttons/joystick do not auto-start**. `fb-hmi.service`
  dodges it (`Wants=` with no `After=`), but the daemon itself still needs
  `After=multi-user.target` → `basic.target`. The file belongs to
  **a7s-cyberdeck**; the user has not authorised editing it. *(This is also why
  the boot splash must not rely on the input reader to pace its frames.)*
- **AIC8800 BT/WiFi combo radio hard-hangs the deck.** Confirmed on a held
  BT-keyboard key. Not the fb path — the HMI survives 183k synthetic nav
  events/s. Tracked separately.

## 5. Gotchas that will cost you an hour otherwise

- **A dark panel means nothing is running, not that the panel slept.**
  `FBIOBLANK` returns `EINVAL` on this driver and `/sys/class/graphics/fb0/blank`
  sits at `4` forever, yet direct writes paint fine. `FrameBuffer.unblank()`
  suppresses the `OSError`, so the failure is invisible.
- **An enabled-but-inactive unit after boot = a systemd ordering cycle.** Check
  `journalctl -b | grep -i "ordering cycle"` *first*.
- **`fb0` memory ≠ glass.** Reading back `/dev/fb0` proves you drew, never that
  the user can see it. Render previews to PNG and ask.
- **High-frequency partial-width blits wedge the fbtft kernel.** Keep frequent
  repaints full-width; see `error:fbtft-partial-blit-wedge`. Both new repaint
  paths obey this — the editor's field band spans the full panel width for
  exactly this reason, and the splash blits whole frames.
- **The dev box has no DejaVu at the Debian path.** `_load_font`/`_load_mono` now
  fall back through `fc-match`, so previews render the symbol glyphs (`⌫`, `☂`)
  rather than identical tofu boxes. If a preview shows boxes, fontconfig failed —
  the deck itself is fine.
- The deck's IP has moved three times (.196 → .239 → .151). Confirm it before a
  deploy session.
- Deploy: `git archive HEAD | ssh root@192.168.220.151 'tar -x -C /opt/cyberdeck-tui'`,
  then `systemctl restart fb-hmi.service`.
- Ruff needs `RUFF_CACHE_DIR=/tmp/...` (repo `.ruff_cache` is root-owned).
  `tests/test_install_wizard.py::test_dns_and_nettools_present` fails for
  unrelated reasons — ignore it.
- **No AI attribution in commit messages** (hard user rule).
