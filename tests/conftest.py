"""Pytest bootstrap shared by the whole suite.

On macOS hosts the repository-root ``cv2/`` directory (the Windows
``cv2.pyd`` loader package) would shadow the pip-installed OpenCV wheel.
Move the repo root to the end of ``sys.path`` so site-packages resolves
``cv2`` while ``hushsnap`` still imports from the repo.
"""

import os
import sys

if sys.platform == "darwin":
    _repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path[:] = [
        p for p in sys.path
        if os.path.abspath(p or os.getcwd()) != _repo_root
    ]
    if _repo_root not in sys.path:
        sys.path.append(_repo_root)
