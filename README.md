# Lecoo Control Center GUI

[English](README_EN.md) | **简体中文**

为联想来酷（Lecoo）笔记本编写的 Windows 桌面图形化控制中心，基于 **PySide6 (Qt 6)** 开发，作为开源项目 [LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center) 的图形化前端，通过调用 `lecoo-ctrl` 命令行与 EC 守护服务完成硬件读写。

## 主要功能

- **电池与充电保护**：展示电量环、当前容量、电池健康度、循环次数与实时电压；支持硬件级 FlexiCharger 充电上限挡位（40% / 60% / 80% / 95% / 100%）切换。
- **供电场景联动**：自动响应电源插拔切换，分别在插电（AC）与电池（DC）状态下自动应用你设定的电源挡位、键盘背光亮度与电源 LED 灯环状态，窗口最小化到托盘后依然正常生效。
- **性能与散热控制**：支持电源模式切换、实时温度与风扇转速查看，以及手动风扇控制。
- **灯光控制**：支持键盘背光挡位与状态灯/电源灯环控制。
- **内核一键下载、安装与更新**：无需手动前往 GitHub 找包、解压或逐个执行脚本。软件内置 `lecoo-control` 版本检查与更新提醒，自带 GitHub 镜像加速（国内网络同样顺畅），支持一键下载、安装、升级、复用本地缓存以及一键卸载。
- **免 UAC 管理员权限与开机自启**：写入硬件参数通常需要管理员权限，每次打开都弹 UAC 确认框非常打扰日常使用。软件支持一键通过 Windows 任务计划程序部署免 UAC 权限——部署后，无论是开机自动运行还是双击桌面快捷方式，都可以直接以管理员身份无感启动，不再反复弹窗。
- **日志与双模式终端（高级模式）**：「日志与终端」页会完整记录每条底层指令与返回结果，并支持导出诊断报告。解锁**高级模式**后，日志窗口本身即可作为**内部终端**直接输入并执行 `lecoo-ctrl` 命令；如果习惯完整的命令行环境，也可以一键唤起**外部系统终端窗口**继续操作。
- **简洁体验与防误触**：支持浅色 / 深色 / 跟随系统三态主题与中英双语切换；全局屏蔽滚轮误调下拉框与数值框；CLI 程序路径默认锁定为 `lecoo-ctrl`，防止普通使用时误改导致控制失效。

## 运行机制与安全边界

- **软件自身无遥测，同时尊重上游内核设计**：本程序仅作为图形化界面，**GUI 本身不包含任何遥测、统计或数据上传代码**。底层 `lecoo-control` 内核附带的匿名遥测属于上游开源项目的功能（用于协助原内核开发者改进机型兼容），本程序沿袭并尊重原作者的原有设计，不会擅自篡改内核行为；如果你希望查看或关闭内核遥测，随时可以在「日志与终端」中开启高级模式，通过命令行自行调整。
- **最小化不刷新，后台省资源**：电池、散热、灯光三个页面的自动刷新间隔均可在 `0–300` 秒内单独设定（设为 `0` 即关闭自动刷新，仅在打开界面或切换页面时读取一次）。当主窗口切换页面、最小化或关闭到系统托盘时，程序会自动停止界面数据刷新，后台常驻时几乎不占用 CPU 与内存。
- **与官方 `PowerModeUtility` 兼容防冲突**：程序会自动检测系统是否正在运行官方 `PowerModeUtility`。检测到官方工具运行时，会自动锁定并跳过供电联动中的「电源挡位」写入，防止两套软件互相抢写造成冲突；此时「键盘背光」与「电源 LED 环」联动仍可独立正常工作。
- **撤退干净，不留残留**：不再需要免 UAC 权限或开机自启时，在「设置与更新」中点击「解除管理员权限」，程序会自动清理对应的 Windows 计划任务与自启注册表项；卸载内核也会一并移除底层服务部署，退出干净利落。

## 系统要求

- Windows 10 / Windows 11（64 位）
- 支持 `LaVashikk/Lecoo-Control-Center` EC 控制的来酷机型
- 修改硬件参数需要管理员权限（推荐在软件内一键部署免 UAC 计划任务）

## 安装与使用

前往本仓库的 [Releases](https://github.com/ydye7282/lecoo-control-gui/releases) 页面下载对应版本的发行包：

1. **便携版（免安装）**：下载 `LCC-GUI-v1.0.0-Windows-Portable.zip`，解压至固定目录后运行 `LecooControlCenter.exe`（注意：若部署了免 UAC 计划任务，请勿随意移动解压后的文件夹，否则任务路径会失效，需要重新部署一次）。
2. **安装版**：下载 `LCC-GUI-v1.0.0-Windows-Setup.exe`，按向导安装即可，程序路径固定且自带系统卸载项。
3. **首次配置底层内核**：打开软件进入「设置与更新」，点击检查更新并「一键下载并安装」`lecoo-control` 内核（国内网络建议保持开启 GitHub 镜像加速），装好后即可正常读取与控制硬件。

## 文件完整性校验（SHA-256）

每次发布均会在 Release 附件中提供一份 `SHA256SUMS.txt`，汇总当次发布的便携版与安装版各自的校验值。下载后可在 PowerShell 中运行以下命令核对：

```powershell
Get-FileHash .\LCC-GUI-v1.0.0-Windows-Portable.zip -Algorithm SHA256
```

将输出的 `Hash` 值与 `SHA256SUMS.txt` 中对应文件的校验值比对一致即可放心使用。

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

## 开源协议与致谢

- 本项目源代码基于 [MIT License](LICENSE) 开源。
- 底层硬件读写能力依赖开源项目 [LaVashikk/Lecoo-Control-Center](https://github.com/LaVashikk/Lecoo-Control-Center)，感谢原开发者对来酷机型 EC 协议的探索与开源贡献。
- 界面内置 **HarmonyOS Sans SC** 字体，遵循华为官方免费商用许可协议；完整第三方声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
