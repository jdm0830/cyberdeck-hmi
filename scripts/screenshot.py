#!/usr/bin/env python3
"""Render CyberDeckOS screens to SVG at the 3.5" device grid (default 60x20).

Headless (no display needed) — works on a dev box and inside Docker. Output goes
to docs/screenshots/*.svg. Usage:  python scripts/screenshot.py [COLS ROWS]
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"


async def main(cols: int, rows: int) -> None:
    tmp = Path(tempfile.mkdtemp())
    os.environ["HOME"] = str(tmp)
    os.environ["XDG_CONFIG_HOME"] = str(tmp / ".config")
    os.environ["CYBERDECK_INPUT_MAP"] = str(tmp / "input-map.json")
    cfg = tmp / "c.yaml"
    cfg.write_text("login:\n  enabled: false\nboot:\n  splash:\n    duration_ms: 20\n")

    sys.path.insert(0, str(ROOT))
    from src.app import CyberDeckApp

    OUT.mkdir(parents=True, exist_ok=True)

    def shot(app, name: str) -> None:
        (OUT / f"{name}.svg").write_text(app.export_screenshot(title=f"CyberDeckOS — {name}"))

    app = CyberDeckApp(config_path=str(cfg), windowed=True)
    async with app.run_test(size=(cols, rows)) as pilot:
        await pilot.pause()
        shot(app, "0-loader")
        await pilot.press("space")
        await pilot.pause()
        shot(app, "1-main-menu")  # Get Started / Explore / Settings / Power

        app.screen.query_one("#menu-btn-get-started").press()
        await pilot.pause()
        shot(app, "2-welcome")
        app.screen.query_one("#btn-install-tools").press()
        await pilot.pause()
        shot(app, "2b-install-wizard")
        app.screen.query_one("#btn-back").press()  # wizard -> welcome
        await pilot.pause()
        app.screen.query_one("#btn-back").press()  # welcome -> menu
        await pilot.pause()

        app.screen.query_one("#menu-btn-explore").press()
        await pilot.pause()
        shot(app, "3-explore")  # radio/wifi/net/bt/pentest/system
        app.screen.query_one("#menu-btn-pentest").press()
        await pilot.pause()
        shot(app, "4-explore-pentest")
        app.screen.query_one("#btn-back").press()
        await pilot.pause()
        app.screen.query_one("#btn-back").press()
        await pilot.pause()

        app.screen.query_one("#menu-btn-settings").press()
        await pilot.pause()
        shot(app, "5-settings")
        app.screen.query_one("#menu-btn-sysinfo").press()
        await pilot.pause()
        await pilot.pause()
        shot(app, "6-system-info")
        app.screen.query_one("#btn-back").press()
        await pilot.pause()
        app.screen.query_one("#menu-btn-clock").press()
        await pilot.pause()
        shot(app, "6b-clock")
        app.screen.query_one("#btn-back").press()
        await pilot.pause()
        app.screen.query_one("#menu-btn-input").press()
        await pilot.pause()
        shot(app, "7-input-editor")

    print(f"Wrote {len(list(OUT.glob('*.svg')))} screenshots to {OUT} at {cols}x{rows}")


if __name__ == "__main__":
    c = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    r = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    asyncio.run(main(c, r))
