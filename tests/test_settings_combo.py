"""Regression tests for macOS QComboBox popup vertical margins.

Qt's QComboBoxPrivateContainer inserts top/bottom spacer items sized by
QStyle::PM_MenuVMargin on macOS, which showed up as white bands above and
below the styled Settings dropdowns.  trim_mac_combo_popup_margins removes
them and keeps the list flush with the popup frame.
"""

import sys
import pytest
from PyQt6 import QtWidgets


@pytest.fixture
def qapp():
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app


def _popup_metrics(combo):
    popup = combo.view().window()
    layout = popup.layout()
    spacers = []
    if layout is not None:
        for i in range(layout.count()):
            spacer = layout.itemAt(i).spacerItem()
            if spacer is not None:
                spacers.append(spacer.sizeHint().height())
    view = combo.view()
    rows_h = sum(
        view.visualRect(combo.model().index(i, 0)).height()
        for i in range(combo.count())
    )
    return popup, view, spacers, rows_h


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS QComboBox popup menu margins")
def test_mac_settings_combo_popup_has_no_vertical_bands(qapp):
    from hushsnap.ui.settings_dialog import SleekComboBox

    combo = SleekComboBox()
    combo.addItems(["Off", "Vine", "Butterfly", "Floral"])
    combo.resize(160, 30)
    combo.show()
    qapp.processEvents()
    try:
        # Re-open twice: the container re-applies its margin-based popup
        # height on every show.
        for _ in range(2):
            combo.showPopup()
            qapp.processEvents()
            popup, view, spacers, rows_h = _popup_metrics(combo)
            assert spacers == []
            assert view.geometry().top() == 0
            assert view.height() == popup.height()
            assert rows_h + 2 * view.frameWidth() == view.height()
            combo.hidePopup()
            qapp.processEvents()
    finally:
        combo.hidePopup()
        combo.close()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS QComboBox popup menu margins")
def test_mac_font_combo_popup_has_no_vertical_bands(qapp):
    from hushsnap.ui.editor.widgets.controls import _CuratedFontComboBox

    combo = _CuratedFontComboBox()
    combo.resize(160, 30)
    combo.show()
    qapp.processEvents()
    try:
        combo.showPopup()
        qapp.processEvents()
        popup, view, spacers, rows_h = _popup_metrics(combo)
        assert spacers == []
        assert view.geometry().top() == 0
        assert view.height() == popup.height()
        assert rows_h + 2 * view.frameWidth() == view.height()
    finally:
        combo.hidePopup()
        combo.close()
