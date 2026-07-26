# CyberDeck framebuffer HMI

"""Direct-to-``/dev/fb0`` region compositor that replaces the fbterm/Textual UI.

See ``docs/fb-hmi.md`` for the architecture. Layers:

- :mod:`src.fb.framebuffer` — owns the fbdev, full + partial (dirty-rect) writes.
- :mod:`src.fb.canvas` — a Pillow-backed drawing surface with RGB565 export.
- :mod:`src.fb.models` — pydantic ScreenDef/RegionDef with anchor resolution.
- :mod:`src.fb.colors` — named-colour prefs store + ``#rrggbb`` resolution.
- :mod:`src.fb.loader` — YAML -> resolved :class:`~src.fb.models.ScreenDef`.
- :mod:`src.fb.compositor` — ScreenDef -> Canvas -> full/dirty-rect blits.
- :mod:`src.fb.input` — evdev touch (calibrated) + deck buttons -> events.
- :mod:`src.fb.runtime` — the loop: render, dispatch, navigate, unblank.
"""
