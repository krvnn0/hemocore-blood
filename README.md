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

## Build & Install

1. Install the [Blood toolchain](https://blood-lang.org) (`~/.blood/bin/blood`) and unpack `wgpu-native` v29 into `~/.local/wgpu-native` with the `wgpu-clang` wrapper (see `build.sh`).
2. Build and test the native Blood binary:
   ```bash
   ./build.sh
   ```
3. Install the `hp_omen_rgb` kernel module, `hemocore-daemon` systemd service, and `/usr/local/bin/hemocore` launcher:
   ```bash
   sudo ./install.sh
   ```
4. Launch with `hemocore`.
