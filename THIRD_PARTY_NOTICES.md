# Third-Party Notices / 第三方组件与字体授权声明

本软件（Lecoo Control Center GUI）自身采用 MIT License 开源，但在分发与运行过程中包含或依赖以下第三方组件与字体资源，特此声明并致谢。

---

## 1. HarmonyOS Sans SC 字体

- **版权归属**：华为终端有限公司（Huawei Device Co., Ltd.）
- **使用范围**：本软件内置精简后的 `HarmonyOS_Sans_SC` 字重文件（Regular / Medium / Bold），仅用于应用程序界面文本渲染。
- **许可协议**：遵循《HarmonyOS Sans 字体许可协议》（HarmonyOS Sans Font License Agreement），可免费用于商业及非商业用途，但禁止单独售卖字体文件或未经授权以原商标名义修改再分发。
- **完整协议文件**：已随程序完整附带于安装/解压目录下的 `HarmonyOS_Sans_SC/LICENSE.txt`（打包后位于 `_internal/HarmonyOS_Sans_SC/LICENSE.txt`）。

---

## 2. PySide6 / Qt for Python

- **项目地址**：https://doc.qt.io/qtforpython-6/
- **许可协议**：GNU Lesser General Public License v3.0 (LGPL-3.0)
- **说明**：本软件通过 PyInstaller 文件夹模式（`--onedir`）动态链接 Qt/PySide6 运行库，用户可依据 LGPL-3.0 协议自行替换对应版本的动态链接库，并可从 Qt 官方仓库获取对应源码。

---

## 3. Lecoo-Control-Center（底层命令行与守护进程）

- **项目地址**：https://github.com/LaVashikk/Lecoo-Control-Center
- **说明**：本软件为该开源项目的第三方图形化控制界面（GUI），**不包含也不捆绑**上游项目的二进制可执行文件或驱动文件。用户通过界面「一键下载并安装」功能获取内核时，相关文件均由用户自行从上游 GitHub Releases（或用户配置的镜像）下载，并受上游项目各自的开源许可协议约束。
