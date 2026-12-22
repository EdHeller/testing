#!/bin/bash
# The playground as one Cosmopolitan program: redbean (Cosmopolitan's one-file web server, which serves the files of its own
# zip) with the site inside. It runs on Windows, Linux, macOS and the BSDs (x86-64 and ARM64), listens on 127.0.0.1:8766 and
# opens the browser; clang, lld and the other tools run in the browser as WebAssembly (WASI), as on the website.
#
# Usage: build/package_redbean.sh <redbean.com> <site folder (git archive, unpacked)> <output .com>
#   redbean.com: https://cosmo.zip/pub/cosmos/bin/redbean
set -euo pipefail
RB=$(realpath "$1"); SITE=$(realpath "$2"); OUT=$(realpath -m "$3"); HERE=$(cd "$(dirname "$0")" && pwd)
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
cp "$RB" "$OUT"; chmod +x "$OUT"
zip -q -d "$OUT" .init.lua favicon.ico help.txt redbean.png || true   # redbean's own page files
mkdir "$W/s"; cp "$HERE/redbean/init.lua" "$W/s/.init.lua"; (cd "$W/s" && zip -q -9 "$OUT" .init.lua)
cd "$SITE"
# Only what the page uses: not the build scripts, docs, tests, native app sources, the embedding kit, the Node command-line compiler (local/)
# or the in-memory file system's sources (about 4 MB together).
find . -type f ! -path './tests/*' ! -path './.git*' ! -path './build/*' ! -path './docs/*' ! -path './native/*' ! -path './embed/*' \
     ! -path './local/*' ! -path './memfs_src/*' ! -path './examples/*' | sed 's|^\./||' | sort > "$W/all"
grep -E '\.(xz|gz|png|zip|woff2)$' "$W/all" | zip -q -0 "$OUT" -@     # compressed already: stored
grep -vE '\.(xz|gz|png|zip|woff2)$' "$W/all" | zip -q -9 "$OUT" -@
ls -la "$OUT"
