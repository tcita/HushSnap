# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the macOS HushSnap.app bundle.

Kept separate from the Windows ``HushSnap.spec`` so the MSIX/unpacked Windows
build stays untouched. Produces a self-contained onedir ``.app`` under
``dist/HushSnap.app`` with ``LSUIElement`` set (menu-bar-only utility).
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

project_root = Path(SPECPATH).resolve()

# The repository carries the Windows cv2/ package (cv2.pyd) at the root.  On
# macOS PyInstaller must resolve cv2 to the pip-installed opencv wheel instead,
# so put the project root at the very end of sys.path (same trick HushSnap.py
# uses at runtime).
_root_str = str(project_root)
sys.path[:] = [
    p for p in sys.path
    if os.path.abspath(p or os.getcwd()) != _root_str
    and p
]
if _root_str not in sys.path:
    sys.path.append(_root_str)

icons_glob = [
    str(f)
    for f in (project_root / "hushsnap" / "ui" / "icons").glob("*")
    if f.suffix in (".svg", ".png")
]
rapidocr_datas = collect_data_files("rapidocr")
bundle_datas = (
    [
        (str(project_root / "hushsnap.ico"), "."),
        (str(project_root / "hushsnap.icns"), "."),
    ]
    + rapidocr_datas
    + [(f, "hushsnap/ui/icons") for f in icons_glob]
)


def _walk_and_strip_urls(node):
    """Strip remote model/dict URLs from rapidocr's YAML (fully offline app)."""
    if isinstance(node, dict):
        if "model_dir" in node:
            url = node["model_dir"]
            if isinstance(url, str) and url.startswith("http"):
                node["model_dir"] = Path(url).name
        if "path" in node:
            url = node["path"]
            if isinstance(url, str) and url.startswith("http"):
                node["path"] = Path(url).name
        node.pop("dict_url", None)
        for _key, value in node.items():
            _walk_and_strip_urls(value)
    elif isinstance(node, list):
        for item in node:
            _walk_and_strip_urls(item)


def filter_datas(datas):
    import tempfile
    import yaml

    out = []
    for entry in datas:
        dest, source = entry[0], entry[1]
        if "translations" in dest.lower():
            continue
        if dest.lower().endswith("ch_ppocr_mobile_v2.0_cls_mobile.onnx"):
            continue
        dest_norm = dest.replace("\\", "/")
        if dest_norm == "rapidocr/default_models.yaml":
            with open(source, "r", encoding="utf-8") as fh:
                data = yaml.safe_load(fh)
            _walk_and_strip_urls(data)
            tmp = tempfile.NamedTemporaryFile(
                mode="w", suffix=".yaml", delete=False, encoding="utf-8"
            )
            yaml.dump(data, tmp, default_flow_style=False, allow_unicode=True)
            tmp.close()
            out.append((dest, tmp.name, entry[2]))
        else:
            out.append(entry)
    return out


# PyInstaller always prepends the entry script's directory to its module
# search path.  Because the entry script lives at the repo root - which also
# contains the Windows-only cv2/ package (cv2.pyd) - analysing it directly
# would make PyInstaller bundle that broken package instead of the pip
# opencv-python-headless wheel collected by hook-cv2.  Copy the (tiny) entry
# script to a temp directory so the repo root stays behind site-packages.
_entry_dir = Path(tempfile.mkdtemp(prefix="hushsnap_mac_entry_"))
_entry_script = _entry_dir / "HushSnap.py"
shutil.copy2(project_root / "HushSnap.py", _entry_script)

a = Analysis(
    [str(_entry_script)],
    pathex=[str(project_root / "_stubs")],
    binaries=[],
    datas=bundle_datas,
    hiddenimports=[
        "hushsnap",
        "hushsnap.platform",
        "hushsnap.platform._mac",
        "hushsnap.ocr",
        "hushsnap.ocr.ppocr",
        "hushsnap.ocr.engine",
        "hushsnap.ocr.models",
        "hushsnap.ocr.preprocess",
        "hushsnap.ocr.text",
        "hushsnap.ocr.ocr_service",
        "hushsnap.system",
        "hushsnap.system.hotkey_manager",
        "hushsnap.system.startup_manager",
        "hushsnap.ui",
        "hushsnap.ui.tray",
        "hushsnap.ui.settings_dialog",
        "hushsnap.ui.styles",
        "hushsnap.ui.ocr_popup",
        "hushsnap.ui.toast",
        "hushsnap.ui.pinned_image",
        "hushsnap.ui.editor",
        "hushsnap.ui.editor.tools",
        "hushsnap.ui.editor.widgets",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter", "tcl", "tk", "_tkinter", "lib2to3",
        "unittest", "pydoc",
        "PyQt6.QtNetwork", "PyQt6.QtSql", "PyQt6.QtWebEngine", "PyQt6.QtQml",
        "PyQt6.QtQuick", "PyQt6.QtMultimedia", "PyQt6.QtBluetooth",
        "PyQt6.QtNfc", "PyQt6.QtSerialPort", "PyQt6.QtDesigner",
        "PyQt6.QtHelp", "PyQt6.QtTest", "PyQt6.QtXml",
        "openvino", "openvino_telemetry",
        "cv2.videoio", "cv2.samples", "PIL._avif",
        "hushsnap.benchmark",
        "numba", "llvmlite",
        "scipy", "highspy",
        "pandas", "pyarrow", "fastparquet",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=None,
    noarchive=False,
)

a.datas = filter_datas(a.datas)

# Safety net: the _stubs directory blocks requests/tqdm; strip any network libs
# that leak through another dependency.
_NETWORK_MODULE_PREFIXES = ("urllib3", "certifi", "charset_normalizer", "idna")
a.pure = [
    m for m in a.pure
    if not any(m[0].startswith(p) for p in _NETWORK_MODULE_PREFIXES)
]
a.binaries = [
    b for b in a.binaries
    if not any(d in b[0].replace("\\", "/") for d in ("charset_normalizer",))
]

# Verify PyInstaller collected the pip cv2 wheel, not the repo's Windows cv2/.
cv2_entries = [b for b in a.binaries if Path(b[0]).name in ("cv2.cpython-313-darwin.so",)]
if not cv2_entries:
    cv2_entries = [
        b for b in a.binaries
        if b[0].replace("\\", "/").startswith("cv2/") and b[0].endswith(".so")
    ]
if not cv2_entries:
    raise SystemExit("macOS build: pip-installed cv2 extension was not collected")
print(f"[spec-mac] cv2 binary: {cv2_entries[0][1]}")

pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="HushSnap",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="HushSnap",
)

app = BUNDLE(
    coll,
    name="HushSnap.app",
    icon=str(project_root / "hushsnap.icns"),
    bundle_identifier="com.tcita.hushsnap",
    version="0.1.0",
    info_plist={
        "CFBundleDisplayName": "HushSnap",
        "CFBundleName": "HushSnap",
        "CFBundleShortVersionString": "0.1.0",
        "CFBundleVersion": "1",
        "CFBundleIdentifier": "com.tcita.hushsnap",
        "LSApplicationCategoryType": "public.app-category.utilities",
        "LSMinimumSystemVersion": "12.0",
        "LSUIElement": True,
        "NSHighResolutionCapable": True,
        "NSHumanReadableCopyright": "TCITA Studio",
        "NSPrincipalClass": "NSApplication",
    },
)
