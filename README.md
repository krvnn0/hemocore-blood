# HEMOCORE

A [Blood](https://github.com/anomalyco/blood) desktop app for editing fan curves, four-zone keyboard colors and thermal presets. On compatible HP OMEN laptops running Linux, it also monitors temperatures and fan speeds and sends settings to the hardware.

[Download source ZIP](https://github.com/krvnn0/hemocore-blood/archive/refs/heads/main.zip) · [Blood downloads](https://github.com/anomalyco/blood/releases) · [wgpu-native v29](https://github.com/gfx-rs/wgpu-native/releases/tag/v29.0.1.1)

## Compatibility

| Platform | Available features | Verification |
| --- | --- | --- |
| Linux with Wayland and systemd | Editor, telemetry, hardware controls where supported | Build tested on Arch Linux. Reference laptop is the OMEN 16-xd0xxx, board 8BCD. |
| Windows 10/11 x64 | Experimental local preset editor | Native build unverified |
| macOS 15+ on Apple Silicon | Experimental local preset editor | Native build unverified |

The Blood app handles the interface, curve editing, color conversion, preset storage and diagnostics. Linux hardware access uses a C socket client, Python service and optional C kernel module. Windows and macOS builds have no hardware backend. They can edit settings locally and cannot change physical fan speeds or lighting.

OMEN firmware varies by model. In **Presets & System**, check the detected model, board, readable HP PWM channels and firmware profiles. A readable sensor does not guarantee write access. The editor offers two fan channels and four lighting zones. Per-key RGB and other zone layouts are unsupported. Use firmware Auto mode when sensor readings are missing or unreliable.

## Download

Extract the source ZIP and open a terminal in the extracted folder, or use Git on any desktop platform.

```sh
git clone https://github.com/krvnn0/hemocore-blood.git
cd hemocore-blood
```

Use [Blood 0.0.30](https://github.com/anomalyco/blood/releases/tag/v0.0.30), the compiler used for this build. Follow the [toolchain setup guide](https://github.com/anomalyco/blood#get-started) for your OS. Ensure `blood` is on PATH and run `blood --version`. The first build needs network access to fetch the locked Blood packages.

## Linux

Use Clang 19 or newer, a working Vulkan driver and a Wayland session. For Arch Linux with the stock kernel, install these dependencies. Use matching headers for custom kernels. The RGB module alone requires kernel headers.

```bash
sudo pacman -S --needed base-devel clang patchelf python kmod linux-headers wayland vulkan-icd-loader libxcb libxkbcommon freetype2 harfbuzz fontconfig unzip
```

Download the Linux release ZIP for your CPU from [wgpu-native v29](https://github.com/gfx-rs/wgpu-native/releases/tag/v29.0.1.1). Replace the placeholder path below with the downloaded archive.

```bash
export PATH="$HOME/.blood/bin:$PATH"
mkdir -p ~/.local/wgpu-native
unzip /path/to/wgpu-native.zip -d ~/.local/wgpu-native
ls ~/.local/wgpu-native/include/webgpu/{webgpu,wgpu}.h ~/.local/wgpu-native/lib/libwgpu_native.so
```

Run these commands as your regular user. Start with the driver-free installation on an unfamiliar OMEN model.

```bash
./install.sh --check --no-rgb
./install.sh --no-rgb
/usr/local/bin/hemocore
```

For a compatible four-zone keyboard, use the following instead.

```bash
./install.sh --check
./install.sh
/usr/local/bin/hemocore
```

The installer builds and tests before requesting sudo. It installs the app, graphics library and systemd service. The full installation also builds and loads the RGB module. The check option skips system changes. Both paths install the user-local compiler wrapper if missing. The no-RGB option skips driver installation and leaves any previously installed driver intact.

To update a Git checkout, run `git pull --ff-only` and repeat your installation command. Rebuild the module after kernel changes. For the app alone, run `./build.sh` and launch `./hemocore-blood`.

## Windows preset editor

Install the experimental x64 Blood toolchain and its required compiler and Windows SDK using the [Windows bootstrap guide](https://github.com/anomalyco/blood/blob/main/docs/windows-bootstrap.md). From PowerShell in the source directory, run each command after the previous one succeeds.

```powershell
blood check
blood test
blood build hemocore_blood.main -o hemocore.exe
.\hemocore.exe
```

## macOS preset editor

Install Xcode Command Line Tools with `xcode-select --install` and Apple Clang 17+ or Clang 18+. After installing Blood, run the following from the source directory.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check && blood test && blood build hemocore_blood.main -o ./hemocore
./hemocore
```

## Move presets between machines

Close the app before copying `blood_presets.json`. Back up the destination file first. Review the curve and zone settings before applying a preset on another laptop.

| OS | Default folder |
| --- | --- |
| Linux | `~/.config/hemocore` or `$XDG_CONFIG_HOME/hemocore` |
| Windows | `%APPDATA%\Hemocore` |
| macOS | `~/Library/Application Support/Hemocore` |

## Linux troubleshooting

- **Old version opens** — Run `type -a hemocore` and check the desktop shortcut. Launch `/usr/local/bin/hemocore` directly.
- **Offline** — Inspect `systemctl status hemocore-daemon`, `journalctl -u hemocore-daemon -b` and `ls -l /run/hemocore.sock`. The service tries to assign the socket to the wheel group with mode 0660.
- **RGB unavailable** — Check `lsmod | grep hp_omen_rgb` and `journalctl -k -b`. Use the no-RGB installation if firmware support is unknown.
