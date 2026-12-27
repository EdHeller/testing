# Rocket Slime PC (dev build)

A Python/pygame engine and ROM toolkit for *Dragon Quest Heroes: Rocket Slime* (USA, `ADQE`).
**You must supply your own legally obtained ROM.** Nothing from the game is included; everything
is decoded from your ROM at run time and cached under `.cache/` (which is git-ignored).

## Just play: Android, Windows, Linux

See `apps/README.md`: apps without any game data; you choose your own ROM.

## Setup
```bash
pip install -r requirements.txt          # pygame, pillow, capstone
mkdir -p rom
cp "/path/to/Dragon Quest Heroes - Rocket Slime (USA).nds" rom/
```
The first run verifies the game code/title and pins the ROM's SHA-1 in `.cache/rom.lock`.
Use `--rom PATH` to point at a ROM somewhere else.

## Starting the engine
```bash
python main.py              # same as: python main.py run
```
`python main.py leaves` opens the **leaf challenge** (the arena of the "Stretch 'n' Shoot Sweepstakes") the way the game shows it - both DS screens, Hooly's record and the running time as the game's own objects, no debug text: hold **Z** (DS A) plus a direction for 16+ frames and release to Elasto-Blast through the leaves; **Z alone** hops, **X** (DS B) tosses. In `python main.py game` it follows the countdown without leaving the window.

A 768x576 window opens (the DS's 256x192 screen at 3x). The first launch decodes assets and may
take a few seconds. Three modes, switched with **F2** (viewer -> room -> leaf challenge):

| Mode | What it does |
|------|--------------|
| **Viewer** (default) | Plays any sprite set in the ROM with the game's own animation timing. |
| **Room** | A scrolling background with Rocket: walk, stretch, launch. Walls are solid (collision comes from the room's terrain grid). |

Keys:

| Key | Viewer | Room |
|-----|--------|------|
| WASD or arrow keys | A/D or Left/Right = previous/next animation, W/S or Up/Down = palette variant | walk (8-way) |
| TAB / SHIFT-TAB | next / previous sprite pack | |
| `[` / `]` | previous / next sprite set in the pack | |
| H | flip horizontally | |
| Q / E | rotate (affine objects) | |
| SPACE | pause | pause |
| X | | jump (the game's own jump arc: A button in the original) |
| Z (hold) + direction | | stretch toward the held direction (8-way, slowly elongating via a transform of the normal sprite), release to launch; bounces off walls (stretch shape/numbers are from a description, not the ROM) |
| G | | next background |
| F2 | switch viewer / room / leaf challenge | same |
| ESC | quit | quit |

Headless screenshot (handy over SSH): `RSPC_SHOT=out.png RSPC_FRAMES=60 RSPC_MODE=room python main.py`

## Saving sprites
```bash
python main.py export sl_data                  # one pack
python main.py export sl_data my_output 0      # pack, output dir, palette bank
python main.py export all                      # every pack in the ROM (~170 MB)
```
Output goes to `.cache/export/<pack>/set_NNN/` (or your output dir):

* `frame_NNN.png` - every frame, cropped, transparent background
* `anim_NNN.gif` - every animation with the game's frame timings (one shared canvas per set, so
  the sprite doesn't jump around). Animations that hold their last frame stop there.

Menu/item "tile-grid" banks (e.g. `alchemy_data`) export as PNG frames only. Pack names are the
file names in the ROM; `python main.py ls` lists them and `python main.py probe NAME` shows a
pack's entries. Palette banks differ per sprite - try `export PACK out 1`, `2`, ... for recolours.

Contact sheets (all frames of every sprite set on one image) go to `.cache/frames`:
```bash
python main.py frames bos_denden
```

## Inspecting the room and its collision data yourself
The default room in the pygame "Room" mode is **story stage 40** (118x64 tiles; `bg_data` entries: tiles 21,
palette 22, terrain 23, map 24).
```bash
python main.py stages story                                  # list all stages (ids, sizes, entries)
python main.py stages render 40 story room40.png --plain     # the room with NO collision highlighting
python main.py stages terrain 40 story out/room40_terrain    # plain.png + every terrain plane as colour-coded
                                                             #   value maps (terrainN_values.png) and overlays
python main.py stages export story out/stages                # every story stage, plain, as <mode>_<id>_<w>x<h>.png
```
`terrain0/1/2_*` are the three planes of the stage's terrain entry; the printout lists the distinct cell values
in each (e.g. stage 40 plane 0: 0x00 0x03..0x0f 0x18..0x1b 0x20 0x25 0x28 0x2b 0x2c; plane 1 = floor material
0x10..0x13 / 0xe0..0xef; plane 2 = 0x00 0x02..0x0f 0x40..0x46 0x60..0x66). The engine currently treats only
plane-0 value 0x08 as solid - that is a visual match, not decoded from the game, so it can be wrong for ledges,
machines and slopes. The ARM9's own terrain lookups read planes 1 and 2 (floor type / layer), see `docs/arm9_notes.md`.

## Exporting all sprite data (to `.cache/export` or a folder you choose)
```bash
python main.py export all                    # everything -> .cache/export/<pack>/set_NNN/  (PNG frames + GIF per animation, ~170 MB)
python main.py export all out/sprites        # same, into out/sprites
python main.py export all out/sprites --no-gif   # PNG frames only: much faster and smaller
python main.py export "npc*" out/sprites     # a family of packs
python main.py frames sl_data                # one contact sheet per sprite set -> .cache/frames
```
Packs are listed with `python main.py ls`. Tile-grid packs (menus, items) export frames only.

## Palettes the game builds elsewhere (toys, items, effects)
About 75 sprite packs (`toy_*`, `eng_*`...) carry **no palette**: their objects use OAM palette banks 12, 13 and 14, which the game fills
at run time with a palette that is **different for each object** (the same bank number holds different colours in different packs).
Those palettes are not stored as plain data in the ROM that I could find, so they are harvested from reference renders and stored in
`rspc/data/palette_overrides.json` (pack -> bank -> 16 colours, raw 5-bit values). 35 packs are covered so far; any other palette-less
pack draws in a grey ramp (shape visible, colours missing).

Harvest more from a sprite sheet (like a ripped item sheet; flat background colour, flat transparency colour, each sprite in order not required):
```bash
python main.py sheetpal items_sheet.png            # match every sprite on the sheet to a ROM frame, report what it learned
python main.py sheetpal items_sheet.png --save     # ...and store the palettes (one per pack and bank)
python main.py sheetpal sheet.png --bg 59,120,121 --transparent 228,57,211   # name the colours if auto-detection is wrong
```
Sprites are matched to the ROM's frames by silhouette (and each palette index has to map to one colour), so no palette strips are needed,
though they do no harm. For a single object use `fitpal` (it also copes with zoomed references):
```bash
python main.py fitpal toy_bottle bottle_reference.png [--bank 12] [--scale 9] [--save]
```
Re-run the export afterwards (`python main.py export "toy_*" out/items`) to get the colours.

## Exporting tanks and tank backgrounds

**All tank sprites** (every `tank_XX.bin`, plus the extra `tank_97/98/99` and `vs_tank`):
```bash
python main.py export "tank_*" out/tanks          # every tank -> out/tanks/tank_XX/set_NNN/frame_NNN.png + anim_NNN.gif
python main.py export vs_tank out/tanks           # the versus-mode tanks
python main.py export tank_00 out/tanks           # a single tank
```
Quote the pattern so your shell doesn't expand it. Each tank has two sets: `set_000` is the intact tank
and `set_002` the damaged one. PNGs and GIFs have true transparency (no matte colour). Recolour with the
third argument, e.g. `python main.py export "tank_*" out/tanks 1` for the next palette variant.

**Tank battle backgrounds / arenas** (the versus-mode stages, whose maps live in `stage_bg.bin`):
```bash
python main.py stages versus                      # list them: id, size, layers, pack entries
python main.py stages export versus out/tank_bgs  # every arena as one PNG (all layers composited)
python main.py stages render 0 versus arena0.png  # one arena, with solid terrain cells tinted red
```
Story-mode rooms/stages work the same way (`story` instead of `versus`, or `all` for both).

**Other backgrounds** (title screens, hangar, UI backdrops...):
```bash
python main.py bg hangar_data                     # every tiles+palette+map group in a pack -> .cache/bg
python main.py bg stage_bg
```

## Saving backgrounds (all of them)
```bash
python main.py bg all out/backgrounds          # every tiles+palette+map group of every pack (~520 PNGs, ~11 MB)
python main.py bg "optitle*" out/title         # a family of packs (quote the pattern)
python main.py stages export all out/stages    # every story + versus stage, layers composited at exact size
python main.py stages layers 33 versus out/layers33   # one PNG per layer + combined + combined_without_layerN (see docs/backgrounds_and_layers.md)
```
Files land in `out/backgrounds/<pack>/<pack>_<tiles-entry>_map<entry>_w<width>.png`. Maps in raw packs have
no stored size, so the width is detected; `stages export` uses the game's own stage table and is exact.

## Saving backgrounds (one pack / by hand)
```bash
python main.py bg bg_data                        # every tiles+palette+map group -> .cache/bg
python main.py bg bg_data 7 6 9                  # PACK PAL_IDX TILES_IDX [MAP_IDX] [WIDTH]
```

## Other tools
| Command | Purpose |
|---------|---------|
| `ls`, `probe [name]`, `scan`, `dump [dir]` | browse / dump the ROM filesystem and packs |
| `oam PACK TILES_IDX FRAME...` | decoded OAM entries of a sprite frame |
| `anim PACK ANIM_IDX [ID...]` | animation scripts (frame x duration) |
| `actors [pack]` | the game's 252 actor types: pack, HP, gravity, hit box, handler addresses (`actors sl_data` = Rocket) |
| `arm dis ADDR [N]`, `arm func ADDR`, `arm xrefs ADDR`, `arm callers ADDR`, `arm strings [REGEX]` | read the ARM9 code (capstone) |
| `hex PACK IDX [OFFSET] [LINES]` | hex dump of a pack entry |

## Tests
```bash
python -m unittest tests.test_physics    # no ROM needed
```

## Roadmap
See `TASKS.md` for everything a good port still needs.

## What is real and what is a guess
See `docs/arm9_notes.md`. In short: sprite/animation formats, the animation ticker, the draw
routine's rules and the affine matrix math come from the ARM9 code; Rocket's action-to-animation
mapping and movement values are **inferred**, not yet traced.

## Layout
```
main.py            entry point
rspc/cli.py        ROM tools (export, bg, frames, arm, ...)
rspc/rom/          nds, compress, pack/narc, bgdata (tiles+maps), sprite (banks + animator)
rspc/arm/dis.py    ARM9 loader / disassembler helpers
rspc/engine/       pygame viewer, room scene, Rocket
docs/arm9_notes.md reverse-engineering notes
```
