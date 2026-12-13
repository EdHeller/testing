#!/usr/bin/env python3
"""Puts the current site into an existing native package of the playground (the Wasmtime app or the desktop app).
usage: repackage_native.py <package.zip> <site folder> <output.zip>

The packages are a program (plus WebView2Loader.dll on Windows), README.txt and a "site" folder next to them:
  wasm-clang-wasmtime-linux-x86_64.zip, wasm-clang-wasmtime-windows-x86_64.zip, wasm-clang-wasmtime-macos.zip:
      the playground in a window, with clang and lld run natively by an embedded Wasmtime (the page asks it through /_native/*,
      see NativeFS in shared.js); --server runs it without a window
  wasm-clang-desktop-win-x64.zip: the playground in a WebView2 window, with the toolchain run by the web view (no server)
Their programs read every page file from "site", so a new site needs no new program. The source of the programs
(wasmtime-app/ and desktop-native/, Rust) is not in this repository: only the built packages are kept.
Everything except site/ is copied from <package.zip> as it is; site/ is the folder given (for example `git archive HEAD`
unpacked, without tests/). Files that are compressed already are stored, the rest deflated."""
import os, sys, zipfile

pkg, site, out = sys.argv[1:4]
with zipfile.ZipFile(pkg) as src:
    names = src.namelist()
    top = names[0].split('/')[0] + '/'
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for info in src.infolist():
            if info.filename.startswith(top + 'site/'):
                continue
            z.writestr(info, src.read(info.filename))   # keeps the Unix mode bits (the programs stay executable)
        count = 0
        for root, dirs, files in os.walk(site):
            dirs[:] = sorted(d for d in dirs if d not in ('.cache', '.git', 'tests', 'node_modules'))
            for f in sorted(files):
                p = os.path.join(root, f)
                rel = os.path.relpath(p, site).replace(os.sep, '/')
                zi = zipfile.ZipInfo.from_file(p, top + 'site/' + rel)
                zi.compress_type = zipfile.ZIP_STORED if f.endswith(('.xz', '.zip', '.png', '.woff2', '.gz')) else zipfile.ZIP_DEFLATED
                with open(p, 'rb') as g, z.open(zi, 'w', force_zip64=True) as h:
                    while chunk := g.read(1 << 20):
                        h.write(chunk)
                count += 1
print(f'{out}: {os.path.getsize(out)} bytes, {count} site files')
