# HEMOCORE (Blood Edition)

Native GPU-accelerated fan speed, thermal profile, and 4-zone keyboard RGB studio for **HP OMEN 16** Linux laptops (tested on `16-xd0xxx` / board `8BCD`), written in the **[Blood](https://github.com/anomalyco/blood)** programming language (`pkg/ui` + `wgpu-native` v29 Wayland/Vulkan renderer).

## Highlights
- **Written in Blood (`0.0.30`)**: Uses Blood's retained/immediate GPU `pkg/ui` toolkit (`ui.app.Runner`, custom vector canvases, smooth exponential gauges, and responsive grids for tiling Wayland compositors like Hyprland).
- **Zero-Blocking Hardware Socket Engine (`unix_ipc.c` + `ipc.blood`)**: Dedicated background `AF_UNIX` `pthread` worker coalesces 60–144 Hz slider & canvas drags into 5 ordered slots (`< 1 µs` UI thread dispatch) and caches telemetry snapshots in memory.
- **Standalone 4-Zone RGB Kernel Driver (`driver/hp_omen_rgb.c`)**: Speaks HP BIOS WMI GUID `5FB7F034-2C63-45e9-BE91-3D44E2C707E4` command `0x20009` alongside mainline `hp_wmi` without unloading or conflicting with kernel fan/hotkey support.
- **Interactive Controls**:
  - **Vitals & Fans**: CPU/dGPU thermal gauges, spinning 6-blade RPM turbines, real-time 64-sample thermal/fan history chart, ACPI thermal profile switch (*Quiet*, *Balanced*, *Performance*), *Auto / Manual PWM / Max Blast / Blood Curve* modes, and a **direct drag-on-canvas fan curve editor**.
  - **Bloodlight 4-Zone RGB**: 80-key 4-zone OMEN keyboard visualizer, **2D Saturation × Value color pad + 360° rainbow hue bar**, `#RRGGBB` hex field, *Paint All 4 Zones* mode, zone shift/mirror/sync, 6 hardware-composited effects (*Static*, *Pulse*, *Blood Wave*, *Thermal*, *Spectrum*, *Strobe*), and 8 palettes.
  - **Presets**: Built-in profiles (*Silent Vein*, *Balanced Pulse*, *Bloodlust Overdrive*) + persistent custom presets.

## Build and install

On Arch Linux with the stock kernel, install the build and runtime dependencies. Substitute the matching headers for other kernels.

```bash
sudo pacman -S --needed git base-devel clang patchelf python kmod linux-headers wayland vulkan-icd-loader
```

Use a Wayland session with a working Vulkan driver. Install Blood 0.0.30 on your PATH or in `~/.blood/bin`. Extract wgpu-native v29 into `~/.local/wgpu-native` with both headers under `include/webgpu/` and `lib/libwgpu_native.so` under the same prefix.

```bash
git clone https://github.com/krvnn0/hemocore-blood.git
cd hemocore-blood
./install.sh
/usr/local/bin/hemocore
```

Run the installer as your regular user. It installs the bundled compiler wrapper if missing, runs checks and tests, builds the app and driver, then requests sudo to install the kernel module, runtime library, native executable and systemd service. Use `./install.sh --check` to validate the build without changing system files.

For updates, run `git pull --ff-only` and `./install.sh` in your checkout. Rerun the installer after changing kernels. The installed application runs independently of the checkout.

## Troubleshooting

- **Old version opens** — Run `type -a hemocore` to check for an older launcher in `~/.local/bin`. Use `/usr/local/bin/hemocore` directly or update the desktop shortcut.

- **Offline dashboard** — Check `systemctl status hemocore-daemon` and `journalctl -u hemocore-daemon -b`. The daemon uses `/run/hemocore.sock` with mode `0660` and tries to assign it to the `wheel` group. Check access with `ls -l /run/hemocore.sock` and `id`.
- **RGB unavailable** — Check `lsmod | grep hp_omen_rgb` and the kernel log with `journalctl -k -b`. Fan controls can still work without the RGB module.
