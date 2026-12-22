# Story event scripts (the cut scenes)

The cut scenes (Rocket leaving his house, Bo calling him, the palace garden talk ...) are **bytecode scripts** run by a small VM in ARM9, not hard-coded AI.
The scripts are `ppt_data.bin` entries (the town walk is entry 6; the game copies it to RAM at 0x02300660).

* Interpreter: ARM9 0x020ac660 ... 0x020acfdc; the state object's +8 is the script pointer, +4 the script base. Every frame the VM runs each active command's handler through a table of function pointers
  (`blx` at 0x020ac7e8) and advances the script pointer when a handler reports the command finished.
* Command format: `[type u8][length u8][args ...]`, length includes the two header bytes. First command of the town script is at +0x00eb.
* Handlers seen in the town scene (type -> handler): 5 wait (0x020a9d78; args = u16 big-endian frames), 12 message (0x020a9860: entry id u16 le = 38 for msgdata.bin[38], then the message number),
  4 (0x020a9dc4), 23 (0x020a9040), 50 (0x020a7dc8), 2 (0x020a9fb8), 10 (0x020a9ab8), 11 (0x020a99f0), 13 (0x020a9734), 17 (0x020a938c), 36 (0x020a8534), 56 (0x020a7a3c), 9 (0x020a9b30),
  16 (0x020a93c8), 51 (0x020a7d14), 55 (0x020a7ae8), 45 (0x020a81b4), 54 (0x020a7b68), 47 (0x020a79f0).
* A message command calls the message request API at 0x020de68c / 0x020de6dc (the handler around 0x020a9930), which fills the message object that the per-frame message step (0x020e23ec,
  see text_engine.md) types out.
* Movement commands steer actors with the "move toward target" routine 0x02037e4c (direction from the angle table, speed = table value >> 2); the camera follows the actor chosen by the scene
  (camera = actor - (128, 96)).

`tools/decode_event_script.py ENTRY [PACK] [START]` lists a script's commands. Timing seen in the real run (frames after the scene starts): message command at +138 (Bo: "Hey, big bruvver!"), wait 30,
wait 60, second message at +440 ... (A presses decide when the box closes; `wait` counts game frames).

What is ported: the typing speed (Typewriter). What is not: the command handlers (actor spawning/moves, camera targets, animation commands) - the Boingburg scene still replays recorded object output.

## The interpreter (ported: rspc/engine/script.py)

* `ppt_data.bin[6]` holds many sub-scripts. A request (0x020ace94 entry, offset) makes the loader (0x020ac1a0) copy the commands from `offset` up to and including the first type-1 command, so a scene
  is a range such as 0xb03..0xd88 (garden after the clean sweep, messages 31-37), 0xd8a..0xdc6 (the palace door text), 0xdc8..0xe01 (the idle text). The garden cut scene of messages 12-30 is 0x651..0xb01.
* Per frame (0x020acf58): the main loop (0x020ac728) starts commands until one blocks, then the slots' per-frame handlers run (0x020ac6b0). 32 slots of 0x48 bytes (0x022106c0): +0x1e flags (1 running,
  2 async), +0x1a type, +0x1b actor id, +0x10 counter, +0x20.. arguments, +0x30 per-frame handler. Start handlers table 0x0212dd9c, per-frame handlers 0x0212df18 (0 = none). Argument readers: 0x020aa294
  (header), 0x020aa264 (actor id, mapped by 0x020aa088), 0x020aa1c4/1d0 u8, 0x020aa1dc u16 and 0x020aa1f4 u32 (big-endian), 0x020aa254 (async flag byte).
* Blocking rule: a command with a per-frame handler blocks the script until the handler returns 0, unless its slot is async; commands without one never block. `wait n` started in frame f lets the next
  command start in frame f + n; barrier (type 9) waits until no other slot (with the same actor id, or any when 0xff) is running; message (12) waits while the message system is busy; end (1) ends it.
* `rspc/engine/script.py` implements the dispatcher and these handlers; tests/test_script.py checks the command stream (83 commands, positions and types) and every wait of the real run of script 0xb03
  (tests/fixtures/vm_trace_town.json, recorded with tools/emu_trace_script.py). The actor / camera / animation commands (types 2, 4, 10, 13, 15, 16, 18, 22, 23, 25, 29, 30, 31, 36, 45, 47-57 ...) still
  have to be ported from their handlers (table printed by the commands above) - they steer actors with the move-toward routine 0x02037e4c and the actor table 0x02143b20.

## The scene director (0x0209d8bc)

Every frame the game calls a per-room "director" (the room id from 0x020c8b20); the garden's one is at 0x0209de08 (room 1). While the chapter flags are 0xcb = 1 and 0xcc = 0 it counts frames
(0x0213afb8) and watches Rocket's position (actor 0x0213b00c, 24.8 fixed point):
* 1200 frames (0x4b0): remove the actors 0x32-0x34 (Hooly, Swotsy, Bo) and request script 6 at 0xdc8 (the idle text, message 39), then they come back;
* x 256..320, y 232..240 (the palace door): script 0xd8a (message 38, then the command at 0xda9 walks Rocket 32 px back);
* x 224..352, y 368..416 (the way out to the south): clear flag 0xcc, script 0xb03 (messages 31-37; Rocket waits, the earthquake shakes the camera, everyone leaves to see what is going on in town);
* other branches for other flag states further down (script offsets 0x1634 / 0x147d with flag 0xf2 / 0xe7 ...).
GardenFree (engine/game.py) is this branch for the first state; GardenTown plays the script's recording.

## The whole chapter is one script (ppt_data.bin entry 6, 8036 bytes)

`tools/script_messages.py` lists the message commands (type 12, args `00 00 <msgdata entry=0x26> <offset u16 big-endian> 00 ..`): all of msgdata.bin[38] in order -
0 +0126, 1 +01a6, 2 +0366 ... 30 +0aaa, 31 +0b5c ... 37 +0cdd, 38 +0da0, 39 +0dde, 40 +10bf ... 63 +1f18 (11 is the tutorial's "Give Elasto Blast a go!" and is not in the script).
So the garden scene of messages 12-30 (ported as a StoryScene from a recording), the three "town" messages 31-37 and the gate texts 38/39 are consecutive stretches of the same script.

Seen in the real game after message 30 (pressing only A, then walking with the d-pad from the state where the camera has panned to Rocket):
* the script VM (0x020ac7e8 dispatch) does not run while Rocket walks about the garden; Rocket moves on his own (collision as in the stage's terrain plane 0, the three NPCs are solid);
* walking Rocket to the tower door at the left (~(49,138)) or pressing down against the south wall at the right (~(592,332)) or the bottom-left corner (~(32,363)) starts a small script
  (VM state at 0x022106c0, commands of type 0) that shows messages 38 and 39; nothing else was found by walking and dashing, so what resumes the chapter (message 31, "At least you can still
  move around ...") is still unknown - probably a trigger region or a flag set by something Rocket has to do.
* the handler table of the VM is built at run time (0x020ac838 holds a pointer to RAM); the per-type semantics (2, 4, 10, 11, 13, 15, 16, 17, 18, 22, 23, 25, 29, 31, 35, 36, 45, 47, 50, 51, 54, 55, 56)
  still have to be read from the handlers listed above before the script can be run by a ported VM.

## Forewood Forest (ppt_data.bin[12], messages msgdata.bin[53])

The level's script has ~70 sub-scripts (ended by type 1): 0x0 intro (messages 0-2), 0x1cd (3: "too early to go back", left exit x < 160), 0x1e6 (17: same, carrying a slime), 0x1ff (4, 5: the voice in the box),
0x265 (6), 0x27e (16), 0x297 (7), 0x2ab (8), 0x2bf (9: Swotsy freed), 0x2f5 (10), 0x306 (11), 0x317 (12), 0x384 (13, 19, 18), 0x3bc / 0x3ff (14), 0x44d (15) ... 0x2d0a (85-90). The level director is ARM9 0x0209c044
(room 0x40, jump table at 0x0209c074): flag-driven (0x119 box scene seen, 0x128, 0x133 ...), zones are Rocket positions in 24.8 fixed point (e.g. x 0x1f000..0x22000 = 496..544 starts 0x1ff).
Hit boxes seen: the box (actor type 9 at 584,144, half sizes 20 x 16) reacts when a dashing Rocket gets within |dx| <= 44 (hit at x = 540.6); hit state 1 -> 3 (49) -> 4 (88) -> script 0x2bf at +135.

### Forest director, room 0x40 (decoded)
Flags: 0x119 box scene seen, 0x11a box opened, 0x11b Swotsy was hit, 0x11c caught once, 0x11d throw hint shown, 0x11e Swotsy sent off, 0x11f letter read, 0x128 level exit allowed. Swotsy = actor type 156 (slot 4). Scripts: 0x384 (13, pan, 19, pan back, 18), 0x55b (19), 0x317 (12, mosaic reset to 560,144 / 608,144), 0x3bc (14, he flies off), 0x44d (15), 0x2f5/0x306 (10/11 hints after 0xe10 idle frames), 0x1cd/0x1e6 (3/17), 0x265/0x27e (6/16), 0xee6 = room change to room 0x41 (stage 65). Implemented in rspc/engine/forest.py + game.ForestCarry.
