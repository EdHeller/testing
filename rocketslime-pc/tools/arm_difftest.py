#!/usr/bin/env python3
"""arm_difftest STATE.dst [ADDR ...] [--n 150] [--seed 1] : check the exact lifter (rspc/arm/lift.py) against the real CPU in DeSmuME, routine by routine.

Two halves: tools/pipeline/arm_difftest_emu.py (in the py-desmume venv: RSPC_EMU_PYTHON, RSPC_ROM) puts random argument registers (small ints, actor-table / RAM pointers) in r0..r3, a stack, IRQs
off and LR = a sentinel, runs each routine on the real CPU from the save state's RAM and records registers + every changed RAM word at the return; this script then runs the lifted routine on
the same RAM and registers and compares registers and memory writes. Routines that do not return within 3 frames, touch hardware space or use an unsupported feature are skipped."""
import glob
import json
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from rspc import cli                    # noqa: E402
from rspc.arm.dis import Image          # noqa: E402
from rspc.arm import lift as L          # noqa: E402

ACTORS = 0x02143B20


def live(argv):
    """--live: compare the lifted routines with REAL calls captured from the running game (tools/pipeline/arm_difftest_live.py): same RAM, same registers in, results compared at the return."""
    import base64
    import zlib
    state = argv[0]
    n = int(argv[argv.index("--n") + 1]) if "--n" in argv else 150
    frames = int(argv[argv.index("--frames") + 1]) if "--frames" in argv else 90
    seed = int(argv[argv.index("--seed") + 1]) if "--seed" in argv else 1
    rom = cli.open_rom(glob.glob(os.path.join(HERE, "rom", "*.nds"))[0])
    img = Image(bytes(rom.arm9()))
    rng = random.Random(seed)
    cand = [a for a in img.functions() if 0x02001000 < a < 0x020f0000]
    rng.shuffle(cand)
    cand = cand[:n * 4]
    work = os.environ.get("RSPC_WORK", os.getcwd()).rstrip("/") + "/"
    out_dir = work + "difftest_live/"
    json.dump(cand, open(work + "difftest_addrs.json", "w"))
    py = os.environ.get("RSPC_EMU_PYTHON", sys.executable)
    if "--reuse" not in argv or not os.path.isdir(out_dir):                         # --reuse: compare the captures already in difftest_live/ again (after changing the lifter)
        subprocess.run([py, os.path.join(HERE, "tools", "pipeline", "arm_difftest_live.py"), state, out_dir, str(frames), work + "difftest_addrs.json"], check=True, stdout=subprocess.DEVNULL)
    ok = bad = skipped = 0
    report = []
    for fn in sorted(os.listdir(out_dir)):
        rec = json.load(open(out_dir + fn))
        blob_in = zlib.decompress(base64.b64decode(rec["ram_in"]))
        blob_out = zlib.decompress(base64.b64decode(rec["ram_out"]))
        ram_in, ram_out = blob_in[:0x400000], blob_out[:0x400000]
        image = Image(bytes(ram_in[:len(img.data)]))
        rt = L.Runtime(image, mem=L.Mem(bytearray(ram_in), blob_in[0x400000:0x404000], blob_in[0x404000:0x40C000]))
        ri = rec["regs_in"]
        rt.R = list(ri[:13]) + [ri[13], 0xFFFF0000, 0]
        cp = rec.get("cpsr", 0)
        rt.F = ((cp >> 31) & 1, (cp >> 30) & 1, (cp >> 29) & 1, (cp >> 28) & 1)
        rt.cpsr_c = cp & 0xFF
        try:
            rt.call(rec["addr"])
        except L.Unsupported:
            skipped += 1
            continue
        except Exception as e:
            bad += 1
            report.append((rec["addr"], "lifted run raised %r" % (e,)))
            continue
        if rt.mem.other or rt.mem.io_writes or rt.mem.io_reads:
            skipped += 1                                     # touched hardware (key input, DMA, VRAM): not reproducible from a RAM image
            continue
        diffs = []
        ro = rec["regs_out"]
        for i in list(range(4, 12)) + [0, 1, 2, 3]:
            if (rt.R[i] & 0xFFFFFFFF) != ro[i]:
                diffs.append("r%d game %08x lifted %08x" % (i, ro[i], rt.R[i] & 0xFFFFFFFF))
        if (rt.R[13] & 0xFFFFFFFF) != ro[13]:
            diffs.append("sp game %08x lifted %08x" % (ro[13], rt.R[13]))
        mine = bytes(rt.mem.ram)
        d_out = blob_out[0x400000:0x404000]
        sp_off = ri[13] - 0x027E0000 if 0x027E0000 <= ri[13] < 0x027E4000 else None
        d_in = blob_in[0x400000:0x404000]
        # Only words the LIFTED routine wrote are compared with the game's result: interrupts (vblank, timers) run in the real game during the call and change counters / the IRQ stack, which a lifted
        # routine does not see, so "the game changed it, the lifted run did not" is noise here (tools/arm_difftest.py without --live uses a quiet CPU for the strict direction).
        dt_bad = [o for o in range(0, 0x4000, 4) if bytes(rt.mem.dtcm[o:o + 4]) != d_in[o:o + 4] and bytes(rt.mem.dtcm[o:o + 4]) != d_out[o:o + 4] and not (sp_off is not None and sp_off - 0x2000 <= o < sp_off)]
        if dt_bad:
            diffs.append("DTCM differs at %s (+%d more; first: game %s lifted %s)" % (", ".join("%08x" % (0x027E0000 + w) for w in dt_bad[:3]), max(0, len(dt_bad) - 3), d_out[dt_bad[0]:dt_bad[0] + 4].hex(), bytes(rt.mem.dtcm[dt_bad[0]:dt_bad[0] + 4]).hex()))
        lim = 0x3F0000
        stack_hi = (ri[13] - BASE_) & 0x3FFFFF                                      # main RAM is mirrored every 4 MB
        stack_lo = stack_hi - 0x2000            # the callee's own stack frame is scratch (it holds the saved LR, which differs by construction)
        bad_words = [o for o in range(0, lim, 4) if mine[o:o + 4] != ram_in[o:o + 4] and mine[o:o + 4] != ram_out[o:o + 4] and not (stack_lo <= o < stack_hi)]
        if bad_words:
            o = bad_words[0]
            diffs.append("memory differs at %s (+%d more; first: game %s lifted %s, was %s)" % (", ".join("%08x" % (BASE_ + w) for w in bad_words[:3]), max(0, len(bad_words) - 3),
                                                                                             ram_out[o:o + 4].hex(), mine[o:o + 4].hex(), ram_in[o:o + 4].hex()))
        if diffs:
            bad += 1
            report.append((rec["addr"], "; ".join(diffs)[:300]))
        else:
            ok += 1
        if ok + bad >= n:
            break
    print("live: compared %d real calls: %d agree, %d differ, %d skipped" % (ok + bad, ok, bad, skipped))
    for a, r in report[:30]:
        print("  %08x  %s" % (a, r))
    return 1 if bad else 0


BASE_ = 0x02000000


def main(argv):
    if "--live" in argv:
        return live([a for a in argv if a != "--live"])
    state = argv[0]
    n = int(argv[argv.index("--n") + 1]) if "--n" in argv else 150
    seed = int(argv[argv.index("--seed") + 1]) if "--seed" in argv else 1
    addrs = [int(a, 0) for a in argv[1:] if a.startswith("0x")]
    rom = cli.open_rom(glob.glob(os.path.join(HERE, "rom", "*.nds"))[0])
    img = Image(bytes(rom.arm9()))
    rng = random.Random(seed)
    if not addrs:
        addrs = [a for a in img.functions() if 0x02001000 < a < 0x020f0000]
        rng.shuffle(addrs)
        addrs = addrs[:n * 3]
    jobs = []
    for a in addrs:
        args = [rng.choice((0, 1, 2, 3, 7, 16, 255, 0x1234)), rng.choice((0, 1, 5, 40, 0x100)), rng.randrange(0, 20), rng.choice((0, 3, 0x40))]
        args[0] = rng.choice((args[0], ACTORS + rng.randrange(0, 12) * 0x11C))
        args[1] = rng.choice((args[1], ACTORS + rng.randrange(0, 12) * 0x11C, 0x02200000 + rng.randrange(0, 0x1000) * 4))
        jobs.append([a, args])
    work = os.environ.get("RSPC_WORK", os.getcwd()).rstrip("/") + "/"
    json.dump(jobs, open(work + "difftest_jobs.json", "w"))
    py = os.environ.get("RSPC_EMU_PYTHON", sys.executable)
    subprocess.run([py, os.path.join(HERE, "tools", "pipeline", "arm_difftest_emu.py"), state, work + "difftest_jobs.json", work + "difftest_out.json"], check=True, stdout=subprocess.DEVNULL)
    out = json.load(open(work + "difftest_out.json"))
    ram0 = bytes.fromhex(out["ram"])
    noise = set(out.get("noise", ()))
    code = bytes(ram0[:len(img.data)])
    image = Image(code)                                   # the code as the CPU has it (overlays included)
    ok = bad = skipped = 0
    report = []
    for run in out["runs"]:
        if ok + bad >= n:
            break
        if not run["done"]:
            skipped += 1
            continue
        rt = L.Runtime(image, mem=L.Mem(bytearray(ram0)))
        rt.R = list(run["args"]) + [0] * 12
        rt.R[13], rt.R[14] = 0x023FF000, 0xFFFF0000
        try:
            rt.call(run["addr"])
        except L.Unsupported:
            skipped += 1
            continue
        except Exception as e:
            report.append((run["addr"], "lifted run raised %r" % (e,)))
            bad += 1
            continue
        if rt.mem.other or rt.mem.io_writes or run.get("ram"):
            skipped += 1
            continue
        diffs = []
        for i in range(12):
            if (rt.R[i] & 0xFFFFFFFF) != run["regs"][i]:
                diffs.append("r%d game %08x lifted %08x" % (i, run["regs"][i], rt.R[i] & 0xFFFFFFFF))
        if (rt.R[13] & 0xFFFFFFFF) != run["regs"][12]:
            diffs.append("sp game %08x lifted %08x" % (run["regs"][12], rt.R[13]))
        mine = bytes(rt.mem.ram)
        changed_game = {int(k): v for k, v in run["changes"].items()}
        bad_words = []
        for off, hexv in changed_game.items():
            if off in noise:
                continue
            if mine[off:off + 4].hex() != hexv:
                bad_words.append(off)
        for off in range(0, 0x3F0000, 4):                  # words the lifted run changed that the game did not (the stub / data / stack area above 0x023F0000 is not compared)
            if mine[off:off + 4] != ram0[off:off + 4] and off not in changed_game and off not in noise:
                bad_words.append(off)
        if bad_words:
            diffs.append("memory differs at %s (+%d more)" % (", ".join("%08x" % (0x02000000 + o) for o in bad_words[:3]), max(0, len(bad_words) - 3)))
        if diffs:
            bad += 1
            report.append((run["addr"], "; ".join(diffs)[:220]))
        else:
            ok += 1
    print("compared %d routines: %d agree, %d differ, %d skipped" % (ok + bad, ok, bad, skipped))
    for a, r in report[:30]:
        print("  %08x  %s" % (a, r))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
