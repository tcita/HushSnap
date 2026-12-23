from pathlib import Path

import pytest
from PyQt6 import QtCore, QtGui, QtWidgets

from hushsnap import ocr_controller

from hushsnap.ocr import OcrRecognition, OcrResponse


@pytest.fixture
def qapp():
    app = QtWidgets.QApplication.instance()
    if not app:
        app = QtWidgets.QApplication([])
    return app


@pytest.fixture
def sample_pixmap(qapp):
    pixmap = QtGui.QPixmap(32, 32)
    pixmap.fill(QtCore.Qt.GlobalColor.white)
    return pixmap


def _translate(key, **kwargs):
    table = {
        "ocr_popup_title": "OCR Text",
        "ocr_copy_btn": "Copy",
        "ocr_recapture_tooltip": "Capture and OCR",
        "ocr_failed_title": "Failed",
        "ocr_failed_body": "OCR failed",
        "ocr_empty_title": "Empty",
        "ocr_empty_body": "No text found",
        "ocr_empty_popup_hint": "No text recognized.",
        "ocr_toggle_title": "OCR",
        "ocr_enabled_body": "Enabled",
        "ocr_disabled_body": "Disabled",
        "ocr_copied": "✓ Copied!",
        "ocr_char_count": "{count} chars",
        "ocr_editable_hint": "Text is editable",
        "ocr_status_done": "Recognition complete",
        "ocr_status_paste_hint": "Ctrl+V to paste",
        "ocr_pin_btn": "Pin",
        "ocr_unpin_btn": "Unpin",
        "ocr_font_minus": "Decrease",
        "ocr_font_plus": "Increase",
        "close_btn": "Close",
        "ocr_edit_btn": "Edit",
        "ocr_update_btn": "Update",
        "ocr_cancel_btn": "Cancel",
        "back_to_image_btn": "Back to Image",
    }
    return table[key].format(**kwargs)


class FakeService:
    def __init__(self):
        self.requests = []
        self.callbacks = []

    def recognize_async(self, request, callback):
        self.requests.append(request)
        self.callbacks.append(callback)


class FakeSignal:
    def __init__(self):
        self._handlers = []

    def connect(self, handler):
        self._handlers.append(handler)

    def emit(self, *args):
        for handler in list(self._handlers):
            handler(*args)


class FakeTrayIcon:
    def __init__(self):
        self.messages = []

    def showMessage(self, title, body, icon, timeout):
        self.messages.append((title, body, icon, timeout))


def _build_controller(monkeypatch, qapp, tmp_path, service=None, load=False):
    popup = ocr_controller.OcrPopup(_translate)
    popup.show = lambda: None
    popup.raise_ = lambda: None
    popup.activateWindow = lambda: None

    controller = ocr_controller.OcrController(
        app=qapp,
        translate=_translate,
        config_path=tmp_path / "fake-config.json",
        user_data_dir=Path("data"),
        save_debug_image=True,
        popup=popup,
        service=service or FakeService(),
        load=load,
    )
    tray_icon = FakeTrayIcon()
    controller.tray_icon = tray_icon
    return controller, tray_icon



def test_ocr_finished_shows_popup_does_not_copy_to_clipboard(monkeypatch, qapp, tmp_path, sample_pixmap):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    controller._expecting_ocr_result = True
    controller._pending_target = controller.popup

    shown = {}

    def _show_text(text, pixmap=None, lines=None):
        shown["text"] = text
        shown["pixmap"] = pixmap

    controller.popup.show_text = _show_text
    qapp.clipboard().clear()

    controller.on_ocr_finished(
        OcrResponse(text="hello world", error="", pixmap=sample_pixmap, recognition=OcrRecognition())
    )

    # Clipboard must NOT be touched by the popup path — only the popup's own
    # copy button writes clipboard.  (Prefetch also no longer writes it.)
    assert qapp.clipboard().text() == ""
    assert shown["text"] == "hello world"
    assert shown["pixmap"] is sample_pixmap
    assert controller._pending_target is None  # consumed by on_ocr_finished


def test_on_ocr_finished_clears_expecting_result(monkeypatch, qapp, tmp_path, sample_pixmap):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    qapp.clipboard().clear()

    controller._expecting_ocr_result = True
    controller._pending_target = controller.popup
    controller.on_ocr_finished(
        OcrResponse(text="test", error="", pixmap=sample_pixmap, recognition=OcrRecognition())
    )

    assert controller._expecting_ocr_result is False


def test_on_ocr_finished_skips_when_no_target(monkeypatch, qapp, tmp_path, sample_pixmap):
    """If _pending_target is None (no start_request captured a popup),
    on_ocr_finished must be a no-op."""
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    qapp.clipboard().clear()

    controller._expecting_ocr_result = False
    controller._pending_target = None
    controller.on_ocr_finished(
        OcrResponse(text="should not appear", error="", pixmap=sample_pixmap, recognition=OcrRecognition())
    )

    assert qapp.clipboard().text() == ""


# ── Load vs. OCR collision tests ──────────────────────────────────────

def test_load_skipped_when_ocr_already_requested(monkeypatch, qapp, tmp_path):
    """If user already triggered OCR, skip load — the OCR path will
    initialize the engine on its own."""
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    controller._expecting_ocr_result = True

    load_calls = []
    monkeypatch.setattr(
        "hushsnap.ocr.engine.load_engine",
        lambda engine: load_calls.append(engine),
    )

    controller._background_load()

    assert load_calls == []
    assert controller._expecting_ocr_result is True


def test_load_runs_when_no_ocr_pending(monkeypatch, qapp, tmp_path):
    """Load should initialize the engine and emit load_finished
    when no OCR request is in progress."""
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    controller._expecting_ocr_result = False

    load_calls = []
    monkeypatch.setattr(
        "hushsnap.ocr.engine.load_engine",
        lambda engine: load_calls.append(engine),
    )

    # Replace threading.Thread so the load body runs synchronously
    class SyncThread:
        def __init__(self, target=None, daemon=False):
            self._target = target

        def start(self):
            self._target()

    monkeypatch.setattr("threading.Thread", SyncThread)

    load_received = []
    controller.bridge.load_finished.connect(
        lambda: load_received.append(True)
    )

    controller._background_load()

    # flush the event queue so the posted _LoadFinishedEvent is delivered
    qapp.processEvents()

    assert load_calls == [controller._current_engine]
    assert load_received == [True]


def test_start_request_does_not_show_loading(monkeypatch, qapp, tmp_path, sample_pixmap):
    """start_request should NOT call show_loading — loading is shown
    on the thumbnail, not on the popup."""
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)

    loading_called = []
    def _show_loading(pixmap=None):
        loading_called.append(pixmap)

    controller.popup.show_loading = _show_loading
    controller.start_request(sample_pixmap)

    assert len(loading_called) == 0, "start_request must not call show_loading"


def test_set_popup_anchor_detaches_pinned_popup(monkeypatch, qapp, tmp_path):
    """If the active popup is pinned and contains content/is visible, set_popup_anchor
    (triggered by clicking a thumbnail) should detach it and create a new active popup instance."""
    monkeypatch.setattr(ocr_controller.OcrPopup, "show", lambda self: None)
    monkeypatch.setattr(ocr_controller.OcrPopup, "raise_", lambda self: None)
    monkeypatch.setattr(ocr_controller.OcrPopup, "activateWindow", lambda self: None)

    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)

    # Simulate first popup is pinned and visible
    controller.popup.set_pinned(True)
    monkeypatch.setattr(controller.popup, "isVisible", lambda: True)
    controller.popup.text_edit.setPlainText("Old Result")

    original_popup = controller.popup

    # Trigger anchor setting (simulates thumbnail click)
    controller.set_popup_anchor(100, 100)

    # The active popup should be a new instance now
    assert controller.popup is not original_popup
    assert original_popup in controller._pinned_popups
    assert original_popup.get_plain_text() == "Old Result"
    assert controller.popup.get_plain_text() == ""


def test_concurrency_correct_popup_updated(monkeypatch, qapp, tmp_path, sample_pixmap):
    """When two requests are in flight, each result goes to the popup that
    was active when its start_request was called.

    _pending_target is a single slot — the most recent start_request
    overwrites it.  This is consistent with OcrService seq-overwrite:
    in practice only the newest request's callback fires; an older
    result that somehow survives seq-overwrite is safely dropped when
    _pending_target was already consumed by the newer request."""
    monkeypatch.setattr(ocr_controller.OcrPopup, "show", lambda self: None)
    monkeypatch.setattr(ocr_controller.OcrPopup, "raise_", lambda self: None)
    monkeypatch.setattr(ocr_controller.OcrPopup, "activateWindow", lambda self: None)
    service = FakeService()
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path, service=service)

    # Request 1 — captures the current (only) popup as target.
    controller.start_request(sample_pixmap)
    popup1 = controller.popup
    assert controller._pending_target is popup1
    assert len(service.callbacks) == 1
    callback1 = service.callbacks[0]

    # Pin popup1, then simulate a second thumbnail click: set_popup_anchor
    # detaches popup1 and creates popup2, then start_request captures popup2.
    popup1.set_pinned(True)
    monkeypatch.setattr(popup1, "isVisible", lambda: True)
    controller.set_popup_anchor(100, 100)
    popup2 = controller.popup
    assert popup2 is not popup1
    controller.start_request(sample_pixmap)
    assert controller._pending_target is popup2  # overwritten by request 2
    assert len(service.callbacks) == 2
    callback2 = service.callbacks[1]

    # Mock show_text for both
    results = {}
    popup1.show_text = lambda text, **kwargs: results.update({"p1": text})
    popup2.show_text = lambda text, **kwargs: results.update({"p2": text})

    # Deliver Result 2 (newest) — _pending_target is popup2
    callback2(OcrResponse(text="Result 2", error="", pixmap=sample_pixmap, recognition=OcrRecognition()))
    qapp.processEvents()
    assert results["p2"] == "Result 2"
    assert "p1" not in results
    assert controller._pending_target is None  # consumed

    # Deliver Result 1 (stale) — _pending_target is None → safely dropped
    callback1(OcrResponse(text="Result 1", error="", pixmap=sample_pixmap, recognition=OcrRecognition()))
    qapp.processEvents()
    assert "p1" not in results  # still not delivered — dropped correctly


# ── Auto-OCR cache / reuse tests ──────────────────────────────────────

def test_clear_auto_ocr_cache(monkeypatch, qapp, tmp_path):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)

    controller._auto_ocr_cache = OcrResponse(
        text="cached", error="", pixmap=None, recognition=OcrRecognition(),
    )
    controller._auto_ocr_in_flight = True
    controller._pending_popup_pixmap = "stale"

    controller._clear_auto_ocr_cache()

    assert controller._auto_ocr_cache is None
    assert controller._auto_ocr_in_flight is False
    assert controller._pending_popup_pixmap is None


def test_prefetch_ocr_sets_in_flight(monkeypatch, qapp, tmp_path, sample_pixmap):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    assert controller._auto_ocr_in_flight is False

    controller.prefetch_ocr(sample_pixmap)

    assert controller._auto_ocr_in_flight is True


def test_on_auto_ocr_done_caches_success(monkeypatch, qapp, tmp_path, sample_pixmap):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    controller._auto_ocr_in_flight = True

    response = OcrResponse(
        text="hello", error="", pixmap=sample_pixmap, recognition=OcrRecognition(),
    )
    controller._on_auto_ocr_done(response)

    assert controller._auto_ocr_in_flight is False
    assert controller._auto_ocr_cache is response


def test_prefetch_done_does_not_touch_clipboard(monkeypatch, qapp, tmp_path, sample_pixmap):
    """Prefetch OCR completing must NOT write the clipboard — the screenshot
    image remains the sole clipboard content.  This is the core contract of
    the auto-OCR → prefetch downgrade: recognise in the background, fill the
    cache, but never auto-displace the image.  Guards against an accidental
    revert to the old auto-OCR-to-clipboard behavior."""
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    controller._auto_ocr_in_flight = True
    qapp.clipboard().clear()

    response = OcrResponse(
        text="recognised text that must NOT reach the clipboard",
        error="", pixmap=sample_pixmap, recognition=OcrRecognition(),
    )
    controller._on_auto_ocr_done(response)

    # Cache filled (so a later thumbnail click can reuse it)...
    assert controller._auto_ocr_cache is response
    # ...but the clipboard was not touched.
    assert qapp.clipboard().text() == ""


def test_on_auto_ocr_done_does_not_cache_empty(monkeypatch, qapp, tmp_path):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    controller._auto_ocr_in_flight = True

    controller._on_auto_ocr_done(
        OcrResponse(text="", error="", pixmap=None, recognition=OcrRecognition()),
    )

    assert controller._auto_ocr_in_flight is False
    assert controller._auto_ocr_cache is None


def test_on_auto_ocr_done_does_not_cache_error(monkeypatch, qapp, tmp_path):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    controller._auto_ocr_in_flight = True

    controller._on_auto_ocr_done(
        OcrResponse(text="some text", error="OCR failed", pixmap=None, recognition=OcrRecognition()),
    )

    assert controller._auto_ocr_in_flight is False
    assert controller._auto_ocr_cache is None


def test_start_request_cache_hit_skips_recognize_async(monkeypatch, qapp, tmp_path, sample_pixmap):
    service = FakeService()
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path, service=service)
    monkeypatch.setattr(
        "hushsnap.ocr_controller.get_auto_ocr_after_capture", lambda: True,
    )

    controller._auto_ocr_cache = OcrResponse(
        text="cached result", error="", pixmap=sample_pixmap, recognition=OcrRecognition(),
    )

    controller.start_request(sample_pixmap)

    # Must NOT have called recognize_async — cache hit should short-circuit.
    assert len(service.requests) == 0
    # Cache consumed.
    assert controller._auto_ocr_cache is None


def test_start_request_in_flight_wait_stashes_pixmap(monkeypatch, qapp, tmp_path, sample_pixmap):
    service = FakeService()
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path, service=service)
    monkeypatch.setattr(
        "hushsnap.ocr_controller.get_auto_ocr_after_capture", lambda: True,
    )

    controller._auto_ocr_in_flight = True
    assert controller._pending_popup_pixmap is None

    controller.start_request(sample_pixmap)

    # Must NOT have called recognize_async.
    assert len(service.requests) == 0
    # Pixmap stashed so _on_auto_ocr_done can deliver.
    assert controller._pending_popup_pixmap is sample_pixmap


def test_start_request_normal_when_auto_ocr_disabled(monkeypatch, qapp, tmp_path, sample_pixmap):
    service = FakeService()
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path, service=service)
    monkeypatch.setattr(
        "hushsnap.ocr_controller.get_auto_ocr_after_capture", lambda: False,
    )

    controller.start_request(sample_pixmap)

    assert len(service.requests) == 1


def test_start_request_normal_when_cache_empty_and_not_in_flight(monkeypatch, qapp, tmp_path, sample_pixmap):
    service = FakeService()
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path, service=service)
    monkeypatch.setattr(
        "hushsnap.ocr_controller.get_auto_ocr_after_capture", lambda: True,
    )
    # No cache, not in flight → should fall through to normal OCR.
    assert controller._auto_ocr_cache is None
    assert controller._auto_ocr_in_flight is False

    controller.start_request(sample_pixmap)

    assert len(service.requests) == 1


def test_on_auto_ocr_done_delivers_to_pending_popup(monkeypatch, qapp, tmp_path, sample_pixmap):
    """When a start_request waited for in-flight auto-OCR, _on_auto_ocr_done
    must redirect the result to the popup via the cache-hit path in
    start_request."""
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    monkeypatch.setattr(
        "hushsnap.ocr_controller.get_auto_ocr_after_capture", lambda: True,
    )

    controller._auto_ocr_in_flight = True
    controller._pending_popup_pixmap = sample_pixmap

    response = OcrResponse(
        text="auto result", error="", pixmap=sample_pixmap, recognition=OcrRecognition(),
    )

    # Capture what start_request does by watching the bridge.
    events_received = []
    controller.bridge.ocr_result.connect(lambda resp: events_received.append(resp))

    controller._on_auto_ocr_done(response)

    # In-flight flag cleared.
    assert controller._auto_ocr_in_flight is False
    # Cache was set then consumed by inner start_request (cache-hit clears it).
    assert controller._auto_ocr_cache is None
    # Pending pixmap consumed.
    assert controller._pending_popup_pixmap is None

    # start_request was called, hit the cache, and posted an OcrResultEvent.
    qapp.processEvents()
    assert len(events_received) == 1
    assert events_received[0] is response


def test_start_request_cache_hit_has_priority_over_in_flight(monkeypatch, qapp, tmp_path, sample_pixmap):
    """Cache hit is checked before in-flight — if both were somehow true,
    cache wins."""
    service = FakeService()
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path, service=service)
    monkeypatch.setattr(
        "hushsnap.ocr_controller.get_auto_ocr_after_capture", lambda: True,
    )

    cached = OcrResponse(
        text="cached", error="", pixmap=sample_pixmap, recognition=OcrRecognition(),
    )
    controller._auto_ocr_cache = cached
    controller._auto_ocr_in_flight = True  # stale — cache was set by prior auto-OCR
    controller._pending_popup_pixmap = None

    controller.start_request(sample_pixmap)

    # Cache hit path: recognize_async NOT called, cache consumed.
    assert len(service.requests) == 0
    assert controller._auto_ocr_cache is None


def test_pending_popup_overwritten_by_second_click(monkeypatch, qapp, tmp_path, sample_pixmap):
    """A second thumbnail click while waiting for auto-OCR overwrites the
    stashed pixmap — only the last clicker gets the result."""
    service = FakeService()
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path, service=service)
    monkeypatch.setattr(
        "hushsnap.ocr_controller.get_auto_ocr_after_capture", lambda: True,
    )
    controller._auto_ocr_in_flight = True

    pixmap2 = QtGui.QPixmap(64, 64)
    pixmap2.fill(QtCore.Qt.GlobalColor.black)

    controller.start_request(sample_pixmap)
    assert controller._pending_popup_pixmap is sample_pixmap

    controller.start_request(pixmap2)
    # Overwritten.
    assert controller._pending_popup_pixmap is pixmap2
    assert len(service.requests) == 0


def test_controller_shutdown_stops_background_load(monkeypatch, qapp, tmp_path):
    """shutdown() must set the flag, join the load thread, and be idempotent."""
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    controller._expecting_ocr_result = False

    load_calls = []
    monkeypatch.setattr(
        "hushsnap.ocr.engine.load_engine",
        lambda engine: load_calls.append(engine),
    )

    controller._background_load()
    assert controller._load_thread is not None

    controller.shutdown()
    assert controller._shutting_down is True
    # No crash / no second join when called again.
    controller.shutdown()


def test_controller_shutdown_joins_load_thread(monkeypatch, qapp, tmp_path):
    """shutdown() joins a running load thread before returning."""
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    controller._expecting_ocr_result = False

    import threading
    import time

    entered = threading.Event()
    release = threading.Event()

    def _slow_load(engine):
        entered.set()
        release.wait(timeout=2)
        load_calls.append(engine)

    load_calls = []
    monkeypatch.setattr(
        "hushsnap.ocr.engine.load_engine",
        lambda engine: _slow_load(engine),
    )

    controller._background_load()
    assert entered.wait(timeout=2), "load thread never started"

    # shutdown() must join the blocked load thread (with timeout) and return
    controller.shutdown(timeout=1)
    assert controller._shutting_down is True

    release.set()
    time.sleep(0.1)


class _VisiblePopup:
    def __init__(self, visible=True, apply_raises=False, visible_raises=False):
        self._visible = visible
        self._apply_raises = apply_raises
        self._visible_raises = visible_raises
        self.font_calls = 0

    def isVisible(self):
        if self._visible_raises:
            raise RuntimeError("C++ object already deleted")
        return self._visible

    def apply_font_size(self):
        if self._apply_raises:
            raise RuntimeError("C++ object already deleted")
        self.font_calls += 1


def test_controller_load_true_schedules_background_load(monkeypatch, qapp, tmp_path):
    scheduled = []
    monkeypatch.setattr(
        ocr_controller.OcrController,
        "_background_load",
        lambda self: scheduled.append(self),
    )
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path, load=True)
    qapp.processEvents()
    assert scheduled == [controller]


def test_remove_pinned_popup_noops_when_absent(monkeypatch, qapp, tmp_path):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    pinned = object()
    controller._pinned_popups = [pinned]
    controller._remove_pinned_popup(pinned)
    assert controller._pinned_popups == []
    controller._remove_pinned_popup(pinned)  # absent: no error
    assert controller._pinned_popups == []


def test_clean_pinned_popups_drops_deleted_widgets(monkeypatch, qapp, tmp_path):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    alive = _VisiblePopup(visible=True)
    hidden = _VisiblePopup(visible=False)
    deleted = _VisiblePopup(visible_raises=True)
    controller._pinned_popups = [deleted, alive, hidden]

    controller._clean_pinned_popups()

    assert controller._pinned_popups == [alive, hidden]


def test_apply_font_sizes_updates_popup_and_pinned(monkeypatch, qapp, tmp_path):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    called = []
    monkeypatch.setattr(controller.popup, "apply_font_size", lambda: called.append("active"))
    ok_pinned = _VisiblePopup(visible=True)
    deleted = _VisiblePopup(visible=True, apply_raises=True)
    controller._pinned_popups = [ok_pinned, deleted]

    controller.apply_font_sizes()

    assert called == ["active"]
    assert ok_pinned.font_calls == 1
    # A pinned widget whose apply_font_size raises stays in the list but
    # must not abort updating the others.
    assert controller._pinned_popups == [ok_pinned, deleted]


def test_has_visible_popups_checks_active_and_pinned(monkeypatch, qapp, tmp_path):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)

    monkeypatch.setattr(controller.popup, "isVisible", lambda: False)
    assert controller.has_visible_popups() is False

    monkeypatch.setattr(controller.popup, "isVisible", lambda: True)
    assert controller.has_visible_popups() is True

    monkeypatch.setattr(controller.popup, "isVisible", lambda: False)
    controller._pinned_popups = [_VisiblePopup(visible=False)]
    assert controller.has_visible_popups() is False

    controller._pinned_popups = [_VisiblePopup(visible=True)]
    assert controller.has_visible_popups() is True

    controller._pinned_popups = [_VisiblePopup(visible_raises=True)]
    assert controller.has_visible_popups() is False

    # Simulate a pinned widget disappearing between cleanup and the loop.
    monkeypatch.setattr(controller, "_clean_pinned_popups", lambda: None)
    controller._pinned_popups = [_VisiblePopup(visible_raises=True)]
    assert controller.has_visible_popups() is False


def test_on_ocr_finished_drops_stale_retired_target(monkeypatch, qapp, tmp_path, sample_pixmap):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    controller._expecting_ocr_result = False
    controller._pending_target = object()

    controller.on_ocr_finished(
        OcrResponse(text="stale", error="", pixmap=sample_pixmap, recognition=OcrRecognition())
    )

    assert controller._pending_target is None


def test_on_ocr_finished_drops_result_when_target_deleted(monkeypatch, qapp, tmp_path, sample_pixmap):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    controller._expecting_ocr_result = True
    controller._pending_target = _VisiblePopup(visible_raises=True)

    controller.on_ocr_finished(
        OcrResponse(text="late", error="", pixmap=sample_pixmap, recognition=OcrRecognition())
    )

    assert controller._pending_target is None


def test_on_ocr_finished_shows_error_and_empty_hints(monkeypatch, qapp, tmp_path, sample_pixmap):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    shown = []

    def _show_text(text, pixmap=None, lines=None):
        shown.append(text)

    monkeypatch.setattr(controller.popup, "show_text", _show_text)

    controller._expecting_ocr_result = True
    controller._pending_target = controller.popup
    controller.on_ocr_finished(
        OcrResponse(text="", error="boom", pixmap=sample_pixmap, recognition=OcrRecognition())
    )
    assert shown[-1] == "Failed\nOCR failed"

    controller._expecting_ocr_result = True
    controller._pending_target = controller.popup
    controller.on_ocr_finished(
        OcrResponse(text="", error="", pixmap=sample_pixmap, recognition=OcrRecognition())
    )
    assert shown[-1] == "No text recognized."


def test_background_load_failure_still_emits_load_finished(monkeypatch, qapp, tmp_path):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)
    controller._expecting_ocr_result = False

    def _failing_load(engine):
        raise RuntimeError("model load failed")

    monkeypatch.setattr("hushsnap.ocr.engine.load_engine", _failing_load)

    class SyncThread:
        def __init__(self, target=None, daemon=False):
            self._target = target

        def start(self):
            self._target()

    monkeypatch.setattr("threading.Thread", SyncThread)
    received = []
    controller.bridge.load_finished.connect(lambda: received.append(True))

    controller._background_load()
    qapp.processEvents()

    assert received == [True]


def test_shutdown_handles_join_and_service_errors(monkeypatch, qapp, tmp_path):
    controller, _ = _build_controller(monkeypatch, qapp, tmp_path)

    class _NotStartedThread:
        def join(self, timeout=None):
            raise RuntimeError("cannot join current thread")

    controller._load_thread = _NotStartedThread()

    def _failing_shutdown(timeout=3.0):
        raise RuntimeError("service shutdown failed")

    monkeypatch.setattr(controller.service, "shutdown", _failing_shutdown, raising=False)
    controller.shutdown()
    assert controller._shutting_down is True


