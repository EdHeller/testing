#!/bin/bash
# Replaces lib/wasm32-wasip1/libcanvas.imports inside a sysroot tar (or .tar.xz) with the one in the repo.
# Usage: build/update_canvas_imports.sh <sysroot.tar|sysroot.tar.xz>
set -euo pipefail
T=$(realpath "$1"); REPO=$(cd "$(dirname "$0")/.." && pwd); W=$(mktemp -d)
case "$T" in *.xz) xz -dc "$T" > "$W/s.tar";; *) cp "$T" "$W/s.tar";; esac
tar --delete -f "$W/s.tar" lib/wasm32-wasip1/libcanvas.imports
mkdir -p "$W/r/lib/wasm32-wasip1"; cp "$REPO/lib/wasm32-wasip1/libcanvas.imports" "$W/r/lib/wasm32-wasip1/"
tar -C "$W/r" -rf "$W/s.tar" lib/wasm32-wasip1/libcanvas.imports
case "$T" in *.xz) xz -9e -T0 --check=crc32 -c "$W/s.tar" > "$T";; *) cp "$W/s.tar" "$T";; esac
rm -rf "$W"
