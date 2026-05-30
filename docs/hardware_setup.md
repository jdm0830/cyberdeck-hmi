# CyberDeckOS Hardware Setup Guide

## Target Hardware

- **Raspberry Pi 4 / CM4** (or similar SBC, min 1 GB RAM)
- **3.5" SPI TFT with resistive touchscreen** (e.g., Waveshare 3.5" 480×320 or 320×480)
- **MicroSD card** with Raspberry Pi OS Lite (64-bit or 32-bit)
- Optional: USB Wi-Fi dongle, 18650 battery + PiSugar / UPS module

## Step 1 — Enable SPI & Framebuffer

Edit `/boot/firmware/config.txt` (Bookworm) or `/boot/config.txt` (Bullseye):

```ini
# SPI display overlay (adjust for your exact screen model)
dtparam=spi=on
dtoverlay=waveshare35a:rotate=270

# GPU memory split (minimum for framebuffer)
gpu_mem=16

# Force HDMI off if using SPI display only
hdmi_ignore_hotplug=1
```

**Note**: `rotate=270` assumes landscape orientation with the ribbon cable on the left. Change to `rotate=90` for portrait or cable-on-right.

Reboot after editing:

```bash
sudo reboot
```

## Step 2 — System Packages

```bash
sudo apt update
sudo apt install -y python3-pip python3-venv gpm fbterm fonts-terminus
```

- `gpm` — translates `/dev/input/mouse*` events into terminal mouse sequences
- `fbterm` — TrueColor framebuffer terminal emulator (optional, recommended)
- `fonts-terminus` — crisp bitmap fonts at small sizes

### Configure gpm

```bash
sudo systemctl enable gpm
sudo systemctl start gpm
```

### (Optional) Configure fbterm

Create `/home/deck/.fbtermrc`:

```ini
font-names=Terminus
font-size=14
background-color=1a1924
foreground-color=cfc9e8
```

## Step 3 — Console Font

Set a large font for readability on the 3.5" display:

```bash
sudo setfont /usr/share/consolefonts/Uni3-TerminusBold32x16.psf.gz
sudo dpkg-reconfigure console-setup   # choose Terminus, 16×32
```

## Step 4 — Install CyberDeckOS

```bash
cd /home/deck
git clone https://github.com/skitz0/cyberdeckos.git
cd cyberdeckos
sudo ./scripts/install.sh --user deck
```

The installer:
- Installs the Python package and entry script
- Creates `/etc/cyberdeck/cyberdeck.yaml`
- Installs and enables a systemd service
- Disables `getty@tty1` (no shell login competing for the display)

## Step 5 — Configure Your Menu

Edit `/etc/cyberdeck/cyberdeck.yaml` to add your tools:

```yaml
menu:
  style: grid
  columns: 2
  items:
    - id: htop
      label: System Monitor
      type: command
      exec: htop
      terminal: true
    - id: wifi
      label: WiFi
      type: command
      exec: sudo nmtui
      terminal: true
    - id: off
      label: Power Off
      type: command
      exec: sudo poweroff
      confirm: true
      confirm_message: "Shut down CyberDeckOS?"
```

Restart to apply:

```bash
sudo systemctl restart cyberdeckos
```

## Step 6 — Harden Against Shell Escape

The installer already masks `getty@tty1` and disables Magic SysRq. Additional steps:

```bash
# Disable VT switching (optional — advanced)
sudo mkdir -p /etc/systemd/logind.conf.d/
cat <<EOF | sudo tee /etc/systemd/logind.conf.d/no-vt-switch.conf
[Login]
NAutoVTs=0
ReserveVT=0
EOF
sudo systemctl restart systemd-logind

# The TUI runs as the user's shell via systemd ExecStart
# If the user account has a real shell, lock it behind the TUI
sudo usermod -s /usr/local/bin/cyberdeckos deck
```

## Step 7 — Physical Verification

1. **Reboot** the Pi
2. After ~10 seconds, the loader splash should appear
3. Enter default PIN: `0000`
4. Tap menu items — each touch target should be ≥ 64 virtual pixels
5. Test back navigation and confirm dialogs

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| Black screen on boot | Check `dtoverlay` in `/boot/config.txt`; verify SPI is enabled |
| Mouse not working | `ls /dev/input/mouse*` — if missing, install `gpm` and check dmesg |
| Touch is jittery | The TUI has a 50ms debounce filter; also check touchscreen calibration |
| Text too small | Increase `font_scale` in YAML or use a larger PSF console font |
| TUI crashes on launch | Check journal: `sudo journalctl -u cyberdeckos -n 50` |
| Cannot exit fullscreen | This is by design — use `Ctrl+q` only in dev mode (`--windowed`) |

## Optional: Brightness / GPIO Backlight

If your TFT has a GPIO-controlled backlight, add to `config.txt`:

```ini
dtoverlay=gpio-shutdown,gpio_pin=18
```

Or control from the TUI with a future GPIO plugin (Phase 6).
