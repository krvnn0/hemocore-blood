#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
check=false
rgb=true
for arg in "$@"; do
    case "$arg" in
        --check) check=true ;;
        --no-rgb) rgb=false ;;
        *) echo "Usage: ./install.sh [--check] [--no-rgb]" >&2; exit 2 ;;
    esac
done

# Keep builds and the Blood cache under the invoking user's account.
if (( EUID == 0 )); then
    if [[ -n "${SUDO_USER:-}" && "$SUDO_USER" != root ]]; then
        exec sudo -H -u "$SUDO_USER" -- "$PWD/install.sh" "$@"
    fi
    echo "Run ./install.sh from a regular user account." >&2
    exit 1
fi

kernel=$(uname -r)
modules="/lib/modules/$kernel"
tools=(python3 patchelf sudo systemctl modprobe)
if $rgb; then tools+=(make depmod); fi
for tool in "${tools[@]}"; do
    command -v "$tool" >/dev/null || { echo "Missing required command: $tool" >&2; exit 1; }
done
! $rgb || [[ -f "$modules/build/Makefile" ]] || {
    echo "Install matching kernel headers for $kernel or reboot into the updated kernel." >&2
    exit 1
}

./build.sh
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
mkdir -p "$stage/driver" "$stage/bin" "$stage/lib/hemocore"
if $rgb; then
    cp driver/{Makefile,hp_omen_rgb.c} "$stage/driver/"
    make -C "$stage/driver" KDIR="$modules/build"
fi
cp hemocore-blood "$stage/bin/hemocore"
cp "$HOME/.local/wgpu-native/lib/libwgpu_native.so" "$stage/lib/hemocore/"
patchelf --set-rpath '$ORIGIN/../lib/hemocore' "$stage/bin/hemocore"
deps=$(ldd "$stage/bin/hemocore")
if [[ "$deps" == *"not found"* || "$deps" != *"$stage/bin/../lib/hemocore/libwgpu_native.so"* && "$deps" != *"$stage/lib/hemocore/libwgpu_native.so"* ]]; then
    echo "Cannot resolve the staged runtime libraries:" >&2
    echo "$deps" >&2
    exit 1
fi
if $check; then
    echo "Selected components built. No system files changed."
    exit 0
fi

sudo modprobe hp_wmi || true
if $rgb; then
    sudo install -Dm644 "$stage/driver/hp_omen_rgb.ko" "$modules/extra/hp_omen_rgb.ko"
    sudo depmod -a "$kernel"
    sudo modprobe hp_omen_rgb || echo "RGB module unavailable. Check journalctl -k -b." >&2
    echo hp_omen_rgb > "$stage/hp_omen_rgb.conf"
    sudo install -Dm644 "$stage/hp_omen_rgb.conf" /etc/modules-load.d/hp_omen_rgb.conf
fi
sudo install -Dm755 daemon/hemocore_daemon.py /usr/local/lib/hemocore/hemocore_daemon.py
sudo install -Dm644 daemon/hemocore-daemon.service /etc/systemd/system/hemocore-daemon.service
sudo install -Dm755 "$stage/lib/hemocore/libwgpu_native.so" /usr/local/lib/hemocore/libwgpu_native.so
sudo install -Dm755 "$stage/bin/hemocore" /usr/local/bin/hemocore
sudo systemctl daemon-reload
sudo systemctl enable hemocore-daemon.service
sudo systemctl restart hemocore-daemon.service
sudo systemctl is-active hemocore-daemon.service
echo "Installed. Run /usr/local/bin/hemocore"
if [[ "$(command -v hemocore || true)" != /usr/local/bin/hemocore ]]; then
    echo "Check your PATH. An older launcher may take precedence: $(command -v hemocore || true)"
fi
