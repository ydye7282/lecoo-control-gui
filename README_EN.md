# Lecoo Control Center GUI

**English** | [简体中文](README.md)

A Windows desktop GUI built with **PySide6 (Qt 6)** for Lecoo laptops, acting as a graphical frontend for the open-source [LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center) CLI and EC daemon.

## Features

- **Battery & FlexiCharger Protection**: Live charge ring, capacity, health, cycle count, voltage readout, and hardware charge-limit presets (40% / 60% / 80% / 95% / 100%).
- **Power Source Automation**: Automatically applies your preferred performance profile, keyboard backlight level, and power LED ring state on AC/DC transitions, even while minimized to the system tray.
- **Performance & Thermal**: Power mode switching, real-time temperature/fan telemetry, and manual fan control.
- **Lighting Control**: Keyboard backlight brightness and indicator/power LED ring settings.
- **One-Click Kernel Management**: Built-in `lecoo-control` version check, optional GitHub mirror acceleration, and one-click download, install, upgrade, local cache reuse, and uninstall—no manual script wrangling required.
- **UAC-Free Elevation & Autostart**: Hardware writes require administrator privileges. Deploy a Windows Task Scheduler entry in one click so both autostart and desktop shortcut launches run elevated seamlessly without repeated UAC prompts.
- **Logs & Dual Terminal (Advanced Mode)**: The Logs & Terminal tab records every CLI call and supports exporting diagnostic reports. Unlocking **Advanced Mode** turns the log pane into an **in-app terminal** for direct `lecoo-ctrl` commands, alongside a button to launch an **external native system terminal window**.
- **Clean UX & Safeguards**: Auto / Dark / Light themes, Chinese & English UI, global mouse-wheel protection against accidental dropdown/spinner edits, and a locked-by-default CLI path (`lecoo-ctrl`).

## Architecture & Safety Boundaries

- **Zero GUI Telemetry & Respect for Upstream**: This GUI itself contains **no telemetry, analytics, or data collection of any kind**. Anonymous telemetry is a feature of the upstream `lecoo-control` kernel (helping its author improve hardware compatibility). This GUI preserves the upstream author's default behavior without silently altering it; users who prefer to inspect or disable kernel telemetry can do so anytime via CLI in Advanced Mode.
- **Lightweight Tray Footprint**: Auto-refresh intervals for Battery, Thermal, and Lighting can each be configured from `0` to `300` seconds (`0` disables automatic refresh, reading only when opening or switching to a tab). Switching tabs, minimizing, or closing to the system tray automatically pauses UI data updates so background CPU and memory usage stay minimal.
- **`PowerModeUtility` Conflict Protection**: Automatically detects if the official `PowerModeUtility` is running and locks/skips power-profile writes during AC/DC transitions to avoid conflicting hardware writes, while keeping keyboard backlight and power LED ring automation active.
- **Clean Removal**: Clicking **Revoke Administrator Privileges** removes both the scheduled elevation task and autostart registry entries; uninstalling the kernel cleans up its service deployment as well, leaving no leftover clutter.

## Requirements

- Windows 10 / Windows 11 (x64)
- Lecoo laptop model supported by `LaVashikk/Lecoo-Control-Center`
- Administrator privileges for EC writes (one-click UAC-free task deployment available in Settings)

## Installation

Download the latest release from [GitHub Releases](https://github.com/ydye7282/lecoo-control-gui/releases):

1. **Portable**: Extract `LCC-GUI-v1.0.0-Windows-Portable.zip` to a fixed folder and run `LecooControlCenter.exe` (avoid moving the folder after deploying the UAC-free scheduled task, or redeploy it once moved).
2. **Installer**: Run `LCC-GUI-v1.0.0-Windows-Setup.exe` and follow the wizard.
3. **Install Backend Kernel**: Open **Settings & Updates** inside the app to download and install `lecoo-control` in one click.

## Checksum Verification (SHA-256)

Each release includes a single `SHA256SUMS.txt` containing the SHA-256 hashes for both the portable ZIP and installer EXE. Verify your download in PowerShell:

```powershell
Get-FileHash .\LCC-GUI-v1.0.0-Windows-Portable.zip -Algorithm SHA256
```

## Build from Source

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m unittest discover -v
python main.py

# Build portable package & SHA256SUMS.txt
python build_exe.py

# (Optional) Refresh checksums after compiling installer.iss with Inno Setup 6
python build_exe.py --checksums
```

## License & Credits

- Licensed under the [MIT License](LICENSE).
- Powered by [LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center). Thanks to the upstream author for open-sourcing Lecoo EC control.
- Bundles **HarmonyOS Sans SC** under Huawei's free-for-commercial-use font license. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for full notices.
