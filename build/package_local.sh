#!/bin/bash
# Builds the stand-alone wasmcc packages: one per operating system, each with its own Node binary, so nothing has to be installed.
#   build/package_local.sh <site folder (with clang.xz (clang and lld in one program), sysroot*.tar.xz, memfs, shared.js)> <output dir> [node version, default latest v24]
# Downloads Node from nodejs.org (checked against its SHASUMS256.txt). Windows packages are .zip, the others .tar.gz.
set -euo pipefail
SITE=$(realpath "$1"); OUT=$(realpath -m "$2"); mkdir -p "$OUT"
BASE=https://nodejs.org/dist/latest-v24.x
[ -n "${3:-}" ] && BASE=https://nodejs.org/dist/v$3
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
curl -sSf "$BASE/SHASUMS256.txt" -o "$WORK/SUMS"
VER=$(grep -o 'node-v[0-9.]*-linux-x64.tar.xz' "$WORK/SUMS" | head -1 | sed 's/node-v\(.*\)-linux-x64.tar.xz/\1/')
echo "Node $VER"
for plat in win-x64 win-arm64 darwin-arm64 darwin-x64 linux-x64 linux-arm64; do
  case $plat in win-*) ext=zip;; linux-*) ext=tar.xz;; *) ext=tar.gz;; esac
  file=node-v$VER-$plat.$ext
  curl -sSf "$BASE/$file" -o "$WORK/$file"
  (cd "$WORK" && grep " $file\$" SUMS | sha256sum -c - >/dev/null) || { echo "checksum of $file does not match"; exit 1; }
  name=wasmcc-$plat; D=$WORK/$name; rm -rf "$D"; mkdir -p "$D/site/local" "$D/bin"
  # the compiler: the site's toolchain files and the node side of it
  for f in clang.xz sysroot.tar.xz sysroot-wasi-eh.tar.xz memfs shared.js xz-decompress.min.js LICENSE LICENSE.llvm; do cp "$SITE/$f" "$D/site/"; done
  cp "$SITE"/local/{wasmcc.js,toolchain.js,wasi_host.js,xzcat.js,README.md} "$D/site/local/"
  case $plat in
    win-*) unzip -q -j "$WORK/$file" "node-v$VER-$plat/node.exe" -d "$D/bin"
           printf '@echo off\r\n"%%~dp0bin\\node.exe" --no-warnings "%%~dp0site\\local\\wasmcc.js" %%*\r\n' > "$D/wasmcc.cmd" ;;
    *)     tar -xf "$WORK/$file" -C "$D/bin" --strip-components=2 "node-v$VER-$plat/bin/node"
           printf '#!/bin/sh\nd=$(cd "$(dirname "$0")" && pwd)\nexec "$d/bin/node" --no-warnings "$d/site/local/wasmcc.js" "$@"\n' > "$D/wasmcc"; chmod +x "$D/wasmcc" "$D/bin/node" ;;
  esac
  cat > "$D/README.txt" <<EOT
wasmcc: compile and run C and C++ as WebAssembly (WASI) on this machine. Nothing to install.

  ${plat%%-*}: $( case $plat in win-*) echo 'wasmcc.cmd hello.cpp --run';; *) echo './wasmcc hello.cpp --run';; esac )

Put this folder anywhere (add it to your PATH to call wasmcc from every folder). Options and details: site/local/README.md
Node.js $VER (https://nodejs.org, MIT license) is in bin/. The first run unpacks the compiler (a few seconds).
EOT
  rm "$WORK/$file"
  case $plat in
    win-*) (cd "$WORK" && rm -f "$OUT/$name.zip" && zip -qr -6 "$OUT/$name.zip" "$name") ;;
    *)     tar -C "$WORK" -czf "$OUT/$name.tar.gz" "$name" ;;
  esac
  rm -rf "$D"; ls -l "$OUT"/$name.* | awk '{print $5, $9}'
done
