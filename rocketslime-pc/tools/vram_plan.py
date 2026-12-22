#!/usr/bin/env python3
"""vram_plan STATE.dst [OUT.json] : which ROM pack entries fill a screen's background VRAM and palettes in a DeSmuME save state.
Matches the VRAM in 32-byte tiles against every decompressed pack entry and merges consecutive matches into runs
  {"bg": {"main": [[vram_off, pack, entry, entry_off, length], ...], "sub": [...]}, "pal": {"main": [[pal_off, pack, entry, entry_off, length]...], ...}, "regs": {...}}
The plan holds only references into the ROM (no game data), so scenes can rebuild the same VRAM from the player's own ROM."""
import os, sys, json, struct, pickle, collections
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
from rspc import cli
from rspc.rom import pack, compress
from tools.ds_state_reader import DS


def all_entries(rom, cache=None):
    if cache and os.path.exists(cache):
        return pickle.load(open(cache, "rb"))
    ents = {}
    for name in sorted(rom.files):
        if name.endswith(".bin"):
            try:
                d = compress.decompress(rom.read(name))
                if pack.is_pack(d):
                    ents[name] = [compress.decompress(e) for e in pack.unpack(d)]
            except Exception:
                pass
    if cache:
        pickle.dump(ents, open(cache, "wb"))
    return ents


def build_index(ents, unit=32):
    idx = collections.defaultdict(list)
    for n, es in ents.items():
        for i, e in enumerate(es):
            if cli.is_palette(e) and len(e) <= 512:
                pass
            for o in range(0, len(e) - unit + 1, unit):
                c = e[o:o + unit]
                if any(c):
                    idx[c].append((n, i, o))
    return idx


def plan_region(mem, idx, unit=32, prefer=None):
    runs = []
    n = len(mem) // unit
    p = 0
    while p < n:
        c = bytes(mem[p * unit:(p + 1) * unit])
        if not any(c) or c not in idx:
            p += 1; continue
        best = None
        for (name, i, o) in idx[c]:
            k = 1
            while p + k < n and (o + (k + 1) * unit) <= len(ENTS[name][i]) and bytes(mem[(p + k) * unit:(p + k + 1) * unit]) == ENTS[name][i][o + k * unit:o + (k + 1) * unit]:
                k += 1
            score = (k, (prefer or {}).get(name, 0))
            if best is None or score > best[4]:
                best = (k, name, i, o, score)
        k, name, i, o, _s = best
        runs.append([p * unit, name, i, o, k * unit])
        p += k
    return runs


def main():
    global ENTS
    state = sys.argv[1]
    rom = cli.open_rom(os.environ.get("RSPC_ROM"))
    ENTS = all_entries(rom, os.environ.get("RSPC_ENTRY_CACHE"))
    idx = build_index(ENTS)
    s = DS(state)
    plan = {"bg": {}, "pal": {}, "obj_pal": {}, "regs": {}}
    for sub, nm in ((0, "main"), (1, "sub")):
        mem = s.bgmem(sub)
        first = plan_region(mem, idx)
        prefer = collections.Counter()
        for r in first:
            prefer[r[1]] += r[4]
        plan["bg"][nm] = plan_region(mem, idx, prefer=prefer)
        plan["pal"][nm] = plan_region(s.pal[(0x400 if sub else 0):(0x400 if sub else 0) + 0x200], idx)
        plan["obj_pal"][nm] = plan_region(s.pal[(0x400 if sub else 0) + 0x200:(0x400 if sub else 0) + 0x400], idx)
        regs = {"dispcnt": s.r32(sub, 0)}
        for b in range(4):
            regs[f"bgcnt{b}"] = s.r16(sub, 8 + 2 * b); regs[f"hofs{b}"] = s.r16(sub, 0x10 + 4 * b); regs[f"vofs{b}"] = s.r16(sub, 0x12 + 4 * b)
        plan["regs"][nm] = regs
        covered = sum(r[4] for r in plan["bg"][nm]); used = sum(1 for o in range(0, len(mem), 32) if any(mem[o:o + 32]))
        print(f"{nm}: BG VRAM {covered}/{used * 32} bytes explained by {len(plan['bg'][nm])} runs; palette runs {len(plan['pal'][nm])}")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(state)[0] + "_plan.json"
    json.dump(plan, open(out, "w"), indent=0)
    print("wrote", out)


main()
