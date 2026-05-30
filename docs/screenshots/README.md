# Screenshots — 3.5" device grid (60×20)

Rendered headlessly with `scripts/screenshot.py` (also works in Docker:
`make screenshots`). 60×20 cells ≈ a 480×320 panel at an 8×16 console font; the
exact grid on the deck depends on the console/fbterm font you choose.

| File | Screen |
|------|--------|
| `1-main-menu.svg`       | Main menu — Get Started · Explore · Settings · Power |
| `2-welcome.svg`         | Get Started (how-to-use guide + Install Tools) |
| `2b-install-wizard.svg` | Install wizard — apt-install missing Explore tools |
| `3-explore.svg`         | Explore — Radio/SDR · Wi-Fi · Networking · Bluetooth · Pentest · System |
| `4-explore-pentest.svg` | Explore ▸ Pentest tool grid |
| `5-settings.svg`        | Settings — System Info · Display · Input Device |
| `6-system-info.svg`     | Live CPU/RAM/temp/load telemetry |
| `7-input-editor.svg`    | ESP32-C3 (A5E) input-map editor |

Regenerate: `make screenshots` (Docker) or `make native-screenshots` (.venv).
