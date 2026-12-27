# TASKS - what a good Rocket Slime port needs

Legend: `[x]` done and checked, `[~]` partial / inferred (works, but not the game's real behaviour),
`[ ]` not started. "Lead" = where to start (ARM9 addresses are in `docs/arm9_notes.md`).
Everything must keep working from the user's own ROM - no game data in the repo.

## 0. Foundation / tooling
- [x] ROM load, header/filesystem (FNT/FAT), SHA-1 pinning, `--rom` option
- [x] LZ10/LZ11 decompression, pack and NARC unpacking
- [x] CLI: `ls probe scan dump hex oam anim frames bg export arm`
- [x] ARM9 loader + capstone helpers (`rspc/arm/dis.py`)
- [~] Unit tests: `tests/test_physics.py` (no ROM). Missing: format tests with tiny synthetic fixtures
- [ ] CI that runs tests without a ROM; golden-image tests for decoders run only when a ROM is present
- [ ] ARM9 function map: name/annotate functions as they are identified (a `symbols.txt` the `arm` tool reads)
- [ ] Look at the ARM7 binary (sound/touch/wifi) only as far as needed for audio - low priority
- [ ] Packaging: `pip install`-able, one-command launch, Windows/macOS/Linux notes

## 1. Asset decoding
- [x] Sprite banks (OAM frame lists + animation scripts), tile-grid banks, 128-byte tile units
- [x] Palette rules: own-palette bank 2, colour variants, back-to-back palettes for bank-2-less sprites (tanks)
- [x] Sprite transparency/alpha (tanks incl. Argonaut `tank_17` jaw; true alpha in PNG/GIF) - confirmed correct by the user
- [x] Real walk/hop/hover/charge-dash numbers measured in DeSmuME and ported (`docs/arm9_notes.md`, `Physics`)
- [x] Charge ramp, dash burst/fly/slow-down, glow dash (>=116 frames) and wall bounce (freeze, mirror, remaining frames) ported from measured data
- [x] Glow = 4-palette cycle on Rocket's palette (rocket_glow.json)
- [x] Diagonal dashes (burst x0.7071, fly x0.8), per-axis wall reflection, sprite sets per phase (burst tube / roll / bent on the wall) ported from SetAnim traces
- [x] The 10-frame freeze = hit-stop on touching a category-1 actor (`Rocket.hit_stop()`); [ ] the room still needs actors (signs/toys) that call it, and the real terrain collision test against `0x0207b204`
- [x] Charge visuals: set7 tube frame + per-frame affine (angle dir*32, sx 384-power/64), glow anim 24+dir + palette cycle, release stretch (ported from SetAffine traces)
- [x] Palette-less packs fall back to the ROM's default OBJ banks 12-14 (`ds_data.bin[0]`)
- [x] Backgrounds: IS-ACG03 tiles, IS-ASC03 maps (screen-block order), raw u16 tilemaps + width detection
- [~] Raw tilemap widths are guessed (seam-error heuristic); small overlay maps at the end of `bg_data` may be wrong.
      Lead: find the map-loading routine in the ARM9 or a size table
- [x] Multi-blob stage layers (layers 1/2 use tile entry +1 when flags&0x20) - versus arenas now match reference renders
- [x] Stage table (ARM9 0x0212a9f0 story / 0x021281f4 versus): exact map sizes, layers, pack indices (`main.py stages`)
- [~] Terrain grids: plane 0 value 8 = solid (verified). Planes 1-2 and values 11-13/15/40 undecoded
      (slopes, water, hazards, object/trigger spawns?)
- [ ] Minimap/map screen: `minimaps_data.bin` groups `[tiles][3 x 6120-cell grid][tilemap 90x68][4-bank palette]`;
      tile format unknown (not plain 4bpp). Lead: look at how the ARM9 uploads it
- [ ] Fonts (`font_data.bin`) and text/messages (`msgdata.bin`): character encoding, control codes, kerning
- [ ] Windows/frames/UI sprites (`win_data`, `frame_data`, `cons_data`, `bosshp_data`, `result_data`...)
- [ ] Affine objects: matrix math ported, but no real data found yet to verify it
- [ ] 256-colour OAM objects, OBJ priority/mode (semi-transparent, window) and mosaic
- [x] Shared OBJ bank 12 recovered from a user-supplied reference (toy_bottle / toy_goldbar match); `main.py fitpal` automates recovering more banks; global fallback in palette_overrides.json
- [x] 35 palette-less packs have harvested palettes (`sheetpal` on a ripped sheet; 187/228 sprites auto-matched). The same bank number holds a different palette per object - there is no shared bank
- [ ] ~40 palette-less packs still unknown (grey ramp) - more reference sheets, or find where the game builds these palettes (still unlocated in the ARM9)
- [~] Hard-coded palette tables: the community exporter `libSlimeExport` ships per-sprite palette tables (rocket/giga/shido/egg/cart/slimebox/denden/monban/slimedoll/rockbomb/efc...). The game maps OAM palette numbers to pack palettes through such tables, so effect/item packs (efc_data, toy_*) still come out dark or mis-coloured here. Find the ARM9 palette-load tables and replace the heuristics in `sprite.bank_base/map_bank`
- [ ] Remaining sprite-bank oddities: banks whose palette lives in another pack / a global palette
      (e.g. obj_ikke bank 14: currently same colour variant as the body)
- [ ] Stage data: where stage layouts, spawn tables, doors, warps live (`stage_bg`, `wm_stage`, `bg_data` attrs, ARM9 tables)
- [ ] World map (`wm_data`, `wm_stage`), title/opening (`optitle_data`), staff roll, ending, gdemo cutscene data
- [ ] Item/alchemy/monster/friend data tables (`alchemy_data`, `friends_data`, `mon_data`, `shop_data`, ARM9 tables)

## 2. Rendering (two-screen DS look)
- [x] Single 256x192 viewport, integer scaling, composite of bg + sprites
- [ ] Two screens (256x384 logical): top 3D/stage view, bottom touch/menu screen; layouts for both
- [ ] BG layers with real scroll/priority/blend (currently one flattened layer) and parallax from `stage_bg`
- [ ] OBJ priority vs BG layers; sprite sort order (y-sort / OAM order)
- [ ] Screen effects: fades, mosaics, window masks, flashes, screen shake
- [ ] 3D parts? (check whether the game uses the 3D engine for anything - tanks/cutscenes)
- [ ] Optional: filtering/CRT options; correct aspect ratio; fullscreen

## 3. Animation
- [x] Port of SetAnim/Tick (0x0201b1f0 / 0x0201a800): looping, hold on duration 0, wrap flag
- [x] Viewer (WASD or arrows; TAB/[ ] to browse), GIF/PNG export
- [ ] Animation events/callbacks if the ARM code has any (check the unused u16 pair in each anim header)
- [ ] Per-object x/y flip behaviour from the ARM draw routine (offset mirroring, off-screen culling rules)
- [ ] Palette cycling / palette animation effects

## 4. Player (Rocket) - physics and actions
- [x] ARM-exact primitives in `rspc/engine/actor.py` (24.8 fixed point): velocity-from-direction (diagonals x0.8), approach, ballistic z/bounce + gravity table, terrain lookup; tested
- [~] Walk, 8-way facing, stretch/charge, launch, wall bounce, splat; fixed 60 Hz step, unit tests (walk speed / launch numbers are still tuning values)
- [x] Actor type table located (0x02122658): Rocket = type 115 with handlers 0x02081294 / 0x020805b8 / 0x0207b204, gravity 40, HP 8. `main.py actors`
- [ ] **Real movement code** (now: read Rocket's 0x020805b8 and the 5357-word 0x0207b204; the old 0x02074310 lead was the cactus enemy): the actor struct is known (x,y,vx,vy,vz,z,dir,layer at 0x213b00c / 0x213af98) but the routine that turns Rocket's input into movement is not found yet. Trace the actor update in the ARM9 (leads: input at 0x0201756c -> [[0x0213b020]+0xac/0xae];
      actor state machine near 0x020d6bc8 turned out to be mode/transition logic, so look for per-actor update
      function pointers instead). Replace every tuning value in `Physics` with the game's own
- [ ] Fixed-point math (8.8) and exact integer behaviour so bounces/launch distances match the original
- [~] Stretch visual: transform of the walking sprite along the held direction, all 8 directions (`rspc/engine/stretch.py`, tests). Needs checking against the real game: max length, thinning, anchor point, and whether it needs a button besides the d-pad
- [ ] Elasto-blast details: charge direction (pull back vs aim), power curve, hit boxes, damage, knock-back
- [ ] Carrying/throwing items and enemies (stomach/mouth), eating, spitting, hold-and-throw arcs
- [~] Jump arc: vz 0x300 and gravity 40 (Rocket's type record) from the ARM, move-then-gravity order; the trigger button/conditions are not ported Next: the d-pad movement helper 0x02032474 and states 3-14 of 0x02074310
- [ ] Fall, slopes, conveyor/ice/water/spike terrain from the terrain-grid planes
- [ ] Hurt, knock-back, invincibility frames, death/respawn, HP/heart handling
- [ ] Interaction: doors, switches, pushable objects, chests, NPC talk, signs
- [x] Jump uses the flattened sprite set sl_data[5] (anims 0-7 take-off, 8-15 mid-air, 16-23 landing) and the game's black-oval shadow (sl_data[13] frame 18)
- [ ] Idle animations (look around, yawn) and special poses (the 68-anim set `sl_data[9]` etc.)
- [ ] Correct hit/collision shapes (circle vs box) and tile collision incl. diagonals

## 5. World, enemies, items
- [ ] Stage loader: tile layers + terrain grid + object/enemy placement per stage
- [ ] Actor framework mirroring the ARM9 object system (per-type update/draw/collide)
- [ ] Enemy AI per monster type (start with the 5-10 most common), spawn/respawn rules
- [ ] Items, pickups, alchemy pots, treasure chests, keys/doors, save points
- [ ] Hazards: spikes, lava, water, wind, cannons, moving platforms
- [ ] Boss fights (bos_*.bin): patterns, HP bars, phase changes, arena scripts
- [ ] Village/town hubs, NPC dialogue trees, quests, shops
- [ ] Tank battles (tank_*.bin, vs_tank.bin): ammo loading, firing, ally AI, enemy tanks, platforms
- [ ] Schleiman tank customisation, Hangar, Pleasure-town minigames, Schleiman collection (friends)
- [ ] Game flow: title -> data select -> world map -> stage -> result screen -> ending

## 6. Game systems
- [ ] Save/load (own format; optionally import real .sav)
- [ ] Inventory, party (friends) handling, stats/levels
- [ ] Script/event interpreter: cutscenes and dialogue events (0x02007c9c looked like a command reader - investigate)
- [ ] RNG compatibility (the ARM9 LCG near 0x02019b28 uses 0x6c078965) if exact behaviour matters
- [ ] Pause menu, options, difficulty, stage select, map screen, result/score screens
- [ ] Localisation hooks (USA first; other regions' ROMs optional)

## 7. Audio
- [ ] SDAT (`sound_data.sdat`, 17 MB): parse SSEQ/SBNK/SWAR/STRM, instrument banks
- [ ] Sequence player (or pre-render to wav/ogg at load time) and mixer; SFX triggering
- [ ] Streamed music loops; volume/pan; sound effect priorities
- [ ] Map game events to sound ids (ARM9 sound-command calls)

## 8. Input / platform
- [~] Keyboard: WASD/arrows, Z. Needs a full DS button map (A B X Y L R Start Select, D-pad) and rebinding
- [ ] Gamepad support; touch screen -> mouse mapping for bottom-screen UI
- [ ] Config file; per-user data directory for saves/caches
- [ ] Frame pacing at 59.8 Hz, vsync, pause on focus loss

## 9. Quality / project hygiene
- [ ] Regression screenshots of known-good sprite sheets (hash per pack, only when a ROM is present)
- [ ] Performance: sprite-frame cache is in place; profile asset load (bg_data decompress takes seconds - cache to disk)
- [ ] Documentation of formats in `docs/` (bank layout, ACG/ASC, grids) as standalone specs
- [ ] Legal: keep the repo free of game data; document that a legitimately owned ROM is required

- [x] Leaf challenge: per-cell clearing (BG0 leaf-bed tiles -> 0x51e2/0x5241/0x5242, BG1 -> 0, fitted cell rule ~95% match), timer + leaves-left HUD, placeholder particles (`rspc/engine/leaves.py`, F2 mode)
- [x] Leaf challenge particles: real leaf/dust sprites (efc_data) and the measured motion (vx/vy decay, vz gravity, blink anim, dust cadence)
- [ ] Leaf challenge: the real cell-selection code, leaf spawn offsets/RNG, START!/result screens, Hooly's record logic
- [x] `stages layers` command: per-layer + combined + combined_without_layerN PNGs
- [x] Emulator: official 0.9.13 core rebuilt with HAVE_LIBZ - compressed 0.9.13 save states now load (docs/emulator_notes.md)
- [x] Leaf sprites fixed: four real leaf shapes (efc_data tile blob 156 / bank 157), random shape flicker, toss -> hang -> glide -> rest model; broken flute = toy_yusha_fue frame 1
- [x] Leaves: exact toss/hang/glide/slide/removal rules and the frame swap (0 single leaf <-> 1 three-leaf bundle) ported from the ARM9 code and replay-tested against the real game
- [ ] Leaves: effect 0x15 (removal puff) graphic, type != 0 leaves that repaint tiles on landing (0x020c2f4c), the game's RNG (0x02019b6c)
- [x] Controls: Z (=A) alone hops on release, Z + direction (16+ frames) charges, X (=B) is the toss button and never hops (verified in DeSmuME; tests in test_physics.py)
- [x] `python main.py leaves` opens the leaf challenge directly
- [ ] Carry / toss / cart-ride mechanic: rules documented in docs/carry_mechanic.md - port as a module and replay-test against the recorded Stony traces; make Rocket.on_throw toss the carried object; Rocket's carrying sprites (state 8 etc.) not traced yet
- [x] Leaf spawn rate fixed: the exact rule (terrain 0x40 lattice, previous-frame tile + 4 neighbours, one leaf per clearing frame) replays the recorded dashes exactly (tests/test_leaves.py)
- [x] Landing flicker = the removal blink (bundle -> single leaf, 36-frame blink script from the ROM), ported as Blink and replayed against the game (tests/test_leaves.py BlinkReplayTests)
- [~] Carry port: rspc/engine/carry.py replays the recorded no-cart throws exactly (flight, first landing, bounces, rest); wall reversal, cart attach/ride, catch/knock still being replay-tested
- [~] Port every ARM routine: `python main.py`-independent catalogue in docs/arm_catalog.md (tools/arm_catalog.py): 2921 routines, 1.29 MB; registry rspc/arm/ported.py. Next: ARM->Python lifter with differential tests against the emulator
- [x] Water ripples: Rocket walking ripple exact (32-frame counter gate, collision-plane bit 6), game RNG exact, cart random trail ported; `python main.py water`
- [ ] Cart speed-0x18 big splash (0x0208f0e4), ripple palette row, per-actor ripple priority (+0x40), other actors' terrain effects (0x020c434c masks 1,2,3,4,5)
- [~] Sprite export: every OAM sprite set exports (docs/sprite_export.md); open: ~15 UI tile-grid sets (minimaps stripes, result/pause text, friends_data[71]) need the game's VRAM loader traced
- [x] Screenshot colours: DeSmuME's display buffer is BGRX (red/blue were swapped in every earlier emulator screenshot); documented, tool fixed
- [x] DS screen model (rspc/engine/ds2d.py) + ROM load plans (tools/vram_plan.py): title and file-select screens rebuilt from the player's ROM and checked against the emulator
- [x] `python main.py game`: Title (sprites from optitle_data, OBJ palette rows) -> File select -> hand-off -> Hooly's leaf challenge
- [ ] Opening: Square Enix logo, castle cinematic (scroll/fade recorded from the game), PRESS START blink/palette pulse, title sprite motion (ARM script)
- [ ] The game's text renderer (font_data format; text appears in VRAM via 0x0202c51c map writes + ITCM copy): file-select name/counters, story crawl, dialogue boxes
- [ ] Story crawl, Boingburg town + NPC dialogue script, Hooly / Elasto-Blast tutorial script (cart.dst / Caught.dst scripts), START!/result screens of the leaf challenge
- [x] Text routine ported (rspc/engine/text.py, docs/text_engine.md): glyph sheet layout, width table, 8-px column compositor with carry tile, style offsets; replay-tested on 187 glyphs; message parser (control codes); story crawl scene uses it
- [x] Opening cinematic replayed from recorded per-frame registers + sprite draws (Square Enix logo, copyright, night pan to the castle, monster parade), then title; `python main.py game` starts with it (any key skips)
- [ ] Opening: port the ARM script that drives it instead of replaying (monster paths); PRESS START blink / title sprite motion; sound
- [ ] Text: dialogue boxes (modes 0/2), speaker names, line wrap, widths > 8 px replay, the typing speed; then Boingburg + tutorial script
- [x] Title replayed in a loop from the real draw calls (PRESS START cursor, slime bounce) - tools/emu_record_scene.py (also records scroll writes of both setters, palette changes)
- [x] Dialogue box (BG2 box tiles + compositor text, speaker tag, typing, page turn) and the palace-garden chapter script (msgdata.bin[38] parsed: speakers, expressions, pages)
- [x] `python main.py game`: opening -> title -> file select -> story crawl -> garden dialogue (Hooly, Swotsy, Bo) -> the leaf challenge -> Hooly's / Swotsy's reaction -> end card
- [ ] Boingburg walk (messages 0-1), the Elasto Blast tutorial panel on the upper screen + "try controlling your slime" practice, START!/result screens, losing branch (message 8)
- [ ] Rest of the chapter: Big Daddy, the Platypunk attack, Carlo the Claw (messages 16-63), and the opening's / title's ARM scripts instead of replays
- [x] Tutorial scene: Elasto Blast panel + practice room replayed, ported Rocket controls in the room, message 10, START leaves for the challenge
- [ ] Tutorial panel: "Press START to exit" text not showing in the replay (blinks? check sub BG/OBJ frames); START!/ready countdown + result screens of the challenge; losing branch (message 8); Boingburg walk (messages 0-1)
- [x] Challenge intro (banner, record card, 3-2-1-START countdown) replayed from recorded OAM with ROM tile sources (tools/emu_record_oam.py, engine/oamreplay.py); time-up branch (messages 8-9, retry); cleared branch
- [ ] The real START!/results screens after the challenge (the game's own result card, record comparison with Hooly's 60 s), upper-screen timer / leaf counter during the challenge, the 3-2-1 digits from the real game's OAM, sounds
- [x] Real in-challenge HUD (Hooly's record + running timer) replayed from recorded OAM; timer runs from the countdown; 60 s = failure branch
- [ ] Result screen for a cleared challenge (needs a recording of a real win: clear the leaves in the emulator), fade-out/cut to the garden cutscene, dialogue box position in the after-challenge scenes (top of screen in the real game), upper-screen panel during the challenge in leaf mode

- [x] Cleared-challenge result: CLEAN SWEEP banner (210 frames), the record card (Hooly's 60"00 vs your time) and "Hooly's record is history!" card rebuilt from two ROM load plans of a real win (made by a scripted dash-mower in the emulator), fade, then Hooly's reaction (`ResultScene`, rspc/data/scenes/challenge_win.json). Time plates drawn procedurally (the game composes them at run time)
- [ ] Result: exact CLEAN SWEEP lettering (BG text), plate art/tiles, losing result cards, sound

- [x] File select exact: both screens rebuilt from ROM plans of the two real cursor states (+ the run-time tile-map layout numbers); the highlight is the game's WIN0 + BLDY effect (the lit button's full box, rest darkened 8/16); name banner letters composed with the game's font; pixel-identical to the emulator screenshot
- [x] Charge stretch: power starts at 0, +512/frame; turning 4/256 per frame with power drain 512, snap at <=640, drain on released direction, back to waiting when empty (replayed against two long real input sequences; ~1 frame input lag on re-pressed directions not modelled)

- [x] Opening + title replaced by one cold-boot replay (rspc/data/scenes/boot.json: tools/emu_record_boot.py = OAM of both engines per frame with ROM tile sources and the palette row of that frame, BG palette writes, display/blend/scroll registers incl. BLDY; tools/emu_record_bgvram.py = BG VRAM changes as ROM references). OBJ semi-transparency, BLDCNT brightness effects and the 1-frame V-blank latency are modelled; frames 1800/1950/2115/2205/2295 compare pixel-identical with the emulator (a 9x9 px bit at the right edge of the crowd is missing)
- [x] The title's crowd of monsters = BG2 map blocks written by the game's updater: ARM9 0x020fd9d4 + 0x0201e000 ported (rspc/engine/titlecrowd.py); reproduces the recorded BG map for 3000 frames exactly
- [ ] Title: the frames before 2402 (title building up) still replay recorded map layout numbers instead of the updater's start state; the opening's fireworks/monster parade are still replayed OAM, not ported scripts
- [x] Real bitmap lettering instead of scaled font text: CLEAN SWEEP (3 OBJs, efc_data.bin[70]), the 3-2-1-START! countdown (OBJs from the real output), the result-card time plates (BG2 map entries onto the card sheet's digit tiles, win_data.bin[72]) - pixel-compared with the emulator
- [ ] Title: the spawn/startup script of the 17 objects (phases are currently the loop's), the 3 objects whose scripts run at another speed (hangar_data[119], optitle[34], optitle[43]) still use one period of recorded frame numbers

- [x] Boingburg walk (Rocket leaves his house, Bo: messages 0-1): the town is the game's own room (versus stage 0, built from the ROM); only the camera positions (matched against the real frames), the OBJ output (ROM tile references + that frame's palette row) and the fade registers are recorded (rspc/data/scenes/boingburg.json, tools/build_story_scene.py). The words come from the ported text routine and the page waits for A like the game
- [ ] Boingburg: sprite/BG priority is flat (objects always on top), the camera path is the recording's rather than the game's cutscene script, an odd bright shape appears at the right edge of the top-right corner during Bo's first page

- [x] Exact typing speed: message step ARM9 0x020e23ec ported as text.Typewriter (3 frames per character, line break slot, A press -> 2 frames; A never skips); used by the crawl, Boingburg, garden, tutorial; docs/text_engine.md
- [~] Cut scene code: the town scene's camera follows an actor (position - (128, 96)); actors walk with the move-toward routine at 0x02037e4c (angle table, speed = cos/sin >> 2) from AI states around 0x020ab040 / 0x020aba54; messages are started from the room update (0x020c63e8 -> 0x020c5d3c -> 0x02021858 -> 0x020df7f0 -> 0x020e42e0 -> 0x020e1710). The event script that sequences it is not yet decoded; the walk is still a replay of the recorded OBJ output + camera
- [x] Story crawl colours: Rocket blue, Boingburg / Slimenia orange-red

- [x] Garden before the challenge rebuilt like the town walk (StoryScene): the game's own room (versus stage 1), recorded camera / OBJ output / fade registers (rspc/data/scenes/garden_story.json), dialogue box at the top for Hooly and at the bottom for Swotsy and Bo, typed by the ported message step, A turns the page, page-turn arrow on pages that have a next page (arrow is drawn, the game animates it from tiles - not ported)
- [x] Event script format decoded (docs/event_script.md, tools/decode_event_script.py): ppt_data.bin entry 6 is the script for the town walk and the garden; message commands carry the msgdata entry (38) and the message number

- [x] Tutorial room: the sign and the "See upper screen" text are knockable props (measured in the real room: they take 1/4 of Rocket's velocity on a dash hit, run 68 frames, ease for 30, stop; reflect at the room edge); Rocket bounces off the edges. The recorded Rocket / sign / text sprites of the replay are no longer drawn. Not yet: the real room's prop collision shapes, the sign/text hit effects (stars), the text object being pushed along the wall

- [x] Tutorial props from the game's own actor data: hit box = class record half sizes (+0x28/+0x2a: sign 56x28, text 60x19) + Rocket 8; velocity = Rocket's >> 2; counter +0xc4 = 119, slow phase from 36 (half speed minus 26/256), stop at 0; edges reflect (x 8..248, y 2..178) - measured on actor slots 48/49 of the real room
- [ ] Tutorial props: the hit reaction state machine (ARM9 0x02096844 / 0x02097564, the +0xb4 switch), the stars effect on impact, the text prop sliding with Rocket along the top edge, exact edge constants from the code
- [!] Noted: the saved room state used for these measurements has Rocket mid-charge (state 0x71, dir flipping 7/3), so Rocket's own path in those runs is not a clean reference for the port's dash

## Tutorial props: starburst (done) and edge constants
- Done: impact starburst (`rspc/engine/effects.py`): 4-star cross -> large cross -> diagonals (ages 0-3), 8-star ring (ages 15-22), tiles from ds_data.bin[1], palette row from ds_data.bin[0]@384, spawned at the contact point (midpoint Rocket/prop + 0.68*prop velocity). Recorded from the real game.
- Finding: 0x02033c60-0x02034000 (actor mover) and 0x02037984 (direction -> velocity) are tile-collision code; the room edges are therefore the room's collision map, not constants. PROP_X/PROP_Y (8..248, 2..178) stay as measured; remaining: derive them from the stage collision data.
- [x] Leaf clear now requires the BG0 leaf-bed cells too (bottom rows are BG0-only; BG1 alone reached 0 after 25 of 61 cells)
- [x] Verified in the real game: counter 0x0213af68 counts all 61 cells (BG0 + BG1); 60 keeps playing, 61 = CLEAN SWEEP. Port: LeafField.swept() = every cell cleared. Random-dash full clear run of the port: clean arena (frame 16848).
- [x] After a cleared challenge: garden fade-in + messages 12-21 (Hooly, Swotsy, Bo, the shout, the flute) as a StoryScene (`garden_win.json`: OBJ output, fade, page timing and the 62+36 map entries the game changed when the leaf bed was swept, all recorded from a real clean sweep). Replaces the old replay.
- [x] Losing branch as a StoryScene (`garden_lose.json`, recorded from a real time-out): fade to the garden, Hooly (message 8, two pages) and Bo (message 9), then back to the Elasto Blast lesson (as the real game does) instead of straight to the countdown.
- Recording recipe for post-event scenes (used for both): save a state before the event (poke the leaf counter 0x0213af68 to 61 for a win), press A on a fixed cadence (frame 29 + 90k after the state), tools/emu_record_drive.py for the OBJ output, a pass hooking 0x020e0364 (text routine; groups of calls = pages: open = first call - 1, typed = last call, press = first A press after it) + BLDY, camera by matching against the room image, and the map entries the game changed read from BG VRAM (screen-sized window, one screenblock per BG).
- [x] Garden scene continued to message 30 (Big Daddy, Bo's "bat", the camera pan to Rocket at 5952): StoryScene data re-recorded from the same real clean sweep (garden_win.json, 21 pages).
- [ ] Free play in the garden after the pan (Rocket stuck against the wall, messages 38/39 for the gate, 31-37 later in town: trigger conditions unknown), Platypunk attack, Carlo the Claw (messages 40-63); the tutorial's lower-screen arrows/text and the START prompt timing, text prop sliding, dust trail.
- [x] The chapter script mapped: `tools/script_messages.py` (all messages 0-63 in ppt_data.bin[6]); free-roam after the garden pan documented (docs/event_script.md): VM idle, door/wall triggers start the 38/39 texts.
- [ ] Find what resumes the chapter after the garden (message 31): read the VM's wait commands (types 15/31/35) and the handler table built at run time; then port the VM (actors, moves, camera) instead of recording each scene.
- [x] Script interpreter ported (rspc/engine/script.py): sub-script loader, 32-slot dispatcher with the game's blocking rules, wait/barrier/message/end/sound handlers; tests against a real trace (83 commands, every wait).
- [x] Scene director of the garden (0x0209de08) ported as GardenFree (free walk, door text 38, idle text 39, the way out) -> GardenTown (script 0xb03: messages 31-37 with the earthquake, recorded).
- [ ] Remaining chapter: the director's next branches after script 0xb03 (flags 0xcc/0xf2/0xe7, scripts at 0x147d/0x1634 ...), the actor/camera/animation command handlers of the interpreter, then the town (versus stage 0 areas), Platypunk attack and Carlo the Claw (messages 40-63).
- [x] Garden -> town: after message 37 the way south leads out of the garden (room change ~30 frames after y 391) into the attacked Boingburg (versus stage 4); TownAttack = scripts 0xe03 + 0x105d (messages 40-48), recorded (town_attack.json: OBJ, camera integrated from the BG scroll registers + the BG map window, 70+97 changed map entries). Ends at frame 2884 where the Platypunk tank cinematic starts.
- [x] Dialogue name tabs as wide as the name (Big Daddy, Platypunk, Carlo the Claw): proportional glyph packing, white tab, the box border in the unused cells.
- [ ] The tank cinematic (frames 2884-3775: flash, BG made by the game's own tile writes - needs the BG-VRAM replay like the opening), messages 49-51 (4094-4613), the second script (message 52+: Hooly and Bo taken, Carlo the Claw), then the rest of the chapter (55-63).
- [x] The tank cinematic (CinematicScene, town_tank.json): BG VRAM of both engines replayed from the game's own tile writes (tools/emu_record_bgvram_state.py, tools/build_cinematic.py), BG control register changes, palettes, OBJ output; then TownAttack2 (messages 49-51, camera swings back to the square). Frames 2884-4890 of the attack are in.
- [ ] Next script of the attack (frame 4946+: message 52 Hooly captured, 53 Bo, 54-55 Carlo the Claw), then the rest of the chapter (56-63) and the free-play parts; the interpreter's actor commands.
- [x] Chapter end: TownScript2 (messages 52-62 at the castle gate: Hooly and Bo carried off, Carlo the Claw and the "worm"; recorded), ChapterCard (message 63, the closing text card, same crawl code as the opening) and WorldMap (the island map on both screens, replayed from the game's own tile writes) - the chapter's 64 messages are all in. Flow: opening -> title -> file select -> crawl -> Boingburg -> garden -> tutorial -> leaf challenge -> (win) garden scene -> free garden -> earthquake scene -> attacked town -> tank -> Big Daddy -> gate scene -> card -> map. Forewood Forest (the next level) is not ported.
- [x] Bug found by the map: Assets.pack / cli._entries picked the first file whose name merely CONTAINS the requested one ("select_data.bin" matched "dataselect_data.bin"); exact file names now win.
- [x] tools/emu_record_drive.py: RSPC_VRAM=1 also records the BG VRAM changes, BG control registers and first palette in the same run (CinematicScene data via tools/build_cinematic.py REC.json - BLDY.json).
- [ ] The Forewood Forest level (first playable level), the interpreter's actor commands, free-play parts of the chapter (walking in the palace road), sound.
- [x] Forewood Forest started: ForestIntro (versus stage 64, msgdata.bin[53] messages 0-2, the upper screen = the level HUD replayed from its own tile writes; StoryScene can now carry the upper screen when the data was recorded with RSPC_VRAM=1) -> ForestPlay (Rocket walking on the real terrain, start 283,144, camera as in the game; HUD frozen). Level actors found at the start: slot 10 type 9 at 584,144 (box, half 20x16), slots 8/9 at 512,120 and 848,144 (state 157), slot 60 at 311,144.
- [ ] Forest: the level's actors (Swotsy's box, messages 4-11; enemies; 7 slimes to rescue), the HUD's live minimap / counters, the exit text (message 3), the Elasto-Blast puzzles.
- [x] Forest events 1-2: the voice in the box (ForestBox, script 0x1ff, scrolling text) and the Elasto Blast that opens it (ForestBox2, script 0x2bf, Swotsy's thanks); ForestPlay phases (trigger x 496..544, box hit test), text scrolling (0xf6 0xf5) ported in text.py and used by every StoryScene.
- [ ] Forest: carrying Swotsy (carry mechanic, docs/carry_mechanic.md), the exit with Swotsy (messages 10-12, 16-19), the other rescues (messages 20-99: Platypunk fights, boss), live HUD (minimap, slimes to go), the level's remaining ~60 sub-scripts.
- [x] Forest: Swotsy carried (rspc/engine/forest.py, game.ForestCarry): the level director's flag logic (0x11b-0x11f, zones, 3600-frame hints), knock / catch / carry / throw via carry.py (his gravity 20, hit box 16, hit-stop, starburst), live message box over the running scene (Talk), camera actor moves (speed byte x sin/cos>>2, 3 px/frame at 12), scripts 0x384 (13, 19, 18), 0x55b, 0x317 (12 + mosaic reset), 0x3bc (14, fly off), 0x44d (15), zone texts 3/17/6/16. Findings: py-desmume save states keep stale keypad bits (B/L/R/X/Y/Select "held"): clear all keys after loading a state before pressing B.
- [ ] Forest: hints 7/8 before the box is opened (ForestPlay2), real mosaic fade values, Rocket's catch/throw poses, live minimap, the remaining ~55 sub-scripts (other rescues messages 20-99, enemies, boss), sound.
- [x] Forest after Swotsy: the letter (script 0x44d, port trigger matches the real game at y 93), the way north (x 694, y <= 12: script 0xee6 = fade, room change) -> ForestRoom2 (versus stage 65, 640 x 1088, Rocket enters at 230.6,1068; HUD = forest_hud2.json recorded with the game's own tile writes: "16 slimes to go", new minimap). Terrain only.
- [ ] Room 65: its director (ARM9 0x0209c844: flags 0x121/0x122, scripts 0x77c 0xf7f 0x1202 0x795 0x11d0 0xf66 0xea9), the water (Rocket swims; terrain plane shows it walkable), its actors (messages 20-23 Stony / Wiseguy / Babbo), HUD counter/minimap live; letter-scene HUD change 17 -> 16.
- [x] Room 2: the Wiseguy / Babbo scene (script 0x795, messages 21-28, zone x 256..592 y 784..1024) recorded from the real game (forest_wise.json) -> ForestRoom2After (Rocket at 257.6,1002, flag 0x120 set). Recording recipe for long scenes: tools-free helper passes (adaptive A pass that presses A 20 frames after a page is typed, camera = the game's camera actor [0x213b00c] clamped, then emu_record_drive with the resulting plan, BLDY pass, build_story_scene). The camera actor read is far simpler than matching images.
- [ ] Room 2 next: director zones 0x77c / 0x121b / 0x1202 (x 608..640, y 768..848, Stony carried to the cart), 0xf7f (y < 64), cart actors (toy_kuruma), Stony / Babbo / Wiseguy actors live.
- [x] Room 2: the box at 527,873 (hit from |dx| <= 44, same as Swotsy's) -> ForestStony (script 0x0e38, messages 29 and 34, recorded: forest_stony.json) -> ForestRoom2Stony: Stony (npc0C_stone, gravity 28) is knocked up, Rocket bounces off him (heavy), caught and carried with the carry module.
- [ ] Room 2: the carts. Observed: the carts (toy_kuruma, actors type 4 at 456,920 / 216,920, state 8) do not take a thrown Stony in that state (he flew over); script 0xe38's message 34 ("Here's a cart now") brings another cart (slot 60 at 512,970, state 157) -> its trigger/animation, the cart's ride to the exit, message 35 ("See you back in town"), the counter, zones 0x77c/0x121b/0x1202 (x 608..640, y 768..848) and 0xf7f (y < 64); the other prisoners (messages 36-99).
- [x] Room 2 rescue complete: the cart is actor type 4 in state 9 (slot 55, 528,920, brought in during Stony's box scene; carts 16/17 at 456/216,920 are parked markers); a thrown Stony taken aboard by carry.Cart (needs flag bits 4 and 5 clear: throw now clears the attached bit) -> script 0x1234: the cart rolls left at 1 px/frame to x 216 with the camera on it, message 35, back to Rocket (ForestCart, forest_cart.json) -> ForestRoom2Done (HUD "15 slimes to go", forest_hud3.json). Whole chain tested.
- [ ] Room 2 left: zones 0x77c / 0x121b / 0x1202 (x 608..640, y 768..848), 0xf7f (y < 64), the other actors (classes 0x212313c x2, 0x2122cfc, 0x212269c, 0x21226e0 x3, 0x212302c x2 - not yet identified; slot 20-22 at 662-702,816 with the Wiseguy scene), the water, the remaining rooms.
- [x] Room 2 east exit (x 608..640, y 768..848, flag 0x122 clear): message 33 (20 while carrying Stony) and Rocket is walked 32 px back left (scripts 0x77c / 0x1202 / 0x121b); LiveScripts mixin (message box + scripted walk over a running room).
- Finding: with terrain alone the reachable part of room 2 stops at y 766 (x 312): the way north is shut by actors (classes 0x2122cfc at 320,832; 0x212313c at 392,848 and 464,992; state 157 = waiting for a script/enemy). The y < 64 scene (script 0xf7f, messages 54-59: x 96,48 / 336,216 moves, two Platypunk-style actors 0x3b/0x3c) cannot be reached by walking before those are understood.
- [ ] Next: identify and port those blocking actors (what removes them), then the y < 64 scene, the other rooms.
- [x] Room 2 -> room 3: once Stony is delivered the east exit (x >= 624, y 768..848) fades out (script 0x12b7) into room 66 (stage 66, 1088 x 688, Rocket at 13.5,474); zone x 176..208, y 384..544 (flag 0x126, director 0x0209cccc) plays the look-over scene (script 0x17e9, messages 42-43 spoken by "!!!", camera cuts to 352,240 / 96,304 / 792,490; forest_look.json) -> ForestRoom3b.
- [ ] Room 3: zone x 592..608, y < 256 (flag 0x125) script 0x13c0; the actors of the stronghold, rails, enemies; rooms beyond; ~50 sub-scripts of ppt_data.bin[12] still unported (messages 36-41, 44-99); live HUD; actor AI of every enemy class; sound. The level is NOT totally ported.
- [x] Room 3 gate scene (zone x 592..608, y < 256, script 0x13c0: Wiseguy / Babbo, messages 37-41 = 7 pages; forest_gate.json) -> ForestRoom3c (Rocket 594,154). Room 3's director (0x0209cc34) has only these two scenes (flags 0x125, 0x126).
- Findings room 3 (actors from the table at 0x02143b20): toy_takara chests at 520,208 / 96,304 / 696,368; toy_apple (class 0x212313c) at 1040,192 / 144,608 / 688,624; a prisoner box (type 9) at 240,432 behind a fence (Rocket stops at x 191); three rail carts (toy_toro) running on the rail loop (y 104, x 594..670 etc.); a toy_pylon at 952,48 that a dash cannot move (solid post). Next: ride the carts (message 31: "looks like a fun ride"), the chests/apples (pickups), the box at 240,432, and the way on to room 0x43 (director 0x0209cd84).
- [x] Room 3 rail carts: terrain plane 1 holds the rails (0x32 down, 0x31 right, 0x30 up, 0x33 left, 0x34 end of line at 160,104, 0x35 at 80,104) and the exits (0x10 south/west entrance, 0x11 east/north exit, 0x12 / 0x13 others; stage 66's exit tile is at x 928..968, y 0..8, beyond the pylon). Carts (type 4, 1 px/frame, lap 1531 frames, phases at room entry 837 / 1437 / 445) are ported as forest.CartLoop; Rocket hops on (z 16..48 px within 40 px), rides, at the end of the line script 0x13a9 plays message 36 ("too early to return to town") and he is thrown back to x 248. The ride is also how prisoners get home.
- Finding: stage 66's exit at the top is shut by an invisible wall at y ~67-74 across x 919..981 (beyond the solid pylon actor); what opens it (flag 0x128? rescue count?) is not found yet. Room directors list the later scripts: 0x1d57 / 0x1d9b (room 0x43), 0x692, 0x206 / 0x40c / 0x612, 0x2c60 / 0x2c90 / 0x2d0a (end).
- Notes for the next session: docs/forest_notes.md (rooms, plane-1 codes, flags, classes, recording recipe). Poking Rocket into a solid cell freezes him (the emulator state is then unusable); pokes inside the pylon's box too. Open questions: what removes the pylon at 952,48 (or whether the exit needs flag 0x128), the chest / apple pickups, the prisoner box at 240,432, swimming.
- [x] Layer-aware collision (Collision.blocked: bit 3 blocks, low 3 bits = tile height h, h < 3 blocks when h > layer (+1 while >= 8 px up); plane-1 codes 0x23 / 0x24 set the actor's layer to 1 / 0; ARM9 0x02032704..0x02033b30, 0x020327e0); Rocket.layer + post_step hook. Verified against the real game: walking stops at 190.6, the pylon stops him at 74.5. The raised floor of room 3 is reached only over its stairs.
- [x] Room 3 raised-floor box (240,432) -> script 0x1867: Mother Glooperior (messages 44-46, 10 pages), the cart ride to the end of the line (forest_mother.json, frames 136-2525) -> the Results board (forest_results.json: "Slimes Saved 3, Left 14, In Town 3") -> End. The third rescue ends the trip.
- [ ] Still open: what happens after Results (back to town / the level select), the 14 other prisoners (other rooms 0x43+, reached via the pylon corridor), chests / apples, enemies, live HUD, sound.
- [x] After the Results board: items / monsters collected panel, then the black night card "After arriving home, exhausted from your hard day's slurp, you go straight to bed. Then, the next day..." (ForestResults, 1500 frames recorded). In the real game the card then stays (the next day's town is the next part). The pylon at 952,48 is moved away (to y -128) when script 0x1867 ends: the corridor north of room 3 opens for the NEXT trip into the forest.
- [ ] Next: the town after the card (Boingburg, day 2), starting the next trip (room 0x40 again with all flags kept), then the corridor north of room 3 and the 14 remaining prisoners.
- Finding (day 2): the night card advances by itself after ~2400 frames (the game saves meanwhile) into Rocket's bedroom (room 0 -> room 6, Boingburg versus stage 0 / interior; HUD "Boingburg"), actors of class 0x21238f0 (type 70: the townsfolk) and Stony (type 167, now living in town) at 312,232. This is the next chapter part (day 2 in town: its own director, scripts of ppt_data.bin and messages); the second trip into the forest starts from the island map after it. Save state used: scratch lf/day2.dst (not in the zip).
## Day 2 in Boingburg (started)
- [x] ForestResults -> DayTwoHouse (stage 6, 256 x 448; the morning line msgdata.bin[99] #1 over the fixed bedroom; then the door fade) -> DayTwoTown (stage 0, 960 x 608, Rocket at 256,275 outside, free walk with the layer-aware collision, HUD "Boingburg 3 slimes" replayed from the game's tile writes, the figures = one recorded frame of OBJ) -> End at x >= 296.
- Findings: day 2 is a long chapter: msgdata.bin[99] has 217 messages; the day-2 script is ppt_data.bin[21] (3072 command lines, 232 message commands); script 0x132 (zone x >= 296 outside the house) is the iron-ball cleanup (16 messages, 900 frames of waits, plus long actor animations: > 6500 frames and the player still has no control), more scenes follow; the scene directors of day 2 live in overlay code (RAM 0x02100000.., not in the ARM9 file: ram_2100000.bin dump of a save state), found by hooking the room-id getter 0x020c8b20.
- The layer-1 collision plane of the interior stages (house: stage 6) is NOT the stage's terrain plane 0: the game keeps a second copy per layer in VRAM (ctx+0xc / +0x14 / +0x1c: 0x06880000..., values 1/2 where plane 0 has 0/1), whose origin is unknown. Rocket's layer is 1 in the bedroom. Until that is found the house is a cutscene, not a walk.
- Poking helper (tools used in this session, in scratch): poke.py, pass1.py (adaptive A pass), follow.py (closed-loop path follower), mkpath.py (BFS with Collision.blocked).
- [ ] Next: record script 0x132 whole (needs ~10-15k frames), then the later day-2 scenes (town free-walk with its NPCs and doors, exits 0x13 north, 0x15 / 0x16 west, 0x18 east), the island map and the second trip.
## Day 2 and the second trip (ported)
- [x] DayTwoBalls: the iron-ball cleanup (script 0x132 of ppt_data.bin[21], messages 2-17 of msgdata.bin[99], 24 pages, 7,600 frames, recorded without the BG tracking: day2_balls.json 5.7 MB; the upper screen = the still board of day2_hud_town.json) -> DayTwoTown2 (Rocket at 416,436; the day-2 town is versus stage 4, the raided one).
- [x] Town east exit (x >= 790, tiles 0x18) -> DayTwoTrip (recorded: bridge, the island map on both screens, Swotsy's hint, the cursor (D-pad; starts on the house icon at 40,128; icons at 40,128 / 120,136 / ... are hit within 16 px; A) onto Forewood Forest, the entry script 0x04b1: Rocket walks in at 176,136; control at frame 1067 at 200,144; HUD "14 slimes to go") -> ForestTrip2 (stage 64, everything as left) -> north exit -> ForestRoom2Trip -> east exit -> ForestRoom3Trip (no scenes, post gone) -> corridor north (x 928..968, y <= 8) -> End.
- Findings: the island map is game mode 13 (RAM overlay code at 0x020f4xxx: its icon hit test at 0x020f4700, UI struct at 0x022143fc); it ignores the pad until its message has typed (~350 frames after the switch); the touch screen is not used. Mode byte [0x0213af88]: 4 = rooms, 13 = the map.
- [ ] Next: the room beyond the corridor north of room 3 (the other 14 prisoners), the HUD counters of the later rooms (14 slimes to go), chests / apples, enemies, the rest of day 2 (the town's NPC scenes, the palace gate), sound.

## Sound (music + effects)
- `rspc/rom/sdat.py` reads the ROM's SDAT (names, SEQ/BANK/WAVEARC records, files); `rspc/rom/sseq.py` runs the SSEQ command set (notes, tempo, tracks, loops, calls, variables, ADSR overrides)
  and synthesises with numpy: SBNK instruments (PCM8/PCM16/IMA-ADPCM waves, PSG pulse, noise), game ADSR (attack/decay/sustain/release tables), velocity/volume/expression/pan, vibrato; stereo 32768 Hz.
- `rspc/engine/audio.py`: scene -> BGM table (ids measured from the game's BGM word at 0x021488fc: 38 garden/challenge, 40 forest, 42 Boingburg, 43 title, 44 island map, 45 opening),
  background-thread rendering, intro + looping body; `RSPC_AUDIO=0` disables. Nothing is stored; samples are decoded from the ROM at first play.
- SE 100 (measured: PlaySE id on every message page turn) plays on page turns. Not yet: the other effects (PlaySE 0x0202fdc0 call sites -> `Audio.se(id)`), song switches inside a scene, exact envelope/LFO timing check against DeSmuME's output.

## Room 4 (versus stage 67, 512 x 384) - north of room 3
- [x] Entered from the corridor (room 3 x 928..968, y <= 8) at 248,344: script 0x1a00 (camera to the prisoner box behind the boulder, message 48, 2 pages) recorded -> ForestRoom4Entry (forest_room4.json), then ForestRoom4 (walk, both type-9 boxes at 352,268 and 312,56 drawn closed, HUD as recorded: 14 slimes to go).
- Findings: actors at entry: types 5 (64,112) and 8 (104,152) are sleeping monsters ("zzz"), type 26 (64,336) pots, type 12 (448,152, 40 x 4) the deck gate; messages 49-53 (hints every while, "Blubtastic! You got me out!" after the blast), 54-59 (Dracky / Bunicorn), 60-67 the Bough Beater boss, 68-83 His Royal Wobbliness and the Platypunk tank, 84-99 Wiseguy / Babbo at the end are the later scripts of ppt_data.bin[12] (offsets 0x1b54.., 0x1fcd.., 0x2541.., 0x2cba..). Director for the room not yet read.
- [x] The rockbomb (actor type 5 = toy_bomb.bin, g 24; it sleeps at 64,112, anim 0): a dash wakes it (state 0x80, anim 4, speed 6), Rocket catches it in the air like Swotsy, B throws it, 40 frames after the throw it goes off (anim 17); the blast
  clears 96 terrain cells and changes 96 map entries (rspc/data/scenes/forest_room4_blast.json, read from the game's RAM layers) and plays the recorded effect (forest_blast.json: efc_data / ds_data objects of that run, drawn relative to the bomb); the bomb is asleep again 38 frames later; left alone after a hit it goes back to bed after ~42 frames (forest.BombActor, tests Room4BombTests).
- [x] Touching the box once the boulder is gone starts the rescue (ppt_data.bin[20]+0x18, message 53 "Blubtastic! You got me out!", 2 pages; recorded: forest_room4_rescue.json) -> ForestRoom4After: Rocket carries Baron Blubba (type 168, npc07_king.bin, g 30), HUD still 14 slimes to go.
- Director of room 0x43 (ARM9 0x0209cd84): flag 0x10c (set by the blast, 69 frames after the throw) switches the idle hint off; 0xe10 idle frames -> script 0x1d57 (message 52) while 0x10c is clear; the first-visit scripts (0x1a00 + flags 0x129..) are started elsewhere on room entry.
- [ ] Not ported in room 4: the blast's damage / knock-back on Rocket, the monsters (type 8 mole obj_mogu, type 26 toy_jyalasi), the pots, the hint messages 49-52, the box on the deck (312,56), carrying Blubba out (where he is delivered, the 14 -> 13 counter), the later rooms (0x44+: Bough Beater boss, His Royal Wobbliness, the tank, Wiseguy / Babbo end).

## Carrying the prisoner out (second trip)
- [x] Room 4's south exit (x 224..264, y >= 368) -> room 3 at 944,21 (script 0x138b) -> west exit (x <= 8, y 448..504) -> room 2 at 616,812 (0x1199) -> south exit (x 192..248, y >= 1072) -> room 1 at 684,13 (0x497): KingBack mixin (forest_back3 / back2 / back1) keeps Baron Blubba in Rocket's arms (arrival points and exit zones measured with the game).
- [x] Room 1 entrance x < 158 with a prisoner: script ppt_data.bin[20]+0x4df, "Return to town?" (msgdata.bin[7] message 32, Yes / No). Recorded the Yes branch whole (forest_return.json, 1000 of 1700 frames kept): the walk in, the Results board (Slimes Saved 1, Left 13, in Town 4), the items / monsters panel, the fade to black. -> End.
- [ ] Open: the No answer (Rocket is walked 32 px back), the night card text and the bedroom of day 3 (recorded frames 1000+ exist in the run but are not kept), riding the carts while carrying, throwing Blubba, the other 13 prisoners (rooms north / east of room 4: exits 0x11 east x 496 y 256..344 and 0x12 north x 400..456 y 0).

## Rooms beyond room 4 (walkable, found by walking the real game's exits)
- [x] rspc/data/forest_rooms.json: for each stage the exit codes of terrain plane 1 (0x10..0x1c) -> the room they lead to and where Rocket appears (tools: scratch explore.py - poke Rocket on each exit cell, hold the edge direction, read the room id at [0x213b068] and Rocket's position one frame after the change). Rooms: 67 -> 66 (S), 70 (E, leaf room), 78 (N, platform room); 78 -> 79 (W x2), 83 (E), 69 (N x2), 67 (S); 79 -> 78, 80; 80 -> 79, 81, 65; 81 -> 80; 64 -> 82 (the 512 x 208 arenas 81-84); 69 / 83 / 82 exits not walked yet.
- [x] ForestRoomN (name "room:<stage>"): terrain + leaf bed (leaves.LeafField for the 0x40 cells) + exits through the graph; ForestRoom5 = stage 70 with its two moles drawn. Actors, scripts, enemies of these rooms are NOT ported (the director of room ids 0x44 / 0x46 has no code in 0x0209c044: the Bough Beater (messages 60-67) etc. are started by their actors; 14 full sweeps of the leaf room started nothing).
- [ ] Next: find what starts the Bough Beater / His Royal Wobbliness / the tank scenes (probably rooms 78..83 actors), their sprites and fights; the boulder-free route when entering room 4 from the leaf room; carrying prisoners 3..16 out.

- Colour note: fixed - tools/emu_shot.py is the only way to turn the emulator's BGRX buffer into an image (reading it as RGBA swapped red and blue in the measuring shots; the port's own renders were right). The rockbomb is blue like its ROM palette - the red-tint hack was wrong and is removed.

- Plan for the whole game: docs/PLAN.md.

- [x] Room 81 (tank prep): Guaca Moly + the Schleiman Tank, messages msgdata[68] 0 / 2 and the Warrior Flute question msgdata[102] 1 (recorded, Yes branch) -> ForestTankPrep; standing near him at x 200..300, y 90..150 in the room starts it (found by the zone scan: scan.py). The tank battle is not ported. Other rooms gave no zone triggers by standing (scan of rooms 64-83): their scripts start from actor interaction.
- Known rendering issue: generic rooms 78/79/81 show garbled tiles at some edges (map entries pointing at tiles the room loads at run time, e.g. for gates); not fixed.

## Automation (docs/PIPELINE.md, docs/PLAN.md)
- [x] port_status / auto_port / handler_dossier / spawns / lock-step differ / pipeline scripts in tools/pipeline. First differ result fixed: Rocket's corner slip (walking into the edge of a solid cell moves him along it 1.5 px per frame) - tests/test_lockstep.py.
- [ ] Next in the queue: docs/COVERAGE.md "Work queue" (script command types 19, 26, 40, 50, 24 ... by use; actor types 37, 9, 4, 1, 48 ... by spawns).

## Findings for the next session (from the spawn lists, rspc/rom/spawns.py)
- Prisoner boxes (actor type 9): the spawn entry's parameter byte (+9) says who is inside: room 67 -> 54 (Baron Blubba), room 65 -> 26 (Stony), room 69 -> 19, room 75 -> 5, room 76 -> 18 and 20, room 79 -> 43 / 44, room 80 -> 21. Chests (37) and apples (41) carry an item / amount code in the same byte (+ a, b). A generic box / chest / apple actor driven by these bytes is the next gameplay step (the chests of room 3 stand on the layer-1 mound; a probe at 520,300 is solid there - reach them from the mound).
- Script command 18 is a front end for a table of 138 "actor operations" (ARM9 0x0212d94c, start / frame handler per op, run by 0x020a60f8); only ops 0 and 1 occur in scripts. Types 2 (camera placement), 10 (animation / facing: calls 0x02034394), 16, 22, 23 are the next lifts.
- Rendering: some generic rooms still show garbled edge tiles (map entries for tiles loaded at run time).

## Open fidelity item found by the differ (tests/test_lockstep.py, tests/data/room1_dash_*.json)
- (partly fixed: the port now weaves through the corridor and knocks the apple; its dash is still faster than the game's and does not stop at the catch) Room 1 corridor dash (poke 780,144 at frame 150, A + right): the game moves Rocket x 781.5 -> 786.5 -> 793.25 -> 797.5 -> 818.75 -> 831.5 -> 839.5 with y alternating 144 / 148.25 (a 7 px corridor between solid cells at y 136..143 and 152+), knocks the apple at frame ~233 and catches it at ~250 (state 8, apple 138). The port's Rocket stops at x ~788. Needs the real mover (ARM9 0x02033c60..0x02034000, loops - the lifter does not handle them yet): extend arm_lift to backward branches first.

## Dash in grass (found with tools/pipeline/pc_coverage.py on the lifted mover, ARM9 0x02032474)
- The lifter now lifts the whole 7.6 KB mover (block-dispatch fallback). Running Rocket's room-1 dash through it, the blocks that run only during the dash read terrain plane-1 codes: 0x5e / 0x41 branch to 0x0203392c (call 0x020c191c, store to the actor's +0xc2) and 0x0203332c.. - the grass / leaf cover cells (plane 1 0x5c..0x5e in that corridor) change the dash; that is why the game's dash is slow there (x 786 -> 839 in ~35 frames) while the port's is not. Next: read blocks 0x2033338..0x2033564 / 0x203392c / 0x2033ca8 / 0x20340a0 of the draft (/tmp-style: `python tools/arm_lift.py 0x02032474`), port the cell effect, then flip tests/test_lockstep.py::test_rocket_path_matches.

## Lifters finished (this session)
- [x] rspc/arm/lift.py (exact): 2921 / 2921 routines. Fixed: blocks now end at an unconditional return (the old build ran on into literal pools: 95% of "unsupported" was data), mrs / msr, swp, blx reg / imm (Thumb BIOS stubs), swi (BIOS HLE: Div, Sqrt, CpuSet, CpuFastSet, waits), CP15 mcr / mrc, PLD, exception returns, DTCM / ITCM in Mem. Checked on real calls: 162 / 162 agree over five game states.
- [x] tools/arm_lift.py (readable): 2921 / 2921 lift and compile (long multiplies, DSP multiplies, adc / sbc carry, ldm / stm, push / pop stack, blx, loops, block-machine fallback).
- [ ] More --live runs on other game states (garden, town, battle) and a stricter quiet-CPU comparison; a field-name pass for actor structs; switch recovery; propagation clean-up (see docs/lifter_coverage.md).

## Bush dash (Forewood leaf room)
- Plane-1 codes 0x5c/0x5d/0x5e are passable during a dash; each bush object freezes the dash 9 frames, plays SE 0x93 and drops the dash speed to 4.25 px/frame (Rocket.bush_hit). Apple test now accepts "caught" as in the emulator trace.
- Still open: lockstep path test (expectedFailure), pots 0x58-0x5b, remaining Forewood boss rooms.

## Pots (Forewood)
- Pots = 2x2 blocks of plane-1 code 0x58 (stages 65, 67, 71, 76). ForestRoom5/N: a dash passes through, breaks the block (plane 0/1 cleared) and is held 10 frames (speed kept). Not ported: pot picture removal (needs a recorded tile patch), pot drops, SE.

## Pots, picture (room 4 / stage 67)
- PotMixin (game.py) shared by ForestRoom4 and ForestRoom5/N: a dash passes through pots/bushes (probe-based DASH_PASS), breaks the 2x2 pot block, holds 10 frames. Recorded from the emulator (room 67, dash from 56,320): the 4x4 tile art becomes the floor pattern [[0x51ea,0x51eb],[0x520a,0x520b]] indexed [y%2][x%2] (POT_FLOOR[67]). Stages 65/71/76: floor patterns not yet recorded (collision only).
- Fixed: the port's dash bounced off pots because the solid override tested the actor centre, not the four terrain probes.

## Script command 10
- type 10 (0x020a9ab8) = SetAnim(target actor, anim u16, direction s8): script_cmds.set_anim (+test); per-frame handler waits for the anim-finished flag (+0x1e bit 1) - not wired into the live VM yet (no live env implements flag_set/actor; see script.py hook).
- Next: wire an actor-table env into LiveScripts so the script_cmds handlers (10, 26, 39, 42-47) run live; then command types 18, 2, 23, 55, 16, 22.

## Script VM + actor table (correction)
- Verified against all commands in ppt_data.bin: the ARM start handlers get a pointer at the command header; 0x020aa294 stores the type byte and skips [type][len]. So argument bytes start at the actor id (no pad): 47 = [actor][value], 43/44/42 = [actor][value], 39 = [actor], 26 = [mode][flag u16], 19 = [first][second], 10 = [actor][async][anim u16][dir u16]. The earlier "[actor][pad]" layout in script_cmds.py was wrong and is fixed (tests updated).
- New: rspc/engine/script_env.py (ActorEnv: flags, 64-actor field table, aliases, events) and tools/run_scripts.py: all ppt_data.bin sub-scripts run through the VM, 17484 commands, 0 raise, 1 script (entry 21 @0x3e5e) does not end. Unported types by count: 18 (1249), 2 (907), 23 (896), 22 (647), 16 (604), 21 (591), 55 (572), 19 (406), 4, 54, 50, 40, 20, 31 ...

## Command 18 (actor operations)
- rspc/engine/actor_ops.py: command 18 = [async u32][op u32][params u32...], ops dispatched through the 138-entry table 0x0212d94c. Front-end ported (script_cmds.actor_op); ops 0 and 18 ported; all 155 op handlers lifted to docs/lifted/actor_ops.py (`tools/arm_lift.py --ops`). tools/run_scripts.py lists which ops the real scripts still need (most used: 18 itself in the data = "global byte", 25, 69, 1, 75, 3, 122, 131, 26, 63, 104, 0).
- Many ops call engine routines (0x020bdc28, 0x02113a78, 0x020de514 ...) - each needs a dossier (tools/handler_dossier.py) before it can be written.
- Actor ops now ported (rspc/engine/actor_ops.py): 0, 1, 7, 18, 19, 41, 54, 58, 75, 90, 101, 122 (op 122 looks the id up in the ARM9 table 0x02127400 and sets chapter flag 944+i). Remaining most-used: 25 (57), 69 (57, switch in 0x020bdc28 on ids 81..158), 3 (45), 131 (42), 26, 63, 104, 24, 32.
- Ops 25 (carried items to the bag / release), 104 and 106 (condition byte 0x02213f18 := 1 / 2; flag array 0x0213b1a8) ported. Open question: the reader stub 0x020de520 reads 0x02213f1c, not ...18 - find which script command consumes the condition before relying on it. Op 69 (0x020bdc28) is a UI/effect spawner (loads resources, creates OBJ actors): needs recordings, not a register port.
- 0x020de52c is not a language switch: it reads the script result byte 0x02213f18 (set to 1/2 by actor ops 104/106...); command 19 picks its first argument when it is 1. Lifter helper renamed script_result(); env.result().
- Ops 63 (win_data panel show/hide), 131 (first-time award: aed8 -> award number table read from the jump table at 0x020a2360) ported. Unported ops now emit ("op", n, params) events so scenes can model the effect. Most of the remaining ops call resource-loading / OBJ-creating engine routines (0x0201d9fc, 0x020c6540, ...): treat them as recorded effects (emulator capture), not register ports.

- Mole AI traced (docs/forest_notes.md 'Moles'): state machine 0 walk / 1 wind-up / 2 / 3 rush; the shared update handler 0x020353f4 (1700 bytes) still to be read and ported. Chest capture in room 65 failed (no chest actor in that save state).
- `tools/arm_lift.py --actors` -> docs/lifted/actor_handlers.py: drafts of all 223 distinct actor-type handlers + the 60 most-shared helpers (280 of 283 lift completely). Mole AI = the mode dispatcher 0x02060c28 (switch on +0xc1, calls the shared enemy movement routines 0x02030514 / 0x02031f7c): the common enemy framework is the next real porting target (dossier per mode case).
- rspc/engine/terrain.py: the terrain-code effects read from 0x02030514 (layer 0x23/0x36/0x37 -> 1, 0x24 -> 0, rails 0x25/0x26, conveyors 0x60-0x63 3 px/frame, forced walk 0x85-0x88, water edge 0x52/0x53/0x66); track_layer uses it. Not yet applied: conveyors (only stage 4 has 0x62), forced walks, water edge mode.
- rspc/engine/combat.py: first part of the generic hit routine 0x02031f7c (flags, HP -= attacker damage, dead bit 4, state 0x80, hop +1, hit-stop 10). Read from the code only - NOT yet checked against an emulator trace (do that with a mole / Swotsy hit before wiring it in). The rest of the routine (knock-back by attacker kind +0x54 = 2 / 0xf ..., sounds, effects) is still unread.
- MoleActor (forest.py): burrowed mole hit by a dash = combat.take_hit (HP 4 -> 3, checked against DeSmuME: state 0x80, hit-stop 10, flags 0xb0003) and the recorded two-hop flight (rspc/data/mole_hit.json) to 244.75; lands standing (state 0 / anim 0). Open: the mole's chase state machine (walk 0.45 px/frame / wind-up ~61 f / jump with z lob / recover ~50 f) in the mode dispatcher 0x02060c28, hits on standing moles, 0 HP, moles of rooms 71 (21 of them).
- Mole chase cycle measured (docs/forest_notes.md): wind-up 61, jump 44 (25.5 px), landing 50 frames; the walk is RNG driven (0x02019b6c) - needs the game's RNG state before the port can be exact.
- rspc/engine/rng.py: the game's RNG is a plain LCG (state u32 at 0x021487c0: s = s*0x6c078965 + 7; result = (s>>16 & 0xffff) | (s & 0x7fff) << 16), verified against 200 frames in DeSmuME. The port's leaves / water / mole code still use Python's random: seed GameRng from the game's state at room entry and replace it to get identical choices. tools/dis_range.py START END disassembles any ARM9 range. The mole AI proper is the mode switch 0x02060434 (switch on actor byte +0xa 0..8 and 217; the RNG calls at 0x020606a0, 0x020606d4, 0x02060b84) - 1.5 KB still to read.
- tools/refresh_all.py: one-command regeneration + report; tools/gen_arg_layouts.py: argument layouts of 70/87 command types derived from the handlers and validated on all real commands (script_cmds.decode); commands 21 and 55 ported.

## Task list (kept in the session task tool; summary)
Done this round: command 2 (place actor); actor ops 32, 55, 70; water/leaves share rng.GameRng; terrain/pot items checked (nothing applicable in reachable rooms); mole AI located (state machine 0x0205f0a4) and states 1-3 ported (wind-up 61, jump 34 air frames at 0.75 px, landing 50) with an approximate sensor box.
Open: commands 16 / 22 per-frame semantics; mole state 0 walk (helper 0x0206b490) + sensor box + knock-back + states 4..15; remaining actor ops that call engine routines (record as effects); per-room RNG seeds; chests / prisoner boxes (capture needs an earlier save state); Bough Beater / His Royal Wobbliness / tank scenes.
- Command 16 = screen fade (rspc/engine/fade.py, FadeOp; ActorEnv runs it per frame and logs ("fade", group, level>>8) events): code%4 direction, code//4 register group (blend / master brightness of engine 0 / 1), step 0x1000/frames. Command 22 (wait until the camera reaches actor u8) still needs a camera in the env. The one script that never ends (entry 21 @0x3e5e) waits on a type 5 wait that is released by the game - not a bug.
- Mole walk: the AI drives the actor with pad bits (+0xac/+0xae, A = attack trigger); the writer of those bits is not found yet (not a plain CPU store into the actor). See docs/forest_notes.md 'Mole walk'.
- rspc/engine/ai.py: enemy pad / wander / walk velocity (checked against the mole trace); the brain modes of 0x02060434 are the next step (docs/forest_notes.md 'enemy brain').
- Mole trigger refined (32-frame gate, slot phase); walk sub-machine 0x0202e2d8 read (docs/forest_notes.md 'brain mode 0xd9') but not ported.
- ChaseBrain (ai.py) matches the real mole brain frame by frame (tests/data/mole_brain_trace.json); MoleActor.think walks + attacks with it. Open: walk start lag (4 frames), blocked direction from collision, shared RNG consumers, other brain modes, Rocket knock-back.
- Stage 71's 20 moles (slots 8..27) are spawned with chase brains from the spawn list (burrowed on leaf cells); slot 63 (type 8, param 1) left out - unidentified.
- Rocket knock-back from a mole jump replayed from the recording (rocket_knock.json); mole sensor/contact boxes still guessed (4.25 along, 12 across). Open: blocked direction, walk start lag, hurt animation (anim 9), HP in the HUD.
- Heart HUD = win_data.bin entries 16 / 18 (see docs/forest_notes.md); hurt anim 9 and invulnerability not ported.
- docs/STATUS.md: refreshed status block (python tools/refresh_all.py --quick). Heart HUD: win_data sprites are OBJ strips drawn by the game's own code; replaying them needs OAM recordings per HP value (oam_hp7 / hp6 recordings made with tools/emu_record_oam.py work: next step is to filter the heart entries and draw them with OamReplay).
- rspc/engine/angle.py: the game's atan2 (0x02000e28), direction byte (0x02037adc) and sine table reproduced exactly (the atan table = round(atan(i/128)*8192*4/pi); SIN = trunc(256 sin(2 pi i/256))) and verified against the lifted routines over 1000 random inputs (with the hardware divider stubbed). With it script commands 23 (walk to a point, 0.25 px sub-steps x speed), 4 (hop: vz, gravity 0x40), 27 (flag test -> result byte), 24 (sfx), 19 (pick by result), 40 / 54 (spawn an actor type) run in script_env (ActorEnv). tools/run_scripts.py uses instant walks for coverage.
- script_env: command 31 (hop to a point), 35 (actor flag bit 1), 36 (screen alpha event) added. Left among the frequent command types: 50, 29, 25, 56, 51, 52, 14, 37, 15, 45, 8, 13, 20 (see tools/run_scripts.py).
- command 52 (actor to screen centre) added; heart HUD is a BG draw (docs/forest_notes.md correction).
- Hearts HUD done (hud_hearts.py, hearts.json): pixel-exact vs DeSmuME for HP 7/6/3. Next for Rocket's hurt state: hurt anim, invulnerability window, HP 0.
- Rocket: hearts + invulnerability blink + game over scene (forest_gameover) done; hurt sprite (anim 9) and what follows the game-over Results board are open.
- Rocket's hurt pose = WALK set anim 8 + facing (measured: anim 9 at facing 1); used during the knock-back.
- The leaf challenge is now an in-game scene (game.LeafChallenge): continues from the countdown in the same two-screen window (no window swap, no dev overlay text); main.py leaves opens it directly; app.py's leaf mode remains only for the dev viewer (F2 / water).
- Dialogue name tag: set in font_data.bin entry 0 (the body stays entry 1), clear background in every box (DialogueBox.TAG_MODE default 2, draw() used mode 1 before = white tab). Verified against the real tag tiles ('Stony': 3 of 4 tiles identical; the last tile differs by one trailing rim pixel).
- Elasto Blast room: the two signs are carry.Carryable objects (dash knocks them up: z 769 / 1509 / ... g 28, 1.25 px/frame, 10 frames hit-stop on both - 95 of 96 recorded frames identical), Rocket catches / carries / throws them; the signs animate (frame 0/1 from the recording) and the upper screen shows the real "Press START to exit tutorial" objects (tutorial_start_text.json, recorded OAM).

- [x] Garden free-walk (bat Rocket): walking bounce (21-frame hop, z table from the real +0x14 trace, shadow stays on the ground), message 39 repeats every 1200 free frames (counter restarts when the box closes); StoryScene camera held while waiting for A (no edge shake).
- [x] Garden flowers animated (stage_bg entry 72: 8 frames x 7 game frames, tiles 1020-1023 of the back layer) in GardenFree and the garden story scenes; game loop runs at the DS's 59.826 Hz (leaf timer was 0.3% fast).

## Player movement: 1:1 port of Rocket (the actor of type 115, ARM9 0x020805b8 state machine + mover 0x02032474..0x02033b30)
Method for every item: record the real actor (+0x00 x, +0x04 y, +0x08/0x0c v, +0x10 vz, +0x14 z, +0x1f facing, +0xa8 anim, +0xb6 state) per frame from a save state with scripted keys (tools: scratchpad lt11/lt12 style harness, DeSmuME loads one emulator and reloads the state), run the same keys in the port (Rocket.step with the room's solid() / the scene) and diff frame by frame until the lists are identical; then pin it in tests/test_physics.py.
- [x] Walk: 1.5 px/frame (0x180 24.8), x0.8 on diagonals, wall stop positions of the leaf arena (left 32.5, right 223, up 32, down 159.5) identical to the real game.
- [x] Press frame: A pressed with a direction held still takes that frame's walking step (state 1: 1.5 px), then stands.
- [x] Dash release: state 0x72 (114) holds the release frame, the burst moves from the next one (v = power / 2^k, 16 / 8 / 4 / 2 / 1 px at full charge); the old port started one frame late.
- [x] Dash box: a dash is tested at the leading edge of a 16 x 15 box (x-8 / x+7, y-2 / y+12), the other axis on the centre line (a 7 px corridor still lets him through); walking keeps the point probe.
- [x] Burst cut by the wall: the first step is cut to floor(free run / 2); the burst length still comes from the stored power, the speeds from the cut power; a cut dash is never the glow dash; the burst turns round when a step ends < 3.5 px from the wall.
- [x] Bounce: 15 rows of state 6, the next move 16 frames after the hit; the blocked fly step does not use up one of the 10..16 fly frames; fly frames: 10 + (power - 1536) / 1024 up to 16, glow 16 (leaf arena: 1 + 15 frames in total).
- [x] Slow-down: speed halves and is cut to a multiple of 1/4 px (3.75, 1.75, 0.75, 0.25), the last 0.25 step is still taken.
- [x] Facing is kept from one scene to the next (Rocket.carry_dir; ForestIntro / ForestBox / ForestBox2 end facing right).
- [ ] Charge power for hold 17 / 21 / 23 frames (real first steps 3.0, 4.0 + 6.0, 6.0 + 7.5 differ from the port's); hold 40 frames in the garden (11.5 vs 11.75 first step once, fresh data says 11.75).
- [ ] Diagonal dashes against walls (the box test, the near-wall turn and the cut are only measured for the four straight directions).
- [ ] Dash against solid actors / bushes / the tall grass slowdown after the new collision box (tests/test_lockstep room 1 dash still differs in the weave: ARM 0x02032474 corridor shift).
- [ ] Hop (A alone): z table (760, -40/frame, 35 frames), hover, landing recovery frames, direction change in the air - re-diff with the harness.
- [ ] Walking collision against actors (NPC boxes), pushing, corner slip for every terrain code (plane 0 low 3 bits, plane 1 codes), ice / conveyor / water.
- [ ] Walking animation: anim id and frame timing per facing (set 0 WALK anim 0..7), the idle blink, the facing change delay (diagonals), the landing pose.
- [ ] Facing after scripts: read +0x1f at the end of every script (cut-scene end states) instead of the default.
- [ ] Bat Rocket (garden free walk): bounce done; the flat sprite set, speed and the 8-direction facing still use the recorded OBJ pieces.
- [ ] Carrying: walk speed while carrying, throw arc (B), the catch.
- [ ] Hurt / knock-back / invulnerability: states 0x8x, blink pattern, speed of the knock.
- [ ] Remove the remaining float arithmetic: store x / y in 24.8 fixed point and use integer shifts exactly as the ARM code (the 1/4 px quantisation of the slow-down is one sign of it).
- [ ] Idle messages of room directors: garden message 39 every 1200 free frames (done); the forest chest's "An Elasto Blast ..." message after 3600 idle frames (see docs/forest_notes.md when verified).

## Reported by the player, still open (forest level 1)
- [x] Idle messages of Swotsy's chest: measured with emu_trace_script from the box scene's end - message 7 ("One Elasto Blast is all I'm asking for") after 3600 frames, then message 8 ("Rocket! You're still there, aren't you?" ...) every 3600 frames from then on, forever (ForestPlay2.IDLE_MSGS, tests ForestChestIdleTests). The first one only shows after a full minute of nothing, the later ones again after each minute.
- [ ] (needs the user's exact moment; the recorded last frames of forest_box / forest_box2 render as closed chest / flat chest like the real game) "The box opening stops at the wrong frame" (the chest-opening cut scene ForestBox2 / the box in ForestPlay): compare the recorded frames with the real animation and fix the last frame.
- [ ] Top screen of the forest levels: the HUD is a still of the last recorded frame; the real one animates (backdrop pattern drifts and pulses, minimap live with Rocket's icon, the 'Zoom out' button) and the minimap should show the zoomed-out view (whole level, explored part light green, grey unexplored, N exit arrow) - build it from the level's terrain plane + visited cells.
- [x] Text box: edge tiles swap to the tile 11 on every 16 frames and the page-turn arrow is two animated tiles (BG2 map cells (6,15) / (6,16)), DialogueBox.n / .arrow.
- [x] Warrior Flute scene waited < 24 frames after the last glyph in its recording: the loop of the 'game waits for A' frames now holds the last frame instead of replaying typing / reaction frames (flute flicker + Rocket gasp).
- [x] Rocket keeps his facing after text boxes (Rocket.carry_dir; forest scenes end facing right).

- Top screen finding: the recorded HUD (forest_intro.json) replays the intro's zoomed-out minimap; the real in-game top screen after the intro is the zoomed-in strip ('TOWN <-', explored part, Rocket's icon) built by BG tile writes that happen after the recording ends, and its backdrop / palette pulse every few frames. tools/emu_record_drive.py (RSPC_VRAM=1) records OBJ + palette + scroll for a save state (240 frames in 60 s) but not the minimap tiles made before the state; the minimap has to be generated live from the level's terrain plane (zoom levels of the 'Zoom out' button).

## Chapter continuation (day 3)
- [x] After the Results board and the night card the real game puts Rocket in his bedroom (room 6, 206.8,104.2 facing down, state 0, NO script / message: traced 4000 frames with emu_trace_script style hook) and the front door leads to the town (room 0 at 256,248, control at once). Ported: ForestReturn -> day3_house (DayThreeHouse) -> day3_town (DayThreeTown: the day-2 town after the iron balls) -> east bridge -> day2_trip (island map) -> the forest trip again (tests DayThreeTests). The recorded forest_return.json is still the Yes branch only.
- [ ] Day 3 differences not recorded: the HUD of the house / town ("4 slimes" in town), NPC positions in the day-3 town (Mother Glooperior, Stony, Swotsy live there; their talk scenes), the house's stairs / upper floor, the third trip's HUD counters (13 slimes to go) and prisoners.
- [ ] Third trip: generic prisoner boxes (actor type 9, spawn byte +9 names who is inside: room 69 -> 19, 75 -> 5, 76 -> 18 + 20, 79 -> 43 / 44, 80 -> 21), their release scripts and messages, then the Bough Beater / His Royal Wobbliness rooms and the tank fights.
- Recording recipe used today for a new section: tools/pipeline/pass1.py STATE PLAN OUT.pkl MAXF END.dst (adaptive A presses only when text calls exist - it stalls on the Results board, press A on a timer instead: scratchpad run_story.py), then emu_trace_script / trace_msgs hook on 0x020ac7e8 (type 12 = message command: bytes [entry u16][offset u16 BE] -> message number via the 0xf8 offsets of the msgdata entry).

## Day 1 room 2 (reported by the player)
- [x] The closed chest (Stony's box, room 2; the prisoner boxes of the platform room) was drawn with toy_sbox set 1 frame 0, which is an EMPTY 1x1 image: the closed chest is frame 1 (30 x 27). Fixed in ForestRoom2After / platform rooms (test ClosedChestDrawTests).
- [x] StoryScene waits for A: a window in which the figures travel through the room is held on its last frame instead of looped (StoryScene._wait_frame; the camera still holds at the loop start).
- [x] Cart scene of room 2 (forest_cart.json): FOUND - the recorded camera list holds spike readings (y 790 / 786 for 2-3 frames inside a steady 824) that StoryScene interpolated, so the view drifted up 38 px and snapped back ("bounces to the bottom"); StoryScene._despike drops keyframes that are undone within 4 frames (test CameraSpikeTests; forest_stony 31 -> 20 and forest_wise 90 -> 73 keyframes were spiky too). Still to verify against a fresh real run: the live cart's boarding (carry.Cart scan) and the first frame of the cut.
- [ ] (old note, kept) Cart scene of room 2 (forest_cart.json, Stony rolled along the rail): the player says it "bounces around to the bottom of the room" and differs from the game. Compare the recorded frames 53..771 with a fresh real run of script 0x1234 (state lf/stony_carried.dst + dropping Stony into the cart) frame by frame; the cut at frame 675 (camera 384,786) and the cart at the room's bottom are suspects. The cart actors (type 4, slots 16 / 17 at 456,920 and 216,920) are not visible in the first visit of the room in the real game either.

## Reported by the player (round 4)
- [x] Name tab: the edge line under the name now shows through the clear tab and swaps with the rest of the edge (DialogueBox._over_edge).
- [x] Sound effects, first part (PlaySE 0x0202fdc0 ids measured with a hook on the real game): A hop 100, Elasto Blast release and every wall bounce 101, B throw 106 (player.py SE_*; test SoundEffectTests). Seen but not yet placed: 127 (pot / object breaking? at frame 31 of lf/e4_touch and 34 of e4_blast), 130 (Swotsy / scene start), 104, 109, 132 (room 4 bomb throw: lf/e4_prethrow), 0x93 (already played for the leaf).
- [ ] Sound effects, rest: picking up / catching, landing, hit, the Warrior Flute (tank prep, intro), chest break, pot break, bombs, carts, doors - hook 0x0202fdc0 while replaying each situation and record (frame, id) per recorded scene (scene_se.json, played by StoryScene at its recorded frames), live rooms call play_se from the handlers that own the event.
- [ ] Music tempo "a little fast": rspc/rom/sseq.py uses seconds per tick = 60 / (bpm * 48) (the SDK's 192 Hz sequencer = 191.96 Hz, 0.02 % off); the audio is rendered at 32768 Hz and the mixer opens at 32768 Hz, so neither explains it. Measure the real song (ARM7 sequencer state / known loop length of BGM 40 in frames) and compare; check the SSEQ tempo commands (0xE1), the 'tempo_scale' hook and the song's bank (note lengths / release).
- [ ] Mail icon (the envelope at the lower screen's bottom-left, x 3..18, y 148..160): shows from the room after the letter (message 15 / script 0x44d, flag 0x11f) on: present in lf/room65 and lf/after_c1, absent in lf/carry_r1. It is not an OBJ and not BG2 map rows 22 / 23 (hearts); find the layer / tiles (compare BG VRAM between a state before the letter and one after) and make it pop up when the letter scene ends, in every later forest room and the town.
- [ ] Cart in room 2: confirm in the port that the cart (toy_toro, actor type 4 slot 55 at 528,920) is visible from the moment Stony is out of the chest (ForestStony's recording shows it from its last pages, ForestRoom2Stony draws it).

## Round 5 (player reports)
- [x] Garden: the free-walk scene starts where the cut scene left Rocket (473,268, left of Hooly / Swotsy / Bo; the recording's later frames walked him down to 544,332 and panned - GardenAfter now ends at 5886); the figures idle in a 23-frame loop of the recording (frames 5849-5871, camera still at 392,176) instead of one frozen frame; the camera follows Rocket at 1.5 px a frame afterwards.
- [x] Screen changes into a new place / card / menu (Game.FADE_INTO) fade to black over 16 frames and in again; the old screen is dropped, top and bottom are cleared before the next scene is built. Cuts inside one room stay hard cuts.
- [x] Warrior Flute scene: the recording lets the flute fly back into Rocket's mouth before the recorded A press; the real game does it after A (checked with the player's save state warriorflute.dst: the flute hovers until A, then it fades within ~16 frames and the box closes). StoryScene._first_change holds the last frame before a sprite sheet goes and plays the reaction from there on A.
- [x] Keyboard: A = DS X, S = DS Y (Game.map_zoom 1 / 0; WASD no longer steers, arrows only). The minimap that would zoom is not live yet (see the top-screen item).
- [ ] Live minimap on the upper screen (zoom in / out with X / Y, the 'Zoom out' button on touch).

## PLAN: make every scene match the real game 1:1 (player report: "make a plan to fix all the things so they work 1:1")
Why things keep slipping: the recorded scenes are replayed from numbers read out of RAM during one run of the game (camera pointer, OBJ lists, A-press frames); where those numbers lie (the camera pointer reading a script actor, a spike frame, an A press that came 14 frames after the text) the port shows something the real game never shows, and nothing in the tests compares a picture with the real one. Fix the cause, not each symptom:
1. [x] (first version written and used: `RSPC_EMU_PYTHON=<emu venv python> python tools/scene_diff.py SCENE STATE.dst OUT_DIR [PLAN.json] [MAX_FRAMES]` -> per page real | port | diff pictures, % of differing pixels outside the box, best shift, and the camera the real picture sits at; forest_wise went from 58-80 % to 1-3 % differing, forest_box is 2 % on every page) **Screenshot lock-step tool** (tools/scene_diff.py): for a scene, load the real save state of its start, press A on the recorded schedule, take emu_shot screenshots of the lower / upper screen every N frames (and at every page's waiting frame), render the port's scene at the matching frame and write a side-by-side + per-pixel diff report (images in the scratchpad, never in the project). Run it for every recorded scene and every live room; the report is the to-do list. Needs: the start state of each scene (lf/*.dst list in docs/PIPELINE.md), the page schedule from the scene JSON.
2. [ ] **Camera**: derive the lower-screen camera from what the screen really shows (BG scroll registers are only the shake offsets here; use the emulator's rendered frame: find the stage offset by matching the screenshot with the stage image) instead of the camera pointer; store only the numbers (frame, x, y). Known wrong cases: Wise scene page 5 (port shows the rail, the real game the cliff / tree view), the cart scene (spikes, fixed), forest_look / forest_gate (jumps), day2_balls (1133 keyframes). Replace StoryScene._despike / _check_camera with the measured track.
3. [ ] **Waiting for A**: record, per page, what the real game does while it waits (a 60-frame OBJ recording with no key pressed, from the save state at the page's last glyph) instead of looping the last 24 frames before the recorded press; hold when nothing moves. Done for the flute scene (hold until A), still guessed for the others.
4. [ ] **Sound**: record every PlaySE (0x0202fdc0) id with its frame during the same real runs (scene_se.json) and play them from the recorded scenes; live rooms call play_se from the handler that owns the event (hop 100, dash / bounce 101, throw 106 done). BGM tempo measured against the real song.
5. [ ] **Top screen**: record the real top-screen BG (scroll, palette pulse) and the minimap build per level; live minimap generated from the terrain plane with the X / Y (A / S keys) zoom.
6. [ ] **HUD overlays that appear with the story** (the mail icon after the letter, hearts, slimes to go): find each one's layer, record when the game turns it on.
7. [ ] **Transitions**: fade to black between places / cards (done, Game.FADE_INTO); audit every recorded scene's first and last frame against the real game with tool 1.
8. [ ] **Player movement 1:1** (list above) and **actors** (carts, boxes, prisoners, moles): lock-step per actor with tools/trace_diff.py, one test per measured trace.
9. [ ] **Chapter order**: after each new scene is in, play the whole chapter from the title with scripted keys (RSPC_SCENE=opening, script of key presses) and screenshot every scene change; compare against the real run of the same keys.
Order of work: 1 (the tool) -> 2 -> 3 -> 6 -> 4 -> 5 -> 8 -> 9. Each step ends with the report of tool 1 for the scenes it touched going green, the test suite, a zip.

- [x] Camera of the Wise scene measured (rspc/data/scenes/camera_fix.json: the real picture sits at 384,704 on every page; the recorded pointer said 720 / 874). Method for the other scenes: run tools/scene_diff.py with the scene's start state; where 'the real picture sits at' differs from 'replay', add a [first frame, last frame, cx, cy] range to camera_fix.json.
- [ ] Scenes still to run through tools/scene_diff.py (need their start states / key plans): forest_box2 (lf/forest_after_box.dst is already inside the scene - take lf/box_ready-style state before the dash), forest_stony, forest_cart, forest_intro, garden, garden_after, garden_town, town_*, forest_look / forest_gate, forest_room4_*, day2_*, forest_return / results.

## Playthrough bot (tools/playthrough.py) - plan step 9
- [x] `RSPC_ROM=... python tools/playthrough.py [START_SCENE] [MAX_FRAMES_PER_SCENE]` drives the port headless from the title (opening) through the whole ported chapter: 41 scene changes, ~58,000 frames, about 3 minutes: opening, file select, intro, Boingburg, garden, tutorial, leaf challenge, results, garden after, free walk, town attack / tank / second attack / script, chapter card, island map, forest 1 (intro, box, box 2, carry), room 2 (Wiseguy, Stony, cart), room 3 (look, gate, Mother Glooperior), results, day 2 (house, town, iron balls, bridge, trip), second trip rooms 1-3, room 4 (entry, rescue), the way back, the return, day 3 house and town. Story scenes are driven with A presses; live rooms by the ADVANCE table (teleports into the trigger zones, a dash, the leaf bed cleared, the carry puzzle and the cart throw skipped by setting flags) - those cheats are the parts a player has to do by hand, so they are NOT covered by the bot: Elasto Blast aiming, catching and carrying Swotsy, throwing Stony onto the cart, the rockbomb in room 4, leaf clearing itself.
- [x] Bug found by the bot: forest_mother.json declares 5000 frames but holds 2526 (OamReplay indexed past the list -> IndexError when the scene's HUD ran on); OamReplay.end is now min(declared, recorded) and StoryScene.last is capped likewise.
- [ ] Extend the bot with real inputs for the live puzzles (aim a dash at the chest, carry and throw Swotsy, throw Stony into the cart, bomb the boulder) so the whole chapter is played without flag cheats; then a second pass with scene_diff screenshots at every scene change against the real run of the same keys.

## What comes after day 3 (explored with the emulator this session)
- Day 3 town -> east bridge (x >= 792 at y 436: Rocket state 31) -> the same island map as day 2 (Swotsy: "There are still slimes trapped in Forewood Forest ...") -> the forest again. So the day-3 chain in the port (DayThreeHouse -> DayThreeTown -> day2_trip) is right up to the map; the third trip itself has the same entry as the second (script 0x04b1) with a lower slimes-to-go counter.
- Arena rooms (versus stages 81..83, 512 x 208) are boss / versus fights, not forest rooms: room 82 (reached from room 1 by the exit lf/rm_64_11_82, Rocket appears at 24,128) - walking east to x ~ 264 starts Patty Puss ("Well, if it ain't Rocket. I'm not gonna let no slime get the better o' me, sweetheart."), her Platypunk crew, the VS card and "Let's get it on!": a ball-in-the-goal match on a small platform between two flaming goals (this is the first of the three arenas; 83 is reached from room 78, 81 holds Guaca Moly's tank). The cut scene's text does NOT go through the story-script interpreter (no type-12 commands: pass1 counted 241 text calls and one script request 14 / 518 at frame 150), so tools/trace_msgs / script_messages cannot name the messages; find the caller of the text routine (0x020e0364) for it, then record the pre-match scene with pass1 -> mkspec -> emu_record_drive -> build_story_scene (state lf/rm_64_11_82.dst + walk right 150 frames; pass1 output p82_p1.pkl in the scratchpad: 3 A presses, ends at the VS card).
- [ ] Port the arena match itself (the puck / ball rules, goals, Patty Puss's and the Platypunks' AI, score, win / lose scenes, what the win gives): needs actor traces of the versus actors (types 64 / 65 / 66 in the spawn lists of rooms 82 / 81 / 83) - the biggest remaining piece of the chapter besides the prisoner rooms.
- [ ] The 14 other prisoners (rooms 69, 75, 76, 79, 80: box actors type 9 + their release scripts), chests (37), apples (41), the platform rooms' enemies and carts, the Bough Beater and His Royal Wobbliness scenes.

## Picture comparison of everything playable (this session; tools/scene_diff.py, tools/room_diff.py, tools/monkey.py, tools/playthrough.py)
Result of the first full pass (percentages = pixels that differ outside the text box / hearts row; sprites the port does not draw yet and Rocket's pose count as differences):
- Story scenes (scene_diff): forest_box 2 % on every page; forest_wise 1-3 % after the camera fix (was 58-80 %); boingburg pages 0-1 1.2 % / 0.6 % (the other recorded story scenes - garden, garden_after, garden_town, town_*, forest_stony / cart / look / gate / mother, day2_balls, forest_room4_* - still need their start states or key plans: manifest to write).
- Live rooms (room_diff, manifests tools/room_manifest_a.json / _b.json, states are the scratchpad's lf/*.dst): garden_free 2-4 %, forest_play 0.5-1.5 %, forest_room2 0.3-1.4 % (9 % next to Stony's chest), forest_room3 0.5-6 %, forest_room4 0.3-2 %, forest_room5 0.5-4.5 %, room 69 0.3-2 %, room 82 and 83 0.1-4.5 %, room 78 1.3 % at two points - these match.
- NOT 1:1: rooms 79 and 80 (30-67 % differ: garbled tiles in the port, enemies / chests / carts missing; room 80's camera sits 24-40 px further left than the Rocket-centred rule gives), room 78 near (600, 200) (91 %: camera sits at 186,200 where the port has 256,104 - the real camera rules for the big rooms - limits / zones - are not the simple clamp). Rooms 79 / 80: tile pixels and palettes match the game's VRAM (checked), so the garble is the map data (layer slicing of stages with flag 0x40 / 0x20 in rspc/rom/stages.py) - next thing to fix, with tools/gen_stage_patches.py as a helper.
- Monkey (random keys, every live scene 2500 and 4000 frames, seeds 1 and 7): no exceptions in the 37 live scenes.
- Playthrough (tools/playthrough.py): opening -> day-3 town in ~65,000 frames, no stall (flag cheats for the carry / cart / bomb puzzles).
Next for 1:1: write the scene_diff manifest for every story scene, fix rooms 78-81 (maps, camera), add real aiming to the bot (dash at an actor, catch, carry, throw) and compare the pictures at every checkpoint.

## Rooms 78-81 (task #17)
- [x] Rooms 79 and 80 were garbled because the upper layers drew their tiles from the wrong tile entry. Read from DeSmuME (BG1CNT / BG3CNT are readable I/O registers: char bases, priorities 3/2/1 for BG0/BG1/BG3): flag 0x40 (rooms 79, 82, 83) = layer 1 from the next entry, layer 2 from the room's own; 0x20 = both from the next entry; rooms 78 and 80 take the entry BEFORE their own (rspc/data/stage_blobs.json, tools/gen_stage_blobs.py). After the fix rooms 79 / 80 differ 0.6-2.7 % from the real pictures (were 30-67 %).
- [ ] Room 78 near (600, 200): the poke put Rocket in a wall - not a port bug; manifest point replaced. Rooms 78 / 80 camera rule is the plain Rocket-centred clamp where the pictures agree.
- [ ] Still not drawn in these rooms: chests, enemies, carts, gates (actors), room 81's tank.

## Story scene comparison, round 2 (task #18; tools/scene_diff.py with POKE plan entries ["POKE", x, y])
Found: the recorded camera pointer is wrong in the forest scenes (8-16 px off, spikes, jumps), so the replay's room picture sat in the wrong place. Measured with the real game's pictures and stored in rspc/data/scenes/camera_fix.json: forest_wise (384,704), forest_stony (376,777), forest_room4 entry (224,176), garden_town (160,224). Results now: forest_box 2 %, forest_wise 1-3 %, forest_stony 1.8-3 % (was 36-74 %), forest_box2 1.7-3.3 % on all pages (the real run showed one more page than the port holds: look at what follows the last page), forest_room4_entry 3.1 % (was 59 %).
- [ ] Not comparable yet (start state or timing does not line up): garden_town (real run started mid-scene: 3 pages vs 7; page 0 is 7.9 % with the fixed camera), forest_look / forest_gate (the zone flags are already set in the saved states: need states from before 0x126 / 0x125), forest_cart, forest_mother, day2_balls, town_attack / tank / script, garden, garden_after, boingburg pages 2+, forest_room4_rescue / after, forest_return, forest_results, forest_intro, forest_trip2 HUD. Each needs a save state from just before the scene (the player offered to record them: DeSmuME File > Record Movie + save states).

## Story scene comparison, round 3 (scene_diff now finds the page offset itself when the save state is in the middle of a scene)
- day2_balls (state lf/town_out.dst + walk right): the replay camera jittered 282-346 while the real picture sits at 312,320 / 312,288 / 312,336 -> camera_fix.json; all 24 pages now differ 2-8 % (were ~60 % on 16 of them).
- garden_after (state lf/s03000.dst, offset 5): pages 5, 11, 13, 14 at 5-7 %; pages 6-10 were 43-62 % because the replay camera was 8 px high until frame 3240 (fixed: camera_fix 392,176 from frame 2020). Pages 16-19: the real run measured the picture at 344,164 (the camera following Rocket) but the recorded NPC screen positions are identical from frame 4600 to 5871, so the recorded run's camera did not move - the two runs differ; resolve with a recording from the player's own run (keys + state) before touching it. GardenFree's start camera (392,176 panning to Rocket-centred) rests on the same question: the player's screenshot after the cut scene shows the flower strip on the left, i.e. a camera nearer 344.
- forest_room4_rescue, forest_look, forest_gate: the saved states do not start these scenes (0 real pages); need states from just before.
- [ ] Still not compared: boingburg pages 2+, garden, town_attack / tank / script2, forest_intro, forest_cart, forest_mother, forest_results, forest_return, day3.

## Name entry (task #22)
- [x] New scene `NameEntry` (rspc/engine/game.py): title -> name entry -> story crawl (FileSelect stays reachable with RSPC_SCENE=fileselect). Backgrounds rebuilt from the real screen's load plan (rspc/data/scenes/nameentry.json, tools/gen_nameentry.py), gears + slimes replay a 400-frame OBJ recording, the cursor box and field underline are the recorded sprites moved to follow the input. Arrows move over the two letter blocks, Z types (max 8), X deletes, Enter -> "Are you sure?" Yes/No (empty name = Rocket). Name stored as game.player_name.
- [ ] Not yet 1:1: dialog box is drawn approximately (no real picture captured yet), "?" glyph not drawn, touch-only buttons (Delete, A<->Ä page, OK) are not clickable (keys X / Enter used), typed letters' exact spacing/ink unverified against a real screen with letters.

## Playthrough bot with real inputs only (task #19)
- [x] `tools/playthrough.py` no longer teleports Rocket or sets flags. It holds / presses keys (arrows, Z = A, X = B, Enter = START) through `pygame.key.get_pressed` and the `pressed` set of `Scene.update`, exactly as a player's keyboard would; `tools/bot.py` holds the engine: A* path search over the scene's own terrain test (`solid` / `_free`) with the layer switches of plane 1 (ramps up to raised floors), stuck detection and re-planning, `dash_dir` (hold A + arrow, release), `aim_dash`, `fetch` (blast a carryable, chase it, catch it) and generator policies per scene.
- [x] Played from the name entry to the end of what exists (day 3 town): name entry (type, START, Yes), tutorial (blast / catch / throw a sign, START), the 60 s leaf challenge (the bot picks the dash lines that cross most leaf cells with the game's own clear rule; ~1900 frames), garden free walk, forest room 1 (box blast, Swotsy knocked, caught, carried west and thrown with B, letter, exit), room 2 (Stony's box, Stony caught and sent to the cart), room 3 (up the ramp to the raised floor, box blast), town day 2 (balls scene, bridge), second trip (rooms 1-3), room 4 (wake the rockbomb, catch it, throw it from 96 px so it goes off beside the boulder, walk to the box), the way back with Blubba (rooms 3, 2, 1, return), day 3 town. `BOT_CAPTURE=DIR` saves both screens every 300 frames.
- [x] Port bug found by the bot: day 3 town started Rocket inside the door row of the wall (y 248, measured but the port's terrain test blocks every step), so he starts at y 252 now. Port bug found by the bot (hidden by the old teleports): in room 3 on the way back, Rocket stops at x 9.0 against the room edge, so the exit zone `x <= 8` could never be reached; `ForestRoom3Back.BACK_ZONE` is widened to 9.5.
- Tests: `tests/test_bot.py` (key maths, a walk through the garden exit, paths round walls and up a ramp, the leaf policy clearing leaves); `RSPC_SLOW=1` adds the whole playthrough (about 10 minutes).
- Not covered because the snapshot has no live scene yet: day 3's third trip (rooms 72-75), Patty Puss, later chapters; the bot gets a policy as soon as such a scene exists (add it to `POLICIES`).

## Screenshot diff, rebuilt (tools/shot_diff.py)
- [x] py-desmume reinstalled (`python3 -m venv emu_venv; emu_venv/bin/pip install py-desmume`; run with `LD_LIBRARY_PATH=emu_venv/lib/python3.13/site-packages/py_desmume.libs`). The old save states and movies are gone, so the real side now boots the game and plays it with A presses (and START after frame 1500): `shot_diff.py real OUT FRAMES [EVERY]` (about 180 frames/s). The port side is the input-only bot with `BOT_CAPTURE=DIR BOT_CAPTURE_EVERY=6`.
- [x] `shot_diff.py match REAL PORT [REPORT [PAIRS]]` finds, for every port picture, the nearest real picture (4x4-averaged grey, both screens), writes the median / worst distance per port scene, the 32x32 blocks that differ most, and the blocks that animate in the real game over the matched stretch but stay still in the port; PAIRS_DIR gets real | port | 3x difference pictures (kept outside the project). First report: docs/shot_diff_report1.md (opening .. result; later scenes have no real counterpart yet because the real run was only 14,000 frames of A presses).
- First findings (opening to the leaf challenge): the title (opening) matches pixel for pixel except the PRESS START blink; the intro's text crawl matches (median distance 2.1); the other scenes' distances (boingburg 11, garden 7, tutorial 16, leaf challenge 14, result 12) come from different moments being matched (typewriter progress, the real run types "RocketGS" through the name entry, the real leaf challenge is lost while the bot clears it), not from drawing errors seen in the pairs. The tutorial's "animated in real, still in port" blocks are the sign / Rocket moving, not the room (the orange slime-face wall is still in both).
- Not possible yet (needs a real-game driver that reads RAM and makes save states at each scene, then a pose-matched compare as the old tool did): anything after the leaf challenge, day 2, day 3 and the later trips; porting past day 3 starts from recordings of those scenes in the real game.

## Real-game driver (tools/real_bot.py)
- [x] Plays the REAL game in DeSmuME with keys only and writes a save state + picture at the start of every phase (outside the project; `NN_phase.dst`). Phases: boot (logo, title, name entry, story, to Rocket at (64,56)), leaf (the port bot's leaf policy run on a shadow port scene fed the same keys; real vs port position logged), garden_free (draft: A* over the port's terrain on the real position; the real game was still in the tutorial card there, so it never regained control: needs the tutorial/garden phases of the real game).
- RAM used: Rocket x/y (24.8) 0x02143b20/24 (Rocket (64,56) at the leaf start confirmed).
- Finding 1: from the first step the port's walk matches the real game to <1 px (drift 0.0 over 2,700 frames once the shadow takes the real position every frame); the port's blast (hold A + arrow) differs from the real one by 1.2 px at the first blast (leaf frame 116, y 116.2 vs 115.0).
- Finding 2 (corrected after tracing): the port's leaf-clear rule is fine. The real cleared-cell counter (0x0213af68) and the port's tile count end equal (59/59 at the stall); the stall was the BOT's: lines were scored over 100 px although a blast flies ~45 px, and walks stopped 3 px short of a start spot, so the last leaves in the bottom row (tiles (10,16), (20,16)) were never crossed. Fixed in tools/playthrough.py (48 px lines, finer fallback grid, tile-exact start spots). With that, the REAL game clears all 61 leaves in 963 frames with the port's keys (Hooly's "No one likes to be ..." follows; save state kept outside the project).
- Finding 3 (open): the real counter leads the port by 1-4 cells during the first blasts (e.g. real 3 vs port 0 at leaf frame 31, port state "launch"), then they agree again. Either the real game clears on the launch/burst frames too (the port's rule says only after the burst) or the port clears one frame late. Next: step the real game frame by frame through the first blast and compare the counter with Rocket's state.

## First blast traced against the real game (tools/real_bot.py states, py-desmume)
- [x] The leaf rule is exact: the real cleared-cell counter equals "tile of the previous frame's position + 4 neighbours" frame for frame in a recorded blast (lag 1 reproduced every count), so the early lead seen earlier was the port's start position / burst, not the rule.
- [x] Blast burst length fixed: `1 + power // 2048` (was 1/3/4/5 with no 2): real 18..63-frame charges: 1,1,2,2,3,3,4,4,5. Blast speed is a multiple of 1/4 px: floor((3 + power/2048) * 4) / 4. Both verified frame by frame (burst steps 16,8,4,2,8,7... match). tests/test_physics.py::RealBlastTable.
- [x] Fly length fitted (45 charges, 18..62 held frames): with the stored power quantised to whole 256s for the blast (the charge itself runs +128/frame after 4096), the power formula is right except at eight held counts, listed in `Physics.FLY_BY_HELD`; every step list (burst, fly, slow-down) then equals the real game's for all charges 19..63 (poked into the open, blast left). tests/test_physics.py.
- [x] Right wall of a blast: the real dash box reaches 12 px right of Rocket (was 7; measured left 8, right 12): real turning points on the right wall are now matched for 8 of 10 charges.
- [x] Short charge: 17 held frames (real 18 with the harness's extra frame) is a blast (3 px x 8, no burst), 16 a hop: release threshold `n > CHARGE_START`, FLY_BY_HELD[17] = 8.
- [x] Wall: a blocked LAST fly step now bounces like any blocked fly step (it used to fall into the slow-down and creep along the wall): 30-frame blast to the right wall turns at 208.75 like the real game; the left 60-frame blast was already exact (my earlier "7 px early" came from a measurement artefact).
- [ ] Open: a 46-frame blast started at x 130 (y 96) turns 4.7 px before the real one while the same blast from x 140 / 150 is identical - start-position dependent (leaf-bed tiles at the start under the charge walk?), not a wall rule; vertical blasts not compared (aim half-turned in the poke test).

## Player movement against the real game (round: walls, diagonals, the pad bug, the lifter)
- [x] **Measurement bug found and fixed (tools/real_bot.py `Real.load`)**: a DeSmuME save state keeps the keys that were held when it was saved; every state loaded after "right was held" kept RIGHT pressed (the walk to the first step). That made vertical blasts drift sideways and shifted held-frame counts in the earlier blast measurements. `Real.load` now clears the pad. With a clean pad every free-flight blast (all 8 directions, charges 17..63) equals the port; the fly table survived the re-check (47 of 47 charges).
- [x] Diagonal blasts: the slow-down halves the UNSCALED speed (3.75, 1.75, 0.75, 0.25) and the 0.8 diagonal factor is applied to each step (1.4, 0.6, 0.2); the port halved the scaled speed. A diagonal blast step that meets a wall is cancelled whole (no sliding before the bounce).
- [x] Walking: the real game does NOT slide when a diagonal walking step is blocked (down+left and down+right at a hedge corner both stand still, down alone slips round the corner at 1 px/frame), whereas the port's rooms move axis by axis. The bot now presses one axis at a time when stuck on a diagonal (tools/bot.py), which got the real driver through the garden (phase garden_free ok: leaf challenge cleared by the port policy in 963 frames, the garden walked to the south exit, the town scene starts).
- [ ] Port the walking collision exactly: fuzz samples (tools/walk_fuzz idea: poke Rocket at random free spots of a room in the real game, press a direction for 3 frames, record the step) show diagonal cancel, corner slip and slanted slides (steps like (-1.0, 0.14) at a diagonal wall). The routines are known: direction -> step vector 0x02037984 (speed x direction table, diagonal x8/10 through *0x66666667), the per-frame walk uses 0x02037c50 / 0x02037dc8 / 0x0202b6b4 / 0x0202b578 (terrain planes). Fastest way: run those through the exact lifter (`rspc.arm.lift.Runtime` on the RAM image of a save state) as an oracle in a fuzz test, write the clean version from the readable draft (`tools/arm_lift.py 0x02037c50`), and share it between all scenes (GardenFree and the others have private axis-separated copies).

- [x] **Plan written: docs/PLAN_movement_and_playthrough.md** (actor-move routine port -> use everywhere -> dashes/bounces through it -> speed tests -> side-by-side playthrough of the whole game). Oracle done: tools/walk_oracle.py (exact lifter on a RAM image; 57/57 agree with the real game), tools/walk_rule_fit.py (any port movement vs the oracle; today the axis-separated rule disagrees on ~5 % of samples: cells the game refuses, diagonals it allows, slanted slides).

## Movement + playthrough plan (from docs/PLAN_movement_and_playthrough.md) - work list
- [x] T1 (done: rspc/engine/actor_move.py equals the game's routine, 0 differences in 2500 real-terrain and 2500 random-terrain samples, box measured edge by edge: x +-7.625, y -2..+12; leading-edge probes, one-sided block slips sideways by the step length, diagonals cancelled whole except two opposite corners; same routine for any speed, so dashes use it too; tools/walk_rule_fit.py, tests/test_actor_move.py) Port the actor-move routine 0x02032474 (+0x0202b450, 0x0203752c) as rspc/engine/actor_move.py; exit: tools/walk_rule_fit.py 0 mismatches on 20,000 samples per stage type; (position, direction, result) vectors replay in tests
- [~] T2 (Rocket's walk in every ForestPlay scene via probe() with its fitted +-8 box, GardenFree exact: tools/walk_lockstep.py real vs port 0.000 px drift over random key holds; diagonal step is 307/256 = 1.1992 px; rooms with a different box still need their own measurement) Use it for Rocket's walk and every scene's private mover (GardenFree, towns, forest, houses, NPC/enemy walkers); exit: lockstep tests green, trace_diff no walking divergence
- [ ] T3 Dashes and bounces through the same terrain rule (DASH_BOX / BOUNCE_NEAR / _free_run out; glow dash, hit-stop, slanted walls); exit: blast fuzz equals the real game including walls
- [ ] T4 Time-to-cross speed tests per scene vs the real game's frame counts
- [ ] T5 Real-game driver for the whole game, side by side with the port (shot_diff + trace_diff + frame counts per phase). Done so far: boot, leaf challenge, garden, south exit
- [ ] T6 Scenes after day 3: record from the real game, port with the lifter draft, add to both bots

## Status after the movement / playthrough round (this session)
- [x] T1 actor-move routine ported exactly (see above). [x] T2 Rocket walk in forest scenes + garden through it; walking lockstep 0.000 px.
- [~] T3 dashes: box +-7.625 from the game's routine; blast_lockstep.py (new) says free flight and left/right wall blasts are exact, vertical-wall blasts and a few diagonal wall blasts are still 1-4 px off (the burst-cut heuristics `_free_run` / BOUNCE_NEAR were fitted to the old box and sit on top of ForestPlay.solid's own +-8 / -3 / +11 probes; next: send dashes through actor_move.move_by with the scene's probe() and delete the heuristics).
- [~] T4 speed: per-scene timing is now measurable (tools/side_by_side.py + side_by_side_report.py, docs/side_by_side_report1.md): the real story narration is ~480 frames slower than the port's, the real leaf countdown starts later; fix the port's story/scene lengths from those numbers.
- [~] T5 side-by-side playthrough: open-loop replay of the port's keys works until the leaf challenge (~4300 frames); beyond it the real driver has to be closed-loop (phases in tools/real_bot.py: leaf and garden done; next phases: garden_town, town attack scenes, chapter card, world map, forest rooms).
- [ ] T6 scenes after day 3 (not started; needs the closed-loop real driver to record them).
- [x] Blast into a wall that is already touched: the real game does not move at all (the port bounced away); fixed (player._start_dash). tools/blast_lockstep.py after it: free flight, left/right walls, vertical walls: exact on 10 of 10 vertical samples except blasts started from the bottom wall; walking into the arena's bottom wall stops 1.5 px earlier in the real game than the port (box bottom 12 fits the garden; the arena probably differs, to be measured with the oracle on an arena RAM image).
- [x] Dashes through actor_move.move_by (player.DASH_THROUGH_MOVE) were tried and are OFF: diagonal wall blasts got much worse (the game's dash tests the leading edges only, the walk tests four corners), so the dash keeps its leading-edge test with the new +-7.625 box.

## Real-driver phases after the garden (tools/real_bot.py, all closed-loop, A-mash plus probes of "does Rocket answer the pad")
Run from a state: `real_bot.py OUT garden_town town_to_forest --state STATE` (states and pictures stay outside the project).
- [x] garden_town: A through script 0xb03, then walk south past y 391 (real: control at 1,680 frames, room change ~2,300).
- [x] town_to_forest: 240 frames south starts Big Daddy's stand; A through attack, tank, Platypunk boss, "thrown all the way to Forewood Forest", map: control in forest after ~9,060 real frames (port scenes town_attack..forest_intro to be compared by frame count: T4).
- [x] forest_play: first forest room, the port bot's route on the real position; the room changes at x ~497 (a cut scene then returns to the forest, control after 1,357 frames).
- [ ] next: forest rooms 2.. (each: route via the port policy, map-size change = room change, story_control after), then the first battle / boss, day 4 and on; every new scene is recorded (positions, flags, map changes, frame counts) and ported with lifter drafts (T6).

## Plan for what comes next
1. T5 (closed loop): add one phase per room/scene; each ends with a checkpoint state (outside the project) so any later phase can be started alone. Per phase log: real frames, the port's frames for the same span, map signature, position error at the end.
2. T4: from those logs make `tests/test_scene_timing.py` (reference frame counts in numbers only): story scenes (town_attack ... forest_intro), leaf countdown, narration; fix the port's delays until equal.
3. T3 leftovers: bottom-wall walk in the leaf arena (1.5 px), diagonal wall blasts (leading-edge rule from the dash routine; trace its ARM9 routine with the lifter oracle as for walking), glow dash, actor hits.
4. T6: for each new scene after the town: trace script and map changes from the real run, write the scene JSON from numbers only, port behaviour with the lifter, compare side by side (shot_diff) and with lockstep position traces.

## Forest rooms 2.. on the real game (findings, this session)
- Port policies ("forest_carry", "forest_room2" ...) do not work on the real game as they are: they read the PORT scene's actors (Swotsy, Stony, boxes), only Rocket is synced from the real RAM. Run on the real game they time out
  (4,000 frames each; the real game still scrolls on, with control back after each story_control).
- Tools added: `RealScene` (path search on the real terrain plane in any room, no port scene needed), `phase_forest_nav` (walks east with it: reaches x 1064 of the 1152-wide first forest room), `real_actors()`
  (the game's actor table, 0x11c-byte records from 0x02143b20: x, y, kind).
- At x 1072..1120 (y 112..216) the plane holds a 0x0a wall block (a wooden barricade with a ladder-like top); the way east (x >= 1120, free cells) is behind it; the room is entered 3 times through a (32,32) cut-scene room at x 1064.
  Opening it needs the room's puzzles done first (box / Swotsy / carry): not yet reproduced on the real game.
- Next: (1) drive the real game's puzzles from real_actors() (blast the box that holds Swotsy, catch and carry him, as in forest_play2/forest_carry) instead of the port's actors; (2) or lock-step the port scene with the real one: the port
  plays (its actors known), the same keys go to the real game, resynchronise at scene boundaries by waiting for the real map/actor signature (needs T4's timing fixes first).

## Forest puzzles driven from the real game (tools/real_bot.py: forest_puzzles1 / 2 / 3)
Verified on the real game, closed loop, positions from RAM only (real_actors for the boxes and the cart):
- Room 1 (map 144x32): walking right shows the box (slot 4, kind 0x14, at 608,144) and starts a story; A; walk to 90 px left of it and blast right (fly 60) -> Swotsy is freed; A; carry him west to x 178 (his own
  hint: "you can throw me from here, face town and press B"): face left, B (x key); A; walk north to (690, 60), (694, 6): room 2.
- Room 2 (map 80x136, the plane of this room loads a few frames after the change): entry story, walk to (300, 900) (Wise One story), walk towards Stony's box (slot 4, kind 0x1c, 552,873): story, blast right from
  65 px left; A until it opens; carry Stony north of the cart (528, 868) facing down; throw (B) when the cart (slot 55, kind 0x20) is right below: 15 slimes to go.
- Room 3 (136x86): the path search now models terrain layers (RealScene reads plane 0 and plane 1: t+8, t+16 of the map record; codes 0x23/0x24/0x36/0x37 switch the layer): reached the raised floor (182, 432) and blasted
  the box at (240, 432): Mother Glooperior and the rail ride.
- Real frame counts for the timing tests (T4): room1 box story ~900 + Swotsy story ~1,700; room 2 entry 529, Wise One 2,737, Stony story ~1,630 + 750, cart 800; room 3 look story 553-577, gate 529+, the ride 529 per stop.
- Actor kinds seen (+0x18): 0x28 Rocket, 0x14 Swotsy's box (room 1), 0x1c Stony's box, 0x20 rail cart / platform, 0x16 chest/sign, 0x10 NPC/plant.
- phase_forest_puzzles3 end-to-end run: NOT yet reliable. The walk to (190,460) / (600,100) works (stories at y 542 and at the gate zone), but the loop of "walk -> story -> walk" through the raised-floor ramp
  re-enters the look zone (x 176..208, y 384..544) and the stories send Rocket back to (240, 635) several times (4 passes, ~19,000 frames, no blast). The manual run (look story, gate story, then the
  layer-1 path to (182, 432), dash right) did reach Mother Glooperior and the rail ride; to be turned into a robust phase by reading the story flags (0x125 gate, 0x126 look) from the real RAM (Real.flag) and
  only walking to a zone while its flag is clear.

## Room 3 made reliable (phase_forest_puzzles3, verified end to end on the real game: ~9,800 real frames from the cart's end to Rocket's house on day 2)
- The story flags come from the real RAM (Real.flag): 0x126 (look story, zone x 176..208, y 384..544) and 0x125 (gate story, zone x 592..608, y < 256) are only walked to while clear.
- The cart lanes: rail carts (kind 0x20) run along y ~104 (the open rows below it are free) and push Rocket back along the lane; the planner path to the gate runs along y ~140-160 and ends at x ~589: a short
  RIGHT hold steps into the zone (x >= 592) before anything pushes him.
- walk_real re-plans every 40 frames with no remembered detours and waits when blocked (a cart); long walks use seg=4000 (one persistent plan).
- The prisoner box (240, 432) sits on a raised platform: plane 0 h=1 cells (low nibble 1) x 216.., fenced by h=2 cells at x 200..215, entered from the east over the 0x23 ramp cells (x 320..408, y 248..560). Standing on the
  GROUND at x 182 and dashing at it only bounces off the fence; the blast must start ON the platform at (224, 430) (layer 1, path search goal_layer): then Mother Glooperior's scene starts (~4,100 frames of story), then the
  Results board and the morning of day 2 in Rocket's house (map 32x56).

## Real-game findings, day 2 (driver phases `day2`, `day2_trip`; numbers only)
- Day 2 morning: control at once after 529 frames in the bed (206.8,104.2); the stair column x 207..215 is walkable straight down (y 112..290), the room's plane-0 start cell is in furniture so planning needs a shrunken box; layer: upstairs 1, ground floor 0 (run.layer is carried by the driver, since RAM does not give it).
- Door tile (x 112..136, y 432..440) reached 862 frames after control; town (map 120x76) control 529 frames later.
- Walking east in the town to (313,275): no iron-ball scene happened in the real game on this route (port zone x>=296 is wrong or needs another trigger) - check.
- East exit (x >= 792): the island map, Swotsy's hint; the cursor is FREE (D-pad, ~1.4 px/frame, starts at the house), A on the Forewood icon (cursor x ~120) starts the trip: control in the forest room 1 at (198.5,141.0), map (144,32), "14 slimes to go", about 1,860 frames after reaching the exit. A on the town icon cancels back to town.
- Driver note: DeSmuME's savestate loader leaks an SDL init (abort after ~255 loads), so has_control now probes on the live game instead of loading states.

## Real-game findings, second forest trip (driver phases `trip2`, `room4`, `back`; numbers only)
- Trip 2 rooms 1..3 have no puzzles: room 1 exit = walk to (699.5,20) then UP (map 144x32 -> 80x136, arrives (235,1063)); room 2 walk to (650,800) then UP -> room 3 (map 136x86) at (25,464); room 3: walk to (948,8) then UP -> room 4. Frames: ~1,860 map-to-control + ~930 + ~1,330.
- Room 3 has a rail lane (plane-1 codes 0x33/0x34, row y 104..111, x 144..800): carts push Rocket along it and cut scenes put him back on it (x ~152, y ~104, ~3,600 frames lost each time). Plan routes with those codes blocked (RealScene.AVOID) - the way crosses the lane's east end (x > 800) and runs y~154 below it.
- Room 4 (map 64x48): entry story control at 1,257 frames after the door at (248,341.5). Rockbomb = actor slot 8 kind 24 at (64,112): dash left from (150,112) (charge 24, fly 60) and it ends in his arms; carry to (176,304), face RIGHT, X: it rolls to the boulder face (x 263; boulder = cells x 272..336, y 256..352), blows ~75 frames after the throw, 96 solid cells open. The prisoner box (actor slot 40 at 352,268) must be BLASTED (dash right from (280,268)); walking into it or A does nothing; rescue story ~2,380 frames.
- Way back (rooms 4 -> 3 -> 2 -> 1) takes ~7,300 frames incl. stories; the room 1 exit starts the night story and ends in Rocket's house on day 3 ("4 slimes").

## Real-game findings, day 3 (driver phases `day3`, `trip3`; numbers only)
- Day 3 morning: Rocket wakes at (114,134) UPSTAIRS (not in the bed); stair column x 207..215 down, door tile as on day 2. House to the east exit of the town (x >= 792) takes ~2,150 frames incl. 529-frame settles. Island map: Boingburg 4 slimes, Forewood Forest 13 slimes; same cursor recipe (LEFT 150, RIGHT 55, A): control in forest room 1 at (200,144) after ~1,130 frames, "13 slimes to go".
- IMPORTANT driver finding: never probe the pad (has_control) right after a room change - on arrival he stands on the exit back, the DOWN probe walks out again. Wait ~150 frames idle; mapsig can lag during the transition.
- Trip 3 rooms 1..3 as on trip 2 (~9,400 frames to room 4 with the room-4 entry having no story this time); room 4's EAST edge (cells at x >= 496, y 256..350) leads to a new room 5 (map 50x44 = 400x352), arrival (21,270): a leaf-covered field (plane-1 code 0 cells in a checker pattern), sleeping monsters (actor kind 28, e.g. slot 9 at 216,208), a leaf pile with a shovel at ~(215,72) in the top-left: a dash left into it from (262,72) blows the leaves away and shows a WELL with a handle (no reaction to A, bumping or a dash up). Puzzle not solved yet.

## Room 5 well - what was tried (not solved)
- Geometry (cells): well = solid cells x 192..207, y 64..79 (plane 0 = 0x0a); the pile above it covers a shovel/handle; dash left from (262,70) clears the leaves. South of the well a ring of height-1 cells (plane 0 = 0x01, x 168..223, y 80..127) encloses a 0x11 strip (x 184..215, y 88..119) = the dirt path to the well; Rocket cannot walk or dash into it (a dash up from y 149 bounces back down). Rocket can reach the well's east side only along the top corridor (y 66..72, x >= 216; he cannot go below y 66 there).
- Tried with no effect: A, B, bumping, dashing at the well from the east, walking into it; a thrown squirrel (kind 28 actors are carryable: dash at one from 70 px away, it ends in his arms) flies past the well at y +14 under Rocket's y (so y 82 when he stands at y 68) and a diagonal throw from (245,100) made it rebound to him; the minimap marks the well with the same outlined icon as prisoner boxes, so something has to open it like a box (a hit by a dash or by a thrown/carried object) - the well cells sit at y 64..79 while a throw leaves at Rocket y + 14, i.e. he would have to stand at y <= 65, which the top wall (y >= 66) forbids; try throwing from the east at y 66 with a carried object that flies higher (bomb?), or hitting it with a dash from the NORTH is impossible, so look for another way into the ring (the plane-1 0x40 checker cells are leaf piles - dig/blast them, one may be an entrance).
- Actor slot 20 (kind 0x14 box type) sits at (327.75,106.5) inside the east hedge column: a prisoner box candidate; a dash right from (240,106) stops at the hedge at x 293.

## Room 5 well / room 4 deck - findings (script + RAM reading)
- Room 5 (stage 70) has ONE link (back to room 4): likely an optional dead end. Messages/flags only name "Well Cover 1A/1B/1C" for other stages.
- Sweeping the whole leaf bed (325 leaf cells, ~20,000 frames) and every dash/throw at the well changed nothing (no event handler ran, no plane0 change); the day timer then ended the trip (results screen "Slimes Left 13 / in Town 4", wake in the house). Lesson: the trip has a time limit, long sweeps cost the day.
- Room 4 forward route: exit code 0x12 (x 400..456, y 0..8) to room 78. The deck (x 272..456, y 24..130) is NOT connected to the floor by the planner: ramp cells 0x23 (x 424..448, y 160..176) lead into a pocket whose upper end is the gate cells 0x55 (y 136..144, "deck gate", actor type 12/kind 32 at (448,152)). Walking UP the ramp from (435,243) stops at y=243 (blocked at the 0x24/0x18 cells y 200..216 - needs layer handling), so the gate/ramp needs a trigger not yet found (candidate: the second prisoner box on the deck at (312,56)).
- Next: find what opens the gate (watch kind-32 actor (448,152) state while hitting/blasting things in room 4), then drive to room 78.

### Room 4 deck door - round 2 (all negative, so the next step is a script/emulator trace, not more poking)
- Terrain semantics confirmed: plane0 low nibble 1/2 = height (free only at layer >= h); the deck (x 272..456, y 24..130) and the 0x1x pocket (x 280..390, y 160..195) are layer-1 plateaus; the ramp column x 424..447, y 128..235 is plane0 0x18/0x19/0x11 = blocked and is drawn as a wooden door (purple, with a rope post) - a "Trick Door" that must be opened by an event ("1A/1B Trick Door Opened" flags in msgdata[114]). The gate actor (slot 16, kind 32, (448,152)) and the flags block 0x0213B260 are byte-identical before the bomb and after the rescue, so the rescue does not open it.
- Tried at the door foot (432,243): A, B, A/B held, A+UP, dashes of 3 lengths from 3 distances (Rocket bounces back from y~243), a dash on the "mole-like" slot 23 at (432,232) (slots 8, 9, 15, 19, 23, 32, 60 are stale: identical in room 5), the yellow arrow sign at (~352,300) (stand + 4 dashes). No handler (HANDLERS from decode_event_script) fired, no cell changed.
- Scene hint: msgdata[53] messages 54-59 (Dracky/Bunicorn: "this statue's a clue to how to open the door ... anyone would know if they looked hard enough", then "It's him! fight time" -> Bough Beater 60-67) are in ppt_data[12] at +0x0f6a..+0x1168 (it spawns actors 0x3c and 0x3b; the plain `decode` cannot walk it from there - hexdump needed). The statue is the clue for the trick door: find a statue-like actor/graphic in room 4 (or 78) and what pattern it shows.
- Next: (a) hook the exec addresses of actor handlers and the flag writer (0x0213B260 watch) while hitting each live room-4 actor to see which one sets the door flag; (b) decode ppt_data[12] +0x0f60.. by hand (opcode table in decode_event_script.py) to learn the trigger of the Dracky scene; (c) scan room 4 with screenshots every 64 px to find the statue.

### Dracky/statue script and the door - decoded (ppt_data[12], start offset 0x0, commands [type][len][args], block ends at type 1)
- The Dracky/Bunicorn scene is the block +0x0f7f..+0x1197 (messages 54-59; spawns slots 0x3c/0x3b at (320,224)/(352,224), then Bough Beater 60-67 and the cart/tank scenes). It is NOT room 4: "Trick Door" flags are 1A/1B (flags 272/273 = rooms 1 and 2); the statue is the clue for those doors. Room letters: 1A..1D = rooms 1..4 (1D Wall Broken = 268 = the boulder, confirmed: bit 268 flips at the blast).
- Flag numbering: flag n = byte FLAGS+(n>>3), bit n&7 (FLAGS=0x0213B260, checker ARM9 0x02025470). Name index = line number in msgdata[114] (1D Rope = 258, 1O Rope = 259, 1F Right Rope = 275 are set from the start of day 3, 258 is not). In the scripts a flag number appears little-endian; type 70 = set flag (+0x18b3 sets 257 "Defeated First Boss", +0x19a4 sets 258 "1D Rope", inside the end-of-boss block +0x1867..+0x19fe, which spawns slots at (576,504) etc., not in room 4).
- The deck gate is actor type 12 (handlers init 0x0208ace8, update 0x0208acbc, collide 0x0208a328; hp 10; box 20x2). Its state byte (+0xb6): 0 = look at the room id ([[0x0213b01c]+0x2c]): room 0x42 opens at once, room 0x43 (= room 4) waits for flag 258, room 0x45 for 274...; state 1 -> 2 idle (hp=1, writes 3 to a counter), state 3 waits for a hit by kind 0x16 (or +0x40 bits) then -> 2, state 4 (0x0208a96c) is a tile-writing loop (+0xcc counts 0x28..0x152 against a camera value) = the opening animation, state 5 (0x0208a360) the closing loop. 0x0208a2a0(x,y,val) fills a 4x2 cell block with val (called with (0x35,0x1e,0x50) for room 4 = cells x 53..56, y 30..31).
- Experiment: poking flag 258 in the door save state puts the gate actor in state 2 but changes no terrain and Rocket still cannot walk up (no animation ran). So 258 alone is not the whole trigger; the state-4 loop needs its own entry. Next: hook 0x0208a96c / 0x0208a360 and watch +0xb6 transitions while carrying Blubba or hitting the gate (hits come from "kind 0x16" objects = chests/signs?), and read what sets b6 = 3 or 4 (callers of the gate's own handlers 0x0208ab80 / draw).

### Room 5 pile + mole hole (user hint: "move right, Elasto blast the leaf pile; the rope must be lowered, not reachable from that side")
- Room 4's east cells (plane-1 0x11, x 496..504, y 256..344) are the exit to room 5, not a pile. In room 5 the pile is the 0x41 block over the well (40 cells x 176..216, y 72..120): a dash left from (262,70) clears it and sets flag 266 "1G Mole Hole" (the only flag that changes; no script handler ran). Stronger charges (50/90 frames), dashes from the south/west/east at the well, and a carried mole thrown straight up at it (it flies to (216,84) and comes back) change nothing more.
- After 266 is set, back in room 4 the rope still hangs at the door, the gate actor stays in state 0 and flag 258 ("1D Rope") stays clear, so the rope is NOT lowered by the mole hole alone. Still open: what lowers the rope (set by the boss-defeat block at +0x19a4 in the script, or by an actor on the deck side).
- Practical: a forest trip is limited by the day timer (about 20,000 frames from the map); long experiments end the trip (flag 207 "Awake from bed" fires). Run experiments from real_states70/07_trip3_room5.dst (fresh time), not from late saves.

### How the third trip ends (from the user's recording FinishingStage.dsm, replayed from room4_door.dst; the recording itself is not stored here - it embeds a save state)
- The user opened the mole hole (266) in room 5, tried the well for ~9,000 frames (A, up+A, B+A at it; nothing else changed), and the trip ended when the day timer ran out: flags 2 "Stop BGM" and 207 "Awake from bed" at frame 12,810, a results screen (map 32x32 for ~1,800 frames), the town map (120x76), then the house (32x56) with control.
- Conclusion (user): the rope ("1D Rope" = 258) cannot be dropped on this day; it is only set by the boss-defeat block of the script, so room 4's deck/door is for a later day and trip 3 simply ends on the timer.
- real_bot.py: new phase `trip3_end` (A-mash until Rocket is in the house with control); tested from real_states70/07_trip3_room5.dst: home after 3,649 frames.

## Day 4 and the fourth forest trip (real driver, from the house at the end of trip 3)
- Phases `day4` (= day 3's house -> town -> east walk, ~5,100 frames from the house; he wakes upstairs with control, no story) and `trip4` (island map -> forest, rooms 1..3 by the trip-2 loops -> room 4 by frame ~10,770). Trip 4 looks like trip 3: "13 slimes to go", boulder flag 268 stays set, room 4's rope still hangs (flag 258 clear, gate state 0) - so the deck/rope is not for this day either.
- Unvisited branch: room 1 (stage 64, map 144x32) has a second exit (plane-1 0x11, x 1136..1144, y 160..216) to room 82 (links only back to room 1, arrives (24,128)). Walking there: the lane at y~188 is blocked by a tree stump near x 705 (an actor, not in the terrain plane) - go via y~148 (waypoints (704,148) -> (1000,148) -> (1063,188)); at x ~1070 a wooden scaffold tower blocks the way east (probably the "trick door" 1A, flag 272).
- In front of the scaffold (x ~1015): a 3-face stone totem on a pedestal (y ~130), a 7-tile light/dark checker strip (y ~165) and a round floor pad (0x65 cells at x 1008..1016, y 192..200). This is almost certainly the "statue that is a clue to the door" of messages 54-59. Walking onto the pad / pedestal / pressing A, and elasto blasts at the statue from 5 sides: no flag, cell or handler change. Next: read the totem's face order from the sprite (top: horned rabbit, middle, bottom: slime) and try the checker tiles / hitting the faces in that order, or find the 0x65 consumer in the room-1 script (trick door block around ppt_data[12] +0x27c4 / +0x2935 / +0x2aa0 / +0x2c0b: "t10 1001 00 00 00 03" = flag 272 checks).
- Day timer: each experiment burns the day; start experiments from out/ states made right after the map (d4_out/05_trip4_map.dst), not late ones.

### Room 1 totem - the clue is a carry order (user: horned rabbit, cat, horned rabbit; then stand on the grey pad)
- Monsters (spawn lists, rspc/rom/spawns.py + actor types): obj_ikke = type 2 = the horned rabbit (Bunicorn), obj_nyan = type 25 = the cat, obj_momo = squirrel, obj_dorakey = bat. Room 1 (stage 64) only has momo, dorakey and an apple. Room 2 (stage 65): 3 ikke (live slots 13/14/15, spawn (248,416) (400,472) (336,240)) and 1 nyan (live slot 11, (320,832)). Room 3 (stage 66): 6 nyan, 2 momo, 5 dorakey, no ikke.
- Capture works like Swotsy/bomb: dash at the monster twice, it ends up in his arms (actor pos == Rocket pos, +0xb6 128 -> 138). Verified on the room-2 cat from d4_out/06_trip2_room1.dst (second dash, ~60 frames).
- Blocker: the three ikke are in the NORTH part of room 2 (x 160..440, y 240..700). From the south entrance Rocket can only reach y >= 760 on foot (flood fill over layers 0/1 incl. the 0x13 cells at x 200..224, y 760..784); the north part connects to the far chain (room 2's top exit 0x12 at x 64..120, y 0 = room 80's exit 18 -> (96,48)). So the rabbits cannot be fetched on this day unless a path through the 0x13 cells / platforms is found (unknown cell code 0x13 - maybe a lift or hole), or an ikke can be lured south (they wander within the north hall only).
- Also seen: room 2 has its own grey pad (0x65 cells at x 376..384, y 152..160) in the same north area.
- Next: (1) find what 0x13 does (step on it / dash over it from the platforms at x 184..240 and x 296..344, y 768..800); (2) if ikke are reachable, hunt them (tools: t5.py hunt loop in the scratchpad) and carry rabbit, cat, rabbit to the room-1 pad at (1012,196) - carrying through room exits is how Blubba already travels.
- Room 2 north check (follow-up): the 0x13 cells (x 200..232, y 760..784) sit on a raised platform (height 1, x 184..240, y 760..800) that is walled off from the south by a 5-row solid band (plane0 0x0a, x <= 264, y 808..848); a fence is drawn there. Dashes into it at 24/40/60 frames just bounce Rocket back and change no cell. Reaching the rabbits therefore needs something that breaks that band (a rockbomb, carried in from room 4, is the obvious candidate) or the later chain (room 80 -> room 2 top exit). The monkey-bird in room 1 is obj_momo (not a rabbit).

### Day 5 morning check (after letting trip 4 time out)
- Island map still offers only Forewood and Boingburg; Swotsy: "There are still slimes trapped in Forewood Forest". No new level. Running the day out in the forest cost half the gold (2 -> 1; the trip3_end phase takes ~26,500 frames from room 4 on a full day).
- User: the room-2 fence is impassable; the rabbit hall is reached by another path. The only inter-room links (forest_rooms.json): 64<->65<->66<->67, 67->78 (room 4's top exit over the deck), 78->79/83/69, 79->80, 80->65 (room 2's top exit at (96,48), i.e. INTO the rabbit hall), 64->82 (behind the room-1 scaffold). So the hall is reached through 78 -> 79 -> 80 -> 65, i.e. after the room-4 deck; the deck needs the rope (flag 258, set by the boss block), which is lowered from the deck side. That is circular unless the deck can be entered another way (the user's earlier hint: from the right side, elasto blasting the leaf pile) - still unresolved.

### THE WAY TO THE BOSS (user hints: elasto blast the pile, drop down the well, two rock bombs, bomb each wall; not on day 4) - solved, phase `well_boss`
Everything below is done with real inputs from tools/real_bot.py `well_boss` (from a fresh room-5 arrival, 4,503 frames: pile 735, well 963, bombs 3,162, rope 3,844, boss arena 4,503).
1. Room 5 (stage 70): dash LEFT at the pile from (262,70) -> flag 266, the well appears (plane 1 0x11 cells x 184..208, y 88..112 inside a height-1 ring).
2. The ring cannot be walked or dashed into (dashes just bounce). The way in is the HOVER: stand at (238,96), A (hop), then A again in the air with LEFT held -> Rocket floats over the ring and drops into stage 71 (room id 0x47) at the rope foot (136,~285). (The hover also floats over wall columns: it is how the ropes are climbed.)
3. Room 71 (1536 x 704): five rockbombs (actor type 5) at (144,360) [boxed in by pots, not reachable], (576,184) = slot 31, (704,184) = slot 34, (576,552), (704,552). Two rubble walls (plane 1 0x54, 96 cells each) at x 848..904 and x 1200..1256, y 320..408: one bomb each. Bomb recipe = the room-4 one: dash at it from 86 px (charge 24, fly 60) -> in his arms (state 138); carry it with plain key holds (walk_real DROPS a carried bomb - use direct holds); throw with B facing the wall from x 762 (first) / x 1151 (second), y 361; ~75 frames later 96 cells open. Bombs go back to sleep.
4. East end of room 71: rope foot at (1368,250) (plane 1 0x51). Up / A / dash do nothing; the HOVER does: (A, 8x UP, A+UP, 30x UP) repeated ~5 times floats up the shaft -> stage 72.
5. Stage 72 (0x48, map 50x44): a second leaf room with two wells (the east one at x 312..336, y 136..160 is where Rocket arrives, (316,152)); the exit is at the top, x 192..216, y 0..32 (plane 1 0x11): walk to (204,40) and up -> stage 73 (map 32x54): a straight path to the skull gate -> stage 60/74 (map 32x32): Bough Beater's arena (messages 60-67 of msgdata 53), Rocket enters at (128,96), control after ~60 frames, tree boss + 4 hearts.
6. The room 4 deck/rope is NOT part of this route: the boss route comes from room 5. forest_rooms.json lacks stages 71-74 (add: 70 -hover-> 71; 71 east rope -> 72 (316,152); 72 top exit -> 73; 73 -> 74).

### Bough Beater - BEATEN with real inputs (phases `boss_arena`, `boss` in tools/real_bot.py; 4,910 frames, Rocket never hit)
- Hit points: body (actor slot 8) s16 at +0xb8 = 10; -1 per face hit (a 59-frame stun follows: the byte at +176 counts down from 59); at 5 the second-phase dialogue plays, at 0 the defeat dialogue and flag 257 "Defeated First Boss". Rocket's hearts: s16 at +0xb8 of slot 0 (7; a slam takes 1). (The earlier "no hit points" finding was wrong: they are at +0xb8, not +0xe8.)
- Arms (slots 9 / 10): state 13 low swing (body slides, state 4), 14 raised (body idle, state 5, ~170 frames), 15 slam onto Rocket's column, 16 sweep. The dash into the face only works while the arms are raised.
- Winning loop: during 13 stand at y 196 under the body and follow its x; as soon as the arms are in 14 and |dx| <= 6, dash straight up (A+UP 26 frames, UP 8 more, 60 frames in all); then run to the bottom-left corner (25,205) and wait there until the arms are back to 13. Ten hits, ten cycles, no damage.
- Pitfall found on the way: `has_control()` is a live probe that costs ~25 frames per call; calling it every loop turn made the bot stand still while the boss hit it. Cutscenes are now detected from actor states (body 157 = dialogue, Rocket 117 = knocked out).
- After the defeat: A presses, then control in the same arena (night/day palette, "Pocket 10 G"); walking up leaves through the top into stage 75 (map 36x32, a prisoner box at (64,152), slot 8: dash at it from (150,152) leftwards); the rescue scene runs ~2,000 frames (Rocket walks to (944,128), stage 60 / 87 map 160x32) and ends in a scene with "His Royal Mobbliness" on a cloud over a blue sea. Flag 258 "1D Rope" is NOT set by the defeat itself (checked right after: 257 only); it comes later in the script.
- Not yet driven: the scenes after the rescue, the way back (rope, room 4 deck), the day end. State kept by the user: k5.dst in the scratch folder (not in the repo).

### After the rescue: the King's Race / "Escape from Tank" (stages 85 map 502x24, 86 map 64x24, 87 map 160x32)
- The rescue scene (flag 301 "Start of Escape from Tank") leads straight into a chase: bottom screen = a long sea course scrolling west (Rocket's x falls 3840 -> 2000 in the first segments), top screen = the tank at a town wall, a counter "NNN yards to town" (259 -> 245 in the first ~400 frames when only moving left). His Royal Mobbliness on a cloud drops bombs (orange blasts) at Rocket; 4 hearts.
- Plain A presses (the story-chain default) lose it twice: flags 304 "Died once in King's Race" and 305 "Died twice in King's Race" were set around x 2001; each death restarts the segment (flag 301 set again, back to room 87).
- Holding LEFT only drifts west (Rocket auto-scrolls anyway); no input has been tuned yet. Needs: how Rocket dodges (the bombs are black dots with a ring a second before the blast), what the yards counter measures, and where the segment ends (x 2001 -> stage 86).
- User: the rope drop needs a few more days passed first.

### Escape from the tank (the chase) - WON with real inputs (phases `chase`, `chase_after`)
- Rocket carries the rescued friend (actor slot 8, state 138), walks 1.5 px/frame west on its own course and has only 2 hearts (slot 0 s16 +0xb8). Hazards: class-24 mines (hp 1: states 4 / 6 lie still, 5 roll west along y ~108 at ~2 px/frame) and the class-32 chaser (slot 16, hp 32, drifts west 0.5 px/frame). Blast radius ~45-60 px (radius 22 lost; 40 and 70 died too).
- Winning rule: 40-frame look-ahead over 7 moves (8-way minus right-up/down), linear hazard prediction from last-frame velocity, keep every hazard > 55 px away, prefer LEFT, stay near y 96, never right: "0 yards to town" after 2,323 frames with 1 heart, deterministic.
- Afterwards: Platypunk scene, results (flag 207 'Awake from bed' clears), the house (map 32x56) with control = the next morning (day 5), 10 gold in the pocket, 13 slimes still to go.

### PLAN (next steps, in order)
1. Days: from the house run `day4` (house -> town -> east end), then `trip4` (island map -> forest rooms to room 4) and read the island map for new levels; after each day record in TASKS: flags that changed (296 'One day has passed', 295 'Time Palette Enabled'), the island map choices, room 4 gate state (+0xb6) and flag 258. The user says the rope drop needs a few more days: repeat day -> trip -> trip end until flag 258 / the gate state changes (also check the Wiseguy / Babbo scene, messages 85-99: "no way of pulling the rope back up").
2. Fold the discovered per-day recipes into `PHASES` with an order list (`real_bot.py all`): boot ... trip3, well_boss, boss_arena, boss, rescue (dash the box at (64,152) from (150,152)), chase, chase_after, day, trip ... Each phase ends in a checkpoint state; a `--verify` mode replays a phase from its start checkpoint and compares end pos / flags / frame count with the stored log (determinism guard).
3. Add a generic `plan/` helper set shared by the bot: hazard-avoid walker (the chase planner), boss dash loop (cycle detection from actor states), hover helper, bomb throw, hunt (capture) - so a new puzzle is a recipe of these.
4. Port to the pygame game: the stage 71 cave, stage 72/73/74 rooms, boss (states and hit points above), chase (hazard patterns recorded from the real game: positions per frame), rescue scene; compare side by side with tools/side_by_side.py after each.
5. C backend: diff-test arm_lift_c against the exact Python lifter on real calls (arm_difftest --live data), then run lifted game routines in C for the port's heavy parts (actor_move, collision), timing vs Python.
6. Unit tests: run the suite once the port code (not only tools) changes.

### Day 4 (the morning after the chase): town and island map, Tootinschleiman's Tomb (stage 2)
- House door -> the castle hall (map 46x58, room 49; the town is wrecked) -> south exit (x 152..208, y 456) -> castle yard (84x52, room 1; arrival at its top door) -> holding DOWN through the yard to its south gate -> the town proper (120x76, room 0, arrival (352,16)) -> east bridge (x >= 792, y 436) -> island map. Phases `day4`, `day4_trip` (7,727 and 12,184 frames from the house).
- Island map UI (mode 13): icons are 0x4c-byte records at [[0x022143fc]+4] + 0x4c*(3+n), position = s16 pair behind the pointer at +0x18, shown/enabled by flags 625+n-2 ("Stage 2 Appears" ... "Stage 8 Appears"; n=2 flag 625 set now, n=3 flag 626 "Stage 3 Appears" not yet). Icons: house (40,128), Forewood (120,136), Tomb (192,152), then (120,48) (88,168) (152,80) (208,56) (56,32) (230,128). The cursor (24.8 at 0x0222c560+0x24/+0x28) starts at (118,184) on day 4 (earlier days it started on the house) and moves 2 px a frame; A selects when it is strictly < 16 px from an enabled icon on both axes. The old hard-coded LEFT/RIGHT counts no longer work: `island_map_to_icon` steers on the live cursor.
- The cloud (Mobbliness) says: "Go to the Tomb of Tootinschleiman and find out what you can about the Schleiman Tank." The Tomb level (HUD "Tootinschleiman's Tomb", 17 slimes to go, map 64x24 = 512x192 px, room 86 id, desert sand with cliffs and a TOWN arrow on its minimap, Rocket arrives (197,176)) is the next thing to play; Forewood (icon 1) does not react to A any more (the map's first message ... or the cursor miss) - not tested again with the live-cursor steering.
- Phase `trip4` now = island map -> the Tomb (793 frames after the cursor moves).

### Tootinschleiman's Tomb (stage 2) - first look (day 4+), passing days
- Rooms: start strip (map 64x24, room 86; arrival (197,176); the TOWN arrow = west end (20,58) -> gate room (72x38, room 88) asking "Return to town?" (A = Yes) -> day-end scenes -> house in ~720 frames: phase `return_home`, so a day costs ~7,100 frames from the house; waiting the clock out takes > 30,000 frames and never ended it); the strip's north exit at x ~551 (hold UP at y 17) -> room 89 (map 88x44, arrival (631,332)); that room's other exit: top-left (x 32..96, y 0..16), cut off from the arrival side by the captive's mound (plane1 0x70 x 49..57 y 16..24) - the walk planner finds no path west.
- Room 89 actors: 60 captive slime in a cage on the mound (416,168), says "Help! Somebody help me! It's really hot in here, I'm melting!" (a cut scene fires when Rocket walks past x ~532 at y ~178); 16 a big LOCKED cannon (592,184, class 22, padlock) - touching it blows Rocket back 40 px (state 134) without damage; 48 a buried rock bomb (class 24) in a sand heap at (498,126) (plane1 0x71 block x 59..63 y 15..18): a dash from 50 px below catches it (state 138) while it is awake (state 2), a throw (face + B) bounces off the mound without any blast (plane0 / plane1 unchanged, the bomb goes to state 0 asleep and then cannot be caught by the same dash); 49 a pushable sand mound (528,240, class 22): a dash from the north moves it ~85 px.
- `pass_days` (house -> town -> island map -> Tomb -> return home), 3 days run: flags unchanged after each (258 '1D Rope' stays clear, 626 'Stage 3 Appears' stays clear, 296 set, 625 set): days alone do not drop the rope or unlock stage 3; the Tomb has to be played. Forewood (icon 1 via `island_map_to_icon`) works again (12 slimes to go), room 4 is reached by the trip-2 loops (~21,000 frames), rope still up. When the evening comes (time bar) the forest turns to night palette.

### Tootinschleiman's Tomb: SOLVED up to room 91 with real inputs (user: "Elasto blast the mound, then use the bomb on the cannon") - phase `tomb` (~5,100 frames from the arrival)
- Every captive slime sits in a cage on a sand mound (plane1 0x70 cells) that only a bomb blast removes. A sand heap (plane1 0x71, 20 cells) hides a rock bomb (class 24): a charged dash (A+dir 24 frames, dir 40 more) into the heap, passing 18-22 px BESIDE the bomb, uncovers it and catches it (state 138). A thrown bomb does nothing against the mound itself; carry it (key holds; walk_real drops it) to a padlocked cannon (class 22) on the line of the mound and throw it (B, facing the cannon): the cannon fires it back along its barrel line and the blast clears the mound (32-61 cells). Then a dash at the cage frees the slime (message, "16 slimes to go"); the freed slime is carried: B throws it before any dash (a carried slime makes dashes weak). Heap, bomb and mound can be hit again later only after the bomb respawns (it does).
- Room 89 (88x44): heap dash up from (476,205), bomb carried DOWN to y 184 then RIGHT to x 540, thrown east at the cannon (592,184) -> mound (416,168) cleared -> Namby (dash left from (460,168)) -> exit top-left (64,20). Room 90 (104x56): B (throw Namby), waypoints (500,330) (640,250) (718,195) (the direct walk goes the wrong way), heap dash up, bomb carried LEFT to x 640 then UP to y 88 (xfirst; the cannon (680,88) is in the way the other way round), thrown east -> mound (49..56, 8..11) cleared -> Perry (dash up from (424,120)) -> exit top (420,20) -> room 91 (100x56, the pyramid door; a platypus talks, ~3,400 frames of dialogue, control at (298,390)).
- Room 91: heap 0x71 (57..61, 46..49) with bomb 48 (482,374); mound 1 (35..41, 39..44) in front of the pyramid door, mound 2 (68..72, 38..44) cuts the east part (cannons class 22 at (696,344) and (760,304)); exits: top (x 648..711) leads to room 92 (map 140x72, arrival (683,557)), west (x 0..15, y 64..215), east (x 784..799, y 320..383).
- Room 92 (140x72): the part reachable from the arrival is the east half; the heap 0x71 (46..50, 27..30) with bomb 48 (394,222) and the cannons (496,272) and (248,136) are in the west half; the big mound 0x70 (62..87, 14..19) blocks the top exit (71..78, 0..1); cannon 10 (695,264) is on the reachable side (a throw at it from (695,320) facing up would fire north into the mound, if it has a bomb): the bomb must come from the west half (reached through room 91's west exit?). NOT solved yet.
- Per-room walk planner pitfalls: `_goto` needs waypoints around big walls; after a carried item is thrown the planner may pick the item up again (state 138 on slot 4 = the freed slime).

## AUTOMATIC PORT (recomp/): the whole game by static recompilation - see recomp/README.md
- [x] gen.py translates all ARM9 code (281,805 instructions) in ~3 s; build ~1 min; boots, intro, title, name entry, leaf challenge, garden, town, forest entry played with real inputs by the unchanged tools/real_bot.py.
- [x] Self-check: 2,520 entry points used from boot to name entry compared with the interpreter, 0 differences; the final picture after 3,600 frames is the same in both modes.
- [x] Leaf challenge: cleared in 963 frames, the same count as in the emulator runs. The countdown ends 24 frames earlier relative to the first control state, so use RSPC_LEAF_MASH=576 on the port (600 in the emulator).
- [ ] Run every bot phase on the port (tomb included), self-check on through later chapters, compare pictures with the emulator.
- [ ] Check in-game saving (save chip type / size), sound capture, tank battles; try it on Windows.
- The hand-written Python remake stays as the reference for extracted data and notes; new scenes no longer need to be ported by hand.
- [x] Bot fix: the room's terrain record is always at 0x02140CC0; 0x0213B01C is only the cursor of a loop over the records (it was the cause of the "stale" 32x32 / 64x24 map sizes in the forest and the Tomb). Several phases return "ok" without checking the room: compare the map size / picture before trusting them.
- [x] In-game saving works on the port: a fresh boot with the written save shows the adventure log with the name.
- Forest room 1 on the port and in the emulator: box, carry and throw agree to within 3 frames; room 2 reached at frame 7,703 (emulator 7,681).
- [x] The port opens emulator save states (recomp/dst.c): 148 saves from every chapter so far tested for 240 frames each with input: 0 wrong blocks, 0 unknown hardware accesses, no 3D commands; checkpoint pictures equal the emulator's apart from camera offsets of a frame or two.
- [x] On the port with real inputs: leaf, garden, town, forest rooms 1-2, boss (4,939 frames), chase (2,323 frames, same as the emulator), chase_after (2,657, same), day 4, Tomb rooms 89-91. _room_id had the same loop-cursor bug as mapsig (fixed).
- [x] forest_puzzles3 from a fresh run: the way into room 3 leads through room 2's east exit (600,805) -> RIGHT; the gate story is reached BELOW the rail (y 140), no A presses on the way.
- New tool tools/room_map.py: draws the loaded terrain, exits, heaps, mounds and actors of any state.

### Tomb rooms 92-96 (found on the port)
- Room 92: water with rafts splits it; the right half leads east at (1088,150) to room 93 (64x80, arrival (13,110)). Class 24 state 7 = stone pillars, not bombs.
- Room 93: captive in a box at (440,504): dash up from (436,541) (it is then carried); exit bottom (440,612) -> room 95 (72x54, arrival (64,14)).
- Room 95: cannon on a rail cart (actor 8, class 32, state 13), crystals (plane1 0x57) over the rails: every charged dash breaks 2-3 of them. Track: (144,120) right to (472,120), down to (472,297), left to (239,296), up to the stop (232,247). Clear the track, dash behind the cart in each direction (from ~52 px; the last push up from (236,350)). Bomb: dash up from (122,222), carry it (right first, then down) to (178,247), throw right -> the mound (88..111, 216..271) is gone -> exit left (8,300) -> room 96 (86x78, arrival (668,292)).
- [x] Tomb finished on the port with real inputs (phases tomb_cid, tank_start, tank_battle, tank_won): room 96 left exit -> the closed east yard of room 91; bomb from room 95 carried through 96 (it survives both room changes) clears the yard mound; the yard's own bomb (dash up at (476,412)), thrown right from (530,344), flies back to the pyramid mound -> Ducktor Cid is free -> the pyramid is the Schleiman Tank (room 94) -> first tank battle -> results -> home. No rope and no freed-slime count was needed.

### Tank battles
- Rooms: 31 = own lower deck (118x64), 32 = gun deck (48x44), 0 with size 128x24 = field between the tanks, 40 = enemy lower deck, 39 = enemy engine room (44x36). Actor byte +0x3e = room the actor is in.
- HP (u16): own 0x0213B3FC, enemy 0x0213B574 (maximum in the next u16). Ammo = class 30, rock bombs class 24, state 0 on the floor, 138 on Rocket's head (3 at most), dash to pick up, B to throw. Cannons: stand at (205,150) or (215,190) in room 32, hold right, throw.
- First battle (Tomb): enemy 50 HP does not shoot; ends at 0. Second (Websy, tank yard room 56, ring (264,116)): the enemy shoots; at 0 HP its door opens: own lower deck, right door -> field -> enemy tank -> right door -> engine room -> dashes through the pipes and into the heart (phase storm). Own HP keeps falling meanwhile, do not wait.
- Self-check inside the tank: 919 + 484 + 318 entries, 0 differences, no unknown hardware access, no 3D commands.

### After Websy (day 5 on)
- Chest in the yard (448,112): charged dash, Flantenna is free -> results -> Ducktor Cid's workshop (room 8). His menu: Rocket state 29; opens in 'Add ammo'; B back, DOWN DOWN A = 'Leave it to me', yes; DOWN x4 A = Quit, yes; then DOWN A = Quit (phase workshop). Workshop exit = bottom left.
- Island map now shows Flantenna's hints: next goal = rescue Hooly from the Tomb (icon 2; arrival room 88 at (200,176)). Flags 258 (rope) and 626 (stage 3) are still not set.
- Self-check in ten new places (cart room, field, enemy tank, engine room, yard, menu, workshop, town, Tomb): 4,459 entries, 0 differences.
- _goto: plays scenes that start on the way, gives up after 800 frames without progress, stops when the room changes.
- [ ] Next: Hooly in the Tomb with the loaded tank.

### Second Tomb visit and Feathers (day 5)
- Route: 88 -> 89 -> 90 -> 91 -> 97 -> 98 -> 99 -> 101 (phase `tomb2`, passes on its own). Room 98: the water is only cleared by a fully charged dash (60 frames; 24 or 40 fall short). Room 99: round the lake along its top edge.
- Room 101: the ring, Feathers, tank battle 3 (60 HP). Flags 324, 340, 341, 947. Not a reliable win: from the ring's start with waits of 0, 37 and 90 frames the bot lost, with 151 it won; phase `feathers` therefore tries 151 first, replays a lost battle from its start and logs each try. (Won unattended with 151.)
- A lost battle: 'YOU LOSE!' on the field or home in bed (map 32x56) with the gold halved; `phase_storm` counts only a return to the ring as a win.
- Home: phase `tomb2_home` walks back to room 88 and out west ('Return to town?'), ~9,000 frames. Then day 6 (flag 342), town with 8 slimes.
- Battle bot now takes the nearest ammo and throws faster; Schleiman battle and Websy replayed, both still won (Websy with 59 HP left instead of 9).
- Self-check in 8 new places (98, 99, 101, battle, ring after the win, 88, home): 0 differences.
- The red target on the map only marks a ring that was won; walking in again starts the same battle again.

### Third Tomb visit (day 6): Bunny, Pickles
- Room 99 (phase `tomb3`): cannon cart sent over the lake by a normal dash (24 frames; 60 only bounces it back), dash down round the bend to (584,204), bomb thrown in from above -> east mound gone, Bunny free (carried). A freed slime only counts when it is thrown into a smiley cart: over the water of room 98 (a throw flies ~150 px), dash after it, throw into the cart from (150,362) -> counter 15 -> 14. (An earlier note here said a throw into the air was enough: wrong. The other captives freed that way in rooms 89 and 90 need checking.)
- Room 97: two cannons ride round the rail loop pointing left (0.75 px a frame, stop while they fire). Loaded on the bottom row (y 576) -> west mound gone (flag 316) -> room 109. Top mound (312-335,192-247): cannon loaded at (440,258) while it runs along y 224 -> terrace -> west half of room 92, new: fountain (176,130), cannon (248,136) facing the mound (490-560,112-160) that closes the top exit (592,0), bomb heap (394,222), a captive (400,285). Mound (272-327,496-551) with a chest still there.
- Room 109: Pickles, tank battle 4 (70 HP). Won with waits of 0, 37 and 151 frames; stormed twice (37, 151). Flags 517, 950; 14 slimes to go. Phases `pickles`, `tomb3_home`, `day7`.
- A raider can carry Rocket out of his own door onto the field (map 128x24, battle goes on): the battle phase now walks back in.
- Self-check in 5 new places: 0 differences.
- Room 92 west (by hand-driven script, no phase yet): dash down into the heap from (381,170) catches the bomb; throw it up into the cannon from (248,190) -> mound gone (flag 312) -> north exit -> room 102 (exits north and west) -> west: room 107.
- [x] Room 107: Pyjamas (one of the Plob), tank battle 5 (100 HP), phase `pyjamas` (starts in the tank). Not a sure win: 91 and 152 frames (bombs=80) won, 1, 38, 212, 264 lost, so up to six tries.
  - A raider can drag Rocket into the ENEMY tank (rooms 58/59, mirrored decks): the battle now walks down and out again.
  - Engine room 57 (62x34): seven bars; ammo on Rocket's head breaks one each, a dash needs a run-up. Losing at 0:0 HP is a race to the other engine.
  - The chest in the ring: Slimechanic. Phase `slimechanic`: tank HP for gold (cheapest 50 G; Rocket has 10), hint "cactiball in the Tomb, investigate" (flags 216, 217).
- Ammo: bombshell (actor class 24) 8 damage, boulder (class 30) 3. Cid wants exactly 30 pieces. A bomb thrown into a smiley cart comes home as one more bombshell.
- `pyjamas` was reached from a save WITHOUT Pickles' win; the main line (day 7, Pickles beaten, Bunny home) still has to walk there.
- Self-check: 0 differences in bunny, 97, 97 after the shot, Pickles' battle and ring, 97 terrace, 92 west, 98, Pyjamas' battle. Room 102 had 0 entries checked, so it says nothing.
- [x] Phase `tomb4` (town -> Tomb -> room 97 top mound -> room 92 west -> 102 -> 107): bombs are lost to passing smiley carts or raiders now and then, so both shots are retried and a room whose bomb is gone is re-entered. Actor +0xec = place in the pile on Rocket's head, lowest on top and thrown first. Second half: 3 of 3 starts; the whole phase from the town: passed (28,566 frames).
- Main line: Pyjamas beaten and Slimechanic's hint heard (12 slimes to go).
- Tank battles: the loader now steers under ammo that is knocked up and catches it (misses 6-17 -> 1-2 per 9,000 frames). Pyjamas' battle and storm won from the first three waits tried with it (30, 60, 90); Websy, Feathers and Pickles re-run and won.
- Engine room 57: only a full charge (60 frames) breaks a bar with every dash; 24 frames works every second time. Ammo carried by raiders is no longer taken for Rocket's own.
- Beyond room 102 (day 8, by hand-driven script): north exit -> 103 -> (770,100) right -> 104 -> north 105, south 106. Room 102 and 106: the cactiball (Spine Les) shows up and runs off. Room 106: east exit -> 108, another tank ring; south exit -> 93.
- Self-check: 0 differences in 103, 104, 105, 106, the terrace and Pyjamas' storm (1,896 entries).
- [x] Phase `tomb5`: workshop -> Tomb -> 102 -> 103 -> 104 -> 106 -> ring 108 -> Duckles' Golem tank (150 HP, iron balls 26 damage).
- [ ] Phase `duckles`: beaten once, on the main line, with gap=12 (61,000 frames; the battle was continued from a save after a 40,000-frame limit; room 51 = L-shaped engine room). NOT reliable: from `tomb5`'s own start 2 of 2 finished tries lost, the third stopped while behind (own 41, enemy 125); bombs first with gun=1 or gun=2 lost too, bombs first with both cannons stopped while behind. Most shots are shot down by the iron balls (~0.5 damage a shot). Ideas: tank HP, better ammo, timing the throws between the iron balls.
- Tank decks have their own walker (`_tank_walk`): 1.9 px a frame instead of 1.0, 18 shots instead of 8 in 5,400 frames. Websy, Feathers, Pickles, Pyjamas re-run with it: all won. `phase_storm` retries when a raider stops Rocket before the door.
- [x] Phase `hooly`: Hooly is free (flags 219, 220, 221, 350), stage 3 appears (flag 626), Cid's crew menu (flag 167): Hooly, Swotsy, Blubba.
- [x] Phase `mountain`: stage 3, Mt. Krakatroda, room 112, 18 slimes to go. Next room east: 113.
- Self-check: 0 differences in seven new places (3,277 entries): Duckles' battle, his engine room, the ring after the win, king, crew menu, workshop, mountain.
- Mt. Krakatroda scouted: 112 -> 113 (rails along y 488 carry Rocket off; east exit (780,340)) -> 114 (mushrooms from (400,250) to (540,390) stop him, tank ring in the upper half on the map; two exits east). Flags 752-754 = rooms seen.
- [x] Phase `mountain2` (112 -> 113 -> 114 -> 115 -> 116 -> 115 -> 117): passed unattended from four start times (1, 40, 70, 95 frames later), 19,000-26,000 frames; the final version was run from 40 only, the others with slightly earlier versions. Two slimes home (Kworry, Dragory). Building blocks: `_steps` (route language), `_carry` (same with a load, picks it up again after a hit), `_fetch`, `_free_slime`, `_into_cart`.
  - Frozen slime chests (113 slot 20, flag 361; 115 slot 34, flag 362) break only when the 1000 t weight of the room is thrown at them. Smiley carts take the weight or Rocket along: cross the rail in a gap.
  - Ledges: walking does not climb or leave them, a dash straight at the edge does, also with a load.
  - 115: the rubble rock (cells 0x54) at (440..510, 80..170) wants the bomb from the top ledge of 116 (slot 21, on a second visit slot 1). Ice crystals (0x6a, 113 upper level) cannot be broken yet, says the game itself.
  - A carried thing stays on his head from room to room; a room remembers only the last batch of things brought in.
- 117: ledge at (240,330), stairs, plateau with a big locked gate at (420,70); east -> 118, west -> 129 (lift ropes, slime chest at (456,104)). 118: rubble at the top of the stairs (570..640,165..255), bombs at (48,296), (48,336); north -> 133 (Rocky's chest at (64,72)), east -> 119 (Bitsy's chest at (320,528), rail y 440, a scale that lowers a bridge).
- [x] Phase `scale`: solved in 2 of 3 runs from the gate (19,000 and 37,000 frames; the third ran out of hearts and woke up at home) and once from a later save. The statue on the left bowl in 119 is the recipe: Rocket on the right bowl (384,290) with a fork raider, a sleeping bomb and the 1000 t weight (from 117) on his head, in that order. New pick-ups go on top of the pile, B throws the lowest. The ducks' scene in 119 (flag 384) takes everything off his head, so it is played first with empty hands. A hit raider flies on for ~100 frames: Rocket must run along under him to catch him. Flag 366 = bridge down.
- [x] Phase `slival_ring`: bridge -> 120. Slival has the key of the big gate; his tank has 200 HP against our 100. The battle is not won yet: four tries (gap 12; gap 12 gun 1; gap 12 bombs 80; gap 20 gun 2) lost with 158-168 of his 200 HP left. Needs more tank HP (gold at the Slimechanic), stronger ammo, a better use of the crew.
- Self-check: 0 differences in rooms 113, 114, 115, 116, 117, 118, 119, 129, 133.
- [ ] Next: beat Slival (120), gate in 117, the rest of Mt. Krakatroda (129, 133); `scale` should look after Rocket's hearts; what the crew does in a battle; the 11 slimes left in the Tomb; gold and parts for tank HP.
- [ ] Rope 258 still not set.

## WHOLE-GAME TEST (bot, real inputs, from power-on)
- `real_bot.py OUT boot slival_ring --retry 3`: every phase in story order; a failed phase is played again from its own start (37 frames later each time) and the repeat is logged. Measuring tools and detours moved from PHASES to TOOLS (by name only).
- Found and fixed by the test: leaf game stuck on lines that clear nothing; way into forest room 3; carts at the gate story; `day2_trip` played twice; `day3` waited 200,000 frames on the island map (Rocket state 31 = map); `trip2` goal outside room 2; `back` bounced in the doorway; second try for missed bombs in the well; phase `rescue` (arena top -> room 75 -> box) was missing between boss and chase; `chase_after` ends in the house now; phase `to_tomb`; ice room 115: weight lost while waiting for the carts; 116: an empty chest (class 28) was taken for the bomb (class 24).
- Gold: the boss leaves 100 G in the full run. The Slimechanic's 'HP Taster' costs 50 G = tank HP 130 instead of 100 (bought by phase `slimechanic`). The next upgrades need parts.
- Rocket can be shot over: upper cannon (205,150), RIGHT + A held -> field (room 2) -> on foot into the enemy tank (52 lower deck, 53 gun deck) during the battle. Its loader (3 HP) and guard (4 HP) are back ~400 frames after a knock-out, so it did not lower the enemy's fire.
- Unit tests: 27 of 27 files pass (`python -m unittest tests/test_x.py` from the project folder, PYTHONPATH = project folder; 1 skipped, 1 expected failure).
- Self-check over all 469 saved states (240 frames each): 0 differences.
- Detours that fail on their own and are not needed: `trip3_end` (the day does not end within 30,000 frames), `pass_days` (does not find the way out of the Tomb's first room).
- [x] Phase `duckles` with 130 tank HP and gap=6, bombs=80 (quick throws, bombshells first): won from the main line at the first try (65 HP left). Of three different battles one was a clear win, two emptied his tank but lost the race to the engine with 0 HP left; hence six tries. The old limit of 90,000 frames had cut off a battle that was being won.
- Slival with the same setting and 100 HP: 120 of his 200 HP left (before: 158-168).
- A smiley cart takes Rocket along too: at the end of the line it asks 'Return to town?'; the bot answers No (DOWN, A) and hops off (`_off_cart`).
- [x] ONE RUN FROM POWER-ON TO SLIVAL: 51 of 51 phases, 688,637 frames, nobody touching it (`boot slival_ring --retry 3`). Phases played again from their start: chase, tomb4, hooly, scale (once each); Duckles won at the third try. A second playthrough (put together from two runs, 395,837 frames in its second part) got there too.
- Self-check over 77 phase starts of these runs: 0 differences.
- `tomb_cid` used to report ok although the bomb had been lost on the way: it now looks at the sand (plane 1 0x70) and fetches another bomb.
- Bombs: `_under` runs along under a flying bomb (he catches it) and keeps clear of a lit one; `f:K` in the route language throws and runs.
- [x] (beaten since, see below) Slival with 130 tank HP: three battles lost, 125 / 147 / 177 of his 200 HP left (both cannons / lower / upper). The next upgrade 'A Little HP' costs 100 G and parts (3 + 4).
- [ ] The scale still needs about one phase repeat per playthrough (raiders, hearts); why `hooly` needed a repeat is not looked into.

### Mt. Krakatroda, second half: Slival, slime knights, Dan Fango
- [x] Phase `slival`: beaten in a continuous run from `tomb5` on, at the 7th of 8 tries; another run lost 8 of 8, so it is NOT reliable. Way: raids (`phase_tank_raid`) - shot over by the upper cannon, his own swords (28 damage) carried home and fired. Two of the lost tries had him at 0 HP and our tank at 33 and 36: Rocket fainted in the engine room (he came in with 3 half hearts).
- Measured with our tank HP set by hand to 180 (a test, not play): 2 of 4 raids emptied his tank, 1 of 4 battles won. More HP alone does not make it safe.
- Ammo is told by actor slot, not class: 30-39 ours, 42-51 the enemy's.
- Red chests (actor class 28) pay 26-50 G once when dashed at; standing again after a room change they are empty. Mountain: 113 (208,656), 115 (192,160), 119 (384,336), 132 two (64 -> 150 G in one round). The upgrade 'A Lot of HP' costs 150 G + 1 steel girder. The girder has to be in the swag: ours was loaded in the tank as ammo, Ducktor Cid's 'Remove ammo' gives it back.
- [x] Phase `gate`: chest in Slival's ring, Flanpa opens the gate of 117 (flags 368, 370), room 121.
- Webs: springs. Dashes, bombs and thrown things hang in them, held directions sling Rocket sideways or down, never up. Only a SLIME KNIGHT cuts them: the armour on the green plate (121 slot 9), dash, catch, Y = sword stroke (`_cut_web`, web state 22). The bot had no X and Y keys until now.
- [x] Phase `fango`: 121 north -> 132 (raiders do not stop him) -> 135, dash into the ring from the west: Dan Fango, tank 180 HP.
- [x] Phase `fango_tank`: won by `phase_tank_siege`: Rocket is shot over and waits at the upper edge of the field beside the enemy's ramp, the crew fires alone, then the storm with nearly all hearts. 2 of 3 tries won, the one in the continuous run (starting right after Slival) at once. Our tank stands at 0 for up to 10,000 frames without being taken. Does not work on Slival (swords too strong, two tries lost). 14 slimes to go.
- `phase_storm` took 'Rocket is on the field' for 'lost'; only states 23 / 26 are.
- [x] Phase `web122`: 135 is a dead end; back to 121, knight, 122, web of the north-west corridor cut -> room 123 (70x68; exits north, east, south-west). Two of two start times.
- Self-check: 0 differences in 13 new places (rooms 121, 122, 123, 132, 135, both sides of Fango's battle, Slival's engine room). Unit tests: 27 of 27 files pass.
- [ ] Open: Merc in 122 (`_free_slime(run, 8)`, not yet sent home); the HP upgrade; Slival more reliable (hearts before the storm).

### Mt. Krakatroda, the way to Pot Belly
- [x] Phase `well`: 123 -> 124 (river runs clockwise; charged dash up-right from the left bank (180,243) lands on the north platform) -> well -> 125, left wall and ledge -> second well -> 112 -> home by the town gate. 2 of 2 start times.
- [x] Phase `statues`: bed -> map -> 112, HOVER over the well's rim (one level high, a dash bounces off: 18 of 18 dashes failed) -> 125. The three spikes before the boss door go down (flag 363 '3N Spikes Open') when none of the actor slots 11-13 is a living statue (rule in ARM9 0x0209a720). Statues take no damage from sword, dash or weight; a chimaera wing thrown at one takes it home (`_wing`). 3 of 3 start times, 3-7 half hearts left.
- Flag names: msgdata[114] has TEN names per page, flag = page * 10 + line (257 'Defeated First Boss', 258 '1D Rope'). Mountain 352-385, stage 4 from 386, stage 5 from 407.
- Room 125 has a one-level ledge at y 160-175: hover across it (`_over_ledge`).
- [x] Phase `pot_belly`: 126 (statue there fills all hearts) -> 127. Actor slot 32, 14 hits. He is hit by his own bombs; the bot only keeps clear of him: 5 of 5 fights won, 8-10 half hearts left. Compared with the interpreter during the fight: 0 differences.
- [x] Phase `krak_home`: coins (up to 226 G), Krak Pot (slot 60) onto the round plate at (192,376), A at its question. Flag 382 'Beat Stage 3 Boss'. The mountain chapter is finished; 14 slimes are still up there.
- [x] Phase `alchemy`: tutorial (flags 222, 223), leave the list with B only.

### Stage 4, Backwoods
- [x] Phase `backwoods`: Bo's letter on the east bridge (flag 627), island map icon 4, room 137.
- Room 138 = hub: three exits on the right to the versus arenas, door with three spikes at the top (flags 386-388, one per tank battle 4D / 4E / 4F), two smiley carts, a leaf bed.
- Workshop door in the town: up into (416,240). Slimechanic: stand at (93,162), B.
- [x] Phase `tank_up`: Cid 'Leave it to me', girder out, HP 130 -> 160 (flag-free, runs before `backwoods`).
- [x] Phases `wood1` / `wood2` / `wood3`: arenas 141 (200 HP), 142 (250 HP), 140 (350 HP). Loading at home wins, the storm follows; after the win the arena is room 146 / 147 / 145, its exit stays shut until the gold chest is open (captive, one spike down).
- A crew member who lands on Rocket's head takes one of the three places of the pile: count them (`_tank_load`), else the bot dashes at ammo for ever.
- The map size word is not the room: during cuts to the field or the decks it changes while Rocket stands still. `phase_storm` checks position and room number too.
- Lost battles are played again from a state saved at their start (up to six tries, another wait each).
- Behind the spike door: 143 (leaves) -> last arena 149, Slival's tank, 300 HP (phases `bo_ring`, `slival2`).

### Bo's tank, Callmigh, and the way to 50 rescued slimes (real inputs)
- [x] Slival's second tank (149) beaten and Callmigh reached. (Was 1 of 12-15 battles; since the full run the battles are tried in several ways and at several start moments, see "The full run".)
- The Goonin Spy Hole (palace gardens, room 1) opens at 50 rescued slimes. Count at 0x022143a9, list from 0x02214345. Captives are actors of type 9; spawn param +0xfa = which slime.
- [x] 50 SLIMES ON THE MAIN LINE. Phases: `cap_bluff`, `cap_tomb`, `cap_tomb2`, `cap_tomb3`, `cap_mount` ... `cap_mount5`, `cap_forest`, `cap_forest2`, `cap_well`, `cap_wood`. Not every trip succeeds each time (`cap_forest2` failed in 78 in one of two runs of its last version); they can be repeated.
- Riding home: a rolling cart runs Rocket over when he stands on the rail and takes him in when he hops just before (it hits from 33 px away, takes him in from 40). In the cart no A until everything stands still: that is the town question.
- A rope is only caught from right below it (within about 4 px).
- 138: a hidden path behind the trees at the upper left -> exit 14 -> 139 (slimes 49, 58).
- 124: a dash east from the north platform, then DOWN+LEFT = ashore on the east bank (slime 80). 122: the corridor's web flings the slime off his head: stop right behind it.
- The rope of flag 258 is solved: ropes (type 12) are climbed by HOVERING from right below; seen in 66 and 67. The flag is set once Rocket is upstairs. Walking onto a tied rope's top lowers it.
- Smiley-cart bridges: Rocket slides back, only carts cross. One plain hop beside a PARKED cart = he sits in it, every press of Left/Right speeds it up (route word `r:cart,x,y`). A dash pushes a parked cart.
- A captive's chest on a cart falls off when its cart is destroyed by another one (79: flags 276, 277).
- Statue riddles: three things on the head, bottom to top, in the middle of the pad; table at ARM9 0x0212cac8 (room 65: bunicorn, ball, red chest -> flag 273). Starting a tank battle sends the slimes on his head home.
- The two wells of 65 are joined: hover into the upper one to come out beside the smiley carts.
- Low ledges and log walls: hover over them (`v:U`, `v:D`).
- [ ] Captives still open: 76 (18, 20; no way in found yet), 100 (51), 103 (40), 129 (65), 130 (34), 153 (73), 154 (47).
- Self-check in 65, 79, 113, 116, 122, 139: 0 differences.
- [ ] Optional tanks: 81, 82, 83 (83 is Boiglar, by exit 12 of room 78).

### The Goonin Trials, the Master Blast, the top of Callmigh Bluff (stage 5)
- [x] Phase `goonins` (2 of 2 start times): hole in the palace garden (room 1, (104,340)): hover in. 52 = Goonin Spy Hole; dash through the paper walls at x 122 / 168 / 216.
  - Mind (53): wood hides in eleven objects (type 40, slots 10-20; free again when their state is 157). Dash, it lands on his head, three at a time into the fire: B without a direction from (256,290).
  - Skill (54): Gooshido and 20 doubles (type 164, state 161 alive, 162 gone); they stand still while out of sight. All of them were hit before the scene came. y > 414 = the way out.
  - Body (55): Tokyo Tom is behind the flag with stars and stripes: dash up at (192,120).
  - Way out of 52: hover onto the net (one step high).
- The town planner keeps the floor of the house (`run.layer`): set it to 0 when Rocket comes out of the front door.
- [x] Way to the top (phase `summit`): level 4 of 154, crystal in the lower left corner (any dash breaks it now) -> level 5, slime 47 -> 153 y < 200 -> 155 -> ring 156.
- [x] Ring 156 (phase `top_ring`): tank with 430 HP against our 160. Loading at home does nothing (1 HP in 4,200 frames, shots are shot down); raids for his own ammo do ~40 a piece. Won in 1-2 tries out of 6 (3 battles won, 7 lost so far); most losses = Rocket's own hearts.
  - Engine room 64x56 is mirrored against arena 141: the upper corridor is a dead end, down, five bars at y 328-390, up, left.
- Slimechanic, page 1/2/3: A Little HP 100 G + 3 red balls + 4 red chests; Good Revamp 200 G + 2 red balls + 3 green things; Straightforward 100 G + 10 blue slimes + 1; Muscly 400 G; Zingy 200 G; Smart 60 G + 3 weights. Things come home in the smiley carts.
- [x] Phase `long_rope`: 155 -> 153 top, the coiled rope at (264,312) off the edge (flag 409) = straight way between ground and top; cave door (128,2744) -> 154 exit 13 -> 163 -> 164 (statue: all hearts).
- [x] Boss 5 Harvest Loon (phase `loon`, 165; 3 of 3 won once the rules were known). Rules read from the code (type table 0x02122990 - 12*68, stride 68: init, update, collide):
  - Projectiles are a list of their own: 0x0213E880, 80 x 0x74 bytes, +0x54 type, +0x55 state; type table 0x02120C08, stride 0x1c. 0x64 = his sickles, 0x66 = little reapers (last four HP), 0x0d = sword blow.
  - Nothing Rocket throws crosses the abyss. The slime knight (type 7) on his head swings the sword with **Y**; a sickle it meets flies off the way Rocket looks and takes 1 of 12 HP.
  - The big scythe sweeps along the ground (y 310, left to right, 1 px a frame): charge on the spot, let go, fly over it to the left.
- [x] Phase `loon_home`: 166, chest, Flabbot (type 162) has to ride on the head into the portal. 53 slimes.
- [x] Story at home -> king: seventh heart, flag 629 'Stage 6 Appears'.
- Optional in stage 5: three more arenas behind crystal walls (158, 160, 162; exits 16 and 17 of 153), slime 73 behind the crystal wall at the foot (153, (384,3016)).

### Last battle: Flucifer (phase `flucifer`): BEATEN with real inputs
- Story reached the end: "The Dark One, Flucifer, was laid to rest" (room 194), results (70 slimes), then home in Rocket's room with control. Hooly: "It's not over yet ... still 30 slimes you haven't rescued": there is no staff roll before all 100 are home.
- [x] The remaining 30 slimes, then the celebration and the staff roll. After Flucifer the flags 681-697 are partly set (free play).
- [ ] Main line (`AI_don`, played in one go from the ambush on): try 1 brought his tank to 0, but Rocket's hearts were gone at the same moment. A try only counts with hearts left.
- Won from a side state (start of the battle saved in an earlier line), not yet in one line with the chapters before it. Shoot-out: 1 of 3 start times (wait 70, 42,000 frames). Storm from the opened tank: 6 of 21 waits.
- Own decks 127 (lower), 128 (guns), 126 (engine); his 160 / 161 / 159, field 20; own 1000 HP, his 1500. Only Slival is on board.
- His guns load themselves; the own tank is at 0 HP after ~10,000 frames. Then they fall silent and Flucifer (type 99, 8 HP) comes over and goes for Rocket, not for the engine (still 10 HP after 60,000 frames): leave him alone, a duel only costs time.
- States: 0 walk, 5 wind-up (91 frames), 6 ring of fire (90), 1-4 blast at close range, 7/8 change of deck, 142 stairs. The ring starts 10 frames into state 6 and runs 4 px a frame: a plain hop clears it (`_ring_reflex`).
- Projectile type 50 = a flame on a round of ammo. The bot used to dash into burning rounds; without that Rocket lives about twice as long (`_burning`).
- A cannon takes one round until it has fired: put the pile into both in turn (`empty=True`).
- Cid takes no list with fewer than 30 rounds ("No" to the boulders only leads back to the menu). Krak Pot knows only the iron shield so far.
- Way in: stairs of 160 at (460,176) -> 161 -> right part of 160 -> five bars at x 930-1100, y 176 (each dash needs ~50 px of run-up; pressed against a bar it does nothing) -> down, right -> door (1628,332) -> 159, along y 168 to the engine (type 151, (704,168), 10 HP).
- Sign of the win: cut to room 20 with hearts left. An empty actor list is none, it is emptied when Rocket dies, too.
- Ambush in 205: leaving through the well (195) counts as lost; flag 459 is the win. The big door is an island in the floor map: hold Up (`_ambush_door`).
- `test_no_double_defs` was a bare function that the unittest runner never ran; it is a TestCase now.

### The last 30 slimes (needed for the real ending)

How a slime is given (read from the ROM's code and scripts):
- Captives in chests: actor type 9 in the spawn lists, param = number of the slime.
- Prize of a tank battle: switch at ARM9 0x020d3a88 (tank id at 0x0213aed8 -> slime). The arena of each tank id is in ppt_data.bin[14] (functions 18, 122, 131 of the script).

| arena | tank id | slime |   | arena | tank id | slime |
|---|---|---|---|---|---|---|
| 81 | 9 | 57 |   | 160 | 23 | 46 |
| 82 | 10 | 56 |   | 162 | 24 | 28 |
| 83 | 8 | 55 |   | 188 | 25 | 36 |
| 114 | 11 | 59 |   | 189 | 26 | 76 |
| 134 | 14 | 67 |   | 190 | 27 | 64 |
| 158 | 22 | 75 |   | 191 | 28 | 93 |

- Slime 35 comes from a scene: ppt_data.bin[13] at 0x0 (Tomb).
- Red wires (type 49) are springs (user's hint): a fully charged blast (A held ~70 frames), usually a diagonal one, from the wire's own height layer bounces off them and carries him over chasms. `_spring`.
  - 115: from the snow (402,118) down-left -> the closed plateau on the left -> 114's arena (slime 59).
  - 129: from 117's west door (580,228) down-left -> lower meadow; from (232,572) down-left -> all the way to the chest plateau (456,104) (slime 65); from the left plateau (124,158) up-right as well.
- Wings (type 48) are chimaera wings: thrown at a freed slime they fly it home (`_wing`).
- Ice slopes (cells 0x52/0x66, room 130) turn him into a ball (state 64): constant speed, bounces off walls, a held key sets the direction, and only a ball gets up a slope (`_ball134`, slime 67).
- Rooms 6, 10, 12, 14, 16 and others are decks of enemy tanks: the list FIELD/DECKS in real_bot.py tells the bot when it stands on a battlefield.
- Phases: prize_pen (84, 88), prize_forest (55, 57), prize_statue (56), prize_tomb (51, 40), prize_tank (89), prize_bluff (73, 46, 75), prize_yard (53), prize_wires (59), prize_pinball (65), prize_wall (67, 34).
- Every door of the game: table of pointers at ARM9 0x0212e694 (index room - 153, so room 0 is 153 words earlier); 8 bytes per exit code from 0x10 on: flag, room, x, y, shift, kind of arrival (19 = well or shell, 32 / 33 = falling in). Rooms that no scan had found: 76 (66, 72), 161 (153) -> 162, 190 and 191 (185).
- 72: a heap of leaves (plane 1 0x41) in the lower left corner hides a well (0x13) to 76: slimes 18 and 20 and a cart line (`phase_prize_leaves`).
- 153: an exit still shut has its code without the 0x10 bit (0x08 at the left edge = 0x18); the crystal in front (plane 1 0x6a) breaks only at a dash from right beside it (`phase_prize_crystal`, slime 28).
- 185: the rubble (plane 1 0x54) in the outer walls breaks at the sleeping bombs' blast; shells of 170 lead into both halves (`phase_prize_garden`, slimes 64, 93).
- Shell-shaped pads are wells that work both ways (153 bottom <-> top, 72 -> 64, 170 <-> 185).
- Slime 35 is the first captive of the Tomb, still in his box in 89 (`phase_prize_first`). Smiley carts are type 35; type 4 on the same rail can be a cannon's wagon.
- Storm of a tank: when raiders are at our engine already, they come first, whoever else is still on the lower deck.
- **ALL 100 SLIMES HOME, REAL ENDING AND STAFF ROLL SEEN** (real inputs, one chain of saves from the end of the story with 70 slimes; tank battles are tried again from a save at their start). Last ones: 28 (162), 35, 64 (190), 93 (191), 36 (188, 4th try), 76 (189, 3rd try), 69, 60.
- Phase `celebration`: with 100 slimes Bo and Hooly send Rocket to the king; B in front of the throne (49, (184,284)) -> thanks of the king and the princess -> staff roll (~17,000 frames) -> "that's all, slimes!" -> home, free play.
- The optional tanks are won in about one try of three: `_arena` varies what is loaded (worth 3 / worth 6 / whole piles) and the moment of the storm.
- Still to do: the last story battle in one line with the chapters before it; one run from power-on to the staff roll without a stop; self-check of the recompiled code in rooms 52-55, 126-128, 147, 152-156, 159-161, 163-205, 213-219; a run on a real Windows PC.

### The full run: one line of play from power-on to the end of the credits (tools/full_run.py)

- `RSPC_BLIND=1 python tools/full_run.py play OUT [SEED]` plays all phases in order with real buttons, no memory pokes. A lost phase is played again from its start with another wait before it; after four losses it goes back 1 to 4 phases. Only the buttons of the winning way stay in the line (OUT/line.mov: 16 bits of buttons per frame, nothing else). The same command goes on after a stop.
- `RSPC_BLIND=1 python tools/full_run.py replay OUT/line.mov` switches a fresh game on and presses only those buttons; after every phase the sha1 of the whole machine is compared with the recorded one.
- `RSPC_BLIND=1`: the native game does not draw unless a picture is asked for (186 -> 568 frames/s, machine state identical in 42 of 42 comparisons).
- [x] Complete line: 135 phases, 2,918,498 frames (about 13.5 h of game time), all 100 slimes, celebration and credits. The search for it: 4.8 million frames, 136 reloads. A second line (2,920,848 frames) shares its first 132 phases.
- **Seeds of Life**: every chapter hides one (flags 18-24, red chest with a heart, actor type 37 param 7), one heart each: rooms 79 (slot 42), 92 (39), 130 (26), 139 (30), 155 (19), 178 (29), 200 (22). One dash opens the chest, the fruit lies where the chest stood (`_seed`). Phase `seeds` fetches 139 and 155 before stage 7, `machines` the one of 200. Arnie: about 0 of 40 battles won with 14 half hearts, 2 of 6 with 20 (both wins from the same start moment).
- Every stage can be left where it was entered: the edge of its first room (exit code 0x1b) asks 'Return to town?' (`_walk_home`); so far used in 112.
- Ways home that were missing: 153's foot of the rope -> 154 -> 163's well -> 152; 130's walled stairs are slides (`_off_mountain`); 115's mushrooms are crossed with a dash.
- `prize_cave`: slimes 86, 90, 91 in the cave 167 behind the crystal of 152.
- [x] Self-check on that line: 300 frames of the recorded buttons from the start of every phase, and one save each of the rooms seen (rooms 49-217) with other buttons: 209 places, 548,589 runs of compiled functions compared with the interpreter, 0 differences.
- [x] **Proof**: a fresh game from power-on got only the recorded buttons, no save states: 2,918,498 frames, all 136 marks (sha1 of the whole machine) the same, 0 differences, 100 slimes. The recording is in `docs/full_run/` (`line.mov`: buttons per frame; `progress.json`: phase names, frame numbers, checksums; no game data). Again, about 85 minutes: `RSPC_ROM=your.nds RSPC_BLIND=1 python tools/full_run.py replay docs/full_run/line.mov`.

### Apps for Android, Windows and Linux (apps/)

- [x] `apps/core/host.c` (ROM check, save file, quick states), `apps/desktop/main.c` (SDL2), `apps/android` (Java + JNI, no Gradle). Interpreter only: no translated code, no game data in any package.
- [x] Engine faster: ARM/Thumb interpreters specialised per CPU, text layers per tile, sprites per row of tiles: 189-205 frames/s with picture on one PC core (before 100-117). Pictures, sound and machine state identical to the old engine; 5,904 pictures from 246 saves compared, 0 differences.
- [x] Same buttons on x86-64, arm64 and arm32 (qemu): checksums over all pictures, sound and memory of 1,600 frames equal.
- [x] Tried: Linux under Xvfb, Windows under Wine 9, Android 11 emulator (x86_64): choose ROM, title, buttons, menu, quick save/load, both orientations, resume after a kill, update over the old version.
- [ ] Not tried on real devices: speed on phones, sound latency, controllers.
