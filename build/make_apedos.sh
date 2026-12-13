#!/bin/bash
# Builds APEDOS.EXE (build/dos/apedos.c, DJGPP, with CWSDSTUB.EXE in front) for the dos-i386 sysroot.
# Usage: build/make_apedos.sh <unpacked djgpp tree> <CWSDSTUB.EXE> <output folder>
set -euo pipefail
DJ=$(realpath "$1"); STUB=$(realpath "$2"); OUT=$(realpath -m "$3"); mkdir -p "$OUT"
HERE=$(cd "$(dirname "$0")" && pwd); T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
cp "$HERE/dos/apedos.c" "$HERE/dos/Makefile" "$STUB" "$T/"
(cd "$T" && PATH="$DJ/bin:$PATH" make APP=apedos CWSDSTUB="$(basename "$STUB")" SRC=apedos.c CFLAGS="-Os -s -Wall" >/dev/null && cp apedos.exe "$OUT/APEDOS.EXE")
ls -la "$OUT/APEDOS.EXE"
