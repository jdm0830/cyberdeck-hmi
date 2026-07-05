#!/usr/bin/env python3
"""Serve the CyberDeckOS TUI in a browser, framed as the 2.8" SPI TFT panel.

This wraps `textual-serve` with a custom template (deck_emulator/templates) that
draws a horizontal 2.8" ILI9341 module — gold SPI header, microSD slot, touch
ripple — around the live terminal, and constrains the xterm grid to ~53x20, what
fbterm actually draws on the 320x240 panel. The served app is the real TUI
(`cyberdeckos --windowed`), so what you click in the browser is what runs on the
deck.

    python deck_emulator/run.py                 # serve on http://127.0.0.1:8000
    python deck_emulator/run.py --login         # boot to the PIN pad
    python deck_emulator/run.py --config x.yaml  # serve a specific config
    python deck_emulator/run.py --measure       # headless: print negotiated grid

The emulator writes an ephemeral HOME/config so it never touches your real prefs.
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
TEMPLATES = HERE / "templates"


def _cyberdeckos_cmd(config: Path) -> str:
    """Shell command that launches the TUI windowed against `config`."""
    entry = shutil.which("cyberdeckos", path=os.path.dirname(sys.executable))
    # fall back to `-m src.main` in a dev checkout without the console script
    base = shlex.quote(entry) if entry else f"{shlex.quote(sys.executable)} -m src.main"
    return f"{base} --windowed --config {shlex.quote(str(config))}"


def _make_dev_env(login: bool, splash_ms: int, config: str | None) -> tuple[str, dict[str, str]]:
    """Return (command, env) for the app subprocess.

    Unless an explicit `config` is given, writes an ephemeral config + input map
    under a throwaway HOME so the emulator is hermetic.
    """
    env: dict[str, str] = {"PYTHONPATH": os.pathsep.join([str(ROOT), os.environ.get("PYTHONPATH", "")])}

    if config:
        return _cyberdeckos_cmd(Path(config).resolve()), env

    tmp = Path(tempfile.mkdtemp(prefix="deck-emu-"))
    env["HOME"] = str(tmp)
    env["XDG_CONFIG_HOME"] = str(tmp / ".config")
    env["CYBERDECK_INPUT_MAP"] = str(tmp / "input-map.json")
    cfg = tmp / "cyberdeck.yaml"
    cfg.write_text(
        f"login:\n  enabled: {str(login).lower()}\n"
        f"boot:\n  splash:\n    duration_ms: {splash_ms}\n"
    )
    return _cyberdeckos_cmd(cfg), env


def _port_is_free(host: str, port: int) -> bool:
    """True if we can bind (host, port) right now — i.e. nothing is listening."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def _pick_free_port(host: str, port: int, tries: int = 20) -> int | None:
    """Return `port` if free, else the next free port above it (or None)."""
    for candidate in range(port, port + tries):
        if _port_is_free(host, candidate):
            return candidate
    return None


def _wait_for_port(host: str, port: int, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex((host, port)) == 0:
                return True
        time.sleep(0.15)
    return False


def _read_title_via_cdp(chrome: str, url: str, settle: float = 5.0) -> str | None:
    """Drive headless Chrome over CDP: navigate, wait real wall-clock, read title.

    We can't use `--dump-dom`/`--virtual-time-budget` here: those snapshot before
    the 'Roboto Mono' webfont loads, so xterm fits to the fallback font's line
    height and reports the wrong row count. A real settle matches what a user
    sees, and the app's live output only arrives over the websocket in wall time.
    """
    import asyncio
    import json
    import urllib.request

    import aiohttp

    dport = 9333
    proc = subprocess.Popen(
        [chrome, "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars",
         f"--remote-debugging-port={dport}", "--window-size=900,780", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    async def drive() -> str | None:
        ws_url = None
        for _ in range(60):
            try:
                targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{dport}/json"))
                ws_url = next((t["webSocketDebuggerUrl"] for t in targets if t.get("type") == "page"), None)
                if ws_url:
                    break
            except Exception:
                pass
            await asyncio.sleep(0.1)
        if not ws_url:
            return None
        async with aiohttp.ClientSession() as sess, sess.ws_connect(ws_url, max_msg_size=0) as ws:
            counter = 0

            async def cmd(method: str, params: dict | None = None) -> dict:
                nonlocal counter
                counter += 1
                mid = counter
                await ws.send_json({"id": mid, "method": method, "params": params or {}})
                async for msg in ws:
                    payload = json.loads(msg.data)
                    if payload.get("id") == mid:
                        return payload.get("result", {})
                return {}

            await cmd("Page.enable")
            await cmd("Page.navigate", {"url": url})
            await asyncio.sleep(settle)
            res = await cmd("Runtime.evaluate", {"expression": "document.title"})
            return res.get("result", {}).get("value")

    try:
        return asyncio.run(drive())
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def _measure(host: str, port: int) -> int:
    """Boot the server, load it in headless Chrome, print the negotiated grid."""
    chrome = next(
        (c for c in ("google-chrome", "chromium", "chromium-browser", "chrome") if shutil.which(c)),
        None,
    )
    if not chrome:
        print("no chrome/chromium found on PATH", file=sys.stderr)
        return 2

    child = subprocess.Popen(
        [sys.executable, __file__, "--host", host, "--port", str(port), "--no-open"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not _wait_for_port(host, port):
            print("server did not come up", file=sys.stderr)
            return 1
        title = _read_title_via_cdp(chrome, f"http://{host}:{port}/")
        # the grid probe writes the title as "grid COLSxROWS"
        import re

        m = re.search(r"grid (\d+)x(\d+)", title or "")
        if m:
            print(f"negotiated grid: {m.group(1)}x{m.group(2)} cols x rows")
            return 0
        print(f"could not read grid (title was {title!r})", file=sys.stderr)
        return 1
    finally:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--login", action="store_true", help="boot to the PIN pad (default: skip login)")
    ap.add_argument("--splash-ms", type=int, default=400, help="boot splash duration")
    ap.add_argument("--config", default=None, help="serve a specific cyberdeck.yaml instead of a dev one")
    ap.add_argument("--no-open", action="store_true", help="don't auto-open a browser")
    ap.add_argument("--measure", action="store_true", help="headless: print the negotiated xterm grid and exit")
    args = ap.parse_args()

    if args.measure:
        return _measure(args.host, args.port)

    # Preflight: never bind a port that's already taken. Roll to the next free
    # one so a stale server (or another emulator) doesn't crash this launch.
    port = _pick_free_port(args.host, args.port)
    if port is None:
        print(
            f"no free port near {args.port} on {args.host}; is another emulator running?",
            file=sys.stderr,
        )
        return 1
    if port != args.port:
        print(f"port {args.port} is in use — using {port} instead")
    args.port = port

    command, env = _make_dev_env(args.login, args.splash_ms, args.config)
    os.environ.update(env)

    from textual_serve.server import Server

    server = Server(
        command,
        host=args.host,
        port=args.port,
        title="CyberDeckOS",
        templates_path=str(TEMPLATES),
        # reuse textual-serve's own bundled js/css/fonts
        statics_path=str(Path(__import__("textual_serve").__file__).parent / "static"),
    )

    url = f"http://{args.host}:{args.port}/"
    print(f"CyberDeckOS 2.8\" emulator → {url}")
    if not args.no_open:
        try:
            import webbrowser

            webbrowser.open(url)
        except Exception:
            pass
    server.serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())
