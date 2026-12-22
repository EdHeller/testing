#!/usr/bin/env python3
"""real_bot: the playthrough bot for the REAL game (DeSmuME), so scenes can be recorded, compared with the port and checkpointed.
It presses only keys (the DS pad through py-desmume), reads Rocket's position / the chapter flags from RAM, and saves a state at the start of every phase:

    LD_LIBRARY_PATH=.../py_desmume.libs  emu_venv/bin/python tools/real_bot.py OUT_DIR [FIRST_PHASE] [LAST_PHASE] [--state FILE.dst]
    -> OUT_DIR/NN_phase.dst (save states, kept OUTSIDE the project), OUT_DIR/log.txt, OUT_DIR/NN_phase.png (both screens)

Walking uses the port's own terrain for the room (the same A* as tools/bot.py): a PortView puts Rocket's RAM position into a port scene of the same stage and asks it which cells are walls.
The leaf challenge is played by the port bot's policy on a shadow scene that is stepped with the same keys as the real game (the real Rocket's position is compared with the shadow's every frame
and the drift is logged), so the two stay in step as long as the port's physics are right - which makes a drift a finding.
RAM used (measured, docs/forest_notes.md): Rocket's actor x / y (24.8) at 0x02143b20 / 0x02143b24, chapter flags bitmap at 0x0213b260, gold u32 0x0213b0c0.
Needs: the py-desmume venv (also pygame, numpy, capstone, pillow), RSPC_ROM, SDL dummy drivers."""
import os, sys, struct, time
os.environ.setdefault("SDL_VIDEODRIVER", "dummy"); os.environ.setdefault("SDL_AUDIODRIVER", "dummy"); os.environ.setdefault("RSPC_AUDIO", "0")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
from desmume.emulator import DeSmuME
import desmume.controls as C
import pygame
import bot as B
import playthrough as P
from emu_shot import screen

ROCKET_X, ROCKET_Y, FLAGS, GOLD = 0x02143B20, 0x02143B24, 0x0213B260, 0x0213B0C0
KEYMAP = {pygame.K_z: "KEY_A", pygame.K_x: "KEY_B", pygame.K_RETURN: "KEY_START", pygame.K_UP: "KEY_UP", pygame.K_DOWN: "KEY_DOWN", pygame.K_LEFT: "KEY_LEFT", pygame.K_RIGHT: "KEY_RIGHT",
          pygame.K_q: "KEY_L", pygame.K_w: "KEY_R"}


class Real:
    def __init__(self, rom, state=None):
        self.emu = DeSmuME(); self.emu.open(rom)
        self.f = 0
        self.down = {}
        if state:
            self.load(state)
        for k in KEYMAP.values():
            self._key(k, False)

    def load(self, state):
        """Load a save state and clear the pad: a state keeps the keys that were held when it was saved (stale bits made blasts drift sideways in early measurements)."""
        self.emu.savestate.load_file(state)
        self.emu.input.keypad_update(0)
        self.down = {}
        for k in KEYMAP.values():
            self._key(k, False)

    def _key(self, name, on):
        if self.down.get(name) != on:
            self.down[name] = on
            (self.emu.input.keypad_add_key if on else self.emu.input.keypad_rm_key)(C.keymask(getattr(C.Keys, name)))

    def press(self, held):
        want = {KEYMAP[k] for k in held if k in KEYMAP}
        for name in KEYMAP.values():
            self._key(name, name in want)

    def frame(self, held=()):
        self.press(held)
        self.emu.cycle()
        self.f += 1

    def pos(self):
        m = self.emu.memory
        return (m.signed.read_long(ROCKET_X) / 256.0, m.signed.read_long(ROCKET_Y) / 256.0)

    def flag(self, n):
        return bool(self.emu.memory.unsigned.read_byte(FLAGS + (n >> 3)) >> (n & 7) & 1)

    def gold(self):
        return self.emu.memory.unsigned.read_long(GOLD)

    def save(self, fn):
        self.emu.savestate.save_file(fn)

    def shot(self, fn):
        screen(self.emu).save(fn)


class PortView:
    """A port scene of the same stage whose Rocket is held at the real Rocket's RAM position, so the port bot's path search can be used on the real game."""
    def __init__(self, scene, real):
        self.sc, self.real = scene, real
        self.rocket = getattr(scene, "rocket", None)

    def sync(self):
        x, y = self.real.pos()
        if self.rocket is not None:
            self.rocket.x, self.rocket.y = x, y
        else:
            self.sc.x, self.sc.y = x, y

    def __getattr__(self, k):
        return getattr(self.sc, k)


def mash(real, frames, every=24, held=()):
    for i in range(frames):
        real.frame(set(held) | ({pygame.K_z} if i % every < 3 else set()))


def drive(real, view, gen, limit, done=lambda: False):
    """Run a port-bot policy generator on the real game: each frame the policy sees the port scene with Rocket moved to the real position."""
    for _ in range(limit):
        view.sync()
        try:
            out = next(gen)
        except StopIteration:
            return True
        held = out[0] if isinstance(out, tuple) else out
        real.frame(held)
        if done():
            return True
    return False


# ---- phases ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def port_game():
    from rspc import cli
    from rspc.engine.assets import Assets
    from rspc.engine import game
    pygame.init(); pygame.display.set_mode((10, 10))
    rom = cli.open_rom(os.environ["RSPC_ROM"])
    return game.Game(Assets(rom), rom, start="title"), rom


class Run:
    def __init__(self, out, state=None):
        os.makedirs(out, exist_ok=True)
        self.out, self.n = out, 0
        self.real = Real(os.environ["RSPC_ROM"], state)
        self.g, _rom = port_game()
        self.log = open(os.path.join(out, "log.txt"), "a")

    def say(self, *a):
        s = "[%6d] %s" % (self.real.f, " ".join(str(x) for x in a))
        print(s, flush=True); self.log.write(s + "\n"); self.log.flush()

    def checkpoint(self, name):
        self.n += 1
        base = os.path.join(self.out, "%02d_%s" % (self.n, name))
        self.real.save(base + ".dst"); self.real.shot(base + ".png")
        self.say("checkpoint", name, "pos", self.real.pos(), "gold", self.real.gold())

    def view(self, scene_name):
        sc = self.g._make(scene_name)
        return PortView(sc, self.real)


def phase_boot(run):
    """Boot, A through the logo and the title (START after frame 1500), the name entry (START, Yes) and the story, until Rocket stands at the leaf challenge's start (64, 56)."""
    r = run.real
    while r.f < 9000:
        k = set()
        if (r.f % 24) < 3:
            k.add(pygame.K_z)
        if r.f > 1500 and (r.f % 90) < 3:
            k.add(pygame.K_RETURN)
        r.frame(k)
        if r.f > 4500 and r.pos() == (64.0, 56.0):
            run.say("leaf challenge start reached")
            return True
    return False


def phase_leaf(run):
    """The 60 s leaf challenge with the port bot's blasts. The countdown ends when Rocket answers the pad: press a direction until he moves, then the shadow port scene and the real game take the same keys."""
    r = run.real
    x0 = r.pos()
    f0 = r.f
    mash(run.real, 600)                                       # the challenge's intro (Hooly's lines, the countdown): A
    while r.pos() == x0 and r.f - f0 < 1500:
        r.frame({pygame.K_RIGHT})                              # until the pad answers: the first frame he moves is the first of the shadow
    run.say("control at frame", r.f, "pos", r.pos())
    view = run.view("leaf_challenge")
    sc = view.sc
    # the real Rocket has taken his first step right (the pad answered one frame ago): the shadow starts from the same place, held at the same walking speed
    keys = B.Keys()
    pygame.key.get_pressed = lambda: keys
    sc.rocket.x, sc.rocket.y = x0
    keys.held = {pygame.K_RIGHT}; sc.update(set())
    sc.rocket.x, sc.rocket.y = r.pos()
    gen = P.leaf_challenge(sc)
    worst, seen = 0.0, set()
    for i in range(4300):
        try:
            out = next(gen)
        except StopIteration:
            break
        held = out[0] if isinstance(out, tuple) else out
        keys.held = set(held)
        sc.rocket.x, sc.rocket.y = r.pos()                     # the shadow takes the real position at the start of every frame, so the leaves it clears are the ones the real Rocket cleared
        sc.update(set())
        r.frame(held)
        rx, ry = r.pos()
        d = max(abs(rx - sc.rocket.x), abs(ry - sc.rocket.y))      # (one frame of the port's physics against the real one)
        worst = max(worst, d)
        for th in (1.0, 4.0, 16.0):
            if d > th and th not in seen:
                seen.add(th)
                run.say("drift >", th, "at leaf frame", i, "keys", sorted(pygame.key.name(k) for k in held), "real", (round(rx, 1), round(ry, 1)), "port", (round(sc.rocket.x, 1), round(sc.rocket.y, 1)), "port state", sc.rocket.state)
        rc = r.emu.memory.unsigned.read_long(0x0213AF68)          # the real game's count of cleared leaf cells (docs/backgrounds_and_layers.md: 61 = CLEAN SWEEP)
        pc = 61 - len(sc.field.leaf_tiles)
        if rc != pc and "cnt" not in seen:
            seen.add("cnt")
            run.say("cleared-count differs at leaf frame", i, "real", rc, "port", pc, "real pos", (round(rx, 1), round(ry, 1)), "port state", sc.rocket.state)
        if i % 600 == 0 and sc.field.leaf_tiles and len(sc.field.leaf_tiles) < 8:
            run.say("  leaves left", sorted(sc.field.leaf_tiles))
        if i % 300 == 0:
            run.say("leaf frame", i, "remaining", sorted(sc.field.leaf_tiles)[:4], "real", (round(rx, 1), round(ry, 1)), "port", (round(sc.rocket.x, 1), round(sc.rocket.y, 1)), "tiles left", len(sc.field.leaf_tiles), "drift", round(d, 1))
        if sc.cleared and i > 0 and sc.after > 5:
            break
    run.say("leaf done in", i, "frames, port cleared:", sc.cleared, "worst drift", round(worst, 2), "leaves the port still sees:", len(sc.field.leaf_tiles))
    mash(r, 900)                                               # the real verdict is on the picture (CLEAN SWEEP / "What on earth was that"): the checkpoint png after this phase shows it
    return sc.cleared


def wait_for_control(run, near, still=40, limit=12000):
    """A through the cards and the story until Rocket stands at `near` (x, y) and has not moved for `still` frames: the game is waiting for the pad."""
    r = run.real
    stable, last = 0, None
    for _ in range(limit):
        k = {pygame.K_z} if (r.f % 24) < 3 else set()
        r.frame(k)
        p = r.pos()
        if abs(p[0] - near[0]) <= 12 and abs(p[1] - near[1]) <= 12 and p == last:
            stable += 1
            if stable >= still:
                return True
        else:
            stable = 0
        last = p
    return False


def phase_garden_free(run):
    """After the leaf challenge's cards and the garden scene: walk out of the garden by the south exit (the port bot's path search over the garden's terrain, on the real position). The walk ends
    when Rocket enters the exit zone (x 224..352, y 368..416: the game starts the town scene there), then A through the scene."""
    view = run.view("garden_free")
    if not wait_for_control(run, view.sc.REF_POS):
        run.say("never regained control in the garden; pos", run.real.pos())
        return False
    run.say("control in the garden at", run.real.pos())
    x0, x1, y0, y1 = view.sc.ZONE_TOWN
    inside = lambda: x0 <= run.real.pos()[0] < x1 and y0 <= run.real.pos()[1] < y1
    ok = drive(run.real, view, B.walk(view, (289.0, 392.0), radius=3.0, timeout=2400, until=inside), 2400, done=inside)
    run.say("walk ended at", run.real.pos(), "in the exit zone:", inside())
    mash(run.real, 300)
    return inside()


PHASES = [("boot", phase_boot), ("leaf", phase_leaf), ("garden_free", phase_garden_free)]


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    state = sys.argv[sys.argv.index("--state") + 1] if "--state" in sys.argv else None
    if state:
        a.remove(state)
    run = Run(a[0], state)
    names = [n for n, _ in PHASES]
    lo = names.index(a[1]) if len(a) > 1 else 0
    hi = names.index(a[2]) if len(a) > 2 else len(names) - 1
    for name, fn in PHASES[lo:hi + 1]:
        run.checkpoint(name + "_start")
        ok = fn(run)
        run.say("phase", name, "ok" if ok else "FAILED")
        if not ok:
            run.checkpoint(name + "_stuck")
            break
    run.checkpoint("end")


if __name__ == "__main__":
    main()
