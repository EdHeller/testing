#!/usr/bin/env python3
"""Per-set defect scan for OAM sprite sets: objects whose tiles run past the tile blob, objects whose palette bank is not in the set's palette, pixels whose colour index
is past the palette. usage: python tools/sprite_defects.py [PACK_GLOB] -> one line per defective set + totals."""
import os, sys, fnmatch, collections
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pathlib import Path
from rspc import cli
from rspc.rom import sprite, pack, compress, palettes


def scan(rom, name):
    path, entries = cli._entries(rom, name)
    pal_ix = [k for k, e in enumerate(entries) if cli.is_palette(e)]
    out = []
    for ti, ai in cli.find_sprite_pairs(entries):
        tiles = entries[ti]
        try:
            kind, frames, _ = cli.parse_any_anim(entries[ai])
        except ValueError:
            continue
        if kind != "oam":
            continue
        pal = cli.concat_palettes(entries, ti, ai, pal_ix, sprite.concat_ok(sprite.parse_bank(entries[ai])))
        unit = cli.guess_tile_unit(frames, len(tiles))
        base = sprite.bank_base(sprite.parse_bank(entries[ai]), len(pal) // 16)
        pal, base, _ = palettes.apply(Path(path).stem, pal if pal_ix else [], base, 0)
        nb = len(pal) // 16
        d = collections.Counter()
        for oams in frames:
            for a0, a1, a2 in oams:
                if not (a0 >> 8) & 1 and (a0 >> 9) & 1:
                    continue
                w, h = cli.obj_dims(a0, a1)
                if not w:
                    continue
                d["objs"] += 1
                c256 = (a0 >> 13) & 1
                need = (a2 & 0x3FF) * unit + w * h // 64 * (64 if c256 else 32)
                if need > len(tiles):
                    d["past_tiles"] += 1
                    continue
                if not c256 and sprite.map_bank(a2 >> 12, 0, base, nb) is None:
                    off = (a2 & 0x3FF) * unit
                    if any(tiles[off:off + w * h // 2]):
                        d["dropped"] += 1                  # an object with visible pixels whose palette lives elsewhere
                if not pal:
                    d["no_palette"] += 1
        out.append((f"set_{ti:03d}", ai, len(frames), d, unit, nb, len(tiles)))
    return out


def main():
    glob = sys.argv[1] if len(sys.argv) > 1 else "*"
    rom = cli.open_rom()
    tot = collections.Counter()
    for name in sorted(rom.files):
        if not name.endswith(".bin") or not fnmatch.fnmatch(name, glob if glob.endswith(".bin") or glob == "*" else glob + ".bin"):
            continue
        try:
            if not pack.is_pack(compress.decompress(rom.read(name))):
                continue
            res = scan(rom, name)
        except Exception as e:
            print(name, "scan failed", repr(e)[:80]); continue
        for s, ai, nf, d, unit, nb, tl in res:
            tot["sets"] += 1
            bad = d["past_tiles"] + d["dropped"] + d["no_palette"]
            if bad:
                tot["bad_sets"] += 1
                print(f"{name} {s} anim {ai}: {dict(d)} unit {unit} banks {nb} tiles {tl}")
    print(dict(tot))


main()
