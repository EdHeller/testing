#!/usr/bin/env python3
"""Rocket Slime PC
  python main.py                  find ROM in ./rom, verify, extract on first run, launch game
  python main.py game             title screen -> file select -> (story/town not ported) -> Hooly's leaf challenge
  python main.py water            the puddle (versus stage 66): walking ripples every 32 frames, a cart with its random trail
  python main.py leaves           the leaf challenge as in the game (two screens, Hooly's record + timer): blast through the leaves
  python main.py scan             magic-number census of every file in the ROM
  python main.py ls               list ROM filesystem
  python main.py dump [DIR]       dump decompressed filesystem      (default .cache/dump)
  python main.py gfx  [DIR]       convert all standard graphics      (default .cache/gfxdump)
  python main.py rawview FILE OUT.png [bpp] [palette.nclr]
  python main.py export PACK|all [OUT_DIR] [pal_bank]      save frames as PNG + animations as GIF
  python main.py frames PACK [pal_variant] [tile_unit]   render sprite frames (OAM + tile-grid anims)
  python main.py oam PACK TILES_IDX FRAME...             dump decoded OAM entries
  python main.py bg PACK                                  render all background groups
  python main.py bg PACK PAL_IDX TILES_IDX [MAP_IDX] [WIDTH]
  python main.py reextract        wipe the asset cache and rebuild it
Options:
  --rom PATH                      use a specific ROM instead of searching ./rom
"""
import sys, shutil
from pathlib import Path
from rspc import cli

def main(argv):
    rom_path = None
    if "--rom" in argv:
        i = argv.index("--rom")
        rom_path = argv[i + 1]
        del argv[i:i + 2]
    cmd = argv[0] if argv else "run"
    args = argv[1:]

    if cmd in ("-h", "--help", "help"):
        print(__doc__); return

    rom = cli.open_rom(rom_path)

    if cmd == "reextract":
        shutil.rmtree(".cache/assets", ignore_errors=True)
        cmd = "run"

    if cmd == "run":
        from rspc.engine.app import run
        run(rom)
    elif cmd in ("leaves", "leaf"):
        import os
        os.environ.setdefault("RSPC_SCENE", "leaf_challenge")        # the leaf challenge as the game shows it: both DS screens, the recorded HUD, no debug text
        from rspc.engine.game import play
        play(rom)
    elif cmd in ("game", "play"):
        from rspc.engine.game import play
        play(rom)
    elif cmd == "water":
        import os
        os.environ["RSPC_MODE"] = "leaf"; os.environ["RSPC_STAGE"] = "66"   # versus stage 66: the puddle - walk over it for ripples, a cart rolls through
        from rspc.engine.app import run
        run(rom)
    elif cmd in cli.COMMANDS:
        cli.COMMANDS[cmd](rom, args)
    else:
        sys.exit(f"unknown command {cmd!r}\n{__doc__}")

if __name__ == "__main__":
    main(sys.argv[1:])