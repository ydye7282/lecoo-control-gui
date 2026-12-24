<div align="center">

# Lecoo Control Center GUI

**A modern Windows desktop control center for Lecoo laptops**

<p>
  <a href="https://github.com/ydye7282/lecoo-control-gui/releases/latest">
    <img src="https://img.shields.io/github/v/release/ydye7282/lecoo-control-gui?style=flat-square&label=Release" alt="Latest Release" />
  </a>
  <a href="LICENSE">
    <img src="https://img.shields.io/github/license/ydye7282/lecoo-control-gui?style=flat-square&label=License" alt="License" />
  </a>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011%20(x64)-0078D4?style=flat-square" alt="Windows 10/11 x64" />
  <img src="https://img.shields.io/badge/UI-PySide6%20(Qt%206)-41CD52?style=flat-square&logo=qt&logoColor=white" alt="PySide6 Qt 6" />
  <a href="https://github.com/LaVashikk/Lecoo-Control-Center">
    <img src="https://img.shields.io/badge/Core-LaVashikk%2FLecoo--Control--Center-181717?style=flat-square&logo=github" alt="Upstream Core" />
  </a>
</p>

<p>
  <strong>English</strong> | <a href="README.md">简体中文</a> | <a href="README_RU.md">Русский</a> ·
  <a href="https://github.com/ydye7282/lecoo-control-gui/releases/latest">Download Latest</a> ·
  <a href="https://github.com/LaVashikk/Lecoo-Control-Center">Upstream Kernel Repo</a>
</p>

</div>

> **Upstream Kernel Attribution**: Built with **PySide6 (Qt 6)**, this project is an unofficial Windows graphical frontend for the open-source **[LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)** CLI (`lecoo-ctrl`) and EC daemon.
> If you find this useful, please consider **[starring the upstream kernel repository](https://github.com/LaVashikk/Lecoo-Control-Center)** as well! For hardware compatibility or EC protocol issues, please report them at [upstream Issues](https://github.com/LaVashikk/Lecoo-Control-Center/issues). For GUI, installer, or UX issues, open an issue in [this repository](https://github.com/ydye7282/lecoo-control-gui/issues).

---

## Table of Contents

- [Screenshots](#screenshots)
- [Features](#features)
- [Quick Start](#quick-start)
- [Step-by-Step Walkthroughs](#step-by-step-walkthroughs)
- [Safety & Runtime Architecture](#safety--runtime-architecture)
- [Build from Source](#build-from-source)
- [Changelog](#changelog)
- [Disclaimer](#disclaimer)
- [License, Font Notice & Credits](#license-font-notice--credits)

> **What's New (`v1.2.0`)**: Refactored to run under standard user privileges, introduced a Windows 11-style frameless window, and redesigned the Battery and Settings pages. [View full changelog →](#changelog)

---

## Screenshots

### Themes (Light / Dark)

| Light Mode | Dark Mode |
| :---: | :---: |
| ![English Light](docs/screenshots/shared/en-light.png) | ![English Dark](docs/screenshots/shared/en-dark.png) |

### Main Pages

| Battery, FlexiCharger & AC/DC Automation | Performance & Thermal |
| :---: | :---: |
| ![Battery](docs/screenshots/en/pages/01-battery_en.png) | ![Thermal](docs/screenshots/en/pages/02-thermal_en.png) |

| Lighting Control | Settings & Kernel Manager |
| :---: | :---: |
| ![Lighting](docs/screenshots/en/pages/03-lighting_en.png) | ![Settings](docs/screenshots/en/pages/04-settings_en.png) |

| Logs & Terminal |
| :---: |
| ![Terminal](docs/screenshots/en/pages/05-terminal_en.png) |

---

## Features

### Hardware Control & Automation

- **Battery & FlexiCharger Protection**: Live charge ring, capacity, health, cycle count, and real-time voltage readout; five hardware charge-limit presets (40% / 60% / 80% / 95% / 100%).
- **Power Source Automation**: Integrated into the Battery page—automatically applies your preferred power profile, keyboard backlight level, and power LED ring state on AC/DC transitions, even while minimized to the system tray.
- **Performance & Thermal**: Syncs EC power / TDP profiles (linked with `Fn+Q`), monitors live CPU / chassis temperatures and dual-fan RPM, and supports independent manual CPU / GPU fan PWM control.
- **Lighting Control**: Four-level keyboard backlight presets and power LED ring modes, with experimental breathing, sleep-mode, and flash preview effects unlocked in Advanced Mode.

### Kernel Management & Diagnostic Terminal

- **One-Click Kernel Manager**: Built-in `lecoo-control` version checks and update notifications, silent background install/upgrade, local core folder reuse, and clean one-click uninstall. Also includes optional **GitHub mirror acceleration** (intended for users in Mainland China or regions with slow GitHub access and enabled by default on Simplified Chinese systems; users elsewhere can leave it off and connect directly).
- **Logs & Dual Terminal (Advanced Mode)**: Read-only execution logs with copy and one-click diagnostic report export by default; unlocking **Advanced Mode** enables in-app `lecoo-ctrl` CLI input, **Dry Run simulation mode**, and an **external system terminal** (auto-exits after 15 min idle or minimizing to tray, with an optional per-session lock).

### Desktop Experience & Safeguards

- **Modern Frameless Window**: Minimal custom title bar retaining native Windows 11 rounded corners, theme-matched 1px border, Aero Snap support, and DPI-adaptive window sizing.
- **Themes & Multilingual UI**: Auto / Dark / Light themes (with automatic taskbar-aware tray icon contrast) and live switching across English, 简体中文, and Русский.
- **Autostart & Mistouch Protection**: Standard user logon autostart with silent start-to-tray option; global mouse-wheel protection against accidental dropdown, spinner, or slider edits; CLI path locked to `lecoo-ctrl` by default.

---

## Quick Start

### Requirements

- Windows 10 / Windows 11 (x64)
- Lecoo laptop model supported by [LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)
- Standard user privileges for everyday use (Administrator approval / UAC is needed only when installing, upgrading, or uninstalling the `lecoo-control` core service)

### Download & Setup

> [!WARNING]
> **Version Notice**: Please download the latest **`v1.2.0`** (or newer) release. Earlier versions (`v1.0.0` / `v1.1.0`) contain major functional flaws and require administrator privileges to function properly, carrying higher risk. They are kept for archival purposes only and are **strongly not recommended**.

Go to the **[GitHub Releases latest page](https://github.com/ydye7282/lecoo-control-gui/releases/latest)** and pick either build under `Assets` at the bottom:

1. **Portable**: Download `LCC-GUI-v1.2.0-Windows-Portable.zip`, extract, and run `LecooControlCenter.exe` (if you move the folder after enabling "Start at logon", toggle autostart off and on once in Settings to update the path).
2. **Installer (EN / ZH-CN / RU)**: Download `LCC-GUI-v1.2.0-Windows-Setup.exe` and follow the wizard—includes a standard Windows uninstaller entry.
3. **Install Backend Kernel**: Click the setup banner at the top (or open **Settings & Updates**) to download and silently install `lecoo-control` in one click (GitHub Mirror is only recommended for users in Mainland China or regions with slow GitHub access; users elsewhere can leave it disabled); the GUI connects automatically once installed.

### Checksum Verification (SHA-256)

Each release includes a `SHA256SUMS.txt` file containing the SHA-256 hashes for both the portable ZIP and installer EXE. Verify your download in PowerShell:

```powershell
Get-FileHash .\LCC-GUI-v1.2.0-Windows-Portable.zip -Algorithm SHA256
```

Compare the output `Hash` with the corresponding entry in `SHA256SUMS.txt`.

---

## Step-by-Step Walkthroughs

Expand each section below for illustrated guides covering core workflows.

### 1. One-Click `lecoo-control` Kernel Install & Update

<details>
<summary><b>Click to expand: 4-step visual guide</b></summary>
<br>

| 1. Check Kernel Version | 2. Confirm One-Click Install |
| :---: | :---: |
| ![Check Kernel Version](docs/screenshots/en/kernel-update/01-check-version_en.png) | ![Confirm One-Click Install](docs/screenshots/en/kernel-update/02-mirror-option_en.png) |

| 3. Download & Deploy | 4. Installed & Connected |
| :---: | :---: |
| ![Download & Deploy](docs/screenshots/en/kernel-update/03-downloading_en.png) | ![Installed & Connected](docs/screenshots/en/kernel-update/04-installed-done_en.png) |

</details>

### 2. Diagnostic Logs & Advanced Terminal

<details>
<summary><b>Click to expand: 3-step visual guide</b></summary>
<br>

| 1. Read-Only Logs & Export | 2. Unlock Advanced Mode |
| :---: | :---: |
| ![Read-Only Logs & Export](docs/screenshots/en/terminal-logs/01-readonly-export_en.png) | ![Unlock Advanced Mode](docs/screenshots/en/terminal-logs/02-unlock-advanced_en.png) |

| 3. Built-in Terminal (Also Unlocks Dry Run & External Terminal) |
| :---: |
| ![Built-in Terminal](docs/screenshots/en/terminal-logs/03-builtin-terminal_en.png) |

</details>

---

## Safety & Runtime Architecture

- **Fan Overheat & Stall Safeguards**: Setting fan speed below 30% (PWM < 76) requires Advanced Mode plus confirmation; a background thermal watchdog monitors CPU temperature and automatically wakes fans and restores EC Auto if CPU stays ≥90°C; stalled or low-speed fans receive a kickstart PWM pulse before switching back to EC Auto; quitting while low-speed manual fans are active prompts you to restore Auto first.
- **`PowerModeUtility` Conflict Protection**: Automatically detects if the official `PowerModeUtility` is running and locks power-profile controls (and skips profile writes during AC/DC automation) to prevent conflicting writes, while keeping keyboard backlight and LED ring automation active.
- **Lightweight Tray Footprint**: Auto-refresh intervals for Battery, Thermal, and Lighting are independently configurable from `0` to `300` seconds (`0` disables periodic polling while still syncing on open or tab switch). Switching tabs, minimizing, or closing to tray pauses polling and trims working-set memory.
- **Zero GUI Telemetry & Clean Removal**: **This GUI itself contains no telemetry, analytics, or data collection of any kind.** Anonymous telemetry belongs strictly to the upstream `lecoo-control` kernel, whose default behavior this GUI respects without tampering (users can toggle it anytime via CLI in Advanced Mode). The GUI runs under standard user privileges without creating elevated Scheduled Tasks; uninstalling the setup build cleans up autostart entries and desktop shortcuts (and optionally removes saved preferences), and the core service can be uninstalled cleanly in one click from Settings.

---

## Build from Source

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run unit tests
python -m unittest discover -v

# 4. Launch the application
python main.py

# 5. Build portable ZIP & SHA256SUMS.txt (requires PyInstaller)
python build_exe.py

# 6. (Optional) Refresh all checksums after compiling installer.iss with Inno Setup 6
python build_exe.py --checksums
```

---

## Changelog

### `v1.2.0` (Recommended)

- **Privilege Architecture Overhaul**: Removed elevated Scheduled Tasks and UAC-elevation workflows; daily operation, hardware control, and logon autostart now run strictly under standard user privileges.
- **Frameless Window Redesign**: Added a custom minimal title bar with native Windows 11 rounded corners, theme-matched 1px border, Aero Snap support, and DPI-adaptive initial sizing.
- **UI & Layout Refinements**: Reorganized the Battery page with card containers and integrated AC/DC power automation; consolidated startup/tray controls into the kernel card on Settings with a new GUI version badge.
- **Bug Fixes & Installer Cleanup**: Fixed missed backlight pill updates on Battery page auto-refresh and localized `sc query` output decoding; installer now also cleans up the current-user autostart registry entry on uninstall.

<details>
<summary><b>Older Releases (Archival only — major functional flaws & requires admin rights; strongly not recommended)</b></summary>
<br>

- **`v1.1.0`** *(Archival · Not recommended)*: Added Russian localization, multilingual installer wizard, and kernel install/upgrade refinements.
- **`v1.0.0`** *(Archival · Not recommended)*: Initial release with Battery/FlexiCharger, Thermal/Fan control, Lighting, AC/DC automation, one-click kernel manager, and Logs/Dual Terminal.

</details>

---

## Disclaimer

Please read the following risk notice and liability boundary carefully before using this software:

1. **Inherent Hardware Risks**: Low-level Embedded Controller (EC) reads and writes—including fan curves, power profiles, charging limits, and LED control—carry inherent risks such as overheating, unexpected shutdowns, battery or firmware anomalies, system instability, or potential warranty implications. Before enabling these controls, please verify that your laptop model is supported at **[LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)** and review the upstream hardware disclaimer.
2. **Responsibility Boundary (GUI vs. Kernel)**: **Lecoo Control Center GUI** is strictly a graphical frontend wrapper that dispatches commands to the upstream `lecoo-ctrl` CLI and EC daemon. **This GUI does not directly implement EC register writes or low-level hardware drivers.** All underlying hardware interaction, EC compatibility, kernel telemetry behavior, and hardware-level effects stem from the upstream `lecoo-control` kernel and the user's decision to execute those commands.
3. **No Warranty**: In accordance with the [MIT License](LICENSE), this software is provided **"AS IS"**, without warranty of any kind, express or implied, including but not limited to warranties of merchantability, fitness for a particular purpose, and non-infringement. The author of this GUI accepts no liability for any hardware damage, data loss, warranty claims, or other damages arising from the use of this software or any third-party kernel/tools it invokes. By downloading or running this application, you acknowledge and assume all associated risks.

---

## License, Font Notice & Credits

- **License**: Licensed under the [MIT License](LICENSE).
- **Upstream Kernel**: Powered by **[LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)**. Many thanks to the upstream author for reverse-engineering, maintaining, and open-sourcing Lecoo EC control.
- **Font Notice**: Bundles **HarmonyOS Sans SC**, copyright Huawei Device Co., Ltd., redistributed under Huawei's free-for-commercial-use font license. See [`assets/fonts/LICENSE.txt`](assets/fonts/LICENSE.txt) for the full license text.
- **Third-Party Notices**: Built with Python, **PySide6 (Qt 6)**, and packaged on Windows with Inno Setup. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for complete third-party license notices and attributions.
