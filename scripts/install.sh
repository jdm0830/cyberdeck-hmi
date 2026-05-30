#!/usr/bin/env bash
set -euo pipefail

# CyberDeckOS — Installation Script
# Usage: sudo ./scripts/install.sh [--user deck] [--prefix /home/deck/.local]

CYBERDECK_USER="${CYBERDECK_USER:-deck}"
PREFIX="${PREFIX:-/home/$CYBERDECK_USER/.local}"
CONFIG_DIR="${CONFIG_DIR:-/etc/cyberdeck}"
SERVICE_NAME="cyberdeckos"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"

log() { printf '%s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
    cat <<EOF
Usage: sudo $0 [options]

Options:
  --user USER       System user to run the TUI as (default: deck)
  --prefix PATH     Install prefix for Python package (default: /home/USER/.local)
  --config PATH     Config directory (default: /etc/cyberdeck)
  --help            Show this help and exit
EOF
}

while [[ $# -gt 0 ]]; do
    case $1 in
        --user)
            CYBERDECK_USER="$2"; shift 2 ;;
        --prefix)
            PREFIX="$2"; shift 2 ;;
        --config)
            CONFIG_DIR="$2"; shift 2 ;;
        --help)
            usage; exit 0 ;;
        *)
            die "Unknown option: $1"; usage; exit 1 ;;
    esac
done

log "CyberDeckOS Installer"
log "====================="
log ""
log "User:      $CYBERDECK_USER"
log "Prefix:    $PREFIX"
log "Config:    $CONFIG_DIR"
log ""

# ── Check root ───────────────────────────────────────────────────────────────
if [[ $EUID -ne 0 ]]; then
    die "This script must be run as root (use sudo)."
fi

# ── Check Python ───────────────────────────────────────────────────────────
PYTHON=python3
if ! command -v "$PYTHON" &>/dev/null; then
    die "python3 not found. Install Python >= 3.11 first."
fi
PYVER=$($PYTHON -c 'import sys; print(sys.version_info.minor)')
if [[ "$PYVER" -lt 11 ]]; then
    die "Python >= 3.11 required, found 3.$PYVER"
fi
log "Python OK: $($PYTHON --version)"

# ── Check pip ────────────────────────────────────────────────────────────────
if ! command -v pip3 &>/dev/null; then
    log "Installing python3-pip..."
    apt-get update -qq
    apt-get install -y -qq python3-pip
fi

# ── Ensure user exists ───────────────────────────────────────────────────────
if ! id "$CYBERDECK_USER" &>/dev/null; then
    log "Creating user: $CYBERDECK_USER"
    useradd -m -s /bin/bash "$CYBERDECK_USER"
fi

# ── Install Python package ───────────────────────────────────────────────────
INSTALL_TARGET="$PREFIX"
log "Installing CyberDeckOS to $INSTALL_TARGET ..."

# Run pip install as the target user so paths are owned correctly
sudo -u "$CYBERDECK_USER" mkdir -p "$INSTALL_TARGET"
sudo -u "$CYBERDECK_USER" pip3 install --user --upgrade "$REPO_ROOT"

# Work out where pip installed the entry point script
ENTRY_SCRIPT="$PREFIX/bin/cyberdeckos"
if [[ ! -f "$ENTRY_SCRIPT" ]]; then
    # Fallback: pip may have put it under ~/.local even with --prefix
    ENTRY_SCRIPT="/home/$CYBERDECK_USER/.local/bin/cyberdeckos"
fi
if [[ ! -f "$ENTRY_SCRIPT" ]]; then
    die "Could not find installed cyberdeckos entry script after pip install."
fi
log "Entry point: $ENTRY_SCRIPT"

# ── Create config directory ──────────────────────────────────────────────────
log "Creating config directory $CONFIG_DIR..."
mkdir -p "$CONFIG_DIR"
chown root:root "$CONFIG_DIR"
chmod 755 "$CONFIG_DIR"

# ── Install default config if missing ────────────────────────────────────────
CONFIG_FILE="$CONFIG_DIR/cyberdeck.yaml"
if [[ ! -f "$CONFIG_FILE" ]]; then
    log "Installing default cyberdeck.yaml..."
    cp "$REPO_ROOT/cyberdeck.yaml.example" "$CONFIG_FILE"
    chmod 644 "$CONFIG_FILE"
    chown "$CYBERDECK_USER:$CYBERDECK_USER" "$CONFIG_FILE"
fi

# ── Create data directory for user ───────────────────────────────────────────
DATA_DIR="/home/$CYBERDECK_USER/.config/cyberdeck"
log "Creating data directory $DATA_DIR..."
sudo -u "$CYBERDECK_USER" mkdir -p "$DATA_DIR"

# ── Install systemd service ──────────────────────────────────────────────────
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
log "Installing systemd service to $SERVICE_FILE ..."

cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=CyberDeckOS TUI
After=systemd-user-sessions.service

[Service]
Type=simple
User=$CYBERDECK_USER
Environment="TERM=linux"
Environment="TERMINFO=/usr/share/terminfo"
Environment="PYTHONUNBUFFERED=1"
ExecStartPre=/usr/bin/chvt 1
ExecStart=$ENTRY_SCRIPT --config $CONFIG_FILE
Restart=always
RestartSec=2
StandardInput=tty
StandardOutput=tty
TTYPath=/dev/tty1
TTYReset=yes
TTYVHangup=yes
TTYVTDisallocate=yes

[Install]
WantedBy=graphical.target
EOF

chmod 644 "$SERVICE_FILE"

# ── Disable competing getty ──────────────────────────────────────────────────
log "Disabling getty@tty1.service..."
systemctl mask getty@tty1.service || true

# ── Install optional deps ──────────────────────────────────────────────────────
log "Installing optional system packages..."
apt-get install -y -qq \
    gpm \
    fbterm \
    fonts-terminus \
    2>/dev/null || warn "Some packages may not be available (fbterm, fonts-terminus)."

# ── Configure console font on boot ───────────────────────────────────────────
CONSOLE_SETUP="/etc/default/console-setup"
if [[ -f "$CONSOLE_SETUP" ]]; then
    if ! grep -q "FONTFACE=Terminus" "$CONSOLE_SETUP" 2>/dev/null; then
        log "Configuring console font..."
        {
            echo "FONTFACE=Terminus"
            echo "FONTSIZE=16x32"
        } >> "$CONSOLE_SETUP"
    fi
fi

# ── Disable Magic SysRq ───────────────────────────────────────────────────────
SYSCTL_CONF="/etc/sysctl.d/99-cyberdeckos.conf"
if [[ ! -f "$SYSCTL_CONF" ]]; then
    log "Disabling Magic SysRq..."
    echo "kernel.sysrq = 0" > "$SYSCTL_CONF"
    sysctl -p "$SYSCTL_CONF" || true
fi

# ── Reload systemd and enable ────────────────────────────────────────────────
log "Enabling service..."
systemctl daemon-reload
systemctl enable "$SERVICE_NAME"

log ""
log "=========================="
log "Installation complete!"
log "=========================="
log ""
log "Start now:   sudo systemctl start $SERVICE_NAME"
log "Status:      sudo systemctl status $SERVICE_NAME"
log "Logs:        sudo journalctl -u $SERVICE_NAME -f"
log "Config:      $CONFIG_FILE"
log ""
log "Edit the config and restart the service to apply changes:"
log "  sudo systemctl restart $SERVICE_NAME"
