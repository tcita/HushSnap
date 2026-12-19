"""Platform abstraction layer.

OS-specific operations the rest of HushSnap needs are routed through this
package so the app and UI code stay platform-neutral:

* user data directory & system UI language
* single-instance lock
* opening paths in the OS shell / "already running" notice
* Screen Recording permission (macOS only; always granted on Windows)
* global hotkey backend (``hushsnap.platform._mac.MacGlobalHotkey``; Windows
  keeps its ``RegisterHotKey`` path in ``system.hotkey_manager``)
* Launch-at-startup state

``IS_WINDOWS`` / ``IS_MACOS`` are exported for the few call sites that
genuinely need to branch on the OS.
"""

from __future__ import annotations

import sys

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"

if IS_WINDOWS:
    from . import _win as _impl
elif IS_MACOS:
    from . import _mac as _impl
else:
    from . import _generic as _impl

get_user_data_dir = _impl.get_user_data_dir
is_running_as_package = _impl.is_running_as_package
get_current_package_family_name = _impl.get_current_package_family_name
get_system_ui_language = _impl.get_system_ui_language
acquire_instance_lock = _impl.acquire_instance_lock
release_instance_lock = _impl.release_instance_lock
open_path = _impl.open_path
show_already_running_message = _impl.show_already_running_message
screen_capture_permitted = _impl.screen_capture_permitted
request_screen_capture_access = _impl.request_screen_capture_access
startup_is_enabled = _impl.startup_is_enabled
startup_set_enabled = _impl.startup_set_enabled
set_window_topmost = _impl.set_window_topmost
activate_app = _impl.activate_app
set_window_shadow = _impl.set_window_shadow
set_window_level = _impl.set_window_level

__all__ = [
    "IS_WINDOWS",
    "IS_MACOS",
    "get_user_data_dir",
    "is_running_as_package",
    "get_current_package_family_name",
    "get_system_ui_language",
    "acquire_instance_lock",
    "release_instance_lock",
    "open_path",
    "show_already_running_message",
    "screen_capture_permitted",
    "request_screen_capture_access",
    "startup_is_enabled",
    "startup_set_enabled",
    "set_window_topmost",
    "activate_app",
    "set_window_shadow",
    "set_window_level",
]
