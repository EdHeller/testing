# Forewood Forest - what is known (measured on the real game with DeSmuME, ARM9 reading)

## Rooms (versus stages) and how they connect
| room | stage | size | entered from | scenes in the port |
|---|---|---|---|---|
| 0x40 | 64 | 1152 x 256 | the story | intro, box 1 (Swotsy), carry to the entrance, letter; north exit x 656..712 (terrain plane 1 value 0x10 at y 0..8) |
| 0x41 | 65 | 640 x 1088 | from 0x40 (script 0xee6, fade) at 230.6,1068 | Wiseguy/Babbo (0x795), box 2 (Stony, 0xe38), cart ride (0x1234), east exit x>=624 (plane 1 0x11) after Stony is delivered (flag 0x122) |
| 0x42 | 66 | 1088 x 688 | from 0x41 (script 0x12b7) at 13.5,474 | look-over (0x17e9, zone x 176..208 y 384..544), gate (0x13c0, zone x 592..608 y<256), rail carts |
| 0x43.. | 67.. | ? | top exit of 0x42 (x 928..968, y 0..8) behind a solid, unmovable pylon (actor class 0x2123208, 12 x 12) | not reached |

Terrain plane 1 (second plane of `Loaded.terrain`) holds: rails 0x30 up / 0x31 right / 0x32 down / 0x33 left, 0x34 end of line, 0x35 start, and the map-edge exits 0x10..0x13.
Terrain plane 0: bit 3 = solid, 0x40 = water (Rocket walks in it in the port; the real game swims - not measured).

## Chapter flags (bitmap at 0x0213b260; get 0x02025470, set 0x020254c0, clear 0x02025498)
0x119 box 1 scene seen, 0x11a box 1 opened, 0x11b Swotsy hit, 0x11c caught, 0x11d throw hint, 0x11e Swotsy gone, 0x11f letter read, 0x120 Wiseguy scene seen, 0x121 Stony out, 0x122 Stony delivered, 0x123 (set with it), 0x125 gate scene seen, 0x126 look scene seen, 0x128 level cleared (the exit to town opens). Other bits set along the way (0x2c1, 0x2c2, 0x382...) are "message seen" marks.

## Actor classes seen (class record at actor+0x98; half sizes at +0x28)
0x21244e4 Rocket; 0x2124fc8 Swotsy (type 156, g 20); 0x21252b4 Stony (type 167, g 28); 0x21228bc box (type 9, 20 x 16); 0x2122768 cart (type 4, toy_toro, 28 x 26); 0x212302c chest (toy_takara, type 37); 0x212313c apple (toy_apple, type 41); 0x2123208 pylon (type 44); 0x2122cfc / 0x212269c / 0x21226e0: invisible placeholders (state 157 / 0) removed by the look scene.

## Recording recipe (all scenes)
1. Load a save state, clear every key (a loaded state keeps stale keypad bits), poke Rocket next to the trigger (24.8 at 0x02143b20 + 0 / 4).
2. Adaptive pass: press A 20 frames after each page is typed; log text calls (0x020e0364), requests (0x020ace94), camera actor ([0x0213b00c] position).
3. emu_record_drive with the resulting plan (RSPC_VRAM=1), BLDY pass, build_story_scene (spec: pages [message, page, open, typed, press, box y], camera top-left list).

## Collision is not just plane-0 bit 3 (measured, stage 66)
Rocket poked onto the middle of 3x3 blocks of equal plane-0 values and pushed right for 14 frames (tools: tileprobe2.py style): 0x00 free (but not at 936,16), 0x10 free, 0x40 (water) free, 0x08 / 0x0a / 0x18 / 0x48 / 0x1a blocked, 0x01 and 0x11 free in some places and blocked in others. In the real game Rocket walking right from 150,432 stops at 191 (tiles 144..192 are 0x10, 200+ are the stair cells 0x12 / 0x11, then the 0x01 platform): the elevated platform is reached only by its stairs, so a per-actor terrain layer (+0x23, read by the mover 0x02033c60-0x02034000 together with terrain plane 1) decides - the port's single bit-3 test lets Rocket walk onto platforms and ledges in rooms 2 and 3. Porting the mover's layer logic is the next collision task.
Other measured facts: the unmovable pylon at 952,48 stays solid whatever hits it (8 dashes, hopping); setting flags 0x101 / 0x102 / 0x128 / 0x12f / 0x145 does not remove it; apples (toy_apple) are knockable carryables (Rocket bounces off) like Stony.

## Layers and the Results screen (found later)
Collision, ported in `Collision.blocked`: for each corner probe the byte of the actor's layer plane is read - bit 3 blocks; the low three bits are the tile height h; if h < 3 the tile blocks when h > layer (grounded; z < 8 px) or h > layer + 1 (z >= 8 px). Plane 1 codes 0x23 / 0x24 under the actor switch its layer to 1 / 0. In room 3 the 0x01 floor (the box with Mother Glooperior at 240,432) is layer 1 only.
Script 0x1867 (messages 44-46) ends with the Results board - the trip ends after this third rescue ("Slimes Saved 3, Slimes Left 14, Slimes in Town 3").

## Screenshots from the emulator
Use tools/emu_shot.py. py-desmume's display_buffer_as_rgbx() is BGRX; reading it as RGBA swaps red and blue (Rocket orange, cliffs blue). The port's own renders were always right.

## Moles (type 8, obj_mogu) - observations (room 70 state lf/room5.dst, Rocket standing at 182.5,268; traces by scratchpad/mole2.py)
- Actor fields: +0xb6 state, +0xa8 anim, +0x3a anim frame counter. Mole at 136,208 sits in state 5 / anim 4 for 1500 frames (a stationary mole, its leaf-bed handler 0x0205ed18 only reacts to the terrain under it).
- Mole at 194.5,208 (state 0, anim 0): walks 0.5 px/frame toward Rocket (y first: 208 -> 251, 90 frames), then state 1 (anim 6, ~60 frames wind-up), state 2, state 3 (rush: ~+18..25 px over ~45 frames), back to state 0 for ~50 frames, then repeats facing Rocket (x walking at 0.5.. px/frame).
- Update handler of the type: actor type table handler 2 = 0x0205f07c -> 0x0205ed18 (leaf-bed reaction, 276 bytes: switch on +0xb6 0..3). The chase/charge AI itself is in handler 4 (0x020353f4, 1700 bytes, shared with other classes) - not read yet.
- Chest (type 37) in room 65: no chest actor present in the saved state (spawned by flags / not in range); capture needs a state earlier in the room.

## Hit on a mole (DeSmuME, room 70, dash from 90,208 into the mole at 136,208; scratchpad/hit1.py)
Frame 5 after the dash starts: HP 4 -> 3, state 5/6 -> 0x80, hit-stop (+0xc2) 10 counting down to 0, flags 0x3 -> 0xb0003 (= combat.take_hit). After the hit-stop the mole is knocked away at 1.5 px/frame (384/256) in the dash direction with a lobbed height: z (24.8) 1510, 2250, 2962, 3646 ... (vz ~740 falling by 28 per frame: gravity 28/256), the same shape as carry.KNOCKED.

## Mole chase cycle (DeSmuME, 1500 frames, Rocket standing then knocked about; docs/mole_chase_trace.json = per-frame x, y, z, state, anim, dir, vx/vy/vz of the walking mole, numbers only)
* state 0 (anim 0): walks in short steps (dir byte toggles 0 / 1, 0.5 px/frame bursts, +-128/256 velocity) - along one axis at a time; the walk is NOT a straight chase: after a jump it wandered 37 px away along x and came back (it uses the game's RNG, 0x02019b6c), and it stops walking at gaps of 17, 18, 25.5 or 29 px from Rocket.
* state 1 (anim 6, wind-up): exactly 61 frames (i 144 -> 205, 213 -> 274, 304 -> 365 ...).
* state 2 (anim 6, jump): 44 frames, vz starts 512 (z 24.8, gravity 24 -> lands at frame 44), moves 25.5 px in the facing direction (vel 192/256 for the first part); Rocket in the way is hit (hit-stop 9..10 on Rocket and knock-back of ~33 px).
* state 3 (anim 6, landing): 50 frames, then state 0 for ~5 frames before the next wind-up if Rocket is still near.
* So a faithful mole needs the RNG-driven walk of the mode dispatcher 0x02060c28 / helper 0x02031f7c (not read yet); the attack cycle above is exact.

## Where the mole AI really is (found with a write hook on actor slot 9 +0xb6, lf/room5.dst, 700 frames; scratchpad/molewr.py)
The writers of the mole's state byte are at 0x0205f2a8, 0x0205f2e4, 0x0205f558, 0x0205f578: the code after the 40-byte handler 0x0205f07c, i.e. a ~3 KB state machine 0x0205f0a4 .. 0x0205fdfc (no push prologue, so the function finder does not list it): switch on actor state +0xb6 (0..15), jump table at 0x0205f0b0 (entry r0 is at 0x0205f0b4 + 4 r0; the first word 0x0205f0b0 is the out-of-range exit): state 0 (walk) -> 0x205f0f4, 1 (wind-up) -> 0x205f2bc, 2 (jump) -> 0x205f388, 3 (landing) -> 0x205f558, 4 -> 0x205f58c, 5 (burrowed) -> 0x205f5e0, 6 -> 0x205f6a8, 7 -> 0x205f734, 8 -> 0x205f7b4, 9 -> 0x205fa9c, 10 -> 0x205fb48, 11 -> 0x205fbe0, 12 -> 0x205fc50, 13 -> 0x205fcd8, 14 -> 0x205fd60, 15 -> 0x205fda0. Draft: docs/lifted/mole_state_machine_0205f0a4.py. The mode byte +0xc1 is written by the generic 0x020362f8 (680 times in 700 frames).

## Mole walk: the AI presses buttons (measured, DeSmuME lf/room5.dst, slot 9, scratchpad/mole5.py)
The mole is steered like a player: its actor struct holds a "pad" word at +0xac (held bits) and +0xae (newly pressed bits); the walk code 0x0203781c reads the high nibble of +0xac (0x40 -> direction 0, 0x50 -> 1, 0x10 -> 2, 0x90 -> 3, 0x80 -> 4, 0xa0 -> 5, 0x20 -> 6, 0x60 -> 7: stores it in +0x1f) and 0x02037984 turns +0x1f into the velocity (+-0x40 per axis, multiplied by the speed byte +0x20: 2 -> 0.5 px/frame). State 0 starts the wind-up when +0xae has bit 1 (the AI's "A" press, value 0x82 / 0x02 in the trace) - that is the trigger the port approximates with a 32 px box.
Trace of the pad word: held 0x80 (walk down) for ~37 frames, 0 for 2 frames, 0x80 again ... then 0x82 ("A") when it is in range (frame 144: the mole at 251, Rocket at 268).
The pad word is NOT written by CPU stores into the actor (a range write hook on +0xa0..+0xc0 only saw +0xb5..+0xb7): it arrives some other way (block copy / DMA from a pad table) - the AI that fills it (a "controller" for non-player actors) is still to be located; look for a table of per-actor pad words and its writers.

## Found: the enemy brain (task "AI pad writer")
The type record's +0x14 handler is the brain: the generic per-actor frame (0x02036190..) calls it before the actor's own state machine ([type+0x10], 0x0205f07c for moles). For moles the brain is 0x02060bd8 -> 0x02060434 (switch on the brain mode byte, brain struct at 0x0213afe8 = actor + 0x74: +4 pad, +6 counter, +8, +0xa mode, +0xc direction); helpers 0x0202f1f4 (direction -> pad), 0x0202f384 (wander), 0x0202f430 (press bits), 0x0202fdc0 / 0x0202fd40 (sound / effect requests gated on the camera box). Ported: rspc/engine/ai.py (pad codes, wander with the game's RNG draws, walk velocity incl. the x0.8 diagonal factor), tests/test_ai.py. Still to port: the brain's modes (0x02060434 cases at 0x20605e4, 0x20607fc, 0x2060838, 0x2060a28, 0x2060a50, 0x2060b30) that turn the target position into directions and the 'A' press.

## Enemy brain mode 0xd9 (the active one of the mole), read from 0x02060434 / 0x0202e2d8
* every frame 0x0202e2d8 steers: sub-mode (+0x11) 0 picks a direction toward the target (0x020381d4), counter (+0x1e) := 16 + (rand & 0x1f), sub 1 walks that long; when |dy| < 2 px (0x200) it turns to walk along x (direction 2 / 6) with counter 0x78 + (rand & 0x7f) (sub 3), similarly for |dx| < 2 px; sub 2 / 3 keep the direction until the counter ends; +0x10 = a blocked direction set by the collision code.
* only when (frame counter & 0x1f) == (actor slot & 0x1f): if the target is within 0x2000 (32 px) and aligned within 0x1000 (16 px) on one axis, 0x0206adec presses A -> the actor's state machine starts the wind-up. The port's trigger now has this 32-frame gate (the distance measure is still a guess).
* NOT yet ported: the walk sub-machine above with its RNG draws (needs 0x020381d4 and the blocked-direction logic), brain modes 216 (idle start, counter 60) and the others (1, 3, 6, 7, 8).

## Ported: the chase walk (ai.ChaseBrain) - verified frame by frame
tests/data/mole_brain_trace.json (DeSmuME, room 70, mole slot 9 vs a standing Rocket, frames 50..140): pad word, sub-mode and counter match every frame when the RNG state is taken from the recording (two draws: counter = 16 + (rand & 31): 37 at frame 50, 47 at frame 89 - the same numbers the port computes). MoleActor.think runs the brain, walks at 0.5 px/frame (ai.walk_velocity) and presses A with the 32-frame gate. Differences left: the 4-frame lag between the first pad press and the first movement, the blocked-direction input (collision), the other RNG consumers (which shift the draws), brain modes other than 0xd9.

## Rocket hit by a mole's jump (DeSmuME, Rocket standing at 182.5,268, mole from the north)
Contact when the mole is ~4 px away along the jump (frame 18 of the jump): Rocket HP 7 -> 6 (take_hit: state 0x80, flags 0x3000f -> 0xb000f, NO hit-stop on Rocket), thrown along the jump: 26 frames at 1.25 px/frame with a z hop (513, 985, 1417 ...), a second short hop at 0.5 px/frame (13 frames), a 4-frame slide back, state 0 after 44 frames, 37.75 px from the start. Recorded as rspc/data/rocket_knock.json (numbers); ForestRoom5.start_knock replays it and the earlier "hit-stop 9 on Rocket" guess is gone (the 9..10 frame stop in the trace was the mole's own).

## Rocket's hearts (HUD) - where they come from
In the playing field the lower screen's bottom-left hearts are OBJ sprites of win_data.bin: entry 16 (anim None / step 1, frame 2 at x 4, y 168; anim 15 at x 55, y 168 = the pulse) and entry 18 (anim 1 at x -10 / -15, y 162: the strip that slides when HP changes: frame 0 -> 1 and x -10 -> -15 in the frame Rocket is hit). Rocket HP 7 shows 3.5 hearts. Not drawn by the port yet (tools/emu_list_sprites.py gives the sprite list per frame).

Correction (heart HUD): the OAM recordings of the field (tools/emu_record_oam.py, HP 7 and HP 6) put the win_data strips (entries 15 / 17, y 146..152) on OBJ screen 1 beside the minimap panel, not under Rocket - and the hearts seen at the bottom-left of the lower screenshot are not OBJ entries of either screen in those recordings, so they are most likely drawn on a BG layer (text-style tiles). To port them: find the BG tile writes (tools/emu_record_bgvram_state.py) around the hit frame; HP 7 -> 3.5 hearts.

## Hearts: solved (pixel-exact)
The heart row is BG2 of the main engine: map rows 22 / 23, columns 0..6, tiles of cons_data.bin entry 21 (tile n = bytes n*32), palette row 1. rspc/data/hearts.json holds the map entries for Rocket HP 0..9 (poked in DeSmuME) + the palette row; rspc/engine/hud_hearts.HeartHud draws them (ForestPlay.draw and ForestRoom5.draw). Compared against emulator screenshots for HP 7 / 6 / 3: 606 opaque pixels each, 0 mismatches (5-bit colour). Max HP is 8 (4 hearts of 2 HP).

## Rocket hurt: invulnerability and death (measured, DeSmuME room 70)
* actor +0xb0 = hurt timer: 59 in the frame after the hit, -1 per frame; when the knock-back ends it is raised to 30 if lower (type value +0x52), then runs out. While it is odd the sprite is not drawn (blink); no new hit while it runs (the next hit came at timer 0, frame 383).
* HP 0 (+0xb8 poked to 1, then a mole hit): the same 43-frame knock, then states 20 -> 115 -> 117: black oval closing, GAME OVER letters, Hooly (msgdata[17] message 3, A at frame 732 of the recording), the Results board (Saved 0, Left 14, In town 3) - recorded as rspc/data/scenes/forest_gameover.json (CinematicScene, tools/build_cinematic.py from emu_record_drive RSPC_VRAM=1 + bldy_run). Not recorded: what comes after Continue.
* Rocket's hurt sprite (anim 9) is not mapped to a port sprite set yet.
