<div align="center">

[English](README.md) | **简体中文**

<img src="assets/logo.png" alt="HushSnap" width="120">
<h1>HushSnap — macOS 实验分支</h1>

</div>

> **仅源码，不提供分发版。**
>
> 本分支在 Windows 主线（`master`）基础上加入了实验性、个人自用的 macOS 移植。本分支**不提供任何预编译 macOS 二进制、DMG/PKG 安装包、GitHub Release、Homebrew Cask，也不通过 Mac App Store 或 Microsoft Store 分发**。MSIX 仅为 Windows 格式，本分支不构建 MSIX。macOS 构建为本机 ad-hoc 签名、未公证。

完整产品说明——功能概览、演示、OCR 引擎、图片编辑器、Windows 使用方式、Microsoft Store 信息以及 Windows MSIX 构建步骤——请看 `master` 分支的 README：

- [`master` 分支英文 README](https://github.com/tcita/HushSnap/blob/master/README.md)
- [`master` 分支简中 README](https://github.com/tcita/HushSnap/blob/master/README.zh-CN.md)

## macOS 快速开始（仅源码）

环境要求：Apple Silicon Mac（已在 macOS 27.3 上测试）、Python 3.13、已安装 Xcode 命令行工具。在项目根目录运行：

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 源码运行（开发数据目录：~/Library/Application Support/HushSnap_Dev）
.venv/bin/python HushSnap.py

# 本地构建 .app → dist/HushSnap.app
./scripts/build/build_mac.sh
```

安装本地构建的应用：

```bash
cp -R dist/HushSnap.app /Applications/
open -a /Applications/HushSnap.app
```

## macOS 相关说明

- **打包方式：** `HushSnap_mac.spec` + `scripts/build/build_mac.sh` 使用 PyInstaller 生成标准 `HushSnap.app`（`LSUIElement`，无 Dock 图标），包内包含 macOS pip 版 `cv2` 扩展与 RapidOCR 模型。安装就是复制 `.app` 到 `/Applications`；没有安装包、DMG 或商店凭证。本地构建使用带稳定 bundle-id 要求的 ad-hoc 签名，未公证。
- **屏幕录制权限：** 首次启动需在「系统设置 → 隐私与安全性 → 屏幕录制」中允许 **HushSnap**，然后退出并重新打开。移动应用或替换为其他签名的构建后，系统可能要求重新授权。
- **数据与启动：** 正式数据目录为 `~/Library/Application Support/HushSnap`（开发运行使用 `HushSnap_Dev`）；默认快捷键为 `Option+Q`（配置中同样以 macOS 原生按键名保存；旧配置里的 `Alt+...` 仍可读取并会自动规范为 `Option+...`）；开机启动会写入 `~/Library/LaunchAgents/com.hushsnap.app.plist`。
- **菜单栏：** 托盘图标是普通 macOS 菜单栏状态栏项；菜单栏拥挤时系统可能把它收进 `<<` 溢出区。
- **代码结构：** macOS 专属实现在 `hushsnap/platform/_mac.py`（Carbon 全局热键、AppKit 窗口辅助、LaunchAgent 启动、屏幕录制权限检查）；Windows 路径保持在 `master`。
- **测试：** `.venv/bin/python -m pytest tests/ -q`。

## 许可证

HushSnap 依据 **GNU GPL v3.0** 发布（[LICENSE.md](LICENSE.md)）；第三方归属见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
