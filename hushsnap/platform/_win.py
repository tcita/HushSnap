"""Windows implementations for the platform abstraction layer.

Everything here was previously inlined in ``config.py`` / ``startup_manager.py``;
it is kept behaviour-identical so the Windows build is unaffected by the port.
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path

logger = logging.getLogger(__name__)

# ── kernel32 handles (single-instance mutex + MSIX package identity) ─────────
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_create_mutex = _kernel32.CreateMutexW
_create_mutex.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
_create_mutex.restype = wintypes.HANDLE

_close_handle = _kernel32.CloseHandle
_close_handle.argtypes = (wintypes.HANDLE,)
_close_handle.restype = wintypes.BOOL

_ERROR_ALREADY_EXISTS = 183
_APPMODEL_ERROR_NO_PACKAGE = 15700


# ── MSIX package identity ────────────────────────────────────────────────────

def is_running_as_package() -> bool:
    """Check if the application is running as a packaged MSIX app."""
    try:
        length = ctypes.c_uint32(0)
        # Call once to get required length, will fail with ERROR_INSUFFICIENT_BUFFER
        # if packaged, or APPMODEL_ERROR_NO_PACKAGE if unpackaged.
        result = _kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        return result != _APPMODEL_ERROR_NO_PACKAGE
    except (AttributeError, Exception):
        return False


def get_current_package_family_name() -> str | None:
    """Get the current package family name if running as packaged app."""
    try:
        # Check if the API is supported on this Windows version
        if not hasattr(_kernel32, "GetCurrentPackageFamilyName"):
            return None
        length = ctypes.c_uint32(0)
        # Call once to get required length
        _kernel32.GetCurrentPackageFamilyName(ctypes.byref(length), None)
        if length.value == 0:
            return None
        buffer = ctypes.create_unicode_buffer(length.value)
        result = _kernel32.GetCurrentPackageFamilyName(ctypes.byref(length), buffer)
        if result == 0:  # ERROR_SUCCESS
            return buffer.value
    except Exception as e:
        logger.warning(f"Failed to query package family name: {e}")
    return None


# ── Paths ────────────────────────────────────────────────────────────────────

def get_user_data_dir(folder_name: str) -> Path:
    """Return the user-writable data directory for *folder_name*.

    Packaged (MSIX) builds use the package's LocalState so Windows removes the
    data on uninstall; unpackaged builds use ``%LOCALAPPDATA%\\<folder_name>``
    with a hidden home-directory fallback.
    """
    family_name = get_current_package_family_name()
    local_app_data = os.getenv("LOCALAPPDATA")

    if family_name and local_app_data:
        path = Path(local_app_data) / "Packages" / family_name / "LocalState"
    elif local_app_data:
        path = Path(local_app_data) / folder_name
    else:
        path = Path.home() / f".{folder_name.lower()}"

    try:
        path.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        import tempfile
        logger.debug(f"Failed to create user data dir at {path}: {e}. Falling back to temp.")
        path = Path(tempfile.gettempdir()) / "HushSnap"
        try:
            path.mkdir(parents=True, exist_ok=True)
        except Exception as e2:
            logger.critical(f"Failed to create temp data dir: {e2}")
    return path


# ── System language ──────────────────────────────────────────────────────────

def get_system_ui_language() -> str:
    """Return 'zh', 'zh-TW', 'ja' or 'en' for the user's Windows UI language."""
    from ..translations import UI_LANG_EN, UI_LANG_JA, UI_LANG_ZH, UI_LANG_ZH_TW

    try:
        # GetUserDefaultUILanguage returns the LCID (Language Identifier)
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        primary_lang = lcid & 0x3FF  # Primary language ID is the lower 10 bits
        sub_lang = (lcid >> 10) & 0x3F
        if primary_lang == 0x04:  # LANG_CHINESE
            if sub_lang == 0x01:  # SUBLANG_CHINESE_TRADITIONAL (zh-TW)
                return UI_LANG_ZH_TW
            return UI_LANG_ZH
        if primary_lang == 0x11:  # LANG_JAPANESE
            return UI_LANG_JA
        # English and anything else we don't explicitly handle — the Win32
        # API is the authoritative source; don't fall through to the
        # unreliable locale.getdefaultlocale() codepath which can return
        # a mismatched locale on systems with East-Asian language packs.
        return UI_LANG_EN
    except Exception as e:
        logger.debug(f"Failed to get system UI language via GetUserDefaultUILanguage: {e}")

    # Fallback to locale or environment variables
    try:
        import locale
        lang, _ = locale.getlocale()
        if lang:
            lang = lang.lower()
            if lang in ("zh-tw", "zh-hk", "zh-mo", "zh-hant") or "taiwan" in lang:
                return UI_LANG_ZH_TW
            if "zh" in lang or "chinese" in lang:
                return UI_LANG_ZH
            if "ja" in lang or "japanese" in lang or "japan" in lang:
                return UI_LANG_JA
    except Exception as e:
        logger.debug(f"Failed to get system language via locale: {e}")

    return UI_LANG_EN


# ── Single-instance mutex ────────────────────────────────────────────────────

def acquire_instance_lock(mutex_name: str):
    """Create the named single-instance mutex.

    Returns the mutex handle for the first instance, or ``None`` when another
    instance already owns it.
    """
    handle = _create_mutex(
        None,
        False,  # bInitialOwner: create the object only, do not acquire the lock.
        mutex_name,
    )
    if not handle:
        return None

    if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
        # Another instance is running. CreateMutex still returns a valid handle
        # to the existing mutex, but we must not use it for the single-instance
        # check — close it to avoid leaking the resource.
        _close_handle(handle)
        return None

    return handle


def release_instance_lock(handle) -> None:
    """Close the single-instance mutex handle (used on restart)."""
    if handle:
        _close_handle(handle)


# ── Shell integration ────────────────────────────────────────────────────────

def open_path(path) -> None:
    """Open *path* with its default handler (Explorer / default app)."""
    os.startfile(str(path))


def show_already_running_message(title: str, body: str) -> None:
    """Tell the user another instance is already running."""
    try:
        ctypes.windll.user32.MessageBoxW(
            0,
            body,
            title,
            0x00002000,  # MB_OK | MB_TOPMOST (no icon → no sound)
        )
    except Exception:
        logger.debug("show_already_running_message: MessageBoxW failed", exc_info=True)


# ── Screen-capture permission (always granted on Windows) ────────────────────

def screen_capture_permitted() -> bool:
    return True


def request_screen_capture_access() -> bool:
    return True


# ── Window helpers ───────────────────────────────────────────────────────────

def set_window_topmost(widget, on: bool) -> bool:
    """Toggle HWND_TOPMOST / HWND_NOTOPMOST on *widget* without moving it."""
    try:
        from ..system.win32_window_utils import (
            HWND_NOTOPMOST, HWND_TOPMOST, SWP_NOACTIVATE, SWP_NOMOVE,
            SWP_NOSIZE, get_hwnd_value,
        )
        hwnd = get_hwnd_value(widget.winId())
        if not hwnd:
            return False
        ctypes.windll.user32.SetWindowPos(
            wintypes.HWND(hwnd),
            wintypes.HWND(HWND_TOPMOST if on else HWND_NOTOPMOST),
            0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        )
        return True
    except Exception:
        logger.debug("set_window_topmost failed", exc_info=True)
        return False


def activate_app() -> None:
    """Windows activates the process via the normal foreground path."""
    return None


def set_window_shadow(widget, enabled: bool) -> bool:
    """No-op on Windows (native shadow is not managed here)."""
    return False


def set_window_level(widget, level: int) -> bool:
    """No-op on Windows (fullscreen state handles taskbar coverage)."""
    return False


# ── Launch-at-startup (synchronous fallback for the platform API) ───────────
# The production Windows startup toggle lives in system.startup_manager
# (async, with MSIX StartupTask support).  These sync helpers cover the
# unpackaged registry/shortcut path and keep the platform interface complete.

def _startup_shortcut_path() -> Path | None:
    from ..config import get_startup_reg_name
    appdata = os.getenv("APPDATA")
    if not appdata:
        return None
    return (
        Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        / "Startup" / f"{get_startup_reg_name()}.lnk"
    )


def startup_is_enabled() -> bool:
    """Return True if HushSnap is registered to run at login on Windows."""
    try:
        from ..config import get_startup_reg_name
        import winreg
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_READ,
        ) as key:
            winreg.QueryValueEx(key, get_startup_reg_name())
            return True
    except FileNotFoundError:
        pass
    except Exception:
        logger.debug("startup_is_enabled: registry check failed", exc_info=True)

    try:
        shortcut = _startup_shortcut_path()
        return bool(shortcut and shortcut.exists())
    except Exception:
        logger.debug("startup_is_enabled: shortcut check failed", exc_info=True)
        return False


def startup_set_enabled(enable: bool) -> bool:
    """Toggle the Run registry entry / startup shortcut synchronously."""
    try:
        from ..config import get_startup_reg_name
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        reg_name = get_startup_reg_name()

        try:
            shortcut = _startup_shortcut_path()
            if shortcut and shortcut.exists():
                shortcut.unlink()
        except Exception:
            logger.debug("startup_set_enabled: shortcut cleanup failed", exc_info=True)

        if enable:
            if getattr(sys, "frozen", False):
                cmd = f'"{sys.executable}"'
            else:
                python_dir = Path(sys.executable).parent
                pythonw = python_dir / "pythonw.exe"
                if not pythonw.exists():
                    pythonw = python_dir / "python.exe"
                entry = (Path(__file__).resolve().parent.parent.parent / "HushSnap.py").resolve()
                cmd = f'"{pythonw}" "{entry}"'
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_WRITE,
            ) as key:
                winreg.SetValueEx(key, reg_name, 0, winreg.REG_SZ, cmd)
            return True

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_WRITE,
            ) as key:
                winreg.DeleteValue(key, reg_name)
        except FileNotFoundError:
            pass
        return False
    except Exception:
        logger.debug("startup_set_enabled failed", exc_info=True)
        return False
