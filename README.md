<div align="center">

**English** | [简体中文](README.zh-CN.md)

<img src="assets/logo.png" alt="HushSnap" width="120">
<h1>HushSnap — experimental macOS branch</h1>

</div>

> **Source-only, no prebuilt distribution.**
>
> This branch adds an experimental, personal-use macOS port on top of the Windows mainline (`master`). There are **no precompiled macOS binaries, DMG/PKG installers, GitHub Releases, Homebrew casks, or Mac App Store / Microsoft Store distributions** for this branch. MSIX is Windows-only and is not produced here. The macOS build is locally ad-hoc signed and not notarized.

For all product details — feature overview, demos, OCR engine, image editor, Windows usage, Microsoft Store information, and Windows MSIX build instructions — see the `master` branch:

- [English README on `master`](https://github.com/tcita/HushSnap/blob/master/README.md)
- [简体中文 README on `master`](https://github.com/tcita/HushSnap/blob/master/README.zh-CN.md)

## macOS quick start (source-only)

Requirements: Apple Silicon Mac (tested on macOS 27.3), Python 3.13, and the Xcode Command Line Tools. Run from the repo root:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Run from source (dev data dir: ~/Library/Application Support/HushSnap_Dev)
.venv/bin/python HushSnap.py

# Build a local .app bundle -> dist/HushSnap.app
./scripts/build/build_mac.sh
```

Install the locally built app:

```bash
cp -R dist/HushSnap.app /Applications/
open -a /Applications/HushSnap.app
```

## macOS-specific notes

- **Packaging:** `HushSnap_mac.spec` + `scripts/build/build_mac.sh` use PyInstaller to build a standard `HushSnap.app` bundle (`LSUIElement`, so no Dock icon), with the macOS pip `cv2` extension and RapidOCR models bundled inside. Install by copying the `.app` to `/Applications`; there is no installer package, DMG, or store receipt. The local build is ad-hoc signed with a stable bundle-id requirement and is not notarized.
- **Screen Recording permission:** first launch requires allowing **HushSnap** in System Settings → Privacy & Security → Screen Recording, then quitting and relaunching. If you move the app or replace it with a differently signed build, macOS may ask again.
- **Data & startup:** release data lives in `~/Library/Application Support/HushSnap` (dev runs use `HushSnap_Dev`). The default hotkey is `Option+Q` (saved in config with native macOS key names; legacy `Alt+...` values are still accepted and normalized to `Option+...`). Launch at Startup writes `~/Library/LaunchAgents/com.hushsnap.app.plist`.
- **Menu bar:** the tray icon is a regular macOS menu-bar status item; when the menu bar is crowded, macOS may move it into the `<<` overflow area.
- **Code layout:** macOS-specific code lives under `hushsnap/platform/_mac.py` (Carbon global hotkeys, AppKit window helpers, LaunchAgent startup, Screen Recording checks); Windows paths remain on `master`.
- **Tests:** `.venv/bin/python -m pytest tests/ -q`.

## License

HushSnap is licensed under **GNU GPL v3.0** ([LICENSE.md](LICENSE.md)); third-party attributions are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
