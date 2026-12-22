#!/usr/bin/env python3
"""run_scripts [ENTRY...] -- run every sub-script of ppt_data.bin entries (default: all) through the script VM with the actor-table environment (rspc/engine/script_env.py) and report how many commands ran,
which command types had no port (they finish at once), and which scripts did not end. A script-level coverage check for the automation pipeline."""
import sys, collections
sys.path.insert(0, __file__.rsplit("/tools/", 1)[0])
from rspc import cli
from rspc.engine import script, script_env


def _env(rom):
    e = script_env.ActorEnv(arm9=rom.arm9())
    e.instant_walk = True
    return e


def sub_scripts(blob):
    pos = 0
    while pos + 2 <= len(blob):
        cmds = script.extract(blob, pos)
        if not cmds:
            break
        yield pos, cmds
        pos = cmds[-1].pos + cmds[-1].length
        if cmds[-1].length < 2:
            break


def main(argv):
    rom = cli.open_rom()
    entries = cli._entries(rom, "ppt_data.bin")[1]
    ids = [int(a) for a in argv] or range(len(entries))
    total, unported, stuck, errors = 0, collections.Counter(), [], []
    ops = collections.Counter()
    for e in ids:
        blob = entries[e]
        n = 0
        for pos, cmds in sub_scripts(blob):
            if cmds[-1].type != 1:
                continue
            try:
                env, vm = script_env.run(blob, pos, env=_env(rom), max_frames=3000)
            except Exception as ex:                      # a misparsed region (data between scripts) or a handler argument mismatch
                errors.append((e, hex(pos), type(ex).__name__))
                continue
            n += len(vm.log)
            total += len(vm.log)
            for o, c in env.unported_ops.items():
                ops[o] += c
            for t, c in env.unported.items():
                unported[t] += c
            if not vm.finished:
                stuck.append((e, hex(pos)))
        print("entry", e, "commands run", n)
    print("total commands run", total)
    print("unported types (count):", dict(unported.most_common()))
    print("unported actor ops of command 18 (op: count):", dict(ops.most_common(40)))
    print("scripts that raised:", len(errors), errors[:10])
    print("scripts that did not end in 3000 frames:", stuck[:20], len(stuck))


if __name__ == "__main__":
    main(sys.argv[1:])
