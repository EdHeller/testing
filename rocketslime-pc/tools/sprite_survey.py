#!/usr/bin/env python3
"""Census of every sprite set in every pack: how many are found, which are skipped and why, how many frames render empty.
usage: python tools/sprite_survey.py [PACK_GLOB]   (prints a table + a summary; needs the ROM)"""
import os, sys, struct, fnmatch, collections
os.environ.setdefault("SDL_VIDEODRIVER", "dummy"); os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pygame; pygame.init(); pygame.display.set_mode((8, 8))
from rspc import cli
from rspc.rom import sprite, pack, compress, palettes
from rspc.engine.assets import Assets


def main():
    glob = sys.argv[1] if len(sys.argv) > 1 else "*"
    a = Assets(cli.open_rom())
    tot = collections.Counter()
    rows = []
    for name in a.pack_names():
        if not fnmatch.fnmatch(name, glob if glob.endswith(".bin") or glob == "*" else glob + ".bin"):
            continue
        try:
            es = a.pack(name)
        except Exception:
            continue
        pal_ix = [k for k, e in enumerate(es) if cli.is_palette(e)]
        try:
            pairs = cli.find_sprite_pairs(es)
        except Exception as e:
            rows.append((name, "-", f"pairs failed: {e}")); continue
        got = {s.name: s for s in a.sprite_sets(name)}
        for ti, ai in pairs:
            tot["pairs"] += 1
            sname = f"{os.path.splitext(os.path.basename(name))[0]}[{ti}]"
            try:
                bank = sprite.parse_bank(es[ai])
            except Exception as e:
                tot["parse_fail"] += 1; rows.append((name, ti, f"parse failed: {e}")); continue
            if not bank.frames or not any(bank.frames):
                tot["empty_bank"] += 1; rows.append((name, ti, "empty bank")); continue
            s = got.get(sname)
            if s is None:
                tot["skipped"] += 1; rows.append((name, ti, f"skipped (no palette: pal_ix={pal_ix})")); continue
            tot["sets"] += 1
            blank = unmapped = 0
            for fi in range(len(bank.frames)):
                img, _ = s.frame(fi, 0)
                tot["frames"] += 1
                if img.get_size() == (1, 1):
                    blank += 1
            tot["blank_frames"] += blank
            if blank and blank == len(bank.frames):
                tot["all_blank_sets"] += 1; rows.append((name, ti, f"ALL {blank} frames blank (pal {len(s.pal)//16} banks, base {s.base})"))
            elif blank > len(bank.frames) // 3:
                rows.append((name, ti, f"{blank}/{len(bank.frames)} frames blank"))
    for r in rows:
        print(*r)
    print(dict(tot))


main()
