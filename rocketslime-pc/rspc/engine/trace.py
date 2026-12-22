"""The port's side of the lock-step differ (tools/emu_trace.py is the emulator's side): play a key plan against a scene and record, per frame, the same fields of the same actors.

`adapter` knows how to read a scene's actors as trace rows; ADAPTERS maps a scene class name to one. A scene that gets an adapter can be compared against the real game with
`python tools/trace_diff.py EMU.json PORT.json`."""
import json

try:
    import pygame
except Exception:                                             # pragma: no cover
    pygame = None

DS_TO_PYGAME = {"KEY_A": "K_z", "KEY_B": "K_x", "KEY_UP": "K_UP", "KEY_DOWN": "K_DOWN", "KEY_LEFT": "K_LEFT", "KEY_RIGHT": "K_RIGHT"}


class _Keys:
    def __init__(self, held):
        self.held = held

    def __getitem__(self, k):
        return k in self.held


def room4_rows(scene):
    """ForestRoom4: Rocket (slot 0, type 115) and the rockbomb (slot 8, type 5)."""
    r, b = scene.rocket, scene.bomb
    rows = [dict(slot=0, type=115, x=r.x, y=r.y, z=r.z / 256.0, layer=r.layer)]
    rows.append(dict(slot=8, type=5, x=b.x, y=b.y, z=b.z, state=b.c.state))
    return rows


def roomn_rows(scene):
    """ForestRoomN: Rocket and the first carryable item."""
    r = scene.rocket
    rows = [dict(slot=0, type=115, x=r.x, y=r.y, z=r.z / 256.0, layer=r.layer)]
    for it, slot in zip(scene.items, (9, 10, 11, 12)):
        rows.append(dict(slot=slot, type=41, x=it.x, y=it.y, z=it.z, state=it.c.state))
    return rows


ADAPTERS = {"ForestRoom4": room4_rows, "ForestRoom4After": room4_rows, "ForestRoomN": roomn_rows}


def run(scene, plan, n):
    """-> list of per-frame dicts like emu_trace's (actors = adapter rows)."""
    adapter = ADAPTERS[type(scene).__name__]
    held, out = set(), []
    for f in range(n):
        for item in plan:
            if len(item) == 3 and item[1] == "poke":
                if f == item[0]:
                    scene.rocket.x, scene.rocket.y = float(item[2][0]), float(item[2][1])
                continue
            st, ln, ks = item
            for k in ks:
                if f == st:
                    held.add(getattr(pygame, DS_TO_PYGAME[k]))
                if f == st + ln:
                    held.discard(getattr(pygame, DS_TO_PYGAME[k]))
        scene.keys = _Keys(held)
        scene.update(set())
        out.append(dict(f=f, actors=adapter(scene)))
    return out


def dump(frames, path):
    json.dump(frames, open(path, "w"), separators=(",", ":"))
