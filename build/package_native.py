#!/usr/bin/env python3
"""Zips one of the native programs (native/, Rust) with the site folder, without unpacking anything on disk.
usage: package_native.py <desktop|wasmtime> <program> <WebView2Loader.dll or ''> <site folder> <output.zip>
The program goes in as WasmClangPlayground (.exe on Windows), with WebView2Loader.dll next to it on Windows (cargo leaves it in
target/<triple>/release/build/webview2-com-sys-*/out/<x64|arm64>/), the package README (native/README-package-<app>.txt) and site/.
Files the site does not need in a package (tests, .git, node_modules, the Rust sources and their build) are left out."""
import os, sys, zipfile

app, program, loader, site, out = sys.argv[1:6]
here = os.path.dirname(os.path.abspath(__file__))
top = 'WasmClangPlayground/'
windows = program.lower().endswith('.exe')
skip_dirs = {'.cache', '.git', '.github', 'tests', 'node_modules', 'native', 'target'}

def add_file(z, path, name, mode=None):
    zi = zipfile.ZipInfo.from_file(path, name)
    if mode is not None:
        zi.external_attr = (0o100000 | mode) << 16
    zi.compress_type = zipfile.ZIP_STORED if path.endswith(('.xz', '.zip', '.png', '.woff2', '.gz')) else zipfile.ZIP_DEFLATED
    with open(path, 'rb') as g, z.open(zi, 'w', force_zip64=True) as h:
        while chunk := g.read(1 << 20):
            h.write(chunk)

with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    add_file(z, program, top + 'WasmClangPlayground' + ('.exe' if windows else ''), 0o755)
    if loader:
        add_file(z, loader, top + 'WebView2Loader.dll', 0o644)
    readme = open(os.path.join(here, '..', 'native', f'README-package-{app}.txt')).read()
    zi = zipfile.ZipInfo(top + 'README.txt', date_time=zipfile.ZipInfo.from_file(program).date_time)
    zi.external_attr, zi.compress_type = (0o100644 << 16), zipfile.ZIP_DEFLATED
    z.writestr(zi, readme.replace('\n', '\r\n') if windows else readme)
    for root, dirs, files in os.walk(site):
        dirs[:] = sorted(d for d in dirs if d not in skip_dirs)
        for f in sorted(files):
            p = os.path.join(root, f)
            add_file(z, p, top + 'site/' + os.path.relpath(p, site).replace(os.sep, '/'))
print(out, os.path.getsize(out))
