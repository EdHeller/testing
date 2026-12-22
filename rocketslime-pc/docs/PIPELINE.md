# The automation toolbox (what runs by itself, what a person still decides)

Everything reads the user's ROM; nothing of the game is stored. Emulator tools need the py-desmume venv (docs/emulator_notes.md), `RSPC_ROM` and `RSPC_WORK` (a working directory for save states / traces).

| step | tool | what it does |
|---|---|---|
| measure | `python tools/port_status.py --write` | coverage of script commands / actor types / rooms against the ROM's own data, ranked work queue -> docs/COVERAGE.md, docs/work_queue.json |
| choose | `python tools/auto_port.py 3` | next 3 queue items, each with its handler dossier and the capture commands |
| understand | `python tools/handler_dossier.py script:19 actor:5 0x020a925c` | size, callees (marks ported ones), RAM globals, callers, disassembly of a routine / command handler / actor handler |
| data | `rspc/rom/spawns.py` | actor spawn lists of every room straight from mon_data.bin (table 0x02128e90): no emulator visit needed |
| world | `tools/pipeline/explore.py` | walks every exit of every reachable room in the emulator -> room graph (rspc/data/forest_rooms.json) |
| triggers | `tools/pipeline/scan.py` | places Rocket on a grid in each room and logs every script request / text call (zone triggers) |
| record (cinematics only) | `tools/pipeline/pass1.py`, `mkspec.py`, `emu_record_drive.py`, `bldy_run.py`, `build_story_scene.py` | adaptive A-press pass -> spec -> OBJ/BG recording -> scene data |
| verify | `tools/emu_trace.py` (plan entries `[frame, "poke", [x, y]]` move Rocket)  + `rspc/engine/trace.py` + `tools/trace_diff.py` | lock-step: same key plan on the game and the port, per-frame actor table, first divergence per slot / field |
| read big routines | `tools/pipeline/pc_coverage.py` | which blocks of a lifted routine run in the frames you care about (coverage-guided reading) |
| screenshots | `tools/emu_shot.py` | the only correct way to get an image out of the emulator (BGRX) |

## The loop (per item)
1. `auto_port.py` -> read the dossier, read the callers' conditions, write the Python class / function (no registers: named fields, the ARM is only the specification).
2. Capture the real behaviour with a small probe (pipeline/probe.py), `emu_trace.py` the situation, store the numbers under tests/data/ (positions / states are allowed, pictures and tiles are not).
3. `trace_diff.py` until every slot / field is within tolerance; add a unit test that replays the stored trace (see tests/test_lockstep.py).
4. Register the item in rspc/engine/registry.py and rerun `port_status.py --write`; the queue moves on.

## What is still manual (and how to shrink it)
* Reading the conditions of a director (tools: handler_dossier + the zone scan show where they fire; a generator turning a director into a table of (conditions -> script request) is the next tool to write).
* Choosing probe situations. Shrinks as the spawn tables + the room graph give every room's start state automatically.
* Cinematics keep using the recorders; gameplay does not.

## The lifter (tools/arm_lift.py)
`python tools/arm_lift.py --all` turns every script-command start / per-frame handler into a structured Python draft (docs/lifted/script_handlers.py): constants resolved, predicated instructions and forward branches as
if / else, the argument readers, flag helpers and actor-table rows named (`actors[i].set_u8(0xb6, v)`). 69 of 94 handlers lift completely; the rest are marked INCOMPLETE where they loop or use instructions it does not model yet.
`python tools/arm_lift.py script:47 0x020a8ec0` lifts one routine. A person then writes the clean version from the draft (names, no register-shaped temporaries) - see rspc/engine/script_cmds.py + tests/test_script_cmds.py
for the first six commands - and `tools/port_status.py` moves the queue on. Loops (backward branches -> `while True` / `continue` / `break`), `mla`, S-suffixed flag setting, jumps to the exit sequence as `return` and tail duplication of short join blocks are done: 93 of 94 script handlers lift completely, and the 7.6 KB actor mover (0x02032474) lifts completely (~2900 lines) through the block-dispatch fallback (`pc` variable + real r0..r12 variables: a draft to read, not a program to ship). Literal pools are skipped as data. Next lifter work: the jump-table `ldr pc` switch, and a pass that renames `vN` from helper names.

## Lifter validation (tools/arm_lift_all.py, tools/arm_lift.py --coverage, tools/arm_difftest.py)
`python tools/arm_lift_all.py` - the exact lifter on all 2921 routines (100%). `python tools/arm_lift.py --coverage` - the readable lifter on all of them (100% lift and compile).
`python tools/arm_difftest.py STATE.dst --live --n 400 --frames 300` (needs RSPC_EMU_PYTHON, RSPC_ROM, RSPC_WORK) compares the exact lifter with the real CPU on calls the game really makes; `--reuse` re-checks the saved captures after a lifter change.
Details and the list of what other lifters would add: docs/lifter_coverage.md.

## One-command refresh
`python tools/refresh_all.py [--quick]` regenerates the argument layouts (tools/gen_arg_layouts.py -> rspc/data/script_arg_layouts.json, 70 of 87 command types in use matched against every real command), the lifted drafts (script handlers / actor ops / actor handlers), docs/COVERAGE.md + docs/work_queue.json, runs every script through the VM (tools/run_scripts.py) and the unit tests, and prints where the port stands and the next queue items.
