"""Application entry point: launch the main app."""

import os
import sys

# The repository root ships a Windows-only cv2/ package (cv2.pyd) used by the
# Windows build.  On macOS dev runs Python would resolve `import cv2` to that
# directory (no loadable extension) and shadow the pip opencv-python wheel.
# Move the repo root to the end of sys.path so site-packages wins for cv2 while
# `hushsnap` still resolves from the repo.  (Frozen macOS .app bundles collect
# the pip cv2 extension via HushSnap_mac.spec and skip this — Windows is
# untouched.)
if sys.platform == "darwin" and not getattr(sys, "frozen", False):
    _repo_root = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [
        p for p in sys.path
        if os.path.abspath(p or os.getcwd()) != _repo_root
    ]
    sys.path.append(_repo_root)

# OpenBLAS pre-allocates ~32 MB of virtual memory per thread. At the
# default MAX_THREADS=24 that is ~768 MB committed but mostly untouched.
# OCR workloads do array conversion only, not BLAS compute, so a single
# thread keeps virtual memory minimal with no performance impact.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

# Enable faulthandler at the absolute earliest point so a native crash
# (segfault / access violation) prints the Python stack trace instead of
# dying silently. setup_logging() later redirects it into the log file once
# the file path is known.
#
# In a PyInstaller --windowed (no-console) build sys.stderr is None, and
# faulthandler.enable() with no ``file`` argument then raises
# RuntimeError("sys.stderr is None") — i.e. this very crash-capture line
# would crash the packaged app at boot. Fall back to a temp crash file so
# very-early native crashes are still recorded; setup_logging() re-points
# faulthandler at the real log file shortly after. Never let this block boot.
import faulthandler

try:
    faulthandler.enable()
except RuntimeError:
    import tempfile
    _early_crash = open(
        os.path.join(tempfile.gettempdir(), "HushSnap_early_crash.log"),
        "a", encoding="utf-8",
    )
    faulthandler.enable(file=_early_crash)
except Exception:
    pass

import time
# Record the absolute earliest possible start time in the Python process.
BOOT_START_TIME = time.perf_counter()

from hushsnap.app import main


if __name__ == "__main__":
    main(boot_start_time=BOOT_START_TIME)
