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
tool runs. **All of it is merged to `main`** (PR #2, merge `8a1adcb`).

**Branch per unit of work from here.** PR #2 ran long enough to accumulate the
whole HMI; the next change starts from `origin/main` and opens its own PR rather
than reopening that one.

**The previous queue is closed and merged** — the terminal Esc bug, the command
editor (with B3, the on-screen keyboard) and the boot splash. A crash caught that
work mid-refactor: the field had become one region per row (`row_id()`), four
tests still asked for the old single `ed-text` region, and the recovery was
entirely on the test side. Green at `b0359d6`, 763 passing.

`main` is **deployed to the deck and running** (`fb-hmi.service` active). The
splash fires on service start — the log line to look for is
`boot splash: mode=skull 2.0s` — and it does not wedge the panel.

## 1. The on-glass pass — this is the queue now

Nothing below is a bug; it is all "built but never touched by a human on the
actual panel". That backlog is now big enough to be the risk.

**Not yet confirmed on glass:** the settings pages, theme recolour, the BG/reattach
flow, **the command editor**, and **Esc-backs-out-of-the-terminal**. Worth one
deliberate deploy-and-drive session. The buttons and joystick themselves are
confirmed working, so it can be driven without the touchscreen.

Things to actually check, in the order they'll bite:

- **Boot splash** — it runs and doesn't hang the service, but *how it looks* is
  unverified. Restart the unit and watch: it should rain for ~2s then land on the
  menu with no black frame between, and any button press should cut it short.
- **The on-screen keyboard's key size.** 31×27 px is about 5.5 mm × 4.8 mm on the
  2.8" panel. It is navigable by joystick regardless, but if fingers can't hit it
  reliably the fix is fewer, larger keys per row — not a calibration hunt.
- **Esc in the terminal** with the BT keyboard: bare Esc backs out, `Ctrl+[`
  reaches vim. The bottom bar says so (`terminal.KEY_HINT`).
- **The editor's Jack/theme colours** under a non-default palette.
- **The CONTROLS toggles.** Bluetooth first — it's the one that can't strand the
  deck. Wi-Fi and airplane confirm before they fire, but they *will* drop the SSH
  link you deploy over, so press those with the deck in front of you. Volume
  should raise an "Unavailable" alert, because there's no soundcard.

## 2. Still open from the roadmap

- ~~**C2 — controls toggles.**~~ ✅ done — `panels.ctl_action` +
  `Runtime._confirm_ctl`. Wi-Fi and airplane confirm first (they reach the link
  the deck is administered over); Bluetooth and volume are one tap. **Not yet
  pressed on glass** — it goes on the list below. The toggles were never the
  hard part: `quick_controls.py` had the whole implementation since the TUI
  overhaul (`2646e3f`), and the fb layer already imported it to *read* state.
  - **Volume will alert rather than work: this deck has no soundcard.** That is
    hardware, not wiring — see the roadmap's C2 entry.
  - The old AIC8800 hang came from the original broken driver. The deck now runs
    kernel `6.18.19-edge-sun60iw2` and Bluetooth is stable; `rfkill` toggles were
    verified against the real radios before wiring.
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

- **`deck-input.service` ordering cycle — no longer reproducing.** The unit
  declares both `WantedBy=multi-user.target` and `After=multi-user.target`, which
  cost a session once. As of 2026-07-26 on the deck it comes up clean:
  `deck-input.service` is **active**, `a7s-deck-buttons` enumerates, the HMI logs
  `buttons=True`, and `journalctl -b | grep -ci "ordering cycle"` returns `0`.
  **The buttons and joystick are hooked up and working on glass.** Keep
  `fb-hmi.service` on `Wants=` with no `After=` anyway — it costs nothing and the
  declaration that caused the cycle is still in the file, which belongs to
  **a7s-cyberdeck**. *(Independently, the boot splash still must not rely on the
  input reader to pace its frames: `InputReader.poll` returns instantly when no
  devices are registered.)*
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
