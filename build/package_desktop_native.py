#!/usr/bin/env python3
"""The playground in a native window (desktop-native/: the system's web view, no web server, no Electron).
Zips the program, WebView2Loader.dll (Windows) and the site folder, without unpacking anything on disk.
usage: package_desktop_native.py <program.exe> <WebView2Loader.dll | ''> <site folder> <output.zip>
Build the program for Windows x64 from Linux with llvm-mingw:
  mkdir -p /tmp/stubs && ar rcs /tmp/stubs/libgcc.a && ar rcs /tmp/stubs/libgcc_eh.a      # llvm-mingw has no libgcc; empty stand-ins
  PATH=<llvm-mingw>/bin:$PATH cargo build --release --target x86_64-pc-windows-gnu          # in desktop-native/ (see .cargo/config.toml)
WebView2Loader.dll is in target/.../build/webview2-com-sys-*/out/x64/."""
import os, sys, zipfile
exe, loader, site, out = sys.argv[1:5]
top = 'WasmClangPlayground/'
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    z.write(exe, top + 'WasmClangPlayground' + os.path.splitext(exe)[1])
    if loader: z.write(loader, top + 'WebView2Loader.dll')
    z.writestr(top + 'README.txt', open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'desktop-native', 'README-package.txt')).read().replace('\n', '\r\n'))
    for root, dirs, files in os.walk(site):
        dirs[:] = [d for d in dirs if d != '.cache']
        for f in files:
            p = os.path.join(root, f); rel = os.path.relpath(p, site).replace(os.sep, '/')
            zi = zipfile.ZipInfo.from_file(p, top + 'site/' + rel)
            zi.compress_type = zipfile.ZIP_STORED if f.endswith(('.xz', '.zip', '.png', '.woff2', '.gz')) else zipfile.ZIP_DEFLATED
            with open(p, 'rb') as g, z.open(zi, 'w', force_zip64=True) as h:
                while chunk := g.read(1 << 20): h.write(chunk)
print(out, os.path.getsize(out))
