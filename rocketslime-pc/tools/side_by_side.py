#!/usr/bin/env python3
"""side_by_side REC OUT [EVERY] [FIRST] [LAST|-] [LEAD]: replay the key stream the port's bot played (BOT_RECORD=REC tools/playthrough.py ...) on the REAL game from boot, key for key.

Every EVERY frames (default 60) both screens of the real game are saved to OUT/real_NNNNNN.png (the port's pictures for the same frames come from BOT_CAPTURE with the same EVERY; both stay
outside the project), and every frame's Rocket position + the chapter flag + gold go to OUT/real_trace.json (numbers only). tools/shot_diff.py match / tools/side_by_side_report.py then
line the two sides up. Run it with the py-desmume venv; frames are 0-based indices into the record."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import pygame
import real_bot as R


HOLD = int(os.environ.get("SBS_HOLD", "3"))


def main(rec_path, out, every=60, first=0, last=None, lead=0):
    rec = json.load(open(rec_path))
    os.makedirs(out, exist_ok=True)
    real = R.Real(os.environ["RSPC_ROM"])
    for _ in range(lead):                                    # the real game's boot / logos take longer than the port's opening: idle frames first
        real.frame(set())
    f = 0
    trace = []
    tails = {}                                               # a one-frame press in the port is held for HOLD frames on the real game (it polls for rising edges between its own frames)
    last = last if last is not None else sum(r[2] for r in rec["runs"])
    for held, pressed, count in rec["runs"]:
        base = {pygame.key.key_code(k) for k in held}
        press = {pygame.key.key_code(k) for k in pressed}
        for _ in range(count):
            keys = set(base) | press
            for k in list(tails):
                keys.add(k); tails[k] -= 1
                if tails[k] <= 0:
                    del tails[k]
            for k in press:
                tails[k] = HOLD - 1
            press = set()
            if f >= last:
                break
            real.frame(keys)
            if f % every == 0 and f >= first:
                real.shot(os.path.join(out, "real_%06d.png" % f))
            if f % 4 == 0:
                x, y = real.pos()
                trace.append((f, x, y, real.emu.memory.unsigned.read_long(R.FLAGS), real.gold()))
            f += 1
        if f >= last:
            break
    json.dump(trace, open(os.path.join(out, "real_trace.json"), "w"))
    print("replayed", f, "frames; last real pos", real.pos(), "flags", hex(real.emu.memory.unsigned.read_long(R.FLAGS)), "gold", real.gold())


if __name__ == "__main__":
    a = sys.argv
    main(a[1], a[2], int(a[3]) if len(a) > 3 else 60, int(a[4]) if len(a) > 4 else 0, int(a[5]) if len(a) > 5 and a[5] != "-" else None, int(a[6]) if len(a) > 6 else 0)
