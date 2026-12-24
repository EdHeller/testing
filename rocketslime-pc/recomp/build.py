#!/usr/bin/env python3
"""build [ROM] : make the native game library from your own ROM (generates C, compiles it). Needs a C compiler: gcc, clang, or `pip install ziglang`.
Everything goes to recomp/build/, which stays on your computer (it is derived from the ROM)."""
import glob, hashlib, os, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "build")


def compiler():
    for c in (os.environ.get("CC"), "gcc", "clang", "cc"):
        if c and shutil.which(c): return [c]
    try:
        import ziglang  # noqa: F401
        return [sys.executable, "-m", "ziglang", "cc"]
    except ImportError:
        sys.exit("No C compiler found. Run:  pip install ziglang")


def main():
    sys.path.insert(0, HERE); import gen
    rom = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("RSPC_ROM") or next(iter(glob.glob(os.path.join(HERE, "..", "rom", "*.nds"))), None)
    if not rom: sys.exit("Put your ROM in the rom folder, or: python recomp/build.py path/to/rom.nds")
    t = time.time(); gen.main(rom, OUT); cc = compiler(); win = os.name == "nt"
    flags = ["-O2", "-w", "-fno-strict-aliasing", "-fwrapv", "-DHAVE_GEN", "-I", HERE] + ([] if win else ["-fPIC"]) + (["-fno-sanitize=all"] if "ziglang" in cc else [])
    src = sorted(glob.glob(os.path.join(OUT, "g*.c"))) + [os.path.join(HERE, f) for f in ("cpu.c", "hw.c", "gpu.c", "run.c", "dst.c")]
    obj = [os.path.join(OUT, os.path.basename(s) + ".o") for s in src]

    common = open(os.path.join(HERE, "nds.h"), "rb").read() + repr(cc + flags).encode()

    def one(p):                                     # unchanged files are not compiled again
        h = hashlib.sha1(common + open(p[0], "rb").read()).hexdigest(); mark = p[1] + ".sha1"
        if os.path.exists(p[1]) and os.path.exists(mark) and open(mark).read() == h: return
        r = subprocess.run(cc + flags + ["-c", p[0], "-o", p[1]], capture_output=True, text=True)
        if r.returncode: raise SystemExit(r.stderr[:3000])
        open(mark, "w").write(h)
    with ThreadPoolExecutor(os.cpu_count()) as ex: list(ex.map(one, zip(src, obj)))
    lib = os.path.join(OUT, "rocketslime.dll" if win else "rocketslime.dylib" if sys.platform == "darwin" else "rocketslime.so")
    tmp = lib + ".new"
    subprocess.run(cc + ["-shared", "-o", tmp] + obj + ([] if win else ["-lm"]) + (["-Wl,-Bsymbolic"] if sys.platform.startswith("linux") else []), check=True)
    os.replace(tmp, lib)
    print(f"built {lib} in {time.time() - t:.0f} s")


if __name__ == "__main__":
    main()
