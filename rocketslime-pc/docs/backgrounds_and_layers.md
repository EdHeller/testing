# Background layers, combined export, and the leaf challenge (measured from DeSmuME saves)

## Exporting the combined background the right way
A stage/arena is up to four hardware BG layers (text BGs, 4bpp, tile+palette+map from `stage_bg.bin` / the story packs). The game draws them in
priority order (lower BGnCNT priority value on top; same priority: lower BG number on top) with colour 0 transparent. `stages export` /
`stages render` composite the layers in the stage table's order, which is the same thing for every stage checked (the versus arena 33 matches the
Game1 savestate's main screen pixel for pixel).

```bash
python3 main.py stages versus                         # list arenas (id, size, layers)
python3 main.py stages export versus out/arenas       # every arena, all layers combined -> versus_<id>_<w>x<h>.png
python3 main.py stages export story out/rooms         # every story room, combined
python3 main.py stages render 33 versus arena33.png --plain      # one stage, no collision tint
python3 main.py stages layers 33 versus out/arena33_layers       # NEW: layerN_bgM.png for each layer + combined.png
                                                                 #      + combined_without_layerN.png (toggle a layer off)
python3 main.py stages terrain 33 versus out/arena33_terrain     # plain.png + terrain planes (collision), only for study
```
Use `--plain` (render) or `export` (always plain) for clean art. Sprites (OBJ) are not part of the background - export them with `export`.

## What the saves show (state files parsed from DeSmuME 0.9.13 dumps; registers in the `9REG` block, palette `VMEM`, VRAM `LCDM`)
**Layers.dst, main engine** (a "Big Daddy" dialogue scene, DISPCNT mode 0, BG0-3 all on):
* BG0 (prio 3, 512x256): the ground - path, grass, house corner.
* **BG1 (prio 2, 512x256): the ground decals - tree stumps, craters, fallen logs, scratches.** Switching BG1 off leaves a clean ground; the dialogue box,
  the boulders and the canopy are untouched.
* BG3 (prio 1): foreground - tree canopy at the top edge and the boulders at the bottom.
* BG2 (prio 0, 256x256): the dialogue box and text.
**Layers.dst, sub engine** (map screen): BG0 = slime-face wallpaper, BG1 = HUD frame ("0 slimes", "0 G", panel), BG2 = the minimap picture, BG3 empty.
**Game1.dst, main engine** (leaf challenge, versus arena 33, BG0-2 on): BG0 (prio 3) = lawn/walls/hedge with the sparse base leaves, BG1 (prio 2) = the
leaf pile (this is the layer that gets cleared), BG2 empty. **Sub engine**: BG0 = the cream/blue arrow wallpaper, BG1 = the Elasto-Blast instruction sheets.

## The leaf challenge ("Stretch 'n' Shoot Sweepstakes", Hooly's record 60 s) - what happens when you Elasto-Blast through the leaves
Reproduced in DeSmuME 0.9.12 by playing the intro: after the control tutorial the game shows the sign "Beat Hooly's record of 60 seconds!", then START!.
* The leaves are **background tiles, not sprites**. The arena is split into 16x16 px cells (2x2 tiles). While Rocket is in the fly state (5) and moves into
  a new cell (about every 1-2 frames at his 8-11 px/frame), the game rewrites that cell **in the same frame**:
  - BG0 (ground) 2x2 tiles -> the bare-dirt tile `0x51e2` (every now and then the variant `0x5242`, ~1 cell in 8),
  - BG1 (leaves) 2x2 tiles -> `0` (transparent), so the dirt shows through.
  The cleared cell sits slightly behind Rocket's head; the result is a clean diagonal trail as wide as one cell.
* Rocket's own dash is the normal one (burst, fly 8.. frames, wall bounce with the 15-frame freeze, ...).
* On top of the tile changes the game spawns small particle sprites (16x16, shape 0 size 1, palette bank 12, tiles `0x9e/0x9f/0xa0`) that drift slowly away from the
  cleared cells - the red loose leaves you see flying - and white dust puffs that travel with Rocket's head.
* **Which tiles change (measured on 8 dashes):** only BG0 tiles from the 4x4-tile leaf-bed texture (ids `0x340-0x343, 0x360-0x363, 0x380-0x383, 0x3A0-0x3A3`) become
  dirt (`0x51e2`; about 1 in 13 `0x5241`/`0x5242`); grass, walls and hedge are never touched. BG1 cells sit on the odd tile grid, BG0 cells on the even one.
* **Which tiles - the exact rule** (ARM9 `0x020c434c`, the dash's per-frame terrain effect; confirmed against 12 recorded dashes, 34/34 spawn frames and 55/55 changed background cells):
  the leaf bed is marked in the stage's terrain plane 1 as value **0x40**, on a checkerboard of 8-px tiles (x + y even; 61 tiles in arena 33). Every frame Rocket is in the fly state (state 5 - the slow-down and
  the return legs included; not the burst, not the wall pause) and below 4 px, the game takes the 8-px tile under his position **of the previous frame** and examines it and its four neighbours (offsets table
  `0x0212e3cc`: (0,-1) (-1,0) (0,0) (1,0) (0,1)). Each tile with 0x40 is cleared (terrain -> 0, so once only): an even/even tile repaints the 2x2 ground cell at that tile (BG0 -> dirt), an odd/odd tile blanks the
  2x2 leaf cell (BG1 -> 0). The tile rewrite shows up one frame later. **If at least one tile was cleared, exactly one loose leaf is spawned (effect type 0x10, init `0x020c368c`) and sound 0x99 plays** - so a path
  produces roughly one leaf per frame of travel, never one per tile (a frame that clears 4 tiles still spawns one, and a frame that only clears a BG0 cell spawns one too).
* **Loose leaf priority.** The leaf's draw tail sets its OBJ priority from its height: above 16 px (z > 0x1000) priority 1 (in front of Rocket, who is priority 2), at or below 16 px priority 2 (ties with Rocket, ordered by
  OAM index). The game never skips a leaf's draw call (checked frame by frame), so what looks like flicker is: the single-leaf <-> bundle frame swap while gliding (frame = 0 if angle > 0x80), the priority change at 16 px,
  overlap with other leaves / dust, and **the landing blink** below.
* **Landing blink (the flicker).** A landed leaf slides, then at |vx|,|vy| < 2 (ARM `0x020c3558`) it is flagged for deletion and a pool entry (spawn `0x02017a8c`, sprite set `efc_data[156]`, priority 1, in front of Rocket) is created at its position with
  **anim 3 (frame 64, single leaf) if the leaf's drawn frame was 0, anim 4 (frame 65) if it was the three-leaf bundle - so a bundle becomes a single leaf**. The script alternates (shown, blank frame 19) with durations
  6,2,6,2,4,3,3,3,2,3,2 ticks (the first shown step has 5 draws because the entry is already ticked in the frame it is created), then the entry frees itself: 36 frames, 5 visible blinks, last ones shorter. The leaf itself still draws on
  its removal frame. There is no RNG in it (measured: 5 of 5 blinks recorded over 18 dashes had the identical 36-frame sequence; nothing found that shortens or lengthens it - the pool is a 80-entry ring, but at most ~10 entries are alive at once, so no overwrite): the "random" look comes from the landing/slide times. Replayed against 3 recorded blinks (tests/data_blink_trace.json). Port: `Blink` in `rspc/engine/leaves.py`.
* Port: `rspc/engine/leaves.py` (`LeafField`), engine mode F2 -> leaf challenge (HUD: leaves left, time, record 1:00.00). The loose-leaf sprites are placeholder dots; the real
  ones are 16x16 OBJs (tiles `0x9e-0xa0`, palette bank 12) drifting ~0.5 px/frame and have not been matched to a sprite bank yet.
* Not traced: the particle spawn/velocity rules of the real game, the exact timer/score logic, the START!/result screens.

## Leaf and dust particles - exact rules (read from the ARM9 code, replayed against the real game)
Leaves are 0x74-byte records in the pool at `0x0213f060`; the handler is `0x020c3028` (init `0x020c368c`). A leaf's body starts at record+0x48 (x, y, vx, vy, vz, z, gravity, angle byte at +0x66,
signed speed byte at +0x68) and its control fields (phase, type, drawn frame, angle step, counter, accel) sit just past the record, i.e. in the *next* record's header area. Everything is 24.8 integer maths.
* **Sprites.** Bank `efc_data[157]` with tile blob 156 (`assets.TILE_FIX`): the drawn frame number is a per-leaf byte. **Frame 0 = a single leaf, frame 1 = the three-leaf bundle, frames 2-3 = bigger bundles**
  (frames 64-67 are single-tile variants used by a blink animation I wrongly used before). The byte starts random 0..3; while gliding it is rewritten every frame to **0 when the swing angle > 0x80, else 1** -
  that is the "flicker" between the single leaf and the bundle (the swing speed is random, so the timing differs per leaf).
* **Spawn** (one per cleared leaf cell): x += (8 - rand&15) px, y -= (8 - rand&15) px, vz = 0x100 + rand&0xff, gravity = 8 + rand&3, z = 0x100, frame = rand&3, angle = rand byte, speed = 4 + rand&3,
  angle step = +-(rand&7); (vx, vy) = walking-velocity formula for the dash direction (64 x speed per axis, x8/10 if diagonal -> 204/256/307/358); accel = -(v >> 5) per axis.
* **Phase 0, toss:** `if vz < 0: counter = 2, phase 2`. Else `if z > 0x800: angle += step; z += sin[angle] >> 2`; `z += vz; vz -= g`; if the terrain under (x+vx, y+vy) is blocked `vx = -vx; vy = -vy`;
  `vx += accx; vy += accy; x += vx; y += vy`.
* **Phase 2, hang:** counter counts down 2, 1, 0 (3 frames), then glide set-up: speed = (rand&3) - 2 (0 becomes +-1), vy = (rand&3) + 4, phase 1.
* **Phase 1, glide:** `angle += speed; vx = sin[angle]` (sin table at `0x02120884`, 256 = 1 px); blocked terrain zeroes vx; `x += vx`; `vz += vy` if angle bit 6 is set else `vz -= vy`; frame = 0/1 by the angle; `vz -= 1; z += vz`;
  when z <= 0 the leaf has landed: z = 0, phase 3. (A leaf with type != 0 instead paints leaf tiles back into the background around its landing cell via `0x020c2f4c`; not seen in this challenge.)
* **Phase 3, slide / removal:** every 4th game frame `vx >>= 1; vy >>= 1`; `x += vx; y += vy`; when |vx| < 2 and |vy| < 2 the removal flag (`+0x70` bit 0) is set and the game spawns effect 0x15 at the leaf (assumed to be the small dust puff).
  Leaves live roughly 100-310 frames in total.
* **Dust puff = `efc_data[12]`:** anim 0 (small, 17 frames) every 2nd frame while dashing, anim 3 (big, 33 frames) at the release and at each wall hit; the puffs do not move.
* **Verification:** `tests/test_leaf_exact.py` replays four leaves recorded from the real game and compares x, y, z, vx, vz, phase and drawn frame on every frame (toss -> hang -> glide -> landing -> slide);
  a longer recording of seven leaves (330 frames) matched with no mismatch and the port removed each leaf on exactly the frame the game set its removal flag.
* **Not verified:** the exact RNG sequence (the port uses Python's), what effect 0x15 looks like, and leaves of type != 0.

## The broken flute (Level0.dst, the "But it seems to be broken! It's..." scene)
`toy_yusha_fue.bin` ("hero's flute", 2 frames, 32x32 OBJ, palette = the shared bank 12): **frame 0 = the intact flute, frame 1 = the broken flute** (snapped mouthpiece and a spark) - it is frame 1 that the save shows
(tile data matches byte for byte; the same tiles also sit in `obj_shido.bin[2]`). Export: `python3 main.py export toy_yusha_fue out/flute`.

## Water ripples (save `water.dst`, versus stage 66, ARM9 0x020c434c / 0x020c4184)
* Water = bit 6 (0x40) of the **collision plane** (terrain plane 0, bit 3 = solid; 506 cells in stage 66). The leaf bed is value 0x40 in plane 1; the two planes are read by different helpers (0x0202b6b4 -> plane 0 pointer, 0x0202b578/0x0202b5d8 -> plane 1 value).
* **Rocket**: only while walking (his update calls `0x020c434c(8)` when 0x0203781c reports walking; idle, hop, charge and dash make none). Every frame: if plane 1 at his tile is 0x40 (leaf bed) and `counter & 15 == 0` an
  extra loose leaf is thrown (effect 0x10); if `counter & 31 == 0` (a **fixed 32-frame interval**, so walking at 1.5 px/frame leaves a ripple every 48 px) and the cell under him has bit 6 and plane 1 is not in 0x60..0x63, a ripple is spawned at his exact position
  (the position of the frame before his move) and sound 0x99 plays. Replayed: 6/6, 1/1, 1/1 spawns (right, left, up) with frames and 24.8 positions exact (tests/test_water.py).
* **The ripple** = pool entry (spawn 0x02017a8c, type 7, sprite set efc_data[14], anim 0): frames 1..12 four ticks each (first one 3) then frame 0 for 6 ticks = 53 frames, expanding ring 8 -> 28 px. Colour: the ROM bank draws dark; the game shows white on this stage (stage palette row, not identified - the port tints it white).
* **Carts** (actor type 4, the shared toy handler 0x0208f8f8; carts roll through the puddle at 1 px/frame, speed byte 4): at state 0, over a water cell and speed != 0x18, `rand & 15 == 0` -> **random, about one frame in 16**, a ripple at
  (x + 0x400 - (rand & 0x7ff), y + (rand & 0xfff)) in 24.8 units (+-4 px sideways, 0..16 px below). Measured gaps in the game: 16, 32, 62, 2, 35, 17, 14, 23, 1, 20 ... so it is NOT a fixed interval. If the cart's speed byte is 0x18 the handler instead (every 2nd frame, predicted cell water)
  calls 0x0208f0e4 for bigger splashes (effects 0x1a and type 7 anim 0/4 spread by direction) - not ported, I never saw a cart reach that speed. The cart handler's spawn-in puff (type 2 anim 3, efc_data[12]) comes from state 3 at the stage's cart spawns.
* The game's RNG (0x02019b28): `state = state * 0x6c078965 + 7`, result `(state >> 16 & 0xffff) | (state & 0x7fff) << 16`; replayed 90/90.
* Test it: `python main.py water` (stage 66, Rocket starts on the puddle, a cart rolls left along the rail with its trail; the camera follows Rocket).
