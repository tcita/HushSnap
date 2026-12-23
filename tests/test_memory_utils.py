
import sys
import threading
import pytest
from hushsnap.system.memory_utils import get_working_set_mb, fmt_memory, get_memory_stats

@pytest.mark.skipif(sys.platform != "win32", reason="Win32 memory APIs only available on Windows")
def test_get_working_set_mb():
    ws = get_working_set_mb()
    assert isinstance(ws, float)
    assert ws > 0

@pytest.mark.skipif(sys.platform != "win32", reason="Win32 memory APIs only available on Windows")
def test_get_memory_stats():
    stats = get_memory_stats()
    assert "working_set_mb" in stats
    assert "peak_working_set_mb" in stats
    assert stats["working_set_mb"] > 0
    assert stats["peak_working_set_mb"] >= stats["working_set_mb"]

@pytest.mark.skipif(sys.platform != "win32", reason="Win32 memory APIs only available on Windows")
def test_fmt_memory():
    fmt = fmt_memory()
    assert fmt.startswith("WS=")
    assert "MB" in fmt

@pytest.mark.skipif(sys.platform != "win32", reason="Win32 memory APIs only available on Windows")
def test_initialization_thread_safety():
    """Stress test the thread-safe initialization of memory_utils."""
    results = []
    
    def worker():
        try:
            results.append(get_working_set_mb())
        except Exception as e:
            results.append(e)

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    for r in results:
        assert isinstance(r, float)
        assert r > 0

@pytest.mark.skipif(sys.platform != "win32", reason="Win32 memory API fallback path")
def test_unavailable_memory_api_fallback(monkeypatch):
    """Win32 init can fail on Windows too (psapi / ctypes failure).

    The queries must degrade gracefully instead of raising.
    """
    import hushsnap.system.memory_utils as mu
    monkeypatch.setattr(mu, "_init", lambda: None)

    assert mu.get_working_set_mb() == -1.0
    assert mu.fmt_memory() == "WS=unavailable"
    stats = mu.get_memory_stats()
    assert stats["working_set_mb"] == -1.0
    assert mu.get_page_fault_count() == -1
    assert mu.get_handle_count() == -1


def test_init_returns_none_off_windows(monkeypatch):
    import hushsnap.system.memory_utils as mu
    monkeypatch.setattr(mu, "_HANDLE", None)
    monkeypatch.setattr(mu.sys, "platform", "darwin")
    assert mu._init() is None


def test_init_binding_failure_returns_none(monkeypatch):
    import hushsnap.system.memory_utils as mu

    class _BrokenWindll:
        @property
        def kernel32(self):
            raise OSError("kernel32 unavailable")

    monkeypatch.setattr(mu, "_HANDLE", None)
    monkeypatch.setattr(mu, "_GET_PROCESS_MEMORY_INFO", None)
    monkeypatch.setattr(mu.sys, "platform", "win32")
    monkeypatch.setattr(mu.ctypes, "windll", _BrokenWindll(), raising=False)
    assert mu._init() is None


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 memory API fallback")
def test_get_working_set_mb_query_failure_returns_minus_one(monkeypatch):
    import hushsnap.system.memory_utils as mu
    monkeypatch.setattr(mu, "_HANDLE", 1)
    monkeypatch.setattr(mu, "_GET_PROCESS_MEMORY_INFO", lambda *args: 0)
    assert mu.get_working_set_mb() == -1.0


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 memory API fallback")
def test_get_working_set_mb_exception_returns_minus_one(monkeypatch):
    import hushsnap.system.memory_utils as mu

    def _boom(*args):
        raise OSError("psapi failed")

    monkeypatch.setattr(mu, "_HANDLE", 1)
    monkeypatch.setattr(mu, "_GET_PROCESS_MEMORY_INFO", _boom)
    assert mu.get_working_set_mb() == -1.0


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 memory API fallback")
def test_get_memory_stats_failure_returns_sentinels(monkeypatch):
    import hushsnap.system.memory_utils as mu

    def _boom(*args):
        raise OSError("psapi failed")

    monkeypatch.setattr(mu, "_HANDLE", 1)
    monkeypatch.setattr(mu, "_GET_PROCESS_MEMORY_INFO", lambda *args: 0)
    stats = mu.get_memory_stats()
    assert stats == {
        "working_set_mb": -1.0,
        "peak_working_set_mb": -1.0,
        "pagefile_mb": -1.0,
        "peak_pagefile_mb": -1.0,
    }

    monkeypatch.setattr(mu, "_GET_PROCESS_MEMORY_INFO", _boom)
    stats = mu.get_memory_stats()
    assert stats["working_set_mb"] == -1.0
    assert stats["peak_pagefile_mb"] == -1.0


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 memory API fallback")
def test_get_page_fault_count_success(monkeypatch):
    import ctypes
    import hushsnap.system.memory_utils as mu

    def _fake_query(handle, ptr, cb):
        counters = ctypes.cast(ptr, ctypes.POINTER(mu._PROCESS_MEMORY_COUNTERS)).contents
        counters.PageFaultCount = 4321
        return 1

    monkeypatch.setattr(mu, "_HANDLE", 1)
    monkeypatch.setattr(mu, "_GET_PROCESS_MEMORY_INFO", _fake_query)
    assert mu.get_page_fault_count() == 4321


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 memory API fallback")
def test_get_page_fault_count_failure_returns_minus_one(monkeypatch):
    import hushsnap.system.memory_utils as mu

    def _boom(*args):
        raise OSError("psapi failed")

    monkeypatch.setattr(mu, "_HANDLE", 1)
    monkeypatch.setattr(mu, "_GET_PROCESS_MEMORY_INFO", lambda *args: 0)
    assert mu.get_page_fault_count() == -1

    monkeypatch.setattr(mu, "_GET_PROCESS_MEMORY_INFO", _boom)
    assert mu.get_page_fault_count() == -1


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 memory API fallback")
def test_get_handle_count_success_and_failure(monkeypatch):
    import ctypes
    import hushsnap.system.memory_utils as mu

    def _fake_handle_count(handle, ptr):
        ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint32)).contents.value = 77
        return 1

    monkeypatch.setattr(mu, "_HANDLE", 1)
    monkeypatch.setattr(mu, "_HANDLE_COUNT_FN", _fake_handle_count)
    assert mu.get_handle_count() == 77

    def _boom(*args):
        raise OSError("GetProcessHandleCount failed")

    monkeypatch.setattr(mu, "_HANDLE_COUNT_FN", _boom)
    assert mu.get_handle_count() == -1


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 memory APIs only available on Windows")
def test_get_handle_count_windows(monkeypatch):
    import hushsnap.system.memory_utils as mu
    monkeypatch.setattr(mu, "_HANDLE_COUNT_FN", None)
    assert mu.get_handle_count() > 0


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS psutil memory metrics")
def test_mac_metrics_use_psutil_and_return_expected_units(monkeypatch):
    import types
    import hushsnap.system.memory_utils as mu

    rss_bytes = 256 * 1024 * 1024
    fake_proc = types.SimpleNamespace(
        memory_info=lambda: types.SimpleNamespace(rss=rss_bytes, pfaults=4321),
        num_fds=lambda: 77,
    )

    monkeypatch.setattr(mu, "_mac_process", lambda: fake_proc)
    monkeypatch.setattr(mu, "_MAC_PEAK_RSS_MB", 0.0)

    assert mu.get_working_set_mb() == 256.0
    assert mu.get_page_fault_count() == 4321
    assert mu.get_handle_count() == 77
    assert mu.get_memory_stats() == {
        "working_set_mb": 256.0,
        "peak_working_set_mb": 256.0,
        "pagefile_mb": -1.0,
        "peak_pagefile_mb": -1.0,
    }


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS psutil memory metrics")
def test_mac_metrics_degrade_gracefully_on_failure(monkeypatch):
    import hushsnap.system.memory_utils as mu

    def _boom():
        raise OSError("psutil failed")

    monkeypatch.setattr(mu, "_mac_process", _boom)

    assert mu.get_working_set_mb() == -1.0
    assert mu.get_page_fault_count() == -1
    assert mu.get_handle_count() == -1
    assert mu.get_memory_stats() == {
        "working_set_mb": -1.0,
        "peak_working_set_mb": -1.0,
        "pagefile_mb": -1.0,
        "peak_pagefile_mb": -1.0,
    }
