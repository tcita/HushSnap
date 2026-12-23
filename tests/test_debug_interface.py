"""Tests for DebugInterface.simulate_manual_ocr."""

import pytest
from PyQt6 import QtCore, QtGui, QtWidgets

from hushsnap.system.debug_interface import DebugInterface


@pytest.fixture
def qapp():
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app


class _FakeController:
    def __init__(self):
        self.pixmaps = []

    def start_request(self, pixmap):
        self.pixmaps.append(pixmap)


def test_simulate_manual_ocr_dispatches_pixmap(qapp, tmp_path):
    image_path = tmp_path / "sample.png"
    img = QtGui.QImage(8, 8, QtGui.QImage.Format.Format_ARGB32)
    img.fill(QtCore.Qt.GlobalColor.white)
    assert img.save(str(image_path), "PNG")

    controller = _FakeController()
    DebugInterface.simulate_manual_ocr(controller, str(image_path))

    assert len(controller.pixmaps) == 1
    assert not controller.pixmaps[0].isNull()
    assert controller.pixmaps[0].width() == 8
    assert controller.pixmaps[0].height() == 8


def test_simulate_manual_ocr_missing_file_raises(qapp, tmp_path):
    controller = _FakeController()
    with pytest.raises(FileNotFoundError):
        DebugInterface.simulate_manual_ocr(controller, str(tmp_path / "missing.png"))
    assert controller.pixmaps == []
