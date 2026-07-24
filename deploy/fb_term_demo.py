# CyberDeck fb HMI — terminal render smoke (deck, on glass)

"""Prove the PTY + pyte terminal render path on the real panel.

Runs a canned capture command inside the framebuffer terminal, framed by the
usual chrome, then keeps the loop alive so **Back** (bottom-left) or the deck's
``esc`` button tears the child down and exits — the same lifecycle the runtime
uses for ``run:<cat>:<tool>``.

Usage on the deck (Textual/fbterm must be down, fbcon unbound — see
``docs/fb-hmi-terminal.md``)::

    ./.venv/bin/python -m deploy.fb_term_demo
    ./.venv/bin/python -m deploy.fb_term_demo --command "ip -br addr"
"""

from __future__ import annotations

import argparse

from src.fb.colors import ColorStore
from src.fb.compositor import Compositor
from src.fb.framebuffer import FrameBuffer
from src.fb.input import Back, InputReader, Key, TouchTap, hit_test, key_to_bytes
from src.fb.terminal import TerminalController

DEFAULT_CMD = (
    "echo 'CyberDeck terminal - pyte VT on /dev/fb0'; echo; "
    "ip -br addr 2>/dev/null | head -6; echo; "
    "echo 'colours:'; "
    "for c in 1 2 3 4 5 6; do printf '\\033[3%sm block%s \\033[0m' $c $c; done; echo; echo; "
    "uname -a"
)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="fb terminal on-glass smoke")
    parser.add_argument("--command", default=DEFAULT_CMD, help="command to run in the terminal")
    parser.add_argument("--title", default="terminal demo", help="top-band title")
    args = parser.parse_args(argv)

    fb = FrameBuffer()
    reader = InputReader.open(size=(fb.width, fb.height))
    comp = Compositor(fb, ColorStore().load())
    term = TerminalController(comp, comp.prefs)
    term.open(args.command, title=args.title)
    print(f"terminal {term.cols}x{term.rows}; Back/esc to exit", flush=True)
    closed_by = None
    try:
        while closed_by is None:
            for event in reader.poll(timeout=0.05):
                if isinstance(event, Back):
                    closed_by = "Back button"
                    break
                if isinstance(event, Key):
                    term.send(key_to_bytes(event))  # keyboard → PTY
                    continue
                if isinstance(event, TouchTap) and term.frame is not None:
                    region = hit_test(term.frame, event.x, event.y)
                    if region is not None and (region.touch or {}).get("action") == "back":
                        closed_by = f"Back tap ({event.x},{event.y})"
                        break
            else:
                term.pump()
                fb.unblank()
    except KeyboardInterrupt:
        closed_by = "interrupt"
    finally:
        term.close()
        _paint_closed(fb, closed_by)  # visible feedback so the exit isn't a frozen frame
        print(f"closed by: {closed_by}", flush=True)
        reader.close()
        fb.close()


def _paint_closed(fb, closed_by: str | None) -> None:  # noqa: ANN001
    """Repaint the panel so a successful Back/esc is visibly confirmed."""
    from src.fb.canvas import Canvas
    from src.fb.colors import resolve_color
    from src.fb.compositor import _load_font

    canvas = Canvas(fb.width, fb.height)
    canvas.fill_rect(0, 0, fb.width, fb.height, resolve_color("bg"))
    font = _load_font(16)
    lines = ["terminal closed", f"({closed_by or 'n/a'})"]
    for i, line in enumerate(lines):
        bb = canvas.draw.textbbox((0, 0), line, font=font)
        tx = (fb.width - (bb[2] - bb[0])) // 2
        canvas.draw.text(
            (tx, fb.height // 2 - 20 + i * 22), line, font=font, fill=resolve_color("accent")
        )
    fb.blit_full(canvas.to_rgb565())


if __name__ == "__main__":
    main()
