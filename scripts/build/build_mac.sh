#!/bin/bash
# Build the macOS HushSnap.app bundle (personal-use, non-App-Store build).
#
# Requires the project .venv with requirements.txt installed on macOS/arm64.
# Output: dist/HushSnap.app (ad-hoc signed onedir bundle, LSUIElement).
set -euo pipefail
cd "$(dirname "$0")/../.."

PYINSTALLER="${PYINSTALLER:-.venv/bin/pyinstaller}"
if [ ! -x "$PYINSTALLER" ]; then
    echo "error: $PYINSTALLER not found; create .venv and install requirements.txt" >&2
    exit 1
fi

"$PYINSTALLER" --noconfirm --clean HushSnap_mac.spec
# Re-sign ad-hoc with a stable designated requirement keyed on the bundle id.
# PyInstaller's default ad-hoc signature derives its requirement from a
# per-build cdhash, so macOS TCC (Screen Recording) treats every rebuild as a
# different app and drops the existing grant.  A stable requirement keeps the
# Screen Recording permission across rebuilds (local/personal builds only).
codesign --force --deep --sign - \
    --identifier com.tcita.hushsnap \
    --requirements '=designated => identifier "com.tcita.hushsnap"' \
    dist/HushSnap.app
codesign --verify --deep --strict dist/HushSnap.app
echo "Built dist/HushSnap.app"
echo "Install by copying it to /Applications:  cp -R dist/HushSnap.app /Applications/"
