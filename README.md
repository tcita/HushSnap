<div align="center">

**English** | [简体中文](README.zh-CN.md)

</div>

<div align="center">
  <img src="assets/logo.png" alt="HushSnap" width="120">
  <h1>HushSnap</h1>
</div>

<br>

> **Experimental macOS branch — source-only, no prebuilt distribution**
>
> This branch adds an experimental, personal-use macOS port on top of the Windows mainline. There are **no precompiled macOS binaries, DMG/PKG installers, GitHub Releases, or Mac App Store / Microsoft Store distributions** for this branch. Build it locally from source (`./scripts/build/build_mac.sh` → `dist/HushSnap.app`).
>
> The macOS build is locally ad-hoc signed and not notarized. On first launch, grant **Screen Recording** permission in System Settings → Privacy & Security → Screen Recording, then relaunch HushSnap. Permission handling is tied to the code signature / install path, so moving the app or changing the signature may require re-granting. When the menu bar is crowded, the tray icon may be hidden behind the macOS `<<` overflow control.
>
> The Windows mainline (`master`) remains the supported release and continues to be distributed via the Microsoft Store / MSIX. Linux is not supported.

<br>

<table align="center" width="600">
<tr>
<td align="left">

**HushSnap is an opinionated, deliberately minimal screenshot tool built around a thumbnail hub.** Press a hotkey, select a region, and the capture is done—no floating toolbar, no extra confirmation step. It lands on your clipboard instantly.

A subtle thumbnail fades in at the bottom-right corner. **It is the interface:** use its controls to edit or pin, drag it to save, or click it for OCR. **The recognized text pops up already reformatted into a clean, readable layout you can edit on the spot.** HushSnap stays quietly in the tray until you need it. Everything runs locally—your screenshots and recognized text never leave your device.

**Requirements:** Windows 10 1809+ or Windows 11 (x64) for the Windows mainline (`master`, MSIX). This experimental branch additionally targets Apple Silicon macOS (tested on macOS 27.3); it is source-only and requires local Screen Recording permission. Linux is not supported.

[HushSnap Website](https://tcita.github.io/HushSnap/)

[Demo Video (YouTube)](https://youtu.be/untWW6_Ea3M)

[Demo Video (Bilibili)](https://www.bilibili.com/video/BV1FquL6iESH)

</td>
</tr>
</table>

<table>
  <tr>
    <td align="center"><b>Click thumbnail → OCR</b></td>
    <td align="center"><b>Drag thumbnail → Save</b></td>
    <td align="center"><b>Edit → Redact</b></td>
  </tr>
  <tr>
    <td><img src="assets/demo-ocr.gif" alt="OCR demo" width="280"></td>
    <td><img src="assets/demo-drag-save.gif" alt="Drag and save demo" width="280"></td>
    <td><img src="assets/demo-editor-redact.gif" alt="Editor redaction demo" width="280"></td>
  </tr>
</table>

After capture, a thumbnail fades in at the bottom-right corner of your screen. This thumbnail is the heart of HushSnap's post-capture flow:

- **Hover** to pause auto-hide and reveal an action pill with **Edit**, **Pin**, and **Close** buttons.
- **Drag and drop** the thumbnail anywhere to save the image - into a chat, an email, a folder, or another app.
- **Left-click** the thumbnail to run **OCR**. Recognized text opens in a floating popup where you can edit, copy, resize, or pin the window to keep it visible.
- **Edit** (the brush button on the action pill) opens the built-in **image editor** - see [Image Editor](#image-editor) below for the full toolset.
- **Right-click** the thumbnail for **View Original** (open the capture in your default viewer), **Copy Image** to clipboard, or **Save to Desktop**.
- Optionally overlay a decorative **vine ornament** on the thumbnail’s top-left corner (enable it in Settings - Capture). It is purely cosmetic; it does not change the thumbnail’s hit area or any behavior.
- Enable **Background OCR Prefetch** in Settings to run OCR quietly after each capture so the thumbnail popup opens instantly. It only warms the cache and never touches your clipboard.


## Release Notes

See [**what's new.txt**](what's%20new.txt) for the full changelog (Simplified Chinese, Traditional Chinese, English, Japanese — newest first).


As the project continues to evolve, some parts of this README may occasionally lag behind the latest behavior or features.

## Image Editor

The built-in image editor opens from the thumbnail's **Edit** button, or from the right-click menu on a pinned image. It's a lightweight, dark-themed window for touching up a capture before sharing - annotate, redact, crop, rotate, resize, then copy to clipboard or save. The window opens centered on the cursor's screen and remembers its size across sessions.

**Tools:** rectangle / ellipse / line (color, size, fill, optional arrowhead), text (font, size, color), brush, highlighter, mosaic (pixelate/redact), eraser, pan, and the crop / rotate / resize transforms. Plus undo/redo (`Ctrl+Z` / `Ctrl+Y`), fit-to-viewport (`Ctrl+0`), copy, and Save As… (`Ctrl+S`, PNG / JPEG / BMP). Transforms run as atomic sessions - **Esc** cancels - so the state stays unambiguous mid-edit.


## OCR Engine

HushSnap uses [**PP-OCRv6**](https://github.com/PaddlePaddle/PaddleOCR) as its sole OCR engine:

- **PP-OCRv6 (via RapidOCR):** Runs PP-OCRv6 small ONNX models in-process via the [`rapidocr`](https://github.com/RapidAI/RapidOCR) Python package (Apache 2.0). No external dependencies or language packs needed. Works offline. Uses a unified multilingual model covering **50 languages** in a single 7.7M-parameter model - surpassing the accuracy of the previous-generation v5 server model at a fraction of the size.

The engine supports the following 50 languages out of the box:

**Core:** Simplified Chinese, Traditional Chinese, English, Japanese

**Latin-script (46):** French, German, Italian, Spanish, Portuguese, Dutch, Polish, Romanian, Czech, Swedish, Norwegian, Danish, Finnish, Hungarian, Turkish, Vietnamese, Indonesian, Malay, Azerbaijani, Afrikaans, Bosnian, Croatian, Welsh, Estonian, Irish, Icelandic, Kurdish, Lithuanian, Latvian, Maltese, Māori, Occitan, Slovak, Slovenian, Albanian, Swahili, Tagalog, Uzbek, Latin, Serbian (Latin), Catalan, Basque, Galician, Luxembourgish, Romansh, Quechua

### Minimal cv2 build

The Windows MSIX package is slimmed down: HushSnap uses a purpose-built **24.8 MB static `cv2.pyd`** instead of the official 82 MB `opencv-python` wheel — 70% smaller, OCR output byte-identical (this is a size optimization only; the standard pip wheel works too). The trimmed package is committed in the repo (`third_party/` binary + the `cv2/` package at repo root, which dev and tests import directly). On macOS, the build uses the standard `opencv-python-headless` wheel instead. Rebuild when OpenCV or Python changes:

```powershell
pwsh scripts/build/build_minimal_opencv.ps1 -NoIPP -ForceClean
```

## Design References

- [Text-Grab](https://github.com/TheJoeFin/Text-Grab) (MIT) — OCR workflow
- [Pinta](https://github.com/PintaProject/Pinta) (MIT) — image editor toolset
- [ShareX](https://github.com/ShareX/ShareX) (GPL-3.0) — capture workflow

All third-party attributions and license details are in `THIRD_PARTY_NOTICES.md`.

**Special thanks:** [RapidOCR](https://github.com/RapidAI/RapidOCR) (Apache 2.0) — HushSnap's entire OCR inference pipeline and the PP-OCRv6 models shipped with the app are provided by this Python package.

## License

HushSnap is distributed under the **GNU General Public License v3.0**
([LICENSE.md](LICENSE.md)). See `THIRD_PARTY_NOTICES.md` for third-party
attribution.

Copyright © 2026 HushSnap.

## Development & Debugging

Requires **Python 3.13 (64-bit)**: the bundled minimal `cv2.pyd` and ONNX Runtime are built for that version; other versions fail at `import cv2`.

Install dependencies:

```powershell
pip install -r requirements.txt
```

Run from source (from the repo root):

```powershell
python HushSnap.py
```

If the Microsoft Store version is already running, quit its tray icon first — single-instance detection will make the source build exit immediately. Source builds run in debug mode by default; the config file is at `%LOCALAPPDATA%\HushSnap_Dev\hushsnap_config.toml` (the `--debug` CLI flag was removed because MSIX packages cannot receive command-line arguments).

Run tests: `pwsh scripts/run_tests.ps1` (picks `.venv` / the active venv / PATH python; accepts pytest args directly). `_stubs/` is only used by PyInstaller packaging and needs no setup for source runs.

**Key Features of Debug Mode:**

- **Isolation:** Running from source uses `%LOCALAPPDATA%\HushSnap_Dev`, ensuring your production settings remain untouched.
- **Traceability:** Sets log level to `DEBUG` and opens the log folder immediately upon startup.
- **Live Output:** Real-time logs are streamed to the terminal via the logging console handler (`StreamHandler`).
- **OCR Inspection:** Debug mode saves detection-box images to the data directory. Right-click the tray icon → "Config Folder" to open this location directly.
  - `ocr_debug_words.png` — raw PP-OCR detector word boxes (red)
  - `ocr_debug_lines.png` — post-clustering line boxes (green, L0/L1/… badges)
  - Source run: `%LOCALAPPDATA%\HushSnap_Dev\`
  - Packaged run (MSIX): `%LOCALAPPDATA%\Packages\<PackageFamilyName>\LocalState\`
  - Packaged run (PyInstaller standalone): `%LOCALAPPDATA%\HushSnap\`

## macOS experimental build & run (source-only)

Requirements: Apple Silicon Mac (tested on macOS 27.3), Python 3.13, and the Xcode Command Line Tools. Run from the repo root:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Run from source (debug/dev data dir: ~/Library/Application Support/HushSnap_Dev)
.venv/bin/python HushSnap.py

# Build a local .app bundle -> dist/HushSnap.app
./scripts/build/build_mac.sh
```

There is no prebuilt macOS release and no DMG/PKG/App Store distribution. To install the locally built app:

```bash
cp -R dist/HushSnap.app /Applications/
open -a /Applications/HushSnap.app
```

First launch requires granting **Screen Recording** in System Settings → Privacy & Security → Screen Recording, then quitting and relaunching HushSnap. The build is ad-hoc signed (not notarized); if you move the app or replace it with a differently signed build, macOS may ask for permission again. Release data lives in `~/Library/Application Support/HushSnap` (dev runs use `HushSnap_Dev`). The default hotkey is `Option+Q` (stored as `Alt+Q` in config); Launch at Startup writes `~/Library/LaunchAgents/com.hushsnap.app.plist`. If the menu bar is crowded, the icon may move into the `<<` overflow area. Tests: `.venv/bin/python -m pytest tests/ -q`.

## Building MSIX (Windows mainline)

Prerequisites: Windows 10/11 SDK (`makeappx.exe` and `signtool.exe`), [`uv`](https://docs.astral.sh/uv/) on PATH, and Python 3.13 (64-bit). Run from the repo root:

```powershell
build_msix.bat              # build unsigned MSIX -> dist-installer\HushSnap.msix
sign_for_local_test.bat     # self-sign -> dist-installer-test\HushSnap_Test_Signed.msix
```

`build_msix.bat` runs the full test suite first and aborts on failure. The version is resolved from the current git tag, so HEAD must point at a tag (e.g. `v0.3.0`). Tag convention: release tags use three segments `vX.Y.Z`; tags with a fourth segment such as `v1.6.4.1` are for local build tests only and are never released. For a quick local build without tagging:

```powershell
build_msix.bat -Version 0.0.0
```

`-SkipTests` bypasses only the tests; see the `param` block at the top of `installer/build_msix.ps1` for all options.

`sign_for_local_test.bat` must be run **as Administrator** and requires the build above to have completed (it reads `dist-installer\HushSnap.msix`). It reuses or creates a self-signed certificate matching the package Publisher, trusts it in Root + TrustedPeople, and signs it with `signtool`. **Double-click `dist-installer-test\HushSnap_Test_Signed.msix` to install.**

To produce a locally-installable MSIX for an older release, `git checkout vX.Y.Z` first, then run both scripts.

---

## Installation & distribution

- **Windows mainline (`master`):** HushSnap is distributed exclusively through the [Microsoft Store](https://apps.microsoft.com/detail/9p0qzv5z8njz).
- **macOS experimental branch:** source-only; no prebuilt binaries, DMG/PKG, Homebrew cask, GitHub Releases, Mac App Store, or Microsoft Store distribution. Build and install locally as described in [macOS experimental build & run](#macos-experimental-build--run-source-only).

