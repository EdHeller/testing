#!/usr/bin/env python3
"""build_desktop : makes the ready-to-run Windows and Linux programs in apps/dist/ (works on Linux, macOS and Windows).
    pip install ziglang ;  SDL2 comes from the pysdl2-dll wheels, its headers from the libsdl2-dev package or the SDL2-devel archive:
    python apps/build_desktop.py --include DIR_WITH_SDL.h --win SDL2.dll --linux libSDL2-2.0.so
The programs contain the engine only. The game comes from the ROM the player chooses."""
import argparse, os, re, shutil, subprocess, sys, tempfile, zipfile, tarfile
H = os.path.dirname(os.path.abspath(__file__)); R = os.path.join(H, "..", "recomp"); D = os.path.join(H, "dist")
SRC = [os.path.join(R, f) for f in ("cpu.c", "hw.c", "gpu.c", "run.c", "dst.c")] + [os.path.join(H, "core", "host.c"), os.path.join(H, "desktop", "main.c")]


def main():
    a = argparse.ArgumentParser(); a.add_argument("--include", required=True); a.add_argument("--win"); a.add_argument("--linux"); a.add_argument("--zig", default=""); a = a.parse_args()
    zig = [a.zig] if a.zig else [sys.executable, "-m", "ziglang"]; os.makedirs(D, exist_ok=True); tmp = tempfile.mkdtemp(); inc = os.path.join(tmp, "inc"); os.makedirs(inc)
    for f in os.listdir(a.include):
        if f.endswith(".h"): shutil.copy(os.path.join(a.include, f), inc)
    shutil.copy(os.path.join(H, "desktop", "SDL_config.h"), inc)
    flags = ["-O3", "-s", "-w", "-DSDL_MAIN_HANDLED", "-fno-sanitize=all", "-fno-strict-aliasing", "-fwrapv", "-I", inc, "-I", R]; readme = os.path.join(H, "desktop", "README.txt")
    if a.win:
        o = os.path.join(tmp, "RocketSlimePort"); os.makedirs(o); dll = os.path.join(o, "SDL2.dll"); shutil.copy(a.win, dll); blob = open(dll, "rb").read(); names = sorted(set(re.findall(r"\bSDL_[A-Z]\w+|\bSDL_free", open(os.path.join(H, "desktop", "main.c")).read())))
        d = os.path.join(tmp, "SDL2.def"); open(d, "w").write("LIBRARY SDL2.dll\nEXPORTS\n" + "\n".join(n for n in names if n.encode() + b"\0" in blob) + "\n"); lib = os.path.join(tmp, "libSDL2.a")
        subprocess.run(zig + ["dlltool", "-m", "i386:x86-64", "-d", d, "-l", lib], check=True)
        rc = os.path.join(tmp, "app.rc"); shutil.copy(os.path.join(H, "desktop", "icon.ico"), tmp); open(rc, "w").write('1 ICON "icon.ico"\n'); res = os.path.join(tmp, "app.res")
        subprocess.run(zig + ["rc", "/:auto-includes", "none", "/fo", res, "--", rc], check=True, cwd=tmp)
        subprocess.run(zig + ["cc", "-target", "x86_64-windows-gnu", "-Wl,--subsystem,windows"] + flags + SRC + [res, lib, "-lcomdlg32", "-lshell32", "-luser32", "-o", os.path.join(o, "RocketSlimePort.exe")], check=True)
        shutil.copy(readme, o); z = os.path.join(D, "RocketSlimePort-windows-x64.zip")
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
            for n in ("RocketSlimePort.exe", "SDL2.dll", "README.txt"): f.write(os.path.join(o, n), "RocketSlimePort/" + n)
        print(z, os.path.getsize(z)); shutil.rmtree(o)
    if a.linux:
        o = os.path.join(tmp, "RocketSlimePort"); os.makedirs(o); shutil.copy(a.linux, os.path.join(o, "libSDL2-2.0.so.0"))
        subprocess.run(zig + ["cc", "-target", "x86_64-linux-gnu.2.17"] + flags + SRC + [os.path.join(o, "libSDL2-2.0.so.0"), "-lm", "-Wl,-rpath,$ORIGIN", "-o", os.path.join(o, "rocketslime")], check=True)
        shutil.copy(readme, o); z = os.path.join(D, "RocketSlimePort-linux-x64.tar.gz")
        with tarfile.open(z, "w:gz") as f: f.add(o, "RocketSlimePort", filter=lambda t: (setattr(t, "uid", 0), setattr(t, "gid", 0), setattr(t, "uname", ""), setattr(t, "gname", ""), t)[-1])
        print(z, os.path.getsize(z))
    shutil.rmtree(tmp)


if __name__ == "__main__":
    main()
