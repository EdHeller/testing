# ARM lifter coverage (what is translated, what is checked, what other lifters would add)

Two lifters, two jobs. Both read the ARM9 image the ROM header describes (load 0x02000000, 0x13ac18 bytes, no overlays, nothing compressed: the whole game's code is in it).

| | exact lifter `rspc/arm/lift.py` | readable lifter `tools/arm_lift.py` |
|---|---|---|
| purpose | executable spec: run any routine in Python on a memory image, flags exact, callees lifted on demand (`Runtime`) | drafts a person ports from: structured if / else / while, named helpers, actor-table fields |
| routines | **2921 / 2921** (`tools/arm_lift_all.py`) | **2921 / 2921** lift and compile (`tools/arm_lift.py --coverage`) |
| fidelity | checked against the real CPU: `tools/arm_difftest.py STATE --live` (real calls captured from the running game: registers, CPSR, main RAM, DTCM, ITCM in and out; 162 of 162 comparable real calls agree over five game states (room 4, garden challenge, a forest room, room 1, day 2; 62 calls touching hardware registers skipped)) and the older synthetic mode (a stub starts a routine with random arguments) | semantics are the high-level flag model (compare pairs, carry expression); the exact lifter is the reference |
| control flow | block machine (`pc` variable) | structured when the CFG allows (if/else, loops, returns, tail duplication); block machine fallback for irregular gotos |

## Instruction classes (ARMv5TE, ARM state) - all present in the code are handled by both
data processing incl. register-shifted operands and S-suffix flags (adc / sbc / rsc carry), mul / mla, long multiplies (umull / smull / umlal / smlal), DSP multiplies (smulbb / smlabb / smulw*...), ldr / str / ldrb / strb / ldrh / ldrsh / ldrsb / ldrd / strd with all addressing modes, ldm / stm incl. the `^` forms, swp / swpb, b / bl / bx / blx (register and immediate), clz, mrs / msr (cpsr; spsr kept), mcr / mrc (CP15 in a dictionary), swi (BIOS: WaitByLoop, Halt, IntrWait, Div, DivArm, Sqrt, CpuSet, CpuFastSet), PLD hints, exception returns (`movs pc, lr`, `ldm ...^`). Thumb only exists as the two-instruction BIOS stubs at the start of the image (`swi n; bx lr`), called with blx: handled as BIOS calls.
Instruction histogram of the code (290 106 instructions, 101 distinct mnemonics) is the measured basis; cdp / ldc / stc occur only in literal pools (data) and are never reached.

## Not covered (and why that is fine, or the next step)
* ARM7 code (sound, touch, Wi-Fi): not game logic; the ARM9 talks to it through IPC (ARM9 side is lifted).
* Hardware registers (0x04xxxxxx), VRAM, DMA: the lifters keep writes to non-RAM space in `Mem.other` / `io_writes`; a hook table (`Runtime.hooks`) replaces such routines.
* Interrupts / timing: a lifted routine runs to its return; nothing interrupts it.
* The readable lifter's `call_xxxxxxxx(...)` are unresolved callees; `tools/handler_dossier.py` shows what each is.

## What other lifters / decompilers do that ours does not (candidate additions, in order of value)
1. **Type and struct recovery** (Ghidra's decompiler, IDA Hex-Rays, Binary Ninja MLIL): turn `mem32(r0 + 0x98)` into `actor.class_record`. Ours names only actor-table rows. Next: a field-name table for the 0x11c-byte actor struct (offsets known from the ports: +0x23 layer, +0xb4 type, +0xb6 state, +0xb8 hp, +0x98 class record ...) applied by a pass over the drafts.
2. **Switch / jump-table recovery** (Ghidra "switch" analysis): the exact lifter executes `add pc, pc, rN lsl #2` tables; the readable one emits a dispatch on `pc`. A pass turning them into `match` would make drafts shorter.
3. **Dead-store / copy propagation / SSA cleanup** (angr/VEX, Binary Ninja LLIL->MLIL): drafts still have `vN = ...` temporaries; a simple propagation pass would remove most.
4. **Function signature inference** (Ghidra, IDA): which of r0..r3 are inputs, what r0 returns. Dossiers list callers; inferring from callers' set-up code would automate it.
5. **Symbolic / concolic path exploration** (angr): enumerate the conditions under which a routine writes a field - useful for directors (zone tests) and AI state machines. Our substitute: coverage-guided reading (`tools/pipeline/pc_coverage.py`).
6. **LLVM-based recompilation** (remill / McSema, RetDec): speed - the lifted Python is ~100-1000x slower than the DS; pure-Python per-frame execution of the whole game is not the goal, ported readable classes are. The exact lifter stays an oracle.
7. **Emulator-based lifting** (QEMU TCG / Unicorn): an independent oracle for the exact lifter besides DeSmuME (pip install of unicorn was not done in this environment).

## Memory model notes learned from the real-call check
* The game's stack and hot variables live in **DTCM** (0x027e0000, 16 KB), which is not part of the 4 MB main RAM that its address range mirrors: `rspc.arm.lift.Mem` now models DTCM (16 KB at 0x027e0000) and ITCM (32 KB at 0x01000000, mirrored) separately.
* Interrupts run during real calls (vblank, timers) and change counters and the IRQ stack; `--live` therefore compares only the words the lifted routine itself wrote, plus all registers (r0..r11, sp) and the flags it was entered with.
* Routines that read or write hardware space (key input 0x04000130, DMA, VRAM) are skipped (`Mem.io_reads` / `io_writes`): they cannot be reproduced from a RAM image. Hooks (`Runtime.hooks`) replace them when a port needs them.
