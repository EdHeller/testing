#!/usr/bin/env python3
"""emu_record_oam STATE.dst FRAMES OUT.json -- record what the two OBJ engines show frame by frame, for effects the game puts straight into OAM (banners, countdown digits, result cards).
Per frame and screen: the visible OAM entries [attr0, attr1, attr2, tile_source, palette] and the affine groups they use. `tile_source` is an index into `srcs` = [pack, entry, offset, length]
(where in the ROM the object's tile bytes came from - looked up by matching the VRAM bytes of the object, so nothing of the game is stored), `palette` an index into `pals` = the 16 BGR555
values of the OBJ palette row it used. Needs the rebuilt py-desmume, RSPC_ROM, RSPC_ENTRY_CACHE."""
import os, sys, json, pickle, struct, collections
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
from desmume.emulator import DeSmuME

state, N, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
ents = pickle.load(open(os.environ["RSPC_ENTRY_CACHE"], "rb"))
idx = collections.defaultdict(list)
for n, es in ents.items():
    for i, e in enumerate(es):
        for o in range(0, len(e) - 31, 32):
            c = e[o:o + 32]
            if any(c):
                idx[c].append((n, i, o))
emu = DeSmuME(); emu.open(os.environ["RSPC_ROM"]); emu.savestate.load_file(state)
rd = lambda a, n: bytes(emu.memory.unsigned[a:a + n])
OBJ_DIMS = [[(8, 8), (16, 16), (32, 32), (64, 64)], [(16, 8), (32, 8), (32, 16), (64, 32)], [(8, 16), (8, 32), (16, 32), (32, 64)]]
srcs, srcmap, pals, palmap = [], {}, [], {}
cache = {}


def find(region):
    """ROM location (pack, entry, offset) holding these tile bytes. Matches on the first non-blank 32-byte tile and then checks every non-zero byte of the whole region."""
    if region in cache:
        return cache[region]
    r = None
    j = next((k for k in range(0, len(region), 32) if any(region[k:k + 32])), None)
    if j is not None and region[j:j + 32] in idx:
        for (n, i, o) in idx[region[j:j + 32]]:
            st = o - j
            if st < 0:
                continue
            blob = ents[n][i][st:st + len(region)]
            if len(blob) == len(region) and all(a == b for a, b in zip(blob, region) if b):
                r = (n, i, st); break
        if r is None:                                      # runtime-composited parts: accept the candidate matching most non-zero bytes
            best = 0
            for (n, i, o) in idx[region[j:j + 32]]:
                st = o - j
                if st < 0:
                    continue
                blob = ents[n][i][st:st + len(region)]
                if len(blob) < len(region):
                    continue
                score = sum(1 for a, b in zip(blob, region) if b and a == b)
                if score > best and score >= 0.9 * sum(1 for b in region if b):
                    best, r = score, (n, i, st)
    cache[region] = r
    return r


oam = []
for f in range(N):
    emu.cycle()
    row = []
    for si, (base, vram, vsize, pbase, regb) in enumerate(((0x07000000, 0x06400000, 0x40000, 0x05000200, 0x04000000), (0x07000400, 0x06600000, 0x20000, 0x05000600, 0x04001000))):
        o = rd(base, 0x400); mem = rd(vram, vsize); pal = rd(pbase, 0x200)
        disp = struct.unpack("<I", rd(regb, 4))[0]
        mult = 32 << ((disp >> 20) & 3)
        ent, mats = [], {}
        for k in range(128):
            a0, a1, a2 = struct.unpack_from("<3H", o, k * 8)
            rot = (a0 >> 8) & 1
            if (not rot and (a0 >> 9) & 1) or (a0 >> 14) == 3:
                continue
            y = a0 & 255
            if os.environ.get("OAM_YMAX") and not (y < int(os.environ["OAM_YMAX"]) or y > 232):
                continue                                       # only the strip at the top (a HUD)
            w, h = OBJ_DIMS[a0 >> 14][a1 >> 14]
            if 192 <= y < 256 - 8 and y + 0 >= 192 and (y + h) <= 256 + 8:
                if y + h <= 256:
                    continue                                   # parked below the screen
            c256 = (a0 >> 13) & 1
            nbytes = w * h // 64 * (64 if c256 else 32)
            t = a2 & 0x3FF
            region = mem[t * mult:t * mult + nbytes]
            src = find(region) if len(region) == nbytes else None
            sid = None
            if src is not None:
                key = (src, nbytes)
                if key not in srcmap:
                    srcmap[key] = len(srcs); srcs.append([src[0], src[1], src[2], nbytes])
                sid = srcmap[key]
            bank = a2 >> 12
            prow = struct.unpack("<16H", pal[bank * 32:bank * 32 + 32]) if not c256 else struct.unpack("<256H", pal)
            pk = prow
            if pk not in palmap:
                palmap[pk] = len(pals); pals.append(list(pk))
            ent.append([a0, a1, a2, sid, palmap[pk]])
            if rot:
                g = (a1 >> 9) & 31
                mats[g] = list(struct.unpack("<4h", o[g * 32 + 6:g * 32 + 8] + o[g * 32 + 14:g * 32 + 16] + o[g * 32 + 22:g * 32 + 24] + o[g * 32 + 30:g * 32 + 32]))
        row.append([ent, mats, mult])
    oam.append(row)
json.dump(dict(end=N, oam=oam, srcs=srcs, pals=pals), open(out, "w"), separators=(",", ":"))
print(out, N, "frames,", len(srcs), "tile sources,", len(pals), "palette rows,", sum(len(r[0][0]) + len(r[1][0]) for r in oam), "OAM entries,", sum(1 for r in oam for s in r for e in s[0] if e[3] is None), "without a ROM source")
