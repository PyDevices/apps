#!/usr/bin/env bash
# Copy what the desktop app runs from to a Windows folder (python.exe can't
# run from WSL's filesystem). From WSL:
#   tools/win_stage.sh [/mnt/c/temp/ostinato-desktop]
# Needs vendor/lib (scripts/fetch_midi.py): midiports, with its Windows port,
# and adafruit_midi.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
DEST=${1:-/mnt/c/temp/ostinato-desktop}
[ -f "$ROOT/vendor/lib/midiports/windows.py" ] || { echo "run scripts/fetch_midi.py first" >&2; exit 1; }
mkdir -p "$DEST"
for d in app desktop ostinato assets songs; do
  rsync -a --delete --exclude __pycache__ "$ROOT/$d/" "$DEST/$d/"
done
mkdir -p "$DEST/vendor"
rsync -a --delete --exclude __pycache__ "$ROOT/vendor/lib/" "$DEST/vendor/lib/"
# songmodel, which Ostinato shares with Backline, lives in the apps repo's lib/; iconkit,
# its icons, in the omnipython repo (tools/iconkit_lib.py says where it is).
mkdir -p "$DEST/lib"
rsync -a --delete --exclude __pycache__ "$ROOT/../../lib/songmodel/" "$DEST/lib/songmodel/"
ICONKIT_LIB=$(python3 "$ROOT/tools/iconkit_lib.py") || exit 1
rsync -a --delete --exclude __pycache__ "$ICONKIT_LIB/iconkit/" "$DEST/lib/iconkit/"
echo "staged in $DEST"
