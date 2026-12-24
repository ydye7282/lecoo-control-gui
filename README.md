<div align="center">

# Lecoo Control Center GUI

**为联想来酷（Lecoo）笔记本打造的现代 Windows 图形化控制中心**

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
  <a href="README_EN.md">English</a> | <strong>简体中文</strong> | <a href="README_RU.md">Русский</a> ·
  <a href="https://github.com/ydye7282/lecoo-control-gui/releases/latest">下载最新版</a> ·
  <a href="https://github.com/LaVashikk/Lecoo-Control-Center">前往底层内核仓库</a>
</p>

</div>

> **上游内核联动说明**：本项目基于 **PySide6 (Qt 6)** 开发，是开源项目 **[LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)** 的非官方 Windows 图形化前端，通过调用其 `lecoo-ctrl` 命令行与 EC 守护服务完成硬件读写。
> 如果这个项目帮到了你，欢迎顺手去 **[上游内核仓库点个 Star](https://github.com/LaVashikk/Lecoo-Control-Center)**！底层硬件兼容与 EC 协议问题请前往 [上游 Issues](https://github.com/LaVashikk/Lecoo-Control-Center/issues) 反馈，界面、安装与交互问题请提交至 [本仓库 Issues](https://github.com/ydye7282/lecoo-control-gui/issues)。

---

## 目录

- [界面预览](#界面预览)
- [功能特性](#功能特性)
- [快速开始](#快速开始)
- [核心操作图解](#核心操作图解)
- [安全防护与运行机制](#安全防护与运行机制)
- [从源码运行与打包](#从源码运行与打包)
- [更新日志](#更新日志)
- [免责声明](#免责声明)
- [开源协议、字体版权与致谢](#开源协议字体版权与致谢)

> **最新动态（`v1.2.0`）**：权限架构重构为标准用户权限运行，全新 Windows 11 风格无边框窗口上线，电池页与设置页布局全面焕新。[查看完整更新日志 →](#更新日志)

---

## 界面预览

### 主题外观（浅色 / 深色）

| 浅色模式 | 深色模式 |
| :---: | :---: |
| ![简体中文浅色](docs/screenshots/shared/zh-light.png) | ![简体中文深色](docs/screenshots/shared/zh-dark.png) |

### 核心功能页面

| 电池、充电与供电联动 | 性能与散热监控 |
| :---: | :---: |
| ![电池页](docs/screenshots/zh/pages/01-battery.png) | ![散热页](docs/screenshots/zh/pages/02-thermal.png) |

| 灯光控制 | 设置与内核管理 |
| :---: | :---: |
| ![灯光页](docs/screenshots/zh/pages/03-lighting.png) | ![设置页](docs/screenshots/zh/pages/04-settings.png) |

| 日志与终端 |
| :---: |
| ![终端页](docs/screenshots/zh/pages/05-terminal.png) |

---

## 功能特性

### 硬件控制与场景自动化

- **电池与充电保护**：展示电量环、当前容量、电池健康度、循环次数与实时电压；支持硬件级 FlexiCharger 五档充电上限（40% / 60% / 80% / 95% / 100%）切换。
- **供电场景联动**：集成于电池页，自动响应电源插拔切换，分别在接通电源（AC）与电池供电（DC）时自动应用预设的电源档位、键盘背光亮度与电源 LED 环状态，最小化至系统托盘后依然生效。
- **性能与散热控制**：同步 EC 电源 / TDP 档位（与 `Fn+Q` 底层联动），实时监控 CPU / 机身温度与双风扇转速，并支持 CPU / GPU 独立风扇手动 PWM 调速。
- **灯光控制**：支持键盘四档背光与电源 LED 环预设切换；开启高级模式后可解锁呼吸灯效、睡眠灯效与单次闪烁预览等实验功能。

### 内核托管与诊断终端

- **一站式内核管理**：内置 `lecoo-control` 版本检查与更新提醒，支持一键下载、后台静默安装/升级、复用本地内核目录以及一键卸载；内置可选 **GitHub 镜像加速**（简体中文系统默认开启，建议中国大陆等访问 GitHub 较慢地区的用户保持开启；其他网络通畅地区无需开启，直连即可）。
- **日志与高级模式双终端**：默认只读记录全部 CLI 执行日志，支持复制与一键导出包含系统环境概况的诊断报告；解锁**高级模式**后开放内置命令行输入、**模拟模式（Dry Run）**及一键唤起**外部系统终端**（默认 15 分钟无操作或最小化至托盘自动退出，亦支持本次会话手动锁定）。

### 桌面交互与体验细节

- **现代无边框窗口**：自定义极简无边框标题栏，保留 Windows 11 原生圆角、主题联动 1px 边框与贴边分屏特性，并按屏幕分辨率与缩放比例自适应落位。
- **多主题与多语言**：支持浅色 / 深色 / 跟随系统三态主题（系统托盘图标随任务栏深浅色自动反色），以及简体中文 / English / Русский 实时热切换。
- **开机自启与防误触**：支持标准开机自启与启动不显示窗口直入托盘；全局屏蔽滚轮误改下拉框、数字框与滑块；CLI 路径默认锁定为 `lecoo-ctrl`，防止普通使用时误改导致控制失效。

---

## 快速开始

### 系统要求

- Windows 10 / Windows 11（64 位）
- 确认你的来酷机型位于 [LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center) 的支持列表中
- 日常运行仅需标准用户权限；仅在首次安装、升级或卸载 `lecoo-control` 底层系统服务时需要一次管理员授权（UAC）

### 下载与部署

> [!WARNING]
> **版本选择提示**：请直接下载最新的 **`v1.2.0`**（及以上）正式版。早期版本（`v1.0.0` / `v1.1.0`）存在重大功能缺陷，且必须获取管理员权限才能正常运行，风险较大，仅作历史迭代留档，**强烈不推荐下载使用**。

前往 **[GitHub Releases 最新版下载页](https://github.com/ydye7282/lecoo-control-gui/releases/latest)**，在页面底部的 `Assets` 中按需选择以下任一版本：

1. **便携版（免安装）**：下载 `LCC-GUI-v1.2.0-Windows-Portable.zip`，解压后直接运行 `LecooControlCenter.exe`（若开启「开机时自动运行」后移动了文件夹，在设置页重新勾选一次即可更新路径）。
2. **安装版（中 / 英 / 俄三语向导）**：下载 `LCC-GUI-v1.2.0-Windows-Setup.exe`，按向导安装即可，自带标准 Windows 卸载项。
3. **首次配置底层内核**：打开软件后点击顶部引导横幅（或进入「设置与更新」），一键下载并静默安装 `lecoo-control` 内核（中国大陆地区建议保持开启 GitHub 镜像加速，其他地区直接关闭直连即可），装好后自动连接并同步硬件状态。

### 文件完整性校验（SHA-256）

每次发布均会在 Release 附件中提供 `SHA256SUMS.txt`，汇总当次便携版与安装版的校验值。下载后可在 PowerShell 中运行以下命令核对：

```powershell
Get-FileHash .\LCC-GUI-v1.2.0-Windows-Portable.zip -Algorithm SHA256
```

将输出的 `Hash` 值与 `SHA256SUMS.txt` 中对应文件的校验值比对一致即可放心使用。

---

## 核心操作图解

展开下方折叠面板，即可查看核心功能的逐步骤操作演示。

### 1. `lecoo-control` 内核一键下载与更新

<details>
<summary><b>点击展开：4 步图文演示</b></summary>
<br>

| 1. 检查内核版本 | 2. 确认一键下载与安装 |
| :---: | :---: |
| ![检查内核版本](docs/screenshots/zh/kernel-update/01-check-version.png) | ![确认一键下载与安装](docs/screenshots/zh/kernel-update/02-mirror-option.png) |

| 3. 自动下载与部署 | 4. 安装完成并自动连接 |
| :---: | :---: |
| ![自动下载与部署](docs/screenshots/zh/kernel-update/03-downloading.png) | ![安装完成并自动连接](docs/screenshots/zh/kernel-update/04-installed-done.png) |

</details>

### 2. 日志诊断与高级模式终端

<details>
<summary><b>点击展开：3 步图文演示</b></summary>
<br>

| 1. 只读日志与报告导出 | 2. 解锁高级模式确认 |
| :---: | :---: |
| ![只读日志与报告导出](docs/screenshots/zh/terminal-logs/01-readonly-export.png) | ![解锁高级模式确认](docs/screenshots/zh/terminal-logs/02-unlock-advanced.png) |

| 3. 内置终端交互（同步解锁模拟模式与外部终端） |
| :---: |
| ![内置终端交互](docs/screenshots/zh/terminal-logs/03-builtin-terminal.png) |

</details>

---

## 安全防护与运行机制

- **风扇过热与故障保护**：手动风扇转速低于 30%（PWM < 76）需先解锁高级模式并二次确认；处于低速手动状态时，后台安全看门狗持续监测 CPU 温度，连续达到 90°C 时自动脉冲唤醒并恢复 EC 自动温控；停转或极低速风扇切回自动前会先发起转脉冲绕过停转死区；退出程序前若检测到仍有低速手动风扇，会弹窗提醒先恢复自动温控。
- **与官方 `PowerModeUtility` 兼容防冲突**：程序会自动检测系统是否正在运行官方 `PowerModeUtility`。检测到官方工具运行时，会自动锁定散热页电源档位写入，并在供电场景联动中跳过电源档位切换，防止两套软件抢写冲突；此时键盘背光与电源 LED 环联动仍可独立正常工作。
- **轻量化后台驻留**：电池、散热、灯光三个页面的自动刷新间隔均可在 `0–300` 秒内单独设定（设为 `0` 关闭定时轮询，仅在打开界面或切页时读取一次）。切换页面、最小化或关闭到系统托盘后自动停止轮询并主动回收内存，尽可能降低后台占用。
- **零遥测与干净卸载**：**GUI 本身不包含任何遥测、统计或数据上传代码**。底层 `lecoo-control` 内核附带的匿名遥测属于上游项目设计，本程序尊重原设计不做暗中篡改（如需调整，随时可在高级模式终端自行开关）。程序全程以标准用户权限运行，不创建高权限计划任务；使用安装版卸载时会自动清理开机自启项与桌面快捷方式，并询问是否清除用户偏好配置；底层内核亦可在设置页一键彻底卸载。

---

## 从源码运行与打包

```powershell
# 1. 创建并激活虚拟环境
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. 安装依赖
pip install -r requirements.txt

# 3. 运行单元测试
python -m unittest discover -v

# 4. 启动应用
python main.py

# 5. 构建便携版 ZIP 与 SHA256SUMS.txt（需安装 PyInstaller）
python build_exe.py

# 6.（可选）使用 Inno Setup 6 编译 installer.iss 后刷新全部校验和
python build_exe.py --checksums
```

---

## 更新日志

### `v1.2.0`（当前推荐）

- **权限架构重构**：移除高权限计划任务与 UAC 提权机制，日常运行、硬件控制与开机自启全面回归标准用户权限。
- **全新无边框窗口**：引入自定义极简标题栏，支持 Windows 11 原生圆角、主题联动 1px 边框、贴边分屏与高 DPI 自适应几何尺寸。
- **界面与布局优化**：重构电池页卡片容器并将供电场景联动收拢至电池页；精简设置页，将开机自启与托盘选项整合至内核管理卡片，并新增 GUI 版本号徽章。
- **问题修复与安装器完善**：修复自动刷新时电池页背光状态胶囊漏同步与命令行输出中文解码缺陷；安装版卸载时同步清理当前用户自启注册表项。

<details>
<summary><b>历史版本（仅作迭代留档，因存在重大功能缺陷且需管理员权限，强烈不推荐下载）</b></summary>
<br>

- **`v1.1.0`** *(历史留档 · 不推荐下载)*：新增俄语界面与三语安装向导支持，优化内核安装与升级流程。
- **`v1.0.0`** *(历史留档 · 不推荐下载)*：首个正式版本，提供电池与 FlexiCharger、性能散热与风扇控制、灯光控制、供电联动、内核一键管理及日志双终端功能。

</details>

---

## 免责声明

使用本软件前，请仔细阅读以下风险提示与责任边界说明：

1. **硬件操作固有风险**：对笔记本电脑嵌入式控制器（EC）、风扇转速、电源功耗挡位、充电上限及灯光进行底层读写存在固有硬件风险，可能引发异常高温、意外断电、电池或固件状态异常、系统不稳定甚至影响设备保修。在启用相关功能前，请务必先前往上游内核仓库 **[LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)** 核对你的机型支持情况，并仔细阅读其主页上的硬件免责声明。
2. **GUI 与底层内核的责任边界**：**Lecoo Control Center GUI** 仅作为开源图形化前端壳层，通过调用上游 `lecoo-ctrl` 命令行与守护服务来转发用户操作；**本 GUI 自身不直接编写或执行底层 EC 寄存器驱动代码，也不参与硬件协议实现**。所有底层硬件读写行为、EC 兼容性表现、内核遥测机制及由此产生的硬件层面结果，均归属上游 `lecoo-control` 内核项目的实现范围及用户自主执行该操作的决定。
3. **无担保声明**：依据 [MIT License](LICENSE)，本软件按「原样（AS IS）」提供，不附带任何明示或默示的担保（包括但不限于适销性、特定用途适用性及非侵权性）。因使用或无法使用本软件（或其所调用的第三方内核/工具）而直接或间接导致的任何硬件损坏、数据丢失、保修纠纷或其他损失，本 GUI 项目作者均不承担任何法律或赔偿责任；继续下载、安装或运行即视为你已充分知晓并自行承担相关风险。

---

## 开源协议、字体版权与致谢

- **开源协议**：本项目源代码基于 [MIT License](LICENSE) 开源。
- **底层内核致谢**：底层硬件读写与守护服务完全由开源项目 **[LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)** 提供，衷心感谢原作者对来酷机型 EC 协议的逆向探索、维护与无私开源贡献。
- **字体版权声明**：界面内置 **HarmonyOS Sans SC**（鸿蒙黑体）字体文件，版权归华为终端有限公司所有，遵循华为官方免费商用许可协议使用与分发；随附字体许可原文见 [`assets/fonts/LICENSE.txt`](assets/fonts/LICENSE.txt)。
- **第三方组件声明**：本项目基于 Python 与 **PySide6 (Qt 6)** 等开源组件构建，使用 Inno Setup 制作 Windows 安装程序；完整第三方组件许可及版权声明请查阅 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
