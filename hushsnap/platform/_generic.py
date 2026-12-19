"""Fallback (Linux / other POSIX) implementations for the platform layer.

Not a supported target — just enough so imports and basic startup don't
crash when running the test-suite or a dev session on another POSIX system.
"""

from __future__ import annotations

import logging
import subprocess
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)


def get_user_data_dir(folder_name: str) -> Path:
    path = Path.home() / f".{folder_name.lower()}"
    try:
        path.mkdir(parents=True, exist_ok=True)
    except Exception:
        path = Path(tempfile.gettempdir()) / folder_name
        path.mkdir(parents=True, exist_ok=True)
    return path


def is_running_as_package() -> bool:
    return False


def get_current_package_family_name() -> str | None:
    return None


def get_system_ui_language() -> str:
    from ..translations import UI_LANG_EN, UI_LANG_JA, UI_LANG_ZH, UI_LANG_ZH_TW

    try:
        import locale
        raw = (locale.getlocale()[0] or "").lower().replace("-", "_")
    except Exception:
        raw = ""
    if raw.startswith("zh"):
        if any(tag in raw for tag in ("_tw", "_hk", "_mo", "_hant")):
            return UI_LANG_ZH_TW
        return UI_LANG_ZH
    if raw.startswith("ja"):
        return UI_LANG_JA
    return UI_LANG_EN


def acquire_instance_lock(lock_path) -> object | None:
    try:
        import fcntl
        path = Path(lock_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(path, "a+")
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return None
        return fh
    except Exception:
        logger.exception("acquire_instance_lock failed")
        return None


def release_instance_lock(handle) -> None:
    if not handle:
        return
    try:
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass
    try:
        handle.close()
    except Exception:
        pass


def open_path(path) -> None:
    subprocess.Popen(["xdg-open", str(path)])


def show_already_running_message(title: str, body: str) -> None:
    try:
        from PyQt6 import QtWidgets
        QtWidgets.QMessageBox.information(None, title, body)
    except Exception:
        logger.debug("show_already_running_message failed", exc_info=True)


def screen_capture_permitted() -> bool:
    return True


def request_screen_capture_access() -> bool:
    return True


def startup_is_enabled() -> bool:
    return False


def startup_set_enabled(enable: bool) -> bool:
    return False


def set_window_topmost(widget, on: bool) -> bool:
    try:
        if on:
            widget.raise_()
        return True
    except Exception:
        logger.debug("set_window_topmost failed", exc_info=True)
        return False


def activate_app() -> None:
    return None


def set_window_shadow(widget, enabled: bool) -> bool:
    return False


def set_window_level(widget, level: int) -> bool:
    return False
