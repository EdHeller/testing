# Plan: porting the whole game quickly

## Where we are (measured, not guessed)
* ROM scope: 210 story stages + 85 versus stages, 28 script entries (ppt_data.bin), 137 message entries / 4 623 messages (msgdata.bin), 252 actor types using 166 sprite packs, 2 921 ARM9 routines (docs/arm_catalog.md), SDAT sound (17 songs, ~120 effects).
* Done: renderer (ds2d), text engine, script VM core, carry/dash/leaf mechanics, sound synth, ~45 scenes. Almost every scene so far was **recorded** from the emulator (OBJ output + camera + message timing) and replayed. That is exact but costs ~1-3 h per scene and does not generalise: 4 623 messages and ~300 stages cannot be reached this way.
* Strategy change: stop recording scenes, **port the engines once** and let the ROM's own data (scripts, spawn tables, messages, stages) drive them. Recordings stay only for pure cinematics (opening, results board) and as test oracles.

## Principles
1. Data over scenes: a scene is `(stage, script entry+offset, flags)`; nothing about it is hand-coded.
2. The emulator is the oracle, not the content source: every engine piece is verified by running both and comparing actor tables frame by frame (differential tests), never by eye.
3. Port by frequency: rank by how many stages / scripts use a thing; do the top of the list first.
4. No game data in the project (only references, positions, numbers).

## Phases (in order, each one unblocks the next)

### Phase 0 - tooling (1-2 days; mostly done)
* `tools/emu_shot.py` (fixed: the display buffer is BGRX - reading it as RGBA swapped red/blue in earlier measuring shots). All scripts use it.
* **Lock-step differ**: run emulator and port on the same key plan, dump the actor table (pos, state, anim, z, flags) every frame from both, report the first divergence. Everything below is checked with it.
* **Room explorer** (exists: explore.py / scan.py): exits graph, zone/script triggers per room -> data files.
* **Spawn-table reader**: find the ROM structure the room loader (versus/story stage init) uses to spawn actors, so rooms need no emulator visit (rooms 70-83 had to be visited by hand for their actor lists).

### Phase 1 - the script VM complete (3-5 days; biggest lever)
* The interpreter dispatches ~65 command types through tables 0x0212dd9c (start) and 0x0212df18 (per frame). Decode every handler (tool: tools/decode_event_script.py + arm lifter) and implement them: actor spawn/move/anim/face/remove, camera move/follow, fade/mosaic/BLDY, flags, branch/wait/barrier, message + choice (Yes/No), sound, map change, party/carry commands.
* Then every cutscene in all 28 script entries runs live: no recording. Coverage metric: % of command types implemented / scripts that run to their end headless.
* Choice boxes ("Return to town?") are part of the message command.

### Phase 2 - the actor engine (1-2 weeks)
* Generic Actor from the 252 type records (hp, gravity, box, handler addresses) with the shared 0x11c-byte layout (+0xb6 state, +0x23 layer, ...), mover + terrain (done: Collision, carry.py), hit/knock/catch (done), damage/hearts, death/drops, spawn.
* AI handlers: rank the 252 types by how often they appear in stage spawn tables (Phase 0), lift the top ~40 handlers semi-automatically: `arm_catalog` -> Python skeleton -> differential test per handler. Expect ~12 families (walkers, flyers, turrets, bosses, pickups, boxes/prisoners, carts, doors/gates, NPCs).
* Items/pickups/chests/apples/pots, Pocket, gold counters, HUD counters (live minimap + slimes-to-go).

### Phase 3 - directors (1 week)
* One director per chapter (0x0209c044 forest, 0x0209d2bc, 0x0209f23c, 0x0209ba4c ... 9 chapters): port the flag/zone/timer logic (small, regular code; the forest one is ~60% understood). Generated from the instruction stream into a table of (conditions -> request(script, offset)).

### Phase 4 - modes (2-3 weeks)
* Overworld/map + town (shops, houses, NPC walking), file select/save, results, game over.
* **Tank battles** (versus stages 81-84 and the Schleiman tank) - a separate engine: tank movement, ammo loading, shooting, enemy AI. Port after Phase 2 since it reuses actors.
* Mini-games (leaf challenge done; others by frequency).

### Phase 5 - polish and verification (continuous)
* Audio: sound-effect ids from PlaySE call sites (script command 17 + actor handlers) via a call-site table; BGM per room from the director/script.
* Golden traces: per chapter a key plan + expected actor-table CRCs; CI runs them.
* Performance (numpy/PIL hot spots), packaging, config.

## Order of work for the next sessions (concrete)
1. Lock-step differ (actor table dump from the emulator; same dump from the port's Actor objects).
2. Spawn-table reader -> every room instantiated with its actors (replaces forest_rooms.json "actors" and hand-collected lists).
3. Script VM: finish handlers in order of use count across the 28 entries; run all scripts headless to the end; compare message sequences to the emulator's text-call log.
4. Forewood Forest end to end through the generic engine (replace ForestRoom4/5 hand code): bomb, boulder, prisoners, Bough Beater, His Royal Wobbliness, tank prep, all prisoners carried out.
5. Next chapters by the same loop.

## What not to do
* No more per-scene OAM recordings for gameplay scenes.
* No hand-reading of directors one by one without the differ (error-prone: the room-id jump tables are easy to misread).
* No guessing from screenshots (use emu_shot.py + actor tables).

## Rough effort (one engineer)
Phases 0-3: ~5-6 weeks to run any chapter's scripted content faithfully; Phases 4-5: ~4-6 more weeks for modes, tank battles and polish. Content parity then comes mostly from data, not new code.

## Status of the automation (this session)
Built and in the repo: `tools/port_status.py` (coverage + queue), `tools/auto_port.py` (next item + dossier + commands), `tools/handler_dossier.py`, `rspc/rom/spawns.py` (spawn lists from the ROM; the generic rooms now draw every room's actors from it),
`tools/emu_trace.py` + `rspc/engine/trace.py` + `tools/trace_diff.py` (lock-step differ) with the first real result: room 4's walk diverged at frame 26 (the game pushes Rocket along an edge instead of stopping);
the differ located it, `player.Rocket._move` was fixed, and the walk now matches the game on all 200 frames (tests/test_lockstep.py). The recording/exploration scripts live in `tools/pipeline/` (docs/PIPELINE.md).
Measured starting point (docs/COVERAGE.md): see the top of that file for the live numbers; the queue's first items are the script command types by use count.
