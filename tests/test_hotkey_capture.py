"""Hotkey capture dialog modifier handling tests.

Command (⌘) is reported by Qt as ControlModifier on macOS.  The capture
dialog must map platform modifiers to the right config tokens so Cmd+<key>
combos are captured, while bare modifier presses stay ignored.
"""

import pytest
from PyQt6 import QtCore, QtWidgets, QtTest


@pytest.fixture
def qapp():
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app


def _translate(key, **kwargs):
    table = {
        "settings_hotkey_capture_title": "Change Screenshot Hotkey",
        "settings_hotkey_capture_hint": "Press the hotkey combination you want to use.",
        "settings_hotkey_capture_placeholder": "Press shortcut...",
        "settings_hotkey_capture_waiting": "Listening now. Press your shortcut.",
        "settings_hotkey_capture_captured": "Captured: {hotkey}. Click Save to apply.",
        "settings_hotkey_capture_risky": "{hotkey} may conflict with common shortcuts. Save anyway?",
        "settings_hotkey_capture_cancel_btn": "Cancel",
        "settings_save_hotkey_btn": "Save Hotkey",
    }
    return table.get(key, key).format(**kwargs)


def _pill_texts(dialog):
    texts = []
    for i in range(dialog.pills_layout.count()):
        w = dialog.pills_layout.itemAt(i).widget()
        if isinstance(w, QtWidgets.QLabel):
            texts.append(w.text())
    return texts


def test_mac_bare_modifier_is_ignored(qapp, monkeypatch):
    from hushsnap import platform as platform_api
    from hushsnap.ui.settings_dialog import HotkeyCaptureDialog

    monkeypatch.setattr(platform_api, "IS_MACOS", True)
    dlg = HotkeyCaptureDialog(_translate)
    dlg.show()
    qapp.processEvents()
    try:
        QtTest.QTest.keyPress(dlg, QtCore.Qt.Key.Key_Control, QtCore.Qt.KeyboardModifier.ControlModifier)
        qapp.processEvents()
        assert dlg.captured_hotkey is None
        assert not dlg.save_button.isEnabled()
        assert _pill_texts(dlg) == ["Press shortcut..."]

        QtTest.QTest.keyRelease(dlg, QtCore.Qt.Key.Key_Control, QtCore.Qt.KeyboardModifier.ControlModifier)
        qapp.processEvents()
        assert dlg.captured_hotkey is None
        assert not dlg.save_button.isEnabled()
        assert _pill_texts(dlg) == ["Press shortcut..."]
    finally:
        dlg.close()


def test_mac_command_combo_is_captured(qapp, monkeypatch):
    from hushsnap import platform as platform_api
    from hushsnap.ui.settings_dialog import HotkeyCaptureDialog

    monkeypatch.setattr(platform_api, "IS_MACOS", True)
    dlg = HotkeyCaptureDialog(_translate)
    dlg.show()
    qapp.processEvents()
    try:
        QtTest.QTest.keyClick(
            dlg,
            QtCore.Qt.Key.Key_Q,
            QtCore.Qt.KeyboardModifier.ControlModifier,
        )
        qapp.processEvents()
        assert dlg.captured_hotkey == "Cmd+Q"
        assert dlg.save_button.isEnabled()
        assert _pill_texts(dlg) == ["Cmd", "+", "Q"]
        # Releasing the modifiers after capture must not wipe the captured combo.
        assert dlg.captured_hotkey == "Cmd+Q"
        assert _pill_texts(dlg) == ["Cmd", "+", "Q"]
    finally:
        dlg.close()


def test_mac_shift_command_combo_is_captured(qapp, monkeypatch):
    from hushsnap import platform as platform_api
    from hushsnap.ui.settings_dialog import HotkeyCaptureDialog

    monkeypatch.setattr(platform_api, "IS_MACOS", True)
    dlg = HotkeyCaptureDialog(_translate)
    dlg.show()
    qapp.processEvents()
    try:
        QtTest.QTest.keyClick(
            dlg,
            QtCore.Qt.Key.Key_Q,
            QtCore.Qt.KeyboardModifier.ControlModifier
            | QtCore.Qt.KeyboardModifier.ShiftModifier,
        )
        qapp.processEvents()
        assert dlg.captured_hotkey == "Shift+Cmd+Q"
        assert dlg.save_button.isEnabled()
        assert _pill_texts(dlg) == ["Shift", "+", "Cmd", "+", "Q"]
    finally:
        dlg.close()


def test_windows_modifier_mapping_unchanged(qapp, monkeypatch):
    from hushsnap import platform as platform_api
    from hushsnap.ui.settings_dialog import _qt_modifiers_to_tokens

    monkeypatch.setattr(platform_api, "IS_MACOS", False)
    mods = (
        QtCore.Qt.KeyboardModifier.ControlModifier
        | QtCore.Qt.KeyboardModifier.AltModifier
        | QtCore.Qt.KeyboardModifier.ShiftModifier
        | QtCore.Qt.KeyboardModifier.MetaModifier
    )
    assert _qt_modifiers_to_tokens(mods) == ["Ctrl", "Alt", "Shift", "Win"]
