#!/usr/bin/env bash
# Self-contained HEMOCORE (Blood Edition) installer: kernel module + daemon + native Blood launcher.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || exec sudo bash "$0" "$@"
SRC="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
KVER="$(uname -r)"
[[ -x "$SRC/hemocore-blood" ]] || { echo "Run ./build.sh as your regular user first." >&2; exit 1; }
OWNER="${PKEXEC_UID:-${SUDO_UID:-1000}}"

echo "[1/5] Building hp_omen_rgb kernel module for $KVER"
make -C "$SRC/driver" KDIR="/lib/modules/$KVER/build" >/dev/null
install -Dm644 "$SRC/driver/hp_omen_rgb.ko" "/lib/modules/$KVER/extra/hp_omen_rgb.ko"
chown -R "$OWNER:$(id -g "$OWNER")" "$SRC/driver" || true
depmod -a

echo "[2/5] Loading hp_omen_rgb module"
modprobe hp_wmi 2>/dev/null || true
modprobe hp_omen_rgb 2>/dev/null || echo "  (!) hp_omen_rgb not loaded - check dmesg; fan controls remain available"
echo hp_omen_rgb > /etc/modules-load.d/hp_omen_rgb.conf

echo "[3/5] Installing hemocore-daemon"
install -Dm755 "$SRC/daemon/hemocore_daemon.py" /usr/local/lib/hemocore/hemocore_daemon.py
install -Dm644 "$SRC/daemon/hemocore-daemon.service" /etc/systemd/system/hemocore-daemon.service

echo "[4/5] Installing launcher (/usr/local/bin/hemocore)"
cat > /usr/local/bin/hemocore <<EOF
#!/bin/sh
exec "$SRC/hemocore-blood" "\$@"
EOF
chmod 755 /usr/local/bin/hemocore

echo "[5/5] Enabling hemocore-daemon.service"
systemctl daemon-reload
systemctl enable hemocore-daemon.service >/dev/null 2>&1
systemctl restart hemocore-daemon.service
sleep 1
systemctl is-active hemocore-daemon.service
echo "HEMOCORE (Blood Edition) installed."
