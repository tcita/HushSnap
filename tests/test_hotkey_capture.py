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


@pytest.fixture
def windows_mode(monkeypatch):
    from hushsnap import platform as platform_api
    monkeypatch.setattr(platform_api, "IS_MACOS", False)


def test_windows_bare_modifier_presses_are_ignored(qapp, windows_mode):
    from hushsnap.ui.settings_dialog import HotkeyCaptureDialog

    dlg = HotkeyCaptureDialog(_translate)
    dlg.show()
    qapp.processEvents()
    try:
        cases = [
            (QtCore.Qt.Key.Key_Control, QtCore.Qt.KeyboardModifier.ControlModifier),
            (QtCore.Qt.Key.Key_Alt, QtCore.Qt.KeyboardModifier.AltModifier),
            (QtCore.Qt.Key.Key_Shift, QtCore.Qt.KeyboardModifier.ShiftModifier),
            (QtCore.Qt.Key.Key_Meta, QtCore.Qt.KeyboardModifier.MetaModifier),
        ]
        for key, mod in cases:
            QtTest.QTest.keyPress(dlg, key, mod)
            qapp.processEvents()
            assert dlg.captured_hotkey is None
            assert not dlg.save_button.isEnabled()
            assert _pill_texts(dlg) == ["Press shortcut..."]

            QtTest.QTest.keyRelease(dlg, key, mod)
            qapp.processEvents()
            assert dlg.captured_hotkey is None
            assert not dlg.save_button.isEnabled()
            assert _pill_texts(dlg) == ["Press shortcut..."]
    finally:
        dlg.close()


def test_windows_ctrl_combo_captures_pills_and_enables_save(qapp, windows_mode):
    from hushsnap.ui.settings_dialog import HotkeyCaptureDialog

    dlg = HotkeyCaptureDialog(_translate)
    dlg.show()
    qapp.processEvents()
    try:
        QtTest.QTest.keyClick(dlg, QtCore.Qt.Key.Key_Q, QtCore.Qt.KeyboardModifier.ControlModifier)
        qapp.processEvents()

        assert dlg.captured_hotkey == "Ctrl+Q"
        assert dlg.save_button.isEnabled()
        assert _pill_texts(dlg) == ["Ctrl", "+", "Q"]
        assert dlg.status_title.text() == "Ctrl+Q"
        assert dlg.feedback_label.text() == (
            "Captured: Ctrl+Q. Click Save to apply."
        )
    finally:
        dlg.close()


def test_windows_conflict_prone_combo_shows_warning_feedback(qapp, windows_mode):
    from hushsnap.ui.settings_dialog import HotkeyCaptureDialog

    dlg = HotkeyCaptureDialog(_translate)
    dlg.show()
    qapp.processEvents()
    try:
        QtTest.QTest.keyClick(dlg, QtCore.Qt.Key.Key_C, QtCore.Qt.KeyboardModifier.ControlModifier)
        qapp.processEvents()

        assert dlg.captured_hotkey == "Ctrl+C"
        assert dlg.save_button.isEnabled()
        assert _pill_texts(dlg) == ["Ctrl", "+", "C"]
        assert dlg.status_title.text() == "Ctrl+C"
        assert dlg.feedback_label.text() == (
            "Ctrl+C may conflict with common shortcuts. Save anyway?"
        )
    finally:
        dlg.close()


@pytest.mark.parametrize(
    "modifier,expected_prefix",
    [
        (QtCore.Qt.KeyboardModifier.ControlModifier, "Ctrl"),
        (QtCore.Qt.KeyboardModifier.AltModifier, "Alt"),
        (QtCore.Qt.KeyboardModifier.ShiftModifier, "Shift"),
        (QtCore.Qt.KeyboardModifier.MetaModifier, "Win"),
    ],
)
def test_windows_modifier_keys_map_to_hotkey_tokens(qapp, windows_mode, modifier, expected_prefix):
    from hushsnap.ui.settings_dialog import HotkeyCaptureDialog

    dlg = HotkeyCaptureDialog(_translate)
    dlg.show()
    qapp.processEvents()
    try:
        QtTest.QTest.keyClick(dlg, QtCore.Qt.Key.Key_Q, modifier)
        qapp.processEvents()
        assert dlg.captured_hotkey == f"{expected_prefix}+Q"
    finally:
        dlg.close()


def test_windows_combined_modifiers_are_canonicalized(qapp, windows_mode):
    from hushsnap.ui.settings_dialog import HotkeyCaptureDialog

    dlg = HotkeyCaptureDialog(_translate)
    dlg.show()
    qapp.processEvents()
    try:
        mods = (
            QtCore.Qt.KeyboardModifier.ControlModifier
            | QtCore.Qt.KeyboardModifier.AltModifier
            | QtCore.Qt.KeyboardModifier.ShiftModifier
            | QtCore.Qt.KeyboardModifier.MetaModifier
        )
        QtTest.QTest.keyClick(dlg, QtCore.Qt.Key.Key_Q, mods)
        qapp.processEvents()
        assert dlg.captured_hotkey == "Ctrl+Alt+Shift+Win+Q"
        assert _pill_texts(dlg) == ["Ctrl", "+", "Alt", "+", "Shift", "+", "Win", "+", "Q"]
    finally:
        dlg.close()


@pytest.mark.parametrize(
    "key",
    [
        QtCore.Qt.Key.Key_Backspace,
        QtCore.Qt.Key.Key_Tab,
        QtCore.Qt.Key.Key_Return,
        QtCore.Qt.Key.Key_Left,
        QtCore.Qt.Key.Key_Space,
    ],
)
def test_windows_unusable_main_keys_are_ignored(qapp, windows_mode, key):
    from hushsnap.ui.settings_dialog import HotkeyCaptureDialog

    dlg = HotkeyCaptureDialog(_translate)
    dlg.show()
    qapp.processEvents()
    try:
        QtTest.QTest.keyClick(dlg, key)
        qapp.processEvents()
        assert dlg.captured_hotkey is None
        assert not dlg.save_button.isEnabled()
        assert _pill_texts(dlg) == ["Press shortcut..."]
    finally:
        dlg.close()


def test_windows_capture_replaces_previous_combo(qapp, windows_mode):
    from hushsnap.ui.settings_dialog import HotkeyCaptureDialog

    dlg = HotkeyCaptureDialog(_translate)
    dlg.show()
    qapp.processEvents()
    try:
        QtTest.QTest.keyClick(dlg, QtCore.Qt.Key.Key_Q, QtCore.Qt.KeyboardModifier.ControlModifier)
        qapp.processEvents()
        assert dlg.captured_hotkey == "Ctrl+Q"

        QtTest.QTest.keyClick(dlg, QtCore.Qt.Key.Key_A, QtCore.Qt.KeyboardModifier.AltModifier)
        qapp.processEvents()
        assert dlg.captured_hotkey == "Alt+A"
        assert _pill_texts(dlg) == ["Alt", "+", "A"]
        assert dlg.save_button.isEnabled()
    finally:
        dlg.close()


def test_windows_invalid_parsed_hotkey_is_ignored(qapp, windows_mode, monkeypatch):
    import hushsnap.ui.settings_dialog as settings_dialog

    def _reject(_text):
        raise ValueError("unsupported key")

    monkeypatch.setattr(settings_dialog, "parse_hotkey", _reject)
    dlg = settings_dialog.HotkeyCaptureDialog(_translate)
    dlg.show()
    qapp.processEvents()
    try:
        QtTest.QTest.keyClick(dlg, QtCore.Qt.Key.Key_Q, QtCore.Qt.KeyboardModifier.ControlModifier)
        qapp.processEvents()
        assert dlg.captured_hotkey is None
        assert not dlg.save_button.isEnabled()
        assert _pill_texts(dlg) == ["Press shortcut..."]
    finally:
        dlg.close()
