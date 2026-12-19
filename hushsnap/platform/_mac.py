"""macOS implementations for the platform abstraction layer.

Covers the OS-specific pieces the app needs on macOS:

* user data directory (Application Support), system UI language
* single-instance lock (flock on a lock file in the data directory)
* "open in default app" shell integration
* Screen Recording permission (CoreGraphics preflight / request)
* global hotkeys (Carbon ``RegisterEventHotKey`` — no Accessibility
  permission required, unlike NSEvent global monitors / pynput)
* "Launch at startup" (per-user LaunchAgent plist)
"""

from __future__ import annotations

import ctypes
import fcntl
import logging
import os
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)

# ── Paths ────────────────────────────────────────────────────────────────────

def get_user_data_dir(folder_name: str) -> Path:
    """Return the user-writable data directory for *folder_name*.

    macOS convention: ``~/Library/Application Support/<folder_name>``.
    """
    path = Path.home() / "Library" / "Application Support" / folder_name
    try:
        path.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        logger.debug(f"Failed to create user data dir at {path}: {e}. Falling back to temp.")
        path = Path(tempfile.gettempdir()) / folder_name
        try:
            path.mkdir(parents=True, exist_ok=True)
        except Exception as e2:
            logger.critical(f"Failed to create temp data dir: {e2}")
    return path


def is_running_as_package() -> bool:
    return False


def get_current_package_family_name() -> str | None:
    return None


# ── System language ──────────────────────────────────────────────────────────

def get_system_ui_language() -> str:
    """Return 'zh', 'zh-TW', 'ja' or 'en' for the user's macOS UI language."""
    from ..translations import UI_LANG_EN, UI_LANG_JA, UI_LANG_ZH, UI_LANG_ZH_TW

    raw = ""
    try:
        # AppleLocale is the most reliable single source (e.g. "zh_TW", "en_US").
        out = subprocess.run(
            ["defaults", "read", "-g", "AppleLocale"],
            capture_output=True, text=True, timeout=2,
        )
        raw = (out.stdout or "").strip()
    except Exception:
        logger.debug("Failed to read AppleLocale from defaults", exc_info=True)

    if not raw:
        try:
            import locale
            raw = (locale.getlocale()[0] or "")
        except Exception:
            raw = ""
    if not raw:
        raw = os.environ.get("LANG", "")

    normalized = raw.strip().lower().replace("-", "_")
    if normalized.startswith("zh"):
        if any(tag in normalized for tag in ("_tw", "_hk", "_mo", "_hant")):
            return UI_LANG_ZH_TW
        return UI_LANG_ZH
    if normalized.startswith("ja"):
        return UI_LANG_JA
    return UI_LANG_EN


# ── Single-instance lock ─────────────────────────────────────────────────────

def acquire_instance_lock(lock_path) -> object | None:
    """Take an exclusive non-blocking flock on *lock_path*.

    Returns the open file object (keep it referenced for the process
    lifetime) on success, or ``None`` if another instance holds it.
    """
    try:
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
    """Release the flock and close the lock file."""
    if not handle:
        return
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass
    try:
        handle.close()
    except Exception:
        pass


# ── Shell integration ────────────────────────────────────────────────────────

def open_path(path) -> None:
    """Open *path* with its default handler (``open``)."""
    subprocess.Popen(["open", str(path)])


def show_already_running_message(title: str, body: str) -> None:
    """Tell the user another instance is already running via QMessageBox."""
    try:
        from PyQt6 import QtWidgets
        if QtWidgets.QApplication.instance() is None:
            app = QtWidgets.QApplication([])
            _ = app
        activate_app()
        QtWidgets.QMessageBox.information(None, title, body)
    except Exception:
        logger.debug("show_already_running_message failed", exc_info=True)


# ── Screen Recording permission ──────────────────────────────────────────────

_CoreGraphics = ctypes.CDLL(
    "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
)
_CoreGraphics.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
_CoreGraphics.CGPreflightScreenCaptureAccess.argtypes = []
_CoreGraphics.CGRequestScreenCaptureAccess.restype = ctypes.c_bool
_CoreGraphics.CGRequestScreenCaptureAccess.argtypes = []


def screen_capture_permitted() -> bool:
    """True when this process has Screen Recording permission.

    Without permission ``QScreen.grabWindow`` still returns a full-size,
    non-null image — a uniform privacy placeholder — so the capture code
    cannot detect the missing grant from the pixmap itself.  Always check
    this preflight instead.
    """
    try:
        return bool(_CoreGraphics.CGPreflightScreenCaptureAccess())
    except Exception:
        logger.debug("CGPreflightScreenCaptureAccess failed", exc_info=True)
        return True


def request_screen_capture_access() -> bool:
    """Show the system Screen Recording prompt (first time only).

    Returns True if permission is already granted.  On first call macOS
    adds the app to System Settings → Privacy & Security → Screen Recording
    and requires the app to be relaunched after the user enables it.
    """
    try:
        return bool(_CoreGraphics.CGRequestScreenCaptureAccess())
    except Exception:
        logger.debug("CGRequestScreenCaptureAccess failed", exc_info=True)
        return False


# ── Global hotkey (Carbon RegisterEventHotKey) ───────────────────────────────

def _fourcc(s: str) -> int:
    return (
        (ord(s[0]) << 24) | (ord(s[1]) << 16) | (ord(s[2]) << 8) | ord(s[3])
    )


_kEventClassKeyboard = _fourcc("keyb")
_kEventHotKeyPressed = 5
_kEventParamDirectObject = _fourcc("----")
_typeEventHotKeyID = _fourcc("hkid")

_cmdKey = 0x0100
_shiftKey = 0x0200
_optionKey = 0x0800
_controlKey = 0x1000

_kEventHotKeyID_signature = _fourcc("HSNP")
_kEventHotKeyID_id = 1


class _EventTypeSpec(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


class _EventHotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


_EventHandlerProc = ctypes.CFUNCTYPE(
    ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
)

_carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
_carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
_carbon.GetApplicationEventTarget.argtypes = []
# On 64-bit macOS an EventHandlerUPP is just the function pointer itself
# (NewEventHandlerUPP is an inline header macro, not an exported symbol).
_carbon.InstallEventHandler.restype = ctypes.c_int32
_carbon.InstallEventHandler.argtypes = [
    ctypes.c_void_p,  # inTarget
    _EventHandlerProc,  # inHandler (EventHandlerUPP)
    ctypes.c_ulong,   # inNumTypes
    ctypes.POINTER(_EventTypeSpec),
    ctypes.c_void_p,  # inUserData
    ctypes.POINTER(ctypes.c_void_p),  # outRef
]
_carbon.RegisterEventHotKey.restype = ctypes.c_int32
_carbon.RegisterEventHotKey.argtypes = [
    ctypes.c_uint32,   # inHotKeyCode
    ctypes.c_uint32,   # inHotKeyModifiers
    _EventHotKeyID,    # inHotKeyID (by value)
    ctypes.c_void_p,   # inTarget
    ctypes.c_uint32,   # inOptions
    ctypes.POINTER(ctypes.c_void_p),  # outRef
]
_carbon.UnregisterEventHotKey.restype = ctypes.c_int32
_carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
_carbon.GetEventParameter.restype = ctypes.c_int32
_carbon.GetEventParameter.argtypes = [
    ctypes.c_void_p,   # inEvent
    ctypes.c_uint32,   # inName
    ctypes.c_uint32,   # inDesiredType
    ctypes.c_void_p,   # outData (NULL to query size)
    ctypes.c_ulong,    # inBufferSize
    ctypes.POINTER(ctypes.c_ulong),  # outActualSize
    ctypes.c_void_p,   # outData again via pointer
]


def _build_vk_to_keycode() -> dict[int, int]:
    """Map Windows virtual-key codes (what ``config.parse_hotkey`` produces)
    to macOS virtual key codes (Carbon ``RegisterEventHotKey``).

    Only the keys the hotkey parser supports are mapped.  Letters/digits use
    the hardware-layout-independent ANSI codes, matching the Caps/ANSI key
    table used by Carbon's virtual key codes.
    """
    letter_codes = {
        "A": 0x00, "S": 0x01, "D": 0x02, "F": 0x03, "H": 0x04, "G": 0x05,
        "Z": 0x06, "X": 0x07, "C": 0x08, "V": 0x09, "B": 0x0B, "Q": 0x0C,
        "W": 0x0D, "E": 0x0E, "R": 0x0F, "Y": 0x10, "T": 0x11, "O": 0x1F,
        "U": 0x20, "I": 0x22, "P": 0x23, "L": 0x25, "J": 0x26, "K": 0x28,
        "N": 0x2D, "M": 0x2E,
    }
    digit_codes = {
        "1": 0x12, "2": 0x13, "3": 0x14, "4": 0x15, "6": 0x16, "5": 0x17,
        "9": 0x19, "7": 0x1A, "8": 0x1C, "0": 0x1D,
    }
    # F1..F20 in order (F21+ do not exist on Apple keyboards).
    fkey_codes = [
        0x7A, 0x78, 0x63, 0x76, 0x60, 0x61, 0x62, 0x64, 0x65, 0x6D,
        0x67, 0x6F, 0x69, 0x6B, 0x71, 0x6A, 0x40, 0x4F, 0x50, 0x5A,
    ]
    mapping: dict[int, int] = {}
    for ch, code in letter_codes.items():
        mapping[ord(ch)] = code
    for ch, code in digit_codes.items():
        mapping[ord(ch)] = code
    for idx, code in enumerate(fkey_codes, start=1):
        mapping[0x6F + idx] = code  # VK_F1 = 0x70
    mapping.update({
        0x1B: 0x35,  # ESC
        0x09: 0x30,  # TAB
        0x0D: 0x24,  # ENTER / RETURN
        0x20: 0x31,  # SPACE
        0x25: 0x7B,  # LEFT
        0x26: 0x7E,  # UP
        0x27: 0x7C,  # RIGHT
        0x28: 0x7D,  # DOWN
    })
    return mapping


_VK_TO_KEYCODE = _build_vk_to_keycode()


def _mac_keycode(vk: int) -> int | None:
    return _VK_TO_KEYCODE.get(vk)


def _mac_modifiers(modifier_mask: int) -> int:
    """Translate the Windows-style MOD_* bitmask to Carbon modifier flags."""
    from ..constants import MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN

    mods = 0
    if modifier_mask & MOD_CONTROL:
        mods |= _controlKey
    if modifier_mask & MOD_ALT:
        mods |= _optionKey
    if modifier_mask & MOD_SHIFT:
        mods |= _shiftKey
    if modifier_mask & MOD_WIN:
        mods |= _cmdKey
    return mods


# Carbon delivers the hotkey through a C callback; keep the active backend
# reachable from the module-level trampoline.
_active_hotkey: "MacGlobalHotkey | None" = None
_installed_handler_ref = None
_handler_proc_ref = None


def _carbon_hotkey_handler(_call_ref, event, _user_data):
    backend = _active_hotkey
    if backend is None:
        return 0
    try:
        hkid = _EventHotKeyID()
        actual = ctypes.c_ulong(0)
        status = _carbon.GetEventParameter(
            event,
            _kEventParamDirectObject,
            _typeEventHotKeyID,
            None,
            ctypes.sizeof(hkid),
            ctypes.byref(actual),
            ctypes.byref(hkid),
        )
        if status == 0 and hkid.id == _kEventHotKeyID_id:
            backend._dispatch()
    except Exception:
        logger.exception("Carbon hotkey handler failed")
    return 0


def _ensure_event_handler_installed():
    global _installed_handler_ref, _handler_proc_ref
    if _installed_handler_ref is not None:
        return
    proc = _EventHandlerProc(_carbon_hotkey_handler)
    spec = _EventTypeSpec(_kEventClassKeyboard, _kEventHotKeyPressed)
    out_ref = ctypes.c_void_p()
    status = _carbon.InstallEventHandler(
        _carbon.GetApplicationEventTarget(),
        proc,
        1,
        ctypes.byref(spec),
        None,
        ctypes.byref(out_ref),
    )
    if status != 0:
        raise OSError(f"InstallEventHandler failed (OSStatus {status})")
    # Keep the CFUNCTYPE object and UPP alive for the process lifetime.
    _handler_proc_ref = proc
    _installed_handler_ref = out_ref


class MacGlobalHotkey:
    """Global hotkey via Carbon ``RegisterEventHotKey``.

    Works without Accessibility permission (Carbon hotkeys predate the
    TCC-gated event taps).  The callback fires on the main run loop, so it
    is safe to grab screens and drive Qt directly from ``on_pressed``.
    """

    def __init__(self, on_pressed):
        self._on_pressed = on_pressed
        self._hotkey_ref = None
        self._installed = False

    def _dispatch(self):
        cb = self._on_pressed
        if cb is not None:
            cb()

    def register(self, modifier_mask: int, virtual_key: int) -> bool:
        self.unregister()
        keycode = _mac_keycode(virtual_key)
        if keycode is None:
            logger.warning("hotkey: unsupported key on macOS (vk=0x%X)", virtual_key)
            return False

        global _active_hotkey
        try:
            _ensure_event_handler_installed()
        except Exception:
            logger.exception("hotkey: failed to install Carbon event handler")
            return False

        _active_hotkey = self
        hotkey_id = _EventHotKeyID(_kEventHotKeyID_signature, _kEventHotKeyID_id)
        out_ref = ctypes.c_void_p()
        status = _carbon.RegisterEventHotKey(
            keycode,
            _mac_modifiers(modifier_mask),
            hotkey_id,
            _carbon.GetApplicationEventTarget(),
            0,
            ctypes.byref(out_ref),
        )
        if status != 0:
            logger.warning(
                "hotkey: RegisterEventHotKey failed (OSStatus %d) for vk=0x%X mask=0x%X",
                status, virtual_key, modifier_mask,
            )
            if _active_hotkey is self:
                _active_hotkey = None
            return False

        self._hotkey_ref = out_ref
        self._installed = True
        return True

    def unregister(self) -> None:
        global _active_hotkey
        if self._hotkey_ref is not None:
            try:
                _carbon.UnregisterEventHotKey(self._hotkey_ref)
            except Exception:
                logger.debug("hotkey: UnregisterEventHotKey failed", exc_info=True)
            self._hotkey_ref = None
        self._installed = False
        if _active_hotkey is self:
            _active_hotkey = None

    def release(self) -> None:
        self.unregister()


# ── Native AppKit window helpers (via the Objective-C runtime) ───────────────

_objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
_objc.sel_registerName.restype = ctypes.c_void_p
_objc.sel_registerName.argtypes = [ctypes.c_char_p]
_objc.objc_getClass.restype = ctypes.c_void_p
_objc.objc_getClass.argtypes = [ctypes.c_char_p]


def _objc_selector(name: str) -> int:
    return _objc.sel_registerName(name.encode("utf-8"))


def _objc_msg(recv, selector: str, restype=ctypes.c_void_p, argtypes=(), *args):
    """Send one Objective-C message through ``objc_msgSend``."""
    fn = ctypes.cast(
        _objc.objc_msgSend,
        ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes),
    )
    return fn(recv, _objc_selector(selector), *args)


def _ns_window_for_widget(widget):
    """Return the NSWindow* backing a Qt top-level widget, or None."""
    try:
        view_ptr = int(widget.winId())
        if not view_ptr:
            return None
        # Qt's winId() is the NSView*; ask it for its containing NSWindow.
        win = _objc_msg(ctypes.c_void_p(view_ptr), "window", ctypes.c_void_p)
        return win or None
    except Exception:
        logger.debug("Failed to resolve NSWindow for widget", exc_info=True)
        return None


def set_window_topmost(widget, on: bool) -> bool:
    """Set NSWindow level to floating (pinned/topmost) or normal.

    Qt's ``WindowStaysOnTopHint`` maps to a Cocoa window level, but toggling
    the flag at runtime recreates the window.  Adjusting the NSWindow level
    directly keeps geometry/state and gives pinned OCR popups real topmost
    behaviour when the app is inactive.
    """
    ns_window = _ns_window_for_widget(widget)
    if not ns_window:
        return False
    try:
        # NSFloatingWindowLevel = 3, NSNormalWindowLevel = 0.
        _objc_msg(
            ctypes.c_void_p(ns_window),
            "setLevel:",
            None,
            (ctypes.c_long,),
            3 if on else 0,
        )
        if on:
            _objc_msg(ctypes.c_void_p(ns_window), "orderFrontRegardless", None)
        return True
    except Exception:
        logger.debug("set_window_topmost failed", exc_info=True)
        return False


def set_window_shadow(widget, enabled: bool) -> bool:
    """Enable/disable the native macOS NSWindow drop shadow.

    Windows that paint their own custom soft shadow inside transparent margins
    (thumbnail, OCR popup, pinned image) look wrong with the native shadow too:
    the two combine into a visible translucent backing plate.  Turning the
    native shadow off leaves only our painted shadow, matching Windows.
    """
    ns_window = _ns_window_for_widget(widget)
    if not ns_window:
        return False
    try:
        _objc_msg(
            ctypes.c_void_p(ns_window),
            "setHasShadow:",
            None,
            (ctypes.c_bool,),
            bool(enabled),
        )
        return True
    except Exception:
        logger.debug("set_window_shadow failed", exc_info=True)
        return False


def set_window_level(widget, level: int) -> bool:
    """Set the NSWindow level (e.g. above the menu bar for capture overlays)."""
    ns_window = _ns_window_for_widget(widget)
    if not ns_window:
        return False
    try:
        _objc_msg(
            ctypes.c_void_p(ns_window),
            "setLevel:",
            None,
            (ctypes.c_long,),
            int(level),
        )
        return True
    except Exception:
        logger.debug("set_window_level failed", exc_info=True)
        return False


def activate_app() -> None:
    """Bring the (possibly LSUIElement/accessory) app to the foreground."""
    try:
        cls = _objc.objc_getClass(b"NSApplication")
        if not cls:
            return
        ns_app = _objc_msg(ctypes.c_void_p(cls), "sharedApplication", ctypes.c_void_p)
        if ns_app:
            _objc_msg(
                ctypes.c_void_p(ns_app),
                "activateIgnoringOtherApps:",
                None,
                (ctypes.c_bool,),
                True,
            )
    except Exception:
        logger.debug("activate_app failed", exc_info=True)


# ── Launch at startup (LaunchAgent) ──────────────────────────────────────────

def _launch_agent_label() -> str:
    return "com.hushsnap.app" if getattr(sys, "frozen", False) else "com.hushsnap.app.dev"


def _launch_agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{_launch_agent_label()}.plist"


def _launch_agent_program_args() -> list[str]:
    if getattr(sys, "frozen", False):
        # Prefer launching the .app through LaunchServices rather than
        # exec'ing the inner Mach-O directly: macOS 27's MenuBarAgent resolves
        # the bundle identity more reliably that way, and `open` exits
        # immediately (LaunchAgent doesn't need to stay alive).
        exe = Path(sys.executable).resolve()
        for parent in exe.parents:
            if parent.suffix == ".app":
                return ["/usr/bin/open", "-a", str(parent)]
        return [str(exe)]
    entry = Path(__file__).resolve().parent.parent.parent / "HushSnap.py"
    return [sys.executable, str(entry.resolve())]


def startup_is_enabled() -> bool:
    return _launch_agent_path().exists()


def startup_set_enabled(enable: bool) -> bool:
    path = _launch_agent_path()
    if not enable:
        try:
            path.unlink(missing_ok=True)
        except Exception:
            logger.exception("startup: failed to remove LaunchAgent")
            return False
        return False

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        plist = {
            "Label": _launch_agent_label(),
            "ProgramArguments": _launch_agent_program_args(),
            "RunAtLoad": True,
            "KeepAlive": False,
            "ProcessType": "Interactive",
            # Only load inside the graphical login session (open -a needs
            # LaunchServices / WindowServer).
            "LimitLoadToSessionType": "Aqua",
        }
        with open(path, "wb") as fh:
            plistlib.dump(plist, fh)
        return True
    except Exception:
        logger.exception("startup: failed to write LaunchAgent")
        return False
