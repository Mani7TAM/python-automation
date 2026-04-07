#!/usr/bin/env bash
# install.sh – Set up the watermark automation on Ubuntu / CentOS
# Run as root:  sudo bash install.sh
set -euo pipefail

INSTALL_DIR="/opt/watermark"
SERVICE_USER="www-data"   # change to 'nginx' or 'apache' if needed
LOG_FILE="/var/log/watermark.log"

echo "=== Image Watermark Automation – Installer ==="

# ── 1. Detect distro & install system packages ───────────────
if command -v apt-get &>/dev/null; then
    echo "[*] Detected Debian/Ubuntu"
    apt-get update -qq
    apt-get install -y python3 python3-pip python3-venv fonts-dejavu-core
elif command -v dnf &>/dev/null; then
    echo "[*] Detected CentOS/RHEL 8+"
    dnf install -y python3 python3-pip dejavu-sans-fonts
elif command -v yum &>/dev/null; then
    echo "[*] Detected CentOS/RHEL 7"
    yum install -y python3 python3-pip dejavu-sans-fonts
else
    echo "[!] Unsupported distro. Install Python 3 and pip manually."
    exit 1
fi

# ── 2. Create install directory ──────────────────────────────
echo "[*] Installing to ${INSTALL_DIR}"
mkdir -p "${INSTALL_DIR}"
cp watermark.py config.ini watermark_bridge.php "${INSTALL_DIR}/"
chown -R "${SERVICE_USER}:${SERVICE_USER}" "${INSTALL_DIR}"

# ── 3. Python virtual environment & Pillow ───────────────────
echo "[*] Creating Python virtual environment"
python3 -m venv "${INSTALL_DIR}/venv"
"${INSTALL_DIR}/venv/bin/pip" install --upgrade pip
"${INSTALL_DIR}/venv/bin/pip" install Pillow

# Update the config to use the venv python if needed
echo "[*] Pillow installed in ${INSTALL_DIR}/venv"

# ── 4. Log file ─────────────────────────────────────────────
touch "${LOG_FILE}"
chown "${SERVICE_USER}:${SERVICE_USER}" "${LOG_FILE}"
chmod 644 "${LOG_FILE}"

# ── 5. Systemd service (watch mode) ─────────────────────────
cat > /etc/systemd/system/watermark-watcher.service <<EOF
[Unit]
Description=Image Watermark Watcher
After=network.target

[Service]
Type=simple
User=${SERVICE_USER}
ExecStart=${INSTALL_DIR}/venv/bin/python ${INSTALL_DIR}/watermark.py --config ${INSTALL_DIR}/config.ini --watch
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
echo "[*] Systemd service created: watermark-watcher.service"
echo "    Enable & start with:"
echo "      sudo systemctl enable --now watermark-watcher.service"

# ── 6. Cron alternative ─────────────────────────────────────
CRON_LINE="*/5 * * * * ${INSTALL_DIR}/venv/bin/python ${INSTALL_DIR}/watermark.py --config ${INSTALL_DIR}/config.ini"
echo ""
echo "[*] Alternatively, add this cron entry (runs every 5 min):"
echo "    ${CRON_LINE}"

echo ""
echo "=== Installation complete ==="
echo "Next steps:"
echo "  1. Edit ${INSTALL_DIR}/config.ini with your paths and watermark settings"
echo "  2. Verify PHP bridge: update PYTHON_BIN in watermark_bridge.php to:"
echo "     ${INSTALL_DIR}/venv/bin/python"
echo "  3. Start the watcher or set up cron (see above)"
echo "  4. Check logs:  tail -f ${LOG_FILE}"
