# recomp - the whole game, translated automatically

A static recompiler for the ROM you own. It turns the game's main program (281,805 ARM instructions, 3,112 C functions) into C, compiles it, and runs it on a small hand-written model of the DS hardware. Nothing is ported by hand scene by scene, so every room, script, boss and menu comes along at once.

    pip install pygame-ce ziglang        # ziglang is only needed when there is no gcc / clang
    python recomp/build.py               # about 1-2 minutes the first time; reads rom/*.nds
    python recomp/play.py                # keys are listed at the top of the file

`recomp/build/` holds the generated C, the library and nothing you should share: it is derived from the ROM and is ignored by git. The repository contains only the tool and the hardware layer.

| file | what it is |
|---|---|
| gen.py | finds the code (entry point, calls, prologues, pointers, jump tables) and writes C, one function per group of blocks |
| cpu.c | ARM/Thumb interpreter: the sound processor's program (not translated), 687 special instructions, anything gen.py missed; BIOS calls |
| hw.c | memory map, DMA, timers, processor link, cartridge, save chip, touch screen, clock, sound channels |
| gpu.c | the two 2D picture units (the 3D unit is not modelled: no 3D command has been seen from this game so far) |
| run.c | main loop and the self-check |
| dst.c | opens emulator save states |
| nds.py, play.py | Python access, playable window |
| shim/ | stands in for py-desmume, so the existing tools and tools/real_bot.py drive the port: put recomp/shim first on PYTHONPATH |

Checks: `nds_check(n)` runs each translated entry point against the interpreter from the same machine state (the first n times it is used) and compares registers, flags and all memory.

Known limits: average timing instead of cycle-exact timing; sound capture (used for reverb) and wireless are missing; the port writes its own snapshots, and also opens DeSmuME save states (.dst, uncompressed; dst.c) - sound channels start silent.
