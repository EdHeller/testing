#!/usr/bin/env python3
"""The Wasmtime app for every system in one zip: the site folder once, and each system's program next to it.
usage: package_native_combined.py <windows package.zip> <linux package.zip> <macos package.zip> <site folder> <output.zip>
The packages are the per-system ones (wasm-clang-wasmtime-*.zip, see repackage_native.py); only their programs are taken.
Windows: WasmClangPlayground.exe (+ WebView2Loader.dll); Linux: WasmClangPlayground-linux; macOS: WasmClangPlayground-mac.command,
which starts bin/macos-arm64 or bin/macos-x86_64 (a .command file, not a .app: macOS runs a downloaded .app from a copy elsewhere,
away from the site folder)."""
import zipfile, os, sys
if len(sys.argv) != 6: sys.exit(__doc__)
W, L, M, site, out = sys.argv[1:6]
T='WasmClangPlayground/'
def add(z, name, data, mode=0o644, compress=True):
    i = zipfile.ZipInfo(T + name, (2026, 12, 16, 0, 0, 0)); i.create_system = 3
    i.external_attr = (0o100000 | mode) << 16
    i.compress_type = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
    z.writestr(i, data)
readme = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../native/README-package-combined.txt')).read().replace('\n', '\r\n')
with zipfile.ZipFile(out, 'w', compresslevel=6) as z:
    with zipfile.ZipFile(W) as w:
        add(z, 'WasmClangPlayground.exe', w.read(T + 'WasmClangPlayground.exe'))
        add(z, 'WebView2Loader.dll', w.read(T + 'WebView2Loader.dll'))
    with zipfile.ZipFile(L) as l: add(z, 'WasmClangPlayground-linux', l.read(T + 'WasmClangPlayground'), 0o755)
    with zipfile.ZipFile(M) as m:
        for arch in ('macos-arm64', 'macos-x86_64'): add(z, f'bin/{arch}', m.read(T + f'bin/{arch}'), 0o755)
    add(z, 'WasmClangPlayground-mac.command', '#!/bin/sh\n# macOS: double-click in Finder (or run in Terminal). Starts the playground with the site folder next to this file.\n'
        'd=$(cd "$(dirname "$0")" && pwd)\ncase "$(uname -m)" in arm64|aarch64) b=macos-arm64;; *) b=macos-x86_64;; esac\nexec "$d/bin/$b" --site "$d/site" "$@"\n', 0o755)
    add(z, 'README.txt', readme)
    n = 0
    for root, dirs, files in os.walk(site):
        # the site's own top-level folders that the page does not use (build scripts, docs, native app sources, the embedding kit, ...)
        dirs[:] = sorted(d for d in dirs if d not in ('tests', '.git', 'node_modules', '.cache')
                         and not (root == site and d in ('build', 'docs', 'native', 'embed', 'memfs_src', 'examples')))
        for f in sorted(files):
            p = os.path.join(root, f); rel = os.path.relpath(p, site)
            add(z, 'site/' + rel, open(p, 'rb').read(), 0o644, not f.endswith(('.xz', '.gz', '.png', '.zip', '.woff2')))
            n += 1
print(out, os.path.getsize(out), n, 'site files')
