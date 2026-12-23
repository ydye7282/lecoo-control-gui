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
  <a href="https://github.com/ydye7282/lecoo-control-gui/releases">下载发行版</a> ·
  <a href="https://github.com/LaVashikk/Lecoo-Control-Center">前往底层内核仓库</a>
</p>

</div>

> **上游内核联动说明**：本项目基于 **PySide6 (Qt 6)** 开发，是开源项目 **[LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)** 的非官方 Windows 图形化前端，通过调用其 `lecoo-ctrl` 命令行与 EC 守护服务完成硬件读写。
> 如果这个项目帮到了你，欢迎顺手去 **[上游内核仓库点个 Star](https://github.com/LaVashikk/Lecoo-Control-Center)**！底层硬件兼容与 EC 协议问题请前往 [上游 Issues](https://github.com/LaVashikk/Lecoo-Control-Center/issues) 反馈，界面、安装与交互问题请提交至 [本仓库 Issues](https://github.com/ydye7282/lecoo-control-gui/issues)。

---

## 目录

- [界面预览](#界面预览)
- [主要功能](#主要功能)
- [安装与首次配置](#安装与首次配置)
- [核心操作图文演示](#核心操作图文演示)
- [运行机制与安全边界](#运行机制与安全边界)
- [文件完整性校验（SHA-256）](#文件完整性校验sha-256)
- [从源码运行与打包](#从源码运行与打包)
- [免责声明](#免责声明)
- [开源协议、字体版权与致谢](#开源协议字体版权与致谢)

---

## 界面预览

> **截图版本说明**：本页中的简体中文与英文界面截图采集自 `v1.0.0`（俄语主题预览图采集自 `v1.1.0`）。`v1.1.0` 主要新增俄语界面支持并优化安装与升级体验，核心界面布局与各项功能与图示保持一致，不影响参考。

### 主题与多语言支持（浅色 / 深色 × 简体中文 / English / Русский）

| 简体中文 · 浅色 | 简体中文 · 深色 |
| :---: | :---: |
| ![简体中文浅色](docs/screenshots/shared/zh-light.png) | ![简体中文深色](docs/screenshots/shared/zh-dark.png) |

| English · Light | English · Dark |
| :---: | :---: |
| ![English Light](docs/screenshots/shared/en-light.png) | ![English Dark](docs/screenshots/shared/en-dark.png) |

| Русский · Светлая | Русский · Тёмная |
| :---: | :---: |
| ![Русский светлая](docs/screenshots/shared/ru-light.png) | ![Русский тёмная](docs/screenshots/shared/ru-dark.png) |

### 核心功能页面与系统托盘

| 电池与充电保护 | 性能与散热监控 |
| :---: | :---: |
| ![电池页](docs/screenshots/zh/pages/01-battery.png) | ![散热页](docs/screenshots/zh/pages/02-thermal.png) |

| 灯光与供电联动 | 设置与内核管理 |
| :---: | :---: |
| ![灯光页](docs/screenshots/zh/pages/03-lighting.png) | ![设置页](docs/screenshots/zh/pages/04-settings.png) |

| 日志与终端 | 系统托盘菜单 |
| :---: | :---: |
| ![终端页](docs/screenshots/zh/pages/05-terminal.png) | ![托盘菜单](docs/screenshots/zh/extras/tray-menu.png) |

---

## 主要功能

- **电池与充电保护**：展示电量环、当前容量、电池健康度、循环次数与实时电压；支持硬件级 FlexiCharger 充电上限挡位（40% / 60% / 80% / 95% / 100%）切换。
- **供电场景联动**：自动响应电源插拔切换，分别在插电（AC）与电池（DC）状态下自动应用你设定的电源挡位、键盘背光亮度与电源 LED 灯环状态，窗口最小化到托盘后依然正常生效。
- **性能与散热控制**：支持电源模式切换、实时温度与风扇转速查看，以及带过热保护的 CPU / GPU 独立手动风扇调速。
- **灯光控制**：支持键盘背光挡位与状态灯/电源灯环控制。
- **内核一键下载、安装与更新**：无需手动前往 GitHub 找包、解压或逐个执行脚本。软件内置 `lecoo-control` 版本检查与更新提醒，自带 GitHub 镜像加速（国内网络同样顺畅），支持一键下载、安装、升级、复用本地缓存以及一键卸载。
- **免 UAC 管理员权限与开机自启**：写入硬件参数通常需要管理员权限，每次打开都弹 UAC 确认框非常打扰日常使用。软件支持一键通过 Windows 任务计划程序部署免 UAC 权限——部署后，无论是开机自动运行还是双击桌面快捷方式，都可以直接以管理员身份无感启动，不再反复弹窗。
- **日志与双模式终端（高级模式）**：「日志与终端」页会完整记录每条底层指令与返回结果，并支持导出诊断报告。解锁**高级模式**后，日志窗口本身即可作为**内部终端**直接输入并执行 `lecoo-ctrl` 命令，支持**模拟模式（Dry Run）**，也可以一键唤起**外部系统终端窗口**继续操作。
- **简洁体验与防误触**：支持浅色 / 深色 / 跟随系统三态主题与中 / 英 / 俄三语切换；全局屏蔽滚轮误调下拉框与数值框；CLI 程序路径默认锁定为 `lecoo-ctrl`，防止普通使用时误改导致控制失效。

---

## 安装与首次配置

### 系统要求

- Windows 10 / Windows 11（64 位）
- 确认你的来酷机型位于 [LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center) 的支持列表中
- 修改硬件参数需要管理员权限（推荐在软件内一键部署免 UAC 计划任务）

### 下载与部署步骤

前往本仓库的 [Releases](https://github.com/ydye7282/lecoo-control-gui/releases) 页面下载对应版本的发行包：

1. **便携版（免安装）**：下载 `LCC-GUI-v1.1.0-Windows-Portable.zip`，解压至固定目录后运行 `LecooControlCenter.exe`（注意：若部署了免 UAC 计划任务，请勿随意移动解压后的文件夹，否则任务路径会失效，需要重新部署一次）。
2. **安装版（中 / 英 / 俄三语向导）**：下载 `LCC-GUI-v1.1.0-Windows-Setup.exe`，按向导安装即可，程序路径固定且自带系统卸载项。
3. **首次配置底层内核**：打开软件进入「设置与更新」，点击检查更新并「一键下载并安装」`lecoo-control` 内核（国内网络建议保持开启 GitHub 镜像加速），装好后即可正常读取与控制硬件。

---

## 核心操作图文演示

展开下方折叠面板，即可查看三个核心功能的逐步骤操作图解。

### 1. `lecoo-control` 内核一键下载与更新

<details>
<summary><b>点击展开：4 步图文演示</b></summary>
<br>

| 1. 检查内核版本 | 2. 启用 GitHub 镜像加速 |
| :---: | :---: |
| ![检查内核版本](docs/screenshots/zh/kernel-update/01-check-version.png) | ![启用镜像加速](docs/screenshots/zh/kernel-update/02-mirror-option.png) |

| 3. 自动下载与部署 | 4. 安装完成与版本确认 |
| :---: | :---: |
| ![自动下载与部署](docs/screenshots/zh/kernel-update/03-downloading.png) | ![安装完成与版本确认](docs/screenshots/zh/kernel-update/04-installed-done.png) |

</details>

### 2. 免 UAC 管理员权限部署

<details>
<summary><b>点击展开：4 步图文演示</b></summary>
<br>

| 1. 初始权限状态 | 2. 一键部署计划任务 |
| :---: | :---: |
| ![初始权限状态](docs/screenshots/zh/uac-admin/01-normal-status.png) | ![一键部署计划任务](docs/screenshots/zh/uac-admin/02-deploy-action.png) |

| 3. 免 UAC 生效状态 | 4. 系统任务计划程序验证 |
| :---: | :---: |
| ![免 UAC 生效状态](docs/screenshots/zh/uac-admin/03-elevated-active.png) | ![任务计划程序验证](docs/screenshots/zh/uac-admin/04-task-scheduler.png) |

</details>

### 3. 日志诊断与高级模式双终端

<details>
<summary><b>点击展开：4 步图文演示</b></summary>
<br>

| 1. 只读日志与报告导出 | 2. 解锁高级模式确认 |
| :---: | :---: |
| ![只读日志与报告导出](docs/screenshots/zh/terminal-logs/01-readonly-export.png) | ![解锁高级模式确认](docs/screenshots/zh/terminal-logs/02-unlock-advanced.png) |

| 3. 内置终端交互 | 4. 唤起外部系统终端（CMD） |
| :---: | :---: |
| ![内置终端交互](docs/screenshots/zh/terminal-logs/03-builtin-terminal.png) | ![唤起外部 CMD](docs/screenshots/zh/terminal-logs/04-external-cmd.png) |

</details>

---

## 运行机制与安全边界

- **软件自身无遥测，同时尊重上游内核设计**：本程序仅作为图形化界面，**GUI 本身不包含任何遥测、统计或数据上传代码**。底层 `lecoo-control` 内核附带的匿名遥测属于上游开源项目 [LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center) 的功能（用于协助原内核开发者改进机型兼容），本程序沿袭并尊重原作者的原有设计，不会擅自篡改内核行为；如果你希望查看或关闭内核遥测，随时可以在「日志与终端」中开启高级模式，通过命令行自行调整。
- **最小化不刷新，后台省资源**：电池、散热、灯光三个页面的自动刷新间隔均可在 `0–300` 秒内单独设定（设为 `0` 即关闭自动刷新，仅在打开界面或切换页面时读取一次）。当主窗口切换页面、最小化或关闭到系统托盘时，程序会自动停止界面数据刷新，以尽可能降低后台 CPU 与内存占用。
- **与官方 `PowerModeUtility` 兼容防冲突**：程序会自动检测系统是否正在运行官方 `PowerModeUtility`。检测到官方工具运行时，会自动锁定并跳过供电联动中的「电源挡位」写入，防止两套软件互相抢写造成冲突；此时「键盘背光」与「电源 LED 环」联动仍可独立正常工作。
- **撤退干净，不留残留**：不再需要免 UAC 权限或开机自启时，在「设置与更新」中点击「解除管理员权限」，程序会自动清理对应的 Windows 免 UAC 与开机自启计划任务（可选一并清除注册表偏好配置与桌面快捷方式）；卸载内核也会一并移除底层服务部署，退出干净利落。

---

## 文件完整性校验（SHA-256）

每次发布均会在 Release 附件中提供一份 `SHA256SUMS.txt`，汇总当次发布的便携版与安装版各自的校验值。下载后可在 PowerShell 中运行以下命令核对：

```powershell
Get-FileHash .\LCC-GUI-v1.1.0-Windows-Portable.zip -Algorithm SHA256
```

将输出的 `Hash` 值与 `SHA256SUMS.txt` 中对应文件的校验值比对一致即可放心使用。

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

## 免责声明

使用本软件前，请仔细阅读以下风险提示与责任边界说明：

1. **硬件操作固有风险**：对笔记本电脑嵌入式控制器（EC）、风扇转速、电源功耗挡位、充电上限及灯光进行底层读写存在固有硬件风险，可能引发异常高温、意外断电、电池或固件状态异常、系统不稳定甚至影响设备保修。在启用相关功能前，请务必先前往上游内核仓库 **[LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)** 核对你的机型支持情况，并仔细阅读其主页上的硬件免责声明。
2. **GUI 与底层内核的责任边界**：**Lecoo Control Center GUI** 仅作为开源图形化前端壳层，通过调用上游 `lecoo-ctrl` 命令行与守护服务来转发用户操作；**本 GUI 自身不直接编写或执行底层 EC 寄存器驱动代码，也不参与硬件协议实现**。所有底层硬件读写行为、EC 兼容性表现、内核遥测机制及由此产生的硬件层面结果，均归属上游 `lecoo-control` 内核项目的实现范围及用户自主执行该操作的决定。
3. **无担保声明**：依据 [MIT License](LICENSE)，本软件按「原样（AS IS）」提供，不附带任何明示或默示的担保（包括但不限于适销性、特定用途适用性及非侵权性）。因使用或无法使用本软件（或其所调用的第三方内核/工具）而直接或间接导致的任何硬件损坏、数据丢失、保修纠纷或其他损失，本 GUI 项目作者均不承担任何法律或赔偿责任；继续下载、安装或运行即视为你已充分知晓并自行承担相关风险。

---

## 开源协议、字体版权与致谢

- **开源协议**：本项目源代码基于 [MIT License](LICENSE) 开源。
- **底层内核致谢**：底层硬件读写与守护服务完全由开源项目 **[LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)** 提供，衷心感谢原作者对来酷机型 EC 协议的逆向探索、维护与无私开源贡献。
- **字体版权声明**：界面内置 **HarmonyOS Sans SC**（鸿蒙黑体）字体文件，版权归华为终端有限公司所有，遵循华为官方免费商用许可协议使用与分发；随附字体许可原文见 [`HarmonyOS_Sans_SC/LICENSE.txt`](HarmonyOS_Sans_SC/LICENSE.txt)。
- **第三方组件声明**：本项目基于 Python 与 **PySide6 (Qt 6)** 等开源组件构建，使用 Inno Setup 制作 Windows 安装程序；完整第三方组件许可及版权声明请查阅 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。