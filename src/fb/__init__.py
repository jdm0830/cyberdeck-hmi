# CyberDeck framebuffer HMI

"""Direct-to-``/dev/fb0`` region compositor that replaces the fbterm/Textual UI.

See ``docs/fb-hmi.md`` for the architecture. Layers:

- :mod:`src.fb.framebuffer` — owns the fbdev, full + partial (dirty-rect) writes.
- :mod:`src.fb.canvas` — a Pillow-backed drawing surface with RGB565 export.
"""
