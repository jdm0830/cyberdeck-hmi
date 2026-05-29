# CyberDeckOS Hardware Setup Guide

## Target Hardware

- Raspberry Pi 4 / CM4 (or similar SBC)
- 3.5" SPI TFT with resistive touchscreen (e.g., Waveshare 3.5" 480×320)

## Framebuffer Console

1. Enable SPI in `/boot/config.txt`:
   ```
   dtparam=spi=on
   dtoverlay=waveshare35a:rotate=270
   ```

2. Install framebuffer terminal:
   ```bash
   sudo apt install fbterm gpm
   ```

3. Set large console font:
   ```bash
   sudo setfont /usr/share/consolefonts/Uni3-TerminusBold32x16.psf.gz
   ```

## Input

- `gpm` translates mouse/touch events to terminal mouse codes.
- Enable with `sudo systemctl enable gpm`.

## Systemd Service

See `scripts/install.sh` for automated setup.

## Prevent Shell Escape

- Disable VT switching: `sudo systemctl mask getty@tty1.service`
- Disable Magic SysRq: add `kernel.sysrq=0` to `/etc/sysctl.conf`
- The TUI runs as the user's shell via systemd.

## Testing

Run locally before deploying:
```bash
cd /home/deck/cyberdeckos
source .venv/bin/activate
python -m src.main --config ./cyberdeck.yaml --windowed
```
