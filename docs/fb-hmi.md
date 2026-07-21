# CyberDeck framebuffer HMI — architecture

A config-driven, region-based UI that renders **directly to `/dev/fb0`** (RGB565),
replacing the fbterm/Textual stack. It exists because fbterm can only render 8
bold ANSI colours on this panel, while the panel itself does full colour (proven
by `deploy/fbtest.py`). See `deploy/README.md` → "Colour on the panel".

## Decisions (locked)

- **Config format:** YAML, validated by pydantic models (same pattern as
  `cyberdeck.yaml`). JSON also loads via the same models if ever needed.
- **Coordinates:** absolute pixels `[x, y, w, h]`, with an **optional anchor**
  form that resolves to pixels at load time (for adaptable/reused layouts).
- **Coexistence:** the fb HMI is the target UI; Textual is retired once the fb
  HMI is minimally usable. The deck stays bootable on Textual until that switch.
- **Panel:** 320×240, stride 640, RGB565 little-endian. Real fbterm text grid was
  45×17 — irrelevant here; the HMI works in pixels.

## The model

A **Screen** is a pixel canvas. A **Region** is any `x,y,w,h` rect with content.
The rendered page is the amalgamation of regions in `z` order; pixels not covered
by any region show the screen **background** (a prefs colour, default black).

```yaml
# screens/menu.yaml
id: menu
size: [320, 240]            # optional; defaults to the panel
background: black           # prefs colour name, or "#000000"
regions:
  - id: statusbar
    rect: [0, 0, 320, 20]   # x, y, w, h — absolute pixels
    z: 10
    fill: accent            # solid colour (prefs name or hex)
  - id: btn-explore
    rect: [8, 40, 150, 64]
    z: 0
    image: regions/explore.png   # exact-size asset (must be 150x64)
    touch: { action: "screen:explore" }
  - id: content
    rect: [0, 20, 320, 200]
    # neither fill nor image -> transparent, shows the background
    anchor: { below: statusbar, left: 0, w: 320, h: 200 }  # optional alt to rect
```

### Region schema (extensible from day one)

| field    | meaning |
|----------|---------|
| `id`     | unique within the screen; anchor targets reference it |
| `rect`   | `[x,y,w,h]` absolute px (or omit and use `anchor`) |
| `anchor` | `{above/below/left/right: <id|edge>, w, h, ...}` → resolved to a rect at load |
| `z`      | paint order, low → high (default 0) |
| `fill`   | solid colour: prefs name or `#rrggbb` |
| `image`  | path (under `assets/`) to an image that MUST equal the rect size |
| `touch`  | `{action: "...", ...}` — makes the region a tap target |

Exactly one of `fill`/`image` (or neither = transparent). Future content types
(`text`, `gauge`, state variants) slot in as new optional fields — the format and
compositor don't change shape.

## Layers (each small, each testable)

- **`FrameBuffer`** (`src/fb/framebuffer.py`) — owns `/dev/fb0`. Geometry from
  sysfs; `blit_full(bytes)` and `blit_rect(x,y,w,h,bytes)` (partial write via
  `os.pwrite` per scanline at `(y+r)*stride + x*2`). Partial writes are how we
  hit "fast enough" — only changed pixels cross the slow SPI bus.
- **`Canvas`** (`src/fb/canvas.py`) — a Pillow RGB image we draw into;
  `fill_rect`, `paste`, `to_rgb565(box)` (numpy-vectorised). Pillow buys us image
  loading now and text/colour-emoji later.
- **`Compositor`** — ScreenDef → Canvas: background, then regions by `z`; records
  dirty rects and pushes only those to the FrameBuffer.
- **`Input`** — evdev touch (ADS7846, calibrated) + buttons (uinput) → hit-test
  the topmost touch region → fire its action; buttons cycle focus + activate.
- **`Runtime`** — load screen → render → handle input → follow `screen:X`.

## Colours & preferences

Named colours (`black`, `accent`, `bg`, …) resolve from a prefs store so a future
in-UI colour picker can retune the look. Unknown name / no value → black. Hex
(`#rrggbb`) is always allowed inline.

## Build order

1. **`FrameBuffer` + `Canvas` + a timing harness.** Prove full-frame and
   partial-rect write timing on the real panel *before* building up. ← gate
2. pydantic models + YAML loader (rect + anchor resolution).
3. Compositor with **fills only**; touch→action; buttons→focus. A real,
   navigable screen from config.
4. Image regions (load, size-validate, paste). Then author the images.
5. Dirty-region perf pass; flip the launcher/service to the HMI; retire Textual.

Reused unchanged: the whole Python **service layer** (netinfo, toolkit, clipboard,
system_stats, power, network_modes, quick_controls, install). Only the view is new.
