# fb HMI — next-session plan (Phase 4–5 handoff)

Continue the direct-framebuffer HMI that replaces fbterm/Textual. Phases 1–3
are committed and **confirmed on glass** (taps, calibration, buttons, nav).
**Read `docs/fb-hmi.md` first** (architecture + locked decisions). Do not
re-derive.

## State (as of commit a1b1590 on branch `perf/no-scroll-spi-panel`)

- **Engine (milestone 1):** `src/fb/framebuffer.py` (`FrameBuffer`: sysfs
  geometry, `blit_full`, `blit_rect`, `unblank()`), `src/fb/canvas.py`
  (`Canvas`: Pillow surface, `fill_rect`, `paste`, `to_rgb565(box)`).
- **Config (Phase 1):** `src/fb/models.py` — `ScreenDef`/`RegionDef` pydantic,
  multi-pass anchor resolution (`below/above/left/right`; int pins an edge,
  id places against a sibling). `src/fb/colors.py` — `resolve_color`,
  `ColorStore` (`fb-colors.json` over Duotone Dark defaults; unknown → black).
  `src/fb/loader.py` — `load_screen(path)` returns a fully resolved ScreenDef.
- **Compositor (Phase 2A):** `src/fb/compositor.py` — `render(screen)` full
  frame; `render_region(screen, id)` dirty-rect repaint (overlaps + clipping
  correct). Fills work on glass; `image` regions are size-validated pastes,
  **not yet proven on the panel**.
- **Input (Phase 2B):** `src/fb/input.py` — devices **by name**
  (`ADS7846 Touchscreen`, `a7s-deck-buttons`), touchd calibration model against
  the same `/etc/cyberdeck/touch-cal.json`, tap-on-release → `TouchTap`,
  buttons → `ButtonPress(up/down/enter/esc)`, `poll(timeout)`, pure `hit_test`.
- **Runtime (Phase 3):** `src/fb/runtime.py` — poll → dispatch → `unblank`;
  `screen:<name>` navigation + history (esc), up/down amber focus ring, enter
  activates. Entrypoint `python -m src.fb.runtime --screen screens/menu.yaml`.
- **Screens:** `screens/menu.yaml` + 4 placeholder targets (fills only).
- **Preview:** `deploy/fb_preview.py` — ASCII-render any screen YAML through
  the real Compositor. ALWAYS preview before deploying; `fb0 memory ≠ glass`.
- **Tests:** 83 fb tests across `tests/test_fb_{models,compositor,input,runtime}.py`.
- **NOT built:** text rendering, live data bindings, real screens, idle/Jack
  screen, service cutover. That is this plan.

## Deck + workflow cheatsheet

- **Deck:** `root@192.168.220.239` (host `a7s`), ed25519 key authorised
  (BatchMode works). Code at `/opt/cyberdeck-tui`, venv `.venv` (py3.13.5,
  Pillow 12.3, numpy 2.5). Panel **320×240, stride 640, RGB565**.
- **evdev on deck:** the venv CANNOT pip-build evdev (no headers). System
  `python3-evdev` 1.9.1 is symlinked in:
  `.venv/lib/python3.13/site-packages/evdev -> /usr/lib/python3/dist-packages/evdev`.
  Same trick for any C extension the venv needs.
- **Deploy:** `scp src/fb/*.py root@…:/opt/cyberdeck-tui/src/fb/` and
  `scp screens/*.yaml root@…:/opt/cyberdeck-tui/screens/`.
- **Run the HMI on the panel** (fbterm/Textual must be down):
  ```sh
  ssh root@192.168.220.239 'systemctl stop cyberdeck-tui.service fbrun 2>/dev/null; \
    for v in /sys/class/vtconsole/vtcon*; do case "$(cat $v/name 2>/dev/null)" in \
      *rame*buffer*) echo 0 > "$v/bind";; esac; done; \
    systemd-run --unit=fbrun --collect -p WorkingDirectory=/opt/cyberdeck-tui \
      /opt/cyberdeck-tui/.venv/bin/python -u -m src.fb.runtime --screen screens/menu.yaml'
  # logs: journalctl -u fbrun -n 20 --no-pager -o cat
  # restore Textual: systemctl stop fbrun && systemctl start cyberdeck-tui
  ```
- **Verify layouts** with `python -m deploy.fb_preview screens/<x>.yaml` BEFORE
  deploying; then ask the user to confirm on-panel (can't read the glass).
- **Tests:** `.venv/bin/python -m pytest -q`. **Ruff:** prefix
  `RUFF_CACHE_DIR=/tmp/claude-1000/ruffcache` (repo `.ruff_cache` is root-owned).
  Pre-existing failure `test_dns_and_nettools_present` is unrelated — ignore.
- **Commits:** NO AI attribution / Co-Authored-By (hard user rule).

## Plan (phases; fan out with subagents where marked ∥)

### Phase 4a — Text regions (serial; this is the load-bearing new design).
Real screens are useless without text. Extend the schema per the
extensibility rule in `docs/fb-hmi.md` (new optional field, shape unchanged):
- `models.py`: `text: dict | None` on RegionDef —
  `{value: str, color: name|hex = "text", size: int = 14, align: left|center|right = "left", valign: top|middle|bottom = "middle"}`.
  Content rule becomes: at most one of fill/image; `text` may COMBINE with
  `fill` (label on a tile) or stand alone on transparent.
- `compositor.py`: draw via `ImageDraw.text` after fill/image. Font: try
  `ImageFont.truetype` on DejaVuSans (verify the deck path —
  `fc-list | grep -i dejavu`; Armbian trixie should have fonts-dejavu-core;
  if absent, `apt install fonts-dejavu-core` or ship a TTF under `assets/fonts/`),
  fall back to `ImageFont.load_default(size)`. Cache fonts by size. Clip text
  to the region box (draw into a region-sized temp image if needed).
- Update `screens/*.yaml`: tile labels on menu (EXPLORE/NETWORK/CONTROLS/
  SETTINGS), titles on the placeholders. Preview, deploy, user eyeball.
- Gate: tests (text pixel probes — assert SOME non-fill pixels in the box, not
  glyph shapes), ruff, on-glass check.

### Phase 4b — Live data bindings + refresh (serial, builds on 4a).
- Schema: `text.value` supports `{binding}` placeholders, plus optional
  `refresh: <seconds>` on the region.
- `runtime.py`: a `providers: dict[str, Callable[[], str]]` registry; on each
  loop tick, re-evaluate due bindings and `render_region` only regions whose
  rendered value changed (dirty-rect discipline — the SPI bus is the budget).
- First providers from the existing service layer **unchanged**: clock,
  battery %, SSID/IP (`src/services/netinfo.py`), CPU/mem
  (`src/services/system_stats.py`). A live statusbar on `menu.yaml` is the
  acceptance test.
- Gate: tests with fake providers/clock; on-glass: clock ticks, no flicker.

### Phase 4c — Image regions on glass (small, serial; can ride along with 4b).
- `assets/jack.png` exists (from `extract_jack.py`). Add an exact-size image
  region to a screen (or a boot splash screen), deploy, confirm the paste
  renders correctly on the panel end to end.

### Phase 4d — Port the real screens (∥ one agent per screen, after 4a+4b).
Reuse the service layer unchanged; regions + bindings only. Suggested split:
- **statusbar** (shared include or per-screen copy: clock, battery, net, jobs)
- **menu** (final tile art/labels)
- **tools/explore** (toolkit list → tap targets; capture output can stay
  Textual until Phase 5 — don't boil the ocean; scrolling text regions are a
  later content type)
- **network** (netinfo values, tap-to-copy can wait)
- **controls** (quick_controls toggles → non-screen actions via `on_action`)
- **settings** (theme/colors via `ColorStore`, brightness via backlight service)
Each agent: YAML + providers + tests + `fb_preview` ASCII in its report. The
orchestrator deploys and batches ONE user on-glass check for the lot.
- **Idle/Jack:** after N min without input, hand the loop to the `fb_matrix`
  rain (import its renderer, don't shell out); any event returns to the last
  screen. `unblank()` must keep ticking during idle.

### Phase 5 — Cut over (serial, needs user).
- A real unit: `fb-hmi.service` (WorkingDirectory=/opt/cyberdeck-tui, the venv
  python, `-m src.fb.runtime`, Restart=on-failure) enabled in place of
  `cyberdeck-tui.service` (keep the Textual unit present + disabled as the
  documented fallback). Kill the vtcon rebind race: unbind fbcon in
  ExecStartPre.
- Reboot test with user watching: boots into the HMI, input works, idle → Jack.
- Update `deploy/README.md` + memory; retire fbterm bits from the boot path.

## Suggested orchestration
4a solo → 4b solo (4c alongside) → barrier → 4d fan-out (∥ per screen) →
Phase 5 solo. Every phase: tests + ruff + ASCII preview + one batched user
on-glass confirm. Keep Textual bootable until Phase 5 signs off.
