#!/usr/bin/env bash
# scant-pi installer for Raspberry Pi OS (Bookworm/64-bit)
# Run as: sudo bash install.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SERVICE_NAME="scant-pi"
INSTALL_DIR="/opt/scant-pi"
VENV_DIR="$INSTALL_DIR/venv"

echo "=== scant-pi installer ==="

# ── System dependencies ──────────────────────────────────────────
echo "[1/6] Installing system packages..."
apt-get update -qq
apt-get install -y -qq \
    python3-picamera2 \
    python3-venv \
    python3-dev \
    python3-opencv \
    libcap-dev \
    avahi-daemon \
    udisks2

# ── Pololu Tic CLI ───────────────────────────────────────────────
echo "[2/6] Installing Pololu Tic CLI..."
if ! command -v ticcmd &>/dev/null; then
    # Pololu provides arm64 .deb packages
    TIC_VERSION="1.8.2"
    TIC_DEB="pololu-tic-${TIC_VERSION}-linux-rpi.deb"
    TIC_URL="https://www.pololu.com/file/0J1544/${TIC_DEB}"

    if [ ! -f "/tmp/${TIC_DEB}" ]; then
        echo "  Downloading ticcmd..."
        wget -q -O "/tmp/${TIC_DEB}" "$TIC_URL" || {
            echo "  WARNING: Could not download ticcmd .deb."
            echo "  Download manually from https://www.pololu.com/docs/0J71/3.2"
            echo "  and install with: sudo dpkg -i <file>.deb"
        }
    fi

    if [ -f "/tmp/${TIC_DEB}" ]; then
        dpkg -i "/tmp/${TIC_DEB}" || apt-get install -f -y -qq
        echo "  ticcmd installed: $(ticcmd --version 2>/dev/null || echo 'check manually')"
    fi
else
    echo "  ticcmd already installed: $(ticcmd --version 2>/dev/null || echo 'ok')"
fi

# ── Udev rules for Pololu Tic (non-root USB access) ─────────────
echo "[3/6] Setting up udev rules..."
cat > /etc/udev/rules.d/99-pololu-tic.rules << 'EOF'
# Pololu Tic USB Stepper Motor Controllers
SUBSYSTEM=="usb", ATTR{idVendor}=="1ffb", MODE="0666"
EOF
udevadm control --reload-rules
udevadm trigger

# ── Install scant-pi ─────────────────────────────────────────────
echo "[4/6] Installing scant-pi to ${INSTALL_DIR}..."
mkdir -p "$INSTALL_DIR"
cp -r "$SCRIPT_DIR"/* "$INSTALL_DIR/"

# Create venv with system-site-packages (for picamera2 + opencv)
python3 -m venv --system-site-packages "$VENV_DIR"
"$VENV_DIR/bin/pip" install --upgrade pip -q
"$VENV_DIR/bin/pip" install -r "$INSTALL_DIR/requirements.txt" -q

echo "  Installed to $INSTALL_DIR"

# ── Systemd service ──────────────────────────────────────────────
echo "[5/6] Creating systemd service..."
cat > /etc/systemd/system/${SERVICE_NAME}.service << EOF
[Unit]
Description=scant-pi Scanner Web Interface
After=network.target
Wants=network.target

[Service]
Type=simple
User=$(logname 2>/dev/null || echo pi)
WorkingDirectory=${INSTALL_DIR}
ExecStart=${VENV_DIR}/bin/python run.py
Restart=on-failure
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable ${SERVICE_NAME}

echo "  Service created: ${SERVICE_NAME}"

# ── mDNS hostname ────────────────────────────────────────────────
echo "[6/6] Configuring mDNS (avahi)..."
systemctl enable avahi-daemon
systemctl start avahi-daemon
# The Pi will be reachable as <hostname>.local
# To set a custom hostname: sudo hostnamectl set-hostname scant

echo ""
echo "=== Installation complete ==="
echo ""
echo "  Start now:       sudo systemctl start ${SERVICE_NAME}"
echo "  View logs:       journalctl -u ${SERVICE_NAME} -f"
echo "  Access UI:       http://$(hostname).local:8000"
echo ""
echo "  To set hostname: sudo hostnamectl set-hostname scant"
echo "  Then reboot and access at: http://scant.local:8000"
echo ""
