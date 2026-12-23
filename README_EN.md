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
  <a href="https://github.com/ydye7282/lecoo-control-gui/releases">Download Releases</a> ·
  <a href="https://github.com/LaVashikk/Lecoo-Control-Center">Upstream Kernel Repo</a>
</p>

</div>

> **Upstream Kernel Attribution**: Built with **PySide6 (Qt 6)**, this project is an unofficial Windows graphical frontend for the open-source **[LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)** CLI (`lecoo-ctrl`) and EC daemon.
> If you find this useful, please consider **[starring the upstream kernel repository](https://github.com/LaVashikk/Lecoo-Control-Center)** as well! For hardware compatibility or EC protocol issues, please report them at [upstream Issues](https://github.com/LaVashikk/Lecoo-Control-Center/issues). For GUI, installer, or UX issues, open an issue in [this repository](https://github.com/ydye7282/lecoo-control-gui/issues).

---

## Table of Contents

- [Screenshots](#screenshots)
- [Features](#features)
- [Installation & First-Time Setup](#installation--first-time-setup)
- [Step-by-Step Walkthroughs](#step-by-step-walkthroughs)
- [Architecture & Safety Boundaries](#architecture--safety-boundaries)
- [Checksum Verification (SHA-256)](#checksum-verification-sha-256)
- [Build from Source](#build-from-source)
- [Disclaimer](#disclaimer)
- [License, Font Notice & Credits](#license-font-notice--credits)

---

## Screenshots

> **Screenshot Version Note**: The English and Chinese screenshots below were captured on `v1.0.0` (while the Russian theme previews are from `v1.1.0`). `v1.1.0` focuses on adding Russian localization and refining the installer/upgrade flow; core UI layouts and features remain consistent with the illustrations.

### Themes & Multilingual UI (Light / Dark × English / 简体中文 / Русский)

| English · Light | English · Dark |
| :---: | :---: |
| ![English Light](docs/screenshots/shared/en-light.png) | ![English Dark](docs/screenshots/shared/en-dark.png) |

| 简体中文 · 浅色 | 简体中文 · 深色 |
| :---: | :---: |
| ![Chinese Light](docs/screenshots/shared/zh-light.png) | ![Chinese Dark](docs/screenshots/shared/zh-dark.png) |

| Русский · Светлая | Русский · Тёмная |
| :---: | :---: |
| ![Russian Light](docs/screenshots/shared/ru-light.png) | ![Russian Dark](docs/screenshots/shared/ru-dark.png) |

### Main Pages & System Tray

| Battery & FlexiCharger | Performance & Thermal |
| :---: | :---: |
| ![Battery](docs/screenshots/en/pages/01-battery_en.png) | ![Thermal](docs/screenshots/en/pages/02-thermal_en.png) |

| Lighting & AC/DC Automation | Settings & Kernel Manager |
| :---: | :---: |
| ![Lighting](docs/screenshots/en/pages/03-lighting_en.png) | ![Settings](docs/screenshots/en/pages/04-settings_en.png) |

| Logs & Terminal | System Tray Menu |
| :---: | :---: |
| ![Terminal](docs/screenshots/en/pages/05-terminal_en.png) | ![Tray Menu](docs/screenshots/en/extras/tray-menu_en.png) |

---

## Features

- **Battery & FlexiCharger Protection**: Live charge ring, capacity, health, cycle count, voltage readout, and hardware charge-limit presets (40% / 60% / 80% / 95% / 100%).
- **Power Source Automation**: Automatically applies your preferred performance profile, keyboard backlight level, and power LED ring state on AC/DC transitions, even while minimized to the system tray.
- **Performance & Thermal**: Power mode switching, real-time temperature/fan telemetry, and independent manual CPU/GPU fan control with overheat protection.
- **Lighting Control**: Keyboard backlight brightness and indicator/power LED ring settings.
- **One-Click Kernel Management**: Built-in `lecoo-control` version check, optional GitHub mirror acceleration, and one-click download, install, upgrade, local cache reuse, and uninstall—no manual script wrangling required.
- **UAC-Free Elevation & Autostart**: Hardware writes require administrator privileges. Deploy a Windows Task Scheduler entry in one click so both autostart and desktop shortcut launches run elevated seamlessly without repeated UAC prompts.
- **Logs & Dual Terminal (Advanced Mode)**: The Logs & Terminal tab records every CLI call and supports exporting diagnostic reports. Unlocking **Advanced Mode** turns the log pane into an **in-app terminal** for direct `lecoo-ctrl` commands with **Dry Run simulation mode**, alongside a button to launch an **external native system terminal window**.
- **Clean UX & Safeguards**: Auto / Dark / Light themes, English, Chinese & Russian UI, global mouse-wheel protection against accidental dropdown/spinner edits, and a locked-by-default CLI path (`lecoo-ctrl`).

---

## Installation & First-Time Setup

### Requirements

- Windows 10 / Windows 11 (x64)
- Lecoo laptop model supported by [LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)
- Administrator privileges for EC writes (one-click UAC-free task deployment available in Settings)

### Downloads & Setup

Download the latest release from [GitHub Releases](https://github.com/ydye7282/lecoo-control-gui/releases):

1. **Portable**: Extract `LCC-GUI-v1.1.0-Windows-Portable.zip` to a fixed folder and run `LecooControlCenter.exe` (avoid moving the folder after deploying the UAC-free scheduled task, or redeploy it once moved).
2. **Installer (EN / ZH-CN / RU)**: Run `LCC-GUI-v1.1.0-Windows-Setup.exe` and follow the wizard—uses a fixed installation path and includes a standard Windows uninstaller entry.
3. **Install Backend Kernel**: Open **Settings & Updates** inside the app to check for updates and download/install `lecoo-control` in one click.

---

## Step-by-Step Walkthroughs

Expand each section below for illustrated guides covering core setup and advanced features.

### 1. One-Click `lecoo-control` Kernel Install & Update

<details>
<summary><b>Click to expand: 4-step visual guide</b></summary>
<br>

| 1. Check Kernel Version | 2. Optional GitHub Mirror |
| :---: | :---: |
| ![Check Kernel Version](docs/screenshots/en/kernel-update/01-check-version_en.png) | ![Optional GitHub Mirror](docs/screenshots/en/kernel-update/02-mirror-option_en.png) |

| 3. Download & Deploy | 4. Installed & Verified |
| :---: | :---: |
| ![Download & Deploy](docs/screenshots/en/kernel-update/03-downloading_en.png) | ![Installed & Verified](docs/screenshots/en/kernel-update/04-installed-done_en.png) |

</details>

### 2. UAC-Free Admin Elevation Setup

<details>
<summary><b>Click to expand: 4-step visual guide</b></summary>
<br>

| 1. Initial Privilege Status | 2. Deploy Scheduled Task |
| :---: | :---: |
| ![Initial Privilege Status](docs/screenshots/en/uac-admin/01-normal-status_en.png) | ![Deploy Scheduled Task](docs/screenshots/en/uac-admin/02-deploy-action_en.png) |

| 3. Elevated Mode Active | 4. Task Scheduler Verification |
| :---: | :---: |
| ![Elevated Mode Active](docs/screenshots/en/uac-admin/03-elevated-active_en.png) | ![Task Scheduler Verification](docs/screenshots/en/uac-admin/04-task-scheduler_en.png) |

</details>

### 3. Diagnostic Logs & Dual Terminal Mode

<details>
<summary><b>Click to expand: 4-step visual guide</b></summary>
<br>

| 1. Read-Only Logs & Export | 2. Unlock Advanced Mode |
| :---: | :---: |
| ![Read-Only Logs & Export](docs/screenshots/en/terminal-logs/01-readonly-export_en.png) | ![Unlock Advanced Mode](docs/screenshots/en/terminal-logs/02-unlock-advanced_en.png) |

| 3. Built-in Terminal | 4. External Command Prompt (CMD) |
| :---: | :---: |
| ![Built-in Terminal](docs/screenshots/en/terminal-logs/03-builtin-terminal_en.png) | ![External Command Prompt](docs/screenshots/en/terminal-logs/04-external-cmd_en.png) |

</details>

---

## Architecture & Safety Boundaries

- **Zero GUI Telemetry & Respect for Upstream**: This GUI itself contains **no telemetry, analytics, or data collection of any kind**. Anonymous telemetry is a feature of the upstream [LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center) kernel (helping its author improve hardware compatibility). This GUI preserves the upstream author's default behavior without silently altering it; users who prefer to inspect or disable kernel telemetry can do so anytime via CLI in Advanced Mode.
- **Lightweight Tray Footprint**: Auto-refresh intervals for Battery, Thermal, and Lighting can each be configured from `0` to `300` seconds (`0` disables automatic refresh, reading only when opening or switching to a tab). Switching tabs, minimizing, or closing to the system tray automatically pauses UI data updates so background CPU and memory usage stay minimal.
- **`PowerModeUtility` Conflict Protection**: Automatically detects if the official `PowerModeUtility` is running and locks/skips power-profile writes during AC/DC transitions to avoid conflicting hardware writes, while keeping keyboard backlight and power LED ring automation active.
- **Clean Removal**: Clicking **Revoke Administrator Privileges** removes the Windows Scheduled Tasks for UAC-free elevation and autostart (optionally clearing saved registry preferences and desktop shortcuts as well); uninstalling the kernel cleans up its service deployment too, leaving no leftover clutter.

---

## Checksum Verification (SHA-256)

Each release includes a single `SHA256SUMS.txt` containing the SHA-256 hashes for both the portable ZIP and installer EXE. Verify your download in PowerShell:

```powershell
Get-FileHash .\LCC-GUI-v1.1.0-Windows-Portable.zip -Algorithm SHA256
```

Compare the output `Hash` with the corresponding entry in `SHA256SUMS.txt`.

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

## Disclaimer

Please read the following risk notice and liability boundary carefully before using this software:

1. **Inherent Hardware Risks**: Low-level Embedded Controller (EC) reads and writes—including fan curves, power profiles, charging limits, and LED control—carry inherent risks such as overheating, unexpected shutdowns, battery or firmware anomalies, system instability, or potential warranty implications. Before enabling these controls, please verify that your laptop model is supported at **[LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)** and review the upstream hardware disclaimer.
2. **Responsibility Boundary (GUI vs. Kernel)**: **Lecoo Control Center GUI** is strictly a graphical frontend wrapper that dispatches commands to the upstream `lecoo-ctrl` CLI and EC daemon. **This GUI does not directly implement EC register writes or low-level hardware drivers.** All underlying hardware interaction, EC compatibility, kernel telemetry behavior, and hardware-level effects stem from the upstream `lecoo-control` kernel and the user's decision to execute those commands.
3. **No Warranty**: In accordance with the [MIT License](LICENSE), this software is provided **"AS IS"**, without warranty of any kind, express or implied, including but not limited to warranties of merchantability, fitness for a particular purpose, and non-infringement. The author of this GUI accepts no liability for any hardware damage, data loss, warranty claims, or other damages arising from the use of this software or any third-party kernel/tools it invokes. By downloading or running this application, you acknowledge and assume all associated risks.

---

## License, Font Notice & Credits

- **License**: Licensed under the [MIT License](LICENSE).
- **Upstream Kernel**: Powered by **[LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)**. Many thanks to the upstream author for reverse-engineering, maintaining, and open-sourcing Lecoo EC control.
- **Font Notice**: Bundles **HarmonyOS Sans SC**, copyright Huawei Device Co., Ltd., redistributed under Huawei's free-for-commercial-use font license. See [`HarmonyOS_Sans_SC/LICENSE.txt`](HarmonyOS_Sans_SC/LICENSE.txt) for the full license text.
- **Third-Party Notices**: Built with Python, **PySide6 (Qt 6)**, and packaged on Windows with Inno Setup. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for complete third-party license notices and attributions.