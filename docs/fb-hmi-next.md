# fb HMI — next-session plan (subagent handoff)

Resume building the direct-framebuffer HMI that replaces fbterm/Textual. Milestone 1
(engine + demos) is committed. This is the plan for milestones 2–5. **Read
`docs/fb-hmi.md` first** (architecture + locked decisions). Do not re-derive.

## State (as of commit 7db0b06 on branch `perf/no-scroll-spi-panel`)

- **Engine DONE, committed:** `src/fb/framebuffer.py` (`FrameBuffer`: sysfs geometry,
  `blit_full`, `blit_rect` dirty-rect, `unblank()`), `src/fb/canvas.py` (`Canvas`:
  Pillow surface, `to_rgb565(box)`). Proven: ~1.5ms full render, µs writes (SPI
  flush is async), 60fps partial animation.
- **Demos, committed:** `deploy/fb_timing.py`, `fb_anim.py`, `fb_matrix.py`
  (Matrix rain through the Jack cutout — the optional screensaver/boot image),
  `extract_jack.py` (logo → `assets/jack.png`).
- **Decisions locked:** YAML region configs; absolute px **+ optional anchors**;
  **replace Textual** once the HMI is usable (Textual `cyberdeck-tui.service`
  stays the working fallback until then).
- **NOT built yet:** models, loader, colors, compositor, input, runtime, real
  screens. That is this plan.

## Deck + workflow cheatsheet (a fresh agent needs these)

- **Deck:** `root@192.168.220.239` (host `a7s`), ed25519 key authorised (BatchMode
  works). Code at `/opt/cyberdeck-tui`, venv `.venv` (Pillow 12.3, numpy 2.5,
  Textual 8.2). Panel **320×240, stride 640, RGB565**.
- **Deploy a file:** `scp <f> root@192.168.220.239:/opt/cyberdeck-tui/<f>`.
- **Run an fb program on the panel** (fbterm can't be up):
  ```sh
  ssh root@192.168.220.239 'systemctl stop cyberdeck-tui.service; \
    for v in /sys/class/vtconsole/vtcon*; do case "$(cat $v/name 2>/dev/null)" in \
      *rame*buffer*) echo 0 > "$v/bind";; esac; done; \
    systemd-run --unit=fbrun --collect /opt/cyberdeck-tui/.venv/bin/python -u <script>'
  # read output: journalctl -u fbrun -n 20 --no-pager -o cat
  ```
  Always call `fb.unblank()` in the loop (console blank timer powers the panel down).
- **Can't read the glass over SSH.** Verify layouts/masks with an **ASCII preview**
  (downsample the mask/canvas to `#`/`.`) BEFORE deploying; then ask the user to
  confirm on-panel. `fb0 memory ≠ glass`.
- **Tests:** `.venv/bin/python -m pytest -q`. **Ruff:** prefix
  `RUFF_CACHE_DIR=/tmp/claude-1000/ruffcache` (repo `.ruff_cache` is root-owned).
  Pre-existing failure `test_dns_and_nettools_present` is unrelated — ignore.
- **Commits:** NO AI attribution / Co-Authored-By (hard user rule). Restore the
  Textual UI anytime: `systemctl start cyberdeck-tui`.

## Plan (phases; fan out with subagents where marked ∥)

### Phase 1 — Foundation (models/loader/colors). One agent, serial.
Depends on nothing new. Deliver + unit tests (no deck needed).
- `src/fb/models.py` — pydantic `RegionDef` (id, `rect: [x,y,w,h] | None`,
  `anchor: dict | None`, `z=0`, `fill: str | None`, `image: str | None`,
  `touch: dict | None`) and `ScreenDef` (id, `size=[320,240]`, background, regions).
  Validators: exactly one of rect/anchor; `resolve()` turns anchors into rects
  using sibling ids + screen size; fill XOR image (or neither = transparent).
- `src/fb/colors.py` — `resolve_color(name_or_hex, prefs) -> (r,g,b)`; named colours
  from a small prefs store (mirror `src/services/theme_prefs.py`); `#rrggbb`
  inline; unknown → black.
- `src/fb/loader.py` — `load_screen(path) -> ScreenDef` (yaml.safe_load →
  `ScreenDef.model_validate`).
- `screens/menu.yaml` — a starter screen (statusbar + a few fill tiles w/ touch).
- `tests/test_fb_models.py` — rect/anchor resolution, fill/image XOR, color resolve.
- Gate: tests green, ruff clean.

### Phase 2 — Compositor + Input (∥ two agents after Phase 1 barrier).
- **Agent A — `src/fb/compositor.py`:** `Compositor(fb)` holds a `Canvas`;
  `render(screen)` = background fill then regions by `z` (fills now; image = paste,
  size-validated); `render_region(region)` re-paints one region and `blit_rect`s
  only its box (dirty update). Uses FrameBuffer/Canvas/colors/models.
- **Agent B — `src/fb/input.py`:** `InputReader` over evdev: touch =
  `ADS7846 Touchscreen` (apply the same calibration model as
  `deploy/cyberdeck_touchd.py` / `/etc/cyberdeck/touch-cal.json`), buttons =
  `a7s-deck-buttons` (uinput keys UP/DOWN/ENTER/ESC via `deck-input.service`).
  Yield unified events; `hit_test(screen, x, y) -> region|None` (topmost with a
  `touch` action). Selectable devices by name (indices vary).
- Both have unit tests (mock evdev / synthetic screens). No deck needed to unit-test.

### Phase 3 — Runtime + first screen on glass (serial, needs deck + user eyes).
- `src/fb/runtime.py` — loop: load screen → `compositor.render` → poll input →
  dispatch (`screen:X` loads+renders next; other actions → callback) → `unblank`
  each tick. A `--screen screens/menu.yaml` entrypoint.
- ASCII-preview `menu.yaml`, deploy, run on the panel, have the **user confirm**
  taps/buttons navigate. Iterate spacing in pixels (panel is 320×240; no 45×17
  grid here).

### Phase 4 — Image regions + port screens (∥ per-screen agents).
- Confirm image-region paste + size validation end to end.
- Port existing screens to region YAML, **reusing the service layer unchanged**
  (netinfo, toolkit, clipboard, system_stats, power, network_modes, quick_controls,
  install). One agent per screen (menu, status bar, tools/explore, settings, net
  modes, controls). Wire Jack (`fb_matrix`) as the idle/boot screen.

### Phase 5 — Cut over.
- Point the launcher/service at the fb runtime; retire the Textual path once parity
  is reached. Keep the interim green Textual theme reachable until then.

## Suggested orchestration
Phase 1 solo → barrier → Phase 2 (2 agents ∥) → barrier → Phase 3 solo (deck) →
Phase 4 (fan out per screen) → Phase 5 solo. Each phase: tests + ruff + (if
on-panel) an ASCII preview then a user on-glass check. Keep Textual bootable
throughout.
