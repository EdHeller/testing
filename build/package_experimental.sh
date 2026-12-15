#!/bin/bash
# The experimental site bundle: the normal bundle (git archive of HEAD, which leaves out experimental/ because
# .gitattributes marks it export-ignore) plus the committed experimental/ folder: the extra targets' script, their
# WebAssembly tools and sysroots (old Mac OS X i386 and PowerPC through the classic ld, and Linux OpenRISC).
# The page loads experimental/targets_experimental.js only when it is there, so a normal bundle has no trace of them.
#
# Usage: build/package_experimental.sh <output.zip> [revision]
set -euo pipefail
OUT=$(realpath -m "$1"); REV=${2:-HEAD}
REPO=$(cd "$(dirname "$0")/.." && pwd)
STAGE=$(mktemp -d); trap 'rm -rf "$STAGE"' EXIT
cd "$REPO"
git archive --format=tar --prefix=wasm-clang/ "$REV" | tar -x -C "$STAGE"
# experimental/ as committed at that revision (export-ignore applies only to git archive)
git ls-tree -r --name-only "$REV" experimental/ | while read -r f; do
  mkdir -p "$STAGE/wasm-clang/$(dirname "$f")"; git show "$REV:$f" > "$STAGE/wasm-clang/$f"
done
rm -f "$OUT"; (cd "$STAGE" && zip -q -r -X "$OUT" wasm-clang)
ls -la "$OUT"
