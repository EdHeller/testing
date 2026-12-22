# ARM9 notes (Rocket Slime USA, ADQE)

ARM9 is **not compressed**; it loads at `0x02000000` (header 0x28), entry `0x02000800`, no overlays.
`python main.py arm dis|func|xrefs|callers|strings ...` wraps capstone for poking around.
Code is ARM state. Files are referenced by name strings at `0x02121a80+` (sprite packs) and
`0x0212bd9c+` (UI/bg packs).

## Sprite object  (struct, `r0` in all the routines below)
| off | meaning |
|-----|---------|
| 0x00 | ptr to sprite bank (blob + 4, i.e. the frame-offset table) |
| 0x04 | ptr to current animation step `(frame u16, duration u16)` |
| 0x08 | ptr to tile data |
| 0x0e | current frame (u8) |
| 0x0f | current step index (u8) |
| 0x10 | frames left in step (u8) |
| 0x11 | affine matrix index, `-1` = none (s8) |
| 0x12 | screen/visibility id (s16); `0x7fff` = always draw |
| 0x14 | flags: bits0-1 OBJ priority, bits2-5 palette, 12-13 OBJ mode, 15/16 mosaic, bit17 "looped", bits18-25 step count (0 = frozen) |

## Routines
* `0x0201b1f0` **SetAnim(obj, id)** – `section = blob + seq_off`; `u16 table = section + 2`;
  `anim = table + (table[id] & ~1)`; count = `u16[anim+4] & 0xff`; first step at `anim+6`.
  Ids are 0-based. Sets frame/duration from step 0, step index 0, count into flags.
* `0x0201a800` **Tick(obj)** – per 60 Hz frame: if count==0 return; `left -= 1`; if still >0 return;
  `idx += 1`; if `idx == count` { `idx = 0`; flags bit17 = 1 } else bit17 = 0; load `(frame, dur)`
  from step `idx`; **if `dur == 0` the count is cleared** – the animation holds that frame forever.
  (5,305 of 11,505 scripts in the ROM end in such a hold step.) Ported in `rspc/rom/sprite.py::Animator`.
* `0x0201ac50` **Draw(obj, frame, x, y)** – reads `u16 bank[frame*2]` (`& ~1`) → frame, `nobjs = u16 & 0xff`,
  then 6-byte OAM entries `(a0, a1, a2)`.
  * culls by `obj[0x12]` vs the current screen id (`[0x0213b01c]+0x2c`),
  * **tile data is copied per object** from `tiles + ((a2 & 0x3ff) << 7)` – i.e. tile numbers are in
    **128-byte units** – into OBJ VRAM (`0x06400000` main / `0x06600000` sub), `w*h/64` tiles, minimum 4,
    with size tables at `0x02120b10` (width in tiles) and `0x02120b1c` (height) indexed by shape/size,
  * a2 palette **2 means "this sprite's palette"** and is replaced by `obj[0x14]` bits2-5
    (also if flag bit15 is set); other banks are used as-is,
  * priority / mode come from the object flags; affine index in a1 comes from `obj[0x11]`,
    and a0 gets `|0x300` (affine + double size) when it is not -1,
  * position = obj origin + signed 9-bit x / signed 8-bit y; objects entirely off screen
    (x < -32, x ≥ 288, y < 0 or > 192 after size) are skipped.
* `0x0201a6dc` **SetAffine(idx, sx, sy, angle)** – writes PA..PD into the OAM shadow
  (`[0x0213b01c]+0x10c0+idx*8`): `PA=cos/sx, PB=sin/sx, PC=-sin/sy, PD=cos/sy` in 8.8 fixed point,
  sine table of 320 s16 entries at `0x02120884` (256 steps/turn, 256 = 1.0), helper `0x02019aec` =
  `0x10000/x`, `0x02019b10` = `a*b/256`. Ported as `sprite.affine_matrix`.
* `0x0201989c` is early init (clears OAM `0x07000000`, palette RAM, VRAM) – a good start for tracing boot.

## Data formats these confirm
* Sprite bank: `u16 seq_off, u16 nframes, u16 frame_off[]` | frames `u16 nobjs, 6-byte OAMs` |
  at `seq_off`: `u16 nanims, u16 anim_off[]` (relative to `&anim_off[0]`) | anim `u16, u16, u16 nsteps, (frame,dur)*`.
* Tile-grid banks (`alchemy_data`, `pause_data`…): `u16 n, u16 off[n]` (absolute) | `u8 w, u8 h, u16 entries[w*h]`.
* `bg_data`: groups of `[IS-ACG03 tiles][16-bank palette][IS-ASC03 maps | u16 tilemap pairs][3-plane attribute grid]`.

## Player actions (engine) -- what is known vs inferred
* Known (ARM): how animations *play* (SetAnim/Tick above), affine matrix math.
* **Inferred, not yet traced**: which `sl_data.bin` sprite set/animation the game picks per action.
  Tracing callers of `SetAnim` (`arm callers 0x201b1f0`) found the biggest caller `0x020cc3e4` is HUD
  layout, not the player; the player logic is elsewhere. Current mapping, from the art:
  set0 `sl_data[1]` walk (anims 0-7 = 8 facings, 0=up clockwise; 8-15 flattened variant),
  set1 `[3]` rolling ball, set2 `[5]` flat splat, set3 `[7]` bent, set7 `[15]` stretch (0-7 tube,
  8-15 round "fully stretched", 16-31 gold-outlined), set8 `[17]` blast burst.
* Movement speeds/charge times in `rspc/engine/player.py::Rocket` are tuning guesses.

## Player-code trail (in progress)
* Input: `0x0201756c` reads `REG_KEYINPUT` (0x04000130) and stores held keys at `[[0x0213b020]+0xac]`
  and newly-pressed keys at `+0xae` (active-high after the `eor 0x2fff`).
* `0x020d6bc8` (2641 words, called once from `0x02036324`) reads `+0xae`, calls SetAnim 8x and
  dispatches on a state byte at `[[0x0213b020]+0xb6]` (`state - 0xc0`, 41-entry jump table). This is
  the best lead for the real player/actor state machine; not yet decoded.

## Terrain grids / minimaps (hypothesis, partly checked)
* `bg_data` attribute entries (e.g. entry 8, 22656 B) = 3 stacked planes of 118x64 bytes (a cell is
  8 px wide x 16 px tall on the 118x128 tilemap). Plane 0 is 0/8/32...: 0 = open floor, 8 = solid
  (outlines the room exactly); planes 1-2 look like terrain/object types.
* `minimaps_data.bin` groups are `[tiles][3-plane u8 grid = 3*6120 cells][u16 tilemap (6120 =
  90x68)][4-bank palette]`, i.e. the same grid kind sits next to a minimap tilemap, so these planes
  are probably the data the map screen is drawn from. The minimap tilemap does not render sensibly
  with plain 4bpp tiles yet (tile format unconfirmed).

## Collision (implemented)
Plane 0 of a bg group's terrain grid, value 8 = solid (everything else walkable); verified by overlaying
it on rooms (walls, pipes, cannons solid; floors, stairs open). `Assets.collision` -> `Collision.solid(x, y)`;
Rocket uses a +-5 px box at its feet, per-axis movement. Other values (11-13, 15, 40...) look like slope /
edge cells and are currently treated as walkable.

## OBJ palette rules (as implemented; ARM-confirmed part vs inferred part)
* ARM9 Draw (0x0201ac50): OAM palette 2 (or object flag bit15) is replaced by the object's palette number;
  every other bank is used as-is (hardware OBJ palette slot).
* Inferred from the data: a pack's palette is a set of **colour variants** for slot 2 (obj_ikke: grey, pink,
  orange, blue, dark, white, green); other banks a sprite uses outside the pack palette (obj_ikke's tail uses
  bank 14) are a second slot holding the same variant. Sprites that never use bank 2 (tanks: banks 3,4,6,7)
  have palettes loaded back to back from their lowest bank; verified by rendering a complete tank.
* Colour indices 2-4 are the same in all variants of obj_ikke (yellow/orange/red), so those accents stay
  red/orange in every variant. If the tail should be fully grey, bank 14 is a global palette we don't have.

## Stage table and actor physics (found this round)
* `0x0202ac70(id)` -> stage record = `table + 14*id` (table 0x0212a9f0 story, 0x021281f4 versus, chosen by [0x0213af88]==2).
  Record: `u16 w, u16 h, u8 flags, u8 type, s16 tiles, s16 pal, u16 terrain, u16 map`; indices are bg_data entries (story) or
  stage_bg entries (versus). The map entry holds up to 3 layers of w*h u16 back to back (flags bit 0..2); the terrain entry
  holds 3 planes of w*h bytes, one cell = one 8x8 tile. `0x0202bedc` (LoadSection) does the loading. Parsed in `rspc/rom/stages.py`.
* Terrain lookup: `0x0202b578(cx, cy, layer)` and `0x0202b5d8(x_fx, y_fx, layer)` (24.8 -> cell = >>11); 0xff outside. Plane pointer =
  `[ctx+0x10+4*max(layer,0)]`, so layers 0/1 read plane 1 and 2/3 plane 2. Callers compare codes like 0x60-0x63, 0xa0/0xa1/0xa8,
  0xf0/0xf1/0xf6 (hazards/special floors - not decoded yet). Collision tests sample ONE point (actor origin + velocity).
* Actor struct (24.8 fixed): +0 x, +4 y, +8 vx, +0xc vy, +0x10 vz, +0x14 z, +0x1e angle, +0x1f dir 0..7, +0x23 terrain layer.
  `0x0203752c` move, `0x02037654` velocity from direction (diagonals *8/10), `0x02037550` approach, `0x02084c78` ballistic
  z/bounce (gravity bytes at 0x02126c98 = 80,72,64,80,42,36,24,40...). `[0x0213b00c]` = main actor, `[0x0213b020]` = game ctx
  (state byte +0xb6, sprite objects at +0x2c / +0x44, input at +0xac/+0xae).

## CORRECTION - the state machine at 0x02074310 is the CACTUS enemy, not the player
(Everything under the next heading described `0x02074310`; it is the third handler of types 46/124, `obj_saboten`/`obj_saboten2`.
Rocket's real handlers are listed in the actor-type section below. The vz = 0x300 jump constant happens to be shared.)

## (old) state machine at 0x02074310 - belongs to obj_saboten
`0x02074310` (referenced from pointer tables at 0x021232a0 / 0x02124758, so it is an actor update handler) switches on the
state byte `[ctx+0xb6]` (0..14; jump table at 0x02074330). Button state: `[ctx+0xae]` = newly pressed, `[ctx+0xac]` = held,
bit0 = A, bit1 = B, bit2 = Select/third button.
* state 0 (0x0207436c) idle/ground: **A pressed -> state 1, actor.vz = 0x300** (jump). B pressed -> state 2, vz = 0x100.
  third button -> state 6 (also sets timers at ctx+0xe0/0xe2). Mode byte [0x0213af88]==4 changes some branches.
* state 1 (0x02074530): calls `0x0206b3b4` (jump physics) every frame, B -> state 5.
* `0x0206b3b4`: `z += vz; vz -= gravity(actor+0x18)`; reads the d-pad direction via `0x02032474(actor, 0)` into actor+0x1f;
  applies movement (`0x0203781c` / `0x02037984`); when `z <= 0` -> z = 0, state = 0 (landed).
* state 2 (0x0207457c): same arc, then returns to state 3 with a random 1-step turn of the facing (uses RNG `0x02019b6c`).
Ported so far: the jump (vz 0x300, gravity 80/frame, move-then-gravity order) in `Rocket._vertical`. Not ported: the
d-pad-to-velocity helper (0x02032474 / 0x0203781c / 0x02037984), states 3-14, gravity at actor+0x18 (value not traced),
the "stretch/launch" action - this machine has no Elasto-blast in states 0-2, so launch may live in a later state.

## Stage layers use two tile blobs (verified against reference renders)
Stages whose record flags include 0x20 (all the 3-layer versus arenas) draw layer 0 from `tiles` and layers 1 and 2 from the NEXT
bg/stage_bg entry (`tiles + 1`); the palette (`pal`) is shared. Found by matching a known-good render of versus stage 5 (the castle
before/after damage): layer 0 <-> stage_bg 100, layers 1/2 <-> 101, palette 26. Implemented in `stages.Loaded.layer_tiles`.
Note: layer 0's first rows hold fire/lava-looking tiles that the original view does not show at the top of the arena; they are
probably an animation strip or are covered by the other screen - they are kept in the export.

## sl_data (Rocket) sprite sets, as confirmed by the user
set 0 `[1]` walk (8 facings x2) | set 1 `[3]` rolling ball | set 2 `[5]` **jump** (flattened body; anims 0-7 take-off, 8-15 mid-air, 16-23 landing)
set 5 `[11]` ... | set 6 `[13]` frames 18/19 = black / white oval (the shadow) | set 7 `[15]` stretch/tube forms (the charge is a transform
of the walking sprite instead, see rspc/engine/stretch.py) | set 8 `[17]` blast burst.
The community exporter "Platypet" (libSlimeExport.dll, read as strings only, not run) lists the packs it understands and has
hard-coded palette tables per sprite, which matches the observation that OAM palette numbers are resolved through tables.

## Actor system (found; this supersedes the earlier guesses)
* **Actor type table** at `0x02122658`, 252 records x 0x44 bytes (`rspc/rom/actors.py`, `main.py actors [pack]`). Each record: kind,
  pack id (-> name table `0x0212c7c8`, 170 packs), five handler pointers, hit points (+0x1e), **gravity (+0x24)**, box (+0x28..+0x2c).
* **Rocket = type 115** (`sl_data.bin`, kind 1): init `0x02081294`, **update `0x020805b8`**, collide/move `0x0207b204` (5357 words - the big one),
  HP 8, **gravity 40**, box (8, 8, 6). In `0x020805b8`: state byte `[actor+0xb6]`; state 0x40 = jump: it checks the terrain code under Rocket
  (`0x0202b5d8`; codes 0x23/0x24 skip it), sets `vz = 0x300`, plays sound 0x69, then `0x02037984`.
* Spawning: `0x02036b98(type)` (player slot) and `0x02036e1c(slot, type, ...)`; actors are 0x11c-byte structs at `0x02143b20 + slot*0x11c`;
  `[0x0213b020]` and `[0x0213b00c]` both point at the *current* actor (position fields at +0..+0x23, AI/state fields at +0x2c..+0x118; +0x98 = type record).
* `0x02018784(pack_handle, idx)` returns entry `idx` of a loaded pack; `0x02018660(type)`/`0x02018614` load a type's pack into a 0x48-slot cache at `0x02148280`.
* Sprite palettes for actors are NOT uploaded by the UI palette loaders (`0x02002800` main OBJ / `0x020027a0` sub OBJ / `0x02002860`+`0x020028c0` BG are only
  called from screen loaders with literal entry indices). The per-actor OBJ palette upload path is still unlocated; `0x0201a368` turned out to be the OAM
  draw-list allocator, not palette code. Candidates: palette work done in the draw routines `0x0201ac50`/`0x0201a8a0` or in the type handlers.

## Measured in DeSmuME (headless, py-desmume) - the real Rocket movement
Method: start the ROM, mash A to the "Try controlling your slime!" tutorial (~5400 frames), save a state, then drive keys
and (a) sample Rocket's actor (type 115, slot 0, `0x02143b20`) every frame, (b) `memory.register_write` on the actor
to log which code writes which field. Scripts: `tools/emu_trace_*.py` (need `pip install py-desmume`, set `D`).
* **Walking**: `0x02037984(actor)` zeroes vx/vy, picks components from the direction byte `+0x1f` (0..7; 0 = up, clockwise):
  each axis is +-0x40, multiplied by the signed speed byte `+0x20` (6 on the ground, 4 in the air/hover), and
  **only when both axes are non-zero** scaled x8/10 (`*0x66666667`). So cardinal = 384 (1.5 px/frame), diagonal = 307
  (1.2 px/frame). The velocity is set directly, no acceleration. Position is integrated at `0x02034210` (x) / `0x02034224` (y).
* **Hop** (A tap, state 0 -> 1 -> 2): vz = 760 on the first frame, then each frame `z += vz; vz -= 40` (z at `+0x14`, vz `+0x10`,
  written by `0x0207c44c`/`0x0207c460`). z: 0, 760, 1480, 2160 ... peak ~7600/256 = 30 px, 35 frames in the air. Landing clears z and
  vz; state returns to 0.
* **Hover** (A again in the air, state 2 -> 3 -> 4): vz = 120 and gravity 6 for 3 frames (120, 114, 108, 102), then gravity 40 again.
  Speed byte drops 6 -> 4 and stays 4 until landing.
* **Charge** (hold A: state 1 -> 113 (0x71); the actor stands still, the d-pad sets `dir`): the stored velocity ramps
  307 -> 1448 -> 3439 -> 4344 -> 5249 -> 5792 (diagonal; cardinal tops out at 8192) over ~60 frames and the speed byte steps 8, 2, 2...
  **Release -> state 114 (0x72)**: the dash moves by that velocity and halves it every frame (5792, 2896, 1448, 724, 362 -> ~45 px at full
  charge). Hitting a wall goes to state 5 (travel at 2252 diagonal / 3188 cardinal), state 6 (15-frame pause, direction mirrored =
  the bounce flourish), then state 5 again heading back.
* Code addresses for the above: charge speed/direction at `0x0207cd40`..`0x0207cd68`, `+0x1f` set by `0x020378b4`-`0x0203792c`, the
  per-frame speed write at `0x0207b888`, terrain-dependent writes in `0x0207c0dc`..`0x0207d758` (the big collide/move routine).

### Charge dash, glow and wall bounce (DeSmuME trace, ported in `Rocket` / `Physics`)
Hold A (frame 0 = press). Frames 0-15: state 1, Rocket stands still (releasing here = hop, state 2). From frame 16 the charge state
0x71 runs and the stored power ramps: 512*(i-16) up to frame 24 (4096), then +256 every 2 frames, cap 8192 at frame 56.
On release (state 0x72) the power is halved every frame and added to the position (0, p/2, p/4, ...). A few frames later (1/3/4/5 for
power 1536/4608/7168/8192) the fly state 5 starts: constant speed S = 768 + power/8 (24.8) for T = 10..16 frames (10 + round((power-1536)/1024), cap 16),
then the speed halves each frame until < ~64 and the state returns to 0. Full charge: 31 px burst + 16 x 7 px + ~6 px = 149 px (measured 149.25).
**Glow dash**: held >= 116 frames -> S = 2816 (11 px/frame, 12.5 diagonal-scaled 0.8), T = 15.
**Wall**: blocked in state 5 -> state 6: velocity 0, 15 frames frozen with the direction mirrored (+4), +1 frame of zero velocity, then
the *remaining* fly frames in the opposite direction (the fly timer does not run while frozen), then the normal slow-down.
**Glow look**: it is a palette effect, not an animation: from hold frame ~120 OBJ palette bank 0 (Rocket's own) cycles through 4 palettes, one every
4 frames (gold outline -> pink outline/purple body -> yellow-white -> white/blue outline). Tiles and OAM do not change except the normal stretch
(affine) params. Data: `rspc/data/rocket_glow.json`; the engine draws it through virtual `pal_bank` 100..103 (`assets.glow_palette`).

### Which sprite set the game plays during the dash (SetAnim `0x0201b1f0` hooked; Rocket's object = actor+0x2c, wrapper caller `0x0203447c`)
`sl_data` indices below are the anim-bank entries (tile entry = index-1): set0 `[2]` walk, set1 `[4]` rolling ball, set2 `[6]` flat (jump), set3 `[8]` bent, set7 `[16]` stretch/tube, set8 `[18]` blast burst.
* press A: set0 id 8+dir then set2 id dir (frames 0-16, standing). Charge start (frame 17): set7 id=dir (tube).
* glow (held >= 116): set7 id 24+dir (the gold-outlined "fully stretched" group) + the palette cycle.
* release / burst (state 0x72): no change (still the set7 tube). Fly (state 5): **set1 rolling ball id=dir**; for a glow dash the first leg uses set8 (blast burst) id=dir.
* wall (state 6): **set3 bent, id = the new (mirrored) dir**, 15 frames; then set1 roll again (also for glow dashes). End: set0 walk id=dir, then id 8+dir.
* Diagonals (measured): burst 2896/1448/724/362 per axis (= power x 0.7071 halved each frame), fly 1433 per axis (= S x 0.8). A wall flips **only the blocked
  axis** (dir 1 -> 7 on the right wall, then 7 -> 5 on the top wall).
* Not understood: twice (one dash up-left, one down-left after two bounces) the dash froze for 10 frames in state 5 without a bounce and then continued the same way
  or decelerated - probably an obstacle/terrain code other than a plain wall (see the collision codes in `0x0207b204`).

### Charge visuals (SetAffine `0x0201a6dc` traced) and the 10-frame freeze
* The charging slime is ONE tube frame (set7 = `sl_data[15]` tiles / `[16]` bank, frames 28-30, a vertical 32x64 oval, anims 0-7 normal and 24-31 glow, the
  same frames for every direction) drawn through affine matrix 0 every frame by `0x0207d208`: **angle = dir*32, sx = 384 - power/64, sy = 512 - sx**
  (frame 17: 376/136 -> 256/256 at full charge; the matrix is the usual SetAffine, `Draw` ORs 0x300 into attr0 for any object with an affine index).
  So "elongating" = the tube relaxes from a short fat shape to the full 64 px tube. Release (`0x0207d2bc`, 5 frames): sx = 256 + 32*k, sy = 512 - sx
  (to 416/96), then the roll set takes over (no matrix). Frames 0-16 of the hold: set2 (flat) anim dir, no matrix.
* The glow = anim 24+dir (frame durations 1,1,2,1 instead of 2 each) + the 4-palette cycle on OBJ bank 0.
* **10-frame freeze = hit-stop.** `0x0203d36c`: if the actor-overlap test `0x0202919c(1)` hits a category-1 actor (here the tutorial signs, types 75/76,
  `toy_setumei_*`) it sets `[ctx]+0xc2 = 10`, calls `0x0202fdc0(0x65)` (sound), and the sprite flags' palette bits (`+0x40` bits 2-5) switch 0 -> 1 until
  the counter reaches 0. The dash does not advance (fly timer included) and carries on in the same direction; the other actor is pushed around by it.
  Overlap test (`0x020292a0`): same terrain layer (`+0x23`), then |dx| vs the sum of the two boxes (`+0x24`), then y/z.
* Emulator notes: the py-desmume build has no BIOS/firmware options (HLE BIOS is used); savestates from DeSmuME 0.9.13 do not load in its 0.9.12 core,
  but the state file is a zlib stream whose main RAM can be located by searching for the ARM9 image (`ram = raw[base + addr - 0x02000000]`).

### Affine (double-size) objects keep their place
The game's `Draw` (`0x0201ac50`) ORs 0x300 (affine + double-size) into attr0 for an object with an affine index **and moves the doubled box up/left by half the sprite size**
(x -= w/2, y -= h/2 of the *un-doubled* OAM size). Checked on a real charging save: the 32x64 tube (frame x -16, y -29) sits in OAM at (64, 57) as a 64x128 box, whose centre is exactly
the sprite's own centre. So the sprite stays where it is however the matrix rotates or scales it. `SpriteSet.frame` (assets.py) applies the same shift; `tests/test_affine_anchor.py` guards it
(it fails without the shift: the stretched Rocket used to slide away from his position).
