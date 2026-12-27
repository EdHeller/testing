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
import collections
import itertools
import math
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
          pygame.K_q: "KEY_L", pygame.K_w: "KEY_R", pygame.K_s: "KEY_X", pygame.K_a: "KEY_Y"}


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
    mash(run.real, int(os.environ.get("RSPC_LEAF_MASH", "600")))                                       # the challenge's intro (Hooly's lines, the countdown): A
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


def has_control(real, probe=6):
    """Does Rocket answer the pad right now? Hold RIGHT, DOWN, LEFT, UP for `probe` frames each on the live game (no save-state loads: DeSmuME's loader leaks an SDL init and aborts after 255 of them):
    a cut scene ignores the pad, a free Rocket moves and ends up where he started (the 4 holds cancel out unless a wall is in the way)."""
    p0 = real.pos()
    moved = False
    for k in (pygame.K_RIGHT, pygame.K_DOWN, pygame.K_LEFT, pygame.K_UP):
        a = real.pos()
        for _ in range(probe):
            real.frame({k})
        b = real.pos()
        if abs(b[0] - a[0]) + abs(b[1] - a[1]) > 1.5:
            moved = True
    return moved


def story(run, label, limit=9000, every=120, settle=2):
    """A through cut scenes (3 frames of A every 24) until Rocket answers the pad for `settle` probes in a row (checked every `every` frames) -> True; False after `limit` frames."""
    r = run.real
    ok = 0
    for i in range(limit):
        r.frame({pygame.K_z} if (r.f % 24) < 3 else set())
        if i % every == every - 1:
            ok = ok + 1 if has_control(r) else 0
            if ok >= settle:
                run.say(label, "control at", r.pos(), "after", i + 1, "frames")
                return True
    run.say(label, "no control after", limit, "frames; pos", r.pos())
    return False


def walk_keys(run, keys, until, limit=900):
    """Hold `keys` until until() is true."""
    for _ in range(limit):
        if until():
            return True
        run.real.frame(set(keys))
    return until()


def phase_garden_town(run):
    """The courtyard after the garden: the four talk and leave (script 0xb03), then Rocket follows the road south; the town scene starts ~30 frames after he passes y 391."""
    if not story(run, "garden_town", 4000):
        return False
    if not walk_keys(run, {pygame.K_DOWN}, lambda: run.real.pos()[1] > 391):
        return False
    for _ in range(90):                                  # keep walking: the room change comes ~30 frames after he passes y 391
        run.real.frame({pygame.K_DOWN})
    mash(run.real, 60)
    return True


def phase_town_to_forest(run):
    """Boingburg under attack to the first forest room, A only: walk Rocket 240 frames south (that starts Big Daddy's stand against the Platypunks; the scene needs him to reach the group), then A through the
    attack, the tank, the Platypunk boss, 'thrown all the way to Forewood Forest' and the map until Rocket answers the pad in the forest (probe every 240 frames after frame 4000). ~6,700 real frames."""
    for _ in range(240):
        run.real.frame({pygame.K_DOWN})
    r = run.real
    f0 = r.f
    ok = 0
    for i in range(30000):
        r.frame({pygame.K_z} if (r.f % 24) < 3 else set())
        if i > 4000 and i % 240 == 0:
            ok = ok + 1 if has_control(r) else 0
            if ok >= 2:
                run.say("town_to_forest: control in the forest at", r.pos(), "after", r.f - f0, "real frames")
                return True
    return False


def mapsig(real):
    """(width, height) of the room's terrain map the game has loaded: changes when the room changes (None while no map is loaded)."""
    m = real.emu.memory.unsigned
    t = 0x02140CC0       # the first terrain record = the room (0x0213B01C is only the cursor of a loop over the records)
    if not (0x02000000 <= t < 0x02400000):
        return None
    h = m.read_long(t)
    if not (0x02000000 <= h < 0x02400000):
        return None
    return (m.read_short(h), m.read_short(h + 2))


def phase_forest_play(run):
    """The first forest room (Forewood): the port bot's route (policy forest_play: walk to (520, 144)) on the real position, until the real game changes room (map size changes) or the route ends;
    then A through the next cut scene until Rocket answers the pad again."""
    import playthrough as PT
    view = run.view("forest_play")
    sig0 = mapsig(run.real)
    gen = PT.POLICIES["forest_play"](view.sc)
    changed = lambda: mapsig(run.real) != sig0
    drive(run.real, view, gen, 1800, done=changed)
    run.say("forest_play: pos", run.real.pos(), "room change:", changed(), "map", sig0, "->", mapsig(run.real))
    return story_control(run, "forest_play")


def story_control(run, label, limit=9000, every=240, settle=2, skip=0):
    """A until Rocket answers the pad (probe every `every` frames after `skip`)."""
    r = run.real
    f0, ok = r.f, 0
    for i in range(limit):
        r.frame({pygame.K_z} if (r.f % 24) < 3 else set())
        if i > skip and i % every == 0:
            ok = ok + 1 if has_control(r) else 0
            if ok >= settle:
                run.say(label, "-> control at", r.pos(), "map", mapsig(r), "after", r.f - f0, "real frames")
                return True
    run.say(label, "-> no control after", limit)
    return False


def actor(real, slot):
    for k, kind, x, y in real_actors(real):
        if k == slot:
            return kind, x, y
    return None


def walk_real(run, goal, radius=3.0, timeout=900, layer=None, seg=40, until=None, avoid=()):
    """Walk to `goal` with the path search on the real game's loaded terrain (planes + layers). Re-plans every `seg` frames from scratch (no remembered detours); when Rocket did not move during a segment
    (a rail cart or a story in the way) he waits 60 frames instead of wiggling. -> True when within radius (+2)."""
    import bot as B
    sig = mapsig(run.real)
    if getattr(run, "layer_sig", None) != sig:
        run.layer, run.layer_sig = None, sig                # a new room: the layer is guessed again
    sc = RealScene(run.real, getattr(run, "layer", None))
    sc.AVOID = frozenset(avoid)
    x0, y0 = run.real.pos()
    if sc.solid(x0, y0):                                    # standing in furniture (the bed on waking up): step out first, the game lets him leave
        for key in (pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP):
            for _ in range(24):
                run.real.frame({key})
            x0, y0 = run.real.pos()
            if not sc.solid(x0, y0):
                break
        sc = RealScene(run.real, getattr(run, "layer", None))
        sc.AVOID = frozenset(avoid)
    t = 0
    while t < timeout:
        x, y = run.real.pos()
        if math.hypot(x - goal[0], y - goal[1]) <= radius or (until and until()):
            return True
        sc.sync()
        for h in B.walk(sc, goal, radius=radius, timeout=seg, layer=layer):
            run.real.frame(h)
            sc.sync()
            run.layer = sc.rocket.layer
            t += 1
        x2, y2 = run.real.pos()
        if os.environ.get("RS_DEBUG"):
            run.say("walk_real seg", (round(x), round(y)), "->", (round(x2), round(y2)), "goal", goal, "layer", sc.rocket.layer)
        if math.hypot(x2 - x, y2 - y) < 0.5 * seg / 10.0:      # blocked (a rail cart in the way): wait instead of walking round it
            for _ in range(30):
                run.real.frame(set())
            t += 30
    x, y = run.real.pos()
    return math.hypot(x - goal[0], y - goal[1]) <= radius + 2


def advance(run, goal, radius=10.0, layer=None, tries=6, timeout=2500, label="advance", until=None, seg=40, avoid=()):
    """Walk to `goal` on the real terrain; a zone that starts a story stops the walk (Rocket no longer answers the pad): A until he answers again, then walk on. -> True once within `radius`."""
    for t in range(tries):
        if walk_real(run, goal, radius=radius, timeout=timeout, layer=layer, until=until, seg=seg, avoid=avoid):
            return True
        story_control(run, "%s story %d" % (label, t), limit=16000, skip=200)
    return False


def blast_from(run, scene_name, target_x, target_y, dx=-90.0, d=2, charge=24, fly=60, layer=None):
    """Walk to (target_x + dx, target_y) with the path search on the port scene's terrain at the real position and blast in direction d (2 = right): opens a box (Swotsy's, Stony's)."""
    import bot as B
    view = run.view(scene_name)
    if mapsig(run.real) in (None, (32, 32)):
        drive(run.real, view, B.walk(view, (target_x + dx, target_y), radius=3.0, timeout=900), 900)
    else:
        walk_real(run, (target_x + dx, target_y), layer=layer)
    drive(run.real, view, B.dash_dir(d, charge=charge, fly=fly), 200)
    for _ in range(100):
        run.real.frame(set())


def carry_and_throw(run, scene_name, spot, face, limit=1500):
    """Rocket carries a rescued friend (the game's own 'throw me from here' spot): walk to `spot`, face `face` (a key) for a few frames, B (x key)."""
    import bot as B
    view = run.view(scene_name)
    drive(run.real, view, B.walk(view, spot, radius=4.0, timeout=limit), limit)
    mash(run.real, 150)                                    # the friend's message
    for _ in range(10):
        run.real.frame({face})
    for _ in range(4):
        run.real.frame({pygame.K_x})
    for _ in range(60):
        run.real.frame(set())


def phase_forest_puzzles1(run):
    """Forewood room 1 -> room 2 (all verified on the real game): blast the yellow box (Swotsy's, 90 px left of it, dash right) -> A through his thanks -> carry him west to x 178 (the game says 'you can throw me from
    here') -> face left and B -> A through the story -> walk north to the letter (690, 60) and out of the room at (694, 6) -> room 2 (a different map: 'forest_room2' in the port)."""
    import bot as B
    for attempt in range(4):                               # walking right starts a story (the box appears); A through it, then walk and blast again
        blast_from(run, "forest_play2", 608.0, 144.0)
        a = actor(run.real, 4)
        if a and abs(a[1] - run.real.pos()[0]) < 6:
            run.say("box opened on attempt", attempt)
            break
        mash(run.real, 900)
    mash(run.real, 1700)
    carry_and_throw(run, "forest_carry", (178.0, 144.0), pygame.K_LEFT)
    mash(run.real, 1300)
    sc = RealScene(run.real)
    for goal in ((690.0, 60.0), (694.0, 6.0)):
        sc.sync()
        for h in B.walk(sc, goal, radius=8.0, timeout=2500):
            run.real.frame(h)
            sc.sync()
    for _ in range(150):
        run.real.frame({pygame.K_UP})
    mash(run.real, 200)
    return True


def phase_forest_puzzles2(run):
    """Forewood room 2 (map 80x136): A through the entry story, walk on to the Wise One's trigger (300, 900), A through his scene until Rocket answers the pad, blast Stony's box (527, 873) from 65 px left, A until
    the pad answers, carry Stony north of the cart (528, 868), face down and B when the cart (slot 55) is right below: he rides the cart west ('15 slimes to go')."""
    r = run.real
    story_control(run, "room2 entry", limit=3000, skip=200)
    walk_real(run, (300.0, 900.0), radius=8.0)
    story_control(run, "wise", limit=6000, skip=200)
    for attempt in range(4):                               # walking towards the box starts a story first (as in room 1); then the blast opens it
        blast_from(run, "forest_room2b", 527.0, 873.0, dx=-65.0)
        story_control(run, "stony box", limit=6000, skip=200)
        a = actor(r, 4)
        if a and a[0] == 0x1c and abs(a[1] - r.pos()[0]) < 6 or not a:
            break
    a = actor(r, 4)
    run.say("after the box: slot 4", a, "pos", r.pos())
    walk_real(run, (528.0, 868.0), radius=3.0)
    for _ in range(900):                                   # the cart runs on its rails: throw when it is right below (slot 55, kind 0x20: x within 12 px of 528)
        c = actor(r, 55)
        if c and abs(c[1] - 528.0) < 12.0 and c[0] == 0x20:
            break
        r.frame(set())
    for _ in range(3):
        r.frame({pygame.K_DOWN})
    for _ in range(4):
        r.frame({pygame.K_x})
    for _ in range(300):
        r.frame(set())
    story_control(run, "cart", limit=6000, skip=200)
    return True


def cross_corridor(run, goal_x, y_lo=96.0, y_hi=114.0, speed=1.5, limit=3000):
    """Rail carts (actor kind 0x20) run west along a one-lane corridor and push Rocket back. Wait where he is and walk east only when every cart on the corridor east of him would not meet him before he
    reaches goal_x (he walks 1.5 px/frame, a cart 1 px/frame the other way: safe when c.x >= x + (goal_x - x) * (speed + 1) / speed)."""
    r = run.real
    for t in range(limit):
        x, y = r.pos()
        if x >= goal_x - 1.0:
            return True
        safe = True
        for k, kind, cx, cy in real_actors(r):
            if kind == 0x20 and y_lo <= cy <= y_hi and cx > x - 20.0 and cx < goal_x + 400.0:
                if cx < x + (goal_x - x) * (speed + 1.0) / speed + 12.0 and cx >= x - 20.0 and cx <= goal_x + 8.0:
                    safe = False
        r.frame({pygame.K_RIGHT} if safe else set())
    return False


def phase_forest_puzzles3(run):
    """Forewood room 3 (map 136x86, a fenced mound; story flags read from the real RAM): into the room (the cart's end), then while flag 0x126 (the 'look' story at x 176..208, y 384..544) is clear walk to
    (190, 460); while 0x125 (the gate story, x 592..608, y < 256) is clear walk to (600, 100); then up the ramp to the raised floor (layer 1) to (182, 432), dash right into the prisoner box (240, 432):
    Mother Glooperior climbs out and the rail cart carries them off."""
    r = run.real
    import bot as B
    story_control(run, "cart", limit=4000, skip=0, every=240)
    for _ in range(6):                                     # room 2's east exit (x 624..640, y 780..840): the goal has to lie inside the room
        if _room_id(r) != 65:
            break
        _goto(run, 600.0, 805.0, radius=6.0)
        _hold(r, {pygame.K_RIGHT}, 200, lambda: _room_id(r) != 65)
    run.say("room3: arrived in room", _room_id(r), r.pos())
    story_control(run, "into room 3", limit=4000, skip=200, every=240)
    for att in range(5):                                   # the look story (flag 0x126)
        if r.flag(0x126):
            break
        advance(run, (190.0, 460.0), radius=10.0, timeout=2000, label="room3 look", until=lambda: r.flag(0x126))
        story_control(run, "room3 settle", limit=8000, skip=0, every=240)
    run.say("room3: flag 126", "set" if r.flag(0x126) else "CLEAR", "pos", r.pos())
    for att in range(11):                                   # the gate story (flag 0x125): from the look spot (190, 500) the path runs up the mound and east along the open rows (not via the rail cart lane)
        if r.flag(0x125):
            break
        if att < 9:                                        # below the rail (y 104, the carts push him back): along y 142 into the zone (x 592..608, y < 256); no A here, it keeps him on the rail
            _hold(r, {pygame.K_DOWN}, 400, lambda: r.pos()[1] >= 138 or r.pos()[0] > 588)
            for p in ((240.0, 250.0), (240.0, 142.0), (420.0, 140.0), (588.0, 140.0)):
                if r.pos()[0] < p[0] + 8 and not r.flag(0x125) and (p[1] < 200 or r.pos()[1] > 260):
                    _goto(run, *p, radius=5.0)
            _hold(r, {pygame.K_RIGHT}, 60, lambda: r.flag(0x125))
            if not r.flag(0x125):
                run.say("room3: gate not reached", r.pos(), "state", _actor_pos(r, 0)[2])
                continue
        else:
            advance(run, (594.0, 102.0), radius=4.0, timeout=2400, label="room3 gate", until=lambda: r.flag(0x125))
        for _ in range(60):                                # the path ends at x ~589, just short of the zone (x >= 592): step in before a rail cart pushes him back west along the lane
            if r.flag(0x125):
                break
            r.frame({pygame.K_RIGHT})
        story_control(run, "room3 gate", limit=8000, skip=0, every=240)
    run.say("room3: flag 125", "set" if r.flag(0x125) else "CLEAR", "pos", r.pos())
    if not r.flag(0x125):
        return False
    for att in range(4):
        if advance(run, (224.0, 430.0), radius=4.0, layer=1, timeout=4000, label="room3 raised floor", seg=4000):
            break
    run.say("room3: raised floor reached at", r.pos())
    view = run.view("forest_room3c")
    for att in range(4):                                   # face the box (RIGHT), blast; the rail ride starts when it opens (Rocket is carried far from (182, 432))
        for _ in range(3):
            r.frame({pygame.K_RIGHT})
        drive(r, view, B.dash_dir(2, charge=24, fly=60), 200)
        for _ in range(120):
            r.frame(set())
        if math.hypot(r.pos()[0] - 224.0, r.pos()[1] - 430.0) > 20.0:
            run.say("room3: the box opened, Rocket at", r.pos())
            break
        advance(run, (224.0, 430.0), radius=4.0, layer=1, timeout=4000, label="room3 raised floor", seg=4000)
    for i in range(4):
        story_control(run, "mother %d" % i, limit=4000, skip=200, every=240)
        run.say("after blast: pos", r.pos(), "map", mapsig(r))
    return True


def phase_day2(run):
    """Day 2 (port: day2_house, day2_town, day2_balls, day2_town2, day2_trip): the morning card, down the stairs and out of the door (exit tile x 112..136, y 432..440), out in the town walk east past x 296 (the iron
    ball scene, ~7,600 frames of story), then east to (820, 436) (the trip to the forest)."""
    r = run.real
    story_control(run, "day2 morning", limit=4000, skip=0, every=240)
    for _ in range(500):                                   # he wakes in the bed at (207, 104): straight down the stair column (x 207..215, y 112..290) to the ground floor (y > 360)
        if r.pos()[1] > 360.0:
            break
        r.frame({pygame.K_DOWN})
    run.layer, run.layer_sig = 0, mapsig(r)
    sig0 = mapsig(r)
    mapsig_town = None
    for goal, rad, lay in (((124.0, 436.0), 4.0, None), ((320.0, 275.0), 8.0, None)):
        ok = advance(run, goal, radius=rad, layer=lay, timeout=3000, label="day2 %s" % (goal,), seg=3000)
        if goal[1] == 436.0:                               # onto the door tile (exit y 432..440) and out: the room changes
            for _ in range(120):
                if mapsig(r) != sig0:
                    break
                r.frame({pygame.K_DOWN})
        run.say("day2 goal", goal, "reached" if ok else "NOT reached", "at", r.pos(), "map", mapsig(r))
        story_control(run, "day2 settle", limit=12000, skip=200, every=240)
    run.checkpoint("day2_town")
    mapsig_town = mapsig(r)
    return phase_day2_trip(run)


def phase_day2_trip(run):
    """East out of the town (x >= 792, the bridge), the island map with Swotsy's hint, the cursor onto the Forewood icon and A."""
    r = run.real
    mapsig_town = mapsig(r)
    ok = walk_real(run, (820.0, 436.0), radius=10.0, timeout=3500, seg=100, until=lambda: mapsig(r) != mapsig_town or _actor_pos(r, 0)[2] == 31)
    for _ in range(200):                                    # the exit tile (x >= 792): the island map; the cursor (free, ~2 px a frame) starts on the house
        if mapsig(r) != mapsig_town or _actor_pos(r, 0)[2] == 31:
            break
        r.frame({pygame.K_RIGHT})
    run.say("day2: island map at", r.pos(), "map", mapsig(r))
    for _ in range(120):
        r.frame(())
    for _ in range(150):                                    # LEFT to the stop (the cursor started wherever the walk's RIGHT held left it), then RIGHT onto the Forewood icon (120,136)
        r.frame({pygame.K_LEFT})
    for _ in range(55):
        r.frame({pygame.K_RIGHT})
    for _ in range(10):
        r.frame(())
    run.checkpoint("day2_map")
    for _ in range(4):
        r.frame({pygame.K_z})
    story_control(run, "day2 trip", limit=3000, skip=200, every=240)
    run.say("day2 trip: pos", r.pos(), "map", mapsig(r))
    run.checkpoint("forest_trip2")
    return True


def phase_trip2(run):
    """The second forest trip: rooms 1-3 are open already (port policies walk_to(700,8), (650,800), (948,0)); the real game's first room-1 box scene etc. do not repeat."""
    r = run.real
    for name, goal, rad, push, want in (("room1", (699.5, 20.0), 6.0, pygame.K_UP, (144, 32)), ("room2", (600.0, 805.0), 8.0, pygame.K_RIGHT, (80, 136)), ("room3", (948.0, 8.0), 8.0, pygame.K_UP, (136, 86))):
        for _ in range(150):                                # no pad probes here: on arrival he stands on the exit back (a DOWN probe walks out again)
            r.frame(())
        sig = mapsig(r)
        if want is not None and sig != want:
            continue
        run.layer, run.layer_sig = None, None
        for k in range(5):
            ok = False
            for _ in range(80):                             # short walks: a single long walk_real got stuck behind a cut scene it could not see
                if walk_real(run, goal, radius=rad, timeout=100, seg=100, avoid=(0x33, 0x34) if name == "room3" else ()):
                    ok = True
                    break
                if mapsig(r) != sig:
                    break
                if not has_control(r):
                    story_control(run, "trip2 %s story" % name, limit=16000, skip=200)
            run.say("trip2", name, "try", k, "ok" if ok else "no", r.pos(), mapsig(r), "frame", r.f)
            if mapsig(r) != sig:
                break
            for _ in range(90):
                if mapsig(r) != sig:
                    break
                r.frame({push})
            if mapsig(r) != sig:
                break
        run.checkpoint("trip2_" + name)
    return True


CHAIN = [  # (port scene, kind) after forest_play: "play" = the port bot's policy on the real position, "story" = A until the pad answers
    ("forest_room2", "play", 900), ("forest_wise", "story", 0), ("forest_room2b", "play", 700),
]


def phase_room4(run):
    """Forewood room 4 (map 64x48, verified on the real game): after the entry story (control ~1,260 frames after the door, Rocket at (248,341.5)) wake the rockbomb (actor slot 8, kind 24, at (64,112)) with a dash
    left from (150,112) - it ends in his arms; carry it to (176,304), face right, X: it rolls to the boulder face (x ~263), goes off ~75 frames later and 96 terrain cells open; walk to the prisoner box (352,268); the rescue story."""
    import bot as B
    r = run.real
    story_control(run, "room4 entry", limit=6000, skip=0, every=240)
    run.layer, run.layer_sig = None, None
    view = run.view("forest_room4")
    for attempt in range(4):
        walk_real(run, (150.0, 112.0), radius=4.0, timeout=1500, seg=100)
        drive(r, view, B.dash_dir(6, charge=24, fly=60), 200)
        for _ in range(100):
            r.frame(())
        a = actor(r, 8)
        if a and abs(a[1] - r.pos()[0]) < 6 and abs(a[2] - r.pos()[1]) < 6 and r.pos()[0] > 60:
            run.say("room4: bomb in the arms on attempt", attempt)
            break
    for attempt in range(4):
        walk_real(run, (176.0, 304.0), radius=3.0, timeout=1500, seg=100)
        for _ in range(10):
            r.frame({pygame.K_RIGHT})
        for _ in range(4):
            r.frame({pygame.K_x})
        for _ in range(120):
            r.frame(())
        sc = RealScene(r)
        open_ = sum(1 for k in range(sc.W * sc.H) if sc.plane[k] & 8)
        run.say("room4: throw", attempt, "solid cells", open_)
        if open_ < 1450:
            break
    run.checkpoint("room4_open")
    walk_real(run, (280.0, 268.0), radius=3.0, timeout=1500, seg=100)      # the prisoner box is opened like Swotsy's: a dash into it (walking into it does nothing)
    drive(r, view, B.dash_dir(2, charge=24, fly=60), 200)
    story_control(run, "room4 rescue", limit=9000, skip=200, every=240)
    run.say("room4 done", r.pos(), mapsig(r))
    run.checkpoint("room4_after")
    return True


def phase_back(run):
    """The way home after the rescue (port: forest_room4_after walk_to(244,372), back3 (2,470), back2 (220,1075), back1 (100,140), forest_return -> day 3 house): each room's exit, by map size."""
    r = run.real
    rooms = {(64, 48): ((244.0, 372.0), 5.0, pygame.K_DOWN, "room4"), (136, 86): ((6.0, 466.0), 8.0, pygame.K_LEFT, "room3"),
             (80, 136): ((220.0, 1072.0), 8.0, pygame.K_DOWN, "room2"), (144, 32): ((100.0, 140.0), 6.0, pygame.K_LEFT, "room1")}
    for step in range(12):
        sig = mapsig(r)
        story_control(run, "back %d" % step, limit=9000, skip=0, every=240)
        sig = mapsig(r)
        if sig not in rooms:
            run.say("back: left the forest at", r.pos(), sig, "frame", r.f)
            break
        goal, rad, push, name = rooms[sig]
        run.layer, run.layer_sig = None, None
        for k in range(5):
            for _ in range(60):                             # short walks (a long single walk_real wandered onto the rail lane on the way back)
                if walk_real(run, goal, radius=rad, timeout=100, seg=100, avoid=(0x33, 0x34) if name == "room3" else ()) or mapsig(r) != sig:
                    break
                if not has_control(r):
                    story_control(run, "back %s story" % name, limit=16000, skip=200)
            if mapsig(r) != sig:
                break
            for _ in range(90):
                if mapsig(r) != sig:
                    break
                r.frame({push})
            if mapsig(r) != sig:
                break
        for _ in range(40 if mapsig(r) != sig else 0):      # on into the new room: the next control probe would walk him back out of the door
            r.frame({push})
        run.say("back", name, "->", mapsig(r), r.pos(), "frame", r.f)
        run.checkpoint("back_" + name)
    story_control(run, "back home", limit=9000, skip=0, every=240)
    run.say("back: end", r.pos(), mapsig(r))
    return True


def phase_day3(run):
    """Day 3 (port: day3_house, day3_town walk_to(820,436)): he is on the ground floor already; out of the door (exit tile x 112..136, y 432..440), then east through the town toward the bridge."""
    r = run.real
    story_control(run, "day3 start", limit=4000, skip=0, every=240)
    sig0 = mapsig(r)
    if r.pos()[1] < 260.0:                                  # upstairs (the stair column x 207..215 leads down to the ground floor)
        run.layer, run.layer_sig = 1, sig0
        walk_real(run, (211.0, 150.0), radius=4.0, timeout=3000, seg=100)
        for _ in range(500):
            if r.pos()[1] > 360.0:
                break
            r.frame({pygame.K_DOWN})
    run.layer, run.layer_sig = 0, sig0
    walk_real(run, (124.0, 436.0), radius=4.0, timeout=3000, seg=100)
    for _ in range(120):
        if mapsig(r) != sig0:
            break
        r.frame({pygame.K_DOWN})
    run.say("day3: out of the house", r.pos(), mapsig(r), "frame", r.f)
    story_control(run, "day3 town", limit=6000, skip=0, every=240)
    run.checkpoint("day3_town")
    town = mapsig(r)
    for step in range(10):
        ok = walk_real(run, (820.0, 436.0), radius=10.0, timeout=3000, seg=100, until=lambda: mapsig(r) != town or _actor_pos(r, 0)[2] == 31)
        run.say("day3 walk", step, "ok" if ok else "no", r.pos(), mapsig(r), "frame", r.f)
        if mapsig(r) != town or ok or _actor_pos(r, 0)[2] == 31:          # 31 = on the island map (the room record still says town)
            break
        story_control(run, "day3 story %d" % step, limit=16000, skip=200, every=240)
    run.checkpoint("day3_east")
    return True


def island_map_to_forest(run, label):
    """On the island map: cursor LEFT to the stop, RIGHT onto the Forewood icon, A; story_control until the forest answers the pad."""
    r = run.real
    for _ in range(120):
        r.frame(())
    for _ in range(150):
        r.frame({pygame.K_LEFT})
    for _ in range(55):
        r.frame({pygame.K_RIGHT})
    for _ in range(10):
        r.frame(())
    for _ in range(4):
        r.frame({pygame.K_z})
    story_control(run, label, limit=3000, skip=200, every=240)
    run.say(label, "pos", r.pos(), "map", mapsig(r), "frame", r.f)
    run.checkpoint(label.replace(" ", "_"))


def phase_trip3(run):
    """Third forest trip (day 3, 13 slimes to go): the island map, then the forest; walk on to the rooms' exits as on trip 2 and log what is new."""
    r = run.real
    island_map_to_forest(run, "trip3 map")
    for _ in range(4):                                      # rooms 1..3 to the top-right exit
        if mapsig(r) == (64, 48):
            break
        phase_trip2(run)
    for _ in range(150):
        r.frame(())
    run.say("trip3 room4", r.pos(), mapsig(r), "frame", r.f)
    run.checkpoint("trip3_room4")
    sig = mapsig(r)
    run.layer, run.layer_sig = None, None
    for k in range(6):                                      # room 4's east edge (plane-1 cells at x >= 496, y 256..350)
        for _ in range(40):
            if walk_real(run, (490.0, 300.0), radius=6.0, timeout=100, seg=100) or mapsig(r) != sig:
                break
            if not has_control(r):
                story_control(run, "trip3 r4 story", limit=16000, skip=200)
        for _ in range(90):
            if mapsig(r) != sig:
                break
            r.frame({pygame.K_RIGHT})
        if mapsig(r) != sig:
            break
    run.say("trip3 room4 exit ->", mapsig(r), r.pos(), "frame", r.f)
    story_control(run, "trip3 room5", limit=9000, skip=0, every=240)
    run.say("trip3 room5", r.pos(), mapsig(r), "frame", r.f)
    run.checkpoint("trip3_room5")
    return True


def phase_forest_chain(run, first=0, last=99):
    """The forest rooms 2.. : for each port scene of CHAIN run its policy on the real game until the room changes (map signature) or the policy ends, then A through whatever follows until the pad answers.
    Logs the real frames per scene and the position at the end of each."""
    import playthrough as PT
    r = run.real
    for name, kind, lim in CHAIN[first:last]:
        t0 = r.f
        view = run.view(name)
        sig0 = mapsig(r)
        pol = PT.POLICIES.get(name)
        if kind == "play" and pol:
            gen = pol(view.sc)
            drive(r, view, gen, lim)
            run.say(name, "policy ended at", r.pos(), "map", sig0, "->", mapsig(r), "after", r.f - t0, "frames")
        ok = story_control(run, name, limit=9000, skip=200)
        run.say("scene", name, "total real frames", r.f - t0, "ok" if ok else "NO CONTROL")
        run.checkpoint("chain_" + name)
        if not ok:
            return False
    return True


class _Obj:
    pass


class RealScene:
    """A scene-like object for the port bot's path search built from the real game's loaded terrain planes (RAM), so the planner works in any room, ported or not: x, y = Rocket, solid() = the game's
    own box test (actor_move.BOX) against plane 0 with the terrain-layer rule (bit 3 blocks, a height level h < 3 above Rocket's layer blocks), col.layer_code() = plane 1 (the code 0x23 / 0x24 / 0x36 / 0x37 cells
    switch the layer; Rocket's layer is tracked from them as the game does), size = the room in pixels."""
    done = False

    def __init__(self, real, layer=None):
        self.real = real
        self.start_layer = layer
        self.load()

    def load(self):
        from rspc.engine import actor_move
        m = self.real.emu.memory.unsigned
        t = 0x02140CC0       # the first terrain record = the room (0x0213B01C is only the cursor of a loop over the records)
        h = m.read_long(t)
        self.W, self.H = m.read_short(h), m.read_short(h + 2)
        n = self.W * self.H
        p8, p16 = m.read_long(t + 8), m.read_long(t + 16)
        self.plane = bytes(m[p8:p8 + n])
        self.plane1 = bytes(m[p16:p16 + n])
        self.upper = None                                  # map record +0xc / +0x14: the planes for actors on layer 1 (room 178: the whole wooden walkway above the maze). Only used from room
        q8, q16 = m.read_long(t + 12), m.read_long(t + 20)      # 167 on: the routes of the earlier rooms were found with the ground planes alone
        if q8 != p8 and m.read_byte(0x02143b20 + 0x3e) >= 167:
            self.upper = (bytes(m[q8:q8 + n]), bytes(m[q16:q16 + n]))
        self.size = (self.W * 8, self.H * 8)
        self.box = actor_move.BOX
        self.rocket = _Obj()
        self.rocket.z = 0
        self.rocket.layer = 0
        self.col = self
        x, y = self.real.pos()
        self.rocket.x, self.rocket.y = x, y
        for lay in (0, 1, 2):                              # the layer he stands on is not read from RAM: the lowest one where his box is free (upstairs in a house = 1)
            self.rocket.layer = lay
            if not self.solid(x, y):
                break
        if self.upper:
            self.rocket.layer = m.read_byte(0x02143b20 + 0x23)
        elif self.start_layer is not None:
            self.rocket.layer = self.start_layer
        else:
            for lay in (0, 1, 2):
                self.rocket.layer = lay
                if not self.solid(x, y):
                    break
        inset = 0.0
        while inset < 6.0 and self.solid(x, y):             # a start inside a wall (the game only tests the leading edges): plan with a slightly smaller box
            inset += 1.0
            l, r_, t, b = actor_move.BOX
            self.box = (l + inset, r_ - inset, t + inset, b - inset)
        self.sync()

    def layer_code(self, x, y):
        cx, cy = int(x) >> 3, int(y) >> 3
        if cx < 0 or cy < 0 or cx >= self.W or cy >= self.H:
            return 0
        return self.plane1[cy * self.W + cx]

    def layer_code_on(self, x, y, layer):
        cx, cy = int(x) >> 3, int(y) >> 3
        if self.upper and layer == 1 and 0 <= cx < self.W and 0 <= cy < self.H:
            return self.upper[1][cy * self.W + cx]
        return self.layer_code(x, y)

    def sync(self):
        from rspc.engine import terrain
        x, y = self.real.pos()
        self.rocket.x, self.rocket.y = x, y
        if self.upper:
            self.rocket.layer = self.real.emu.memory.unsigned.read_byte(0x02143b20 + 0x23)
            return
        v = terrain.effect(self.layer_code(x, y)).get("layer")
        if v is not None:
            self.rocket.layer = v

    def _cell(self, px, py, layer):
        cx, cy = int(px) >> 3, int(py) >> 3
        if cx < 0 or cy < 0 or cx >= self.W or cy >= self.H:
            return True
        v = (self.upper[0] if self.upper and layer == 1 else self.plane)[cy * self.W + cx]
        if v & 8:
            return True
        h = v & 7
        return h < 3 and h > layer

    AVOID = frozenset()                                 # plane-1 codes a planned route keeps off (the rail lane: carts push Rocket back along it)

    def solid(self, x, y):
        l, r, t, b = self.box
        lay = self.rocket.layer
        if self.AVOID and 0 <= x < self.W * 8 and 0 <= y < self.H * 8 and self.plane1[int(y) // 8 * self.W + int(x) // 8] in self.AVOID:
            return True
        return any(self._cell(x + a, y + c, lay) for a in (l, r) for c in (t, b))


def phase_forest_nav(run, goal_x=None, limit=6000):
    """Walk east through the forest with the path search on the real terrain plane, A-mashing in between (cut scenes, signs). Logs each time the room (map size) changes."""
    import bot as B
    r = run.real
    sc = RealScene(r)
    goal = (goal_x or sc.size[0] - 24, 144.0)
    sig = mapsig(r)
    t = 0
    while t < limit:
        sc.sync()
        gen = B.walk(sc, goal, radius=8.0, timeout=300)
        for held in gen:
            r.frame(held)
            t += 1
            sc.sync()
        mash(r, 30)
        t += 30
        if mapsig(r) != sig:
            run.say("room change", sig, "->", mapsig(r), "at", r.pos())
            sig = mapsig(r)
            sc.load()
            goal = (goal_x or sc.size[0] - 24, 144.0)
        if t % 600 < 330:
            run.say("nav pos", r.pos(), "goal", goal)
    return True


def real_actors(real):
    """The game's actor table: records of 0x11c bytes from Rocket's (0x02143b20), slot k at +k*0x11c: x, y in 24.8 at +0 / +4, kind at +0x18 (16 bit; Rocket 0x28). -> [(slot, kind, x, y)] for slots that hold a
    position inside a room. Used to see where the real game's boxes, Swotsy, Stony, enemies and carried things are (the port bot's policies need these, they read the port's own actors)."""
    m, u = real.emu.memory.signed, real.emu.memory.unsigned
    out = []
    for k in range(0, 64):
        a = 0x2143B20 + k * 0x11C
        x, y = m.read_long(a) / 256.0, m.read_long(a + 4) / 256.0
        if 0 < x < 2000 and 0 < y < 2000:
            out.append((k, u.read_short(a + 0x18), x, y))
    return out


def phase_explore(run, count=6):
    """Find where the real game gives control back after the garden (log + checkpoint each time); the next phases are written from this list."""
    for n in range(count):
        if not story(run, "explore%d" % n, 9000):
            return False
        run.checkpoint("control%d" % n)
        walk_keys(run, {pygame.K_DOWN}, lambda: False, 30)
        mash(run.real, 30)
    return True


def _small(img):
    import numpy as np
    from PIL import Image
    return np.asarray(img.convert("L").resize((16, 24), Image.BILINEAR), dtype="float32")


def wait_for_picture(run, ref_png, thresh=22.0, limit=6000, every=20):
    """A through the scene until the real game's two screens look like `ref_png` (a 256x384 picture of the target scene, kept outside the project; 4x4 grey distance below `thresh`)
    -> frames it took, or None."""
    import numpy as np
    from PIL import Image
    ref = _small(Image.open(ref_png))
    r = run.real
    f0 = r.f
    for i in range(limit):
        r.frame({pygame.K_z} if (r.f % 24) < 3 else set())
        if i % every == 0:
            fn = os.path.join(run.out, "_probe.png")
            r.shot(fn)
            if float(np.abs(_small(Image.open(fn)) - ref).mean()) < thresh:
                return r.f - f0
    return None


STORY_CHAIN = ["town_attack", "town_tank", "town_attack2", "town_script2", "chapter_card", "world_map", "forest_intro", "forest_play"]


def phase_story_chain(run):
    """Cut scenes from the garden exit to the first forest room: for each scene of the port's chain, A until the real picture matches the port's first picture of that scene (REF_DIR = the port's BOT_CAPTURE
    pictures, kept outside the project, names NNNNNN_scene_NNNNN.png). Logs how many real frames each scene took: the timing table against the port's (the port bot's own counts are in playthrough output)."""
    import glob, re
    ref_dir = os.environ["REF_DIR"]
    first = {}
    for fn in sorted(glob.glob(os.path.join(ref_dir, "*.png"))):
        m = re.match(r"(\d+)_(.+)_(\d+)\.png", os.path.basename(fn))
        first.setdefault(m.group(2), fn)
    table = {}
    for name in STORY_CHAIN:
        if name not in first:
            run.say("no reference picture for", name)
            continue
        n = wait_for_picture(run, first[name])
        run.say("scene", name, "reached after", n, "real frames")
        table[name] = n
        if n is None:
            return False
        run.checkpoint("scene_" + name)
    return True


def phase_trip3_end(run):
    """End of the third forest trip. There is no way to finish room 4 / the rope on this day (the rope is lowered only after the boss, flag 258), so the trip ends the way a player's recording
    did (FinishingStage.dsm): the day timer runs out in the forest (flag 207 'Awake from bed'), the results screen and the walk home follow; A through them until Rocket is in the house (map 32x56)
    with control. Works from any forest room; the 20,000 frame limit is the day length."""
    r = run.real
    f0 = r.f
    for i in range(30000):
        r.frame({pygame.K_z} if (r.f % 24) < 3 else set())
        if i > 600 and i % 120 == 0 and mapsig(r) == (32, 56) and has_control(r):
            run.say("trip3 end: home after", r.f - f0, "frames, flag 207 seen", r.flag(207))
            return True
    run.say("trip3 end: still not home", mapsig(r), r.pos())
    return False


def phase_day4(run):
    """Day 4 (after the chase): the house door leads into the castle hall (map 46x58, room 49: the town is wrecked); its south exit (x 152..208, y 456) -> the castle yard (map 84x52, door at its top) -> holding DOWN
    runs through the yard to its south gate -> the town proper (map 120x76, room 0, arrival (352,16)); then the same east bridge walk as on day 2 (x >= 792, y 436) -> the island map -> Forewood icon -> forest."""
    r = run.real
    story_control(run, "day4 start", limit=4000, skip=0, every=240)
    sig0 = mapsig(r)
    if r.pos()[1] < 260.0:
        run.layer, run.layer_sig = 1, sig0
        walk_real(run, (211.0, 150.0), radius=4.0, timeout=3000, seg=100)
        for _ in range(500):
            if r.pos()[1] > 360.0:
                break
            r.frame({pygame.K_DOWN})
    run.layer, run.layer_sig = 0, sig0
    walk_real(run, (124.0, 436.0), radius=4.0, timeout=3000, seg=100)
    for _ in range(120):
        if mapsig(r) != sig0:
            break
        r.frame({pygame.K_DOWN})
    story_control(run, "day4 hall", limit=6000, skip=0, every=240)
    hall = mapsig(r)
    run.layer, run.layer_sig = 0, hall
    walk_real(run, (184.0, 440.0), radius=6.0, timeout=3000, seg=100)
    for _ in range(600):
        r.frame({pygame.K_DOWN})
        if mapsig(r) == (120, 76) and r.pos()[1] > 20:
            break
    run.say("day4: town", mapsig(r), r.pos(), "frame", r.f)
    story_control(run, "day4 town", limit=3000, skip=0, every=120)
    run.checkpoint("day4_town")
    return mapsig(r) == (120, 76)


def phase_day4_trip(run):
    """East bridge -> island map -> Forewood (as day 2's phase_day2_trip)."""
    return phase_day2_trip(run)


def island_map_to_icon(run, label, icon):
    """On the island map (day 4 on): the cursor starts at (118,184), moves ~2 px a frame; icons (UI table at [[0x022143fc]+4] + 0x4c * (3 + n), position = s16 pair at [+0x18], shown once flag 625 + n - 2 is set):
    3 house (40,128), 4 Forewood (120,136), 5 Tootinschleiman's Tomb (192,152, flag 625 'Stage 2 Appears'), 6 (120,48, flag 626 'Stage 3 Appears', not set yet), 7 (88,168), 8 (152,80), 9 (208,56), 10 (56,32), 11 (230,128).
    A selects when the cursor is within 16 px (strictly) of an enabled icon; the loop steers on the live cursor (24.8 at [[0x022143fc]+4... = 0x0222c560 + 0x24 / 0x28))."""
    r = run.real
    u = r.emu.memory.unsigned

    def w(a):
        return sum(u.read_byte(a + i) << (8 * i) for i in range(4))

    def sgn(v):
        return v - 65536 if v & 0x8000 else v
    ui = w(w(0x22143fc) + 4)
    base = w(w(0x22143fc) + 4)
    tab = w(0x20f4730 + 8 + 0x15c)
    sb = base + (3 + icon) * 0x4c
    p = w(sb + 0x18)
    gx, gy = sgn(u.read_byte(p) | u.read_byte(p + 1) << 8), sgn(u.read_byte(p + 2) | u.read_byte(p + 3) << 8)
    for _ in range(150):
        r.frame(())
    for _ in range(400):
        cx, cy = w(ui + 0x24) / 256.0, w(ui + 0x28) / 256.0
        keys = set()
        if cx < gx - 5:
            keys.add(pygame.K_RIGHT)
        elif cx > gx + 5:
            keys.add(pygame.K_LEFT)
        if cy < gy - 5:
            keys.add(pygame.K_DOWN)
        elif cy > gy + 5:
            keys.add(pygame.K_UP)
        if not keys:
            break
        r.frame(keys)
    for _ in range(10):
        r.frame(())
    for _ in range(4):
        r.frame({pygame.K_z})
    story_control(run, label, limit=3000, skip=200, every=240)
    run.say(label, "icon", icon, "pos", r.pos(), "map", mapsig(r), "frame", r.f)
    run.checkpoint(label.replace(" ", "_"))


def phase_trip4(run):
    """Fourth trip: the island map -> icon 2 (Tootinschleiman's Tomb, stage 2; the first stop the cloud sends him to)."""
    island_map_to_icon(run, "trip4 tomb", 2)
    return True


def _room_id(r):
    u = r.emu.memory.unsigned
    p = 0x02140CC0                                         # the room's own record (0x0213B01C is a loop cursor)
    v = u.read_byte(p + 0x2c) | u.read_byte(p + 0x2d) << 8
    return v - 0x10000 if v & 0x8000 else v


def _hold(r, keys, limit, cond):
    for _ in range(limit):
        if cond():
            return True
        r.frame(set(keys))
    return cond()


def _hover(r, key, first=8, second=8, after=40):
    """The hover glide (user: 'Drop down the well', found by trying): A hops, a second A in the air with a direction held floats over walls (ring of the well, rope shaft)."""
    for _ in range(6):
        r.frame({pygame.K_z})
    for _ in range(first):
        r.frame({key})
    for _ in range(second):
        r.frame({key, pygame.K_z})
    for _ in range(after):
        r.frame({key})


def _bomb_throw(run, bomb_slot, catch_from, dash_dir, stand, face, via=()):
    """Wake and catch a rockbomb (dash from catch_from, 86 px away), carry it with plain key holds (walk_real drops it), throw it (B) from `stand` facing `face`; True when the wall cells changed."""
    r = run.real
    view = run.view("forest_room4")
    p0 = bytes(RealScene(r).plane)
    for t in range(6):                                                  # a missed bomb goes off and comes back at its place: again, a little higher or lower
        for wp in tuple(via) + ((catch_from[0], catch_from[1] + (0, 0, -4, 4, -8, 8)[t]),):
            for _ in range(25):
                if walk_real(run, wp, radius=4.0 if t == 0 else 2.0, timeout=100, seg=100):
                    break
        if _room_id(r) != 71 or _actor_pos(r, 0)[2] in (30, 117):      # no hearts left: the phase starts over
            run.say("bomb", bomb_slot, "Rocket is down or gone, room", _room_id(r))
            return False
        drive(r, view, B.dash_dir(dash_dir, charge=24, fly=60), 150)
        _under(run, bomb_slot)
        for _ in range(60):
            r.frame(())
        u = r.emu.memory.unsigned
        carried = u.read_byte(0x2143b20 + bomb_slot * 0x11c + 0xb6) == 138
        run.say("bomb", bomb_slot, "carried", carried, "try", t + 1, _actor_pos(r, bomb_slot), "Rocket", _actor_pos(r, 0))
        if carried:
            break
        for _ in range(400):
            r.frame(())
    if not carried:
        return False
    # path used in room 71: east along the north chamber, then south to the wall row, then east/west to the throwing spot
    _hold(r, {pygame.K_RIGHT}, 300, lambda: r.pos()[0] >= 800)
    _hold(r, {pygame.K_DOWN}, 400, lambda: r.pos()[1] >= 361)
    if stand[0] > r.pos()[0]:
        _hold(r, {pygame.K_RIGHT}, 900, lambda: r.pos()[0] >= stand[0])
    else:
        _hold(r, {pygame.K_LEFT}, 300, lambda: r.pos()[0] <= stand[0])
    for _ in range(14):
        r.frame({face})
    for _ in range(6):
        r.frame({pygame.K_x})
    for _ in range(140):
        r.frame(())
    p1 = bytes(RealScene(r).plane)
    n = sum(1 for a, b in zip(p0, p1) if a != b)
    run.say("bomb", bomb_slot, "wall cells changed", n)
    return n >= 90


def phase_well_boss(run, to=74):
    """Room 5 -> well -> cave (room 71) -> second leaf room (72) -> skull gate (73) -> Bough Beater's arena (74). Found with the user's hints (elasto blast the pile, drop down the well, two rock bombs,
    bomb each wall): 1 dash left at the pile from (262,70) (flag 266); 2 stand east of the well at (238,96), hover left over the ring (A, A + LEFT) -> room 71; 3 bomb 31 (576,184) caught with a dash
    from (490,184), carried east / south, thrown right from (762,361) at the rubble x 848..904, bomb 34 (704,184) from (618,184), thrown from (1151,361) at the rubble x 1200..1256; 4 walk to the
    rope (1372,290) and hover up (A, A + UP, repeated) -> room 72; 5 walk to the exit (204,40) and up -> room 73, up -> room 74 (the boss arena, story control returns after the intro).
    Needs the day on which the upper area exists (user: not on day 4)."""
    r = run.real
    view = run.view("forest_room4")
    run.layer, run.layer_sig = None, None
    for _ in range(30):
        r.frame(())
    if _room_id(r) != 70:
        run.say("well_boss: not in room 5", _room_id(r))
        return False
    for _ in range(25):
        if walk_real(run, (262.0, 70.0), radius=5.0, timeout=100, seg=100):
            break
    drive(r, view, B.dash_dir(6, charge=24, fly=60), 200)
    for _ in range(300):
        r.frame(())
    run.say("pile blasted, flag 266", r.flag(266))
    run.checkpoint("well_pile")
    for attempt in range(6):
        for _ in range(25):
            if walk_real(run, (236.0, 100.0), radius=4.0, timeout=100, seg=100):
                break
        _hover(r, pygame.K_LEFT)
        for _ in range(60):
            r.frame(())
        if _room_id(r) == 71:
            break
    if _room_id(r) != 71:
        run.say("well_boss: did not drop into the well")
        return False
    run.checkpoint("well_cave")
    broken = to == 72 and _steps(run, "g:1372,290")                # later visits: are the walls still down?
    if not broken and not any(_bomb_throw(run, 31, (490.0, 184.0), 2, (762.0, 361.0), pygame.K_RIGHT) for _ in range(3)):
        return False
    if not broken and not any(_bomb_throw(run, 34, (618.0, 184.0), 2, (1151.0, 361.0), pygame.K_RIGHT, via=((800.0, 250.0), (700.0, 100.0))) for _ in range(4)):
        return False
    run.checkpoint("well_walls")
    for _ in range(25):
        if walk_real(run, (1372.0, 290.0), radius=6.0, timeout=100, seg=100):
            break
    for trial in range(16):
        for _ in range(6):
            r.frame({pygame.K_z})
        for _ in range(8):
            r.frame({pygame.K_UP})
        for _ in range(8):
            r.frame({pygame.K_UP, pygame.K_z})
        for _ in range(30):
            r.frame({pygame.K_UP})
        if _room_id(r) == 72:
            break
    if _room_id(r) != 72:
        run.say("well_boss: rope not climbed", r.pos())
        return False
    run.checkpoint("well_room72")
    if to == 72:
        return True
    for _ in range(10):
        r.frame(())
    for _ in range(30):
        if walk_real(run, (204.0, 40.0), radius=8.0, timeout=120, seg=100):
            break
    for _ in range(300):
        r.frame({pygame.K_UP})
        if _room_id(r) == 74:
            break
    for _ in range(200):
        r.frame(())
    run.say("well_boss: room", _room_id(r), "map", mapsig(r), "pos", r.pos())
    run.checkpoint("well_boss_arena")
    return _room_id(r) in (60, 73, 74)


def _actor_pos(r, k):
    u = r.emu.memory.unsigned
    b = bytes(u[0x2143b20 + k * 0x11c:0x2143b20 + (k + 1) * 0x11c])
    x, y = struct.unpack_from("<ii", b, 0)
    return round(x / 256), round(y / 256), b[0xb6], struct.unpack_from("<h", b, 0xb8)[0]


def phase_boss(run, limit=14000):
    """Bough Beater (stage 74) with real inputs. Facts (traced): boss body = actor slot 8, arms = slots 9 / 10 (class 32); hit points = s16 at +0xb8 of the body (10 at the start, -1 per face hit,
    a 59-frame hit stun follows, dialogue at 5 -> second phase, 0 -> defeat, flag 257 'Defeated First Boss'); Rocket's hearts = s16 at +0xb8 of slot 0 (7, -1 per slam). Arms: state 13 swing low (body
    slides, state 4), 14 raised (body idle 5, ~170 frames), 15 slam (lands on Rocket's x, knocks him down), 16 sweep. Tactics found by trial: during 13 stand under the body (y 196) following its x;
    when the arms are raised (14) and Rocket is aligned (|dx| <= 6), dash straight up (A + UP 26 frames, UP 8 more) into the face; then run to the bottom-left corner (25,205) and wait there until the arms
    are back to 13 (the slam still lands on Rocket's column, but at the corner it does little). has_control() is a live probe that costs ~25 frames per call, so cutscenes are detected from actor states
    (body 157 = dialogue, Rocket 117 = knocked out) and only then is control probed."""
    r = run.real
    run.layer, run.layer_sig = None, None
    for _ in range(50):
        r.frame(())
    f0 = r.f
    dashed = False
    seen_dead = 0
    while r.f - f0 < limit:
        body, me = _actor_pos(r, 8), _actor_pos(r, 0)
        if r.flag(257):
            run.say("boss: defeated (flag 257) after", r.f - f0, "frames, Rocket hp", me[3])
            return True
        if body[2] == 157 or me[2] == 117 or body[0] == 0:
            for _ in range(600):
                r.frame({pygame.K_z} if r.f % 12 < 3 else set())
                if _room_id(r) != 74:
                    break
            if _room_id(r) != 74:
                run.say("boss: left the arena, room", _room_id(r))
                return bool(r.flag(257))
            if me[2] == 117:
                seen_dead += 1
                if seen_dead > 2:
                    run.say("boss: Rocket knocked out repeatedly")
                    return False
            continue
        a9, a10 = _actor_pos(r, 9), _actor_pos(r, 10)
        if a9[2] == 13:
            dashed = False
        keys = set()
        if dashed or a9[2] in (15, 16) or a9[2] not in (13, 14):
            tx, ty = 25, 205
        else:
            tx, ty = body[0], 196
        if a9[2] == 14 and not dashed and abs(me[0] - body[0]) <= 6 and me[1] >= 170:
            for q in range(60):
                r.frame({pygame.K_z, pygame.K_UP} if q < 26 else ({pygame.K_UP} if q < 34 else set()))
            dashed = True
            continue
        if me[0] < tx - 5:
            keys.add(pygame.K_RIGHT)
        elif me[0] > tx + 5:
            keys.add(pygame.K_LEFT)
        if me[1] < ty - 5:
            keys.add(pygame.K_DOWN)
        elif me[1] > ty + 5:
            keys.add(pygame.K_UP)
        r.frame(keys)
    run.say("boss: not beaten in", limit, "frames; boss hp", _actor_pos(r, 8)[3], "Rocket hp", _actor_pos(r, 0)[3])
    return False


def phase_boss_arena(run):
    """From the gate (end of well_boss) to control in the arena (A presses through the intro, messages 60 / 61)."""
    r = run.real
    for t in range(600):
        for f in range(10):
            r.frame({pygame.K_z} if (t % 5 == 0 and f < 3) else set())
        if _room_id(r) == 74 and t > 40 and has_control(r):
            run.say("boss arena: control after", r.f)
            run.checkpoint("boss_arena")
            return True
    return False


def phase_rescue(run):
    """From the beaten Bough Beater (flag 257) out of the arena's top into room 75: the prisoner's box (64,152), dash at it from (150,152); then the scenes up to the escape from the tank (room 85)."""
    r = run.real
    if not story_control(run, "after the boss", limit=9000, skip=0, every=120):
        return False
    for _ in range(4):
        if _room_id(r) == 74:
            _goto(run, 128.0, 60.0)
            _hold(r, {pygame.K_UP}, 300, lambda: _room_id(r) != 74)
    for _ in range(120):
        r.frame(())
    run.say("rescue: room", _room_id(r), r.pos())
    run.checkpoint("rescue75")
    if _room_id(r) != 75:
        return False
    for _ in range(4):
        _goto(run, 150.0, 152.0, patience=2)
        _dash(r, pygame.K_LEFT)
        for i in range(9000):
            r.frame({pygame.K_z} if r.f % 24 < 3 and _actor_pos(r, 0)[2] not in (0, 2) else set())
            if _room_id(r) == 85 and _actor_pos(r, 0)[2] in (0, 2) and _actor_pos(r, 0)[3] > 0:
                return True
            if i > 200 and _room_id(r) == 75 and _actor_pos(r, 0)[2] in (0, 2):
                break
    run.say("rescue: no chase", _room_id(r), _actor_pos(r, 0))
    return False


def phase_to_tomb(run):
    """Town -> east bridge -> island map -> Tootinschleiman's Tomb."""
    return phase_day4_trip_to_map(run) and phase_trip4(run)


def phase_chase(run, limit=6000, radius=55.0):
    """The escape from the tank (stages 85 / 86, after the rescue; flag 301). Rocket auto-carries the rescued friend (actor slot 8, state 138), walks 1.5 px/frame and has 2 hearts (slot 0 s16 +0xb8).
    Hazards are the class-24 mines (hit points 1; states 4 / 6 sit still, 5 roll west along y ~108 at ~2 px/frame) and the class-32 chaser (slot 16, hit points 32, drifts west at 0.5 px/frame), all with a
    large blast radius (~45-60 px). Found by trial: a 40-frame look-ahead planner that keeps every hazard farther than 55 px (linear prediction from the last frame's velocity), prefers LEFT (progress),
    stays near y 96 and never goes back right reaches '0 yards to town' (x < 0) with 1 heart in ~4,700 frames; radii 40 / 70 died. Ends in the Platypunk scene (Rocket state 157)."""
    import math
    r = run.real
    u = r.emu.memory.unsigned
    dirs = {"L": (-1, 0, {pygame.K_LEFT}), "UL": (-.7, -.7, {pygame.K_LEFT, pygame.K_UP}), "DL": (-.7, .7, {pygame.K_LEFT, pygame.K_DOWN}),
            "U": (0, -1, {pygame.K_UP}), "D": (0, 1, {pygame.K_DOWN}), "S": (0, 0, set()), "R": (1, 0, {pygame.K_RIGHT})}

    def info(t, k):
        b = t[k * 0x11c:(k + 1) * 0x11c]
        x, y = struct.unpack_from("<ii", b, 0)
        return x / 256, y / 256, b[0xb6], struct.unpack_from("<H", b, 0x18)[0], struct.unpack_from("<h", b, 0xb8)[0]

    prev = None
    f0 = r.f
    while r.f - f0 < limit:
        t = bytes(u[0x2143b20:0x2143b20 + 64 * 0x11c])
        me = info(t, 0)
        if me[2] in (117, 157) or me[0] < 0:
            run.say("chase: ended, Rocket", me[:3], "hearts", me[4], "frames", r.f - f0)
            return me[2] != 117 and me[4] > 0
        mines = []
        for k in range(9, 64):
            x, y, st, cls, hp = info(t, k)
            if cls in (24, 32) and hp >= 1 and x != 0:
                vx = vy = 0
                if prev and k in prev:
                    vx, vy = x - prev[k][1], y - prev[k][2]
                mines.append((k, x, y, st, vx, vy))
        prev = {m[0]: m for m in mines}
        best = None
        for name, (dx, dy, keys) in dirs.items():
            cost = 0.0
            px, py = me[0], me[1]
            for s in range(1, 41):
                px += dx * 1.5
                py += dy * 1.5
                for k, x, y, st, vx, vy in mines:
                    if math.hypot(px - (x + vx * s), py - (y + vy * s)) < radius:
                        cost += 1000 / (1 + s * 0.1)
            cost += dx * 1.5 * 12.5 + abs(py - 96) * 0.02
            if py < 70 or py > 140:
                cost += 300
            if best is None or cost < best[0]:
                best = (cost, keys)
        r.frame(best[1])
    run.say("chase: limit reached")
    return False


def phase_chase_after(run, limit=20000):
    """A presses through the Platypunk scene and what follows until Rocket has control (logs map changes)."""
    r = run.real
    last = None
    for t in range(limit // 10):
        for f in range(10):
            r.frame({pygame.K_z} if (t % 5 == 0 and f < 3) else set())
        s = mapsig(r)
        if s != last:
            run.say("after chase: map", s, "pos", r.pos())
            last = s
        if t > 20 and t % 10 == 0 and s == (32, 56) and has_control(r):       # the house, the next morning
            run.say("after chase: control", s, r.pos())
            run.checkpoint("chase_after")
            return True
    return False


def phase_return_home(run):
    """From the Tomb's first strip (map 64x24): walk to its west end (20,58) -> the gate room (72x38) asks 'Return to town?' (Yes is the default) -> A through the day-end scenes (flag 207 'Awake from bed' blinks,
    results, the walk) until Rocket is in the house (map 32x56) with control; ~720 frames. This is how a day is passed cheaply (waiting the clock out takes > 30,000 frames)."""
    r = run.real
    sig = mapsig(r)
    run.layer, run.layer_sig = 0, sig
    walk_real(run, (20.0, 58.0), radius=6.0, timeout=3000, seg=100, until=lambda: mapsig(r) != sig)
    f0 = r.f
    for i in range(6000):
        r.frame({pygame.K_z} if (r.f % 24) < 3 else set())
        if i > 400 and i % 60 == 0 and mapsig(r) == (32, 56) and has_control(r):
            run.say("return home: in the house after", r.f - f0, "frames")
            return True
    run.say("return home: failed", mapsig(r), r.pos())
    return False


def _actors(r):
    u = r.emu.memory.unsigned
    out = []
    for k in range(64):
        b = bytes(u[0x2143b20 + k * 0x11c:0x2143b20 + (k + 1) * 0x11c])
        x, y = struct.unpack_from("<ii", b, 0)
        c = struct.unpack_from("<H", b, 0x18)[0]
        if c and x:
            out.append((k, round(x / 256), round(y / 256), c, b[0xb6]))
    return out


def _dash(r, key, charge=24, run_frames=40):
    for _ in range(charge):
        r.frame({pygame.K_z, key})
    for _ in range(run_frames):
        r.frame({key})
    for _ in range(60):
        r.frame(())


def _goto(run, x, y, radius=4.0, patience=8):
    r = run.real
    sig = mapsig(r)
    run.layer, run.layer_sig = 0, sig
    near, still = 1e9, 0
    for _ in range(40):
        if mapsig(r) != sig:
            return False
        d = abs(r.pos()[0] - x) + abs(r.pos()[1] - y)
        near, still = (d, 0) if d < near - 4 else (near, still + 1)
        if still > patience:                                      # no closer for patience * 100 frames: not reachable
            return False
        if _actor_pos(r, 0)[2] == 157:                            # a scene took over: play it, then go on
            story_control(run, "scene on the way", limit=6000, skip=60, every=60)
            if mapsig(r) != sig:
                return False
        if walk_real(run, (float(x), float(y)), radius=radius, timeout=100, seg=100):
            return True
    return False


def _bomb_cannon(run, stand_x, stand_y, face, wait=300, xfirst=False):
    """Carrying a bomb (state 138): walk with key holds to (stand_x, stand_y) (DOWN/UP first, then LEFT/RIGHT), face the locked cannon, throw (B); the cannon fires the bomb back along its barrel
    line, where it blasts the captive's mound (plane 1 0x70 cells change)."""
    r = run.real
    def hy():
        _hold(r, {pygame.K_DOWN} if r.pos()[1] < stand_y else {pygame.K_UP}, 500, lambda: abs(r.pos()[1] - stand_y) < 3)

    def hx():
        _hold(r, {pygame.K_RIGHT} if r.pos()[0] < stand_x else {pygame.K_LEFT}, 500, lambda: abs(r.pos()[0] - stand_x) < 3)
    if xfirst:
        hx()
        hy()
    else:
        hy()
        hx()
    for _ in range(14):
        r.frame({face})
    for _ in range(3):
        r.frame({pygame.K_x})
    for _ in range(wait):
        r.frame(())


def _free_captive(run, stand, key, label):
    r = run.real
    _goto(run, stand[0], stand[1])
    _dash(r, key, 24, 40)
    story_control(run, label, limit=2500, skip=200, every=120)


def phase_tomb(run):
    """Tootinschleiman's Tomb stage 2 with the user's recipe ('Elasto blast the mound, then use the bomb on the cannon'): in each room a captive sits in a cage on a sand mound (plane 1 0x70) that only a
    bomb blast removes; a sand heap (0x71) hides a rock bomb: a charged dash into the heap (passing beside the bomb) uncovers it and catches it (state 138); carry it to the padlocked cannon, throw it at it from
    the side the barrel faces: the cannon shoots it along its line into the mound. Then dash at the cage (the rescued slime is carried; throw it with B before any dash, the counter drops by one).
    Room 86 strip -> up at x 551 -> room 89 (arrival (631,332)): heap dash up from (476,205), bomb carried to (540,184), thrown east at the cannon (592,184), captive Namby dashed from (460,168) leftwards, exit (64,20).
    Room 90: B throws the carried slime, heap dash up from (718,195), bomb to (640,88) thrown east at the cannon (680,88), captive Perry dashed up from (424,120), exit (420,20) -> room 91 (the pyramid)."""
    r = run.real
    for _ in range(60):
        r.frame(())
    _goto(run, 553.0, 30.0, radius=2.0)
    _hold(r, {pygame.K_UP}, 400, lambda: r.pos()[1] > 250)
    for _ in range(80):
        r.frame(())
    run.say("tomb room 89", mapsig(r), r.pos())
    run.checkpoint("tomb_room89")
    _goto(run, 476.0, 205.0)
    _dash(r, pygame.K_UP)
    run.say("tomb: bomb", [a for a in _actors(r) if a[3] == 24][:2])
    _bomb_cannon(run, 540.0, 184.0, pygame.K_RIGHT)
    run.checkpoint("tomb_bomb89")
    _free_captive(run, (460.0, 168.0), pygame.K_LEFT, "tomb Namby")
    run.checkpoint("tomb_namby")
    _goto(run, 64.0, 20.0, radius=6.0)
    _hold(r, {pygame.K_UP}, 300, lambda: r.pos()[1] > 380)
    for _ in range(80):
        r.frame(())
    run.say("tomb room 90", mapsig(r), r.pos())
    for _ in range(6):
        r.frame({pygame.K_UP})
    for _ in range(3):
        r.frame({pygame.K_x})
    for _ in range(90):
        r.frame(())
    for wp in ((500.0, 330.0), (640.0, 250.0), (718.0, 195.0)):
        _goto(run, wp[0], wp[1])
    _dash(r, pygame.K_UP)
    run.say("tomb: bomb", [a for a in _actors(r) if a[3] == 24 and a[0] == 48])
    _bomb_cannon(run, 640.0, 88.0, pygame.K_RIGHT, xfirst=True)
    run.checkpoint("tomb_bomb90")
    _free_captive(run, (424.0, 120.0), pygame.K_UP, "tomb Perry")
    run.checkpoint("tomb_perry")
    _goto(run, 420.0, 40.0, radius=6.0)
    _hold(r, {pygame.K_UP}, 300, lambda: r.pos()[1] > 380)
    run.say("tomb room 91", r.pos())
    story_control(run, "tomb pyramid", limit=6000, skip=300, every=120)
    run.checkpoint("tomb_pyramid")
    return True


def _cross(run, key, wait=120):
    """Hold a direction until the room changes."""
    r = run.real
    room = _room_id(r)
    ok = _hold(r, {key}, 400, lambda: _room_id(r) != room)
    for _ in range(wait):
        r.frame(())
    run.say("room", room, "->", _room_id(r), "at", r.pos())
    return ok


def _flood(r):
    sc = RealScene(r)
    s0 = (int(r.pos()[0]) // 8, int(r.pos()[1]) // 8)
    seen, todo = {s0}, [s0]
    while todo:
        x, y = todo.pop()
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n not in seen and 0 <= n[0] < sc.W and 0 <= n[1] < sc.H and not sc.solid(n[0] * 8 + 4, n[1] * 8 + 4):
                seen.add(n)
                todo.append(n)
    return sc, seen


def _clear_crystals(run, x0, y0, x1, y1, limit=70):
    """Charged dashes until no crystal (plane 1 value 0x57, 16x16 blocks) touches the rectangle."""
    r, bad = run.real, {}
    for n in range(limit):
        sc, seen = _flood(r)
        blocks = {(x // 2, y // 2) for y in range(y0 // 8, min(y1 // 8 + 1, sc.H)) for x in range(x0 // 8, min(x1 // 8 + 1, sc.W)) if sc.plane1[y * sc.W + x] == 0x57}
        if not blocks:
            run.say("crystals clear after", n, "dashes")
            return True
        me, best = r.pos(), None
        for bx, by in blocks:
            for key, dx, dy in ((pygame.K_RIGHT, 1, 0), (pygame.K_LEFT, -1, 0), (pygame.K_DOWN, 0, 1), (pygame.K_UP, 0, -1)):
                for back in (30, 22):
                    x, y = bx * 16 + 8 - dx * back, by * 16 + 16 - dy * back
                    if (int(x) // 8, int(y) // 8) in seen and not sc.solid(x, y):
                        d = abs(x - me[0]) + abs(y - me[1]) + bad.get((bx, by, key), 0) * 200
                        if best is None or d < best[0]:
                            best = (d, key, x, y, bx, by)
                        break
        if best is None:
            return False
        _, key, x, y, bx, by = best
        ok = _goto(run, x, y, radius=3.0)
        _dash(r, key, 24, 12)
        if not ok or RealScene(r).plane1[by * 2 * sc.W + bx * 2] == 0x57:
            bad[bx, by, key] = bad.get((bx, by, key), 0) + 1
    return False


def _push_cart(run, slot, key, times=6):
    """Charged dashes into the rail cart in actor slot `slot` until it stops moving."""
    r = run.real
    dx, dy = {pygame.K_RIGHT: (1, 0), pygame.K_LEFT: (-1, 0), pygame.K_UP: (0, -1), pygame.K_DOWN: (0, 1)}[key]
    for _ in range(times):
        a = _actor_pos(r, slot)
        _goto(run, a[0] - dx * 52, a[1] - dy * 46 - (3 if dx else 0), radius=5.0)
        _dash(r, key)
        for _ in range(60):
            r.frame(())
        b = _actor_pos(r, slot)
        if abs(a[0] - b[0]) + abs(a[1] - b[1]) < 6:
            break
    run.say("cart at", b[:2])


def _shot_wait(run, frames=300):
    for _ in range(frames):
        run.real.frame(())


def phase_tomb_cid(run):
    """Tomb, second half: from the pyramid (room 91) through rooms 92, 93 and 95 (cannon on rails under crystals), back through room 96 into the closed yard of room 91, two bombs: mound, pyramid.
    Ducktor Cid comes free, the pyramid turns out to be the tank; into the tank."""
    r = run.real
    K = pygame
    _goto(run, 688, 40, radius=6.0)
    _cross(run, K.K_UP)                                            # 91 -> 92
    _goto(run, 1000, 300)
    _goto(run, 1080, 150)
    _cross(run, K.K_RIGHT)                                         # 92 -> 93
    for p in ((140, 400), (200, 520), (440, 612)):
        _goto(run, *p)
    _cross(run, K.K_DOWN)                                          # 93 -> 95
    run.checkpoint("tomb_95")
    _goto(run, 100, 122)
    _dash(r, K.K_RIGHT)                                            # cart off its first stop
    _goto(run, 215, 180)
    for rect in ((290, 104, 520, 144), (452, 140, 500, 352), (212, 304, 500, 350), (212, 224, 262, 350), (160, 224, 214, 272)):
        _clear_crystals(run, *rect)
    for k in (K.K_RIGHT, K.K_DOWN, K.K_LEFT):
        _push_cart(run, 8, k)
    _goto(run, 236, 350)
    _dash(r, K.K_UP)
    _shot_wait(run, 60)
    run.say("cart at", _actor_pos(r, 8)[:2], "(stop is 232, 247)")
    _goto(run, 122, 222)
    _dash(r, K.K_UP)                                               # bomb out of the heap
    _bomb_cannon(run, 178, 247, K.K_RIGHT, xfirst=True)
    run.checkpoint("tomb_95_open")
    _goto(run, 20, 302)
    _cross(run, K.K_LEFT)                                          # 95 -> 96 -> back once: the heap holds a new bomb
    _cross(run, K.K_RIGHT)
    for n in range(5):                                             # a hit on the way loses the bomb: look at the mound, not at the script
        for m in range(4):
            _goto(run, 60, 260)
            _goto(run, 122, 222)
            _dash(r, K.K_UP)
            _under(run, _load(run) or 0)
            if _load(run) is not None:
                break
            _goto(run, 20, 302)                                    # out and in again: a new bomb in the heap
            _cross(run, K.K_LEFT)
            _cross(run, K.K_RIGHT)
        _goto(run, 60, 250)
        _goto(run, 20, 302)
        _cross(run, K.K_LEFT)                                      # carrying the bomb
        for p in ((600, 280), (300, 270), (30, 240)):
            _goto(run, *p)
        _cross(run, K.K_LEFT)                                      # 96 -> 91, east yard
        if _load(run) is not None:
            _goto(run, 700, 300)
            _bomb_cannon(run, 645, 344, K.K_RIGHT, xfirst=True)
            story_control(run, "tomb east mound", limit=2500, skip=200, every=120)
        if _mound(r, 68, 73) == 0:
            break
        run.say("tomb: the east mound still stands, another bomb", n + 1, _room_id(r), r.pos())
        if _room_id(r) != 91:
            return False
        _goto(run, 770, 350)
        _cross(run, K.K_RIGHT)
        for p in ((300, 270), (600, 280), (650, 292)):
            _goto(run, *p)
        _cross(run, K.K_RIGHT)
    else:
        return False
    run.checkpoint("tomb_yard")
    for n in range(5):
        _goto(run, 560, 340)
        _goto(run, 476, 412)
        _dash(r, K.K_UP)
        if _load(run) is not None:
            _bomb_cannon(run, 530, 344, K.K_RIGHT)
            for _ in range(12):
                r.frame({K.K_DOWN})
            story_control(run, "Ducktor Cid is free", limit=4000, skip=500, every=120)
        if _mound(r, 35, 42) == 0:
            run.checkpoint("tomb_cid")
            return True
        run.say("tomb: the pyramid's mound still stands", n + 1, _room_id(r), r.pos())
        if _room_id(r) != 91:
            return False
        _goto(run, 660, 340)
        _goto(run, 770, 350)
        _cross(run, K.K_RIGHT)                                     # out and in again: a new bomb in the heap
        _cross(run, K.K_LEFT)
    return False


def _mound(r, c0, c1):
    """Sand (plane 1 0x70) left in the cell columns c0..c1 of the room."""
    sc = RealScene(r)
    return sum(1 for y in range(sc.size[1] // 8) for x in range(c0, c1 + 1) if sc.plane1[y * (sc.size[0] // 8) + x] == 0x70)


def phase_tank_start(run):
    """From the freed Ducktor Cid (room 91) to the first tank battle: the pyramid is the tank (room 94), up its stairs, inside (rooms 31 = lower deck, 32 = gun deck)."""
    r = run.real
    K = pygame
    _shot_wait(run, 60)
    _goto(run, 330, 390)
    story_control(run, "the tank", limit=6000, skip=200, every=120)
    _goto(run, 160, 130)
    for keys, n in (({K.K_LEFT}, 20), ({K.K_UP}, 20), ({K.K_LEFT, K.K_UP}, 60)):
        for _ in range(n):
            r.frame(keys)
    story_control(run, "inside the tank", limit=9000, skip=200, every=120)
    run.checkpoint("tank_inside")
    _goto(run, 654, 196, radius=8.0)
    _cross(run, K.K_UP)
    story_control(run, "tank battle starts", limit=6000, skip=200, every=120)
    run.checkpoint("tank_battle")
    return _room_id(r) == 32


def phase_tank_won(run):
    """After a won tank battle: S(UB)LIME, results, the train home; ends in Rocket's bedroom (room 6) on a new morning."""
    r = run.real
    for _ in range(6):
        story_control(run, "after the battle", limit=9000, skip=600, every=120)
        if _room_id(r) not in (31, 32):
            break
    run.checkpoint("after_battle")
    return _room_id(r) not in (31, 32)


def phase_websy(run):
    """The day after the Tomb, from the town (day4 phase): the east bridge meets Ducktor Cid ('time for ze Schleiman Tank'), east of it is now the tank yard (room 56); Websy waits in the ring at
    (264,116): 'Yes' starts the battle in the tank."""
    r = run.real
    phase_day4_trip_to_map(run)
    story_control(run, "bridge: Ducktor Cid", limit=6000, skip=600, every=120)
    for _ in range(8):
        r.frame({pygame.K_DOWN})
    _cross(run, pygame.K_RIGHT)
    story_control(run, "tank yard", limit=6000, skip=300, every=120)
    run.checkpoint("tank_yard")
    for _ in range(3):
        if _room_id(r) in (31, 32):
            break
        _goto(run, 264, 116)
        story_control(run, "Websy", limit=6000, skip=200, every=120)
    run.checkpoint("websy_battle")
    return _room_id(r) in (31, 32)


STAIRS = {160: (460.0, 176.0)}                                 # Flucifer's lower deck is 204 cells wide, its stairs are farther right


def _stairs(r):
    """In front of the stairs from the enemy's lower deck to his gun deck."""
    return STAIRS.get(_room_id(r), (285.0, 196.0))


def _storm_route(run, up=None, down=None, limit=9000, bulkhead_only=False):
    """From the own tank over the field into the enemy's, round over his gun deck to the right part of his lower deck (x > 480, his engine door). Rocket walks towards the raider who wants to smash our
    engine, so he is beaten wherever they meet. bulkhead_only: turn round as soon as the bulkhead behind his door is open (it stays open for the battle)."""
    up, down = up or OURS[0], down or OURS[1]
    r = run.real
    u = r.emu.memory.unsigned
    K = pygame
    byte = lambda k: u.read_byte(0x2143b20 + k * 0x11c + 0x3e)
    f0, back = r.f, False
    while r.f - f0 < limit:
        room, st, sig, t = _room_id(r), _actor_pos(r, 0)[2], _deck_sig(r), r.f
        if st in (23, 26, 117, 30):
            return False
        if st == 157:
            r.frame({K.K_z} if r.f % 24 < 3 else set())
            continue
        if st not in (0, 2):
            r.frame(())
            continue
        x, y = r.pos()
        foes = [k for k in CREW if _type(r, k) not in (0, STONE) and byte(k) == room and _actor_pos(r, k)[3] > 0 and _actor_pos(r, k)[2] not in (157, 197, 198)]
        home = [k for k in CREW if _type(r, k) not in (0, STONE) and byte(k) in (up, down, down - 1) and _actor_pos(r, k)[3] > 0 and _actor_pos(r, k)[2] != 157]
        if not any(_type(r, k) == STONE for k in CREW) and u.read_short(TANK_HP) == 0:      # they rather run after Rocket than to the engine (10 HP, a blow each 200 frames): only one who is at it holds him back
            home = [k for k in home if byte(k) == down - 1]
        if home and room in (up, down, down - 1) and not bulkhead_only:      # nobody may stay behind near our engine
            _guard_engine(run, up, down)
            continue
        if room == down - 1:
            _hold(r, {K.K_RIGHT}, 60, lambda: _room_id(r) != room)
            continue
        race = u.read_short(TANK_HP) == 0                         # past everybody, a duel only with one who stands in the way
        near = [k for k in foes if abs(_actor_pos(r, k)[0] - x) + abs(_actor_pos(r, k)[1] - y) < (46 if race and sig != (128, 24) else 150)]
        shut = sig == (118, 64) and room != down and any(k and c == 40 and byte(k) == room and a < 200 and _actor_pos(r, k)[3] > 0 for k, a, b, c, _ in _actors(r))
        if _pile(run):
            _hold(r, {K.K_x}, 3, lambda: False)
            _hold(r, set(), 30, lambda: False)
        elif near and sig == (128, 24) and not back and not bulkhead_only and any(_type(r, k) in (STONE, 69) for k in CREW):
            # a race: the stone crew is at our engine already. Round the captain on the open field instead of fighting him
            ax, ay = _actor_pos(r, near[0])[:2]
            keys = {K.K_RIGHT}
            if -30 < ax - x < 150 and abs(ay - y) < 58:
                keys.add(K.K_UP if ay > 82 or y < ay - 20 else K.K_DOWN)
                if ax - x < 40:
                    keys.discard(K.K_RIGHT) if ax > x else None
            _hold(r, keys, 4, lambda: _room_id(r) != room)
        elif near and not (shut and x < 130):
            _strike_home(run, near[0], room)
        elif room == up:
            if back:
                return True
            if _tank_walk(run, 158.0, 280.0, limit=260):
                _hold(r, {K.K_DOWN}, 200, lambda: _room_id(r) != room)
                _hold(r, set(), 12, lambda: False)
        elif room == down:
            if back:
                return True
            if _tank_walk(run, 900.0, 336.0, radius=8.0, limit=260):
                _hold(r, {K.K_RIGHT}, 100, lambda: _room_id(r) != room)
                _hold(r, set(), 12, lambda: False)
        elif sig == (128, 24):
            if back:
                _hold(r, {K.K_LEFT} | ({K.K_UP} if y > 104 else {K.K_DOWN} if y < 88 else set()), 20, lambda: _room_id(r) != room)
            else:
                _hold(r, {K.K_RIGHT} | ({K.K_UP} if y > 110 else {K.K_DOWN} if y < 92 and x < 840 else set()), 20, lambda: _room_id(r) != room)
                if r.pos() == (x, y):
                    _hold(r, {K.K_RIGHT, K.K_UP}, 20, lambda: _room_id(r) != room)
        elif sig == (118, 64):
            if x > 480 and not back:
                return True
            if shut and x < 130 and not back:
                _bulkhead_dash(run)
            elif bulkhead_only:
                back = True
                if _tank_walk(run, 24.0, 330.0, radius=8.0, limit=260):
                    _hold(r, {K.K_LEFT}, 100, lambda: _room_id(r) != room)
            elif _tank_walk(run, *_stairs(r), radius=8.0, limit=260):
                _hold(r, {K.K_UP}, 200, lambda: _room_id(r) != room)
                _hold(r, set(), 12, lambda: False)
        elif sig == (48, 44):
            if back:
                if _tank_walk(run, 226.0, 280.0, radius=8.0, limit=260):
                    _hold(r, {K.K_DOWN}, 200, lambda: _room_id(r) != room)
            elif _tank_walk(run, 345.0, 224.0, radius=8.0, limit=260):
                _hold(r, {K.K_RIGHT}, 120, lambda: _room_id(r) != room)
                _hold(r, set(), 20, lambda: False)
        if r.f == t:
            r.frame(())
    return False


def phase_tank_fort(run, **kw):
    """Against one strong opponent (Slival, 550 HP, against our 160): first shot over to open his bulkhead for the storm later, back home, then load; at 0 HP he stops shooting and only comes for the
    engine: he is beaten before its door every time, while the crew and Rocket fire."""
    r = run.real
    if _room_id(r) == OURS[0] and _raid_launch(run):
        _storm_route(run, bulkhead_only=True, limit=6000)
        run.say("fort: bulkhead open, back in room", _room_id(r), "own", r.emu.memory.unsigned.read_short(TANK_HP), "hearts", _actor_pos(r, 0)[3])
    return phase_tank_battle(run, guard=True, gap=12, bombs=80, **kw)


def _smash_heart(run, limit=6000):
    """Engine room 44x36: bars and lamps in the way break one by one, so dash after dash along the line of the engine itself (type 150, 10 HP), back when he got past it. False when there is none."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    room, f = _room_id(r), r.f
    here = lambda: [k for k in range(50, 64) if _type(r, k) == 150 and u.read_byte(0x2143b20 + k * 0x11c + 0x3e) == room and _actor_pos(r, k)[3] > 0]
    if not here():
        return False
    was = None
    while r.f - f < limit and _room_id(r) == room and here():
        st, t = _actor_pos(r, 0)[2], r.f
        if st in (117, 30, 23, 26):
            break
        if st not in (0, 2):
            r.frame({K.K_z} if st == 157 and r.f % 24 < 3 else set())
            continue
        if _pile(run):
            _hold(r, {K.K_x}, 3, lambda: False)
            _hold(r, set(), 12, lambda: False)
            continue
        hx, hy, _, hp = _actor_pos(r, here()[0])
        if hp != was:
            was = hp
            run.say("engine", hp, "frame", r.f - f, "hearts", _actor_pos(r, 0)[3])
        x, y = r.pos()
        side = -1 if x < hx else 1
        if abs(y - hy) > 7:
            p = r.pos()
            _hold(r, {K.K_DOWN if y < hy else K.K_UP}, 12, lambda: abs(r.pos()[1] - hy) < 5)
            if r.pos() == p:                                      # a corner or somebody in the way
                _dash(r, K.K_RIGHT if side < 0 else K.K_LEFT, 24, 30)
        elif abs(x - hx) < 34:
            _hold(r, {K.K_LEFT if side < 0 else K.K_RIGHT}, 8, lambda: False)
        else:
            _dash(r, K.K_RIGHT if side < 0 else K.K_LEFT, 24, 30)
        if r.f == t:
            r.frame(())
    _hold(r, set(), 60, lambda: _room_id(r) != room)
    return _room_id(r) == room and bool(here())


def _smash_ring_low(run, limit=6000):
    """Engine room 64x56 with the engine (type 150) in the middle (240,232), Hollow Kitty: down on the left, right through the five bars at y 340 (short run-up, charge 40), up, back left through the lamps."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    room, f, was = _room_id(r), r.f, None
    here = lambda: [k for k in range(50, 64) if _type(r, k) == 150 and u.read_byte(0x2143b20 + k * 0x11c + 0x3e) == room and _actor_pos(r, k)[3] > 0]
    while r.f - f < limit and _room_id(r) == room and here():
        st, t = _actor_pos(r, 0)[2], r.f
        if st in (117, 30, 23, 26):
            break
        if st not in (0, 1, 2, 4, 5):
            r.frame({K.K_z} if st == 157 and r.f % 24 < 3 else set())
            continue
        if _pile(run):
            _hold(r, {K.K_x}, 3, lambda: False)
            _hold(r, set(), 12, lambda: False)
            continue
        x, y = r.pos()
        hp = _actor_pos(r, here()[0])[3]
        if hp != was:
            was = hp
            run.say("engine", hp, "frame", r.f - f, "hearts", _actor_pos(r, 0)[3])
        if x < 120 and y < 334:                                   # from the door (13,225) down to the lower corridor
            if x < 86:
                _hold(r, {K.K_RIGHT}, 60, lambda: r.pos()[0] >= 91)
            elif y < 280:
                _hold(r, {K.K_DOWN}, 60, lambda: r.pos()[1] >= 280)
            else:
                _dash(r, K.K_DOWN, 24, 14)
                _hold(r, {K.K_DOWN}, 30, lambda: r.pos()[1] >= 338)
            if r.f == t:
                r.frame(())
            continue
        key = K.K_RIGHT if y > 290 and x < 360 else K.K_UP if y > 246 else K.K_LEFT if x > 240 else K.K_RIGHT
        if key == K.K_RIGHT and x > 165:
            _hold(r, {K.K_LEFT}, 8, lambda: False)
        n = 40 if key == K.K_RIGHT and x > 165 else 24
        for i in range(n + 40):
            r.frame({K.K_z, key} if i < n else {key})
            if _room_id(r) != room or key == K.K_UP and r.pos()[1] < 232:
                break
    return _room_id(r) == room and bool(here())


def _race_engine(run):
    """From the right part of his lower deck straight into the engine room and at the engine, without a wait. True when his engine was smashed or the battle ended in there, None: a room for the old code."""
    r = run.real
    K = pygame
    low = _room_id(r)
    for _ in range(6):
        if _room_id(r) != low:
            break
        if _tank_walk(run, 900.0, 250.0, radius=8.0, limit=500):
            _hold(r, {K.K_RIGHT}, 60, lambda: _room_id(r) != low)
    if _room_id(r) == low:
        return None
    _hold(r, {K.K_RIGHT}, 80, lambda: r.pos()[0] > 40 and _actor_pos(r, 0)[2] in (0, 2))
    size = mapsig(r)
    run.say("in the engine room", _room_id(r), size, "hearts", _actor_pos(r, 0)[3])
    if size == (44, 36):
        _smash_heart(run)
        return True
    if size == (64, 56) and any(_type(r, k) == 150 and _actor_pos(r, k)[1] > 200 and _actor_pos(r, k)[0] < 260 for k in range(57, 58)):
        _smash_ring_low(run)
        return True
    return None


def phase_storm(run, escort=False):
    """Enemy tank at 0 HP: out of the own tank (room 31, right), over the field (128x24), into the enemy tank (118x64, mirrored), its right door -> engine room (44x36): charged dashes through the pipes
    and into the heart. The own tank keeps losing HP meanwhile (at 0 the enemy storms ours), so no waiting."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    if escort:                                                    # every frame counts
        calm = 0
        for _ in range(3000):
            calm = calm + 1 if _actor_pos(r, 0)[2] in (0, 2) else 0
            if calm > 8 or _actor_pos(r, 0)[2] in (23, 26):
                break
            r.frame({K.K_z} if _actor_pos(r, 0)[2] == 157 and r.f % 24 < 3 else set())
    else:
        story_control(run, "enemy tank is open", limit=4000, skip=300, every=60)
    if _deck_sig(r) == (128, 24) and _actor_pos(r, 0)[2] in (23, 26):        # thrown out on the field: 'YOU LOSE!' (the own engine was smashed first)
        run.say("storm: already lost, own engine gone")
        return False
    if escort:
        if any(_type(r, k) == STONE for k in CREW):
            _stones_out(run)
        ok = _storm_route(run)
        run.say("storm route:", ok, "room", _room_id(r), r.pos(), "hearts", _actor_pos(r, 0)[3])
        if not ok:
            return False
        if u.read_short(TANK_HP) == 0 and _race_engine(run):
            run.say("engine room left, room", _room_id(r), "state", _actor_pos(r, 0)[2])
            for _ in range(5):
                story_control(run, "after the tank battle", limit=6000, skip=900, every=120)
                if _deck_sig(r) != (128, 24) and _room_id(r) not in OURS and _actor_pos(r, 0)[2] != 23:
                    break
            run.checkpoint("tank_beaten")
            return _in_ring(r)
    there = _room_id(r) not in tuple(OURS) + FIELD and _deck_sig(r) in ((44, 36), (62, 34), (68, 34), (64, 44), (64, 56))      # _race_engine left him in the enemy's engine room: at the engine at once
    if not there:
        field = lambda: _deck_sig(r) == (128, 24) and r.pos()[1] < 192   # the map word alone lies: it shows the field of a scene while he still stands on his own deck
        _hold(r, set(), 900, lambda: field() or _deck_sig(r) != (128, 24))
        inside = lambda: _deck_sig(r) in ((118, 64), (48, 44)) and _room_id(r) not in tuple(OURS) + FIELD      # after phase_tank_harass he is in the enemy's tank already
        if inside() and _deck_sig(r) == (48, 44):
            for _ in range(6):
                deck = _room_id(r)
                while _pile(run) and _actor_pos(r, 0)[2] in (0, 2):
                    _hold(r, {K.K_x}, 3, lambda: False)
                    _hold(r, set(), 40, lambda: False)
                if _tank_walk(run, 345, 224, radius=8.0):
                    _hold(r, {K.K_RIGHT}, 120, lambda: _room_id(r) != deck)
                if _room_id(r) != deck:
                    break
                _hold(r, set(), 30, lambda: False)
            _hold(r, set(), 20, lambda: False)
        for t in range(0 if inside() else 8):                         # raiders carry him off or knock him down on the way to the door
            if field():
                break
            if t:
                run.say("storm: not at the door yet", _room_id(r), r.pos(), _actor_pos(r, 0)[2:])
            if _room_id(r) == OURS[0]:
                _tank_walk(run, 158, 280)
                _hold(r, {K.K_DOWN}, 200, lambda: _room_id(r) != OURS[0])
                for _ in range(12):
                    r.frame(())
            if _tank_walk(run, 900, 336):
                _hold(r, {K.K_RIGHT}, 300, field)
            else:
                for _ in range(30):
                    r.frame(())
        for _ in range(40):
            r.frame(())
        run.say("on the field", r.pos(), "own HP", u.read_short(TANK_HP))
        for x, y in () if inside() else ((300, 100), (590, 105), (800, 105), (880, 110)):
            if _deck_sig(r) == (128, 24) and r.pos()[0] > x + 20:        # already further (phase_tank_siege waits at the enemy's ramp)
                continue
            _goto(run, x, y, patience=2)
            if _deck_sig(r) == (128, 24) and _actor_pos(r, 0)[2] in (23, 26):       # 'YOU LOSE!'
                run.say("storm: the enemy was faster", r.pos())
                return False
        if not inside():
            for _ in range(20):
                r.frame({K.K_RIGHT})
            _hold(r, {K.K_RIGHT, K.K_UP}, 200, lambda: _deck_sig(r) == (118, 64))
        for _ in range(40):
            r.frame(())
        _deck.pop(_room_id(r), None)
        if _deck_sig(r) == (118, 64) and _deck_path(r, (900, 250)) is None:      # Slival: no way through his lower deck, over the gun deck (stairs up, east exit) and down again
            run.say("storm: round over the gun deck")
            low = _room_id(r)
            for _ in range(12):
                if _room_id(r) == low and r.pos()[0] < 500:
                    while any(k and c == 40 and r.emu.memory.unsigned.read_byte(0x2143b20 + k * 0x11c + 0x3e) == low and x < 200 and _actor_pos(r, k)[3] > 0 and r.pos()[0] < 130
                              for k, x, y, c, _ in _actors(r)) and _actor_pos(r, 0)[2] in (0, 1, 2, 138):
                        _bulkhead_dash(run)
                    if _tank_walk(run, *_stairs(r), radius=8.0):
                        _hold(r, {K.K_UP}, 200, lambda: _room_id(r) != low)
                elif _deck_sig(r) == (48, 44):
                    if _tank_walk(run, 345, 224, radius=8.0):
                        _hold(r, {K.K_RIGHT}, 120, lambda: _room_id(r) == low)
                else:
                    break
                for _ in range(20):
                    r.frame(())
        if _deck_path(r, (900, 250)) is not None:
            for _ in range(12):
                for _ in range(1500):                                 # the crew has something to say, or he was knocked down
                    if _actor_pos(r, 0)[2] in (0, 2, 138, 23, 26, 117):
                        break
                    r.frame({K.K_z} if _actor_pos(r, 0)[2] == 157 and r.f % 24 < 3 else set())
                if _tank_walk(run, 900, 250, limit=900) or _deck_sig(r) != (118, 64):
                    break
        else:
            for p in ((300, 336), (620, 250), (900, 250)):
                _goto(run, *p)
        _cross(run, K.K_RIGHT, 30)
        story_control(run, "engine room", limit=4000, skip=100, every=60)
        run.checkpoint("engine_room")
    _hold(r, {K.K_RIGHT}, 60, lambda: r.pos()[0] > 55)
    heart, own = _room_id(r), None
    for n in range(60):
        size = _deck_sig(r)
        if size in ((44, 36), (62, 34), (68, 34), (64, 44), (64, 56)):
            heart, own = _room_id(r), size
        elif _room_id(r) == heart and own:                        # cuts to the field and the decks in between change the map word only, the engine still stands
            _hold(r, set(), 900, lambda: _deck_sig(r) == own or _room_id(r) != heart)
        if _actor_pos(r, 0)[2] == 157:
            story_control(run, "engine", limit=4000, skip=60, every=60)
        if _deck_sig(r) == (118, 64) and r.pos()[0] > 800:      # slipped back through the doorway (its trigger reaches x 16)
            for _ in range(40):
                r.frame(())
            _goto(run, 900, 250)
            _cross(run, K.K_RIGHT, 30)
            _hold(r, {K.K_RIGHT}, 60, lambda: r.pos()[0] > 55)
        if _deck_sig(r) in ((62, 34), (68, 34)) and n < 50:        # Pyjamas: seven bars, Slival: ten or so; ammo still on Rocket's head breaks one each
            if _tank_carried(r):
                for _ in range(3):
                    r.frame({K.K_x, K.K_RIGHT})
                for _ in range(40):
                    r.frame(())
                continue
            _hold(r, {K.K_LEFT}, 24, lambda: r.pos()[0] < 34)
            for i in range(60 + 40):                              # the full charge breaks a bar with every dash, 24 frames only every second time
                r.frame({K.K_z, K.K_RIGHT} if i < 60 else {K.K_RIGHT})
            for _ in range(12):
                r.frame(())
            continue
        elif _deck_sig(r) == (64, 56):                                # arena 141: up through the lamps on the left, right through five bars, down, left into the engine
            x, y = r.pos()
            sc = RealScene(r)
            if sc.plane[20 * sc.W + 52] == 8:                     # ring 156: the upper corridor is a dead end (wall at (416,160)); down, right through the five bars at y 328-390, up, left into the engine
                leg = (K.K_RIGHT if x < 100 and y < 320 else K.K_DOWN if x < 200 and y < 345 else K.K_RIGHT if x < 385 and y > 320 else K.K_UP if y > 246 else K.K_LEFT)
            elif x < 100:
                leg = K.K_RIGHT
            elif x < 200 and y > 125:
                leg = K.K_UP
            else:
                leg = K.K_RIGHT if y < 160 and x < 385 else K.K_DOWN if x >= 340 and y < 212 else K.K_LEFT
            back = {K.K_RIGHT: K.K_LEFT, K.K_LEFT: K.K_RIGHT, K.K_DOWN: K.K_UP, K.K_UP: K.K_DOWN}[leg]
            if _tank_load(r):
                for _ in range(3):
                    r.frame({K.K_x, leg})
                for _ in range(20):
                    r.frame(())
            if x > 200 and leg != K.K_DOWN:
                _hold(r, {back}, 16, lambda: r.pos()[0] < 34)
            for i in range(60 + 34):
                r.frame({K.K_z, leg} if i < 60 else {leg})
            for _ in range(10):
                r.frame(())
            if n % 3 == 2:
                run.say("engine room 64x56", r.pos(), "hearts", _actor_pos(r, 0)[3])
            continue
        elif _deck_sig(r) == (64, 44):                                # Duckles: bars and lamps to the right, round the corner down, back left to the engine
            x, y = r.pos()
            leg = K.K_RIGHT if y < 160 and x < 420 else K.K_DOWN if y < 235 else K.K_LEFT
            back = {K.K_RIGHT: K.K_LEFT, K.K_LEFT: K.K_RIGHT, K.K_DOWN: K.K_UP}[leg]
            if _tank_carried(r):
                for _ in range(3):
                    r.frame({K.K_x, leg})
                for _ in range(20):
                    r.frame(())
            _hold(r, {back}, 16, lambda: r.pos()[0] < 34)
            for i in range(60 + 34):
                r.frame({K.K_z, leg} if i < 60 else {leg})
            for _ in range(10):
                r.frame(())
            if n % 3 == 2:
                run.say("Duckles' engine room", r.pos(), "hearts", _actor_pos(r, 0)[3])
            continue
        elif _deck_sig(r) == (44, 36) and _smash_heart(run):
            continue
        elif _deck_sig(r) != (44, 36) or n >= 12:
            run.say("engine loop ends, dash", n, _deck_sig(r), r.pos())
            break
        _dash(r, K.K_RIGHT, 24, 30)
    run.say("engine gone", _deck_sig(r), "own HP", u.read_short(TANK_HP))
    for _ in range(4):
        story_control(run, "after the tank battle", limit=6000, skip=600, every=120)
        if _deck_sig(r) != (128, 24):
            break
    run.checkpoint("tank_beaten")
    # won: back in the ring the battle was started from. A lost battle ends at home in bed (32, 56), gold halved
    return _in_ring(r)


def _press(r, keys, gap=36):
    for k in keys:
        for _ in range(4):
            r.frame({k})
        for _ in range(gap):
            r.frame(())


def phase_workshop(run):
    """After Websy: the chest in the yard holds a slime (dash), results, home to Ducktor Cid's workshop (room 8); his ammo menu (Rocket's state 29): 'Leave it to me' fills the tank, Quit, out."""
    r = run.real
    K = pygame
    D, A, B = K.K_DOWN, K.K_z, K.K_x
    _goto(run, 395, 116)
    _dash(r, K.K_RIGHT)
    for _ in range(9000):
        if _room_id(r) == 8 and _actor_pos(r, 0)[2] == 29:
            break
        r.frame({A} if r.f % 24 < 3 else set())
    for _ in range(700):                                          # his menu opens in 'Add ammo'
        r.frame({A} if r.f % 24 < 3 else set())
    _press(r, (), 0)
    _shot_wait(run, 60)
    _press(r, (B, D, D, A))
    _shot_wait(run, 60)
    _press(r, (A,))                                               # recommend: yes
    _shot_wait(run, 420)
    _press(r, (D, D, D, D, A))
    _shot_wait(run, 60)
    _press(r, (A,))                                               # happy: yes
    for _ in range(320):
        r.frame({A} if r.f % 24 < 3 and _actor_pos(r, 0)[2] == 157 and r.f % 48 < 24 else set())
    _shot_wait(run, 60)
    _press(r, (D, A))                                             # anything else: Quit
    ok = story_control(run, "workshop", limit=3000, skip=100, every=60)
    run.checkpoint("workshop")
    return ok


TANK_HP, FOE_HP = 0x0213B3FC, 0x0213B574      # tank battle: own / enemy HP (u16; maximum in the next u16)


AMMO = range(30, 52)                             # actor slots of the ammo in a tank battle, whatever its class: 30-39 ours, 42-51 the enemy's


def _tank_ammo(r, room):
    """Ammo (state 0) lying on deck `room` (actor byte 0x3e = room): [(slot, x, y)]."""
    u = r.emu.memory.unsigned
    return [(k, x, y) for k, x, y, c, st in _actors(r) if k in AMMO and st == 0 and u.read_byte(0x2143b20 + k * 0x11c + 0x3e) == room]


def _burning(r, room):
    """Rounds on deck `room` with a flame on them (projectile type 50 sits right on the round): touching one costs half a heart. [(x, y)]"""
    b, fire = bytes(r.emu.memory.unsigned[PROJECTILES:PROJECTILES + 80 * 0x74]), []
    for k in range(80):
        if b[k * 0x74 + 0x54] == 50:
            fire.append(tuple(v / 256.0 for v in struct.unpack_from("<ii", b, k * 0x74)))
    return [(x, y) for _, x, y in _tank_ammo(r, room) if any(abs(x - a) < 14 and abs(y - b) < 14 for a, b in fire)]


def _tank_carried(r):
    """Ammo on Rocket's own head: raiders carry some about too (same state 138), in any room."""
    u, me, room = r.emu.memory.unsigned, r.pos(), _room_id(r)
    return [k for k, x, y, c, st in _actors(r) if k in AMMO and st == 138 and u.read_byte(0x2143b20 + k * 0x11c + 0x3e) == room and abs(x - me[0]) < 20 and abs(y - me[1]) < 60]


def _tank_load(r):
    """How many places of the pile (3) are taken, by ammo or by one of the crew who landed on his head: with a full pile no dash picks up anything."""
    u, me, room = r.emu.memory.unsigned, r.pos(), _room_id(r)
    return sum(1 for k, x, y, c, st in _actors(r) if k and st == 138 and u.read_byte(0x2143b20 + k * 0x11c + 0x3e) == room and abs(x - me[0]) < 20 and abs(y - me[1]) < 60)


DASH_REACH, CATCH = 76, 70


_deck = {}


def _deck_path(r, goal, shut=()):
    """8-px grid path (8 directions, no corner cutting) on the tank deck Rocket is on; the decks never change, so what is solid is remembered."""
    import heapq
    key = _room_id(r)
    if key not in _deck:
        _deck[key] = (RealScene(r), {})
    sc, seen = _deck[key]

    def free(c):
        if c not in seen:
            # the bulkhead between the door and the lower deck slides open (his: after 20 dashes), so its doorway counts as free
            seen[c] = not sc.solid(c[0] * 8 + 4, c[1] * 8 + 4) or ((sc.W, sc.H) == (118, 64) and 36 < c[1] < 46 and (13 < c[0] < 20 or 97 < c[0] < 104))
        return seen[c] and c not in shut
    me = r.pos()
    a, b = (int(me[0] // 8), int(me[1] // 8)), (int(goal[0] // 8), int(goal[1] // 8))
    cost, back, heap = {a: 0}, {}, [(0, a)]
    while heap:
        _, c = heapq.heappop(heap)
        if c == b:
            break
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                n = (c[0] + dx, c[1] + dy)
                if n == c or not (free(n) or n == b) or (dx and dy and not (free((c[0] + dx, c[1])) and free((c[0], c[1] + dy)))):
                    continue
                g = cost[c] + (1.25 if dx and dy else 1) + 0.6 * sum(not free((n[0] + i, n[1] + j)) for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                if g < cost.get(n, 1e9):
                    cost[n], back[n] = g, c
                    heapq.heappush(heap, (g + max(abs(n[0] - b[0]), abs(n[1] - b[1])), n))
    if b not in cost:
        return None
    path = [b]
    while path[-1] != a:
        path.append(back[path[-1]])
    return [(c[0] * 8 + 4.0, c[1] * 8 + 4.0) for c in reversed(path[1:-1])] + [(float(goal[0]), float(goal[1]))]


def _tank_walk(run, x, y, radius=4.0, limit=500):
    """Walk on a tank deck without the pauses of _goto (which re-plans every 100 frames): ~1.5 px a frame."""
    r = run.real
    room, f0, still, last, path, shut = _room_id(r), r.f, 0, None, None, set()
    while r.f - f0 < limit:
        me = r.pos()
        if abs(me[0] - x) + abs(me[1] - y) <= radius:
            return True
        if _room_id(r) != room or _actor_pos(r, 0)[2] not in (0, 2, 138):
            return False
        if path is None:
            hot = {(int(a // 8) + i, int(b // 8) + j) for a, b in _burning(r, room) for i in range(-2, 3) for j in range(-2, 3)}
            path = (_deck_path(r, (x, y), shut | hot) if hot else None) or _deck_path(r, (x, y), shut)
            if path is None:
                break
        while len(path) > 1 and abs(path[0][0] - me[0]) < 6 and abs(path[0][1] - me[1]) < 6:
            path.pop(0)
        dx, dy = path[0][0] - me[0], path[0][1] - me[1]
        near = 1.5 if len(path) == 1 else 3
        r.frame(({pygame.K_RIGHT} if dx > near else {pygame.K_LEFT} if dx < -near else set()) | ({pygame.K_DOWN} if dy > near else {pygame.K_UP} if dy < -near else set()))
        still = still + 1 if last and abs(last[0] - me[0]) + abs(last[1] - me[1]) < 0.3 else 0
        last = me
        if still > 12:                                            # caught on a corner: plan again from here, the old way if that does not help
            shut.add((int(path[0][0] // 8), int(path[0][1] // 8)))
            path, still = None, 0
            if r.f - f0 > 200 and len(shut) > 6:
                break
    if mapsig(r) != (118, 64) or room == 31:
        return _goto(run, x, y, radius=radius, patience=1)
    return False


def _dash_into(run, x, y):
    """Charged dash through (x, y) from the nearest free cell on a clear line 44 to DASH_REACH px away."""
    r = run.real
    sc, me, best = RealScene(r), r.pos(), None
    hot = _burning(r, _room_id(r))
    for key, dx, dy in ((pygame.K_RIGHT, 1, 0), (pygame.K_LEFT, -1, 0), (pygame.K_DOWN, 0, 1), (pygame.K_UP, 0, -1)):
        for far in range(12, DASH_REACH + 9, 8):
            if sc.solid(x - dx * far, y - dy * far) or any(abs(x - dx * far - a) < 22 and abs(y - dy * far - b) < 22 for a, b in hot):
                break
            back = far - 8                                        # a free cell behind him
            if back < 44:
                continue
            d = abs(x - dx * back - me[0]) + abs(y - dy * back - me[1])
            if best is None or d < best[0]:
                best = (d, key, x - dx * back, y - dy * back)
    if best is None or not _tank_walk(run, best[2], best[3], radius=6.0):
        return False
    for _ in range(24):
        r.frame({pygame.K_z, best[1]})
    n = len(_tank_carried(r))
    for i in range(50):                                           # until it is caught or the dash is over
        r.frame({best[1]} if i < 16 else set())
        if len(_tank_carried(r)) > n and i > 12:
            break
    for _ in range(CATCH):                                        # knocked up (state 128) but not on his head yet: under it until it comes down
        me = r.pos()
        up = [a for a in _actors(r) if a[0] in AMMO and a[4] == 128 and abs(a[1] - me[0]) < 60 and abs(a[2] - me[1]) < 60]
        if not up:
            break
        a = min(up, key=lambda a: abs(a[1] - me[0]) + abs(a[2] - me[1]))
        keys = set()
        if abs(a[1] - me[0]) > 3:
            keys.add(pygame.K_RIGHT if a[1] > me[0] else pygame.K_LEFT)
        if abs(a[2] - me[1]) > 3:
            keys.add(pygame.K_DOWN if a[2] > me[1] else pygame.K_UP)
        r.frame(keys)
    return True


def _bulkhead_dash(run):
    """One dash at the bulkhead behind the enemy's door (x 136): 20 frames of charge from 10 px away."""
    r = run.real
    K = pygame
    if r.pos()[0] < 60:
        _tank_walk(run, 92.0, 330.0, radius=6.0)
    _hold(r, {K.K_LEFT}, 30, lambda: r.pos()[0] <= 100 and _actor_pos(r, 0)[2] in (0, 2))
    for i in range(80):
        r.frame({K.K_z, K.K_RIGHT} if i < 20 else {K.K_RIGHT} if i < 28 else {K.K_LEFT})
        if i > 28 and _actor_pos(r, 0)[2] in (0, 1, 2):
            break


def _raid_launch(run):
    """Rocket himself into the upper cannon (205,150): RIGHT, then A too; he lands on the field between the tanks."""
    r = run.real
    K = pygame
    room = _room_id(r)
    for _ in range(8):
        if abs(r.pos()[0] - 205) + abs(r.pos()[1] - 150) > 10 and not _tank_walk(run, 205.0, 150.0):
            if _room_id(r) != room:
                return False
            r.frame(())
            continue
        for keys, n in (({K.K_RIGHT}, 20), ({K.K_z, K.K_RIGHT}, 20), ({K.K_RIGHT}, 40)):
            for _ in range(n):
                r.frame(keys)
        if _actor_pos(r, 0)[2] not in (0, 1, 2, 5, 6, 8, 128, 138):
            break
    else:
        return False
    for _ in range(1500):
        if _room_id(r) != room and _actor_pos(r, 0)[2] in (0, 2):
            return True
        if _room_id(r) == room and _actor_pos(r, 0)[2] in (0, 2):
            return False
        r.frame(())
    return False


def phase_tank_raid(run, limit=60000, up=None, down=None, load=3, gap=6, swords=16, hearts=3, most=99):
    """Tank battle with the enemy's own ammo: shot over to his tank, three of his swords from his gun deck onto the head, out of his door, home, into the cannon. His ammo does 28 damage, a boulder 3."""
    up, down = up or OURS[0], down or OURS[1]
    r = run.real
    u = r.emu.memory.unsigned
    K = pygame
    f0, shots, hp, raids, bad, still, guns = r.f, 0, None, 0, {}, 0, ((205.0, 150.0, 20), (215.0, 190.0, 30))
    mine = lambda: _room_id(r) in (up, down)
    byte = lambda k: u.read_byte(0x2143b20 + k * 0x11c + 0x3e)

    def leave(key, n):
        room = _room_id(r)
        _hold(r, key, n, lambda: _room_id(r) != room)
        for _ in range(12):
            r.frame(())
        return _room_id(r) != room
    while r.f - f0 < limit and u.read_short(FOE_HP) > 0:
        room, st, sig = _room_id(r), _actor_pos(r, 0)[2], _deck_sig(r)
        now = (u.read_short(TANK_HP), u.read_short(FOE_HP))
        if now != hp:
            if hp is None or abs(sum(now) - sum(hp)) > 2:
                run.say("raid: own %d enemy %d, raids %d, shots %d, frame %d" % (now + (raids, shots, r.f - f0)))
            hp = now
        if st in (23, 26, 117) or sig not in ((118, 64), (48, 44), (44, 36), (128, 24)):
            run.say("raid: lost", st, sig)
            break
        if st not in (0, 2, 138):
            r.frame(())
            continue
        got = _tank_carried(r)
        if not got and any(k and k not in AMMO and q == 138 and byte(k) == room and abs(x - r.pos()[0]) < 6 and abs(y - r.pos()[1]) < 12 for k, x, y, c, q in _actors(r)):
            for keys, n in (({K.K_x}, 3), ((), 30)):              # one of the crew has landed on his head, with him he gets through no bulkhead
                for _ in range(n):
                    r.frame(keys)
            continue
        if sig == (128, 24):                                       # the field: over to him with empty hands, home with a load
            x, y = r.pos()                                         # the ramps end at y 90-130; the shot lands anywhere, also at the upper edge (y 18), where the tank's side stops him
            _hold(r, ({K.K_LEFT} if got else {K.K_RIGHT}) | ({K.K_UP} if y > 100 else {K.K_DOWN} if y < 88 and (x < 840 or got) else set()), 30, lambda: _deck_sig(r) != sig)
            if _deck_sig(r) == sig and y < 88 and x >= 840 and not got:
                _goto(run, 800, 105, patience=2)
        elif mine() and room == up and got:
            x, y, n = guns[shots % 2]
            _tank_walk(run, x, y)
            for _ in range(n):
                r.frame({K.K_RIGHT})
            run.say("raid: firing classes", [c for k, _, _, c, _ in _actors(r) if k in got], "at", u.read_short(FOE_HP))
            while _tank_carried(r) and u.read_short(FOE_HP) > 0:
                k = len(_tank_carried(r))
                for _ in range(3):
                    r.frame({K.K_x})
                for _ in range(gap):
                    r.frame(())
                if len(_tank_carried(r)) >= k:
                    break
                shots += 1
        elif mine() and room == up and (_actor_pos(r, 0)[3] <= hearts or raids >= most):
            run.say("raid: only", _actor_pos(r, 0)[3], "half hearts left,", raids, "raids, loading at home from here on")
            phase_tank_battle(run, limit=limit - (r.f - f0), up=up, down=down, gap=gap, bombs=80)
            break
        elif mine() and room == up:
            raids += _raid_launch(run)
        elif mine():
            if not (632 < r.pos()[0] < 676 and r.pos()[1] < 210):
                _tank_walk(run, 654.0, 196.0, radius=8.0)
            leave({K.K_UP}, 200)
        elif sig == (118, 64):                                     # his lower deck mirrors ours: stairs (285,196), door on the left
            if got:
                _tank_walk(run, 24.0, 330.0, radius=8.0)
                leave({K.K_LEFT}, 100)
            elif r.pos()[0] < 130 and any(k and c == 40 and byte(k) == room and x < 200 and _actor_pos(r, k)[3] > 0 for k, x, y, c, _ in _actors(r)):
                # the bulkhead behind his door takes 20 dashes (once in a battle): 20 frames of charge from 10 px away, 61 frames a dash
                _bulkhead_dash(run)
            else:
                _tank_walk(run, *_stairs(r), radius=8.0)
                leave({K.K_UP}, 200)
        elif sig == (48, 44):                                      # his gun deck
            here = [a for a in _tank_ammo(r, room) if bad.get(a, 0) < 2]
            if _tank_load(r) < load and here:
                still = 0
                me = r.pos()
                best = {k for k, x, y, c, _ in _actors(r) if c == swords or (k > 41 and c != 30)}
                a = min(here, key=lambda a: abs(a[1] - me[0]) + abs(a[2] - me[1]) - 150 * (a[0] in best))
                _dash_into(run, a[1], a[2])
                if len(_tank_carried(r)) <= len(got):
                    bad[a] = bad.get(a, 0) + 1
            elif (got and _tank_load(r) >= load) or (got and still > 200):
                _tank_walk(run, 226.0, 280.0, radius=8.0)
                leave({K.K_DOWN}, 200)
                bad.clear()
            else:
                still += 1
                if still % 100 == 0:
                    bad.clear()
                r.frame(())
        else:
            r.frame(())
    run.say("raid over: own %d enemy %d, %d raids, %d shots, %d frames" % (u.read_short(TANK_HP), u.read_short(FOE_HP), raids, shots, r.f - f0))
    return u.read_short(FOE_HP) == 0


def _sidestep(run, k, room):
    """Actor `k` takes aim (state 2, ~40 frames), starts (3) and dashes (4, 5): out of his line, at right angles to it, until it is over."""
    r = run.real
    K = pygame
    sc = RealScene(r)
    for _ in range(130):
        x, y, st = _actor_pos(r, k)[:3]
        if st not in (2, 3, 4, 5) or _room_id(r) != room or _actor_pos(r, 0)[2] not in (0, 2):
            return
        px, py = r.pos()
        dx, dy = px - x, py - y
        if abs(dx) > abs(dy):
            ways = [((K.K_DOWN,), 0, 1), ((K.K_UP,), 0, -1)][::1 if dy >= 0 else -1]
        else:
            ways = [((K.K_RIGHT,), 1, 0), ((K.K_LEFT,), -1, 0)][::1 if dx >= 0 else -1]
        ways = [w for w in ways if not any(sc.solid(px + w[1] * q, py + w[2] * q) for q in (8, 16, 24)) and (mapsig(r) != (48, 44) or py + w[2] * 24 < 262 and not (w[1] < 0 and px < 225))] or ways[:1]
        r.frame(set(ways[0][0]) if min(abs(dx), abs(dy)) < 44 else set())


def _strike(run, k, room, home=False, reach=62):
    """One quick dash at a moving opponent on a tank deck: only when he stands in line, let go early when he starts to charge himself; what flies up is caught."""
    r = run.real
    K = pygame
    x, y = r.pos()
    ax, ay = _actor_pos(r, k)[:2]
    dx, dy = ax - x, ay - y
    gun = lambda px, py: not home and px < 275 and 132 < py < 208              # a dash to the left from here ends in one of his cannons, (179,150) or (169,190), and they fire him
    if min(abs(dx), abs(dy)) > 12 or max(abs(dx), abs(dy)) > reach or (abs(dx) > abs(dy) and dx < 0 and gun(x, y)) or (abs(dx) > abs(dy) and dx > 0 and home and mapsig(r) == (48, 44) and x > 100 and 132 < y < 208):
        sc = RealScene(r)
        spots = []
        for a, b in ((-1, 0), (1, 0), (0, 1), (0, -1)):
            if (home or ay + b * 48 < 262 and ax + a * 48 < 325) and not (a > 0 and gun(ax + a * 48, ay)) and not any(sc.solid(ax + a * q, ay + b * q) for q in (16, 24, 32, 40, 48, 56)):
                spots.append((ax + a * 48, ay + b * 48))
        if not spots:
            n = r.f
            if home:
                _tank_walk(run, ax + (48 if x > ax else -48), ay, radius=5.0, limit=24)
            if r.f == n:
                r.frame(())
            return
        n = r.f
        _tank_walk(run, *min(spots, key=lambda q: abs(q[0] - x) + abs(q[1] - y)), radius=5.0, limit=24)
        if r.f == n:                                              # there already, he has to come into line himself
            r.frame(())
        return
    key = (K.K_RIGHT if dx > 0 else K.K_LEFT) if abs(dx) > abs(dy) else (K.K_DOWN if dy > 0 else K.K_UP)
    for i in range(24):
        r.frame({K.K_z, key})
        if i > 8 and _actor_pos(r, k)[2] in (2, 3, 4, 5) or _actor_pos(r, 0)[2] not in (0, 1, 2):
            break
    _hold(r, {key}, 34, lambda: _actor_pos(r, k)[2] in (128, 138) or _room_id(r) != room)
    for _ in range(3):
        if _room_id(r) != room or _actor_pos(r, k)[2] != 128:
            break
        _under(run, k)
        _hold(r, set(), 12, lambda: _actor_pos(r, k)[2] in (128, 138))


def _dodge_stones(run, room, reach=66):
    """Gargoyles that are about to jump (7), in the air (8) or landing (9) near Rocket: a step to where all of them are farthest. True when he moved."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    x, y = r.pos()
    stones = [_actor_pos(r, k) for k in CREW if _type(r, k) == STONE and u.read_byte(0x2143b20 + k * 0x11c + 0x3e) == room]
    if not any(q[2] in (7, 8, 9) and math.hypot(q[0] - x, q[1] - y) < reach for q in stones):
        return False
    floor, best = _floor(r)[2], None
    danger = [q for q in stones if q[2] in (7, 8, 9)]
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            if (a or b) and all((int(x + a * d) // 8, int(y + b * d) // 8) in floor for d in (10, 20, 30)) and y + b * 24 < 268 and x + a * 24 < 335:
                v = min(math.hypot(q[0] - x - a * 30, q[1] - y - b * 30) for q in danger)
                if best is None or v > best[0]:
                    best = (v, a, b)
    if best is None:
        return False
    keys = ({K.K_LEFT} if best[1] < 0 else {K.K_RIGHT} if best[1] else set()) | ({K.K_UP} if best[2] < 0 else {K.K_DOWN} if best[2] else set())
    _hold(r, keys, 4, lambda: _room_id(r) != room)
    return True


def phase_tank_harass(run, limit=90000, up=None, down=None, hearts=0):
    """Tank battle against a tank with a crew of one or two (Slival loads everything himself): Rocket has himself shot over, goes to his gun deck and dashes at whoever works there, again and again. Nobody
    loads, the own tank keeps its HP, and the own crew fires in peace, ~14 HP in 1,000 frames. With `hearts` left (half ones) he gives up; phase_tank_battle takes him home from there."""
    up, down = up or OURS[0], down or OURS[1]
    r = run.real
    u = r.emu.memory.unsigned
    K = pygame
    byte = lambda k: u.read_byte(0x2143b20 + k * 0x11c + 0x3e)
    f0, t0, launches, shot = r.f, 0, 0, 0
    while r.f - f0 < limit and u.read_short(FOE_HP) > 0:
        room, st, sig = _room_id(r), _actor_pos(r, 0)[2], _deck_sig(r)
        if r.f - f0 >= t0:
            t0 = r.f - f0 + 4000
            run.say("harass: own %d enemy %d, hearts %d, room %d, frame %d," % (u.read_short(TANK_HP), u.read_short(FOE_HP), _actor_pos(r, 0)[3], room, r.f - f0), "fired him off", shot)
        if st in (23, 26, 117) or sig not in ((118, 64), (48, 44), (128, 24)) and st != 157:
            break
        if hearts and _actor_pos(r, 0)[3] <= hearts:
            break
        if st not in (0, 2):
            r.frame(())
            continue
        if room == up:                                            # home: into the upper cannon
            if _tank_load(r):
                _hold(r, {K.K_x}, 3, lambda: False)
                _hold(r, set(), 30, lambda: False)
                continue
            launches += _raid_launch(run)
            continue
        if room == down:
            if not (632 < r.pos()[0] < 676 and r.pos()[1] < 210):
                _tank_walk(run, 654.0, 196.0, radius=8.0)
            _hold(r, {K.K_UP}, 200, lambda: _room_id(r) != room)
            _hold(r, set(), 12, lambda: False)
            continue
        if sig == (128, 24):                                      # the field, over to him
            x, y = r.pos()
            _hold(r, {K.K_RIGHT} | ({K.K_UP} if y > 100 else {K.K_DOWN} if y < 88 and x < 840 else set()), 30, lambda: _deck_sig(r) != sig)
            if _deck_sig(r) == sig and y < 88 and x >= 840:
                _goto(run, 800, 105, patience=2)
            continue
        foes = [k for k in CREW if _type(r, k) not in (0, STONE) and byte(k) == room and _actor_pos(r, k)[3] > 0]
        if sig == (48, 44) and _dodge_stones(run, room):
            continue
        if not foes:                                              # the gargoyles load too: the one with ammo on its head gets a push, it drops it
            foes = [k for k in CREW if _type(r, k) == STONE and byte(k) == room and _actor_pos(r, k)[2] in (0, 7, 222) and _actor_pos(r, k)[1] < 222
                    and any(q in AMMO and w == 138 and abs(a - _actor_pos(r, k)[0]) < 8 and abs(b - _actor_pos(r, k)[1]) < 14 for q, a, b, c, w in _actors(r))]
        held = [k for k in _pile(run) if k in foes]
        if sig == (118, 64):                                      # his lower deck
            if r.pos()[0] < 130 and any(k and c == 40 and byte(k) == room and x < 200 and _actor_pos(r, k)[3] > 0 for k, x, y, c, _ in _actors(r)):
                _bulkhead_dash(run)
            else:
                _tank_walk(run, *_stairs(r), radius=8.0)
                _hold(r, {K.K_UP}, 200, lambda: _room_id(r) != room)
                _hold(r, set(), 12, lambda: False)
            continue
        free = [k for k in foes if k not in held and _actor_pos(r, k)[2] not in (128, 138)]
        door = [k for k in free if _actor_pos(r, k)[1] > 222]
        if held:                                                  # into his own cannon with him: shot over the field he is away for 2,000-3,600 frames
            x, y, n = min(((179.0, 150.0, 20), (169.0, 190.0, 30)), key=lambda q: abs(q[0] - r.pos()[0]) + abs(q[1] - r.pos()[1]))
            t = r.f
            if _tank_walk(run, x, y, radius=6.0, limit=160) and held[0] in _pile(run):
                for _ in range(n):
                    r.frame({K.K_LEFT})
                    if held[0] not in _pile(run):
                        break
                while _pile(run) and _actor_pos(r, 0)[2] in (0, 2):
                    m = len(_pile(run))
                    _hold(r, {K.K_x}, 3, lambda: False)
                    _hold(r, set(), 6, lambda: False)
                    if len(_pile(run)) >= m:
                        break
                _hold(r, {K.K_RIGHT}, 40, lambda: False)
                shot += _actor_pos(r, held[0])[2] in (193, 194, 197) or byte(held[0]) != room
            if r.f == t:
                r.frame(())
            continue
        if door and not held:                                     # fresh from the stairs he hits at once: keep well away until he goes to work
            x, y = r.pos()
            ex, ey = _actor_pos(r, door[0])[:2]
            if _actor_pos(r, door[0])[2] in (2, 3, 4, 5):
                _sidestep(run, door[0], room)
            if _pile(run):
                _hold(r, {K.K_x}, 3, lambda: False)
            elif abs(ex - x) + abs(ey - y) < 120 or y > 190:
                _tank_walk(run, 215.0 if ex > 215 else 290.0, 112.0, radius=10.0, limit=16)
            r.frame(())
            continue
        if free and not held and _pile(run):                      # ammo or one of the own crew on his head: off with it
            _hold(r, {K.K_x}, 3, lambda: False)
            _hold(r, set(), 40, lambda: False)
        elif free and not held:
            me = r.pos()
            busy = [k for k in free if _actor_pos(r, k)[2] in (3, 4, 5) or _actor_pos(r, k)[2] == 2 and
                    (max(abs(_actor_pos(r, k)[0] - me[0]), abs(_actor_pos(r, k)[1] - me[1])) > 62 or min(abs(_actor_pos(r, k)[0] - me[0]), abs(_actor_pos(r, k)[1] - me[1])) > 12)]
            if busy:
                _sidestep(run, busy[0], room)
                r.frame(())
                continue
            _strike(run, min(free, key=lambda k: abs(_actor_pos(r, k)[0] - me[0]) + abs(_actor_pos(r, k)[1] - me[1])), room)
        elif r.pos()[1] > 215 or r.pos()[0] > 300:                 # away from the stairs and the side door
            _tank_walk(run, 230.0, 170.0, radius=10.0, limit=120)
        else:
            r.frame(())
    run.say("harass over: own %d enemy %d, hearts %d, %d launches, %d frames" % (u.read_short(TANK_HP), u.read_short(FOE_HP), _actor_pos(r, 0)[3], launches, r.f - f0))
    return u.read_short(FOE_HP) == 0


CREW = (1, 2, 3, 4, 5, 6, 7, 11, 12, 13, 14)      # slots of the enemy's people; 8-10 are Rocket's own crew
STONE = 52              # gargoyles (Arm Arnie's crew): a dash only pushes them; they hop ~50 px in 250 frames, so in the storm he simply outruns them
OURS = [32, 31]          # gun deck and lower deck of the own tank (engine room: lower deck - 1); in the last battle 128, 127
FIELD = (18, 6, 8, 20, 10, 12, 14, 16)     # the battlefield: room 18, on the Flying Clawtress room 6 (elsewhere 6 is Rocket's house), in front of its bridge room 8
DECKS = {10: (128, 24), 12: (128, 24), 14: (128, 24), 16: (128, 24), 31: (118, 64), 32: (48, 44), 118: (118, 64), 119: (48, 44), 148: (118, 64), 149: (48, 44), 70: (118, 64), 71: (48, 44), 166: (118, 64), 167: (48, 44), 127: (118, 64), 128: (48, 44), 160: (118, 64), 161: (48, 44)}


def _deck_sig(r):
    """Size of the map Rocket stands on in a tank battle. The map word alone lies: during the cuts of the battle it shows the maps of other places for single frames."""
    room = _room_id(r)
    return DECKS.get(room) or (mapsig(r) if room != 6 or mapsig(r) == (32, 56) else (128, 24))


def _in_ring(r):
    """Back in the ring a tank battle was started from = won (a lost one ends at home in bed). The room number alone lies here: 148 is Slival's ring in the Backwoods and a deck, too."""
    rings = ((64, 26), (60, 26), (96, 46), (52, 56), (64, 36))
    return _deck_sig(r) in rings or mapsig(r) in rings and _actor_pos(r, 0)[2] in (0, 2, 157) and _room_id(r) != 6


def _shove_stone(run, k, room, away=1):
    """One push for the gargoyle in slot k. Its round: 0 walks (60 frames), 7 winds up (61), 8 jumps (49), 9 lands (15), 10 rests (61). Only in 0 and 7 a dash moves it, 66 px the way Rocket dashes;
    away = 1: to the right, off our engine. In 8 and 9 he keeps out of its reach."""
    r = run.real
    K = pygame
    x, y = r.pos()
    ax, ay, st, _ = _actor_pos(r, k)
    seen = getattr(run, "stone", {})
    if seen.get(k, (None, 0))[0] != st:
        seen[k] = (st, r.f)
    run.stone = seen
    age = r.f - seen[k][1]
    floor = _floor(r)[2]
    stand = next(((ax - away * d, ay + e) for d, e in ((46, 0), (38, 0), (46, 8), (46, -8), (34, 0)) if (int(ax - away * d) // 8, int(ay + e) // 8) in floor), None)
    ready = st == 0 or st == 7 and age < 28 or st == 10 and age > 34
    if stand is None:                                             # it stands at the wall: from above or below
        stand = min(((ax, ay + 46), (ax, ay - 46)), key=lambda q: ((int(q[0]) // 8, int(q[1]) // 8) not in floor, abs(q[1] - y)))
    if st in (8, 9) and abs(ax - x) + abs(ay - y) < 80:
        _hold(r, {K.K_LEFT if x < ax else K.K_RIGHT} | ({K.K_UP} if y < ay else {K.K_DOWN}), 6, lambda: False)
        return
    if abs(x - stand[0]) > 9 or abs(y - stand[1]) > 7:
        keys = set()
        if abs(y - ay) < 26 and (x - ax) * away > -20 and abs(stand[0] - x) > 9 and abs(ay - stand[1]) < 20:      # on the wrong side: round it
            keys.add(K.K_UP if (int(x) // 8, int(ay - 34) // 8) in floor and (y <= ay or (int(x) // 8, int(ay + 34) // 8) not in floor) else K.K_DOWN)
        else:
            if abs(stand[0] - x) > 3:
                keys.add(K.K_RIGHT if stand[0] > x else K.K_LEFT)
            if abs(stand[1] - y) > 3 and ((x - ax) * away < -24 or abs(y - ay) < 20):
                keys.add(K.K_DOWN if stand[1] > y else K.K_UP)
        _hold(r, keys, 4, lambda: _room_id(r) != room)
        return
    if not ready:
        r.frame(())
        return
    key = (K.K_RIGHT if ax > x else K.K_LEFT) if abs(ax - x) > abs(ay - y) else (K.K_DOWN if ay > y else K.K_UP)
    for _ in range(20):
        r.frame({K.K_z, key})
    _hold(r, {key}, 24, lambda: _actor_pos(r, k)[2] == 12)
    _hold(r, set(), 40, lambda: _actor_pos(r, 0)[2] in (0, 2))


def _stones_out(run, up=None, down=None, limit=12000, safe=400):
    """His tank is at 0 HP and stays there: before the run to his engine all gargoyles are pushed out of ours (room 30, heart at the left end). True when none is nearer than x = `safe`."""
    up, down = up or OURS[0], down or OURS[1]
    r = run.real
    u = r.emu.memory.unsigned
    K = pygame
    byte = lambda k: u.read_byte(0x2143b20 + k * 0x11c + 0x3e)
    f, engine = r.f, down - 1
    while r.f - f < limit:
        st, room, t = _actor_pos(r, 0)[2], _room_id(r), r.f
        if st in (23, 26, 117, 30) or room in FIELD:
            return False
        if room not in (up, down, engine) or u.read_short(TANK_HP) > 0:
            return True
        stones = [k for k in CREW if _type(r, k) == STONE and byte(k) == engine and _actor_pos(r, k)[0] < safe]
        other = [k for k in CREW if _type(r, k) not in (0, STONE) and byte(k) == engine and _actor_pos(r, k)[3] > 0]
        if not stones and not other:
            run.say("engine room clear after", r.f - f, [(byte(k), round(_actor_pos(r, k)[0])) for k in CREW if _type(r, k)])
            return True
        if st not in (0, 2, 138):
            r.frame({K.K_z} if st == 157 and r.f % 24 < 3 else set())
        elif _pile(run):
            _hold(r, {K.K_x}, 3, lambda: False)
            _hold(r, set(), 12, lambda: False)
        elif room == engine:
            if other:
                _strike_home(run, other[0], room)
            else:
                _shove_stone(run, min(stones, key=lambda k: _actor_pos(r, k)[0]), room)
        elif room == down:
            if _tank_walk(run, 60.0, 275.0, radius=8.0, limit=200):
                _hold(r, {K.K_LEFT}, 60, lambda: _room_id(r) != room)
        elif room == up:
            _tank_walk(run, 158.0, 280.0)
            _hold(r, {K.K_DOWN}, 200, lambda: _room_id(r) != room)
            _hold(r, set(), 12, lambda: False)
        if r.f == t:
            r.frame(())
    return False


def _guard_engine(run, up, down):
    """With the own tank at 0 HP the enemy stops shooting and comes to smash the engine (door at the left end of the lower deck); one raider at a time. Wait for him before it and dash at him until he is
    beaten. True while there is something to do; False = nobody in the tank, go on loading."""
    r = run.real
    u = r.emu.memory.unsigned
    byte = lambda k: u.read_byte(0x2143b20 + k * 0x11c + 0x3e)
    engine = down - 1                                             # room 30
    coming = lambda k: byte(k) in FIELD and _actor_pos(r, k)[0] < 640 and _actor_pos(r, k)[2] in (0, 1, 2, 142) and u.read_short(TANK_HP) == 0
    foes = [k for k in CREW if _type(r, k) and (byte(k) in (up, down, engine) or coming(k)) and _actor_pos(r, k)[3] > 0 and _actor_pos(r, k)[2] != 157]
    if any(_type(r, k) == STONE for k in foes):
        if u.read_short(TANK_HP) > 0:                             # the engine is safe as long as the tank has HP: shoot, never mind the stone fellows
            foes = [k for k in foes if _type(r, k) != STONE]
        elif any(_type(r, k) == STONE and byte(k) == engine and _actor_pos(r, k)[0] < 400 for k in foes):
            run.hurry = True
            _stones_out(run, up, down, limit=900)
            return True
        else:
            foes = [k for k in foes if _type(r, k) != STONE or byte(k) == down and _actor_pos(r, k)[0] < 200]
    run.hurry = bool(foes)
    if not foes:
        return False
    far = all(byte(k) in FIELD and _actor_pos(r, k)[0] > 400 for k in foes)
    room, t = _room_id(r), r.f
    if room == engine:
        near = [k for k in foes if byte(k) == engine]
        if near and not _pile(run):
            _strike_home(run, near[0], room)
        elif not near:
            _hold(r, {pygame.K_RIGHT}, 60, lambda: _room_id(r) != room)
    if room == engine and not _pile(run):
        pass
    elif _pile(run) and not (room == up and far):
        _hold(r, {pygame.K_x}, 3, lambda: False)
        _hold(r, set(), 8, lambda: False)
    elif room == up and _pile(run):
        return False                                              # he is still outside: the load goes into the cannon first
    elif room == up:
        near = [k for k in foes if byte(k) == up]
        if near:
            _strike_home(run, near[0], room)
        else:
            _tank_walk(run, 158.0, 280.0)
            _hold(r, {pygame.K_DOWN}, 200, lambda: _room_id(r) != room)
            _hold(r, set(), 12, lambda: False)
    else:
        near = [k for k in foes if byte(k) == down]
        k = min(near, key=lambda k: _actor_pos(r, k)[0]) if near else None
        if (k is None or _actor_pos(r, k)[0] > 300) and any(byte(q) == engine for q in foes):      # those at the engine first
            _tank_walk(run, 60.0, 275.0, radius=8.0, limit=200)
            _hold(r, {pygame.K_LEFT}, 60, lambda: _room_id(r) != room)
        elif k is None or _actor_pos(r, k)[0] > 460:
            if abs(r.pos()[0] - 215) + abs(r.pos()[1] - 270) > 24:
                _tank_walk(run, 215.0, 270.0, radius=16.0, limit=420)
        elif _type(r, k) == 69:
            _killer_step(run, room, k)
        else:
            _keeper(run, k, room)
    if r.f == t:
        r.frame(())
    return True


def _keeper(run, k, room):
    """Goalkeeper on the lower deck: stay on the engine's side (left) of the raider, at his height, and dash to the right when he comes within 90 px (he walks 1.25 px a frame into the 24 frames of charge)."""
    r = run.real
    me, a = r.pos(), _actor_pos(r, k)
    dx, dy = a[0] - me[0], a[1] - me[1]
    if a[2] in (128, 138) or a[2] in (2, 3, 4, 5) or dx < 8:
        _strike_home(run, k, room)
    elif abs(dy) <= 12 and dx <= 92:
        _strike(run, k, room, home=True, reach=92)
    elif abs(dx) <= 12 and abs(dy) <= 60:
        _strike(run, k, room, home=True)
    elif not _tank_walk(run, min(me[0], a[0] - 70) if a[0] - 70 > 150 else me[0], a[1], radius=5.0, limit=10):
        r.frame(())


def _strike_home(run, k, room):
    r = run.real
    if _type(r, k) == 69:
        _killer_step(run, room, k)
        return
    me, a = r.pos(), _actor_pos(r, k)
    if a[2] in (3, 4, 5) or a[2] == 2 and (max(abs(a[0] - me[0]), abs(a[1] - me[1])) > 62 or min(abs(a[0] - me[0]), abs(a[1] - me[1])) > 12):
        _sidestep(run, k, room)
    elif a[2] in (128, 138):
        r.frame(())
    else:
        _strike(run, k, room, home=True)


def _damage(r, slot):
    """What the thing in `slot` does to a tank: type table 0x02122660, 68 bytes a type, +0x30 (boulder 3, shell 8, sword 28, Arm Arnie's 105: 100)."""
    return abs(r.emu.memory.signed.read_short(0x02122660 + 68 * _type(r, slot) + 0x30))      # healing things (type 128) are negative: as good as a hit


def phase_tank_battle(run, limit=90000, up=None, down=None, load=3, bombs=0, gap=20, gun=0, stay=0, give_up=999, guard=False, worth=0, empty=False):
    """Tank battle by the player's own rules: dash into ammo on either deck (it rides on Rocket's head), climb to the gun deck, throw it (B) into a cannon, until the enemy tank has no HP left.
    empty: a cannon takes one round until it has fired, so the whole pile goes into the two in turn before Rocket fetches more; rounds without damage are left lying as long as there are others."""
    up, down = up or OURS[0], down or OURS[1]
    r = run.real
    u = r.emu.memory.unsigned
    emptying, jam = False, 0
    f0, shots, bad, guns, hp, waited = r.f, 0, {}, ((205.0, 150.0, 20), (215.0, 190.0, 30)), None, 0
    while r.f - f0 < limit and u.read_short(FOE_HP) > 0:              # own HP 0 is not the end: only the engine is
        room, st = _room_id(r), _actor_pos(r, 0)[2]
        now = (u.read_short(TANK_HP), u.read_short(FOE_HP))
        if now != hp:
            hp = now
            run.say("tank battle: own %d enemy %d, shots %d, frame %d" % (hp + (shots, r.f - f0)))
            if hp[0] == 0 and hp[1] > give_up:                    # 25 HP are ~5,000 frames more, his raiders need less for the engine
                run.say("tank battle: too far behind")
                break
        if room in (up, down) and _actor_pos(r, 0)[3] == 0 and st == 117:      # Rocket's own hearts are gone (fire on the deck): GAME OVER
            run.say("tank battle: Rocket has no hearts left")
            break
        if _deck_sig(r) == (128, 24) and room not in FIELD and st not in (23, 26):      # only a cut to the field: he still stands on his own deck
            r.frame(())
            continue
        if _deck_sig(r) == (128, 24) and st not in (23, 26):         # carried out of the door by a raider, the battle goes on: back in (23, 26 = 'YOU LOSE!')
            _hold(r, {pygame.K_LEFT, pygame.K_UP} if r.pos()[1] > 100 else {pygame.K_LEFT}, 30, lambda: _deck_sig(r) != (128, 24))
            if _deck_sig(r) != (128, 24):
                run.say("back in the tank", r.pos())
                for _ in range(40):
                    r.frame(())
            continue
        if guard and room == down - 1 and st in (0, 2):
            _guard_engine(run, up, down) or _hold(r, {pygame.K_RIGHT}, 60, lambda: _room_id(r) != room)
            continue
        if _deck_sig(r) not in ((118, 64), (48, 44), (44, 36)) and not (guard and room == down - 1):      # thrown out of the tank: lost
            break
        if room not in (up, down) + FIELD and st in (0, 138) and _deck_sig(r) in ((118, 64), (48, 44)):    # dragged into the enemy tank: its decks mirror the own ones; down and out of the door
            if _deck_sig(r) == (48, 44):
                _goto(run, 226.0, 280.0, patience=2)
                _hold(r, {pygame.K_DOWN}, 100, lambda: _room_id(r) != room)
            else:
                _goto(run, 176.0, 336.0, patience=2)
                _hold(r, {pygame.K_LEFT}, 100, lambda: _room_id(r) != room)
            run.say("in the enemy tank, room", room, "->", _room_id(r), r.pos())
            for _ in range(12):
                r.frame(())
            continue
        if st == 157 or room not in (up, down):
            r.frame({pygame.K_z} if r.f % 24 < 3 else set())
            if r.f % 1200 == 0:
                run.say("tank battle: waiting in room", room, r.pos(), _actor_pos(r, 0)[2:], "map", mapsig(r), _deck_sig(r))
            continue
        if st not in (0, 138):
            r.frame(())
            continue
        if guard and _guard_engine(run, up, down):
            continue
        got = _tank_carried(r)
        hot = _burning(r, room)
        here = [a for a in _tank_ammo(r, room) if bad.get(a, 0) < 2 and (a[1], a[2]) not in hot]
        full = _tank_load(r)
        if empty:
            here = [a for a in here if _damage(r, a[0]) >= 5] or ([] if got else here)
            emptying = emptying and room == up and bool(got)
        if full < load and here and not emptying and not (guard and got and getattr(run, "hurry", False)):
            me = r.pos()
            bomb = {k for k, x, y, c, _ in _actors(r) if c != 30}        # anything is better than a boulder (3 damage)
            a = min(here, key=lambda a: abs(a[1] - me[0]) + abs(a[2] - me[1]) - (worth * _damage(r, a[0]) if worth else bombs * (a[0] in bomb)))
            _dash_into(run, a[1], a[2])
            if len(_tank_carried(r)) <= len(got):
                bad[a] = bad.get(a, 0) + 1
        elif (got or full >= load) and room == up:
            x, y, n = guns[gun - 1 if gun else shots % 2]            # 1 = upper (high arc), 2 = lower (flat), 0 = in turn
            _tank_walk(run, x, y)
            had = _tank_load(r)
            for _ in range(n):
                r.frame({pygame.K_RIGHT})
            if empty and _tank_load(r) < had:                     # it went in while he walked up to the cannon
                shots += 1
                emptying = True
                continue
            while _tank_load(r) and u.read_short(FOE_HP) > 0:
                k = _tank_load(r)
                for _ in range(3):
                    r.frame({pygame.K_x})
                for _ in range(gap):
                    r.frame(())
                if _tank_load(r) >= k:
                    if empty:                                     # still loaded: the other one
                        shots += 1
                        jam = jam + 1
                        emptying = jam < 6
                    break
                shots += 1
                jam = 0
        elif got or full >= load or (room == down and not _tank_ammo(r, down)):
            if not (632 < r.pos()[0] < 676 and r.pos()[1] < 210):       # not on the stairs yet
                _tank_walk(run, 654.0, 196.0, radius=8.0)
            _hold(r, {pygame.K_UP}, 200, lambda: _room_id(r) != room)
            for _ in range(12):
                r.frame(())
        elif room == up and _tank_ammo(r, down) and waited < stay:
            waited += 12
            for _ in range(12):
                r.frame(())
        elif room == up and _tank_ammo(r, down):
            waited = 0
            _tank_walk(run, 158.0, 280.0)
            _hold(r, {pygame.K_DOWN}, 200, lambda: _room_id(r) != room)
            for _ in range(12):
                r.frame(())
        else:
            bad.clear()
            for _ in range(12):
                r.frame(())
    run.say("tank battle over: own %d enemy %d, %d shots, %d frames" % (u.read_short(TANK_HP), u.read_short(FOE_HP), shots, r.f - f0))
    return u.read_short(FOE_HP) == 0


def phase_tomb2(run):
    """Second visit to the Tomb (Hooly): out of the workshop, island map, rooms 88, 89, 90, 91 (Spine Les: 'I have all your amigos'), 97, 98 (water: only a full charge, 60 frames, clears it), 99
    (round the lake along its top edge), into the ring of room 101, where Feathers waits; his 'Do you want to blow on the horn' starts the battle."""
    r = run.real
    K = pygame

    def leave(x, y, key):
        _goto(run, x, y)
        _cross(run, key, 0)
        for _ in range(10):
            r.frame({key})
        story_control(run, "room %d" % _room_id(r), limit=4000, skip=200, every=120) if _actor_pos(r, 0)[2] == 157 else None
    _goto(run, 90, 215)
    _goto(run, 60, 258)
    _hold(r, {K.K_LEFT}, 60, lambda: False)
    story_control(run, "town", limit=4000, skip=100, every=60)
    phase_day4_trip_to_map(run)
    island_map_to_icon(run, "tomb2", 2)
    story_control(run, "Tomb", limit=4000, skip=300, every=120)
    for room, legs, key in ((88, ((440, 60), (525, 40)), K.K_UP), (89, ((64, 20),), K.K_UP), (90, ((420, 40),), K.K_UP), (91, ((120, 300), (30, 130)), K.K_LEFT),
                            (97, ((340, 640), (120, 300), (110, 150), (30, 105)), K.K_LEFT)):
        if _room_id(r) != room:
            run.say("tomb2: room", _room_id(r), "instead of", room, r.pos())
            return False
        for p in legs[:-1]:
            _goto(run, *p)
        leave(legs[-1][0], legs[-1][1], key)
    run.checkpoint("tomb2_water")
    _goto(run, 180, 215)
    for _ in range(4):
        _goto(run, 84, 236, radius=2)
        for _ in range(60):
            r.frame({K.K_z, K.K_UP})
        _hold(r, {K.K_UP}, 160, lambda: _room_id(r) != 98)
        if _room_id(r) != 98:
            break
    _hold(r, {K.K_UP}, 120, lambda: _actor_pos(r, 0)[2] == 157)       # walk in till Spine Les's scene starts (story_control's probe would step back out of the doorway)
    for i in range(3000):
        r.frame({K.K_z} if r.f % 24 < 3 else set())
        if i > 200 and _actor_pos(r, 0)[2] in (0, 2, 4):
            break
    for _ in range(60):
        r.frame(())
    for p in ((150, 76), (350, 72), (560, 90)):
        _goto(run, *p)
    leave(775, 40, K.K_UP)
    _goto(run, 336, 130, radius=8, patience=2)
    _hold(r, {K.K_LEFT}, 200, lambda: _actor_pos(r, 0)[2] == 157)
    story_control(run, "Feathers", limit=6000, skip=600, every=120)
    run.checkpoint("feathers_battle")
    return _room_id(r) in (31, 32)


def phase_feathers(run, waits=(151, 0, 37, 90, 211, 263), battle=None):
    """Feathers' tank (60 HP, faster than Websy's): the bot does not win this every time, so a lost battle is played again from its start, after another wait. Each try is logged. 151 comes first because it won here; 0, 37 and 90 lost."""
    r = run.real
    if _room_id(r) not in (31, 32):                               # the enemy HP word keeps the last battle's 0
        run.say("battle: not in the tank", _room_id(r), r.pos())
        return False
    start = os.path.join(run.out, "battle_start.dst")
    r.save(start)
    for n, w in enumerate(waits):
        if n:
            r.load(start)
        w, kw = w if isinstance(w, tuple) else (w, {})
        for _ in range(w):
            r.frame(())
        ok = (battle(run, **kw) if battle else phase_tank_battle(run, give_up=25, **kw)) and phase_storm(run)
        run.say("battle, try", n + 1, "of", len(waits), "won" if ok else "lost")
        if ok:
            return True
    return False


def phase_tomb2_home(run):
    """From the ring (room 101) back through the Tomb to the first room and out west: 'Return to town?' -> results -> home. ~8,000 frames, waiting for the night takes > 28,000."""
    r = run.real
    K = pygame
    D, R_ = K.K_DOWN, K.K_RIGHT
    for room, legs, key in ((101, ((405, 170),), D), (99, ((775, 60), (570, 74), (540, 72), (350, 72), (150, 76), (120, 250), (86, 318)), D), (98, ((84, 240), (180, 215), (385, 106)), R_),
                            (97, ((110, 150), (120, 300), (340, 640), (530, 616)), R_), (91, ((120, 300), (296, 420)), D), (90, ((418, 415),), D), (89, ((601, 320),), D)):
        if _room_id(r) != room:
            run.say("tomb2_home: room", _room_id(r), "instead of", room, r.pos())
            return False
        if room == 98:                                            # the water again: full charge
            _goto(run, 84, 108, radius=2)
            for _ in range(60):
                r.frame({K.K_z, D})
            _hold(r, {D}, 120, lambda: False)
        for p in legs:
            _goto(run, *p)
        _cross(run, key, 20)
    for _ in range(60):
        r.frame(())
    _goto(run, 440, 60)
    _goto(run, 200, 176)
    _hold(r, {K.K_LEFT}, 300, lambda: _actor_pos(r, 0)[2] == 157)
    for i in range(9000):
        r.frame({K.K_z} if r.f % 24 < 3 else set())
        if i > 400 and i % 60 == 0 and mapsig(r) == (32, 56) and has_control(r):
            run.checkpoint("home")
            return True
    return False


def _tomb_walk(run, plan):
    """plan: ((room, legs, exit key), ...); room 98 (water) is crossed by _tomb_water."""
    for room, legs, key in plan:
        if _room_id(run.real) != room:
            run.say("tomb walk: room", _room_id(run.real), "instead of", room, run.real.pos())
            return False
        for p in legs:
            _goto(run, *p)
        _cross(run, key, 20)
    return True


def _tomb_water(run, key):
    """Room 98: the water, only with a full charge (60 frames). UP ends in room 99, DOWN on the south bank."""
    r = run.real
    up = key == pygame.K_UP
    if up:
        _goto(run, 180, 215)
    _goto(run, 84, 236 if up else 108, radius=2)
    for _ in range(60):
        r.frame({pygame.K_z, key})
    _hold(r, {key}, 160, lambda: _room_id(r) != 98)


def phase_tomb3(run):
    """Third visit (day 6). Room 99: the cannon cart is sent over the lake with a normal dash (24; the full charge only bounces it back), round the bend with a dash down, to (584,204), level with the mound of the
    east side; bomb from the heap, thrown into the cannon from above -> mound gone, Bunny free. Room 97: two cannons ride round the rail loop pointing left; loaded on the bottom row (y 576) one shoots the
    west mound (flag 316) -> room 109, the ring of Pickles."""
    r = run.real
    K = pygame
    U, D, L, R_ = K.K_UP, K.K_DOWN, K.K_LEFT, K.K_RIGHT
    phase_day4_trip_to_map(run)
    island_map_to_icon(run, "tomb3", 2)
    story_control(run, "Tomb", limit=4000, skip=300, every=120)
    if not _tomb_walk(run, ((88, ((440, 60), (525, 40)), U), (89, ((64, 20),), U), (90, ((420, 40),), U), (91, ((120, 300), (30, 130)), L), (97, ((340, 640), (120, 300), (110, 150), (30, 105)), L))):
        return False
    _tomb_water(run, U)
    _hold(r, {U}, 60, lambda: r.pos()[1] < 262)
    _goto(run, 88, 112, radius=3)
    _goto(run, 64, 112, radius=3)
    _dash(r, R_)
    for _ in range(330):
        r.frame(())
    run.say("cart over the lake", _actor_pos(r, 10)[:2])
    for p in ((88, 76), (150, 72), (350, 72), (540, 72)):
        _goto(run, *p)
    _goto(run, 585, 66, radius=5, patience=2)
    _dash(r, D)
    for _ in range(150):
        r.frame(())
    _goto(run, 690, 170, radius=3)
    _dash(r, U)
    for _ in range(90):
        r.frame(())
    _goto(run, 584, 150)
    _bomb_cannon(run, 584, 150, D, wait=140, xfirst=True)
    _goto(run, 760, 208)
    _goto(run, 768, 226)
    _dash(r, D)
    story_control(run, "Bunny", limit=4000, skip=300, every=120)
    run.checkpoint("bunny")                                       # carried (slot 4); only a smiley cart takes a slime home (counter -1 when the cart leaves the room)
    if not _tomb_walk(run, ((99, ((760, 205), (690, 190), (570, 74), (540, 72), (350, 72), (150, 76), (120, 250), (86, 318)), D),)):
        return False
    _goto(run, 84, 104, radius=2)
    for _ in range(12):
        r.frame({D})
    for _ in range(3):
        r.frame({K.K_x})                                          # over the water (flies ~150 px)
    for _ in range(180):
        r.frame(())
    _tomb_water(run, D)                                           # the dash catches Bunny again on the south bank
    for _ in range(30):
        r.frame(())
    if _actor_pos(r, 4)[2] != 138:
        run.say("Bunny not caught", _actor_pos(r, 4)[:3], r.pos())
    _goto(run, 150, 362, radius=3)
    for _ in range(3):
        r.frame({U})
    for _ in range(1500):
        if any(310 <= a[1] <= 314 and 162 <= a[0] <= 166 for a in (_actor_pos(r, 16), _actor_pos(r, 17))):
            break
        r.frame(())
    for _ in range(3):
        r.frame({K.K_x})
    for _ in range(200):
        r.frame(())
    run.say("Bunny in the cart" if _actor_pos(r, 4)[2] == 141 else "Bunny gone or missed", _actor_pos(r, 4)[:3])
    run.checkpoint("bunny_sent")
    if not _tomb_walk(run, ((98, ((180, 270), (180, 215), (385, 106)), R_),)):
        return False
    for t in range(4):
        _goto(run, 120, 250)
        _goto(run, 262, 420, radius=3)
        _dash(r, U)
        for _ in range(60):
            r.frame(())
        _goto(run, 300, 630, radius=3)
        for _ in range(3):
            r.frame({U})
        for _ in range(2500):
            if any(574 <= a[1] <= 578 and 305 < a[0] <= 318 for a in (_actor_pos(r, 10), _actor_pos(r, 13))):
                break
            r.frame(())
        for _ in range(3):
            r.frame({K.K_x})
        for _ in range(330):
            r.frame(())
        _goto(run, 190, 600)
        if _goto(run, 60, 555):
            break
        run.say("west mound still there, try", t + 1)
    _cross(run, L, 20)
    if _room_id(r) != 109:
        return False
    _hold(r, {L}, 12, lambda: False)
    _goto(run, 336, 130, radius=8)
    _hold(r, {L}, 200, lambda: _actor_pos(r, 0)[2] == 157)
    story_control(run, "Pickles", limit=6000, skip=600, every=120)
    run.checkpoint("pickles_battle")
    return _room_id(r) in (31, 32)


def phase_pickles(run):
    """Pickles' Short Shooter (70 HP). Waits of 0, 37 and 151 frames all won."""
    return phase_feathers(run, waits=(151, 0, 37, 90))


def _tomb_leave(run):
    """Room 88: west gate, 'Return to town?' -> results -> home."""
    r = run.real
    K = pygame
    for _ in range(60):
        r.frame(())
    _goto(run, 440, 60)
    _goto(run, 200, 176)
    _hold(r, {K.K_LEFT}, 300, lambda: _actor_pos(r, 0)[2] == 157)
    for i in range(9000):
        r.frame({K.K_z} if r.f % 24 < 3 else set())
        if i > 400 and i % 60 == 0 and mapsig(r) == (32, 56) and has_control(r):
            run.checkpoint("home")
            return True
    return False


def phase_tomb3_home(run):
    """From Pickles' ring (room 109) back to room 88 and home."""
    K = pygame
    return _tomb_walk(run, ((109, ((340, 60), (430, 147)), K.K_RIGHT), (97, ((190, 600), (300, 640), (530, 616)), K.K_RIGHT), (91, ((120, 300), (296, 420)), K.K_DOWN), (90, ((418, 415),), K.K_DOWN),
                            (89, ((601, 320),), K.K_DOWN))) and _tomb_leave(run)


def phase_pass_days(run, days=3):
    """Let days pass: house -> town -> island map -> the Tomb -> wait the day out (timer, flag 207) -> results -> home; repeat. Logs the flags that matter after each day (258 rope, 296 day passed,
    625..631 stages appear, 257 boss)."""
    r = run.real
    for d in range(days):
        if not phase_day4(run):
            return False
        phase_day2_trip.__wrapped__ if False else None
        ok = phase_day4_trip_to_map(run)
        island_map_to_icon(run, "pass%d tomb" % d, 2)
        if not phase_return_home(run):
            return False
        run.say("pass_days: day", d, "flags 258", r.flag(258), "296", r.flag(296), "stages", [r.flag(f) for f in range(625, 632)], "gold?", r.pos())
        run.checkpoint("pass_day%d" % d)
    return True


def phase_day4_trip_to_map(run):
    """East bridge -> the island map (no icon)."""
    r = run.real
    town = mapsig(r)
    walk_real(run, (820.0, 436.0), radius=10.0, timeout=3500, seg=100, until=lambda: mapsig(r) != town)
    for _ in range(200):
        if mapsig(r) != town:
            break
        r.frame({pygame.K_RIGHT})
    run.say("island map at", r.pos(), "map", mapsig(r))
    return True


def _heap_bomb(run, x, y, key, tries=4):
    """Dash from (x, y) into a bomb heap; the bomb (slot 48) rolls about, so dash after it until it sits on Rocket's head."""
    r = run.real
    first = key
    _goto(run, x, y, radius=3, patience=3)
    for _ in range(tries):
        _dash(r, key)
        for _ in range(60):
            r.frame(())
        b = _actor_pos(r, 48)
        if r.emu.memory.unsigned.read_byte(0x2143b20 + 48 * 0x11c + 0x3e) != _room_id(r):      # still the bomb of another room: the heap was not hit
            _goto(run, x, y, radius=3, patience=3)
            key = first
            continue
        if b[2] == 138:
            return True
        if b[2] == 141:                                           # on a cart, on its way out
            return False
        _goto(run, b[0], b[1] + 44, radius=3, patience=2)
        key = pygame.K_UP
        if r.pos()[1] < b[1] + 20:                                # no way below it: from above
            _goto(run, b[0], b[1] - 46, radius=4, patience=2)
            key = pygame.K_DOWN
    return False


def _only_bomb(run, key):
    """Rocket picks up whatever he runs into (Platypunks too) and throws the top one first: throw all but the bomb (slot 48) away towards `key`."""
    r = run.real
    for _ in range(4):
        me = r.pos()
        load = [a for a in _actors(r) if a[0] and a[4] == 138 and abs(a[1] - me[0]) < 24 and abs(a[2] - me[1]) < 60]
        place = lambda k: r.emu.memory.unsigned.read_short(0x2143b20 + k * 0x11c + 0xec)      # place in the pile, the lowest is on top and thrown first
        if len(load) < 2 or min((a[0] for a in load), key=place) == 48:
            break
        run.say("throws away", [a[0] for a in load if a[0] != 48])
        for _ in range(3):
            r.frame({key})
        for _ in range(3):
            r.frame({pygame.K_x})
        for _ in range(50):
            r.frame(())
    return _actor_pos(r, 48)[2] == 138


def phase_tomb4(run):
    """Fourth visit (day 7). Room 97: a cannon of the rail loop, loaded while it runs left along y 224, opens the top mound -> terrace -> west half of room 92: bomb into the cannon (248,136) -> mound gone
    (flag 312) -> room 102 -> west: room 107, the ring of Pyjamas, up to the start of the tank battle."""
    r = run.real
    K = pygame
    U, D, L, R_ = K.K_UP, K.K_DOWN, K.K_LEFT, K.K_RIGHT
    phase_day4_trip_to_map(run)
    island_map_to_icon(run, "tomb4", 2)
    story_control(run, "Tomb", limit=4000, skip=300, every=120)
    if not _tomb_walk(run, ((88, ((440, 60), (525, 40)), U), (89, ((64, 20),), U), (90, ((420, 40),), U), (91, ((120, 300), (30, 130)), L))):
        return False
    _goto(run, 340, 640)
    _goto(run, 120, 300)
    run.checkpoint("tomb4_room97")
    for t in range(14):                                           # a bomb gone with a cart costs up to three re-entries
        if _actor_pos(r, 48)[2] == 141:                           # the bomb rode out of the room on a smiley cart: a new one only after coming in again
            _tomb_walk(run, ((97, ((120, 300), (110, 150), (30, 105)), L),))
            for _ in range(30):
                r.frame(())
            _hold(r, {R_}, 200, lambda: _room_id(r) == 97)
            for _ in range(60):
                r.frame(())
            run.say("room 97 again", _room_id(r), r.pos(), "bomb", _actor_pos(r, 48)[:3])
        _goto(run, 120, 250)
        if not _heap_bomb(run, 262, 420, U):
            run.say("tomb4: no bomb", _actor_pos(r, 48)[:3], r.pos())
            continue
        for n in range(3000):                                     # the wait can be long: Platypunks climb on the load or knock him away meanwhile
            me = r.pos()
            if n % 20 == 0:
                if abs(me[0] - 440) > 8 or abs(me[1] - 262) > 8:
                    _goto(run, 440, 262, radius=5, patience=2)
                if not _only_bomb(run, D):
                    break
            if any(222 <= c[1] <= 226 and 446 < c[0] <= 458 for c in (_actor_pos(r, 10), _actor_pos(r, 13))) and _only_bomb(run, D):
                if any(222 <= c[1] <= 226 and 440 < c[0] <= 458 for c in (_actor_pos(r, 10), _actor_pos(r, 13))):
                    break
            r.frame(())                                           # no nudge up: it walks him onto the rails, and the carts sweep him along
        if _actor_pos(r, 48)[2] != 138:                           # knocked off his head: it lies near by
            run.say("tomb4: lost the bomb", _actor_pos(r, 48)[:3], r.pos())
            for _ in range(60):
                r.frame(())
            continue
        for _ in range(3):
            r.frame({U})
        for _ in range(3):
            r.frame({K.K_x})
        way = []
        for i in range(350):
            r.frame(())
            if i % 50 == 0:
                way.append(tuple(round(v) for v in _actor_pos(r, 48)[:3]))
        run.say("tomb4: bomb thrown", way)
        _goto(run, 320, 215, patience=2)
        if _goto(run, 320, 130, patience=2):
            break
        run.say("tomb4: top mound still there, try", t + 1, r.pos())
    else:
        return False
    run.checkpoint("tomb4_terrace")
    return _tomb4_ring(run)


def _tomb4_ring(run):
    """From the terrace of room 97 to the battle in room 107."""
    r = run.real
    K = pygame
    U, D, L, R_ = K.K_UP, K.K_DOWN, K.K_LEFT, K.K_RIGHT
    if not _tomb_walk(run, ((97, ((540, 104),), R_),)) or _room_id(r) != 92:
        run.say("tomb4: not in room 92", _room_id(r), r.pos())
        return False
    for t in range(10):
        if t and _actor_pos(r, 48)[2] == 141:                      # gone with a cart: the heap is full again after leaving the room
            _goto(run, 30, 200, patience=2)
            _cross(run, L, 20)
            for _ in range(60):
                r.frame(())
            _cross(run, R_, 20)
            run.say("tomb4: room 92 again", _room_id(r), r.pos(), _actor_pos(r, 48)[:3])
        if not _heap_bomb(run, 382, 172, D):
            run.say("tomb4: no bomb in room 92", _actor_pos(r, 48)[:3], r.pos())
            for _ in range(120):
                r.frame(())
            continue
        _goto(run, 248, 196, patience=2)
        if not _only_bomb(run, D):
            run.say("tomb4: lost the bomb in room 92", _actor_pos(r, 48)[:3], r.pos())
            continue
        _bomb_cannon(run, 248, 190, U, wait=0, xfirst=True)
        way = []
        for i in range(260):
            r.frame(())
            if i % 50 == 0:
                way.append(tuple(round(v) for v in _actor_pos(r, 48)[:3]))
        run.say("tomb4: bomb thrown in room 92 from", r.pos(), way)
        _goto(run, 520, 136, patience=2)
        if _goto(run, 592, 40, patience=2):
            break
        run.say("tomb4: mound of room 92 still there, try", t + 1, r.pos())
    else:
        return False
    _cross(run, U, 20)
    _hold(r, {U}, 40, lambda: False)                              # away from the door: the control test of story_control would walk him out again
    story_control(run, "room 102", limit=4000, skip=300, every=120)
    run.checkpoint("tomb4_room102")
    _goto(run, 50, 190)
    _cross(run, L, 20)
    for _ in range(6000):
        if mapsig(r) == (48, 44) and _room_id(r) == 32:
            break
        r.frame({K.K_z} if r.f % 24 < 3 else set())
    ok = story_control(run, "Pyjamas", limit=4000, skip=200, every=120) and _room_id(r) == 32
    run.checkpoint("pyjamas_battle")
    return ok


def phase_pyjamas(run):
    """Ring of room 107, Pyjamas' tank (100 HP; engine room with seven bars). Not a sure win: 2 of 8 full runs (battle and storm) won, hence ten tries. Then the chest in the ring: a metal
    slime, which takes Rocket home (results). Starts in the tank (tomb4)."""
    r = run.real
    if not phase_feathers(run, waits=((151, dict(gun=2)), 31, (121, dict(gun=2)), 151, 91, (61, dict(bombs=80)), 181, (211, dict(gun=2)), 241, (271, dict(gun=2)))):
        return False
    _goto(run, 245, 116, patience=2)
    _dash(r, pygame.K_LEFT)
    for _ in range(6000):
        r.frame({pygame.K_z} if r.f % 24 < 3 else set())
        if mapsig(r) == (32, 56) and _room_id(r) == 6:
            break
    ok = story_control(run, "home", limit=4000, skip=100, every=60) and mapsig(r) == (32, 56)
    run.checkpoint("pyjamas_home")
    return ok


def phase_slimechanic(run):
    """From bed out of the house: the metal slime fetches Rocket to the workshop (room 8): tank HP for gold, then the hint about the cactiball (flags 216, 217). B for everything: A would open the wares again and again."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    sig0 = mapsig(r)
    run.layer, run.layer_sig = 1, sig0
    walk_real(run, (211.0, 150.0), radius=4.0, timeout=3000, seg=100)
    _hold(r, {K.K_DOWN}, 500, lambda: r.pos()[1] > 360.0)
    run.layer, run.layer_sig = 0, sig0
    walk_real(run, (124.0, 436.0), radius=4.0, timeout=3000, seg=100)
    _hold(r, {K.K_DOWN}, 120, lambda: mapsig(r) != sig0)
    if run.real.gold() >= 50 and u.read_short(TANK_HP + 2) == 100:      # 'HP Taster' (50 G, 30 more HP for the tank), the first line of the wares: the list opens on the second line
        for _ in range(900):
            r.frame({K.K_z} if r.f % 24 < 3 else set())
        for _ in range(250):
            r.frame(())
        for key, gap in ((K.K_x, 60), (K.K_UP, 40), (K.K_z, 200), (K.K_UP, 60), (K.K_z, 200), (K.K_z, 200)):
            _press(r, (key,), gap=gap)
        for _ in range(2000):
            if u.read_short(TANK_HP + 2) != 100 or r.gold() >= 100:
                break
            r.frame({K.K_z} if r.f % 24 < 3 else set())
        run.say("slimechanic: tank HP", u.read_short(TANK_HP + 2), "gold", r.gold())
    calm = 0                                                      # Rocket's record is empty (state 0, x 0) for some frames while the wares fade out
    for _ in range(9000):
        free = u.read_byte(0x0213B260 + 27) & 2 and _actor_pos(r, 0)[2] in (0, 2) and r.pos()[0] > 0      # flag 217: the hint is over
        calm = calm + 1 if free else 0
        if calm > 20:
            break
        r.frame({K.K_x} if r.f % 24 < 3 and not free else set())
    ok = calm > 20 and _room_id(r) == 8
    run.checkpoint("slimechanic")
    return ok


def phase_tomb5(run):
    """Fifth visit (day 8), out of the workshop: past the mounds opened before to room 102 (the cactiball Spine Les runs off), north through 103, 104, 106 into the ring of room 108. A for the talk: B says no to
    'Do you want to blow on the Warrior Flute'."""
    r = run.real
    K = pygame
    U, D, L, R_ = K.K_UP, K.K_DOWN, K.K_LEFT, K.K_RIGHT
    run.say("Cid: new ammo", _cid_refill(run))
    _goto(run, 90, 215)
    _goto(run, 60, 258)
    _hold(r, {L}, 60, lambda: mapsig(r) == (120, 76))
    story_control(run, "town", limit=4000, skip=100, every=60)
    phase_day4_trip_to_map(run)
    island_map_to_icon(run, "tomb5", 2)
    story_control(run, "Tomb", limit=4000, skip=300, every=120)
    if not _tomb_walk(run, ((88, ((440, 60), (525, 40)), U), (89, ((64, 20),), U), (90, ((420, 40),), U), (91, ((120, 300), (30, 130)), L), (97, ((340, 640), (320, 215), (320, 130), (540, 104)), R_),
                            (92, ((520, 136), (592, 40)), U))):
        return False
    _hold(r, {U}, 40, lambda: False)
    story_control(run, "room 102", limit=4000, skip=200, every=120)
    if not _tomb_walk(run, ((102, ((190, 40),), U), (103, ((70, 500), (340, 300), (340, 110), (770, 100)), R_), (104, ((300, 200), (415, 330)), D))):
        return False
    _hold(r, {D}, 40, lambda: False)
    story_control(run, "room 106", limit=4000, skip=200, every=120)
    if not _tomb_walk(run, ((106, ((380, 300), (470, 520)), R_),)) or _room_id(r) != 108:
        return False
    run.checkpoint("tomb5_ring")
    _goto(run, 195, 120)
    _hold(r, {R_}, 60, lambda: _actor_pos(r, 0)[2] == 157)
    for _ in range(4000):
        r.frame({K.K_z} if r.f % 20 < 4 else set())
        if _room_id(r) == 32 and _actor_pos(r, 0)[2] in (0, 2) and r.pos()[0] > 0:
            break
    run.checkpoint("duckles_battle")
    return _room_id(r) == 32


def phase_duckles(run):
    """Duckles' Golem tank (150 HP, iron balls for 26): a long battle, 20,000-45,000 frames; short gaps between the throws keep his shots away. Then the engine room 51 round its corner."""
    best = dict(gap=6, bombs=80, limit=250000)                       # quick throws, bombshells first: the only setting that stayed ahead (with 130 tank HP); a battle lasts up to 100,000 frames
    return phase_feathers(run, waits=tuple((w, best) for w in (90, 30, 0, 60, 230, 170)))


def phase_hooly(run):
    """The chest in Duckles' ring: Hooly (thrown home, results), the king and the sacred mountain, flag 626, then Cid's crew menu (flag 167 is set when it opens): Hooly, Swotsy (loads fast), Blubba (carries three)."""
    r = run.real
    K = pygame
    flag = lambda n: r.emu.memory.unsigned.read_byte(0x0213B260 + (n >> 3)) >> (n & 7) & 1
    _goto(run, 325, 96, patience=2)
    _dash(r, K.K_RIGHT)
    for _ in range(12000):
        if flag(167):
            break
        r.frame({K.K_z} if r.f % 24 < 3 else set())
    if not flag(167):
        return False
    for _ in range(150):
        r.frame(())
    B, D, A = K.K_x, K.K_DOWN, K.K_z
    run.checkpoint("crew_menu")
    _press(r, (A, A, D, A, D, A, D, A, D, D, A, B, B, A), gap=50)
    calm = 0
    for _ in range(3000):
        calm = calm + 1 if _actor_pos(r, 0)[2] in (0, 2) and r.pos()[0] > 0 else 0
        if calm > 20:
            break
        r.frame({B} if r.f % 40 < 3 and not calm else set())
    run.checkpoint("crew")
    return calm > 20 and _room_id(r) == 8


def _into_workshop(run):
    """Town -> Cid's workshop (room 8), door at (408..423, 232). No has_control in the doorway: its test steps lead out again."""
    r = run.real
    if _room_id(r) == 6 and mapsig(r) == (32, 56):                # out of bed: upstairs, down, front door
        _steps(run, "g:200,190 g:200,330 g:132,345 g:132,390 x:D w:60")
        run.layer, run.layer_sig = 0, mapsig(r)
    if _room_id(r) != 8:
        walk_real(run, (416.0, 262.0), radius=5.0, timeout=3000, seg=100)
        _hold(r, {pygame.K_UP}, 120, lambda: _room_id(r) == 8)
        for _ in range(40):
            r.frame({pygame.K_UP})
        for _ in range(60):
            r.frame(set())
    return _room_id(r) == 8


def _cid_refill(run):
    """In the workshop (room 8): Cid's ammo menu, 'Leave it to me': whatever came home on the smiley carts since the last time replaces the boulders (3 damage)."""
    r = run.real
    K = pygame
    U, D, A, B = K.K_UP, K.K_DOWN, K.K_z, K.K_x
    if _room_id(r) != 8 or not _goto(run, 152, 168, patience=2):
        return False
    for _ in range(30):
        r.frame({U})
    _press(r, (B,), gap=130)
    if _actor_pos(r, 0)[2] not in (29, 157):
        run.say("Cid does not listen", _actor_pos(r, 0)[2], r.pos())
        return False
    _press(r, (A, A, A), gap=130)                                 # welcome, what can I do, 'Ammo'
    _shot_wait(run, 160)
    _press(r, (A, B, D, D, A), gap=70)                            # into the list and back: the cursor stands on the first line for sure; Leave it to me
    _press(r, (A,), gap=420)
    run.checkpoint("ammo")
    _press(r, (D, D, D, D, A), gap=60)                            # Quit, happy
    _press(r, (A,), gap=200)
    calm = 0                                                      # his record is empty (x 0) while the menu fades out; B only while Cid talks, or it all starts again
    for _ in range(4000):
        st = _actor_pos(r, 0)[2]
        calm = calm + 1 if st in (0, 2) and r.pos()[0] > 0 else 0
        if calm > 40:
            return True
        r.frame({B} if r.f % 40 < 3 and st in (29, 157) else set())
    return False


def phase_mountain(run):
    """Out of the workshop to stage 3, Mt. Krakatroda (icon 3): arrival in room 112."""
    r = run.real
    run.say("Cid: new ammo", _cid_refill(run))
    _goto(run, 90, 215)
    _goto(run, 60, 258)
    _hold(r, {pygame.K_LEFT}, 60, lambda: mapsig(r) == (120, 76))
    story_control(run, "town", limit=4000, skip=100, every=60)
    phase_day4_trip_to_map(run)
    island_map_to_icon(run, "mountain", 3)
    ok = story_control(run, "Mt. Krakatroda", limit=6000, skip=300, every=120) and _room_id(r) == 112
    run.checkpoint("mountain")
    return ok


def _load(run):
    """Slot of the thing on Rocket's head in this room, or None."""
    r = run.real
    u, room = r.emu.memory.unsigned, _room_id(r)
    return next((a[0] for a in _actors(r) if a[0] and a[4] == 138 and u.read_byte(0x2143b20 + a[0] * 0x11c + 0x3e) == room), None)


def _carry(run, text, tries=6):
    """_steps with a load: after every step look whether he still has it (a raider's hit makes him drop it); pick it up where it lies and do the step again."""
    r, slot, crossed = run.real, _load(run), False
    for step in text.split():
        if step[0] == "x" and crossed:                            # the walk before it already crossed
            crossed = False
            continue
        for _ in range(tries):
            if slot is None:
                return False
            room = _room_id(r)
            done = _steps(run, step)
            if _room_id(r) != room:                               # the load gets a new slot in the new room
                for _ in range(120):
                    r.frame(())
                crossed, done = step[0] != "x", True
            if not done and _load(run) is not None:
                return False
            now = _load(run)
            if now is not None or step[0] == "b":
                slot = now
                break
            run.say("load dropped at", step, _actor_pos(r, slot)[:3])
            if _room_id(r) != room or not _fetch(run, slot):
                return False
        else:
            return False
    return True


def _off_cart(run):
    """Rocket himself on a cart (state 141): at the end of the line it asks 'Return to town?' - No, and he hops off."""
    r = run.real
    if _actor_pos(r, 0)[2] != 141:
        return
    still, last = 0, None
    for _ in range(1500):
        if _actor_pos(r, 0)[2] != 141 or still > 90:
            break
        still, last = (still + 1 if r.pos() == last else 0), r.pos()
        r.frame(())
    if _actor_pos(r, 0)[2] == 141:
        _press(r, (pygame.K_DOWN, pygame.K_z), gap=30)
        for _ in range(300):
            if _actor_pos(r, 0)[2] in (0, 2):
                break
            r.frame(())
        for _ in range(120):
            r.frame(())
    run.say("off the cart, not to town", r.pos(), _actor_pos(r, 0)[2:])


def _drive(run, cart, x, y, key=pygame.K_RIGHT, ramp=False):
    """A parked cart: one plain hop next to it and he sits in it (state 141); every new press of `key` makes it faster. Rides until the town question or until it stands still, then off."""
    r = run.real
    for t in range(6):
        if _actor_pos(r, 0)[2] == 141:
            break
        _goto(run, x, y, patience=3)
        c = _actor_pos(r, cart)
        if ramp:                                                  # the cart stands on top of a bridge: a dash up the short ramp first (walking he slides down)
            side = pygame.K_LEFT if c[0] < x else pygame.K_RIGHT
            for _ in range(24):
                r.frame({pygame.K_z, side})
            _hold(r, {side}, 200, lambda: abs(r.pos()[0] - c[0]) < 5)
        to = pygame.K_UP if c[1] < r.pos()[1] - 6 else pygame.K_DOWN if c[1] > r.pos()[1] + 6 else pygame.K_RIGHT if c[0] > r.pos()[0] else pygame.K_LEFT
        for i in range(56):
            r.frame(({pygame.K_z} if i < 4 else set()) | ({to} if i < 30 else set()))
            if _actor_pos(r, 0)[2] == 141:
                break
    if _actor_pos(r, 0)[2] != 141:
        run.say("not aboard the cart", cart, r.pos(), _actor_pos(r, cart)[:3])
        return False
    still, last = 0, None
    for i in range(3000):
        r.frame({key} if i % 4 < 2 else set())
        still, last = (still + 1 if r.pos() == last else 0), r.pos()
        if still > 60 or _actor_pos(r, 0)[2] != 141:
            break
    _off_cart(run)
    run.say("cart ride to", [round(v) for v in r.pos()])
    return True


def _steps(run, text):
    """Small route language for the mountain: g:x,y walk there | d:K dash | h:K,n hold a direction n frames | b:K throw what he carries | f:K the same with a bomb, and run | w:n wait | v:K hover once | c:n climb a rope up to n hovers, until he gets no higher | x:K cross into the next room. False when a walk ends far off."""
    r, keys = run.real, dict(U=pygame.K_UP, D=pygame.K_DOWN, L=pygame.K_LEFT, R=pygame.K_RIGHT)
    here = _room_id(r)
    for step in text.split():
        k, _, a = step.partition(":")
        _off_cart(run)
        if k == "g" and _room_id(r) == here:
            x, y = map(float, a.split(","))
            for _ in range(3):
                _goto(run, x, y, patience=2)
                if _room_id(r) != here or abs(r.pos()[0] - x) + abs(r.pos()[1] - y) < 24:
                    break
                dx, dy = x - r.pos()[0], y - r.pos()[1]           # stuck: a mushroom in the way - dash at it
                _dash(r, keys[("R" if dx > 0 else "L") if abs(dx) > abs(dy) else ("D" if dy > 0 else "U")])
            else:
                run.say("step", step, "not reached", [round(v) for v in r.pos()], _room_id(r))
                return False
        elif k == "d":
            _dash(r, keys[a])
        elif k == "r":                                            # drive the parked cart: slot, place to hop from
            q = a.split(",")
            _drive(run, *map(int, q[:3]), keys[q[3][0]] if q[3:] else pygame.K_RIGHT, ramp=q[3:] and q[3][1:] == "^")
        elif k == "h":
            q, n = a.split(",")
            for _ in range(int(n)):
                r.frame({keys[z] for z in q})
        elif k == "b":
            for _ in range(3):
                r.frame({pygame.K_x, keys[a]})
            for _ in range(50):
                r.frame(())
        elif k == "f":                                            # throw a bomb and run the other way
            for _ in range(3):
                r.frame({pygame.K_x, keys[a]})
            for i in range(90):
                r.frame({keys[dict(U="D", D="U", L="R", R="L")[a]]} if i > 6 else ())
        elif k == "c":
            fails, foot = 0, r.pos()[1]
            for _ in range(int(a)):
                y = r.pos()[1]
                rope = [q for q in (_actor_pos(r, b[0]) for b in _actors(r) if b[0] and _type(r, b[0]) == 12) if abs(q[0] - r.pos()[0]) < 40 and 0 < y - q[1] < 160]
                if rope:                                          # a rope is only caught from right below it (six pixels off: he drops again)
                    x = rope[0][0]
                    _hold(r, {pygame.K_RIGHT if r.pos()[0] < x else pygame.K_LEFT}, 40, lambda: abs(r.pos()[0] - x) < 2)
                _hover(r, pygame.K_UP, after=30)
                fails = fails + 1 if abs(r.pos()[1] - y) < 4 else 0
                if fails and foot - y > 60:                       # he is up: more hovers would only push him back onto the rope's top
                    break
                if _room_id(r) != here or fails > 3 or y - r.pos()[1] > 150:      # up, out of a well: one more hover and he is down the well again
                    break
                if fails and not rope:                            # the shaft is narrow: a little to the right, then to the left
                    x = r.pos()[0]
                    _hold(r, {pygame.K_RIGHT if fails % 2 else pygame.K_LEFT}, 20, lambda: abs(r.pos()[0] - x) >= 8 * fails)
        elif k == "v":                                            # one hover (over a rim one level high, into a well)
            _hover(r, keys[a], after=60)
        elif k == "w":
            for _ in range(int(a)):
                r.frame(())
        elif k == "x":
            if _room_id(r) == here:                               # else the walk before it already crossed
                _hold(r, {keys[a]}, 300, lambda: _room_id(r) != here)
            if _room_id(r) == here:
                run.say("step", step, "no way out of room", here)
                return False
            here = _room_id(r)
            for _ in range(30):
                r.frame({keys[a]})
            for _ in range(90):
                r.frame(())
    return True


def _fetch(run, slot, tries=6):
    """Dash at a weight, bomb or freed slime (actor `slot`) where it lies, until Rocket carries it. Only from places he can walk to and never out of the room."""
    r = run.real
    _off_cart(run)
    here, n = _room_id(r), 0
    for i in range(tries * 2):
        if _actor_pos(r, slot)[2] == 138:
            return slot in _pile(run) or _type(r, slot) < 152
        if n >= tries or _room_id(r) != here:
            break
        _hold(r, set(), 1500, lambda: _actor_pos(r, slot)[2] not in (140, 141, 15))   # riding a cart or falling: it comes back
        x, y = _actor_pos(r, slot)[:2]
        dx, dy, key = ((-55, 0, pygame.K_RIGHT), (55, 0, pygame.K_LEFT), (0, 50, pygame.K_UP), (0, -50, pygame.K_DOWN))[i % 4]
        _, _, seen, _ = _floor(r)
        if seen and ((x + dx) // 8, (y + dy) // 8) not in seen and i < tries * 2 - 4:
            continue
        n += 1
        _goto(run, x + dx, y + dy, patience=2)
        if _room_id(r) == here and abs(r.pos()[0] - x - dx) + abs(r.pos()[1] - y - dy) < 20:
            _dash(r, key)
            _under(run, slot)
    return _actor_pos(r, slot)[2] == 138


def _under(run, slot):
    """After a dash the thing flies on (state 128): run along under it, it lands on his head. A lit bomb (class 24, states 1 and 3): away from it until it has gone off."""
    r = run.real
    bomb = r.emu.memory.unsigned.read_short(0x2143b20 + slot * 0x11c + 0x18) == 24
    for _ in range(400):
        x, y, state = _actor_pos(r, slot)[:3]
        if state not in ((1, 3, 128) if bomb else (128,)):
            break
        dx, dy = x - r.pos()[0], y - r.pos()[1]
        if state != 128:
            if state == 3 or abs(dx) + abs(dy) > 110:
                r.frame(())
                continue
            dx, dy = -dx or 1, -dy or 1
        keys = set()
        if abs(dx) > 2:
            keys.add(pygame.K_RIGHT if dx > 0 else pygame.K_LEFT)
        if abs(dy) > 2:
            keys.add(pygame.K_DOWN if dy > 0 else pygame.K_UP)
        r.frame(keys)


def _free_slime(run, slot, tries=9):
    """Dash at the slime's chest (actor `slot`) where it lies now, from the side that can be reached, until the slime is on Rocket's head. The chest takes up to four hits (state 0..4); a slime knocked off his
    head by a raider lies about as an actor of its own and is fetched."""
    r = run.real
    _off_cart(run)
    u = r.emu.memory.unsigned
    here = _room_id(r)
    inroom = lambda k: u.read_byte(0x2143b20 + k * 0x11c + 0x3e) == here
    if _actor_pos(r, slot)[2] == 4 and _slimes_on(run):           # one dash can open two chests that stand side by side
        return True
    before = {(a[0], _type(r, a[0])) for a in _actors(r) if a[0]}
    loose = lambda: [a[0] for a in _actors(r) if a[0] and (a[0], _type(r, a[0])) not in before and _type(r, a[0]) >= 152 and inroom(a[0])]      # freed slimes have type 152 + number
    for i in range(tries):
        if _actor_pos(r, 0)[2] in (117, 30, 23, 26) or _room_id(r) != here:
            break
        new = loose()
        got = [k for k in new if _actor_pos(r, k)[2] == 138]
        if got:
            run.say("slime free after", i, "slot", got[0], "pile", _pile(run))
            return True
        if new and _actor_pos(r, slot)[2] == 4:
            _fetch(run, new[0], tries=2)
            continue
        x, y = _actor_pos(r, slot)[:2]
        sides = ((45, 0, pygame.K_LEFT), (-45, 0, pygame.K_RIGHT), (0, 45, pygame.K_UP), (0, -45, pygame.K_DOWN))
        floor = _floor(r)[2]
        free = [q for q in sides[:3] if (int(x + q[0]) // 8, int(y + q[1]) // 8) in floor] or [q for q in sides if (int(x + q[0]) // 8, int(y + q[1]) // 8) in floor] or sides
        dx, dy, key = free[(i + (r.pos()[0] < x)) % len(free)] if len(free) < 3 else sides[(i + (r.pos()[0] < x)) % 3]
        _goto(run, x + dx, y + dy, patience=2)
        if abs(r.pos()[0] - x - dx) + abs(r.pos()[1] - y - dy) > 20:
            continue
        _dash(r, key)
        for _ in range(500):
            if _actor_pos(r, 0)[2] != 157:
                break
            r.frame({pygame.K_z} if r.f % 24 < 3 else set())
    if any(_actor_pos(r, k)[2] == 138 for k in loose()):
        return True
    run.say("slime still in the chest", _actor_pos(r, slot))
    return False


def _into_cart(run, key, carts, lo=15, hi=45):
    """Throw the slime on Rocket's head into the next smiley cart that comes by in front of him (it lies 30-110 px ahead; the cart must still be lo..hi px short of his line). True when the slime rides."""
    r = run.real
    ax = 1 if key in (pygame.K_LEFT, pygame.K_RIGHT) else 0
    for _ in range(3):
        r.frame({key})
    slot = next((a[0] for a in _actors(r) if a[0] and a[4] == 138), None)
    if slot is None:
        return False
    old = {}
    for _ in range(1500):
        r.frame(())
        p, hit = r.pos(), False
        for k in carts:
            a, q = _actor_pos(r, k), old.get(k)
            old[k] = a
            if q and abs(a[1 - ax] - p[1 - ax]) < 110 and a[ax] != q[ax]:
                hit |= lo < (p[ax] - a[ax]) * (1 if a[ax] > q[ax] else -1) < hi
        if hit:
            break
    for _ in range(3):
        r.frame({pygame.K_x, key})
    for _ in range(120):
        r.frame(())
        if _actor_pos(r, slot)[2] == 141:
            run.say("slime in the cart")
            for _ in range(500):                                  # the counter drops when the cart leaves the room
                r.frame(())
            return True
    return False


def phase_mountain2(run):
    """Mt. Krakatroda from the arrival (112) to the big locked gate (117). A frozen chest breaks only when a 1000 t weight is thrown at it (113: Kworry, 115: Dragory). Ledges are climbed and left with
    a dash straight at the edge, also with something on his head. The rubble rock of 115 wants the bomb from the top ledge of 116."""
    ok = all(stage(run) for stage in (_mt_kworry, _mt_dragory, _mt_bomb, _mt_gate))
    run.checkpoint("mountain2")
    return ok


def _mt_kworry(run):
    if not _steps(run, "g:420,240 g:500,130 x:R g:140,575 g:300,380 g:265,440 d:L g:285,432 h:R,4 b:R w:60") or not _free_slime(run, 20):
        return False
    if not _steps(run, "g:300,410") or not _into_cart(run, pygame.K_DOWN, (21, 22)):
        run.say("Kworry not in the cart")
        return False
    run.checkpoint("kworry")
    return True


def _mt_dragory(run):
    r = run.real
    if not _steps(run, "g:470,350 g:740,340 x:R g:420,338 d:R d:R g:502,338 d:U g:560,250 g:620,235 x:R"):
        return False
    run.checkpoint("m115")
    way = "g:185,585 d:R g:430,560 g:520,470 g:384,350 g:440,290 g:560,200"
    if not _steps(run, way):
        return False
    for _ in range(10):
        if r.emu.memory.unsigned.read_byte(0x213B260 + 45) >> 2 & 1:    # flag 362: ice broken
            break
        if _actor_pos(r, 13)[2] == 141:                    # a cart has the weight and rides off with it: out of the room and in again puts it back
            back = _steps(run, "g:430,560 d:L g:185,585 g:45,590 x:L w:60 x:R")
            run.say("the cart took the weight: room again", back, _actor_pos(r, 13)[:3], r.pos(), _actor_pos(r, 0)[2:])
            if not (back and _steps(run, way)):
                return False
        ok = _fetch(run, 13) and _steps(run, ("g:530,215 g:440,290 " if r.pos()[1] < 300 else "") + "g:320,365")
        _hold(r, set(), 900, lambda: _actor_pos(r, 13)[2] != 138 or not any(c[1] < 425 and 205 < c[0] < 390 for c in (_actor_pos(r, 8), _actor_pos(r, 9))))   # a cart on the rail (y 408) would take him or the weight along
        if _actor_pos(r, 13)[2] != 138:                    # a hit while waiting: the weight fell, get it before a cart does
            run.say("weight lost while waiting", _actor_pos(r, 13)[:3], r.pos())
            for _ in range(60):
                r.frame(())
            continue
        _hold(r, {pygame.K_DOWN}, 90, lambda: r.pos()[1] > 445)   # straight across, no path finding near the rail
        ok = ok and _steps(run, "g:308,480")
        run.say("weight at the chest", ok, _actor_pos(run.real, 13)[:3])
        _steps(run, "h:R,4 b:R w:80")
    if not _free_slime(run, 34):
        return False
    if not _steps(run, "g:295,490 g:300,435"):
        return False
    for _ in range(4):
        if _steps(run, "g:425,435 g:425,467") and _into_cart(run, pygame.K_RIGHT, (8, 9)):
            break
        run.say("Dragory missed the cart", _actor_pos(r, 4)[:3], r.pos())
        _fetch(run, 4)
    else:
        return False
    run.checkpoint("dragory")
    return True


def _mt_bomb(run):
    r = run.real
    if not _steps(run, "g:600,400 x:R g:60,200 g:60,285 g:200,290 g:275,285 h:R,40 d:R w:30 g:350,240 h:R,40 d:R h:U,40 d:U"):
        return False
    cls = lambda k: r.emu.memory.unsigned.read_short(0x2143b20 + k * 0x11c + 0x18)
    for n in range(10):
        k = _load(run)                                            # the bomb: slot 21, on a second visit slot 1, class 24; next to it lies an empty chest (class 28)
        if k is not None and cls(k) == 24:
            break
        if k is not None:
            run.say("that is a chest, not the bomb", k, _actor_pos(r, k)[:3])
            _steps(run, "b:%s w:60" % "RD"[n % 2])
        _steps(run, "g:400,215 d:U w:20")
    run.checkpoint("m_bomb")
    if _load(run) is None or cls(_load(run)) != 24:
        run.say("no bomb", _actor_pos(r, 21))
        return False
    return True


def _mt_gate(run):
    r = run.real
    for i in range(4):
        _steps(run, "h:D,80 d:D g:350,286 h:L,60 d:L g:200,290 g:70,286 g:62,200 g:62,100 g:30,98 x:L g:384,350 g:440,290 g:530,215 g:%d,%d h:L,3 f:L w:120" % ((545, 130), (536, 126), (530, 122), (540, 118))[i])   # the bomb lands close to him, the rock is just within its reach: another spot each time
        if _room_id(r) == 115 and _steps(run, "g:410,120"):
            break
        run.say("the rock still stands: another bomb", _room_id(r), r.pos())
        if _room_id(r) == 115 and not _steps(run, "g:530,215 g:440,290 g:384,350") or not _mt_bomb(run):
            return False
    else:
        return False
    if not _steps(run, "g:410,40 x:U"):
        return False
    story_control(run, "room 117", limit=4000, skip=60, every=120)
    return _steps(run, "g:410,400 g:330,440 g:240,345 h:U,40 d:U w:20 g:240,240 g:268,235 h:UR,50 g:380,150 g:410,100") and _room_id(r) == 117


def _pile(run):
    """Slots of what Rocket carries in this room, from his head upwards (+0xec = place in the pile; a new pick-up goes on top, B throws the lowest)."""
    r = run.real
    u, p = r.emu.memory.unsigned, r.pos()
    return [k for _, k in sorted((u.read_byte(0x2143b20 + a[0] * 0x11c + 0xec), a[0]) for a in _actors(r)
                                 if a[0] and a[4] == 138 and abs(a[1] - p[0]) + abs(a[2] - p[1]) < 20 and u.read_byte(0x2143b20 + a[0] * 0x11c + 0x3e) == _room_id(r))]


def _throw_all(run, key):
    r = run.real
    for _ in range(4):
        if not _pile(run):
            break
        for _ in range(3):
            r.frame({pygame.K_x, key})
        for _ in range(45):
            r.frame(())


LO, HI = 22, 60


def _catch_raider(run, slots, tries=14, keep=False):
    """Get one of these raiders alone on Rocket's head: walk near the nearest one, hold the charge towards him and let go when he stands in line."""
    r = run.real
    everyone = slots
    for _ in range(tries):
        slots = [n for n in everyone if _actor_pos(r, n)[3] > 0]    # hp 0 = beaten, no use dashing at him
        if not slots or _actor_pos(r, 0)[2] in (117, 23, 26, 30):
            break

        def nearest():
            p = r.pos()
            return min(slots, key=lambda n: abs(_actor_pos(r, n)[0] - p[0]) + abs(_actor_pos(r, n)[1] - p[1]))
        k = nearest()
        x, y = _actor_pos(r, k)[:2]
        if abs(x - r.pos()[0]) + abs(y - r.pos()[1]) > 90:
            _goto(run, x + (50 if x < r.pos()[0] else -50), y, patience=1)
        for i in range(260):
            k = nearest()
            dx, dy = _actor_pos(r, k)[0] - r.pos()[0], _actor_pos(r, k)[1] - r.pos()[1]
            key = (pygame.K_RIGHT if dx > 0 else pygame.K_LEFT) if abs(dx) > abs(dy) else (pygame.K_DOWN if dy > 0 else pygame.K_UP)
            r.frame({pygame.K_z, key})
            if i > 24 and min(abs(dx), abs(dy)) < 12 and LO < max(abs(dx), abs(dy)) < HI or abs(dx) + abs(dy) > 170:
                break
        for _ in range(10):
            r.frame({key})
        for i in range(170):                                      # hit, he flies on in an arc for some 100 frames: run along under him
            x, y, state = _actor_pos(r, k)[:3]
            if state == 138:                                      # got him: away from the other one at once, he knocks everything off Rocket's head
                for _ in range(150):
                    o = [_actor_pos(r, n) for n in slots if n != k and _actor_pos(r, n)[2] not in (138, 152)]
                    if not o or abs(o[0][0] - r.pos()[0]) + abs(o[0][1] - r.pos()[1]) > 140:
                        break
                    dx, dy = r.pos()[0] - o[0][0], r.pos()[1] - o[0][1]
                    r.frame({pygame.K_RIGHT if dx > 0 and r.pos()[0] < 480 else pygame.K_LEFT, pygame.K_DOWN if dy > 0 else pygame.K_UP})
                break
            if state != 128 and i > 45:
                break
            dx, dy = x - r.pos()[0], y - r.pos()[1]
            keys = set()
            if abs(dx) > 2:
                keys.add(pygame.K_RIGHT if dx > 0 else pygame.K_LEFT)
            if abs(dy) > 2:
                keys.add(pygame.K_DOWN if dy > 0 else pygame.K_UP)
            r.frame(keys if state == 128 else {key})
        for _ in range(20):
            r.frame(())
        pile = _pile(run)
        if keep:                                                  # on top of what he has already
            if k in pile:
                return k
            continue
        if len(pile) == 2 and set(pile) <= set(slots):            # both: B throws the lowest
            _steps(run, "b:U w:20")
            pile = _pile(run)
        if len(pile) == 1 and pile[0] in slots:
            return pile[0]
        _throw_all(run, pygame.K_UP)
        if _actor_pos(r, 0)[2] == 117:
            break
    return None


def phase_scale(run):
    """From the gate (117) into 118: a sleeping bomb opens the rubble at the top of the stairs. The statue on the left bowl of the scale in 119 shows what the right bowl wants: Rocket with a fork raider,
    a sleeping bomb and the 1000 t weight on his head, in that order. The weight comes from 117; the pile is built in 118 (a room keeps only the last batch of things carried into it)."""
    r = run.real
    if not _steps(run, "g:500,125 g:610,125 x:R g:90,220"):
        return False
    for _ in range(4):
        if _steps(run, "g:85,300") and _fetch(run, 11):
            _carry(run, "g:200,310 g:470,300 g:545,222 g:560,205")
            _steps(run, "h:R,4 f:R w:120")
        if _steps(run, "g:640,150"):
            break
        run.say("the rubble still stands")
        _steps(run, "g:470,300 g:200,310")
    else:
        return False
    run.checkpoint("rubble118")
    # the two ducks' scene in 119 takes everything off his head: let it play now, with empty hands (flag 384)
    if not _steps(run, "g:736,75 x:R g:75,160 g:110,320 g:240,330"):
        return False
    story_control(run, "ducks", limit=4000, skip=60, every=120)
    if not _steps(run, "g:110,320 g:75,160 g:30,105 x:L"):
        return False
    run.checkpoint("ducks")
    return _scale_loop(run)


def _scale_loop(run):
    r = run.real
    for i in range(6):
        if _scale_weight(run) and _scale_pile(run):
            return True
        run.say("scale: once more from the start,", i + 1, _room_id(r), r.pos(), _actor_pos(r, 0))
        if _room_id(r) == 119:
            _throw_all(run, pygame.K_LEFT)
            _steps(run, "g:300,300 g:110,320 g:75,160 g:30,105 x:L")
        if _room_id(r) not in (117, 118):
            return False
    return False


def _scale_weight(run):
    """The 1000 t weight of 117 into 118, on the floor at about (285, 300), away from the bombs."""
    r = run.real
    _throw_all(run, pygame.K_DOWN)
    if _room_id(r) == 118 and not _steps(run, ("g:600,200 g:550,220 g:470,300 g:200,300 " if r.pos()[0] > 230 else "") + "g:90,220 g:30,172 x:L"):
        return False
    if _room_id(r) == 117 and r.pos()[1] < 200:
        if not _steps(run, "g:500,125 g:400,120 g:330,185 g:283,219 g:240,240 h:D,60 d:D w:20"):
            return False
    if not _steps(run, "g:330,400") or not _fetch(run, 10):
        return False
    if not _carry(run, "g:330,400 g:240,345 h:U,40 d:U g:240,240 g:268,235 h:UR,50 g:330,185 g:400,120 g:500,125 g:610,125 x:R g:90,220 g:200,300 h:R,3"):
        return False
    _throw_all(run, pygame.K_RIGHT)
    run.checkpoint("weight118")
    return True


def _scale_pile(run):
    """118, weight on the floor: raider, bomb, weight onto his head, then to the right bowl in 119."""
    r = run.real
    u = r.emu.memory.unsigned
    for i in range(10):
        weight = next((a[0] for a in _actors(r) if 0 < a[0] < 10 and a[3] == 32 and u.read_byte(0x2143b20 + a[0] * 0x11c + 0x3e) == 118), None)
        if weight is None or _actor_pos(r, 0)[2] in (117, 23, 26, 30) or _room_id(r) != 118:
            run.say("weight gone or Rocket beaten", weight, _actor_pos(r, 0), _room_id(r))
            return False
        _throw_all(run, pygame.K_UP)
        man = _catch_raider(run, (13, 15), tries=5)
        if man is None:                                           # both beaten: they are back after leaving the room, but then the weight is gone
            run.say("no raider", _actor_pos(r, 0))
            return False
        bomb = 11 if i % 2 else 17
        ok = _fetch(run, bomb, tries=3) and _pile(run) == [man, bomb] and _fetch(run, weight, tries=4) and _pile(run) == [man, bomb, weight]
        run.say("pile", _pile(run), "want", [man, bomb, weight], "hearts", _actor_pos(r, 0)[3])
        if not ok:
            continue
        run.checkpoint("pile118")
        if _steps(run, "g:200,310 g:470,300 g:550,220 g:600,200 g:736,75 x:R") and len(_pile(run)) == 3 and _steps(run, "g:75,160 g:110,320 g:300,300 g:384,290 h:D,2 w:240"):
            story_control(run, "scale", limit=4000, skip=60, every=120)
            run.checkpoint("scale")
            down = r.emu.memory.unsigned.read_byte(0x0213B260 + (366 >> 3)) >> (366 & 7) & 1      # out of hearts at the last step: he wakes up at home
            if not down or _room_id(r) != 119:
                run.say("the bridge is not down", down, _room_id(r), _actor_pos(r, 0))
            return bool(down) and _room_id(r) == 119
        run.say("lost the pile on the way", _room_id(r), r.pos(), _pile(run))
        if _room_id(r) == 119:
            return False
    return False


def phase_slival_ring(run):
    """Over the lowered bridge of 119 into 120: Slival waits in the ring and has the key of the big gate. Ends in the tank at the start of the battle (room 32)."""
    r = run.real
    if not _steps(run, "g:310,280 g:310,210 g:310,140 g:410,120 x:R g:300,120 g:440,130"):
        return False
    _hold(r, {pygame.K_RIGHT}, 120, lambda: _actor_pos(r, 0)[2] == 157)
    for _ in range(6000):
        r.frame({pygame.K_z} if r.f % 20 < 4 else set())
        if _room_id(r) in (31, 32) and _actor_pos(r, 0)[2] in (0, 2) and r.pos()[0] > 0:
            break
    run.checkpoint("slival_battle")
    return _room_id(r) in (31, 32)


def phase_slival(run):
    """Slival's tank (200 HP, swords for 28): our ammo is too weak, so he is shot with his own (phase_tank_raid), then the storm over his gun deck into engine room 69."""
    return phase_feathers(run, waits=(260, 310, 40, 150, 0, 200, 90, 370), battle=phase_tank_raid)


def _cut_web(run, slot, tries=6):
    """Carrying a slime knight, right below a web (actor `slot`): Y swings his sword, one stroke cuts it (state 22). Nothing else does: dashes and bombs hang in it, and it never lets Rocket through upwards."""
    r = run.real
    for _ in range(tries):
        for keys, n in (({pygame.K_UP}, 4), ({pygame.K_a}, 4), ((), 40)):
            for _ in range(n):
                r.frame(keys)
        if _actor_pos(r, slot)[2] == 22:
            return True
    return False


def _type(r, k):
    """Actor type byte (+0xb4) of a slot, as in the spawn lists; 0 = empty."""
    return r.emu.memory.unsigned.read_byte(0x2143b20 + k * 0x11c + 0xb4)


def _over_ledge(run, ledge, y):
    """A one-level ledge runs across the room at height `ledge`; when `y` is on its other side, glide over it."""
    r = run.real
    for _ in range(4):
        me = r.pos()
        if ledge is None or (me[1] < ledge) == (y < ledge):
            return True
        up = y < ledge
        _goto(run, me[0], ledge + (18 if up else -20), patience=1)
        _hover(r, pygame.K_UP if up else pygame.K_DOWN)
        for _ in range(20):
            r.frame(())
    return False


def _wing(run, wings, target, tries=6, ledge=None):
    """A chimaera wing flies home with whatever it is thrown at (a living statue nobody can hurt, a freed slime far from any cart). Fetch one of these wings, get in line with actor `target`, throw. True when the target is gone."""
    r = run.real
    kind, room = _type(r, target), _room_id(r)
    gone = lambda: _type(r, target) != kind
    for _ in range(tries):
        if gone() or _room_id(r) != room or _actor_pos(r, 0)[2] in (117, 30):
            break
        if not any(k in wings for k in _pile(run)):
            if _pile(run):
                _throw_all(run, pygame.K_DOWN)
            me = r.pos()
            left = sorted((k for k in wings if _type(r, k) == 48), key=lambda k: abs(_actor_pos(r, k)[0] - me[0]) + abs(_actor_pos(r, k)[1] - me[1]))
            if not left or not any(_over_ledge(run, ledge, _actor_pos(r, k)[1]) and _fetch(run, k, tries=2) for k in left):
                run.say("no wing", left)
                continue
        _over_ledge(run, ledge, _actor_pos(r, target)[1])
        f0 = r.f
        for _ in range(500):                                      # in line with the target, 30-75 px away
            if r.f - f0 > 2500:                                   # no way there
                break
            if _actor_pos(r, 0)[2] == 157:                        # the first wing explains itself
                r.frame({pygame.K_z} if r.f % 24 < 3 else set())
                continue
            x, y = _actor_pos(r, target)[:2]
            dx, dy = x - r.pos()[0], y - r.pos()[1]
            wide = abs(dx) > abs(dy)
            along, across = (dx, dy) if wide else (dy, dx)
            key = (pygame.K_RIGHT if dx > 0 else pygame.K_LEFT) if wide else (pygame.K_DOWN if dy > 0 else pygame.K_UP)
            side = (pygame.K_DOWN if dy > 0 else pygame.K_UP) if wide else (pygame.K_RIGHT if dx > 0 else pygame.K_LEFT)
            if abs(across) < 8 and abs(along) < 75:
                for _ in range(2):
                    r.frame({key})
                for _ in range(3):
                    r.frame({pygame.K_x, key})
                break
            if abs(dx) + abs(dy) > 160:
                _goto(run, x - (60 if dx > 0 else -60), y, patience=1)
                if not _pile(run):
                    break
                continue
            r.frame(({side} if abs(across) >= 6 else set()) | ({key} if abs(along) > 60 else set()))
            if not _pile(run) and _actor_pos(r, 0)[2] != 157:
                break
        _hold(r, set(), 150, gone)
    run.say("wing at", target, "gone" if gone() else "still there", "hearts", _actor_pos(r, 0)[3])
    return gone()


def phase_gate(run):
    """Slival's chest: Flanpa with the key; the big gate of 117 opens (flags 368, 370) -> room 121. The slime knight from the green plate cuts the web before the north exit."""
    r = run.real
    if mapsig(r) != (96, 46):
        run.say("not in Slival's ring", _room_id(r))
        return False
    _goto(run, 630, 96, patience=2)
    _dash(r, pygame.K_RIGHT)
    calm = 0                                                      # two scenes, one in the ring, one at the gate: until the gate is open (flag 370) and Rocket is free
    for _ in range(9000):
        st = _actor_pos(r, 0)[2]
        calm = calm + 1 if st in (0, 2) and r.emu.memory.unsigned.read_byte(FLAGS + (370 >> 3)) >> (370 & 7) & 1 else 0
        if calm > 40:
            break
        r.frame({pygame.K_z} if r.f % 24 < 3 and st == 157 else set())
    if _room_id(r) != 117 or not _steps(run, "x:U"):
        return False
    story_control(run, "inside the mountain", limit=4000, skip=100, every=100)
    run.checkpoint("room121")
    for _ in range(4):
        if _steps(run, "g:317,230 g:317,175") and _fetch(run, 9) and _carry(run, "g:400,115 g:496,110") and _cut_web(run, 10):
            break
    else:
        return False
    ok = _carry(run, "g:496,30 x:U") or _room_id(r) != 121
    story_control(run, "north of 121", limit=4000, skip=60, every=100)
    run.checkpoint("north121")
    return ok and _room_id(r) != 121


def phase_fango(run):
    """From room 132 (knight on his head, raiders do not stop him) up to 135; a dash into the west gate of the ring starts Dan Fango's scene, the flute calls the tank. Ends in control inside the tank (180 HP against our 130)."""
    r = run.real
    if _room_id(r) != 132 or not _steps(run, "g:90,150 g:200,125 g:300,125 g:430,105 g:600,110 g:705,90 x:U"):
        return False
    for _ in range(4):
        _goto(run, 186, 118, patience=2)
        _dash(r, pygame.K_RIGHT)
        for _ in range(60):
            r.frame(())
        if _actor_pos(r, 0)[2] in (157, 28):
            break
    calm = 0
    for _ in range(9000):
        inside = _room_id(r) in (31, 32)
        calm = calm + 1 if inside and _actor_pos(r, 0)[2] in (0, 2) else 0
        if calm > 30:
            run.checkpoint("fango_battle")
            return True
        r.frame({pygame.K_z} if r.f % 24 < 3 and not inside else set())
    return False


def phase_tank_siege(run, limit=60000, up=None, down=None):
    """Tank battle won by the crew: Rocket has himself shot over and waits at the upper edge of the field beside the enemy's ramp, where nobody looks for him; Hooly, Swotsy and Blubba keep firing.
    Our tank may stand at 0 for a long time; the moment the enemy is at 0 too, Rocket is already at his door with nearly all his hearts (phase_storm)."""
    up, down = up or OURS[0], down or OURS[1]
    r = run.real
    u = r.emu.memory.unsigned
    f0, hp, odd = r.f, None, 0
    while r.f - f0 < limit and u.read_short(FOE_HP) > 0:
        room, st, sig = _room_id(r), _actor_pos(r, 0)[2], mapsig(r)
        now = (u.read_short(TANK_HP), u.read_short(FOE_HP))
        if hp is None or abs(sum(now) - sum(hp)) > 9:
            run.say("siege: own %d enemy %d, frame %d, hearts %d" % (now + (r.f - f0, _actor_pos(r, 0)[3])))
            hp = now
        if st in (23, 26, 117):
            run.say("siege: lost", st, sig)
            return False
        if sig not in ((118, 64), (48, 44), (44, 36), (128, 24)):  # a look into the engine room, the battle goes on; a map that stays is the end
            odd += 1
            if odd > 1500:
                run.say("siege: lost", st, sig)
                return False
            r.frame({pygame.K_z} if st == 157 and r.f % 24 < 3 else set())
            continue
        odd = 0
        x, y = r.pos()
        if st not in (0, 2, 138):
            r.frame(())
        elif sig == (128, 24):
            r.frame(({pygame.K_RIGHT} if x < 853 else set()) | ({pygame.K_UP} if y > 20 and (x < 800 or y < 60) else {pygame.K_LEFT} if y > 20 else set()))
        elif room == up:
            _raid_launch(run)
        elif room == down:
            if not (632 < x < 676 and y < 210):
                _tank_walk(run, 654.0, 196.0, radius=8.0)
            _hold(r, {pygame.K_UP}, 200, lambda: _room_id(r) != room)
        else:                                                      # carried into the enemy's tank: out by the door on the left
            _tank_walk(run, 24.0, 330.0, radius=8.0)
            _hold(r, {pygame.K_LEFT}, 100, lambda: _room_id(r) != room)
    run.say("siege over: own %d enemy %d, %d frames" % (u.read_short(TANK_HP), u.read_short(FOE_HP), r.f - f0))
    return u.read_short(FOE_HP) == 0


def phase_fango_tank(run):
    """Dan Fango's tank (180 HP, ours 130): loading at home loses clearly (151 left), in his tank Rocket faints; the siege wins."""
    return phase_feathers(run, waits=(1, 260, 40, 150, 310, 90), battle=phase_tank_siege)


def phase_web122(run):
    """From Dan Fango's ring (135, a dead end) back to 121, the slime knight again, west to 122: he cuts the web of the north-west corridor -> room 123."""
    r = run.real
    if _room_id(r) == 135 and not _steps(run, "g:112,140 x:D"):
        return False
    if _room_id(r) == 132 and not _steps(run, "g:600,110 g:430,105 g:300,125 g:200,125 g:90,150 g:64,250 x:D"):
        return False
    for _ in range(4):
        if _room_id(r) == 122:                                    # lost the knight there: he stands on his plate again
            _steps(run, "g:429,300 x:R")
        if _room_id(r) != 121:
            return False
        if (_steps(run, "g:317,230 g:317,175") and _fetch(run, 9) and _carry(run, "g:200,120 g:40,125 x:L g:112,268") and _cut_web(run, 17, tries=8)
                and _carry(run, "g:112,140 x:L")):
            break
    run.checkpoint("room123")
    return _room_id(r) == 123


def _out_of_bed(run):
    """From Rocket's bed (house 32x56) out into the town (120x76)."""
    r = run.real
    K, sig0 = pygame, mapsig(r)
    if sig0 != (32, 56):
        return sig0 == (120, 76)
    run.layer, run.layer_sig = 1, sig0
    walk_real(run, (211.0, 150.0), radius=4.0, timeout=3000, seg=100)
    _hold(r, {K.K_DOWN}, 500, lambda: r.pos()[1] > 360.0)
    run.layer, run.layer_sig = 0, sig0
    walk_real(run, (124.0, 436.0), radius=4.0, timeout=3000, seg=100)
    _hold(r, {K.K_DOWN}, 120, lambda: mapsig(r) != sig0)
    story_control(run, "town", limit=4000, skip=100, every=60)
    return mapsig(r) == (120, 76)


def _home_to_stage(run, icon, room):
    """Bed -> town -> east bridge -> island map -> stage (icon as in island_map_to_icon); True on arrival in its first room."""
    r = run.real
    if not _out_of_bed(run):
        return False
    phase_day4_trip_to_map(run)
    island_map_to_icon(run, "stage", icon)
    return story_control(run, "arrival", limit=6000, skip=300, every=120) and _room_id(r) == room


def _gate_home(run, walk):
    """Out of a stage by its town gate: `walk` = route to it and the direction; results -> bed with all hearts. True at home in control."""
    r = run.real
    _steps(run, walk)
    for i in range(9000):
        if i > 200 and i % 60 == 0 and mapsig(r) == (32, 56) and has_control(r):
            run.checkpoint("home")
            return True
        r.frame({pygame.K_z} if r.f % 24 < 3 else set())
    return False


def phase_well(run):
    """123 north -> 124: the river runs clockwise round the block; from the left bank (180,243) a charged dash up-right crosses it to the north platform. The well (dash in from below) -> 125: along the
    left wall, up the ledge, the second well -> 112, right beside the town gate. From now on 112 and 125 are one hover apart. Home: ten half hearts again, the gold stays."""
    r = run.real
    K = pygame
    if _room_id(r) == 123 and not _steps(run, "g:280,460 g:280,300 g:280,190 g:220,60 g:280,30 x:U"):
        return False
    for _ in range(5):
        if _room_id(r) != 124:
            break
        if r.pos()[1] > 160:
            _steps(run, "g:150,700 g:180,600 g:180,300 g:180,243")
            for keys, n in (({K.K_z, K.K_UP, K.K_RIGHT}, 60), ({K.K_UP, K.K_RIGHT}, 60), ((), 60)):
                for _ in range(n):
                    r.frame(keys)
        if r.pos()[1] < 160:
            _steps(run, "g:280,125 h:U,40 d:U w:60")
    if _room_id(r) != 125:
        return False
    run.checkpoint("room125")
    for _ in range(5):
        if _room_id(r) != 125 or _actor_pos(r, 0)[2] in (117, 30):
            break
        if r.pos()[1] > 160:
            _steps(run, "g:62,250 g:62,195 d:U")
        if r.pos()[1] < 165:
            _steps(run, "g:225,140 g:272,150 h:U,10 d:U w:60")
    if _room_id(r) != 112:
        return False
    run.checkpoint("room112")
    return _gate_home(run, "g:200,250 h:L,120")


def phase_statues(run):
    """Back to 125 with all hearts (town, map, 112, well). Its north door has three spikes; the game's own rule (ARM9 0x0209a720): they go down (flag 363) when none of the slots 11-13 holds a living statue. Three chimaera wings lie there: each takes one home."""
    r = run.real
    if _room_id(r) == 6 and not _home_to_stage(run, 3, 112) or _room_id(r) == 112 and not _steps(run, "g:300,250 g:424,250"):
        return False
    for _ in range(6):                                            # the rim is one level high: glide over it (a dash bounces off)
        if _room_id(r) == 112:
            _goto(run, 424, 178, patience=2)
            _hover(r, pygame.K_UP)
            _hold(r, set(), 90, lambda: _room_id(r) != 112)
    for _ in range(60):
        r.frame(())
    if _room_id(r) != 125:
        return False
    left = [11, 12, 13]
    for _ in range(8):
        left = [k for k in left if _type(r, k) == 52]
        if not left or _room_id(r) != 125 or _actor_pos(r, 0)[2] in (117, 30):
            break
        me = r.pos()
        _wing(run, (14, 15, 16), min(left, key=lambda k: abs(_actor_pos(r, k)[0] - me[0]) + abs(_actor_pos(r, k)[1] - me[1])), ledge=167)
    open_ = lambda: r.emu.memory.unsigned.read_byte(FLAGS + (363 >> 3)) >> (363 & 7) & 1
    story_control(run, "spikes", limit=1500, skip=60, every=60)
    run.checkpoint("spikes")
    run.say("statues left", left, "spikes open", open_())
    return bool(open_())


def phase_pot_belly(run):
    """125 north (spikes down) -> 126: the statue there fills all hearts, door opens -> 127, Pot Belly (actor slot 32, 14 hits). He throws bombs (type 5), wings (48) and cannons about and mostly hits himself: keeping clear of him and of
    whatever lies near is enough (3 of 3 tries, the one that only dodged was the fastest: 11,078 frames, no heart lost). Never call has_control in the doorway: it presses keys and walks him back out."""
    r = run.real
    K = pygame
    if _room_id(r) == 125:
        _over_ledge(run, 167, 120)
        _goto(run, 164, 78, patience=2)
    last, idle = None, 0
    for i in range(9000):                                         # up through 126 and the talk before the fight
        room, st = _room_id(r), _actor_pos(r, 0)[2]
        idle = idle + 1 if room == 127 and st in (0, 2, 4, 10) else 0
        if idle > 40:
            break
        r.frame(({K.K_z} if r.f % 24 < 3 else set()) if st == 157 else set() if room == 127 else {K.K_UP})
    if _room_id(r) != 127:
        return False
    run.checkpoint("pot_belly")

    def away(x, y):
        mx, my = r.pos()
        dx, dy, keys = mx - x, my - y, set()
        if abs(dx) >= abs(dy) or my < 230 or my > 455:
            keys.add(K.K_RIGHT if (dx >= 0 and mx < 320) or mx < 64 else K.K_LEFT)
        if abs(dy) >= abs(dx) or mx < 64 or mx > 320:
            keys.add(K.K_DOWN if (dy >= 0 and my < 455) or my < 225 else K.K_UP)
        for _ in range(2):
            r.frame(keys)
    start = r.f
    while r.f - start < 40000:
        me, boss, mine = r.pos(), _actor_pos(r, 32), _actor_pos(r, 0)
        if boss[3] != last:
            run.say("Pot Belly", boss[3], "hearts", mine[3])
            last = boss[3]
        if boss[3] <= 0 or mine[2] in (157, 117, 30) or _room_id(r) != 127:
            break
        if mine[2] not in (0, 2, 4, 10):
            r.frame(set())
            continue
        if _pile(run):
            _throw_all(run, K.K_DOWN)
            continue
        near = [p for p in (_actor_pos(r, k) for k in range(8, 20) if _type(r, k) in (5, 22)) if abs(p[0] - me[0]) + abs(p[1] - me[1]) < 64]
        if near:
            away(*near[0][:2])
        elif abs(boss[0] - me[0]) + abs(boss[1] - me[1]) < 70:
            away(*boss[:2])
        else:
            r.frame(set())
    if _actor_pos(r, 32)[3] > 0:
        return False
    idle = 0
    for i in range(6000):                                         # his last words, Krak Pot asks to be carried home
        st = _actor_pos(r, 0)[2]
        idle = idle + 1 if i > 300 and st in (0, 2, 4, 10) else 0
        if idle > 60:
            break
        r.frame({K.K_z} if st not in (0, 2, 4, 10) and r.f % 24 < 3 else set())
    run.checkpoint("krak_pot")
    return bool(r.flag(382))


def phase_krak_home(run):
    """The coins, then Krak Pot (actor slot 60) on the head and onto the round plate in the middle (192,376): both are home, end of the mountain."""
    r = run.real
    for p in ((160, 262), (180, 282), (200, 300), (165, 300), (150, 280), (230, 300), (230, 275)):
        _goto(run, *p, patience=1)
    if not _fetch(run, 60):
        return False
    _goto(run, 192, 320, patience=2)
    if _room_id(r) == 127:
        _goto(run, 192, 376, patience=2)
    for _ in range(900):                                          # the plate asks first: A
        if _room_id(r) != 127:
            break
        r.frame({pygame.K_z} if _actor_pos(r, 0)[2] == 157 and r.f % 24 < 3 else set())
    ok = _room_id(r) != 127 and story_control(run, "home", limit=12000, skip=300, every=120)
    run.checkpoint("krak_home")
    return bool(ok) and _room_id(r) == 6


def phase_alchemy(run):
    """Leaving the house after Krak Pot came home starts the alchemy tutorial by itself (room 57, his waggon): A makes the iron shield, then the list has to be closed with B alone (A opens it again). Flags 222, 223."""
    r = run.real
    _out_of_bed(run)
    idle = 0
    for i in range(12000):
        st = _actor_pos(r, 0)[2]
        idle = idle + 1 if i > 200 and r.flag(223) and _room_id(r) != 57 and st in (0, 2, 4, 10) else 0
        if idle > 60:
            break
        back = r.flag(222) and _room_id(r) == 57 and i % 1500 > 700
        r.frame(set() if st in (0, 2, 4, 10) or r.f % 24 >= 3 else {pygame.K_x} if back else {pygame.K_z})
    run.checkpoint("alchemy")
    return bool(r.flag(223)) and mapsig(r) == (120, 76)


def phase_backwoods(run):
    """East bridge: Bo's letter (flags 224-226, 627 'Stage 4 Appears'), then the island map and stage 4 (icon 4)."""
    r = run.real
    for _ in range(3):
        phase_day4_trip_to_map(run)
        _hold(r, set(), 200, lambda: _actor_pos(r, 0)[2] == 31)
        if _actor_pos(r, 0)[2] == 31:
            break
        story_control(run, "letter", limit=8000, skip=200, every=60)
        if _actor_pos(r, 0)[2] == 31:
            break
    if not r.flag(627):
        return False
    island_map_to_icon(run, "backwoods", 4)
    ok = story_control(run, "Backwoods", limit=6000, skip=300, every=120)
    run.checkpoint("backwoods")
    run.say("Backwoods room", _room_id(r))
    return bool(ok) and bool(r.flag(635))


def _ring_battle(run, room, y):
    """Backwoods hub 138, exit on the right at height y -> arena `room`; a dash into the west gate of the ring of fire starts the scene, the flute calls the tank. Ends in control inside the tank."""
    r = run.real
    if _room_id(r) == 137 and not _steps(run, "g:400,150 g:490,110 x:R w:60"):
        return False
    if _room_id(r) == 138 and not _steps(run, ("g:300,560 " if r.pos()[0] < 200 else "g:352,%d " % r.pos()[1]) + "g:352,%d g:400,%d x:R w:60" % (y, y)):
        return False
    return _room_id(r) == room and _ring_call(run)


def _ring_call(run):
    """In an arena room: dash into the west gate of the ring of fire, talk, flute, until he has control inside the tank."""
    r, room = run.real, _room_id(run.real)
    for _ in range(4):
        _goto(run, 186, 118, patience=2)
        _dash(r, pygame.K_RIGHT)
        for _ in range(60):
            r.frame(())
        if _actor_pos(r, 0)[2] in (157, 28):
            break
    calm = 0
    for _ in range(9000):
        inside = _room_id(r) in (31, 32)
        calm = calm + 1 if inside and _actor_pos(r, 0)[2] in (0, 2) else 0
        if calm > 30:
            run.say("ring battle, room", room, "HP", r.emu.memory.unsigned.read_short(TANK_HP), "against", r.emu.memory.unsigned.read_short(FOE_HP))
            run.checkpoint("ring_%d" % room)
            return True
        r.frame({pygame.K_z} if r.f % 24 < 3 and not inside else set())
    return False


AMMO_LIST = 0x0213B0D8                           # what the tank carries: 30 item numbers, the best first (0x65 boulder, 0x0d shell, 0x27 girder, 0x30 chimaera wing, 0x3c iron shield)


def _cid_remove(run, item):
    """Cid's 'Remove ammo': one piece of `item` from the tank into the swag (the Slimechanic only takes parts from there)."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    have = [u.read_byte(AMMO_LIST + k) for k in range(30)]
    if item not in have or not _goto(run, 152, 168, patience=2):
        return False
    n = have.index(item)
    for _ in range(30):
        r.frame({K.K_UP})
    _press(r, (K.K_x, K.K_z, K.K_z, K.K_z), gap=130)
    _shot_wait(run, 160)
    _press(r, (K.K_z, K.K_x, K.K_DOWN, K.K_z), gap=70)
    _press(r, (K.K_RIGHT,) * (n % 5) + (K.K_DOWN,) * (n // 5), gap=40)
    _press(r, (K.K_z,), gap=60)
    ok = [u.read_byte(AMMO_LIST + k) for k in range(30)].count(item) < have.count(item)
    _press(r, (K.K_x,), gap=90)                                   # back to the menu, cursor on its first line again
    _press(r, (K.K_DOWN,) * 4 + (K.K_z,), gap=60)                 # Quit (the line above it is 'Remove all')
    for _ in range(90):
        r.frame(set())
    _press(r, (K.K_z, K.K_z), gap=250)                            # fill the gap with boulders: yes; happy: yes (B would be no)
    calm = 0
    for _ in range(3000):
        st = _actor_pos(r, 0)[2]
        calm = calm + 1 if st in (0, 2) and r.pos()[0] > 0 else 0
        if calm > 60:
            break
        r.frame({K.K_x} if r.f % 40 < 3 and st == 157 else set())
    return ok


def _buy_hp(run, line, page=0):
    """The Slimechanic at (93,162): line `line` (0 = 'HP Taster') of his page `page` (four of them from stage 6 on). True when the tank has more HP."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    before = u.read_short(TANK_HP + 2)
    _goto(run, 93, 164, patience=3)
    for _ in range(20):
        r.frame({K.K_UP})
    _press(r, (K.K_x, K.K_z, K.K_z, K.K_z), gap=170)
    _press(r, (K.K_RIGHT,) * page + (K.K_DOWN,) * line + (K.K_z,), gap=90)
    for _ in range(1500):
        if u.read_short(TANK_HP + 2) != before:
            break
        r.frame({K.K_z} if r.f % 40 < 3 else set())
    calm = 0
    for _ in range(4000):
        st = _actor_pos(r, 0)[2]
        calm = calm + 1 if st in (0, 2) and r.pos()[0] > 0 else 0
        if calm > 40:
            break
        r.frame({K.K_x} if r.f % 40 < 3 and calm == 0 else set())
    run.say("tank HP", before, "->", u.read_short(TANK_HP + 2), "gold", r.gold())
    return u.read_short(TANK_HP + 2) > before


def phase_tank_up(run):
    """Workshop before Backwoods: Cid loads what came home (wings, shields, a sword), the girder comes out again and pays with 150 G for 'A Lot of HP' (+30), then Cid fills the gap."""
    r = run.real
    u = r.emu.memory.unsigned
    if not _into_workshop(run) or not _cid_refill(run):
        return False
    if r.gold() >= 150 and u.read_short(TANK_HP + 2) < 160 and _cid_remove(run, 0x27):
        _buy_hp(run, 2)
        _cid_refill(run)
    run.say("tank", u.read_short(TANK_HP + 2), "HP, ammo", " ".join("%02x" % u.read_byte(AMMO_LIST + k) for k in range(30)))
    _goto(run, 90, 215)
    _goto(run, 60, 258)
    _hold(r, {pygame.K_LEFT}, 60, lambda: mapsig(r) == (120, 76))
    for _ in range(60):
        r.frame(set())
    run.checkpoint("tank_up")
    return mapsig(r) == (120, 76)


def _arena_chest(run):
    """The exit of a won arena stays shut until the gold chest (384,88) is open: a captive, talk, a look at the hub's spikes (one goes down), back."""
    r, here = run.real, _room_id(run.real)
    for _ in range(3):
        _goto(run, 310, 100)
        _dash(r, pygame.K_RIGHT)
        for _ in range(40):
            r.frame(())
        if _actor_pos(r, 0)[2] in (157, 142):
            break
    for _ in range(4000):
        if _actor_pos(r, 0)[2] == 0 and _room_id(r) == here:
            break
        r.frame({pygame.K_z} if _actor_pos(r, 0)[2] == 157 and r.f % 24 < 3 else set())
    for _ in range(60):
        r.frame(())


def _wood(run, room, y, flag):
    """One of the three Woodlums of the Backwoods: ring, tank battle by loading at home, storm (again from the battle's start when lost), back into the hub."""
    r = run.real
    if _room_id(r) in (140, 141, 142, 145, 146, 147) and _room_id(r) != room:      # 145-147 are the arenas after the battle
        _steps(run, "g:60,120 x:L w:60")
    if not r.flag(flag):
        if not _ring_battle(run, room, y) or not phase_feathers(run, waits=(1, 90, 260, 40, 150, 310)):
            return False
        story_control(run, "ring", limit=4000, skip=200, every=60)
    run.say("won flag", flag, r.flag(flag), "room", _room_id(r))
    if _room_id(r) in (145, 146, 147):
        _arena_chest(run)
    run.checkpoint("wood_%d" % room)
    return bool(r.flag(flag))                                     # 393 / 394 / 395 '4D / 4E / 4F Saw Winning Event'


def phase_wood1(run):
    """Arena 141, 200 HP (engine room 64x56)."""
    return _wood(run, 141, 335, 394)


def phase_wood2(run):
    """Arena 142, 250 HP."""
    return _wood(run, 142, 145, 395)


def phase_wood3(run):
    """Arena 140, 350 HP."""
    return _wood(run, 140, 545, 393)


def phase_bo_ring(run):
    """All three spikes down: hub 138, through the spike door into 143 (leaves), right into the last arena: Slival's tank."""
    r = run.real
    if _room_id(r) in (145, 146, 147) and not _steps(run, "g:60,120 x:L w:60"):
        return False
    if _room_id(r) == 138 and not _steps(run, "g:352,200 g:230,130 g:168,130 x:U w:60"):
        return False
    if _room_id(r) == 143 and not _steps(run, "g:200,110 g:310,110 x:R w:60"):
        return False
    run.say("last arena, room", _room_id(r), r.pos())
    return _ring_call(run)


def _battles(run, name, waits, battle, storms=(True, False, True, False)):
    """From inside the own tank: battle and storm from one start point with other waits until both are won; an opened tank is stormed at several moments."""
    r = run.real
    u = r.emu.memory.unsigned
    if _room_id(r) not in (31, 32):
        return False
    start, opened = os.path.join(run.out, name + "_start.dst"), os.path.join(run.out, name + "_open.dst")
    r.save(start)
    for n, w in enumerate(waits):
        if n:
            r.load(start)
        for _ in range(1 + w):
            r.frame(())
        ok = battle()
        run.say(name, "try", n + 1, "tank", u.read_short(FOE_HP), "own", u.read_short(TANK_HP), "hearts", _actor_pos(r, 0)[3])
        if ok:
            r.save(opened)
        for k, escort in enumerate(storms if ok else ()):
            if k:
                r.load(opened)
                for _ in range(1 + 19 * (k // 2)):
                    r.frame(())
            if phase_storm(run, escort=escort):
                run.say(name, "try", n + 1, "won, storm", k + 1)
                return True
    return False


def phase_slival2(run):
    """Slival's tank in the Backwoods (300 HP): over to his gun deck, he never gets to shoot much, the own tank keeps its HP (2 of 5 battles, then every storm; loading at home empties his tank, too, but
    the race afterwards is lost with the own tank at 0). Then the gold chest: Bo, results, home."""
    r = run.real
    if _room_id(r) != 148:
        if not _battles(run, "slival2", (200, 30, 1, 60, 100, 150, 250, 310, 260, 90, 120, 5), lambda: phase_tank_harass(run, hearts=2, limit=40000)):
            return False
        story_control(run, "ring", limit=6000, skip=200, every=60)
    _arena_chest(run)
    for _ in range(6000):
        if _room_id(r) == 6 and _actor_pos(r, 0)[2] == 0:
            break
        r.frame({pygame.K_z} if r.f % 24 < 3 else set())
    for _ in range(60):
        r.frame(())
    run.say("Bo saved", r.flag(398), "room", _room_id(r), r.pos())
    run.checkpoint("bo_saved")
    return bool(r.flag(398)) and _room_id(r) == 6


def phase_callmigh(run):
    """Bo at home, the Goonins come in (flag 227); out of the house, east bridge: Goosashi (228-230, 628 'Stage 5 Appears'), island map, stage 5."""
    r = run.real
    _out_of_bed(run)
    if _room_id(r) == 6 and not _steps(run, "g:132,240 g:132,330 g:132,390 x:D w:60"):
        return False
    for _ in range(4):
        if _actor_pos(r, 0)[2] != 31:
            phase_day4_trip_to_map(run)
            _hold(r, set(), 200, lambda: _actor_pos(r, 0)[2] == 31)
        if _actor_pos(r, 0)[2] == 31 and r.flag(628):
            break
        story_control(run, "Goosashi", limit=9000, skip=200, every=60)
    if not r.flag(628):
        return False
    island_map_to_icon(run, "Callmigh Bluff", 5)
    ok = story_control(run, "Callmigh Bluff", limit=6000, skip=300, every=120)
    run.checkpoint("callmigh")
    run.say("Callmigh Bluff room", _room_id(r))
    return bool(ok) and bool(r.flag(636))


def _saved(run):
    """The slimes that are home, newest first (0x022143a9 = how many, the list stands before it)."""
    u = run.real.emu.memory.unsigned
    return [u.read_byte(0x02214345 + k) for k in range(min(u.read_byte(0x022143a9), 100))]


def _slimes_on(run):
    """Actor slots of the freed slimes on Rocket's head (type 152 + number)."""
    return [k for k in _pile(run) if _type(run.real, k) >= 152]


def _lying(run, far=320):
    """Freed slimes (type 152 + number) of this room that are not on Rocket's head and not on a cart, near him."""
    r = run.real
    u, here, p = r.emu.memory.unsigned, _room_id(r), r.pos()
    on = _pile(run)
    return [a[0] for a in _actors(r) if a[0] and a[0] not in on and _type(r, a[0]) >= 152 and u.read_byte(0x2143b20 + a[0] * 0x11c + 0x3e) == here and _actor_pos(r, a[0])[2] not in (141, 140) and
            abs(a[1] - p[0]) + abs(a[2] - p[1]) < far]


def _haul(run, text, want=1):
    """_steps with freed slimes on his head: before every step what a raider has knocked off is fetched again, and a step that lost something is done again. False when none is left or he fainted."""
    r = run.real
    for step in text.split():
        for _ in range(8):
            if _actor_pos(r, 0)[2] in (117, 30, 23, 26):
                return False
            _hold(r, set(), 200, lambda: _actor_pos(r, 0)[2] in (0, 2, 4, 10))
            for k in _lying(run):
                run.say("lies there", k, _type(r, k), _actor_pos(r, k)[:3], "hearts", _actor_pos(r, 0)[3])
                _fetch(run, k, tries=3)
            room = _room_id(r)
            done = _steps(run, step)
            if _room_id(r) != room:
                break
            if done and not _lying(run):
                break
    return len(_slimes_on(run)) >= want


def _send_all(run, key, carts, stand, tries=8):
    """At the rail: throw what is on Rocket's head into the carts, one by one; what misses is picked up again. True when nothing is left to send."""
    r = run.real
    for _ in range(tries * max(1, len(_pile(run)))):
        if not _pile(run):
            lost = _lying(run)
            if not lost or not _fetch(run, lost[0], tries=3):
                return not lost
        _goto(run, *stand, patience=2)
        _off_cart(run)
        _into_cart(run, key, carts)
        if _actor_pos(r, 0)[2] in (117, 30):
            return False
    return not _pile(run)


def _legs(run, legs, tries=3):
    """Route in legs (text, test): a leg is walked again while its test fails (a raider's hit throws him off the way)."""
    for text, there in legs:
        for t in range(tries):
            if there() or _actor_pos(run.real, 0)[2] in (117, 30, 23, 26):
                break
            run.say("leg", text[:40], "try", t + 1, "room", _room_id(run.real), [round(v) for v in run.real.pos()], _actor_pos(run.real, 0)[2:])
            (_carry if _load(run) is not None and "b:" not in text else _steps)(run, text)
        if not there():
            run.say("leg failed:", text, _room_id(run.real), [round(v) for v in run.real.pos()], _actor_pos(run.real, 0)[2:])
            return False
    return True


def _bluff_up(run, level=4, start=0):
    """Callmigh Bluff from 152 up to cave level 4 (154, y < 1000). Every level has a rope out of the well of the level below (hover up); between the ropes the way goes out onto the cliff's platforms (153) and
    in by the other cave door. The red chest at (392,1656) is a mimic. Level 3's gold chest: Duke Swellington, who rides along (first visit). level=3: stops on level 3's right platform (153, (458,1750))."""
    r = run.real
    x, y, room = (lambda: r.pos()[0]), (lambda: r.pos()[1]), (lambda: _room_id(r))
    legs = [
        ("g:200,330 g:250,60 x:U w:40", lambda: room() == 153),
        ("g:225,3040 g:225,2860 g:384,2850 g:384,2700 x:U w:40", lambda: room() == 154),
        ("g:432,2530 d:U w:20 b:D g:432,2404 c:12 w:30", lambda: y() < 2300),                                                # level 1 -> 2
        ("g:380,2010 g:350,2080 g:430,2190 x:D w:40", lambda: room() == 153),
        ("g:80,2258 h:U,30 d:U x:U w:30", lambda: room() == 154),
        ("g:190,2140 g:200,2040 g:112,1985 g:112,1945 c:12 w:30", lambda: y() < 1800),                                       # -> 3
        ("g:64,1500 g:90,1555 g:120,1530 g:250,1518 g:370,1518 g:412,1550 g:455,1580 g:458,1690 x:D w:20", lambda: room() == 153),
        ("g:458,1822 g:370,1815 g:270,1800 g:170,1812 g:64,1825 g:64,1740 x:U w:20", lambda: room() == 154),
        ("g:110,1640 g:180,1650 g:210,1645 g:205,1500 g:208,1480", lambda: y() < 1500)]
    if level == 2:
        return _legs(run, legs[start:4], tries=4)
    if level == 3:
        return _legs(run, legs[start:7], tries=4)
    if not _legs(run, legs[start:], tries=4):
        return False
    _dash(r, pygame.K_UP)
    story_control(run, "Duke", limit=4000, skip=60, every=60)
    for _ in range(9):                                            # the water runs round: down on the left, right along the bottom, up on the right; out at (356,1440). A Duke lost on the way stays behind
        if y() < 1000 or _actor_pos(r, 0)[2] in (117, 30):
            break
        run.say("basin", [round(v) for v in r.pos()], _actor_pos(r, 0)[2:], "pile", _pile(run))
        if x() < 352:
            if x() < 232:
                _goto(run, 222, 1540, patience=2)
                _hold(r, {pygame.K_RIGHT}, 60, lambda: x() > 240)
            if x() < 300 and y() < 1640:
                _hold(r, {pygame.K_DOWN}, 400, lambda: y() > 1645)
            if y() > 1600:
                _hold(r, {pygame.K_RIGHT}, 300, lambda: x() > 334)
            _hold(r, {pygame.K_UP, pygame.K_RIGHT}, 600, lambda: x() > 372)
        if x() >= 352 and y() < 1500:
            _steps(run, "g:424,1430 c:12 w:30")
    return y() < 1000


def phase_bluff(run):
    """Callmigh Bluff, first visit. Level 4 is shut by crystal walls, but the parents sit in the chests behind one: walk up to it and Big Daddy breaks out himself (flag 426), then home."""
    r = run.real
    if not _bluff_up(run):
        return False
    _steps(run, "g:376,1000 g:376,1105")
    _hold(r, {pygame.K_LEFT}, 200, lambda: _actor_pos(r, 0)[2] == 157)
    for _ in range(9000):
        if _room_id(r) == 6 and _actor_pos(r, 0)[2] == 0:
            break
        r.frame({pygame.K_z} if r.f % 24 < 3 else set())
    for _ in range(60):
        r.frame(())
    run.checkpoint("bluff")
    return bool(r.flag(426)) and _room_id(r) == 6


def _floor(r):
    """(cells of 8 px Rocket can walk to from where he stands, exits: code -> [all cells of each group, reachable cells])."""
    sc = RealScene(r)
    start = (int(r.pos()[0]) // 8, int(r.pos()[1]) // 8, sc.rocket.layer)
    done = {(start[0] + a, start[1] + b, start[2]) for a in (-1, 0, 1) for b in (-1, 0, 1) if (a, b) == (0, 0) or not sc.solid((start[0] + a) * 8 + 4, (start[1] + b) * 8 + 4)}      # half in a wall: the cells next to it count as well
    todo = collections.deque(done)
    near = ((1, 0), (-1, 0), (0, 1), (0, -1))
    while todo:                                                   # cells 0x23 / 0x24 / 0x36 (stairs) change the height he walks on
        x, y, lay = todo.popleft()
        if sc.upper:
            c = sc.layer_code_on(x * 8 + 4, y * 8 + 4, lay)
            to = (1,) if c in (0x23, 0x36, 0x37) else (0,) if c == 0x24 else (lay,)
        else:
            to = (0, 1, 2) if sc.layer_code(x * 8 + 4, y * 8 + 4) in (0x23, 0x24, 0x36) else (lay,)
        for lay2 in to:
            sc.rocket.layer = lay2
            for a, b in near:
                m = (x + a, y + b, lay2)
                if m not in done and 0 <= m[0] < sc.W and 0 <= m[1] < sc.H and not sc.solid(m[0] * 8 + 4, m[1] * 8 + 4):
                    done.add(m)
                    todo.append(m)
    seen = {(x, y) for x, y, _ in done}
    cells = collections.defaultdict(set)
    for k, c in enumerate(sc.plane1):
        if 0x10 <= c < 0x23:
            cells[c].add((k % sc.W, k // sc.W))
    out = {}
    for c, g in cells.items():
        out[c] = (g, [q for q in g if q in seen or any((q[0] + a, q[1] + b) in seen for a, b in near)])
    return sc.W, sc.H, seen, out


def _exit(run, code, to=None, tries=8):
    """Walk through the room's exit `code` (0x10...) into the next room, with whatever freed slimes lie about or sit on his head. True when he got out (into room `to`)."""
    r = run.real
    here, had, caught = _room_id(r), _slimes_on(run), None
    for t in range(tries):
        if _actor_pos(r, 0)[2] in (117, 30, 23, 26):
            return False
        _hold(r, set(), 300, lambda: _actor_pos(r, 0)[2] in (0, 2, 4, 10))
        if _room_id(r) != here:                                   # the last walk already took him through a door
            run.say("room", here, "->", _room_id(r), "on the walk")
            return to is None or _room_id(r) == to
        for k in _lying(run) + [k for k in _lying(run, 3000) if k in had and k not in _lying(run)]:
            _fetch(run, k, tries=3)
        W, H, seen, out = _floor(r)
        g, near = out.get(code, ((), []))
        if not near:
            run.say("exit %02x of room %d not reachable from" % (code, here), [round(v) for v in r.pos()])
            _hold(r, set(), 120, lambda: False)
            _off_cart(run)
            continue
        xs, ys = sorted(a for a, _ in near), sorted(b for _, b in near)
        p = min(near, key=lambda q: abs(q[0] - xs[len(xs) // 2]) + abs(q[1] - ys[len(ys) // 2]))
        last = r.pos()
        _goto(run, p[0] * 8 + 4, p[1] * 8 + 4, patience=2)
        last = r.pos() if _room_id(r) == here else (p[0] * 8, p[1] * 8)
        _off_cart(run)
        if _room_id(r) == here and abs(r.pos()[0] - p[0] * 8 - 4) + abs(r.pos()[1] - p[1] * 8 - 4) > 30:
            if caught and abs(caught[0] - r.pos()[0]) + abs(caught[1] - r.pos()[1]) < 8:      # held by a post or a corner, twice at the same spot: a few steps aside, another one each time
                for key in ((pygame.K_UP, pygame.K_LEFT), (pygame.K_DOWN, pygame.K_LEFT), (pygame.K_UP, pygame.K_RIGHT), (pygame.K_DOWN, pygame.K_RIGHT))[t % 4]:
                    _hold(r, {key}, 24, lambda: _room_id(r) != here)
            caught = r.pos()
            continue
        if _room_id(r) == here and (_lying(run) or t < tries - 2 and any(k in had for k in _lying(run, 3000))):      # one was knocked off on the way
            continue
        edge = {pygame.K_UP: min(b for _, b in g), pygame.K_DOWN: H - 1 - max(b for _, b in g), pygame.K_LEFT: min(a for a, _ in g), pygame.K_RIGHT: W - 1 - max(a for a, _ in g)}
        for key in sorted(edge, key=edge.get):
            if _room_id(r) != here:
                break
            _hold(r, {key}, 90, lambda: _room_id(r) != here)
        if _room_id(r) != here:
            if abs(last[0] - p[0] * 8) + abs(last[1] - p[1] * 8) > 120:
                run.say("wrong way out of room", here, last, "->", _room_id(r))
            for i in range(200):
                r.frame({pygame.K_z} if _actor_pos(r, 0)[2] == 157 and r.f % 24 < 3 else set())
            run.say("room", here, "->", _room_id(r), "pile", [(k, _type(r, k)) for k in _pile(run)], "hearts", _actor_pos(r, 0)[3])
            return to is None or _room_id(r) == to
    return False


def _wells(r):
    """Wells of the room whose rim can be reached: (exit code, centre x, y, place to hop from, key). A well is a round patch of exit cells inside the room with a rim one step high."""
    keys = ((0, 1, pygame.K_UP), (-1, 0, pygame.K_RIGHT), (1, 0, pygame.K_LEFT), (0, -1, pygame.K_DOWN))
    W, H, seen, out = _floor(r)
    found = []
    out = dict(out)
    out[8] = ({(k % W, k // W) for k, c in enumerate(RealScene(r).plane1) if c == 8}, [])      # room 180's seventh well is marked 8
    for code, (cells, _) in out.items():
        left = set(cells)
        while left:
            todo, g = [left.pop()], []
            while todo:
                x, y = todo.pop()
                g.append((x, y))
                for m in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if m in left:
                        left.discard(m)
                        todo.append(m)
            xs, ys = [a for a, _ in g], [b for _, b in g]
            if min(xs) < 2 or min(ys) < 2 or max(xs) > W - 3 or max(ys) > H - 3 or max(xs) - min(xs) > 6 or max(ys) - min(ys) > 6 or len(g) < 6:
                continue
            cx, cy = (min(xs) + max(xs) + 1) * 4, (min(ys) + max(ys) + 1) * 4
            for dx, dy, key in keys:
                q = next(((cx + dx * d, cy + dy * d) for d in (40, 44, 48) if (int(cx + dx * d) // 8, int(cy + dy * d) // 8) in seen), None)
                if q:
                    found.append((code, cx, cy, q, key))
                    break
    return found


def _well(run, code, tries=5):
    """Hover over the rim into the well with this exit code."""
    r = run.real
    here = _room_id(r)
    for _ in range(tries):
        _hold(r, set(), 200, lambda: _actor_pos(r, 0)[2] in (0, 2))
        w = [a for a in _wells(r) if a[0] == code]
        if not w:
            run.say("no way to the well %02x of room %d from" % (code, here), [round(v) for v in r.pos()])
            return False
        _goto(run, *w[0][3], patience=2)
        _hover(r, w[0][4], after=0)
        _hold(r, {w[0][4]}, 60, lambda: _room_id(r) != here or _actor_pos(r, 0)[2] == 142)
        _hold(r, set(), 200, lambda: _room_id(r) != here)         # hands off while he falls: 'up' would catch the rope and take him straight out again
        if _room_id(r) != here:
            _hold(r, set(), 120, lambda: False)
            run.say("well %02x of room" % code, here, "->", _room_id(r), [round(v) for v in r.pos()], "pile", _pile(run))
            return True
    return False


def _foes(run, far):
    """Raiders and beasts (hp 1-8, no freed slime) of this room nearer than `far`: [(distance, x, y)]."""
    r = run.real
    u, here, p = r.emu.memory.unsigned, _room_id(r), r.pos()
    out = []
    for a in _actors(r):
        if a[0] and a[3] in (18, 20, 22, 24, 26, 28) and _type(r, a[0]) < 152 and a[4] not in (138, 141) and u.read_byte(0x2143b20 + a[0] * 0x11c + 0x3e) == here and 0 < _actor_pos(r, a[0])[3] < 9:
            d = math.hypot(a[1] - p[0], a[2] - p[1])
            if d < far:
                out.append((d, a[1], a[2]))
    return sorted(out)


def _wait(run, n, cond=lambda: False, near=48):
    """Stand and wait, but not for the raiders: one that comes near is met with a dash away from it (else he is picked up and thrown about for ever)."""
    r = run.real
    t0 = r.f
    while r.f - t0 < n and not cond():
        if _actor_pos(r, 0)[2] == 139:                            # a cart ran him over (at a rail's end again and again): off the rail sideways as soon as he can move
            u, here = r.emu.memory.unsigned, _room_id(r)
            cart = min((a for a in _actors(r) if a[0] and a[3] == 32 and u.read_byte(0x2143b20 + a[0] * 0x11c + 0x3e) == here), key=lambda a: abs(a[1] - r.pos()[0]) + abs(a[2] - r.pos()[1]), default=None)
            flat = cart is None or abs(cart[2] - r.pos()[1]) < abs(cart[1] - r.pos()[0])
            _hold(r, set(), 400, lambda: _actor_pos(r, 0)[2] in (0, 2, 141, 159, 117))
            U, D, L, R_ = pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT
            W, H, _, _ = _floor(r)                                # a rail ends in a doorway: away from the wall and off the rail at the same time
            inward = (R_ if r.pos()[0] < W * 4 else L) if flat else (D if r.pos()[1] < H * 4 else U)
            at = r.pos()
            for key in ((U, D) if flat else (L, R_)):
                _hold(r, {key, inward}, 70, lambda: abs(r.pos()[1 if flat else 0] - at[1 if flat else 0]) > 36 or _actor_pos(r, 0)[2] == 139)
                if abs(r.pos()[1 if flat else 0] - at[1 if flat else 0]) > 25 or _actor_pos(r, 0)[2] == 139:
                    break
            continue
        foe = _foes(run, near) if _actor_pos(r, 0)[2] in (0, 2) else ()
        if not foe:
            r.frame(())
            continue
        _, x, y = foe[0]
        _, _, seen, _ = _floor(r)
        px, py = r.pos()
        room = lambda kx, ky: sum((int(px + kx * d) // 8, int(py + ky * d) // 8) in seen for d in range(8, 120, 8))
        ways = [(room(kx, ky) - 8 * ((x - px) * kx + (y - py) * ky > 8), key) for kx, ky, key in ((1, 0, pygame.K_RIGHT), (-1, 0, pygame.K_LEFT), (0, 1, pygame.K_DOWN), (0, -1, pygame.K_UP))]
        key = max(ways)[1]
        for _ in range(16):
            r.frame({pygame.K_z, key})
        for _ in range(45):
            r.frame({key})
    return cond()


def _rail_places(run, carts):
    """Watches the smiley carts and gives the places 50 px beside a straight stretch of their rail, the nearest first: [(distance, cell, key to throw)]."""
    r = run.real
    track, last = {}, {}

    def look():
        for k in carts:
            x, y, st = _actor_pos(r, k)[:3]
            q = last.get(k)
            if q and (x != q[0]) != (y != q[1]):
                track.setdefault("h" if x != q[0] else "v", set()).add((round(x) // 8, round(y) // 8))
            last[k] = (x, y)
        return sum(len(c) for c in track.values()) > 110
    _wait(run, 900, look)
    _, _, seen, out = _floor(r)
    seen -= {(a + i, b + j) for g, _ in out.values() for a, b in g for i in range(-6, 7) for j in range(-6, 7)}      # not in a doorway
    best = []
    for way, cells in track.items():
        for a, b in cells:
            run_ = sum(((a + d, b) if way == "h" else (a, b + d)) in cells for d in range(-5, 6))      # a straight stretch
            for sign, key in ((-1, pygame.K_DOWN if way == "h" else pygame.K_RIGHT), (1, pygame.K_UP if way == "h" else pygame.K_LEFT)):
                q = (a, b + sign * 6) if way == "h" else (a + sign * 6, b)
                if q in seen and all((q[0] + i, q[1] + j) in seen for i in (-1, 0, 1) for j in (-1, 0, 1)) and run_ >= 9 and not any((q[0] + i, q[1] + j) in c for c in track.values() for i in (-3, 0, 3) for j in (-3, 0, 3)):
                    best.append((abs(q[0] * 8 - r.pos()[0]) + abs(q[1] * 8 - r.pos()[1]), q, key))
    best.sort(key=lambda z: z[0])
    if not best:
        run.say("no place beside the rail", {k: len(v) for k, v in track.items()}, carts)
    return best


def _smiley_carts(r):
    """The carts that take slimes home: type 35 (type 4 on the same rail may be a cannon's wagon)."""
    u, here = r.emu.memory.unsigned, _room_id(r)
    c = [a[0] for a in _actors(r) if a[0] and a[3] == 32 and u.read_byte(0x2143b20 + a[0] * 0x11c + 0x3e) == here]
    return [k for k in c if _type(r, k) == 35] or c


def _send(run, tries=10):
    """Find the smiley carts' rail of this room by watching them, stand 50 px beside it, throw every freed slime on his head into a cart. True when all of them ride."""
    r = run.real
    _off_cart(run)
    u, here = r.emu.memory.unsigned, _room_id(r)
    old = len(_saved(run))
    want = len(_slimes_on(run)) + len(_lying(run))
    carts = _smiley_carts(r)
    best = _rail_places(run, carts)
    if not best:
        return False
    for t in range(tries):
        if len(_saved(run)) >= old + want or _actor_pos(r, 0)[2] in (117, 30, 23, 26) or _room_id(r) != here:
            break
        for k in _lying(run):
            _fetch(run, k, tries=2)
        if not _slimes_on(run):
            _hold(r, set(), 400, lambda: len(_saved(run)) >= old + want or bool(_lying(run, 3000)))
            for k in _lying(run, 3000):                           # flown far, or a raider runs about with it
                _fetch(run, k, tries=4)
            if not _slimes_on(run):
                break
        _, q, key = best[min(len(best) - 1, (t // 3) * 12)]
        _goto(run, q[0] * 8 + 4, q[1] * 8 + 4, patience=2)
        _off_cart(run)
        _into_cart(run, key, carts)
    _hold(r, set(), 500, lambda: len(_saved(run)) >= old + want)
    run.say("room", here, "slimes home:", old, "->", len(_saved(run)), "hearts", _actor_pos(r, 0)[3])
    return len(_saved(run)) >= old + want


def _board(run, carts, n=700):
    """On the rail: a rolling cart runs Rocket over when he stands, and takes him in when he is 16-48 px up in the air: a plain hop just before it arrives (it hits from 33 px away and takes him in from 40)."""
    r = run.real
    t0, old = r.f, {}
    while r.f - t0 < n and _actor_pos(r, 0)[2] not in (141, 159, 117, 30, 23, 26):
        if _actor_pos(r, 0)[2] == 139:
            return False
        if _actor_pos(r, 0)[2] in (0, 2):
            x, y = r.pos()
            for k in carts:
                cx, cy = _actor_pos(r, k)[:2]
                px, py = old.get(k, (cx, cy))
                old[k] = (cx, cy)
                vx, vy = cx - px, cy - py
                gone, off, v = ((x - cx) * (1 if vx > 0 else -1), abs(y - cy), abs(vx)) if abs(vx) > abs(vy) else ((y - cy) * (1 if vy > 0 else -1), abs(x - cx), abs(vy))
                if 1 <= v < 9 and off < 20 and 33 + 8 * v <= gone <= 40 + 18 * v:
                    for i in range(40):
                        r.frame({pygame.K_z} if i < 3 else ())
                        if _actor_pos(r, 0)[2] in (139, 141, 159):
                            break
                    old = {}
                    break
            if _foes(run, 48):
                _wait(run, 1)
                old = {}
                if min(abs(r.pos()[0] - x), abs(r.pos()[1] - y)) > 20 or abs(r.pos()[0] - x) + abs(r.pos()[1] - y) > 40:
                    return False
        r.frame(())
    return _actor_pos(r, 0)[2] in (141, 159)


def _ride_home(run, tries=10):
    """Rocket himself on a smiley cart: 'Return to town?' - Yes. True when he stands in his house with all hearts (the gold stays)."""
    r = run.real
    u, here = r.emu.memory.unsigned, _room_id(r)
    carts = _smiley_carts(r)
    cells, last = collections.Counter(), {}

    def look():
        for k in carts:
            q = _actor_pos(r, k)[:2]
            if q != last.get(k):
                cells[(round(q[0]) // 8, round(q[1]) // 8)] += 1
            last[k] = q
        return len(cells) > 110 or _actor_pos(r, 0)[2] in (141, 159)
    _wait(run, 900, look)
    _, _, seen, _ = _floor(r)
    spots = sorted((c for c in cells if c in seen), key=lambda c: abs(c[0] * 8 - r.pos()[0]) + abs(c[1] * 8 - r.pos()[1]))
    middle = [c for c in spots if all((c[0] + i, c[1]) in cells for i in range(-6, 7)) or all((c[0], c[1] + i) in cells for i in range(-6, 7))]
    spots = middle or spots                                       # raiders like to sit at the rail's end
    if not spots and _actor_pos(r, 0)[2] != 141:
        run.say("no rail to ride home", carts)
        return False
    for t in range(tries):
        if _actor_pos(r, 0)[2] not in (141, 159) and _room_id(r) == here:
            foe = [a for a in _actors(r) if a[0] and a[3] in (20, 22, 24, 26, 28) and 0 < _actor_pos(r, a[0])[3] < 9 and _type(r, a[0]) < 152 and u.read_byte(0x2143b20 + a[0] * 0x11c + 0x3e) == here]
            free = [c for c in spots if not any(abs(a[1] - c[0] * 8) + abs(a[2] - c[1] * 8) < 90 for a in foe)] or spots
            c = free[min(len(free) - 1, (t % 4) * 5)]
            _goto(run, c[0] * 8 + 4, c[1] * 8 + 4, patience=2)
            if not _board(run, carts):
                _wait(run, 300, lambda: _actor_pos(r, 0)[2] in (0, 2, 141, 159, 117))
        still, old, rest = 0, None, 0
        for _ in range(9000):                                     # A: 'yes', then the results of the day and the night
            if _room_id(r) == 6 and _actor_pos(r, 0)[2] == 0:
                for _ in range(60):
                    r.frame(())
                run.checkpoint("home")
                return True
            if _room_id(r) == here and _actor_pos(r, 0)[2] not in (141, 157, 159, 31):
                still += 1
                if still > 400:
                    break
            old, rest = r.pos(), rest + 1 if old == r.pos() else 0
            sits = _actor_pos(r, 0)[2] == 141 and rest < 40       # A while it rolls = off the cart; when the question is up everything stands still
            r.frame({pygame.K_z} if r.f % 24 < 3 and _actor_pos(r, 0)[2] not in (0, 1, 2) and not sits else set())
    return False


def _rocket_home(run):
    """Stage 7: Rocket himself on a rocket cart (actor type 88; it stands still, class 32). It rolls back to wind up (state 17), then 'Return to town?': yes."""
    r = run.real
    K = pygame
    here = _room_id(r)
    for _ in range(4):
        carts = [(x, y, k) for k, x, y, *_ in _actors(r) if k and _type(r, k) == 88]
        if not carts or _actor_pos(r, 0)[2] in (117, 30, 23, 26):
            return False
        x, y, k = min(carts, key=lambda c: abs(c[0] - r.pos()[0]) + abs(c[1] - r.pos()[1]))
        _steps(run, "g:%d,%d" % (x + 58, y + 10))
        _hold(r, {K.K_LEFT}, 60, lambda: r.pos()[0] < x + 26)
        _hold(r, {K.K_z, K.K_LEFT}, 4, lambda: False)
        _hold(r, {K.K_LEFT}, 50, lambda: _actor_pos(r, 0)[2] == 141)
        _hold(r, set(), 600, lambda: _actor_pos(r, 0)[2] != 141 or _actor_pos(r, k)[2] == 17)
        _hold(r, set(), 90, lambda: _actor_pos(r, 0)[2] != 141)
        if _actor_pos(r, 0)[2] != 141:
            continue
        for _ in range(9000):
            if _room_id(r) == 6 and _actor_pos(r, 0)[2] == 0:
                _hold(r, set(), 60, lambda: False)
                run.checkpoint("home")
                return True
            if _room_id(r) == here and _actor_pos(r, 0)[2] in (0, 2, 128):
                break
            r.frame({K.K_z} if r.f % 24 < 3 else set())
    return False


def _off_mountain(run):
    """From 130 down to 113 and 112: the walled stairs are slides, so it goes by where he is, not by a fixed list."""
    r = run.real
    K = pygame
    for i in range(40):
        room, (x, y) = _room_id(r), r.pos()
        if room == 113:
            _exit(run, 0x10, to=112, tries=2)
        elif room == 114:
            _exit(run, 0x10, to=113, tries=2)
        elif room == 131:
            _exit(run, 0x12, to=130, tries=2)
        elif room != 130:
            break
        elif x > 1080 and y > 600:
            _exit(run, 0x12, to=113, tries=1)
        elif x > 1100:                                            # the corner on top: let him slide
            _steps(run, "g:%d,%d" % ((1190, 190), (1200, 215), (1180, 170), (1210, 200))[i % 4])
            _hold(r, {K.K_DOWN, K.K_LEFT}, 200, lambda: r.pos()[0] < 900)
        elif x > 660 and y < 480:
            _hold(r, {K.K_DOWN, K.K_LEFT}, 90, lambda: r.pos()[0] < 640)
        else:
            if y > 690:                                           # in the dip: a run-up on one side, over to the other
                _hold(r, {K.K_UP, K.K_LEFT}, 100, lambda: r.pos()[1] < 680)
            else:
                _steps(run, "g:%d,%d g:400,650 g:480,680" % ((640, 480), (560, 540), (380, 560))[i % 3])
            _hold(r, {K.K_DOWN, K.K_RIGHT}, 150, lambda: r.pos()[0] > 760)
            _hold(r, {K.K_UP, K.K_RIGHT}, 150, lambda: r.pos()[0] > 1120)
        run.say("off the mountain", i, (room, round(x), round(y)), "->", _room_id(r), [round(v) for v in r.pos()])


def _walk_home(run):
    """Out by the way he came into the stage (exit code 0x1b, the edge of the first room): 'Return to town?' - yes."""
    r = run.real
    here, cells = _room_id(r), _floor(r)[3].get(0x1b, ((), ()))[1]
    for c in sorted(cells, key=lambda c: abs(c[0] * 8 - r.pos()[0]) + abs(c[1] * 8 - r.pos()[1]))[::12][:4]:
        _goto(run, c[0] * 8 + 4, c[1] * 8 + 4, patience=2)
        for key in (pygame.K_LEFT, pygame.K_DOWN, pygame.K_RIGHT, pygame.K_UP):
            if _actor_pos(r, 0)[2] in (0, 2) and _room_id(r) == here:
                _hold(r, {key}, 40, lambda: _actor_pos(r, 0)[2] not in (0, 2))
        for _ in range(9000):
            if _room_id(r) == 6 and _actor_pos(r, 0)[2] == 0:
                _hold(r, set(), 60, lambda: False)
                run.checkpoint("home")
                return True
            if _room_id(r) == here and _actor_pos(r, 0)[2] in (0, 2):
                break
            r.frame({pygame.K_z} if r.f % 24 < 3 else set())
    return False


def _get_home(run):
    """Home from anywhere: on a cart, else (fainted) A until the bed; costs half the gold then."""
    r = run.real
    if _room_id(r) in PRIZES and _exit(run, 0x10, tries=2) and _room_id(r) == 64:      # the arenas have no carts; 65 has
        _exit(run, 0x10, to=65, tries=2)
    up = lambda: _actor_pos(r, 0)[2] not in (117, 30, 23, 26) and _actor_pos(r, 0)[3] > 0
    if up() and _room_id(r) == 161:                                # from arena 162: back onto the Bluff's second level with its carts
        _exit(run, 0x11, to=153, tries=2)
        for _ in range(5):                                        # the crystal has grown back, he stands behind it
            if r.pos()[0] > 70 or _room_id(r) != 153:
                break
            _goto(run, 26, 2462, radius=3.0, patience=2)
            _dash(r, pygame.K_RIGHT)
        _steps(run, "g:120,2465 g:435,2460 g:435,2340")
    if up() and _room_id(r) == 173 and _exit(run, 0x10, to=172, tries=2):              # rooms without carts of stage 6: on to the next ones with carts
        _coaster(run, False)
    if up() and _room_id(r) == 172:
        _exit(run, 0x10, to=170, tries=2)
    if up() and _room_id(r) == 185:
        for code in (0x14, 0x15):
            if _floor(r)[3].get(code, ((), ()))[1] or any(w[0] == code for w in _wells(r)):
                if _well(run, code, tries=2):
                    break
    if up() and _room_id(r) == 180 and _floor(r)[3].get(0x11, ((), ()))[1]:
        _exit(run, 0x11, to=182, tries=2)
    for i in range(8):                                            # 115: off the left plateau, then through the mushrooms to the carts
        if not up() or _room_id(r) != 115 or r.pos()[0] > (250 if r.pos()[1] < 470 else 350):
            break
        if r.pos()[1] < 470:
            _steps(run, ("g:200,330 h:R,30", "g:225,350 d:R", "g:155,415 h:D,60 w:60", "g:155,400 d:D w:60")[i % 4])
        elif r.pos()[0] > 240:                                    # half way through: on from where he stands
            _dash(r, pygame.K_RIGHT)
        else:
            _steps(run, ("g:185,585 d:R", "g:185,560 d:R", "g:200,547 d:R", "g:185,600 d:R")[i % 4])
        run.say("115 to the carts", i, [round(v) for v in r.pos()])
    if up() and _room_id(r) in (130, 131, 113, 114):
        _off_mountain(run)
    if up() and _room_id(r) == 112 and _walk_home(run):
        return True
    for _ in range(4):
        if _room_id(r) == 6 and _actor_pos(r, 0)[2] == 0:
            return True
        if _actor_pos(r, 0)[2] not in (117, 30, 23, 26) and _actor_pos(r, 0)[3] > 0 and (_rocket_home(run) or _ride_home(run) or bool(_floor(r)[3].get(0x1b, ((), ()))[1]) and _walk_home(run)):
            return True
        for _ in range(6000):
            if _room_id(r) == 6 and _actor_pos(r, 0)[2] == 0:
                break
            if _actor_pos(r, 0)[3] > 0 and _room_id(r) not in (0, 4, 6):
                break
            r.frame({pygame.K_z} if r.f % 24 < 3 else set())
        for _ in range(60):
            r.frame(())
    return _room_id(r) == 6


PRIZES = {81: 57, 82: 56, 83: 55, 114: 59, 134: 67, 158: 75, 160: 46, 162: 28, 188: 36, 189: 76, 190: 64, 191: 93}      # optional arena -> the slime that comes home when its tank is beaten (switch at ARM9 0x020d3a88)


def _arena(run, waits=(1, 60, 200, 30, 100, 250, 150, 330)):
    """An optional arena: up to the tank's captain (actor slot 8), the battle and the storm. The prize is a slime that is home at once."""
    r = run.real
    ring, x, left = _room_id(r), _actor_pos(r, 8)[0], r.pos()[0] < _actor_pos(r, 8)[0]
    if ring not in PRIZES:
        return False
    if PRIZES[ring] in _saved(run):
        return True
    kinds = itertools.cycle((dict(worth=3), dict(worth=6), dict(worth=3, empty=True)))      # 189 was won with the second and third, 188 and the others with the first

    def fight(run):
        return phase_tank_battle(run, guard=True, gap=12, bombs=80, **next(kinds))
    _enforcer_battle(run, "arena%d" % ring, ring, "g:%d,116" % (x - (75 if left else -75)), waits, fight, key=pygame.K_RIGHT if left else pygame.K_LEFT, storms=(True, False, True, False, True))
    _hold(r, set(), 60, lambda: False)
    run.say("arena", ring, "slime", PRIZES[ring], PRIZES[ring] in _saved(run), "slimes", len(_saved(run)), "room", _room_id(r))
    return PRIZES[ring] in _saved(run)


def _over_water(run, way):
    """Room 98 of the Tomb by its water (U = north into 99, D = back): only a full charge carries him over, so a second one when a crab was in the way."""
    for _ in range(4):
        _tomb_water(run, pygame.K_UP if way == "U" else pygame.K_DOWN)
        if _room_id(run.real) != 98 or way == "D" and run.real.pos()[1] > 225:
            return True
        _hold(run.real, set(), 60, lambda: _actor_pos(run.real, 0)[2] in (0, 2))
    return False


SEEDS = {79: 42, 92: 39, 130: 26, 139: 30, 155: 19, 178: 29, 200: 22}      # Seeds of Life, one hidden in every chapter: room -> actor slot of the red chest with the heart (type 37, param 7); one heart more each


def _seed(run, tries=6):
    """The Seed of Life of this room: one dash opens its chest (which may end up on his head: down with it), the fruit lies where the chest stood and is picked up by walking over it (flags 18-24)."""
    r = run.real
    slot, here = SEEDS.get(_room_id(r)), _room_id(r)
    have = lambda: sum(r.flag(n) for n in range(18, 25))
    old = have()
    if slot is None or _type(r, slot) != 37:
        run.say("no seed in room", here)
        return False
    x, y = _actor_pos(r, slot)[:2]
    for i in range(tries):
        floor = _floor(r)[2]
        sides = [q for q in ((0, 45, pygame.K_UP), (45, 0, pygame.K_LEFT), (-45, 0, pygame.K_RIGHT), (0, -45, pygame.K_DOWN)) if (int(x + q[0]) // 8, int(y + q[1]) // 8) in floor]
        if _room_id(r) != here or not sides:
            break
        dx, dy, key = sides[i % len(sides)]
        _goto(run, x + dx, y + dy, patience=2)
        _dash(r, key)
        _hold(r, set(), 60, lambda: have() > old)
        for _ in range(4):
            if have() > old or not _pile(run):
                break
            _hold(r, {pygame.K_x}, 3, lambda: False)
            _hold(r, set(), 50, lambda: False)
        for px, py in ((x, y), (x, y + 10), (x - 12, y), (x + 12, y), (x, y - 14)):
            if have() > old:
                break
            _goto(run, px, py, radius=3.0, patience=1)
        for _ in range(1500):
            if _actor_pos(r, 0)[2] not in (157, 142):
                break
            r.frame({pygame.K_z} if r.f % 24 < 3 else set())
        if have() > old:
            break
    run.say("seed of life, room", here, have() > old, "seeds", have(), "hearts", _actor_pos(r, 0)[3])
    return have() > old


def _trip(run, icon, text):
    """A day out for captives: from home (or the first room) to stage `icon`; words of `text`: e:11 = exit 0x11 | s:10 = free the slime in chest slot 10 | cart = send them | arena = beat the tank of this optional arena | home = ride home on a cart | anything else = a word of _steps."""
    r = run.real
    if _room_id(r) in (0, 6):
        if _room_id(r) == 6 and not _steps(run, "g:200,190 g:200,330 g:132,345 g:132,390 x:D w:60"):
            return False
        phase_day4_trip_to_map(run)
        island_map_to_icon(run, "stage", icon)
        story_control(run, "stage", limit=6000, skip=300, every=120)
    old = len(_saved(run))
    for word in text.split():
        if _actor_pos(r, 0)[2] in (117, 30) or _room_id(r) in (0, 6):
            _get_home(run)
            break
        k, _, a = word.partition(":")
        ok = _get_home(run) if k == "home" else _exit(run, int(a, 16)) if k == "e" else _free_slime(run, int(a)) if k == "s" else _send(run) if k == "cart" else _seed(run) if k == "seed" else _over_water(run, a) if k == "water" else _arena(run) if k == "arena" else _haul(run, word, want=0)
        if not ok:
            run.say("trip: failed at", word, "room", _room_id(r), [round(v) for v in r.pos()], _actor_pos(r, 0)[2:])
            if k == "e":
                if "home" in text:
                    _get_home(run)
                break
    run.say("trip: slimes", old, "->", len(_saved(run)), "room", _room_id(r), "hearts", _actor_pos(r, 0)[3], "gold", r.gold())
    return len(_saved(run)) > old


def _ram(run, cart, key, done, tries=8):
    """Dash into a parked cart (they only move when hit) in line with it, until done()."""
    r = run.real
    for _ in range(tries):
        if done():
            return True
        c = _actor_pos(r, cart)
        _hold(r, {pygame.K_UP if c[1] < r.pos()[1] else pygame.K_DOWN}, 40, lambda: abs(r.pos()[1] - c[1]) < 5)
        _dash(r, key)
        _hold(r, set(), 240, done)
    return done()


def _hall_riddle(run, again=2):
    """Room 65, the hall behind room 80: the statue shows Rocket with a bunicorn (type 2), a ball (41) and a red chest (37) on his head (table at ARM9 0x0212cac8); standing like that in the middle of the pad opens
    the trick door (flag 273). The ball comes from 80; the first visit is a scene with two raiders, the second one is quiet."""
    r = run.real
    u = r.emu.memory.unsigned
    kinds = lambda: [_type(r, k) for k in _pile(run)]
    if r.flag(273):
        return True
    here = [k for k in _pile(run) if _type(r, k) >= 152]
    if not _exit(run, 0x12, to=65):
        return False
    story_control(run, "hall", limit=2000, skip=30, every=60)
    _steps(run, "g:170,130")
    for _ in range(3):
        if _pile(run):
            _steps(run, "b:L w:5")
    if here:
        for k in _lying(run):
            _fetch(run, k, tries=4)
    if not _exit(run, 0x12, to=80) or not _fetch(run, 13) or not _exit(run, 0x12, to=65):
        return False
    _hold(r, set(), 60, lambda: False)
    for _ in range(6):
        _steps(run, "g:170,110")
        for _ in range(4):
            if _pile(run):
                _steps(run, "b:L w:20")
        if _catch_raider(run, [15], tries=4, keep=True) is None or kinds() != [2]:
            if _actor_pos(r, 15)[3] <= 0:                         # beaten: out and in again
                run.say("no bunicorn left")
                return again > 0 and _hall_riddle(run, again - 1)
            continue
        ball = [k for k in range(1, 9) if _type(r, k) == 41 and u.read_byte(0x2143b20 + k * 0x11c + 0x3e) == 65]
        if ball and _fetch(run, ball[0], 4) and _fetch(run, 23, 4) and kinds() == [2, 41, 37]:
            _goto(run, 384, 162)
            _hold(r, set(), 700, lambda: r.flag(273))
            _hold(r, set(), 300, lambda: False)
            run.say("trick door open", r.flag(273))
            break
    if not r.flag(273):
        return False
    _steps(run, "g:330,200 b:L b:R b:R w:40")
    slimes = [k for k in range(1, 9) if _type(r, k) >= 152 and u.read_byte(0x2143b20 + k * 0x11c + 0x3e) == 65]
    for k in slimes:
        _fetch(run, k, tries=6)
    return True


def _bluff_down(run):
    """From level 3 of Callmigh Bluff home: from the right platform (153) into the cave, over the plank bridge, down the well, out onto level 2's platform with its carts."""
    r = run.real
    K = pygame
    for _ in range(3):
        if _room_id(r) == 153 and r.pos()[1] > 1700:
            _steps(run, "g:440,1840 g:458,1780 x:U w:30")
        if _room_id(r) == 154 and r.pos()[1] < 1800:
            _steps(run, "g:458,1640 g:455,1580 g:412,1550 g:370,1535 d:L w:30 g:250,1518 g:120,1530 g:90,1555 g:64,1500")
            for _ in range(4):
                _goto(run, 64, 1470, patience=1)
                _goto(run, 64, 1436, patience=1)
                _hold(r, {K.K_UP}, 4, lambda: False)
                _hold(r, {K.K_UP, K.K_z}, 4, lambda: False)
                _hold(r, {K.K_UP}, 50, lambda: r.pos()[1] <= 1399)
                _hold(r, set(), 120, lambda: False)
                if r.pos()[1] > 1900:
                    break
        if _room_id(r) == 154 and r.pos()[1] > 1900 and _steps(run, "g:112,1985 g:200,2040 g:190,2140 g:80,2190 x:D w:40"):
            break
    return _get_home(run)


def phase_prize_bluff(run):
    """Callmigh Bluff behind its crystal walls (Master Blast), all on the way up: slime 73 at the foot of 153 (home by 152's carts), 153 (464,1915) -> 159 -> arena 160 (slime 46), 153 (24,1248) -> 157 ->
    arena 158 (slime 75), then level 5 of the cave with slime 47."""
    r = run.real
    old, home = len(_saved(run)), lambda n: n in _saved(run)
    if _room_id(r) in (0, 6):
        _trip(run, 5, "w:1")
    if not home(73) and _room_id(r) == 152:
        _trip(run, 5, "e:10 g:240,3015 d:R w:20 s:11 e:10 cart")
        run.checkpoint("prize_73")
    if _room_id(r) == 152 and r.pos()[1] < 200:                   # from the carts' rail straight up
        _steps(run, "g:250,60 x:U w:40")
    if not home(46):
        if _room_id(r) in (152, 153, 154) and _bluff_up(run, level=3):
            _trip(run, 5, "g:440,1840 g:436,1915 d:R h:R,60 w:60 e:10 arena e:10 e:11 d:L h:L,60 w:30")
        run.checkpoint("prize_46")
    if not home(75) or not home(47):
        if _bluff_up(run, start=7 if _room_id(r) == 153 and 1700 < r.pos()[1] < 1960 and r.pos()[0] > 300 else 0):
            run.checkpoint("bluff_level4")
            if not home(75):
                _trip(run, 5, "g:64,1150 x:D w:20 g:64,1247 d:L h:L,60 w:60 e:10 arena e:10 e:11 g:64,1225 x:U w:20")
                run.checkpoint("prize_75")
            if not home(47) and _room_id(r) == 154 and _level5(run):
                for _ in range(4):                                # with him on the head down the well (64,460): let go right over it
                    _goto(run, 64, 499, radius=3.0, patience=1)
                    _hold(r, {pygame.K_UP}, 4, lambda: False)
                    _hold(r, {pygame.K_UP, pygame.K_z}, 4, lambda: False)
                    _hold(r, {pygame.K_UP}, 60, lambda: r.pos()[1] <= 464)
                    _hold(r, set(), 160, lambda: False)
                    if r.pos()[1] > 800:
                        break
                if _steps(run, "g:80,1000 g:64,1120 g:64,1150 x:D w:20"):
                    _send(run)
                run.checkpoint("prize_47")
    return len(_saved(run)) > old


def phase_prize_cave(run):
    """The little cave 167 behind the crystal at the foot of Callmigh Bluff (152): three chests, slimes 86, 90 and 91; home by 152's carts."""
    for _ in range(3):
        if {86, 90, 91} <= set(_saved(run)):
            break
        _trip(run, 5, "g:600,410 g:650,410 d:R w:30 e:11 s:10 s:11 s:12 e:10 cart home")
        _get_home(run)
    run.checkpoint("prize_cave")
    return {86, 90, 91} <= set(_saved(run))


def _level5(run):
    """Callmigh Bluff, cave level 4 (154, y 700-1200) -> level 5, slime 47 in the chest (208,416), and with him down again to the carts of level 4's platform."""
    r = run.real
    x, y, room = (lambda: r.pos()[0]), (lambda: r.pos()[1]), (lambda: _room_id(r))
    if y() > 700 and not _legs(run, [("g:376,1000 g:376,1105 g:220,1112 g:160,1112 d:L g:80,1000 g:80,905 c:12 w:30", lambda: y() < 700)], tries=4):
        return False
    _steps(run, "h:D,40 w:60")
    run.checkpoint("level5")
    if not _legs(run, [("g:64,600 g:64,670 x:D w:30", lambda: room() == 153), ("g:64,800 h:R,120 g:400,785 g:432,740 x:U w:30", lambda: room() == 154)], tries=4):
        return False
    _steps(run, "g:415,560")
    for _ in range(3):
        if _slimes_on(run) or _free_slime(run, 15):
            break
    for q in _lying(run, 3000)[:1]:
        _fetch(run, q, tries=4)
    run.checkpoint("level5_slime")
    run.say("slime 47: pile", _pile(run), [round(v) for v in r.pos()])
    return bool(_slimes_on(run)) and _legs(run, [("g:415,560 g:432,660 x:D w:30", lambda: room() == 153), ("g:400,785 g:200,785 g:64,800 g:64,745 x:U w:30", lambda: room() == 154)], tries=3)


def _portal65(run, back=False):
    """Room 65: a hop into the winged portal south of the fence comes out of the one in the meadow behind it, and the other way round."""
    r = run.real
    K = pygame
    for _ in range(6):
        north = r.pos()[1] < 735 or r.pos()[1] < 800 and r.pos()[0] < 265
        if north != back:
            return True
        x, y, key = (216, 735, K.K_DOWN) if back else (324, 845, K.K_UP)
        _steps(run, "g:%d,%d" % (x, y))
        _hold(r, {key}, 4, lambda: False)
        _hold(r, {K.K_z, key}, 3, lambda: False)                  # with a load on his head he only floats: let go over the portal and he sinks in
        _hold(r, {key}, 60, lambda: r.pos()[1] >= 762 if back else r.pos()[1] <= 786)
        _hold(r, set(), 60, lambda: _actor_pos(r, 0)[2] in (142, 130))
        _hold(r, set(), 40, lambda: False)
        _hold(r, set(), 300, lambda: _actor_pos(r, 0)[2] in (0, 2))
        _hold(r, set(), 40, lambda: False)
    return False


def _riddle64(run):
    """The pedestal (1016,205) of room 64: bunicorn, cat, bunicorn (types 2, 25, 2) on his head, the lowest first, open the gate to 82. The bunicorns live in 65 behind the winged portals, the cat this side of them."""
    r = run.real
    meadow, south = (150, 340, 450, 740), (170, 800, 640, 1080)
    for t in range(60):
        pile, here = _kinds(run), _room_id(r)
        if here == 65 and not pile and r.pos()[1] < 760 and r.pos()[0] < 450:
            for _ in range(8):                                    # the platypunk at the landing: dash at him, throw him, until he stays down
                foe = [k for k, x, y, *_ in _actors(r) if k and _type(r, k) == 1 and _actor_pos(r, k)[3] > 0 and x < 400 and 560 < y < 780]
                if not foe or _actor_pos(r, 0)[2] in (117, 30, 23, 26):
                    break
                if _dash_at(run, foe[0]):
                    _hold(r, {pygame.K_x}, 3, lambda: False)
                    _hold(r, set(), 60, lambda: False)
            if min(y for _, y in _floor(r)[2]) > 440 // 8:        # the logs in front of the meadow
                for x in (258, 232, 290):                         # a good hop over them, up all the way
                    _steps(run, "g:%d,505" % x)
                    _goto(run, x, 494, patience=1)
                    _hold(r, {pygame.K_z, pygame.K_UP}, 12, lambda: False)
                    _hold(r, {pygame.K_UP}, 50, lambda: False)
                    _hold(r, set(), 40, lambda: _actor_pos(r, 0)[2] in (0, 2))
                    if min(y for _, y in _floor(r)[2]) <= 440 // 8:
                        break
            run.say("meadow: open", min(y for _, y in _floor(r)[2]) * 8, "hearts", _actor_pos(r, 0)[3])
        north = here == 65 and (r.pos()[1] < 735 or r.pos()[1] < 800 and r.pos()[0] < 265)
        run.say("riddle 64:", t, here, [round(v) for v in r.pos()], pile, "hearts", _actor_pos(r, 0)[3])
        if _actor_pos(r, 0)[2] in (117, 30, 23, 26) or _actor_pos(r, 0)[3] < 4:
            return False
        if pile == [2, 25, 2]:
            if north:
                _portal65(run, back=True)
            elif here == 65:
                _exit(run, 0x10, to=64)
            else:
                for y in (200, 196, 204):
                    _goto(run, 1016, y, patience=2)
                    _hold(r, set(), 200, lambda: False)
                    if _floor(r)[3].get(0x11, ((), ()))[1]:
                        return True
        elif here == 64:
            _exit(run, 0x10, to=65)
        elif north and pile in ([], [2]) and not any(k and _type(r, k) == 2 and _actor_pos(r, k)[3] > 0 and y > 340 and c not in (138, 141, 157) for k, x, y, c, *_ in _actors(r)):
            _portal65(run, back=True) and _exit(run, 0x10, to=64) and _exit(run, 0x10, to=65)      # one of them is beaten: they are back after a walk through the door
        elif north:                                               # both bunicorns of the meadow at once: then nobody is left there to knock the pile down
            _portal65(run, back=True) if pile == [2, 2] else _collect(run, [2, 2], 8, meadow)
        elif sorted(pile) == [2, 2, 25] or pile == [2, 2] and any(k and _type(r, k) == 25 and _actor_pos(r, k)[3] > 0 and c not in (141, 157) for k, x, y, c, *_ in _actors(r)):
            _collect(run, [2, 25, 2], 8, south)
        elif pile == [2, 2]:                                      # the cat went home with a cart: out and in again, then she is back
            _exit(run, 0x10, to=64)
        else:
            _portal65(run)
    return False


def phase_prize_statue(run):
    """Stage 1, slime 56: the statue's riddle in 64 opens the gate to 82, the arena with Patty Puss's tank."""
    r = run.real
    old = len(_saved(run))
    _get_home(run)
    for _ in range(3):
        if _room_id(r) == 6:
            _trip(run, 1, "w:1")
        if _room_id(r) in (64, 65) and _riddle64(run):
            _trip(run, 1, "e:11 arena")
        if len(_saved(run)) > old:
            break
        _get_home(run)
    run.checkpoint("prize_statue")
    return len(_saved(run)) > old


def _leaf_well(run, x, y, to):
    """A dash left from (x, y) blows the heap of leaves away; under it is a well with exit code 0x13."""
    r = run.real
    for _ in range(5):
        if 0x13 in _floor(r)[3] and _well(run, 0x13, tries=3):
            break
        _goto(run, x, y, patience=2)
        _dash(r, pygame.K_LEFT)
        _hold(r, set(), 90, lambda: False)
    _hold(r, set(), 150, lambda: False)
    return _room_id(r) == to


def phase_prize_leaves(run):
    """Forest, slimes 18 and 20: the leaves in the lower left corner of 72 (behind the cave 71) hide a well down to room 76 with two chests and a cart line."""
    r = run.real
    old = len(_saved(run))
    _trip(run, 1, "w:1")
    if _room_id(r) == 64:
        phase_trip2(run)
    _hold(r, set(), 150, lambda: False)
    if _room_id(r) == 67:
        _exit(run, 0x11, to=70)
    if _room_id(r) == 70:
        phase_well_boss(run, to=72)
    if _room_id(r) == 72 and _leaf_well(run, 170, 275, 76):
        run.checkpoint("leaves76")
        _trip(run, 1, "s:21 s:12 cart home")
    run.checkpoint("prize_leaves")
    return len(_saved(run)) > old


def phase_prize_crystal(run):
    """Callmigh Bluff, slime 28: behind the crystal at the left edge of level 2's platform (153, y 2470) is the door to 161 and arena 162."""
    r = run.real
    old = len(_saved(run))
    for _ in range(3):
        if _room_id(r) in (0, 6):
            _trip(run, 5, "w:1")
        if _room_id(r) in (152, 153, 154) and _bluff_up(run, level=2):
            _steps(run, "g:435,2340 g:435,2460 g:120,2465")       # round the log fence
            for x, y in ((70, 2450), (68, 2460), (72, 2440), (70, 2450), (68, 2460), (72, 2440)):      # the crystal only breaks at a dash from right beside it; that carries him through the door
                _goto(run, x, y, radius=3.0, patience=2)
                _dash(r, pygame.K_LEFT)
                if _room_id(r) != 153 or 0x18 in _floor(r)[3]:
                    break
            if _room_id(r) == 161 or _exit(run, 0x18, to=161):
                run.checkpoint("crystal161")
                _trip(run, 5, "e:10 arena")
        if 28 in _saved(run):
            break
        _get_home(run)
    run.checkpoint("prize_crystal")
    return len(_saved(run)) > old


def _rubble185(run, left):
    """185 is two gardens; in the outer wall of each a heap of rubble hides an arena (190 left, 191 right). The sleeping bomb at the water breaks it."""
    r = run.real
    bomb, way, throw, code = (28, "g:310,300 g:310,210 g:170,190 g:97,166", "h:L,4 f:L w:120", 0x12) if left else (29, "g:460,300 g:460,210 g:600,190 g:655,175", "h:R,4 f:R w:120", 0x13)
    for _ in range(9):
        if _room_id(r) != 185 or _actor_pos(r, 0)[2] in (117, 30, 23, 26):
            return False
        if code in _floor(r)[3]:
            return True
        if _type(r, bomb) == 5 and _fetch(run, bomb, tries=3) and _carry(run, way):
            _steps(run, throw)
        elif _actor_pos(r, 0)[2] not in (117, 30, 23, 26):         # it went off on the way: out by the shell and in again, there is a new one
            shell = 0x14 if left else 0x15
            if _well(run, shell, tries=3) and _room_id(r) == 170:
                _well(run, shell, tries=3)
    return code in _floor(r)[3]


def phase_prize_first(run):
    """Tomb, slime 35: the first captive of the Tomb is still in his box in 89; home by the carts of 97."""
    _trip(run, 2, "w:1 e:10 s:60 e:11 e:11 e:13 cart home")
    run.checkpoint("prize_first")
    return 35 in _saved(run)


def phase_celebration(run):
    """All 100 slimes are home: Bo and Hooly at the house door, up the street to the castle (room 1, hall 49), B in front of the king: 'Slimenia thanks you', then the staff roll, up to 'The End' or
    whatever stands still longest. True when the credits ran."""
    r = run.real
    K = pygame
    if len(_saved(run)) < 100:
        run.say("celebration: only", len(_saved(run)), "slimes are home")
        return False
    if _room_id(r) == 6 and not _steps(run, "g:200,190 g:200,330 g:132,345 g:132,390 x:D w:60"):
        return False
    if _room_id(r) == 0:
        _steps(run, "g:350,290 g:350,200 g:350,100 g:350,24 x:U")
    if _room_id(r) == 1:
        _exit(run, 0x11, to=49)
    if _room_id(r) != 49 or not _steps(run, "g:184,312"):
        return False
    _hold(r, {K.K_UP}, 20, lambda: False)
    _hold(r, {K.K_x}, 3, lambda: False)
    _hold(r, set(), 60, lambda: False)
    run.checkpoint("king_hundred")
    f, away = r.f, 0
    while r.f - f < 30000:                                        # in the credits Rocket's actor is parked outside the room
        busy = _actor_pos(r, 0)[2] == 157
        away = max(away, r.f - f) if r.pos()[0] < 0 else away
        if not busy and r.f - f > 600:
            break
        r.frame({K.K_z} if busy and r.f % 50 < 3 else set())
    run.say("celebration: credits", away > 0, "room", _room_id(r), r.pos(), r.f - f, "frames")
    run.checkpoint("staff_roll")
    return away > 0


def phase_prize_garden(run):
    """Stage 6, slimes 64 and 93: the shells of 170 lead into the two gardens of 185, the rubble there hides the arenas 190 and 191."""
    r = run.real
    old = len(_saved(run))
    for left, arena, slime in ((True, 190, 64), (False, 191, 93)):
        for _ in range(6):
            if slime in _saved(run):
                break
            if _stage6_hub(run) and _well(run, 0x14 if left else 0x15) and _rubble185(run, left) and _exit(run, 0x12 if left else 0x13, to=arena):
                run.checkpoint("garden%d" % arena)
                _arena(run)
            _get_home(run)
    run.checkpoint("prize_garden")
    return len(_saved(run)) > old


def phase_prize_tanks6(run):
    """Stage 6, slimes 36 (arena 188, right of 173) and 76 (arena 189, left of 182)."""
    r = run.real
    old = len(_saved(run))
    for _ in range(2):
        if 36 not in _saved(run) and _stage6_hub(run) and _exit(run, 0x11, to=172) and _coaster(run, True):
            _trip(run, 6, "e:12 e:13 arena")
            _get_home(run)
        if 76 not in _saved(run) and _stage6_hub(run) and _exit(run, 0x12, to=180) and (_cellar_carry(run, 0x12, [(250, 450), (300, 390), (400, 400), (520, 445)], []) or _room_id(r) == 180):
            _trip(run, 6, "e:11 e:12 arena")
            _get_home(run)
    run.checkpoint("prize_tanks6")
    return len(_saved(run)) > old


def phase_prize_tomb(run):
    """Tomb: slime 51 (100, north of 99) with 100's own cart; slime 40 behind the stone duck of 103: swim to the right bank, push the cannon up its track, the bomb from the heap below into it, the ball flies along
    y 280 and breaks the duck; home by the floating carts of 104."""
    r = run.real
    K = pygame
    old, home = len(_saved(run)), lambda n: n in _saved(run)
    for _ in range(3):
        if not home(51):
            _trip(run, 2, "e:10 e:11 e:11 e:13 e:11 water:U e:11 s:16 cart home")
            _get_home(run)
    run.checkpoint("prize_51")
    for _ in range(4):
        if home(40):
            break
        _trip(run, 2, "e:10 e:11 e:11 e:13 e:10 e:13 e:11")
        if _room_id(r) != 103:
            _get_home(run)
            continue
        for _ in range(4):
            if not RealScene(r).solid(270, 262):                  # the duck is gone
                break
            _steps(run, "g:70,500 g:340,300 g:345,265")
            if not _swim(run, (690, 440, 735, 480)):
                continue
            _steps(run, "g:712,450")
            _dash(r, K.K_UP)
            _hold(r, set(), 120, lambda: False)
            for x in (722, 712, 698, 722):
                _steps(run, "g:745,450 g:%d,575" % x)
                _dash(r, K.K_UP)
                _hold(r, set(), 40, lambda: False)
                if _pile(run):
                    break
            _goto(run, 742, 500)
            _goto(run, 735, 440)
            _bomb_cannon(run, 712, 345, K.K_UP, wait=600, xfirst=True)
            _chat(r, 1500, calm=100)
            run.say("duck gone:", not RealScene(r).solid(270, 262))
        if r.pos()[0] > 660:
            _swim(run, (330, 250, 375, 330))
        run.checkpoint("duck")
        _trip(run, 2, "s:15 e:12")
        for _ in range(6):                                        # as in cap_tomb3
            if home(40) or _room_id(r) not in (103, 104) or _actor_pos(r, 0)[3] < 3:
                break
            if _room_id(r) == 103 and not _exit(run, 0x12, to=104):
                break
            if _slimes_on(run) or _lying(run, 3000):
                _send(run)
        _get_home(run)
    run.checkpoint("prize_40")
    return len(_saved(run)) > old


def phase_prize_tank(run):
    """Flying Clawtress, slime 89 at the far end of the horseshoe 201: up the anchor, with the golem through the crates of 198 and 199, 200, 215; the rocket cart beside the chest flies him home."""
    r = run.real
    K = pygame
    for _ in range(3):
        if 89 in _saved(run):
            break
        _trip(run, 7, "w:1")
        if _room_id(r) == 194:
            _steps(run, "g:640,985")
            _hold(r, {K.K_UP}, 120, lambda: False)
            _steps(run, "c:40")
            _hold(r, set(), 60, lambda: False)
            _steps(run, "c:12 h:U,60")
            _hold(r, set(), 60, lambda: False)
            _chat(r, 3000)
        if _room_id(r) == 195:
            _exit(run, 0x10, to=196)
        if _room_id(r) == 196 and _exit(run, 0x11, to=197) and phase_golem(run):
            _trip(run, 7, "e:11 e:10 s:18")
            for _ in range(5):
                if 89 in _saved(run) or _room_id(r) != 201:
                    break
                for q in _lying(run, 3000):
                    _fetch(run, q, tries=3)
                if _slimes_on(run):
                    _to_rocket(run, 196, 152)
        run.say("slime 89 home:", 89 in _saved(run), "room", _room_id(r), "hearts", _actor_pos(r, 0)[3])
        _get_home(run)
    run.checkpoint("prize_tank")
    return 89 in _saved(run)


def _spring(run, places, keys, ok, tries=6):
    """The red wires are springs (user): a fully charged blast, best a diagonal one, from the wire's own height bounces off them, over chasms too. places: where to blast from, one after the other; keys e.g. "DL";
    ok(): he has landed where he should."""
    r = run.real
    ks = {dict(U=pygame.K_UP, D=pygame.K_DOWN, L=pygame.K_LEFT, R=pygame.K_RIGHT)[k] for k in keys}
    for t in range(tries):
        if ok():
            return True
        x, y = places[t % len(places)]
        for _ in range(4):                                        # no dashes on the way: they would carry him over the edge
            _goto(run, x, y, radius=3.0, patience=3)
            if abs(r.pos()[0] - x) + abs(r.pos()[1] - y) <= 9:
                break
        a = [round(v) for v in r.pos()]
        if abs(a[0] - x) + abs(a[1] - y) > 9:
            continue
        _hold(r, ks, 4, lambda: False)
        _hold(r, ks | {pygame.K_z}, 70, lambda: False)
        _hold(r, set(), 40, lambda: False)
        _hold(r, set(), 500, lambda: _actor_pos(r, 0)[2] == 0)
        _hold(r, set(), 60, lambda: False)
        run.say("spring", a, keys, "->", [round(v) for v in r.pos()], "ok" if ok() else "")
    return ok()


def phase_prize_wires(run):
    """Mt. Krakatroda behind the red wires: 115's snow -> the closed plateau on the left -> the arena of 114 (slime 59)."""
    r = run.real
    for _ in range(3):
        if 59 in _saved(run):
            break
        _trip(run, 3, MT_115)
        if _room_id(r) == 115 and _steps(run, "g:185,585 d:R g:430,560 g:520,470 g:384,350 g:440,290 g:530,215 g:440,120"):
            if _spring(run, [(402, 118), (402, 132), (414, 104), (402, 104)], "DL", lambda: r.pos()[0] < 142 and r.pos()[1] < 300):
                _trip(run, 3, "e:13 arena")
        run.say("wires: slime 59", 59 in _saved(run), "room", _room_id(r), [round(v) for v in r.pos()])
        run.checkpoint("prize_59")
        if _room_id(r) == 114 and r.pos()[1] < 180:               # up the stairs, over 115's left plateau, a dash off its ledge: the carts below
            _steps(run, "g:460,165 g:500,165 h:UR,60 g:560,95 h:UR,40 g:620,64")
            _exit(run, 0x12, to=115)
            _steps(run, "h:R,12 g:80,330 g:120,328 g:220,330 g:225,350")
        _get_home(run)
    return 59 in _saved(run)


def _wing_home(run, slime):
    """The freed slime in actor slot 4 (or wherever it lies) flies home on the nearest chimaera wing."""
    r = run.real
    for _ in range(4):
        if slime in _saved(run):
            break
        _throw_all(run, pygame.K_LEFT) if _slimes_on(run) else None
        q = (_lying(run, 3000) or [None])[0]
        if q is None:
            break
        x, y = _actor_pos(r, q)[:2]
        wings = sorted((k for k, *_ in _actors(r) if k and _type(r, k) == 48), key=lambda k: abs(_actor_pos(r, k)[0] - x) + abs(_actor_pos(r, k)[1] - y))
        _wing(run, wings[:2], q)
        _hold(r, set(), 300, lambda: slime in _saved(run))
    return slime in _saved(run)


def _chest65(run):
    """On 129's chest plateau: free slime 65, off the snowy edge to the ledge below, home by the wing there; if the throw misses, on his head to 117's carts."""
    r = run.real
    K = pygame
    pos = r.pos
    for _ in range(6):                                            # plain key holds up here: the walker's detours lead over the edge
        if _slimes_on(run) or not 350 < pos()[0] < 480:
            break
        q = _lying(run, 300)
        x, y = _actor_pos(r, q[0])[:2] if q else (456, 104)
        x = max(372, x - 52)
        _hold(r, {K.K_DOWN if pos()[1] < y else K.K_UP}, 40, lambda: abs(pos()[1] - y) < 4)
        _hold(r, {K.K_RIGHT if pos()[0] < x else K.K_LEFT}, 60, lambda: abs(pos()[0] - x) < 3)
        _hold(r, {K.K_RIGHT}, 2, lambda: False)
        _dash(r, K.K_RIGHT)
        _chat(r, 600)
        run.say("plateau", [round(v) for v in pos()], "pile", _pile(run), "slime", [_actor_pos(r, q) for q in _lying(run, 300)])
    _hold(r, {K.K_DOWN if pos()[1] < 100 else K.K_UP}, 40, lambda: abs(pos()[1] - 100) < 4)
    _hold(r, {K.K_LEFT}, 90, lambda: pos()[0] <= 400)
    if _slimes_on(run):                                           # thrown to the left it lands on the ledge below and knocks the wing aside
        _hold(r, {K.K_LEFT, K.K_x}, 3, lambda: False)
        _hold(r, set(), 200, lambda: False)
    _hold(r, {K.K_LEFT}, 120, lambda: pos()[0] < 346)
    _hold(r, set(), 200, lambda: False)
    for _ in range(3):
        w = [k for k, x, y, *_ in _actors(r) if k and _type(r, k) == 48 and 205 < x < 350 and 140 < y < 225]
        if _pile(run) or not w:
            break
        x, y = _actor_pos(r, w[0])[:2]
        _goto(run, x, y - 52, radius=3.0, patience=1)             # onto the wing from above
        _dash(r, K.K_DOWN)
    run.say("ledge", [round(v) for v in pos()], "pile", _pile(run), "slime", [_actor_pos(r, q) for q in _lying(run, 3000)])
    for q in _lying(run, 3000)[:1]:
        _wing(run, _pile(run) or w, q, tries=2)
    _hold(r, set(), 300, lambda: 65 in _saved(run))
    return _yard65(run)


def _home129(run):
    """Out of 129 by the east door into 117, down through it into 115 and home with its carts."""
    r = run.real
    if _room_id(r) == 129:
        if r.pos()[1] < 240 and 205 < r.pos()[0] < 350:
            _steps(run, "g:292,215")
            _hold(r, {pygame.K_DOWN}, 90, lambda: r.pos()[1] > 300)
        if _exit(run, 0x11, to=117):
            _steps(run, "g:200,130 g:380,150 g:268,235 g:240,240 h:D,60 g:240,345 g:330,440 g:412,500 x:D g:410,120 g:530,215 g:440,290 g:384,350 g:460,420")
            _trip(run, 3, "cart home")
    return _get_home(run)


def _yard65(run):
    """The slime rolled through the gap between the rocks into 129's lower yard: after it, and the wing there or here at it; else on his head to 117's carts."""
    r = run.real
    K = pygame
    for t in range(6):
        if 65 in _saved(run) or _room_id(r) != 129 or _actor_pos(r, 0)[2] in (117, 30, 23, 26):
            break
        if r.pos()[1] < 240 and 205 < r.pos()[0] < 350:
            _steps(run, "g:292,215")
            _hold(r, {K.K_DOWN}, 90, lambda: r.pos()[1] > 300)
            _steps(run, "g:300,340")
        if t > 3:
            for q in _lying(run, 3000)[:1]:
                _fetch(run, q, tries=3)
            if _slimes_on(run) and _exit(run, 0x11, to=117):
                _steps(run, "g:200,130 g:380,150 g:268,235 g:240,240 h:D,60 g:240,345 g:330,440 g:412,500 x:D g:410,120 g:530,215 g:440,290 g:384,350 g:460,420")
                _send(run)
            continue
        if _slimes_on(run):
            _hold(r, {K.K_RIGHT}, 3, lambda: False)
            _hold(r, {K.K_RIGHT, K.K_x}, 3, lambda: False)
            _hold(r, set(), 150, lambda: False)
        for q in _lying(run, 3000)[:1]:
            me = _actor_pos(r, q)
            wings = sorted((k for k, x, y, *_ in _actors(r) if k and _type(r, k) == 48 and 200 < x < 600 and 200 < y < 460), key=lambda k: abs(_actor_pos(r, k)[0] - me[0]) + abs(_actor_pos(r, k)[1] - me[1]))
            run.say("yard: wings", wings, "slime", me, "pile", _pile(run))
            if wings or _pile(run):
                _wing(run, wings or _pile(run), q, tries=2)
            else:
                _fetch(run, q, tries=3)
        _hold(r, set(), 300, lambda: 65 in _saved(run))
    return 65 in _saved(run)


def phase_prize_pinball(run):
    """129 is a pinball table of red wires: from the meadow at 117's west door down the right shaft, from the lower meadow up the left shaft and over both chasms to the chest with slime 65. Off the plateau's
    snowy edge he and the slime land on the ledge below, where a chimaera wing lies."""
    r = run.real
    K = pygame
    pos = r.pos
    chest = lambda: 350 < pos()[0] < 480 and pos()[1] < 140
    left = lambda: pos()[0] < 144 and pos()[1] < 200
    for _ in range(4):
        if 65 in _saved(run):
            break
        _trip(run, 3, MT_117 + MT_117_UP + "e:12")
        if _room_id(r) == 129 and _spring(run, [(580, 228), (580, 214), (570, 228)], "DL", lambda: pos()[0] < 520 and pos()[1] > 470):
            for t in range(4):
                if chest():
                    break
                if left():
                    _spring(run, [(124, 158)], "UR", chest, tries=1)
                elif pos()[1] > 470:
                    for x, y in ((380, 560), (330, 540), (280, 540), (256, 556)):
                        _goto(run, x, y, radius=3.0, patience=2)
                    _spring(run, [(232, 572), (230, 574), (234, 570)][t % 3:], "DL", lambda: chest() or left(), tries=1)
        run.say("pinball", [round(v) for v in pos()], "chest" if chest() else "")
        if _room_id(r) == 129 and chest():
            _chest65(run)
        run.say("slime 65", 65 in _saved(run), [round(v) for v in pos()])
        run.checkpoint("prize_65")
        _home129(run)
    return 65 in _saved(run)


def _ball134(run):
    """130: the ice slopes. Coming down the right one he turns into a ball (state 64): constant speed, bounces off walls, a held key sets the way he rolls, and the slopes carry only a ball upwards.
    Steered down the right slope, over the yard, up the left slope and out on the left into 134."""
    r = run.real
    K = pygame
    ball = lambda: _actor_pos(r, 0)[2] == 64
    for w in ("g:1200,800", "g:1100,700", "g:1000,730", "g:860,790", "g:760,860", "g:640,800"):
        if ball():
            break
        _steps(run, w)
    was = 0
    for _ in range(4000):
        if _room_id(r) != 130:
            break
        x, y = r.pos()
        was = was + 1 if not ball() and _actor_pos(r, 0)[2] == 0 else 0
        if was > 60:                                              # hit by something: no ball any more
            return False
        if x > 640:
            k = {K.K_LEFT}
        elif x > 260:
            k = {K.K_UP} | ({K.K_RIGHT} if x < 500 else set()) if y > 395 else {K.K_DOWN} if y < 345 and x > 440 else {K.K_LEFT}
        else:
            k = {K.K_UP} if y > 284 else {K.K_DOWN} if y < 250 else {K.K_LEFT}
        r.frame(k)
    run.say("ball: room", _room_id(r), [round(v) for v in r.pos()])
    return _room_id(r) == 134


def phase_prize_wall(run):
    """130, the walled stairs above 113: slime 34 in the chest (296,528), after the arena 134 on the left (slime 67): only
    the slide down the big ice slope from the right has the momentum for the left one, so the arena comes first."""
    r = run.real
    for _ in range(4):
        if 34 in _saved(run) and 67 in _saved(run):
            break
        _trip(run, 3, "e:10 g:285,380 h:UL,200 w:10 g:115,205 g:115,130 g:270,110 d:R w:30 e:12")
        if _room_id(r) == 130 and 67 not in _saved(run):
            _ball134(run) and _trip(run, 3, "w:60 arena e:10")
            run.checkpoint("prize_67")
        if _room_id(r) == 130 and 34 not in _saved(run):
            _steps(run, "g:1200,800 g:1100,700 g:1000,730 g:860,790 g:760,860 g:640,800 g:520,730 g:400,690 g:360,610 g:300,590")
            if _free_slime(run, 8):
                _wing_home(run, 34)
            run.checkpoint("prize_34")
        if _room_id(r) == 130:                                    # down the walled stairs, through 113's crystal, down to the carts
            _exit(run, 0x12, to=113) or _steps(run, "g:1196,880 h:D,90")
        _get_home(run)
    return 34 in _saved(run) and 67 in _saved(run)


def _to_183(run):
    """Stage 6: 168 -> 170 -> 180 -> through the cellar 181 -> 182 -> 183, at the edge of the water."""
    r = run.real
    for _ in range(4):
        if _room_id(r) in (0, 6):
            _trip(run, 6, "w:1")
        if _room_id(r) not in (180, 182, 183) or _room_id(r) == 180 and not _floor(r)[3].get(0x11, ((), ()))[1]:
            if not _stage6_hub(run) or not _exit(run, 0x12, to=180) or not _cellar_carry(run, 0x12, [(250, 450), (300, 390), (400, 400), (520, 445)], []) and _room_id(r) != 180:
                _get_home(run)
                continue
        if _room_id(r) == 180:
            _exit(run, 0x11, to=182)
        if _room_id(r) == 182:                                    # round the cart: it takes him along
            for _ in range(3):
                # two carts, 250 px apart, one pixel a frame to the left; the narrow part (x 310-395) takes him 60 frames
                _goto(run, 200, 405, patience=2)
                _goto(run, 302, 386, radius=3.0, patience=2)
                _hold(r, set(), 1500, lambda: all(not 282 < a[1] < 496 for a in _actors(r) if a[0] and a[3] == 32))
                _hold(r, {pygame.K_RIGHT, pygame.K_UP}, 40, lambda: r.pos()[1] <= 350)
                _hold(r, {pygame.K_RIGHT}, 80, lambda: r.pos()[0] >= 404)
                _hold(r, {pygame.K_UP}, 60, lambda: r.pos()[1] <= 290)
                run.say("over the rail", [round(v) for v in r.pos()])
                if r.pos()[0] > 390 and r.pos()[1] < 310:
                    break
        if _room_id(r) == 182 and _exit(run, 0x11, to=183) and _steps(run, "g:895,420"):
            return True
    return False


def phase_prize_yard(run):
    """Slime 53 in the closed yard of 183: over the water to the well in the upper left corner -> the middle cellar of 177 -> its left rope comes up beside the chest; back the same way, home by 182's carts."""
    r = run.real
    for _ in range(4):
        if 53 in _saved(run):
            break
        ok = _to_183(run) and _swim(run, (250, 122, 315, 146)) and _well(run, 0x11)
        run.say("yard: middle cellar", ok, _room_id(r), [round(v) for v in r.pos()])
        ok = ok and _steps(run, "g:340,212 c:14") and _room_id(r) == 183 and _free_slime(run, 10)
        for _ in range(3):
            if ok and not _slimes_on(run):
                for q in _lying(run, 3000):
                    _fetch(run, q, tries=3)
        ok = ok and _well(run, 0x12) and _steps(run, "g:516,116 c:14")
        run.say("yard: out again", ok, _room_id(r), [round(v) for v in r.pos()], _pile(run))
        if _room_id(r) == 183 and _swim(run, (890, 380, 950, 440)) and _exit(run, 0x13, to=182):
            for _ in range(3):
                if 53 not in _saved(run) and (_slimes_on(run) or _lying(run, 3000)):
                    _send(run)
        _get_home(run)
    run.checkpoint("prize_yard")
    return 53 in _saved(run)


def phase_prize_forest(run):
    """Forest, the optional tanks of 83 (Boiglar, slime 55; right exit of 78 above the rope) and 81 (slime 57; left exit of 80's upper field): the way of cap_forest over the cart lines."""
    r = run.real
    old = len(_saved(run))
    _trip(run, 1, "w:1")
    phase_trip2(run)
    _hold(r, set(), 150, lambda: False)
    if 55 not in _saved(run):
        _trip(run, 1, "g:440,300 g:441,243 c:8 h:L,80 w:30 g:322,125 g:312,90 g:360,50 g:430,40 x:U g:416,476 c:10 h:L,60 g:290,300 g:290,230 g:440,220 e:12 arena e:10")
        run.checkpoint("prize_83")
    if 57 not in _saved(run):
        _trip(run, 1, ("g:440,300 g:441,243 c:8 h:L,80 w:30 g:322,125 g:312,90 g:360,50 g:430,40 x:U g:416,476 c:10 h:L,60 " if _room_id(r) == 67 else "") + "e:13 g:392,692 c:12 h:R,70 r:9,512,440 e:10 e:14 r:19,967,425,L^ e:11 e:11 arena")
        _trip(run, 1, "e:10 e:10 home")                           # 80 has no cart: down to 79's
        run.checkpoint("prize_81")
    return len(_saved(run)) > old


def phase_cap_forest(run):
    """Slimes 54 (67), 19 (69), 21 (80) and 26 (65): the ropes hang now and are climbed by hovering; 69 and 79 are crossed by driving parked carts; in 79 a bomb opens the line and the two captives' carts are
    brought into place for cap_forest2; the hall's riddle; its well comes out beside the smiley carts."""
    r = run.real
    old = len(_saved(run))
    _trip(run, 1, "w:1")
    phase_trip2(run)                                              # rooms 64-66, round the rails
    _hold(r, set(), 150, lambda: False)
    _trip(run, 1, "g:440,300 g:441,243 c:8 h:L,80 w:30 s:12 e:12 g:408,475 c:10 h:L,60 e:13 g:392,692 c:12 h:R,70 r:9,512,440 s:16 cart e:10 e:14 r:19,967,425,L^")
    if _room_id(r) != 79:
        return len(_saved(run)) > old
    for _ in range(5):                                            # the bomb sleeps at (160,504)
        if r.flag(271) or not (_steps(run, "g:90,508 d:R w:20") and 24 in _pile(run)):
            if r.flag(271):
                break
            _hold(r, set(), 400, lambda: False)
            continue
        _steps(run, "g:150,272 h:R,4 f:R w:200")
    run.say("line open", r.flag(271))
    if not r.flag(276) and _steps(run, "g:120,610 d:R"):
        _ram(run, 17, pygame.K_RIGHT, lambda: r.flag(276))
        run.say("lower captive off his cart", r.flag(276))
        if r.pos()[0] > 400:                                      # the dash took him over the bridge: captive 43 lies here, round once more with him
            _trip(run, 1, "s:32 e:10 e:13 g:392,692 c:12 h:R,70 r:9,512,440 cart e:10 e:14 r:19,967,425,L^ w:30")
            if _room_id(r) != 79:
                return len(_saved(run)) > old
    for _ in range(6):
        if r.flag(486) or not _steps(run, "g:104,480 g:150,280 g:300,250 g:640,192"):
            break
        x = _actor_pos(r, 18)[0]
        _steps(run, "g:%d,192 d:R w:60" % (x - 75))
    run.say("upper captive's cart on the line", r.flag(486), _actor_pos(r, 18)[:3])
    if not _exit(run, 0x11, to=80):
        return len(_saved(run)) > old
    return _forest_hall(run, old)


def _forest_hall(run, old):
    """From 80's upper door: down the left rope to the chest of slime 21, with him over into the hall 65 and out by its well."""
    r = run.real
    _steps(run, "g:192,140 d:D h:D,20 g:72,262 h:D,160 w:30")
    _free_slime(run, 12)
    for _ in range(4):
        if any(_type(r, k) < 152 for k in _pile(run)[:1]):
            _steps(run, "b:R w:5")
    for k in _lying(run):
        _fetch(run, k)
    _steps(run, "g:72,722 c:16 g:72,262 g:312,262 h:D,160 w:30")
    if r.flag(273) and _room_id(r) == 80:                         # the riddle is solved already: just through the hall
        _exit(run, 0x12, to=65)
        story_control(run, "hall", limit=2000, skip=30, every=60)
    if _hall_riddle(run):
        _steps(run, "g:330,240 h:D,60 g:232,425 v:D w:20")
        _free_slime(run, 20)
        _steps(run, "g:214,725 v:D w:60")
        _send(run)
    _get_home(run)
    return len(_saved(run)) > old


def phase_cap_forest2(run):
    """Slimes 43 and 44 on the carts of room 79 (a captive's chest falls off when its cart is destroyed, ARM9 0x0208c78c): 43 lies at (992,768) since cap_forest; for 44 Rocket drives cart 19 into the captive's cart."""
    r = run.real
    old = len(_saved(run))
    _trip(run, 1, "w:1")
    phase_trip2(run)
    _hold(r, set(), 150, lambda: False)
    text = "g:440,300 g:441,243 c:8 h:L,80 w:30 g:322,125 g:312,90 g:360,50 g:430,40 x:U"
    _trip(run, 1, text)
    for _ in range(5):                                            # the second rope is missed now and then
        if _room_id(r) != 78 or r.pos()[1] < 400:
            break
        _steps(run, "g:408,475 c:10")
    text = "h:L,60"
    if r.flag(276) and 43 not in _saved(run):
        text += " e:11 seed s:32 e:10"
    _trip(run, 1, text + " e:13 g:392,692 c:12 h:R,70 r:9,512,440 cart e:10 e:14 r:19,967,425,L^ w:60")
    if r.flag(277) and _room_id(r) == 79:
        _free_slime(run, 33)
        _send(run)
    _get_home(run)
    return len(_saved(run)) > old


def phase_cap_mount3(run):
    """Slimes 71 (114, on the one-step plateau: hover up) and 29 (118, the upper field is reached from the east)."""
    return _trip(run, 3, MT3)


def phase_cap_mount4(run):
    """Slime 50 (113): up the stairs on the left, the smiley carts stand at their foot."""
    return _trip(run, 3, "e:10 g:285,380 h:UL,200 w:10 s:15 g:115,205 g:285,380 cart home")


WELL_SOUTH = "e:11 e:11 g:112,140 h:D,90 w:60 e:11 s:8 e:11 e:11 e:11 g:75,160 g:110,320 cart home"


def _river(run, start, dash, land, done, tries=5):
    """Dash from `start` into the current of room 124 (runs clockwise) and steer ashore: `land` = ((frames, keys), ...)."""
    r = run.real
    for _ in range(tries):
        if done():
            return True
        if not _steps(run, "g:%d,%d" % start):
            return False
        for n, keys in ((60, dash | {pygame.K_z}), (60, dash)) + land:
            for _ in range(n):
                if n > 60 and done():
                    break
                r.frame(keys)
        _hold(r, set(), 240, done)
    return done()


def phase_cap_well(run):
    """Slimes 80 (124, the east bank of the river) and 45 (121): 112's well -> 125 -> its lower well -> 124, across the river, south through 123 and 122."""
    r = run.real
    K = pygame
    old = len(_saved(run))
    if not _home_to_stage(run, 3, 112) or not _steps(run, "g:300,250 g:424,250"):
        return False
    for _ in range(6):
        if _room_id(r) == 112:
            _goto(run, 424, 178, patience=2)
            _hover(r, K.K_UP)
            _hold(r, set(), 90, lambda: _room_id(r) != 112)
    _hold(r, set(), 60, lambda: False)
    for _ in range(4):
        if _room_id(r) == 125:
            _steps(run, "g:150,130 v:D g:64,325 v:D w:60")
    if _room_id(r) != 124:
        return False
    dry = lambda: _actor_pos(r, 0)[2] in (0, 2, 4, 10)
    if not _river(run, (300, 130), {K.K_RIGHT}, ((400, {K.K_DOWN, K.K_LEFT}),), lambda: dry() and r.pos()[0] > 600 and 220 < r.pos()[1] < 620):
        return False
    _free_slime(run, 18)
    run.checkpoint("east_bank")
    for _ in range(4):                                            # back into the river, round the block and ashore at the lower left
        if r.pos()[1] > 650:
            break
        for keys, n in (({K.K_z, K.K_RIGHT}, 60), ({K.K_RIGHT}, 60)):
            for _ in range(n):
                r.frame(keys)
        for _ in range(900):
            r.frame({K.K_DOWN, K.K_LEFT} if r.pos()[1] > 600 and r.pos()[0] < 300 else ())
            if r.pos()[1] > 650 and dry():
                break
    _trip(run, 3, WELL_SOUTH)
    return len(_saved(run)) > old


def phase_cap_tomb3(run):
    """Slime 48 (104), when the raider with the chest got away in cap_tomb2: 104 has carts of its own (floating ones). The raiders there throw Rocket out of the room now and then: back in."""
    r = run.real
    old = len(_saved(run))
    _trip(run, 2, "e:10 e:11 e:11 e:13 e:10 e:13 e:11 g:70,500 g:340,300 g:340,110 e:12")
    for _ in range(5):
        if len(_saved(run)) > old or _room_id(r) not in (103, 104):
            break
        if _room_id(r) == 103:
            if not _exit(run, 0x12, to=104):
                break
        if _slimes_on(run) or _lying(run, 3000) or _free_slime(run, 18, tries=12):
            _send(run)
    _get_home(run)
    run.say("slimes", old, "->", len(_saved(run)))
    return len(_saved(run)) > old


def phase_cap_wood(run):
    """Slimes 49 and 58 (139): in 138 a hidden path leads behind the trees at the upper left to the exit 14; the carts of 138 take them home."""
    return _trip(run, 4, "e:10 g:140,205 h:L,90 h:U,60 x:L s:26 seed s:27 e:10 h:D,70 h:R,90 g:150,215 g:150,300 cart home")


def _off_plateau(run, code, key=pygame.K_LEFT, tries=8):
    """Down from a one-step plateau: to its edge on the side of `key` and over it, until the way to exit `code` is free. The slime that falls off on the way is fetched by _exit."""
    r = run.real
    for t in range(tries):
        _hold(r, set(), 200, lambda: _actor_pos(r, 0)[2] in (0, 2))
        _, _, seen, out = _floor(r)
        if out.get(code, ((), []))[1]:
            return True
        cells = [q[-2:] if len(q) > 2 else q for q in seen]
        if not cells:
            break
        far = (min if key in (pygame.K_LEFT, pygame.K_UP) else max)(cells, key=lambda q: (q[0], abs(q[1] * 8 - r.pos()[1])) if key in (pygame.K_LEFT, pygame.K_RIGHT) else (q[1], abs(q[0] * 8 - r.pos()[0])))
        _goto(run, far[0] * 8 + 6, far[1] * 8 + 4, patience=2)
        _hover(r, key)
        _hold(r, set(), 40, lambda: False)
    return False


def phase_cap_mount5(run):
    """Slime 87 (116, east of 115, on the one-step plateau); home by 115's carts."""
    old = len(_saved(run))
    _trip(run, 3, MT_115 + "g:185,585 d:R g:430,560 g:520,470 e:12 g:275,275 v:R w:20 s:22")
    if _room_id(run.real) == 116 and _off_plateau(run, 0x10):
        _trip(run, 3, "e:10 cart home")
    _get_home(run)
    return len(_saved(run)) > old


def _hear(run, limit=6000, calm=120):
    """Follow a scene with A until Rocket has stood free for `calm` frames (no A while he is free: that would be a dash)."""
    r = run.real
    n = 0
    for i in range(limit):
        n = n + 1 if _actor_pos(r, 0)[2] in (0, 2) else 0
        if n > calm:
            return True
        r.frame({pygame.K_z} if not n and i % 40 < 3 else ())
    return False


def _talk(run, x, y, key):
    """Stand at (x, y), look that way, A, and hear him out."""
    r = run.real
    ok = _goto(run, x, y, patience=2)
    _hold(r, {key}, 25, lambda: False)
    _hold(r, {pygame.K_z}, 3, lambda: False)
    _hold(r, set(), 20, lambda: False)
    return _hear(run) and ok


def _firewood(run):
    """The dojo of the mind (53): eleven bundles of wood hide in the objects (type 40, slots 10-20). A dash shakes one onto his head; three at a time into the fire (B from below, without a direction)."""
    r = run.real
    K = pygame

    def stoke():
        for _ in range(6):
            if not _pile(run) or _room_id(r) != 53:
                return
            _goto(run, 256, 290, patience=2)
            _hold(r, {K.K_UP}, 4, lambda: False)
            _hold(r, set(), 6, lambda: False)
            for i in range(70):
                r.frame({K.K_x} if i < 4 else ())
            _hear(run, calm=30)
    for _ in range(3):
        for s in (17, 13, 12, 10, 11, 14, 18, 19, 20, 16, 15):
            for t in range(6):
                if _room_id(r) != 53:
                    return True
                if _type(r, s) != 40 or _actor_pos(r, s)[2] == 138:
                    break
                if _actor_pos(r, s)[2] not in (163, 157):
                    _fetch(run, s, 3)
                    break
                x, y = _actor_pos(r, s)[:2]
                dx, dy, key = ((0, 44, K.K_UP), (-44, 0, K.K_RIGHT), (44, 0, K.K_LEFT), (0, -40, K.K_DOWN))[t % 4]
                _goto(run, x + dx, y + dy, patience=2)
                if abs(r.pos()[0] - x - dx) + abs(r.pos()[1] - y - dy) < 24:
                    _dash(r, key)
                    _hold(r, set(), 60, lambda: False)
            if len(_pile(run)) >= 3:
                stoke()
        stoke()
    return _room_id(r) != 53


def _catch_goonin(run, tries=600):
    """The dojo of skill (54): Gooshido and twenty doubles (type 164, state 161; 162 = gone) stand still while they are out of sight. A dash from a reachable spot 44 px beside the nearest one."""
    r = run.real
    K = pygame
    for _ in range(tries):
        if _room_id(r) != 54:
            return True
        if _actor_pos(r, 0)[2] == 157:
            _hear(run)
            continue
        x, y = r.pos()
        left = sorted((abs(_actor_pos(r, s)[0] - x) + abs(_actor_pos(r, s)[1] - y), s) for s in list(range(10, 30)) + [50] if _type(r, s) == 164 and _actor_pos(r, s)[2] in (159, 160, 161))
        seen, went = _floor(r)[2], False
        for _, s in left:
            gx, gy = _actor_pos(r, s)[:2]
            spots = []
            for kx, ky, key in ((0, 1, K.K_UP), (0, -1, K.K_DOWN), (1, 0, K.K_LEFT), (-1, 0, K.K_RIGHT)):
                for o in (0, -8, 8, -14, 14):
                    hx, hy = gx + (o if ky else 0), gy + (o if kx else 0)
                    if hy + ky * 44 < 414 and all((int(hx + kx * e) // 8, int(hy + ky * e) // 8) in seen for e in range(24, 50, 8)):      # y 414: the way out, he asks whether to give up
                        spots.append((abs(hx + kx * 44 - x) + abs(hy + ky * 44 - y) + abs(o) * 4, hx + kx * 44, hy + ky * 44, key))
                        break
            if spots:
                _, a, b, key = min(spots)
                _goto(run, a, b, patience=1)
                q, me, went = _actor_pos(r, s)[:2], r.pos(), True
                if (abs(q[0] - me[0]) if key in (K.K_UP, K.K_DOWN) else abs(q[1] - me[1])) < 20:
                    _dash(r, key)
                break
        if not went:
            _goto(run, 256, 300, patience=1)
            _hold(r, set(), 30, lambda: False)
    return _room_id(r) != 54


def phase_goonins(run):
    """Fifty slimes are home: the ball is off the hole in the palace garden (room 1). Hover into it -> Goonin Spy Hole (52); a dash through each paper wall -> the trials of mind (53), skill (54) and
    body (55: Tokyo Tom hides behind the only flag with stars and stripes). Then Rocket has the Master Blast (crystals break)."""
    r = run.real
    K = pygame
    if _room_id(r) == 6:
        if not _steps(run, "g:200,190 g:200,330 g:132,345 g:132,390 x:D w:60"):
            return False
        run.layer, run.layer_sig = 0, mapsig(r)                   # down the stairs and out: the ground floor
        if not _steps(run, "g:300,280 g:352,200 g:352,40 x:U w:30 g:288,330 w:60 g:104,290"):
            return False
    for _ in range(4):
        if _room_id(r) == 1:
            _steps(run, "g:104,312 v:D w:40")
    if _room_id(r) != 52:
        return False
    _talk(run, 168, 140, K.K_UP)
    for room, x, play in ((53, 122, _firewood), (54, 168, _catch_goonin), (55, 216, lambda run: _steps(run, "g:192,120 d:U w:30"))):
        for _ in range(4):
            if _room_id(r) == 52:
                _steps(run, "g:%d,150 d:U w:30" % x)
        if _room_id(r) != room:
            run.say("not in dojo", room, "but", _room_id(r))
            return False
        _hear(run)
        if room == 55:
            _hold(r, {K.K_UP}, 160, lambda: _actor_pos(r, 0)[2] == 157)
            _hear(run)
        else:
            _talk(run, 256, 300, K.K_UP)
        play(run)
        _hear(run)
        run.say("dojo", room, "done", _room_id(r) == 52)
        if _room_id(r) != 52:
            return False
    run.checkpoint("master_blast")
    return True


def phase_summit(run):
    """With the Master Blast: out of the Goonins' hole over the net (one step high), Callmigh Bluff, level 4: the crystal in the lower left corner breaks at a dash -> level 5 (slime 47) -> the top of the bluff
    (153, y < 200) -> 155 -> the ring 156."""
    r = run.real
    for _ in range(4):
        if _room_id(r) == 52:
            _steps(run, "g:168,216 v:D w:60")
    if _room_id(r) == 1:
        run.layer, run.layer_sig = 0, mapsig(r)
        if not _steps(run, "g:200,330 g:288,340 g:288,385 x:D w:30"):
            return False
    if _room_id(r) in (0, 6):
        if _room_id(r) == 6 and not _steps(run, "g:200,190 g:200,330 g:132,345 g:132,390 x:D w:60"):
            return False
        phase_day4_trip_to_map(run)
        island_map_to_icon(run, "Callmigh Bluff", 5)
        story_control(run, "Callmigh Bluff", limit=6000, skip=300, every=120)
    if _room_id(r) in (152, 153) and r.pos()[1] > 200 and not _bluff_up(run):
        return False
    y, room = (lambda: r.pos()[1]), (lambda: _room_id(r))
    if room() == 154 and y() > 700:
        if not _legs(run, [("g:376,1000 g:376,1105 g:220,1112 g:160,1112 d:L g:80,1000 g:80,905 c:12 w:30", lambda: y() < 700)], tries=4):
            return False
        _steps(run, "h:D,40 w:60")
    if not _legs(run, [("g:64,600 g:64,670 x:D w:30", lambda: room() == 153),
                       ("g:64,800 h:R,120 g:400,785 g:432,740 x:U w:30", lambda: room() == 154)], tries=4):
        return False
    _steps(run, "g:415,560")
    if 47 not in _saved(run):
        _free_slime(run, 15)
    if not _legs(run, [("g:415,560 g:415,400 c:12 w:40", lambda: room() == 153 and y() < 300)], tries=4):
        return False
    run.checkpoint("summit")
    _hold(r, {pygame.K_LEFT}, 40, lambda: False)
    return _exit(run, 0x15, to=155) and _exit(run, 0x11, to=156)


def phase_top_ring(run, most=99):
    """The ring on top of Callmigh Bluff (156): a tank of 430 HP against our 160. Our boulders and shells are shot down (15 HP in 8,800 frames), but his own ammo does about 40 a piece: raids all the time."""
    r = run.real
    if _room_id(r) == 156 and not _ring_call(run):
        return False
    if not _battles(run, "top_ring", (100, 150, 30, 200, 1, 60, 250, 310), lambda: phase_tank_harass(run, hearts=2, limit=40000)) and not (      # over at his guns: 3 of 6 battles won, 5,000 frames each
            _room_id(r) in (31, 32) and phase_feathers(run, waits=(90, 60, 5, 40, 150, 200), battle=lambda run, **kw: phase_tank_raid(run, most=most, **kw))):
        return False
    story_control(run, "ring", limit=6000, skip=200, every=60)
    run.checkpoint("top_ring")
    return True


def phase_top_ring_raid(run):
    return phase_top_ring(run, most=5)


def phase_long_rope(run):
    """After the ring: 155 -> top of 153, the coiled rope at (264,312) is dashed off the edge (flag 409) and he slides down to the left ledge of level 1 -> cave door (128,2744) -> exit 13 of 154 ->
    163 -> 164, the statue there fills all hearts. North of it: boss 5."""
    r = run.real
    room, y = (lambda: _room_id(r)), (lambda: r.pos()[1])
    if not _legs(run, [("g:40,130 h:L,60", lambda: room() == 155)], tries=6):
        return False
    r.flag(22) or _seed(run)
    if not _legs(run, [("g:300,225 g:160,200 g:75,300 g:75,360 x:D w:40", lambda: room() == 153)], tries=6):
        return False
    if not _legs(run, [("g:350,95 g:200,95 g:120,150 g:120,200 h:R,40 g:250,200 g:264,286 d:D w:200 h:D,30 w:260" if r.pos()[0] > 200 else
                        "g:85,60 g:120,150 g:120,200 h:R,40 g:250,200 g:264,286 d:D w:200 h:D,30 w:260", lambda: y() > 2000),
                       ("g:128,2775 h:U,80 w:30", lambda: room() == 154)], tries=4):
        return False
    run.say("long rope down", r.flag(409))
    return _exit(run, 0x13, to=163) and _exit(run, 0x20, to=164)


PROJECTILES = 0x0213E880                         # the game's list of projectiles: 80 records of 0x74 bytes, +0 x, +4 y, +0x14 z (fixed point /256), +0x54 type (0 = free), +0x55 state


def _shots(r, kinds):
    """The projectiles of these types in flight: (type, state, x, y, z)."""
    u, out = r.emu.memory.unsigned, []
    for k in range(80):
        a = PROJECTILES + k * 0x74
        t = u.read_byte(a + 0x54)
        if t in kinds:
            sg = lambda v: (v - (1 << 32) if v >> 31 else v) / 256.0
            out.append((t, u.read_byte(a + 0x55), sg(u.read_long(a)), sg(u.read_long(a + 4)), sg(u.read_long(a + 0x14))))
    return out


def phase_loon(run, limit=30000):
    """Boss 5, Harvest Loon (165, actor slot 10, 12 HP). He hovers over the abyss where nothing thrown gets to him; his sickles (projectile 0x64) have to go back: with the slime knight (type 7) on the head the
    Y button swings the sword (projectile 0x0d), which sends a sickle off the way Rocket looks. So: knight on the head, below the boss, look up, swing when a sickle is close."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    if _room_id(r) == 164:
        _exit(run, 0x11, to=165)
        story_control(run, "Harvest Loon", limit=6000, skip=60, every=60)
    f0, hp, swings, tap = r.f, None, 0, 0
    boss = lambda: _actor_pos(r, 10)

    def go(x, y, tol=3):
        dx, dy = x - r.pos()[0], y - r.pos()[1]
        return ({K.K_RIGHT} if dx > tol else {K.K_LEFT} if dx < -tol else set()) | ({K.K_DOWN} if dy > tol else {K.K_UP} if dy < -tol else set())
    while r.f - f0 < limit and _room_id(r) == 165:
        b, me, st = boss(), r.pos(), _actor_pos(r, 0)[2]
        now = (b[3], _actor_pos(r, 0)[3])
        if now != hp:
            hp = now
            run.say("Loon: %d HP, Rocket %d half hearts, boss state %d at %d, me %s, frame %d" % (now + (b[2], b[0], [round(v) for v in me], r.f - f0)))
        if st in (117, 30) or b[3] <= 0 or b[3] > 12 or r.flag(411):
            break
        if st in (157, 159):
            r.frame({K.K_z} if r.f % 24 < 3 else set())
            continue
        if st not in (0, 1, 2, 138):
            r.frame(())
            continue
        sickles = [q for q in _shots(r, (0x64,)) if q[1] <= 1]
        big = [(0x57, 0) + tuple(_actor_pos(r, k)[:2]) + (0,) for k in range(20, 24) if _actor_pos(r, k)[2] in (0x23, 0x24, 0x25)]
        near = [q for q in sickles + big if abs(q[2] - me[0]) < 26 and -44 < q[3] - me[1] < 10]
        low = [q for q in big if q[3] > 296]                      # his big scythe sweeps along the ground from the left corner, 1 px a frame: charge on the spot, let go, fly over it to the left
        if low and st in (0, 2) and 10 < me[0] - low[0][2] < 66:
            for keys, n in (({K.K_z}, 24), ((), 3), ({K.K_LEFT}, 45)):
                for _ in range(n):
                    r.frame(keys)
            continue
        if low and me[0] - low[0][2] >= 66 and me[0] < 150:       # room to land is needed
            r.frame(go(180, 308))
            continue
        near = [q for q in near if q not in low]
        reapers = [q for q in _shots(r, (0x66,)) if q[1] == 2 and abs(q[2] - me[0]) < 46 and -56 < q[3] - me[1] < 40]     # the last four HP: little reapers fly at him, the sword sends them back as well
        if _pile(run):
            if (near or reapers) and tap <= 0:
                q = min(near + reapers, key=lambda q: abs(q[2] - me[0]) + abs(q[3] - me[1]))
                dx, dy = q[2] - me[0], q[3] - me[1]
                look = K.K_UP if q in near or (dy < 0 and abs(dy) >= abs(dx) * 0.7) else K.K_DOWN if abs(dy) > abs(dx) else K.K_RIGHT if dx > 0 else K.K_LEFT
                for n in range(3):
                    r.frame({look})
                for n in range(4):
                    r.frame({K.K_a})
                swings, tap = swings + 1, 8
            else:
                tap -= 1
                r.frame(go(min(max(b[0], 40), 205), 300))
            continue
        knights = [(abs(x - me[0]) + abs(y - me[1]), x, y, k) for k, x, y, c, q in _actors(r) if k > 23 and _type(r, k) == 7 and u.read_byte(0x2143b20 + k * 0x11c + 0x3e) == 165]
        if near or not knights:                                   # out of the sickles' way
            q = near[0] if near else (0, 0, b[0], 0, 0)
            r.frame({K.K_LEFT} if (me[0] < q[2] and me[0] > 45) or me[0] > 200 else {K.K_RIGHT})
        else:
            d, x, y, k = min(knights)
            if d > 60 or abs(y - me[1]) > 14:
                r.frame(go(x + (42 if x < me[0] else -42), min(max(y, 292), 316)))
            else:
                _dash_into(run, x, y)
    run.say("Loon: over,", boss(), "Rocket", _actor_pos(r, 0), swings, "swings", r.f - f0, "frames", "flag", r.flag(411))
    if boss()[3] > 0 and not r.flag(411):
        return False
    story_control(run, "Loon beaten", limit=9000, skip=120, every=60)
    run.checkpoint("loon")
    return True


def phase_loon_home(run):
    """Behind Harvest Loon: 166, the captive in the chest (184,184), and home."""
    r = run.real
    if _room_id(r) == 165 and r.pos()[1] > 60:
        _steps(run, "g:126,285 h:U,60 g:126,110 g:126,40 x:U w:60")
    if _room_id(r) == 165 and r.pos()[1] < 60:
        _hold(r, {pygame.K_UP}, 90, lambda: _room_id(r) == 166)
    for _ in range(900):                                          # no story_control here: its test steps lead out of the door again
        if _room_id(r) == 166 and _actor_pos(r, 0)[2] == 0:
            break
        r.frame({pygame.K_z} if _actor_pos(r, 0)[2] == 157 and r.f % 24 < 3 else set())
    if _room_id(r) != 166:
        return False
    if _pile(run):
        _hold(r, {pygame.K_x}, 3, lambda: False)
        _hold(r, set(), 40, lambda: False)
    for _ in range(5):
        _goto(run, 184, 232, patience=2)
        _dash(r, pygame.K_UP)
        if _hold(r, set(), 60, lambda: _actor_pos(r, 0)[2] == 157) or _actor_pos(r, 0)[2] == 157:
            break
    last, tries = None, 0
    for n in range(20000):
        k = (_room_id(r), _actor_pos(r, 0)[2])
        if k != last:
            run.say("home from the bluff:", n, k, [round(v) for v in r.pos()], len(_saved(run)))
            last = k
        if k[1] == 0 and k[0] in (0, 6):
            break
        if k == (166, 0):                                         # the bishop is free, the winged portal turns: onto it
            for _ in range(8):                                    # he wants to come along: onto the head with him, the knight stays here
                if any(_type(r, k) == 162 for k in _pile(run)):
                    break
                if _pile(run):
                    _hold(r, {pygame.K_x}, 3, lambda: False)
                    _hold(r, set(), 40, lambda: False)
                f = [(x, y) for k, x, y, c, q in _actors(r) if _type(r, k) == 162]
                if f:
                    _goto(run, f[0][0], f[0][1] + 44, patience=2)
                    _dash(r, pygame.K_UP)
                    _hold(r, set(), 40, lambda: False)
            run.say("on the head:", [_type(r, k) for k in _pile(run)])
            _steps(run, "g:100,190 g:142,150 h:U,40 w:30")
            tries = tries + 1
            if tries > 6:
                break
            continue
        r.frame({pygame.K_z} if k[1] != 0 and r.f % 24 < 3 else set())
    run.checkpoint("loon_home")
    return _room_id(r) in (0, 6)


def phase_stage6(run):
    """At home after stage 5: out of the house, the story leads to the king (one more heart, flag 629 'Stage 6 Appears'), then the island map and stage 6 (icon 6)."""
    r = run.real
    last = None
    for n in range(12000):
        k = (_room_id(r), _actor_pos(r, 0)[2])
        if k != last:
            run.say("stage 6 story:", n, k, [round(v) for v in r.pos()])
            last = k
        if r.flag(629) and k[1] == 0:
            break
        if k[1] == 0 and k[0] == 6:
            _steps(run, "g:200,190 g:200,330 g:132,345 g:132,390 x:D w:60")
        elif k == (0, 0):                                         # the king and the bishop stand in the square
            run.layer, run.layer_sig = 0, mapsig(r)
            _steps(run, "g:300,290 g:322,280" if n % 2 else "g:200,330 g:300,330 g:340,300")
        r.frame({pygame.K_z} if k[1] != 0 and r.f % 24 < 3 else set())
    run.checkpoint("stage6_king")
    if not r.flag(629) or not _steps(run, "g:184,300 g:184,420 x:D w:60 g:288,340 g:288,385 x:D w:30"):
        return False
    run.layer, run.layer_sig = 0, mapsig(r)
    phase_day4_trip_to_map(run)
    island_map_to_icon(run, "stage 6", 6)
    return _room_id(r) == 168


def _coaster(run, ride):
    """Room 172: the smiley cart at the head of the staircase (slot 10, (765,40)), from the right side at (800,43). ride=False: every slime on the head goes in and the cart takes them home, the next one
    comes. ride=True: Rocket hops in; the ride over the water takes 1,120 frames and ends on the island in the upper left (50,58)."""
    r = run.real
    K = pygame
    if _room_id(r) != 172 or not _steps(run, "g:800,260 g:810,220 g:810,120 g:800,43" if r.pos()[1] > 130 or r.pos()[0] < 700 else "g:810,60 g:800,43"):
        return False
    _hold(r, set(), 1600, lambda: abs(_actor_pos(r, 10)[0] - 765) < 4 and _actor_pos(r, 10)[1] == 40)
    if not ride:
        n0, want = len(_saved(run)), len(_slimes_on(run))
        for _ in range(8):
            if not _pile(run):
                break
            for keys, n in (({K.K_LEFT}, 4), ({K.K_x, K.K_LEFT}, 4), ((), 40)):
                for _ in range(n):
                    r.frame(keys)
        _goto(run, 812, 110, patience=2)                          # the next cart runs over anyone who stands close to the edge
        _hold(r, set(), 1400, lambda: len(_saved(run)) >= n0 + want)
        _hold(r, set(), 200, lambda: False)
        run.say("coaster: slimes home", n0, "->", len(_saved(run)))
        return len(_saved(run)) >= n0 + want
    for t in range(4):
        for keys, n in (({K.K_LEFT}, 6), ({K.K_z}, 3), ({K.K_LEFT}, 30)):
            for _ in range(n):
                r.frame(keys)
        if _actor_pos(r, 0)[2] == 141:
            break
        _goto(run, 800, 43, patience=2)
    if _actor_pos(r, 0)[2] != 141:
        return False
    _hold(r, set(), 1300, lambda: r.pos()[0] < 60 and r.pos()[1] < 62)
    _hold(r, set(), 60, lambda: False)
    ok = r.pos()[0] < 60 and r.pos()[1] < 62
    _hold(r, {K.K_x}, 4, lambda: False)                           # 'Return to town?': B = no, he hops off (A or a button in a hurry = yes)
    _hold(r, set(), 90, lambda: _actor_pos(r, 0)[2] == 0)
    run.say("coaster: ride ends", ok, [round(v) for v in r.pos()], _actor_pos(r, 0)[2:])
    return ok


def _coaster_hop(run):
    """Room 172 -> the pen in the lower part of 173 (exit 11, a gap in the cliff above the pool): on the coaster once more over the track; where it climbs right below the gap, at (338,64), he hops off with A + up."""
    r = run.real
    K = pygame
    for _ in range(3):
        if _room_id(r) != 172 or not _steps(run, "g:800,260 g:810,220 g:810,120 g:800,43" if r.pos()[1] > 130 or r.pos()[0] < 700 else "g:810,60 g:800,43"):
            return False
        _hold(r, set(), 1600, lambda: abs(_actor_pos(r, 10)[0] - 765) < 4 and _actor_pos(r, 10)[1] == 40)
        for _ in range(4):
            for keys, n in (({K.K_LEFT}, 6), ({K.K_z}, 3), ({K.K_LEFT}, 30)):
                for _ in range(n):
                    r.frame(keys)
            if _actor_pos(r, 0)[2] == 141:
                break
            _goto(run, 800, 43, patience=2)
        _hold(r, set(), 1300, lambda: 330 < r.pos()[0] < 350 and r.pos()[1] <= 66)
        _hold(r, {K.K_z, K.K_UP}, 3, lambda: False)
        _hold(r, {K.K_UP}, 150, lambda: _room_id(r) == 173)
        _hold(r, set(), 60, lambda: False)
        if _room_id(r) == 173:
            return True
    return False


def phase_prize_pen(run):
    """Stage 6, slimes 84 and 88 in the pen of 173: in by the coaster's hop, out through the pool (its water carries him to the right bank, the slimes stay on his head), home by the coaster's cart."""
    r = run.real
    old = len(_saved(run))
    if _stage6_hub(run) and _exit(run, 0x11, to=172) and _coaster_hop(run):
        _trip(run, 6, "s:10 s:11 e:11 w:60")
        if _room_id(r) == 172 and _slimes_on(run):
            _coaster(run, False)
    run.checkpoint("prize_pen")
    if _room_id(r) == 172:                                        # the coaster's cart is no good for the ride home, 170's carts are
        _exit(run, 0x10, to=170)
    _get_home(run)
    run.say("prize pen: slimes", old, "->", len(_saved(run)))
    return len(_saved(run)) >= old + 2


def _stage6_hub(run):
    """To the middle of room 170. Its two rivers only carry him outward (he cannot jump or dash while he swims), so from either bank the way back is a cart ride home and the map."""
    r = run.real
    if _room_id(r) == 170 and _floor(r)[3].get(0x10, ((), ()))[1] and 540 < r.pos()[0] < 740:
        return True
    if _room_id(r) == 183 and _swim(run, (890, 380, 950, 440)):   # no carts here either: back to 182
        _exit(run, 0x13, to=182, tries=3)
    if _room_id(r) == 181:                                        # lost in the cellar: up the nearest rope
        for _ in range(4):
            floor = _floor(r)[2]
            ropes = []
            for g, _ in _floor(r)[3].values():                    # the rope hangs in the middle of the opening down to the first floor below it
                a, b = min(a for a, _ in g) + 3, max(b for _, b in g)
                low = [q for p, q in floor if p == a and b < q < b + 20]
                if low:
                    ropes.append((abs(a * 8 - r.pos()[0]) + abs(min(low) * 8 - r.pos()[1]), a * 8, min(low) * 8 + 29))
            if ropes:
                _steps(run, "g:%d,%d c:14" % min(ropes)[1:])
            if _room_id(r) != 181:
                break
            _hold(r, set(), 60, lambda: False)
    if _room_id(r) == 180:                                        # no carts in 180: through the cellar to its west end, then 170
        for t in range(3):
            if _exit(run, 0x10, to=170, tries=1):
                break
            here = [w[0] for w in _wells(r)]
            if 0x14 in here:
                _cellar_carry(run, 0x14, [(480, 450), (400, 400), (320, 390), (285, 440), (250, 452), (160, 445)], [])
            elif 0x13 in here:
                _cellar_carry(run, 0x13, [(310, 345), (285, 440), (160, 445)], [])
    if _room_id(r) not in (0, 6, 168):
        _get_home(run)
    if _room_id(r) in (0, 6):
        if _room_id(r) == 6 and not _steps(run, "g:200,190 g:200,330 g:132,345 g:132,390 x:D w:60"):
            return False
        phase_day4_trip_to_map(run)
        island_map_to_icon(run, "stage 6", 6)
    return _room_id(r) == 168 and _exit(run, 0x10, to=170)


def phase_coaster(run):
    """Stage 6, room 172: slime 94 in the lower right corner, sent home by the cart of the big staircase; back to 170."""
    r = run.real
    if not _stage6_hub(run):
        return False
    old = len(_saved(run))
    ok = _exit(run, 0x11, to=172) and _free_slime(run, 13) and _coaster(run, False) and _exit(run, 0x10, to=170)
    run.say("coaster phase:", ok, old, "->", len(_saved(run)), "hearts", _actor_pos(r, 0)[3])
    run.checkpoint("coaster")
    return ok and len(_saved(run)) > old


def _dash_at(run, slot, far=100):
    """One dash at the actor in `slot`, from beside or above / below it. True when it sits on Rocket's head afterwards."""
    r = run.real
    K = pygame
    x, y = r.pos()
    ax, ay = _actor_pos(r, slot)[:2]
    dx, dy = ax - x, ay - y
    if min(abs(dx), abs(dy)) > 12 or max(abs(dx), abs(dy)) > far:
        floor = _floor(r)[2]
        spots = [(ax + a, ay + b) for a, b in ((-60, 0), (60, 0), (0, 60), (0, -60)) if (int(ax + a) // 8, int(ay + b) // 8) in floor]
        if not spots:
            return False
        _goto(run, *min(spots, key=lambda q: abs(q[0] - x) + abs(q[1] - y)), patience=1)
        x, y = r.pos()
        ax, ay = _actor_pos(r, slot)[:2]
        dx, dy = ax - x, ay - y
    key = (K.K_RIGHT if dx > 0 else K.K_LEFT) if abs(dx) > abs(dy) else (K.K_DOWN if dy > 0 else K.K_UP)
    for _ in range(24):
        r.frame({K.K_z, key})
    _hold(r, {key}, 40, lambda: _actor_pos(r, slot)[2] in (128, 138))
    for _ in range(3):                                            # hit: it flies in an arc for some 100 frames, he runs along under it and it lands on his head
        _under(run, slot)
        _hold(r, set(), 12, lambda: _actor_pos(r, slot)[2] in (128, 138))
        if _actor_pos(r, slot)[2] != 128:
            break
    return _actor_pos(r, slot)[2] == 138


def _shove(run, kinds, near=90, limit=8):
    """Only the monsters of these types that are close: dash at them and keep them on the head (three fit). Throwing them and clearing a whole room cost nine hearts in the cellar, this none."""
    r = run.real
    here = _room_id(r)
    u = r.emu.memory.unsigned
    for _ in range(limit):
        if _room_id(r) != here or len(_pile(run)) >= 3 or _actor_pos(r, 0)[2] in (117, 30, 23, 26):
            return
        _hold(r, set(), 120, lambda: _actor_pos(r, 0)[2] in (0, 2))
        x, y = r.pos()
        foes = [(abs(a[1] - x) + abs(a[2] - y), a[0]) for a in _actors(r) if a[0] and _type(r, a[0]) in kinds and a[4] in (0, 128) and u.read_byte(0x2143b20 + a[0] * 0x11c + 0x3e) == here
                and abs(a[1] - x) + abs(a[2] - y) < near]
        if not foes:
            return
        _dash_at(run, min(foes)[1])


def _cellar_home(run, limit=4500, east=False):
    """Cellar 181 with a slime on the head: in short stages to the rope at the left, picking the slime up at once whenever a demon knocks it off (6 of 6 trials; dashing at the demons on the way: 3 of 6)."""
    r = run.real
    way = [(310, 345), (300, 400), (285, 440), (250, 452), (205, 450), (160, 445)]
    if r.pos()[0] > 400:
        way = [(480, 450), (400, 400), (320, 390)] + way[1:]
    if east:                                                      # to the rope at the right instead: 180's middle yard, from there 182's carts are near
        way = [(310, 345), (320, 390), (400, 400), (470, 440), (520, 445)]
    t0, i, last, dull = r.f, 0, 0, 0
    while r.f - t0 < limit and _room_id(r) == 181 and _actor_pos(r, 0)[2] not in (117, 30, 23, 26):
        loose = _lying(run, 3000)
        dull = dull + 1 if loose and r.f - last < 20 else 0        # a slime he cannot get at: the fetch gives up at once
        last = r.f
        if dull:
            _hold(r, set(), 40, lambda: False)
            if dull % 4 == 0:
                _shove(run, (80,))
        if loose:
            _fetch(run, loose[0], tries=1)
            d = [abs(q[0] - r.pos()[0]) + abs(q[1] - r.pos()[1]) for q in way]
            i = d.index(min(d))
        elif i < len(way):
            _goto(run, *way[i], patience=1)
            i += 1
        else:
            _steps(run, "g:%d,%d c:14" % way[-1])
            i = len(way) - 2
    return _room_id(r) == 180


def _swim_plan(sc, x, y, area, step=4):
    """Keys for a swim through currents: cells 0x60-0x63 push 3 px a frame (left, right, down, up), a held direction adds 2.5 px (2.0 each way on a diagonal); on land he walks 1.5 px. Breadth-first over
    time, `step` frames a move, until he stands in `area` (x0, y0, x1, y1). -> [(keys, x, y), ...] or None."""
    K = pygame
    push = {0x60: (-3, 0), 0x61: (3, 0), 0x62: (0, 3), 0x63: (0, -3)}
    ways = [((), 0, 0)] + [(k, a, b) for k, a, b in (((K.K_LEFT,), -1, 0), ((K.K_RIGHT,), 1, 0), ((K.K_UP,), 0, -1), ((K.K_DOWN,), 0, 1), ((K.K_LEFT, K.K_UP), -1, -1), ((K.K_RIGHT, K.K_UP), 1, -1),
                                                     ((K.K_LEFT, K.K_DOWN), -1, 1), ((K.K_RIGHT, K.K_DOWN), 1, 1))]

    known = {}

    def solid(x, y):
        k = (int(x) >> 1, int(y) >> 1)
        if k not in known:
            known[k] = sc.solid(k[0] * 2 + 1, k[1] * 2 + 1)
        return known[k]
    codes, W = sc.plane1, sc.W

    def move(x, y, a, b):
        for _ in range(step):
            c = push.get(codes[(int(y) >> 3) * W + (int(x) >> 3)])
            v = (2.0 if a and b else 2.5) if c else (1.2 if a and b else 1.5)
            dx, dy = a * v + (c[0] if c else 0), b * v + (c[1] if c else 0)
            if not solid(x + dx, y + dy):
                x, y = x + dx, y + dy
            elif not solid(x + dx, y):
                x += dx
            elif not solid(x, y + dy):
                y += dy
        return x, y
    key = lambda x, y: (int(x) // 6, int(y) // 6)
    came = {key(x, y): None}
    todo = collections.deque([(x, y)])
    while todo:
        x, y = todo.popleft()
        if area[0] <= x <= area[2] and area[1] <= y <= area[3]:
            path, k = [], key(x, y)
            while came[k]:
                path.append(came[k][1:])
                k = came[k][0]
            return path[::-1]
        for keys, a, b in ways:
            nx, ny = move(x, y, a, b)
            k = key(nx, ny)
            if k not in came:
                came[k] = (key(x, y), keys, nx, ny)
                todo.append((nx, ny))
    return None


def _swim(run, area, limit=2500):
    """Swim to `area` with _swim_plan; a new plan whenever he is more than 14 px off (a raider, the way out of the water)."""
    r = run.real
    here, t0 = _room_id(r), r.f
    inside = lambda: area[0] <= r.pos()[0] <= area[2] and area[1] <= r.pos()[1] <= area[3]
    while r.f - t0 < limit and _room_id(r) == here and _actor_pos(r, 0)[2] not in (117, 30, 23, 26):
        if inside():
            return True
        plan = _swim_plan(RealScene(r), *r.pos(), area)
        if not plan:
            run.say("swim: no way from", [round(v) for v in r.pos()], "to", area)
            _hold(r, set(), 60, lambda: False)
            if r.f - t0 > 400:
                return False
            continue
        for keys, x, y in plan:
            for _ in range(4):
                r.frame(set(keys))
            if inside() or abs(r.pos()[0] - x) + abs(r.pos()[1] - y) > 14:
                break
    return inside()


def _stones(run, stones, half=16):
    """Over stepping stones in the water: `stones` = centres (32 px wide). From the edge of one a plain hop with the direction held carries 60 px (40 frames, 1.5 px each); he steers while he is in the air."""
    r = run.real
    K = pygame

    def steer(x, y, tol=2.0):
        px, py = r.pos()
        ks = set()
        if abs(x - px) > tol:
            ks.add(K.K_RIGHT if x > px else K.K_LEFT)
        if abs(y - py) > tol:
            ks.add(K.K_DOWN if y > py else K.K_UP)
        return ks
    for n, (x, y) in enumerate(stones):
        _hold(r, set(), 200, lambda: _actor_pos(r, 0)[2] in (0, 2, 4, 10))
        px, py = r.pos()
        if n:                                                     # to the edge of the stone he stands on
            ox, oy = stones[n - 1]
            e = half - 5
            ex, ey = ox + max(-e, min(e, x - ox)), oy + max(-e, min(e, y - oy))
            for _ in range(40):
                ks = steer(ex, ey)
                if not ks:
                    break
                r.frame(ks)
            for _ in range(6):
                r.frame(())
        for _ in range(3):
            r.frame({K.K_z} | steer(x, y))
        for _ in range(42):
            r.frame(steer(x, y))
            if _actor_pos(r, 0)[2] == 22:
                break
        for _ in range(8):
            r.frame(())
        px, py = r.pos()
        if abs(px - x) > half + 6 or abs(py - y) > half + 6 or _actor_pos(r, 0)[2] in (22, 130):
            run.say("stones: wet at", n, (x, y), [round(px), round(py)], _actor_pos(r, 0)[2:])
            _hold(r, set(), 300, lambda: _actor_pos(r, 0)[2] == 0)
            return False
    return True


def _stone_dashes(run, stones, key, charge=30):
    """Stepping stones 96 px apart in a row: a dash charged 30 frames flies 88 px. `stones` = centres; between two rows he lands beside the stone and climbs out of the water onto it."""
    r = run.real
    K = pygame
    way = -1 if key == K.K_LEFT else 1

    def to(x, y, n):
        for _ in range(n):
            px, py = r.pos()
            ks = ({K.K_RIGHT if x > px else K.K_LEFT} if abs(x - px) > 2 else set()) | ({K.K_DOWN if y > py else K.K_UP} if abs(y - py) > 2 else set())
            if not ks and _actor_pos(r, 0)[2] != 22:
                break
            r.frame(ks)
    for n, (x, y) in enumerate(stones):
        if n:
            ox, oy = stones[n - 1]
            to(ox + 11 * way, oy + max(-13, min(13, y - oy)), 60)
        _hold(r, set(), 200, lambda: _actor_pos(r, 0)[2] in (0, 2))
        for _ in range(charge):
            r.frame({K.K_z, key})
        r.frame({key})
        _hold(r, set(), 60, lambda: _actor_pos(r, 0)[2] in (0, 22))
        to(x, y, 60)
        _hold(r, set(), 60, lambda: _actor_pos(r, 0)[2] == 0)
        px, py = r.pos()
        if abs(px - x) > 24 or abs(py - y) > 24:
            run.say("stones: wet at", n, (x, y), [round(px), round(py)], _actor_pos(r, 0)[2:])
            _hold(r, set(), 300, lambda: _actor_pos(r, 0)[2] == 0)
            return False
    return True


def _kinds(run):
    """Actor types on Rocket's head, the lowest first."""
    return [_type(run.real, k) for k in _pile(run)]


def _catch(run, kind, want, limit=14):
    """Dash at the nearest reachable monster of type `kind` until the pile on his head reads `want` (types, lowest first). What falls off or sits wrong is thrown away or picked up again. False when
    the pile below it is lost (the caller starts over)."""
    r = run.real
    here = _room_id(r)
    u = r.emu.memory.unsigned
    for t in range(limit):
        if _actor_pos(r, 0)[2] in (117, 30, 23, 26) or _room_id(r) != here:
            return False
        _hold(r, set(), 200, lambda: _actor_pos(r, 0)[2] in (0, 2))
        pile = _kinds(run)
        if pile == want:
            return True
        if pile != want[:-1]:
            return False
        floor = _floor(r)[2]
        x, y = r.pos()
        near = [(abs(a[1] - x) + abs(a[2] - y), a[0]) for a in _actors(r) if a[0] and _type(r, a[0]) == kind and a[4] != 138 and u.read_byte(0x2143b20 + a[0] * 0x11c + 0x3e) == here
                and any((int(a[1]) // 8 + i, int(a[2]) // 8 + j) in floor for i in (-2, -1, 0, 1, 2) for j in (-2, -1, 0, 1, 2))]
        if not near:
            _hold(r, set(), 100, lambda: False)
            continue
        _dash_at(run, min(near)[1])
        run.say("catch", kind, t, _actor_pos(r, min(near)[1]), "pile", _kinds(run), "hearts", _actor_pos(r, 0)[3])
    return _kinds(run) == want


def _rotate(run):
    """Bring the lowest thing of the pile to the top: thrown at a wall 50-70 px away it comes back and lands on Rocket's head."""
    r = run.real
    floor = _floor(r)[2]
    x, y = r.pos()
    before = _kinds(run)
    spots = []
    for a, b in floor:
        for d, key in ((-1, pygame.K_LEFT), (1, pygame.K_RIGHT)):
            n = 0
            while n < 12 and (a + d * (n + 1), b) in floor and (a + d * (n + 1), b + 1) in floor:
                n += 1
            if 6 <= n <= 8:
                spots.append((abs(a * 8 - x) + abs(b * 8 - y), a * 8 + 4, b * 8 + 4, key))
    if not spots:
        return False
    _, sx, sy, key = min(spots, key=lambda q: q[0])
    _goto(run, sx, sy, patience=2)
    _hold(r, {key}, 3, lambda: False)
    _hold(r, {pygame.K_x, key}, 3, lambda: False)
    _hold(r, set(), 20, lambda: False)
    _hold(r, set(), 260, lambda: _kinds(run) == before[1:] + before[:1])
    return _kinds(run) == before[1:] + before[:1]


def _collect(run, want, limit=40, area=(0, 0, 9999, 9999)):
    """Get the monsters `want` (actor types, lowest first) of this room onto Rocket's head: dash at whatever is missing, in any order (what a fight knocks off stays in the room), then sort with _rotate."""
    r = run.real
    here = _room_id(r)
    u = r.emu.memory.unsigned
    for t in range(limit):
        if _actor_pos(r, 0)[2] in (117, 30, 23, 26) or _room_id(r) != here:
            return False
        _hold(r, set(), 200, lambda: _actor_pos(r, 0)[2] in (0, 2))
        pile = _kinds(run)
        if pile == want:
            return True
        missing = list(want)
        extra = [k for k in pile if not (k in missing and (missing.remove(k) or True))]
        if extra:
            for _ in range(len(pile)):
                _hold(r, {pygame.K_x}, 3, lambda: False)
                _hold(r, set(), 45, lambda: False)
            continue
        if not missing:
            _rotate(run)
            run.say("sorted:", _kinds(run))
            continue
        floor = _floor(r)[2]
        x, y = r.pos()
        near = [(abs(a[1] - x) + abs(a[2] - y), a[0]) for a in _actors(r) if a[0] and _type(r, a[0]) in missing and a[4] not in (138, 141, 157) and area[0] <= a[1] <= area[2] and area[1] <= a[2] <= area[3] and u.read_byte(0x2143b20 + a[0] * 0x11c + 0x3e) == here
                and any((int(a[1]) // 8 + i, int(a[2]) // 8 + j) in floor for i in (-2, -1, 0, 1, 2) for j in (-2, -1, 0, 1, 2))]
        hard = [(-_actor_pos(r, k)[3], d, k) for d, k in near]    # the strongest first, while there is nothing to lose
        if not near:
            _hold(r, set(), 100, lambda: False)
            continue
        k = min(hard)[2]
        _dash_at(run, k)
        run.say("collect", t, _type(r, k), _actor_pos(r, k), "pile", _kinds(run), "hearts", _actor_pos(r, 0)[3])
    return _kinds(run) == want


def _cellar_carry(run, well, way, pile):
    """Down one well of room 180 and up another with a pile of monsters on the head: no dashes, no stops. `way` = points in the cellar, the last one right below the rope. True when the pile is whole."""
    r = run.real
    if _well(run, well):
        for x, y in way:
            _goto(run, x, y, patience=1)
        _steps(run, "g:%d,%d c:14" % way[-1])
    _hold(r, set(), 60, lambda: False)
    ok = _room_id(r) == 180 and _kinds(run) == pile
    run.say("under", hex(well), ok, _room_id(r), [round(v) for v in r.pos()], _kinds(run), "hearts", _actor_pos(r, 0)[3])
    return ok


def _well_trip(run, text):
    """Words of `text`: well:13 = down the well 0x13 | up:x,y = climb the rope over that spot | s:10 = free the slime in chest slot 10. A slime that was knocked off his head is fetched before he leaves."""
    r = run.real
    for word in text.split():
        k, _, a = word.partition(":")
        here = _room_id(r)
        for t in range(4):
            if here == 181 and not _slimes_on(run) and not _lying(run, 3000):
                _shove(run, (80,))
            for q in _lying(run, 3000):
                _fetch(run, q, tries=3)
            if here == 180:                                       # demons that came along on his head go: the slime would sit on top and be the first to fall
                for _ in range(4):
                    if not _pile(run) or _slimes_on(run):
                        break
                    _hold(r, {pygame.K_x}, 3, lambda: False)
                    _hold(r, set(), 45, lambda: False)
            if k == "s":
                ok = _free_slime(run, int(a))
            elif k == "well":
                c = _floor(r)[3].get(int(a, 16), ((), ()))[0]
                for _ in range(4):                                # a slime knocked off on the way to the well is fetched again before he goes down
                    if not c or not (_slimes_on(run) or _lying(run, 3000)):
                        break
                    _goto(run, 8 * sum(q[0] for q in c) / len(c) + 4, 8 * sum(q[1] for q in c) / len(c) + 58, patience=2)
                    if _slimes_on(run):
                        break
                    for q in _lying(run, 3000):
                        _fetch(run, q, tries=3)
                ok = _well(run, int(a, 16))
            else:
                if here == 181 and r.pos()[1] > 270:              # the big cellar: along the upper edge, on without a stop
                    x = float(a.split(",")[0])
                    if (x < 250) != (r.pos()[0] < 250):
                        _goto(run, 250, 450, patience=1)
                        _shove(run, (80,))
                    if x > 450:
                        _goto(run, 390, 400, patience=1)
                        _shove(run, (80,))
                ok = _cellar_home(run, east=a == "520,445") if a in ("160,445", "520,445") and _slimes_on(run) else _steps(run, "g:%s c:14" % a) and _room_id(r) != here
            _hold(r, set(), 90, lambda: False)
            if ok or _actor_pos(r, 0)[2] in (117, 30, 23, 26) or _room_id(r) not in (180, 181):
                break
        run.say("wells:", word, ok, _room_id(r), [round(v) for v in r.pos()], _actor_pos(r, 0)[2:], _pile(run), _lying(run, 3000))
        if not ok:
            return False
    return True


def phase_well_slimes(run):
    """Stage 6, room 180 with its seven wells and the cellar 181 below that joins them: slimes 60 and 69, sent home by the carts of room 170. Starts anywhere in 168 or 170."""
    r = run.real
    old = len(_saved(run))
    for home, text in ((60, "well:12 up:328,310 well:17 up:80,172 s:10 well:8 up:176,172 well:13 up:520,445"),
                       (69, "well:12 up:520,445 well:15 up:688,172 s:11 well:16 up:592,172")):
        for _ in range(8):                                        # one slime a trip: the flame demons of the cellar cost four or five hearts each way
            if home in _saved(run):
                break
            if not _stage6_hub(run) or not _exit(run, 0x12, to=180):
                _get_home(run)
                continue
            if _well_trip(run, text) and _exit(run, 0x11, to=182):      # the right yard's door leads to 182 and its carts: no second way through the big cellar
                _send(run)
            _get_home(run)
            run.say("well slimes:", old, "->", len(_saved(run)), "room", _room_id(r), "gold", r.gold())
    run.checkpoint("well_slimes")
    return len(_saved(run)) >= old + 2


def _throw_down(run, stand, cart, near=(0, 0, 200, 9999)):
    """Send every slime on his head home from `stand`: thrown down at the lower rail (a wall behind it, so none flies into the water). True when all of them are home."""
    r = run.real
    n, want = len(_saved(run)), len(_slimes_on(run))
    for _ in range(8):
        if len(_saved(run)) >= n + want:
            break
        for q in _lying(run, 3000):
            if near[0] <= _actor_pos(r, q)[0] <= near[2] and near[1] <= _actor_pos(r, q)[1] <= near[3]:
                _fetch(run, q, tries=2)
        if not _slimes_on(run):
            _hold(r, set(), 300, lambda: len(_saved(run)) >= n + want or bool(_lying(run, 3000)))
            continue
        _goto(run, *stand, patience=2)
        _into_cart(run, pygame.K_DOWN, [cart])
    _hold(r, set(), 500, lambda: len(_saved(run)) >= n + want)
    return len(_saved(run)) >= n + want


def _cannon_ride(run, slot=18):
    """Room 174: the cannon rides round the loop on its cart. A hop into it at (168,274), and it shoots Rocket along the channel to the well."""
    r = run.real
    K = pygame
    for _ in range(4):
        _goto(run, 120, 240, patience=2)
        _hold(r, set(), 1200, lambda: abs(_actor_pos(r, slot)[0] - 168) < 2 and 262 < _actor_pos(r, slot)[1] < 275 and _actor_pos(r, 0)[2] == 0)
        _hold(r, {K.K_z, K.K_RIGHT}, 3, lambda: False)
        _hold(r, {K.K_RIGHT}, 40, lambda: _actor_pos(r, 0)[2] in (145, 146))
        if _actor_pos(r, 0)[2] in (145, 146):
            _hold(r, set(), 700, lambda: _actor_pos(r, 0)[2] == 0 and r.pos()[0] > 700)
            if r.pos()[0] > 700:
                return True
    return False


def _room174(run):
    """Upstream over the stepping stones to slime 62, up the right side, back over the upper channel, both slimes (62, 66) into the carts, with the cannon to the well."""
    r = run.real
    K = pygame

    def over():
        for t in range(6):
            _steps(run, "g:80,440 g:250,440 g:270,372 g:297,372" if t == 0 else "g:270,372 g:297,372")
            if _stones(run, [(352, 370), (424, 368), (488, 368), (520, 368)]):
                _steps(run, "g:532,368")
                if _stones(run, [(584, 368), (656, 376), (728, 352), (800, 375), (868, 370)]):
                    return True
            if r.pos()[0] > 850:
                return True
            if r.pos()[0] > 330:
                _hold(r, {K.K_LEFT}, 200, lambda: r.pos()[0] < 300)
        return False
    if not over():
        return False
    _steps(run, "g:955,300 g:955,200")
    for _ in range(5):                                            # the platypunk up there knocks the slime off his head: floor it first
        if _type(r, 14) != 74 or _actor_pos(r, 14)[3] <= 0 or _actor_pos(r, 14)[0] < 860:
            break
        _dash_at(run, 14)
        if _pile(run):
            _steps(run, "g:955,240 h:D,3 b:D w:20")
    _steps(run, "g:955,300 g:955,350")
    if _actor_pos(r, 10)[2] != 4:
        _free_slime(run, 10)
    ok = False
    for _ in range(5):
        for q in _lying(run, 3000):
            _fetch(run, q, tries=3)
        if _steps(run, "g:955,300 g:955,200 g:930,140 g:890,136 g:870,136"):
            ok = _stone_dashes(run, [(784, 128), (688, 114), (592, 140), (496, 114), (400, 140), (304, 130), (200, 130)], K.K_LEFT)
        if ok:
            break
    run.say("174: across", ok, "pile", _pile(run), "hearts", _actor_pos(r, 0)[3])
    if not ok:
        return False
    if _slimes_on(run):
        _steps(run, "g:120,131 g:110,200")
        _throw_down(run, (100, 282), 20)
    _steps(run, "g:130,240")
    if _free_slime(run, 11):
        _throw_down(run, (100, 282), 20)
    return _cannon_ride(run)


def phase_necropolis_west(run):
    """Stage 6, west half: slime 94 (172) -> coaster -> 173 -> 174 (slimes 62, 66, the cannon) -> well -> 175 (slime 52) -> 176 -> rope -> 178 -> 185 left -> up its well into the middle of 170, which
    opens the left well cover for good (flag 431)."""
    r = run.real
    old = len(_saved(run))
    for t in range(5):
        if r.flag(431):
            break
        if not _stage6_hub(run):
            _get_home(run)
            continue
        ok = _exit(run, 0x11, to=172)
        if ok and _actor_pos(r, 13)[2] != 4:
            ok = _free_slime(run, 13) and _coaster(run, False)
        ok = _coaster(run, True) and _exit(run, 0x12, to=173) and _exit(run, 0x12, to=174) and _room174(run) and _well(run, 0x11)
        run.say("west", t, ok, "room", _room_id(r), "slimes", len(_saved(run)), "hearts", _actor_pos(r, 0)[3])
        if ok:
            if _actor_pos(r, 10)[2] != 4 and _free_slime(run, 10):
                _send(run)
            ok = _exit(run, 0x10, to=176) and _steps(run, "g:232,160 c:14") and _room_id(r) == 178 and _exit(run, 0x10, to=185) and _well(run, 0x14)
        run.say("west", t, ok, "room", _room_id(r), "slimes", len(_saved(run)), "hearts", _actor_pos(r, 0)[3], "cover", r.flag(431))
        if not r.flag(431):
            _get_home(run)
    run.say("necropolis west: slimes", old, "->", len(_saved(run)))
    run.checkpoint("necropolis_west")
    return bool(r.flag(431))


def phase_trick_door_east(run):
    """Stage 6, room 180: the pedestal (480,88) opens the door (flag 436) for a slime with imp (47), monster chest (29) and platypunk (1) on his head, lowest first - the cellar's three statues show one each
    in red, the game compares with the table at 0x0212cac8. The imp lives beside the third well, the chest where slime 69 sits, the platypunk before the door."""
    r = run.real
    for t in range(6):
        if r.flag(436):
            break
        if not _stage6_hub(run) or not _exit(run, 0x12, to=180):
            _get_home(run)
            continue
        if not (_cellar_carry(run, 0x12, [(250, 450), (328, 310)], []) or _room_id(r) == 180 and 200 < r.pos()[1] < 360) or not _collect(run, [47]):
            _get_home(run)
            continue
        if _cellar_carry(run, 0x13, [(390, 395), (440, 440), (520, 445)], [47]) and _cellar_carry(run, 0x15, [(688, 172)], [47]) and _collect(run, [47, 29]) \
                and _cellar_carry(run, 0x16, [(592, 172)], [47, 29]) and _collect(run, [47, 29, 1]):
            for y in (92, 80, 86, 84):
                _steps(run, "g:432,250 g:416,150 g:440,110 g:480,%d" % y if y == 92 else "g:477,%d" % y)
                _hold(r, set(), 200, lambda: r.flag(436))
                if r.flag(436):
                    break
            _hold(r, set(), 500, lambda: False)
        run.say("trick door east:", t, r.flag(436), "pile", _kinds(run), "hearts", _actor_pos(r, 0)[3])
        if not r.flag(436):
            _get_home(run)
    run.checkpoint("trick_door_east")
    return bool(r.flag(436))


def _bomb185(run, right):
    """Room 185: a sleeping rockbomb (type 5) in either half, onto his head on top of what he carries."""
    r = run.real
    K = pygame
    k = 29 if right else 28
    for _ in range(5):
        have = _kinds(run)
        if _type(r, k) != 5 or _actor_pos(r, k)[2] == 138:
            return _actor_pos(r, k)[2] == 138
        x, y = _actor_pos(r, k)[:2]
        _steps(run, "g:%d,%d" % (x + (-84 if right else 84), y))
        _dash(r, K.K_RIGHT if right else K.K_LEFT, 24, 45)
        if _kinds(run) == have + [5]:
            return True
    return False


def _ride177(run):
    """Room 177: the river pushes 3 px a frame to the right and he swims 2.5, so only a cart takes him to the west side; it stops at x 90 and asks 'Return to town?' - no."""
    r = run.real
    for t in range(10):
        if _actor_pos(r, 0)[2] in (117, 30, 23, 26) or _room_id(r) != 177:
            return False
        if _actor_pos(r, 0)[2] != 141:
            _goto(run, 690, 432, patience=2)
            _board(run, (17, 18))
        if _actor_pos(r, 0)[2] == 141:
            _hold(r, set(), 900, lambda: r.pos()[0] < 92 or _actor_pos(r, 0)[2] != 141)
            _off_cart(run)
        if r.pos()[0] < 230 and _actor_pos(r, 0)[2] in (0, 2, 133):
            _hold(r, set(), 200, lambda: _actor_pos(r, 0)[2] in (0, 2))
            return True
    return False


def _riddle170(run):
    """The pedestal (712,184) in the middle of room 170, which hangs together with 168: rockbomb, imp, rockbomb (types 5, 47, 5) on his head, the lowest first. The bombs lie below the two wells."""
    r = run.real
    middle = (530, 120, 745, 335)
    for _ in range(14):                                    # both wells are open: bombs come back whenever none is carried
        if r.flag(435) or _actor_pos(r, 0)[2] in (117, 30, 23, 26):
            break
        here, pile = _room_id(r), _kinds(run)
        if pile == [5, 47, 5] and here == 170:
            for y in (184, 188, 180, 192):
                _steps(run, "g:640,250 g:680,205 g:712,%d" % y if y == 184 else "g:712,%d" % y)
                _hold(r, set(), 200, lambda: r.flag(435))
                if r.flag(435):
                    break
        elif pile == [5, 47] and here == 170:
            _well(run, 0x14)
        elif pile == [5, 47] and here == 185:
            left = r.pos()[0] < 384
            if not _bomb185(run, not left) and _kinds(run) == pile:
                _well(run, 0x14 if left else 0x15)
        elif here == 185:
            if not pile:
                _bomb185(run, r.pos()[0] > 384)
            _well(run, 0x14 if r.pos()[0] < 384 else 0x15)
        elif pile == [5]:
            _collect(run, [5, 47], 6, middle)
        elif pile:
            _hold(r, {pygame.K_x}, 3, lambda: False)
            _hold(r, set(), 45, lambda: False)
        else:
            _well(run, 0x15)
        run.say("riddle 170:", _room_id(r), _kinds(run), "hearts", _actor_pos(r, 0)[3], r.flag(435))
    return bool(r.flag(435))


def phase_necropolis_east(run):
    """Stage 6, east half, behind the door of 180 (flag 436): 182 (slime 74, carts) -> 183, swum with _swim (slime 77) -> well -> 177 (carts) -> 176 -> rope -> the walkway of 178 -> 185 right, a rockbomb,
    up its well into the middle of 170 (flag 432). There the pedestal (712,184) wants rockbomb, imp, rockbomb (types 5, 47, 5): the imp of the square, the second bomb from below the left well."""
    r = run.real
    old = len(_saved(run))
    for t in range(6):
        if r.flag(435):
            break
        if r.flag(431) and r.flag(432):                           # both covers are open: from 168 straight into the middle
            if _stage6_hub(run) and _steps(run, "g:640,300"):
                _riddle170(run)
            continue
        if _room_id(r) != 180 or not (0x11 in _floor(r)[3] and _floor(r)[3][0x11][1]):
            if not _stage6_hub(run) or not _exit(run, 0x12, to=180) or not _cellar_carry(run, 0x12, [(250, 450), (300, 390), (400, 400), (520, 445)], []) and _room_id(r) != 180:
                _get_home(run)
                continue
        if _pile(run) and not _slimes_on(run):                    # the riddle's three are still on his head: no room for a slime
            _throw_all(run, pygame.K_DOWN)
        ok = _exit(run, 0x11, to=182)
        if ok and _actor_pos(r, 10)[2] != 4 and _free_slime(run, 10):
            _send(run)
        ok = ok and _exit(run, 0x11, to=183) and _steps(run, "g:895,420")
        if ok and _actor_pos(r, 11)[2] != 4 and _swim(run, (290, 400, 322, 440)):
            _hold(r, set(), 60, lambda: False)
            _free_slime(run, 11)
        ok = ok and _swim(run, (484, 196, 506, 250)) and _well(run, 0x10)
        run.say("east", t, ok, "room", _room_id(r), "slimes", len(_saved(run)), "hearts", _actor_pos(r, 0)[3])
        if ok and (_slimes_on(run) or _lying(run, 300)):
            _shove(run, (80,), 120, 3)
            _throw_down(run, (672, 385), 17, (600, 200, 760, 999))
        ok = ok and _ride177(run) and _exit(run, 0x10, to=176) and _steps(run, "g:296,165 c:14") and _room_id(r) == 178 and _exit(run, 0x12, to=185) and _bomb185(run, True) and _well(run, 0x15)
        run.say("east", t, ok, "room", _room_id(r), "slimes", len(_saved(run)), "hearts", _actor_pos(r, 0)[3], "cover", r.flag(432), _kinds(run))
        if ok:
            _riddle170(run)
        if not r.flag(435):
            _stage6_hub(run)
    _hold(r, set(), 500, lambda: False)
    run.say("necropolis east: slimes", old, "->", len(_saved(run)), "door", r.flag(435))
    run.checkpoint("necropolis_east")
    return bool(r.flag(435))


def phase_slival3(run):
    """Stage 6: through the big door of 170 -> 186 -> its snail-shell well -> 169 -> 187: Slival's third tank (550 HP against our 160), won by phase_tank_fort and the storm with escort. His chest holds
    Her Royal Wobbliness (flag 442); after that the cave in 169 lets Rocket in (before: 'You can sense something...')."""
    r = run.real
    K = pygame
    for t in range(5):
        if r.flag(442) or _room_id(r) in (187, 193):
            break
        if _room_id(r) not in (170, 186, 169) or _room_id(r) == 170 and not _floor(r)[3].get(0x13, (0, []))[1]:
            if not _stage6_hub(run) or not _steps(run, "g:640,300"):
                _get_home(run)
                continue
        if _room_id(r) == 170 and not _exit(run, 0x13, to=186):
            continue
        if _room_id(r) == 186:
            _well(run, 0x11)
        if _room_id(r) == 169:
            _exit(run, 0x12, to=187)
        if _room_id(r) not in (187, 193):
            _get_home(run)
    if _room_id(r) == 187:
        _steps(run, "g:200,116")
        _hold(r, {K.K_RIGHT}, 90, lambda: _actor_pos(r, 0)[2] == 157)
        for _ in range(9000):
            if _room_id(r) in (31, 32) and _actor_pos(r, 0)[2] in (0, 2):
                break
            r.frame({K.K_z} if r.f % 24 < 3 else set())
        run.checkpoint("slival3_battle")
        kinds = itertools.cycle((dict(worth=3), {}, dict(worth=6), dict(worth=3, empty=True)))
        _battles(run, "slival3", (1, 260, 200, 60, 100, 150, 330, 30, 90, 400), lambda: phase_tank_fort(run, **next(kinds)), storms=(True, False, True, True, True))
    if _room_id(r) != 193:
        return False
    if not r.flag(442):
        _steps(run, "g:256,118")
        _dash(r, K.K_UP, 30, 40)
        for i in range(1500):
            if i > 300 and _actor_pos(r, 0)[2] == 0:
                break
            r.frame({K.K_z} if _actor_pos(r, 0)[2] == 157 and i % 24 < 3 else set())
    run.say("Queen free", r.flag(442), "slimes", len(_saved(run)))
    ok = _exit(run, 0x10, to=169, tries=4) and _exit(run, 0x20, to=171, tries=3)
    run.checkpoint("slival3")
    return bool(ok and r.flag(442))


def _spit_threats(r):
    """What hurts in room 179: [(x, y, radius)]. A cactiball walks about harmless (state 0, about 191 frames), then jumps (state 13, 221 frames) to the place where Rocket stood at its take-off and bounces
    there with its spikes out. High in the air it hurts nobody, so the landing place counts (speed at +8/+0xc/+0x10, gravity 24 a frame). The fingers (slots 17, 18) come up where the dust ring is."""
    out = []
    u = r.emu.memory.unsigned
    for k in range(1, 60):
        t = _type(r, k)
        if t == 46:
            x, y, st = _actor_pos(r, k)[:3]
            if st == 13:
                vx, vy, vz, z = [((u.read_long(0x02143B20 + k * 0x11C + o) ^ 0x80000000) - 0x80000000) for o in (8, 12, 16, 20)]
                n = (vz + math.sqrt(max(0, vz * vz + 48 * z))) / 24.0
                if z < 45 * 256:
                    out.append((x, y, 48))
                if z > 20 * 256:
                    out.append((x + vx * n / 256, y + vy * n / 256, 50))
            elif st in (5, 7, 8, 10) and y > 30:
                out.append((x, y, 30))
        elif t == 91 and k in (17, 18):
            x, y, st = _actor_pos(r, k)[:3]
            if st in (15, 16, 17):
                out.append((x, y, 42))
    return out


def _spit_step(r, goal, frames=5):
    """Walk a few frames towards goal along the direction that stays clear of everything in _spit_threats and of the tongue."""
    K = pygame
    x, y = r.pos()
    bad = _spit_threats(r)
    best = None
    for dx, dy, keys in ((0, 0, ()), (1, 0, (K.K_RIGHT,)), (-1, 0, (K.K_LEFT,)), (0, 1, (K.K_DOWN,)), (0, -1, (K.K_UP,)), (1, 1, (K.K_RIGHT, K.K_DOWN)), (1, -1, (K.K_RIGHT, K.K_UP)),
                         (-1, 1, (K.K_LEFT, K.K_DOWN)), (-1, -1, (K.K_LEFT, K.K_UP))):
        v = 1.5 if not (dx and dy) else 1.1
        cost = 0.0
        for n in (6, 14, 26):
            px, py = min(226, max(30, x + dx * v * n)), min(160, max(62, y + dy * v * n))
            for a, b, rad in bad:
                d = math.hypot(a - px, b - py)
                if d < rad:
                    cost += (rad - d) * (3.0 if n < 20 else 1.0)
            if abs(px - 128) < 38 and py < 116:
                cost += 60
        px, py = min(226, max(30, x + dx * v * 20)), min(160, max(62, y + dy * v * 20))
        cost += math.hypot(goal[0] - px, goal[1] - py) * 0.25
        if best is None or cost < best[0]:
            best = (cost, set(keys))
    for _ in range(frames):
        r.frame(best[1])


def _seg_near(x, y, a, b, q):
    """Does the way from (x, y) to (a, b) and 20 px beyond pass the threat q?"""
    d = math.hypot(a - x, b - y) or 1.0
    n = (d + 20) / d
    return any(math.hypot(x + (a - x) * n * i / 6 - q[0], y + (b - y) * n * i / 6 - q[1]) < q[2] * 0.9 for i in range(7))


def _spit(run, limit=30000):
    """Boss 6, Lickety Spit (room 179). His 16 HP sit in slot 50. The tongue (slot 16, type 91) lies on the beach in state 2 and is drawn in as soon as a cactiball lies on it or he has Rocket; every
    cactiball (type 46) that goes in with it costs him 1 HP, so three are stacked first and thrown one after another. From 8 HP on two fingers join in. True when he is beaten."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    f0, thrown, seen = r.f, 0, None
    run.spit_go = False
    born = {}
    while r.f - f0 < limit and _room_id(r) == 179:
        t, st = r.f, _actor_pos(r, 0)[2]
        if st in (117, 30, 23, 26):
            return False
        hp = u.read_short(0x02143B20 + 50 * 0x11C + 0xB8) & 0xFFFF
        if hp == 0 and u.read_byte(0x02211044) == 15 and st in (0, 2):         # gone, the path north is open
            return True
        if (hp, _actor_pos(r, 0)[3]) != seen:
            seen = (hp, _actor_pos(r, 0)[3])
            run.say("spit: boss", hp, "hearts", seen[1], "thrown", thrown)
        if st not in (0, 2):
            r.frame({K.K_z} if st == 157 and r.f % 24 < 3 else set())
            continue
        x, y = r.pos()
        for k in range(1, 60):
            if _type(r, k) == 46 and _actor_pos(r, k)[2] in (0, 128, 130, 131):
                born.setdefault(k, r.f)
            else:
                born.pop(k, None)
        tip = _actor_pos(r, 16)[2]
        have = [k for k in _pile(run) if _type(r, k) == 46]
        bad = _spit_threats(r)
        near = min([math.hypot(a - x, b - y) for a, b, _ in bad] or [999])
        free = [k for k in range(1, 60) if _type(r, k) == 46 and k not in have and _actor_pos(r, k)[2] != 9]
        if have and tip == 2 and (len(have) >= 3 or run.spit_go or not free):
            run.spit_go = True
            if abs(x - 128) < 9 and 114 < y < 142:
                _hold(r, {K.K_UP}, 2, lambda: False)
                _hold(r, {K.K_x, K.K_UP}, 3, lambda: False)
                _hold(r, set(), 9, lambda: False)
                thrown += 1
            else:
                if near > 70 and abs(x - 128) + abs(y - 128) < 40:
                    _goto(run, 128, 128, radius=5, patience=1)
                else:
                    _spit_step(r, (128, 128), 3)
            continue
        run.spit_go = False
        if len(have) < 3:
            soft = []
            for k in range(1, 60):
                if _type(r, k) != 46 or k in have:
                    continue
                a, b, cs = _actor_pos(r, k)[:3]
                d = math.hypot(a - x, b - y)
                if cs not in (0, 131, 130, 4) or b < 58 or abs(a - 128) < 44 and b < 120 or r.f - born.get(k, r.f) > 140:
                    continue
                others = [q for q in bad if (q[0], q[1]) != (a, b)]
                if any(_seg_near(x, y, a, b, q) for q in others) or _seg_near(x, y, a, b, (128, 85, 34)):
                    continue
                soft.append((d, k))
            if soft and min(soft)[0] < 72:
                _dash_at(run, min(soft)[1], 60)
            elif soft:
                q = _actor_pos(r, min(soft)[1])
                _spit_step(r, q[:2], 4)
            else:
                dug = [_actor_pos(r, k)[:2] for k in range(1, 60) if _type(r, k) == 46 and _actor_pos(r, k)[2] == 9]
                if near > 60 and len(dug) + len(have) >= len(free) + len(have) + 1 and not free:      # all buried: they come out when he is about 45 px away
                    q = min(dug, key=lambda q: abs(q[0] - x) + abs(q[1] - y))
                    _spit_step(r, q, 5)
                else:
                    _spit_step(r, (128, 125) if near > 60 else (256 - x, 220 - y), 5)
        else:
            _spit_step(r, (128, 132), 4)
        if r.f == t:
            r.frame(set())
    return _room_id(r) != 179


def phase_spit(run):
    """Room 171 with the healing statue, then boss 6 (room 179)."""
    r = run.real
    K = pygame
    _hold(r, {K.K_UP}, 90, lambda: r.pos()[1] < 340)
    _steps(run, "g:85,300 g:85,200 g:128,165")
    run.checkpoint("spit_door")
    start = os.path.join(run.out, "spit_start.dst")
    r.save(start)
    for n, w in enumerate((0, 20, 45, 90, 130, 170)):
        if n:
            r.load(start)
        for _ in range(w):
            r.frame(())
        _hold(r, {K.K_UP}, 120, lambda: _room_id(r) != 171)
        ok = _spit(run)
        run.say("Lickety Spit, try", n + 1, "won" if ok else "lost", "hearts", _actor_pos(r, 0)[3])
        if ok:
            break
    if not ok:
        return False
    _hold(r, set(), 60, lambda: False)
    _throw_all(run) if _pile(run) else None
    _goto(run, 128, 100, patience=2)
    _hold(r, {K.K_UP}, 300, lambda: _room_id(r) != 179)
    run.checkpoint("spit")
    return _room_id(r) == 184 and r.flag(443)


def phase_spit_home(run):
    """Behind Lickety Spit: 184, Lord Roly in the chest (64,152) (he jumps onto Rocket's head), the winged portal (144,100), Don Clawleone's scene, home."""
    r = run.real
    K = pygame
    if _room_id(r) != 184:
        return False
    for _ in range(5):
        _steps(run, "g:64,185")
        _dash(r, K.K_UP, 30, 40)
        if _hold(r, set(), 60, lambda: _actor_pos(r, 0)[2] == 157) or _actor_pos(r, 0)[2] == 157:
            break
    last, calm = None, 0
    for n in range(30000):
        k = (_room_id(r), _actor_pos(r, 0)[2])
        if k != last:
            run.say("home from the necropolis:", n, k, [round(v) for v in r.pos()], len(_saved(run)))
            last = k
        calm = calm + 1 if k[1] == 0 and k[0] in (0, 6) and r.pos() != (0.0, 0.0) else 0
        if calm > 200:                                            # one free frame between two scenes is not home yet
            break
        if k == (184, 0):
            _steps(run, "g:146,170")
            _hold(r, {K.K_UP}, 150, lambda: _actor_pos(r, 0)[2] == 157)
            continue
        r.frame({K.K_z} if k[1] != 0 and r.f % 24 < 3 else set())
    run.checkpoint("spit_home")
    return _room_id(r) in (0, 6)


def phase_seeds(run):
    """Seeds of Life passed by so far (flags 18 = stage 1 ... 24), one heart each: 139 between slimes 49 and 58, 155 on top of
    Callmigh Bluff, each a day out from home. (79 has no quick way home from there: cap_forest2 takes it along.)"""
    r = run.real
    home = lambda: _room_id(r) in (0, 6) and _actor_pos(r, 0)[2] == 0 or _get_home(run)      # the square will do, too
    for _ in range(3):
        if not r.flag(21) and home():
            _trip(run, 4, "e:10 g:140,205 h:L,90 h:U,60 x:L seed e:10 h:D,70 h:R,90 g:150,215 g:150,300 home")
        if not r.flag(22) and home() and phase_summit(run) and _steps(run, "g:40,130 h:L,60") and _room_id(r) == 155:
            _seed(run)
            _steps(run, "g:300,225 g:160,200 g:75,300 g:75,360 x:D w:40")
            if _room_id(r) == 153:                                # down the long rope, the carts are at the foot
                _steps(run, "g:85,60 g:120,150 g:120,200 h:R,40 g:250,200 g:264,286 d:D w:200 h:D,30 w:260")
                if _steps(run, "g:128,2775 h:U,80 w:30") and _exit(run, 0x13, to=163):
                    _well(run, 0x12, tries=3)                     # 163's well ends beside the carts of 152
        if r.flag(21) and r.flag(22):
            break
    home()
    run.say("seeds of life:", [n - 17 for n in range(18, 25) if r.flag(n)], "hearts", _actor_pos(r, 0)[3])
    run.checkpoint("seeds")
    return _room_id(r) in (0, 6)


def phase_stage7(run):
    """In the square after chapter 6 (flag 630 'Stage 7 Appears'): to the island map and stage 7 (icon 7)."""
    r = run.real
    if not r.flag(630) or _room_id(r) == 6 and not _steps(run, "g:200,190 g:200,330 g:132,345 g:132,390 x:D w:60"):
        return False
    run.layer, run.layer_sig = 0, mapsig(r)
    phase_day4_trip_to_map(run)
    island_map_to_icon(run, "stage 7", 7)
    run.checkpoint("stage7")
    return _room_id(r) > 100


def _chat(r, n, calm=60):
    """Up to n frames: A through every dialogue, until Rocket is free for `calm` frames."""
    c = 0
    for i in range(n):
        st = _actor_pos(r, 0)[2]
        c = c + 1 if st == 0 else 0
        if c > calm:
            return True
        r.frame({pygame.K_z} if st == 157 and i % 24 < 3 else set())
    return False


def _golem_own(r):
    """Slot of the golem Rocket sits in (stage 7: type 24, class 36; Rocket state 135)."""
    p = r.pos()
    return next((k for k in range(1, 64) if _type(r, k) == 24 and abs(_actor_pos(r, k)[0] - p[0]) + abs(_actor_pos(r, k)[1] - p[1]) < 4), None)


def _golem_foes(r, me):
    u, rm = r.emu.memory.unsigned, _room_id(r)
    return [k for k in range(1, 64) if k != me and _type(r, k) == 24 and u.read_short(0x2143b20 + k * 0x11c + 0x18) == 36 and u.read_byte(0x2143b20 + k * 0x11c + 0x3e) == rm
            and _actor_pos(r, k)[2] not in (152, 10) and _actor_pos(r, k)[3] > 0]


def _golem_fight(run, limit=9000):
    """Golem against golem (he 7 HP, Rocket's 3). He winds up 96 frames (state 4) and flies along his line (5, 31 frames). Rocket's punch flies until 33 px before him, pushes him off and stuns him (1),
    after it he winds up from the start; 21 frames into that he is armoured and touching him costs a HP. Walking starts 17 frames late, a punch at once: so punch, punch AWAY from him, turn, punch again, and he hardly gets
    his turn; out of his line with a punch up or down. An empty golem (state 10) is no foe."""
    r = run.real
    K = pygame
    f, was, since = r.f, None, r.f
    while r.f - f < limit:
        st = _actor_pos(r, 0)[2]
        if st == 157:
            r.frame({K.K_z} if r.f % 24 < 3 else set())
            continue
        me = _golem_own(r)
        if st != 135 or me is None:
            return False
        foes = _golem_foes(r, me)
        if not foes:
            return True
        x, y = r.pos()
        ex, ey, es, _ = _actor_pos(r, min(foes, key=lambda k: abs(_actor_pos(r, k)[0] - x)))
        if es != was:
            was, since = es, r.f
        if _actor_pos(r, me)[2] not in (0, 6):
            r.frame(set())
            continue
        dx, dy = ex - x, ey - y
        d = abs(dx)
        to, away = (K.K_RIGHT, K.K_LEFT) if dx > 0 else (K.K_LEFT, K.K_RIGHT)
        since_ = r.f - since
        blow = None
        if d < 60 and abs(dy) < 50 and es != 5:
            blow = away
        elif es == 5 or es == 4 and since_ > 4:
            if abs(dy) < 44 and d < 230 and (es == 5 or since_ > 30):
                blow = K.K_DOWN if dy <= 0 else K.K_UP
        elif d <= 118 and abs(dy) < 14:
            blow = to
        if blow:
            _hold(r, {blow}, 1 if blow == away else 3, lambda: False)
            _hold(r, {K.K_x, blow}, 3, lambda: False)
            _hold(r, set(), 4, lambda: False)
        elif es == 5 or es == 4 and since_ > 4:
            r.frame(set())
        elif d > 118:
            _hold(r, {to}, 3, lambda: False)
        elif abs(dy) >= 14:
            _hold(r, {K.K_DOWN if dy > 0 else K.K_UP}, 3, lambda: False)
        else:
            r.frame(set())
    return False


def _golem_walk(run, points, limit=900, rad=6):
    """Rocket in the golem, free floor: hold the direction to each point; False when the golem is gone or he does not get there."""
    r = run.real
    K = pygame
    for x, y in points:
        f, rm, still = r.f, _room_id(r), 0
        while _room_id(r) == rm:
            p = r.pos()
            dx, dy = x - p[0], y - p[1]
            if abs(dx) < rad and abs(dy) < rad:
                break
            if _actor_pos(r, 0)[2] == 0 or r.f - f > limit:
                return False
            keys = set()
            if abs(dx) >= rad - 2:
                keys.add(K.K_RIGHT if dx > 0 else K.K_LEFT)
            if abs(dy) >= rad - 2:
                keys.add(K.K_DOWN if dy > 0 else K.K_UP)
            if _actor_pos(r, 0)[2] == 157:
                keys = {K.K_z} if r.f % 24 < 3 else set()
            for _ in range(4):
                r.frame(keys)
    return True


def _golem_punch(run, legs, limit=4000):
    """Rocket in the golem through crates: each leg (key, axis, value) is punched along until the coordinate is passed. Golems that come near are fought. False when the golem is lost."""
    r = run.real
    K = pygame
    for key, axis, value in legs:
        f, rm = r.f, _room_id(r)
        sign = 1 if key in (K.K_RIGHT, K.K_DOWN) else -1
        while r.f - f < limit and _room_id(r) == rm and (value - r.pos()[axis]) * sign > 0:
            st = _actor_pos(r, 0)[2]
            if st == 157:
                r.frame({K.K_z} if r.f % 24 < 3 else set())
                continue
            me = _golem_own(r)
            if st != 135 or me is None:
                return False
            if _actor_pos(r, me)[2] != 0:
                r.frame(set())
                continue
            p = r.pos()
            if any(abs(_actor_pos(r, k)[0] - p[0]) < 130 and abs(_actor_pos(r, k)[1] - p[1]) < 100 for k in _golem_foes(r, me)):
                if not _golem_fight(run, 3000):
                    return False
                continue
            for _ in range(4):
                r.frame({key})
            for _ in range(3):
                r.frame({K.K_x, key})
            for _ in range(14):
                r.frame(set())
        run.say("golem leg", axis, value, "->", [round(v) for v in r.pos()], "room", _room_id(r), "own HP", [_actor_pos(r, k)[3] for k in (_golem_own(r),) if k])
        if _room_id(r) != rm:
            break
    return True


def _smash(run, y, xs):
    """Machines on both sides of an aisle: a dash up and one down in front of each."""
    r = run.real
    before = sum(r.flag(f) for f in (461, 462, 463))
    for x in xs:
        for key in (pygame.K_UP, pygame.K_DOWN):
            if sum(r.flag(f) for f in (461, 462, 463)) > before:      # the shutter fell with the last machine
                return
            _steps(run, "g:%d,%d" % (x, y))
            _dash(r, key, 30, 40)
            _chat(r, 400)


def _to_rocket(run, x, y):
    """What Rocket carries goes into the rocket cart (stage 7) left of (x, y): it flies the slimes home."""
    r = run.real
    K = pygame
    _steps(run, "g:%d,%d" % (x, y))
    while _pile(run) and _actor_pos(r, 0)[2] == 0:
        _hold(r, {K.K_LEFT}, 3, lambda: False)
        _hold(r, {K.K_x, K.K_LEFT}, 3, lambda: False)
        _hold(r, set(), 40, lambda: False)
    _chat(r, 3000, calm=300)


def phase_clawtress(run):
    """Stage 7, Flying Clawtress: up the anchor rope (194 -> 195), Roboglop in the chest (he shows the rocket cart that flies slimes home), the Curator in 196, the machines of 196 and 197 (their
    shutters break with the last machine)."""
    r = run.real
    K = pygame
    if _room_id(r) == 194:
        _steps(run, "g:640,985")
        _hold(r, {K.K_UP}, 120, lambda: False)
        _steps(run, "c:40")
        _hold(r, set(), 60, lambda: False)
        _steps(run, "c:12 h:U,60")
        _hold(r, set(), 60, lambda: False)
        _chat(r, 3000)
    if _room_id(r) != 195:
        return False
    if not r.flag(475):
        _steps(run, "g:304,425")
        _dash(r, K.K_UP, 30, 40)
        _chat(r, 4000, calm=200)
        k = next((a[0] for a in _actors(r) if a[0] and _type(r, a[0]) == 251), None)
        if k:
            _dash_at(run, k, 60)
        _to_rocket(run, 200, 388)
        _chat(r, 5000, calm=500)
        run.say("Roboglop home", r.flag(475), len(_saved(run)))
    _steps(run, "g:300,190")
    _hold(r, {K.K_UP}, 120, lambda: _room_id(r) != 195)
    _chat(r, 1500, calm=120)
    if not _exit(run, 0x10, tries=4):
        return False
    if not r.flag(461):
        _steps(run, "g:128,195")
        _dash(r, K.K_UP, 30, 40)
        _chat(r, 3000, calm=150)
        if _pile(run):
            _hold(r, {K.K_DOWN}, 3, lambda: False)
            _hold(r, {K.K_x, K.K_DOWN}, 3, lambda: False)
            _hold(r, set(), 60, lambda: False)
        _smash(run, 160, (290, 390))
        _chat(r, 600, calm=200)
        k = next((a[0] for a in _actors(r) if a[0] and _type(r, a[0]) == 182), None)
        if k:
            _dash_at(run, k, 60)
            _hold(r, set(), 40, lambda: False)
            if _exit(run, 0x10, tries=4):
                _to_rocket(run, 200, 388)
                _exit(run, 0x10, tries=4)
        run.say("shutter 196", r.flag(461), "home", len(_saved(run)))
    if not _exit(run, 0x11, tries=4):
        return False
    for _ in range(3):
        if not r.flag(462):
            _smash(run, 390, (416, 480, 544, 608, 670))
            _chat(r, 600, calm=200)
    run.say("shutter 197", r.flag(462), "home", len(_saved(run)))
    run.checkpoint("clawtress")
    return bool(r.flag(462))


def phase_golem(run):
    """197: a hover onto the empty golem (248,128) puts Rocket into it (A = out, B = punch); 198 against another one, through its crates north, through the crates of the warehouse 199 to its west door."""
    r = run.real
    K = pygame
    start = os.path.join(run.out, "golem_start.dst")
    r.save(start)
    for n in range(6):
        if n:
            r.load(start)
            for _ in range(37 * n):
                r.frame(set())
        for _ in range(6):
            _steps(run, "g:180,260 g:180,150 g:248,163")
            _hold(r, {K.K_UP}, 12, lambda: r.pos()[1] < 164)
            _steps(run, "v:U")
            _hold(r, set(), 40, lambda: False)
            if _actor_pos(r, 0)[2] in (135, 156, 157):
                break
        for i in range(900):
            r.frame({K.K_z} if _actor_pos(r, 0)[2] == 157 and i % 24 < 3 else set())
        ok = _golem_walk(run, ((185, 130), (185, 390), (780, 395)))
        _hold(r, {K.K_RIGHT}, 200, lambda: _room_id(r) == 198)
        _hold(r, set(), 40, lambda: False)
        ok = ok and _room_id(r) == 198 and _golem_walk(run, ((500, 400),)) and (_golem_walk(run, ((530, 400),), limit=120) or True)
        for i in range(1500):
            if i > 300 and _actor_pos(r, 0)[2] == 135:
                break
            r.frame({K.K_z} if _actor_pos(r, 0)[2] == 157 and i % 24 < 3 else set())
        ok = ok and _golem_fight(run)
        run.say("golem fight", ok, r.pos())
        ok = ok and _golem_walk(run, ((780, 400), (925, 360)), limit=1200) and _golem_punch(run, ((K.K_RIGHT, 0, 1100), (K.K_UP, 1, 20)))
        _hold(r, {K.K_UP}, 100, lambda: _room_id(r) != 198)
        if ok and _room_id(r) == 199:
            _hold(r, set(), 60, lambda: False)
            _golem_punch(run, ((K.K_UP, 1, 420), (K.K_LEFT, 0, 1110), (K.K_UP, 1, 150), (K.K_LEFT, 0, 130)))
            for i in range(300):
                if _actor_pos(r, 0)[2] == 0:
                    break
                r.frame(set())
            if _actor_pos(r, 0)[2] == 135:
                r.frame({K.K_z})
                _hold(r, set(), 60, lambda: False)
            if _steps(run, "g:60,360") and _exit(run, 0x11, tries=3) and _room_id(r) == 200:
                break
        run.say("golem, try", n + 1, "ended in room", _room_id(r), r.pos(), _actor_pos(r, 0))
    run.checkpoint("golem")
    return _room_id(r) == 200


def phase_machines(run):
    """200: Clawrence in the chest (728,576) to the rocket cart, twenty machines in two aisles, the shutter in the west, 215."""
    r = run.real
    K = pygame
    _steps(run, "g:728,525")
    _dash(r, K.K_DOWN, 30, 40)
    _chat(r, 3000, calm=100)
    _steps(run, "g:760,300 g:300,315 g:240,480 g:225,560")
    _to_rocket(run, 272, 578)
    for _ in range(3):
        if r.flag(463):
            break
        _smash(run, 518, (360, 424, 488, 552, 616))
        if not r.flag(463):
            _steps(run, "g:240,420 g:240,120")
            _smash(run, 125, (360, 424, 488, 552, 616))
        _chat(r, 600, calm=200)
        if not r.flag(463):
            _steps(run, "g:240,120 g:240,420")
    _throw_all(run, K.K_DOWN) if _pile(run) else None
    run.say("shutter 200", r.flag(463), "home", len(_saved(run)))
    if not r.flag(24) and not _seed(run):
        _steps(run, "g:240,480 g:300,315 g:760,300") and _seed(run)
    _steps(run, "g:240,300 g:70,300")
    ok = _exit(run, 0x11, tries=4)
    _chat(r, 900, calm=100)
    run.checkpoint("machines")
    return bool(ok and _room_id(r) == 215)


CREW_POSTS = 0x0213B183                          # who mans the tank, three bytes: line number in Cid's list (0 Hooly, 1 Swotsy, 3 Blubba, 9 Flancisco)


def _crew(run, post, page, line, news=0):
    """Cid's 'Crew' (from stage 5 on): friend `line` of page `page` takes post `post` (0-2). `news` = lines of news he tells before the menu comes the first time."""
    r = run.real
    K = pygame
    if not _goto(run, 152, 168, patience=2):
        return False
    for _ in range(25):
        r.frame({K.K_UP})
    _press(r, (K.K_x,) + (K.K_z,) * news, gap=170)
    _press(r, (K.K_DOWN, K.K_z), gap=170)
    _press(r, (K.K_DOWN,) * post + (K.K_z,), gap=120)
    _press(r, (K.K_RIGHT,) * page + (K.K_DOWN,) * line + (K.K_z,), gap=90)
    _press(r, (K.K_x, K.K_z), gap=250)                            # 'Is zis okay?' yes
    calm = 0
    for _ in range(4000):
        st = _actor_pos(r, 0)[2]
        calm = calm + 1 if st in (0, 2) and r.pos()[0] > 0 else 0
        if calm > 60:
            break
        r.frame({K.K_x} if r.f % 80 < 3 and st in (29, 157) else set())      # B = 'Quit'
    return calm > 60 and r.emu.memory.unsigned.read_byte(CREW_POSTS + post) == 8 * page + line


def phase_tank_up2(run):
    """Workshop before the Flying Clawtress: 'Evolution Jump' (80 G and one of the two orbs in store, +80), 'Raging' (60 G, +60), 'Zingy' (200 G, +40): 160 -> 340.
    'Muscly' costs 400 G for +40. Gooshido, who steals the enemy's ammo (Arm Arnie's does 50-100 damage a piece), takes Hooly's
    place in the crew; Cid loads what is in store."""
    r = run.real
    u = r.emu.memory.unsigned
    if not _into_workshop(run):
        return False
    for line, page, price in ((2, 3, 80), (3, 2, 60), (1, 1, 200), (0, 1, 400)):
        if r.gold() >= price:
            _buy_hp(run, line, page)
    ok = _crew(run, 0, 0, 7, news=8)
    _cid_refill(run)
    run.say("ammo", " ".join("%02x" % u.read_byte(AMMO_LIST + k) for k in range(30)))
    run.say("tank", u.read_short(TANK_HP + 2), "HP, crew", ok, "gold", r.gold())
    _goto(run, 90, 215)
    _goto(run, 60, 258)
    _hold(r, {pygame.K_LEFT}, 60, lambda: mapsig(r) == (120, 76))
    for _ in range(60):
        r.frame(set())
    run.checkpoint("tank_up2")
    return mapsig(r) == (120, 76) and ok


def _harvest(run, kinds, rounds=8, skip=()):
    """Things of the types `kinds` lying about in this room onto the head, up to three, and into a smiley cart. Only things count as swag (chests, bombs);
    enemies sent home, cactiballs too, are gone for nothing. Returns how many rode off."""
    r = run.real
    u, here = r.emu.memory.unsigned, _room_id(r)
    byte = lambda k: u.read_byte(0x2143b20 + k * 0x11c + 0x3e)
    carts = [a[0] for a in _actors(r) if a[0] and a[3] == 32 and byte(a[0]) == here and _type(r, a[0]) == 35]
    best, sent, bad = _rail_places(run, carts), 0, {}
    if not best:
        return 0
    for n in range(rounds):
        if _actor_pos(r, 0)[2] in (117, 30, 23, 26) or _actor_pos(r, 0)[3] < 5 or _room_id(r) != here:
            break
        _off_cart(run)
        there = [k for k in range(8, 52) if _type(r, k) in kinds and k not in skip and byte(k) == here and _actor_pos(r, k)[2] < 128 and bad.get(k, 0) < 4]
        while there and len(_pile(run)) < 3:
            me = r.pos()
            k = min(there, key=lambda k: abs(_actor_pos(r, k)[0] - me[0]) + abs(_actor_pos(r, k)[1] - me[1]))
            had = len(_pile(run))
            _dash_at(run, k, 70)
            _off_cart(run)
            if len(_pile(run)) <= had:
                bad[k] = bad.get(k, 0) + 1
            there = [k for k in there if _type(r, k) in kinds and byte(k) == here and _actor_pos(r, k)[2] < 128 and bad.get(k, 0) < 4]
        if not _pile(run):
            break
        for t in range(8):
            if not _pile(run) or _room_id(r) != here:
                break
            _, q, key = best[min(len(best) - 1, (t // 3) * 12)]
            _goto(run, q[0] * 8 + 4, q[1] * 8 + 4, patience=2)
            _off_cart(run)
            sent += bool(_into_cart(run, key, carts))
    run.say("harvest in room", here, "sent", sent, "hearts", _actor_pos(r, 0)[3])
    return sent


def _killers_near(run, reach=170, limit=6000):
    """In a big room: every killing machine within `reach` of Rocket is beaten before he goes on."""
    r = run.real
    K = pygame
    f, room = r.f, _room_id(r)
    while r.f - f < limit and _room_id(r) == room:
        st = _actor_pos(r, 0)[2]
        if st in (117, 30, 23, 26):
            return False
        if st not in (0, 2):
            r.frame({K.K_z} if st == 157 and r.f % 24 < 3 else set())
            continue
        x, y = r.pos()
        near = [k for k in range(1, 64) if _type(r, k) == 69 and _actor_pos(r, k)[3] > 0 and abs(_actor_pos(r, k)[0] - x) < reach and abs(_actor_pos(r, k)[1] - y) < 110]
        if not near and not any(_type(r, k) == 69 for k in _pile(run)):
            return True
        _killer_step(run, room)
    return False


def _killer_step(run, room, only=None):
    """One step against the killing machines (type 69) in this room: dash at the nearest while it walks (state 0) or has just begun to wind up (2), out of the reach of every blow that is coming (3)."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    t = r.f
    foes = [k for k in range(1, 64) if _type(r, k) == 69 and u.read_byte(0x2143b20 + k * 0x11c + 0x3e) == room and _actor_pos(r, k)[3] > 0]
    x, y = r.pos()
    if _pile(run):
        floor = _floor(r)[2]                                      # thrown at a near wall it comes back onto his head for ever: along the longest free side
        free = {key: next((q for q in range(0, 240, 8) if (int(x + a * q) // 8, int(y + b * q) // 8) not in floor), 240)
                for key, a, b in ((K.K_LEFT, -1, 0), (K.K_RIGHT, 1, 0), (K.K_UP, 0, -1), (K.K_DOWN, 0, 1))}
        key = max(free, key=free.get)
        _hold(r, {key}, 4, lambda: False)
        _hold(r, {K.K_x, key}, 3, lambda: False)
        _hold(r, set(), 40, lambda: _room_id(r) != room)
        return
    was = run.__dict__.setdefault("killer", {})
    danger = []
    for k in foes:
        ax, ay, es, _ = _actor_pos(r, k)
        st, f0, last = was.get(k, (None, 0, 0))
        if st != es:
            f0 = r.f
        was[k] = (es, f0, r.f)
        age = r.f - f0
        if (es == 2 and age > 28 or es == 3 and age < 20) and math.hypot(ax - x, ay - y) < 96:
            danger.append((ax, ay))
    if danger:                                                    # the blow is coming: away from it
        floor = _floor(r)[2]
        ways = [(a, b) for a in (-1, 0, 1) for b in (-1, 0, 1) if (a or b) and all((int(x + a * q) // 8, int(y + b * q) // 8) in floor for q in (10, 20, 30))]
        if ways:
            a, b = max(ways, key=lambda w: min(math.hypot(x + w[0] * 40 - q[0], y + w[1] * 40 - q[1]) for q in danger))
            _hold(r, ({K.K_LEFT} if a < 0 else {K.K_RIGHT} if a else set()) | ({K.K_UP} if b < 0 else {K.K_DOWN} if b else set()), 6, lambda: _room_id(r) != room)
    elif foes:
        k = only if only in foes else min(foes, key=lambda k: abs(_actor_pos(r, k)[0] - x) + abs(_actor_pos(r, k)[1] - y))
        if _actor_pos(r, k)[2] in (0, 2, 3, 128):
            _strike(run, k, room, home=True, reach=80)
    if r.f == t:
        r.frame(())


def _killers(run, limit=16000):
    """202: the Platypunk's killing machines (type 69, 6 HP) behind closed shutters. One walks 60 frames (state 0), winds up 71 (2) and strikes with the sword (3, 69 frames; reach ~60 px). Dash at it while
    it walks or has just begun to wind up, then out of its reach."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    f, room, calm, seen = r.f, _room_id(r), 0, False
    while r.f - f < limit and _room_id(r) == room:
        st, t = _actor_pos(r, 0)[2], r.f
        if st in (117, 30, 23, 26):
            return False
        if st == 157:
            r.frame({K.K_z} if r.f % 24 < 3 else set())
            calm = 0
            continue
        foes = [k for k in range(1, 64) if _type(r, k) == 69 and u.read_byte(0x2143b20 + k * 0x11c + 0x3e) == room and _actor_pos(r, k)[3] > 0]
        if not foes:
            calm += 1
            if calm > 400:
                return seen
            r.frame(())
            continue
        calm, seen = 0, True
        if st not in (0, 2):
            r.frame(())
            continue
        _killer_step(run, room)
        if r.f == t:
            r.frame(())
    return _room_id(r) != room


def phase_arnie(run):
    """215: Arm Arnie's Argonaut (600 HP; his rounds do 50-100 damage). Won only with own HP left: at 0 his three gargoyles, which nobody can kill, need ~1,100 frames to our engine and the way to his takes
    2,000. So Rocket goes over at once and keeps his gun deck busy: a single salvo (310 of our 340 HP) gets through, afterwards Gooshido steals the big rounds and the own crew shoots him down. It is
    Rocket's hearts that run out: about one try in six is won."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    if _room_id(r) != 215:
        return False
    _steps(run, "g:200,116")
    _hold(r, {K.K_RIGHT}, 120, lambda: _actor_pos(r, 0)[2] == 157)
    for _ in range(9000):
        if _room_id(r) in (31, 32) and _actor_pos(r, 0)[2] in (0, 2):
            break
        r.frame({K.K_z} if r.f % 24 < 3 else set())
    run.checkpoint("arnie_battle")
    start = os.path.join(run.out, "battle_start.dst")
    r.save(start)
    ok = False
    for n, w in enumerate((250, 300, 370, 400, 500, 530, 560, 600, 30, 60, 350, 280, 220, 180, 120, 80, 640, 680, 720, 760)):
        r.load(start)
        r.frame(())
        for _ in range(w):
            r.frame(())
        ok = phase_tank_harass(run, hearts=1, limit=40000)
        run.say("Arnie, try", n + 1, "tank", u.read_short(FOE_HP), "own", u.read_short(TANK_HP))
        ok = ok and phase_storm(run, escort=True)
        run.say("Arnie, try", n + 1, "won" if ok else "lost", "room", _room_id(r))
        if ok:
            break
    run.checkpoint("arnie")
    return bool(ok)


def phase_killers(run):
    """215 -> 201 (over the horseshoe) -> 202, the Platypunk's killing machine -> 214, the next Plob Enforcer's ring."""
    r = run.real
    K = pygame
    start = os.path.join(run.out, "killers_start.dst")
    r.save(start)
    for n in range(4):
        r.load(start)
        for _ in range(1 + 37 * n):
            r.frame(())
        if _exit(run, 0x10, 201, tries=4) and _exit(run, 0x10, 202, tries=4):
            _hold(r, {K.K_LEFT}, 400, lambda: _actor_pos(r, 0)[2] == 157)      # the Platypunk's scene starts on the way in
            ok = _killers(run)
            run.say("killing machine", ok, "hearts", _actor_pos(r, 0)[3])
            if ok and _exit(run, 0x11, 214, tries=4):
                run.checkpoint("killers")
                return True
        run.say("killers, try", n + 1, "ended in room", _room_id(r), _actor_pos(r, 0)[2:])
    return False


def _enforcer_battle(run, name, ring, stand, waits, battle, key=pygame.K_RIGHT, storms=(True,)):
    """A Plob Enforcer in his ring: up to him, through the talk (Warrior Flute: yes), then battle and storm from one start point with different waits until both are won."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    if _room_id(r) != ring:
        return False
    _steps(run, stand)
    _hold(r, {key}, 200, lambda: _actor_pos(r, 0)[2] == 157)
    for _ in range(12000):
        if _room_id(r) in (31, 32) and _actor_pos(r, 0)[2] in (0, 2):
            break
        r.frame({K.K_z} if r.f % 24 < 3 else set())
    for _ in range(10):
        r.frame(())
    run.checkpoint(name + "_battle")
    start = os.path.join(run.out, name + "_start.dst")
    r.save(start)
    ok = False
    for n, w in enumerate(waits):
        r.load(start)
        for _ in range(1 + w):
            r.frame(())
        ok = battle(run)
        run.say(name, "try", n + 1, "tank", u.read_short(FOE_HP), "own", u.read_short(TANK_HP), "hearts", _actor_pos(r, 0)[3])
        if ok:
            r.save(os.path.join(run.out, name + "_open.dst"))      # his tank is at 0: the storm can be looked at from here
        won = False
        for k, escort in enumerate(storms if ok else ()):
            if k:
                r.load(os.path.join(run.out, name + "_open.dst"))
                for _ in range(1 + 19 * (k // 2)):                 # another moment for another run
                    r.frame(())
            won = bool(phase_storm(run, escort=escort)) or PRIZES.get(ring) in _saved(run)      # 160 is a ring and a deck of the last tank, too: the prize tells
            if won:
                break
        ok = won
        run.say(name, "try", n + 1, "won" if ok else "lost", "room", _room_id(r))
        if ok:
            break
    run.checkpoint(name)
    return ok


def phase_rusty(run):
    """214: Rusty's Swordz (620 HP), three killing machines. They can be beaten, so Rocket stays at home, loads and guards the engine; in the storm they run after him and leave ours alone."""
    return _enforcer_battle(run, "rusty", 214, "g:195,116", (250, 60, 200, 1, 30, 100, 150, 330, 400, 90, 120, 180, 220, 280, 370), lambda run: phase_tank_battle(run, guard=True, gap=12, bombs=80, worth=3))


def phase_kitty(run):
    """216: Hollow Kitty's tank (650 HP), one killing machine and two casters. Same way as Rusty; nobody goes for our engine at first, so the storm starts at once."""
    return _enforcer_battle(run, "kitty", 216, "g:310,116", (200, 1, 60, 30, 100, 150, 250, 330, 400, 90, 120, 180, 220, 280, 370), lambda run: phase_tank_battle(run, guard=True, gap=12, bombs=80, worth=3), key=pygame.K_LEFT)


def _ambush_door(run):
    """205 -> 213 -> 217. The big door is an island in the floor map (its frame counts as wall), so no _exit: hold Up in front of it."""
    r = run.real
    if not _steps(run, "g:206,560 g:206,200 g:206,110"):
        return False
    _hold(r, {pygame.K_UP}, 400, lambda: _room_id(r) == 213)
    if _room_id(r) != 213:
        return False
    _chat(r, 4000, calm=60)
    if not _exit(run, 0x12, 217, tries=4):
        return False
    run.checkpoint("ambush")
    return True


def phase_ambush(run):
    """216 -> 205: ten killing machines before the door with the three spikes (one for each Plob Enforcer) -> 213, Slival's words -> 217, his ring."""
    r = run.real
    K = pygame
    if not _exit(run, 0x10, 205, tries=4):
        return False
    start = os.path.join(run.out, "ambush_start.dst")
    r.save(start)
    for n, w in enumerate((25, 90, 0, 50, 130, 60, 10, 170, 200, 40, 75, 110)):
        r.load(start)
        for _ in range(1 + w):
            r.frame(())
        _steps(run, "g:206,560 g:206,240")
        _hold(r, {K.K_UP}, 200, lambda: any(_type(r, k) == 69 for k in range(1, 64)))
        ok = _killers(run, 12000) and bool(r.flag(459))           # out through the well (room 195) is no win
        run.say("ambush, try", n + 1, "won" if ok else "lost", "hearts", _actor_pos(r, 0)[3])
        if ok and _ambush_door(run):
            return True
    return False


def phase_slival4(run):
    """217: Slival's last battle (750 HP). Over to his gun deck at once, his crew never gets to shoot much; then the storm. His words -> 213 (his slime key opens the big door)."""
    return _enforcer_battle(run, "slival4", 217, "g:200,116", (1, 250, 60, 30, 150, 200, 100, 300, 350, 400), lambda run: phase_tank_harass(run, hearts=2, limit=40000))


class _Flames:
    """The projectiles in flight with their speed, from one look to the next."""

    def __init__(self, r):
        self.r, self.prev, self.still = r, {}, {}

    def look(self):
        r = self.r
        b, out = bytes(r.emu.memory.unsigned[PROJECTILES:PROJECTILES + 80 * 0x74]), []
        for k in range(80):
            x, y = (v / 256.0 for v in struct.unpack_from("<ii", b, k * 0x74))
            if not b[k * 0x74 + 0x54] or not (5 < x < 250 and 100 < y < 375):
                self.prev.pop(k, None)
                continue
            o, self.prev[k] = self.prev.get(k), (x, y, r.f)
            if o is None or r.f - o[2] > 6:
                continue
            n = max(1, r.f - o[2])
            dx, dy = (x - o[0]) / n, (y - o[1]) / n
            if abs(dx) + abs(dy) > 14:              # the slot was given to another one
                continue
            self.still[k] = self.still.get(k, 0) + 1 if (dx, dy) == (0, 0) else 0
            if self.still[k] <= 300:
                out.append((x, y, dx, dy))
        return out


def _don_throne(run, limit=12000):
    """Don Clawleone on his throne (slot 8, type 78, 20 HP): full dashes along y 163 from the left and the right: they sweep his gunmen away and cost him 1 HP each. True once he is a dragon (10 HP, state 9)."""
    r = run.real
    K = pygame
    f = r.f
    while r.f - f < limit and _room_id(r) == 219:
        st, t = _actor_pos(r, 0)[2], r.f
        if st in (117, 30, 23, 26):
            return False
        if _actor_pos(r, 8)[2] == 9 and st == 0:
            return True
        if st not in (0, 1, 2, 4, 5):
            r.frame({K.K_z} if st == 157 and r.f % 24 < 3 else set())
            continue
        if _pile(run):
            _hold(r, {K.K_x}, 3, lambda: False)
            _hold(r, set(), 12, lambda: False)
            continue
        x, y = r.pos()
        left = x < 128
        if abs(x - (43 if left else 213)) > 14 or abs(y - 163) > 5:
            _goto(run, 43 if left else 213, 163, radius=5)
        else:
            key = K.K_RIGHT if left else K.K_LEFT
            for i in range(24 + 34):
                r.frame({K.K_z, key} if i < 24 else {key})
        if r.f == t:
            r.frame(())
    return False


def _don_dragon(run, dist=56, off=14, limit=60000):
    """The dragon (head slot 40, type 79, body 41-46; his 10 HP are those of slot 8). The body runs along the walls, the head stops at one of four places and breathes fire (states 5/6, from 6 HP on 8/9, from 3 HP on 2/3, a sweep).
    Rocket waits in a corner between the jets, walks around every flame (look-ahead of 32 frames, nine directions), and dashes at the head from the side, a little behind it: 1 HP each, once a stop."""
    r = run.real
    K = pygame
    fl = _Flames(r)
    f0, hit = r.f, None
    DIRS = {(0, 0): set(), (1, 0): {K.K_RIGHT}, (-1, 0): {K.K_LEFT}, (0, 1): {K.K_DOWN}, (0, -1): {K.K_UP}, (1, 1): {K.K_RIGHT, K.K_DOWN}, (1, -1): {K.K_RIGHT, K.K_UP},
            (-1, 1): {K.K_LEFT, K.K_DOWN}, (-1, -1): {K.K_LEFT, K.K_UP}}
    body = lambda: [_actor_pos(r, k)[:2] for k in range(40, 47)]

    def jet():
        """Where the head stops (it comes ~34 px out of the wall) and which way the fire goes: four places."""
        hx, hy = body()[0]
        at = min(((61, 262, 1, 0), (184, 262, -1, 0), (128, 322, 0, -1), (128, 198, 0, 1)), key=lambda q: abs(q[0] - hx) + abs(q[1] - hy))
        return (at[0], hy) + at[2:] if at[2] else (hx, at[1]) + at[2:]

    def beam(x, y, j):
        along, side = (x - j[0]) * j[2] + (y - j[1]) * j[3], abs((x - j[0]) * j[3]) + abs((y - j[1]) * j[2])
        return max(0, 44 - side) * .6 if along > -4 else 0

    def risk(x, y, t, flames, parts):
        c = 0
        for a, b, dx, dy in flames:
            d = max(abs(a + dx * t - x), abs(b + dy * t - y))
            c += max(0, 22 - d) * (1.0 if t < 20 else .5)
        return c + sum(max(0, 30 - max(abs(a - x), abs(b - y))) * .7 for a, b in parts)

    def move(goal):
        flames, parts, (x, y), best = fl.look(), body(), r.pos(), None
        j = jet() if _actor_pos(r, 40)[2] in (2, 5, 6, 9) else None
        for (a, b), keys in DIRS.items():
            n, c = (a * a + b * b) ** .5 or 1, 0
            for t in range(4, 33, 4):
                px, py = min(236, max(20, x + a / n * 1.6 * t)), min(350, max(162, y + b / n * 1.6 * t))
                c += risk(px, py, t, flames, parts) + (beam(px, py, j) if j else 0)
            c += (abs(px - goal[0]) + abs(py - goal[1])) * .25
            if best is None or c < best[0]:
                best = (c, keys)
        for _ in range(4):
            r.frame(best[1])

    def plan():
        hx, hy, fx, fy = jet()
        x, y = r.pos()
        out = []
        for key, (ax, ay) in ((K.K_RIGHT, (1, 0)), (K.K_LEFT, (-1, 0)), (K.K_DOWN, (0, 1)), (K.K_UP, (0, -1))):
            if (ax, ay) in ((fx, fy), (-fx, -fy)):
                continue
            px, py = hx - ax * dist - fx * off, hy - ay * dist - fy * off
            if not (24 < px < 232 and 160 < py < 350) or any(abs(px + ax * t - a) < 20 and abs(py + ay * t - b) < 20 for a, b in body()[1:] for t in range(0, dist - 24, 8)):
                continue
            cross = 80 if fy and (x - hx) * (px - hx) < 0 or fx and (y - hy) * (py - hy) < 0 else 0
            out.append((abs(px - x) + abs(py - y) + cross, key, px, py))
        return min(out) if out else None

    while r.f - f0 < limit and _room_id(r) == 219:
        st, hs, hp = _actor_pos(r, 0)[2], _actor_pos(r, 40)[2], _actor_pos(r, 8)[3]
        if st in (117, 30, 23, 26):
            return False
        if hp <= 0 and _actor_pos(r, 0)[3] > 0:
            return True
        if _actor_pos(r, 0)[3] <= 0:
            return False
        if st not in (0, 1, 2, 4, 5):
            r.frame({K.K_z} if st == 157 and r.f % 24 < 3 else set())
            fl.look()
            continue
        if _pile(run):
            _hold(r, {K.K_x}, 3, lambda: False)
            _hold(r, set(), 12, lambda: False)
            continue
        if hs not in (2, 3, 5, 6, 9):
            hit = None
        p = plan() if hs in (2, 3, 5, 6, 9) and hit is None else None
        x, y = r.pos()
        if not p:
            if hs in (2, 3):                        # the last 3 HP: the jet sweeps from one side to the other: behind the head, close to the wall
                hx, hy, fx, fy = jet()
                spots = [(hx - fx * 24 + fy * q, hy - fy * 24 + fx * q) for q in (-62, 62)]
                move(min(spots, key=lambda v: abs(v[0] - x) + abs(v[1] - y) + 200 * any(abs(v[0] - a) < 26 and abs(v[1] - b) < 26 for a, b in body()[1:])))
                continue
            move(min(((76, 212), (180, 212), (76, 308), (180, 308)), key=lambda v: abs(v[0] - x) + abs(v[1] - y)))
            continue
        _, key, px, py = p
        if abs(x - px) > 10 or abs(y - py) > 10:
            move((px, py))
            continue
        flames = fl.look()
        if sum(risk(x, y, t, flames, []) for t in range(0, 25, 4)) > 30:
            move((px, py))
            continue
        for i in range(24 + 30):
            r.frame({K.K_z, key} if i < 24 else {key})
        if _actor_pos(r, 8)[3] < hp:
            hit = hp
            run.say("dragon", hp - 1, "frame", r.f - f0, "hearts", _actor_pos(r, 0)[3])
    return _room_id(r) != 219


def phase_don(run):
    """213 -> big door -> 218 -> 219 (32x64): Don Clawleone, first on his throne, then as a dragon."""
    r = run.real
    K = pygame
    if _room_id(r) == 217 and not _exit(run, 0x10, 213, tries=4):
        return False
    _chat(r, 2500, calm=60)
    for exit_, room in ((0x14, 218), (0x11, 219)):
        if _room_id(r) != 219 and _room_id(r) != room and not _exit(run, exit_, room, tries=4):
            return False
        _chat(r, 4000, calm=60)
    run.checkpoint("don_start")
    start = os.path.join(run.out, "don_begin.dst")
    r.save(start)
    for n, w in enumerate((0, 40, 90, 15, 130, 60, 200, 110)):
        r.load(start)
        for _ in range(1 + w):
            r.frame(())
        ok = _don_throne(run)
        run.say("Don, try", n + 1, "throne", ok, "hearts", _actor_pos(r, 0)[3])
        ok = ok and _don_dragon(run)
        run.say("Don, try", n + 1, "won" if ok else "lost", "hearts", _actor_pos(r, 0)[3])
        if ok:
            _chat(r, 12000, calm=200)
            run.checkpoint("don")
            return True
    return False


def _ring_reflex(r, slot=1):
    """Flucifer's ring of fire (his state 6; projectile 0x74): it starts 10 frames into the state and runs outwards with 4 px a frame; a plain hop (A for 3 frames) takes Rocket over it. The reflex sits in
    r.frame, so it works in the middle of every walk and dash. Returns the old r.frame."""
    old, u, K = r.frame, r.emu.memory.unsigned, pygame
    s = {"t": None, "hop": 99}

    def frame(keys=()):
        him, me = _actor_pos(r, slot), _actor_pos(r, 0)
        if him[2] != 6 or _type(r, slot) != 99 or u.read_byte(0x2143b20 + slot * 0x11c + 0x3e) != _room_id(r):
            s["t"] = None
        else:
            s["t"] = 0 if s["t"] is None else s["t"] + 1
            if s["t"] == max(0, int(math.hypot(him[0] - me[0], him[1] - me[1]) / 4) - 10) and me[2] in (0, 1, 2):
                s["hop"] = -2
        if s["hop"] < 20:
            s["hop"] += 1
            keys = {K.K_z} if 0 <= s["hop"] < 3 else set() if s["hop"] < 0 else set(keys) - {K.K_z}
        old(keys)
    r.frame = frame
    return old


def _bar_run(run, y, xmax, goal=None, limit=6000):
    """Right along the corridor at height y through everything that stands in the way: 50 px of run-up, 26 frames of charge, a dash; pressed against a bar a dash does nothing. True when Rocket is
    past xmax (or goal() holds)."""
    r = run.real
    K = pygame
    room, f0 = _room_id(r), r.f
    while r.f - f0 < limit and _room_id(r) == room and _actor_pos(r, 0)[2] not in (117, 30, 23, 26):
        if goal and goal():
            return True
        if _actor_pos(r, 0)[2] not in (0, 2):
            r.frame({K.K_z} if _actor_pos(r, 0)[2] == 157 and r.f % 24 < 3 else set())
            continue
        if _pile(run):
            _hold(r, {K.K_x}, 3, lambda: False)
            _hold(r, set(), 12, lambda: False)
            continue
        x, t = r.pos()[0], r.f
        if x > xmax:
            return True
        sc, w = RealScene(r), x
        while w < xmax + 12 and not sc.solid(w, y):
            w += 4
        if w >= xmax + 12 and not goal:
            _tank_walk(run, xmax + 6, y, radius=8, limit=120)
        elif w - x > 90:
            _tank_walk(run, w - 50, y, radius=6, limit=120)
        else:
            _tank_walk(run, w - 50, y, radius=6, limit=120)
            _hold(r, {K.K_z, K.K_RIGHT}, 26, lambda: False)
            _hold(r, {K.K_RIGHT}, 16, lambda: False)
            _hold(r, set(), 24, lambda: _actor_pos(r, 0)[2] in (0, 2))
        if r.f == t:
            r.frame(())
    return bool(goal and goal())


def _flucifer_storm(run):
    """Flucifer's tank at 0 HP: over the field, up his stairs, round over the gun deck, through five bars on the right part of his lower deck (160, y 176, x 930-1100), down and right to the door
    (1628,332) and through the walls of the engine room 159 (100x40) into the engine (type 151, (704,168)). He teleports after Rocket all the way."""
    r = run.real
    K = pygame
    u = r.emu.memory.unsigned
    hearts = lambda: _actor_pos(r, 0)[3]
    if not _storm_route(run):
        return False
    run.say("flucifer's deck, right part", r.pos(), "hearts", hearts())
    _tank_walk(run, 880, 176, radius=8, limit=400)
    if not _bar_run(run, 176, 1150):
        run.say("bars: lost at", r.pos(), "hearts", hearts())
        return False
    run.say("bars down", r.pos(), "hearts", hearts())
    for _ in range(12):
        if _room_id(r) != 160 or _actor_pos(r, 0)[2] in (117, 30, 23, 26):
            break
        _hold(r, set(), 200, lambda: _actor_pos(r, 0)[2] in (0, 2, 117))
        if _tank_walk(run, 1600, 332, radius=8, limit=500):
            _hold(r, {K.K_RIGHT}, 100, lambda: _room_id(r) != 160)
    if _room_id(r) != 159:
        return False
    run.say("engine room 159, hearts", hearts())
    _hold(r, set(), 30, lambda: False)
    _bar_run(run, 168, 760, goal=lambda: False, limit=9000)       # an empty actor list is no sign of a win: it is emptied when Rocket dies, too
    won = _room_id(r) == 20 and hearts() > 0                      # the engine is gone: the cut to the field, 'I am the great Flucifer! Gwaaaargh!'
    run.say("flucifer:", "BEATEN" if won else "lost", "room", _room_id(r), r.pos(), "state", _actor_pos(r, 0)[2], "hearts", hearts())
    for _ in range(3000 if won else 0):
        if _room_id(r) == 194:
            return True
        r.frame({K.K_z} if r.f % 24 < 3 else set())
    return False


def phase_flucifer(run):
    """The last battle: Gott Schleiman (1000 HP, decks 128/127, engine 126) against Flucifer (1500 HP, decks 161/160, engine 159, field 20); only Slival is on board. His guns load themselves (rounds of 70
    and 90 HP) and bring the own tank down to 0 within ~10,000 frames; then they fall silent and he comes over himself and goes for Rocket, not for the engine: eight dashes, and he is away for
    ~2,500 frames. The bot leaves him alone, hops over his rings and keeps loading, never touching a burning round. 1 of the first 3 start times was won (70, 42,000 frames)."""
    r = run.real
    u = r.emu.memory.unsigned
    for _ in range(16000):
        if _room_id(r) == 128 and _actor_pos(r, 0)[2] in (0, 2):
            break
        r.frame({pygame.K_z} if r.f % 24 < 3 else set())
    if _room_id(r) != 128:
        return False
    run.checkpoint("flucifer_start")
    start = os.path.join(run.out, "flucifer_begin.dst")
    r.save(start)
    old, ours = None, list(OURS)
    OURS[:] = [128, 127]
    try:
        for n, w in enumerate((70, 0, 30, 120, 260, 200, 40, 90)):
            r.load(start)
            for _ in range(1 + w):
                r.frame(())
            old = _ring_reflex(r)
            ok = phase_tank_battle(run, gap=12, worth=3, limit=200000, give_up=9999, empty=True)      # no guard: a duel with him only costs time
            ok = ok and _actor_pos(r, 0)[3] > 0                    # both can go down at once
            run.say("flucifer, try", n + 1, "tank", u.read_short(FOE_HP), "own", u.read_short(TANK_HP), "hearts", _actor_pos(r, 0)[3])
            if ok:
                run.checkpoint("flucifer_open")
                begin = os.path.join(run.out, "flucifer_open.dst")
                r.save(begin)
                for v in (60, 52, 0, 350, 20, 100, 90, 130):      # 6 of 21 waits won
                    r.load(begin)
                    for _ in range(1 + v):
                        r.frame(())
                    ok = _flucifer_storm(run)
                    if ok:
                        break
            r.frame = old
            if ok:
                run.checkpoint("flucifer")
                return True
    finally:
        OURS[:] = ours
    return False


def phase_halls(run):
    """214 -> 203: forty machines in four halls, two killing machines in each; with the last machine the shutter in the north-east falls (flag 464) -> 204."""
    r = run.real
    K = pygame
    if not _exit(run, 0x10, 203, tries=4):
        return False
    start = os.path.join(run.out, "halls_start.dst")
    r.save(start)
    for n in range(4):
        r.load(start)
        for _ in range(1 + 41 * n):
            r.frame(())
        _steps(run, "g:980,720")
        _chat(r, 3000, calm=100)
        _steps(run, "g:910,560 g:500,535 g:440,640")
        for y, xs, door in ((744, (558, 622, 686, 750, 814), 500), (744, (318, 254, 190, 126, 62), 380), (360, (318, 254, 190, 126, 62), 380), (360, (558, 622, 686, 750, 814), 500)):
            if y == 360 and door == 380:
                _steps(run, "g:440,690 g:440,560 g:440,370")
            _steps(run, "g:%d,%d" % (door, y))
            for x in xs:
                _steps(run, "g:%d,%d" % (x, y))
                _killers_near(run)
                for key in (K.K_UP, K.K_DOWN):
                    _steps(run, "g:%d,%d" % (x, y))
                    _dash(r, key, 30, 40)
                    _chat(r, 400)
            if _room_id(r) != 203:
                break
        _chat(r, 600, calm=200)
        run.say("halls, try", n + 1, "shutter 203", r.flag(464), "hearts", _actor_pos(r, 0)[3], "room", _room_id(r))
        if r.flag(464) and _actor_pos(r, 0)[3] >= (13, 12, 11, 8)[n] and _steps(run, "g:500,360 g:440,300 g:440,200 g:940,200") and _exit(run, 0x11, 204, tries=4):
            run.checkpoint("halls")
            return True
    return False


def _straight(run, points, limit=400):
    """From point to point in straight lines without a stop (over the spikes: a hit throws him back 40 px, then he is safe for 80 frames)."""
    r = run.real
    K = pygame
    room = _room_id(r)
    for x, y in points:
        f = r.f
        while r.f - f < limit and _room_id(r) == room:
            st = _actor_pos(r, 0)[2]
            if st in (117, 30, 23, 26):
                return False
            dx, dy = x - r.pos()[0], y - r.pos()[1]
            if abs(dx) < 5 and abs(dy) < 5:
                break
            keys = set()
            if abs(dx) >= 4:
                keys.add(K.K_RIGHT if dx > 0 else K.K_LEFT)
            if abs(dy) >= 4:
                keys.add(K.K_DOWN if dy > 0 else K.K_UP)
            r.frame({K.K_z} if st == 157 and r.f % 24 < 3 else keys)
        else:
            return False
    return True


def _board_golem(run, k):
    """Into the empty golem in slot k: a hover from below."""
    r = run.real
    K = pygame
    for _ in range(6):
        a = _actor_pos(r, k)
        _goto(run, a[0], a[1] + 36, patience=2)
        _hold(r, {K.K_UP}, 12, lambda: r.pos()[1] < a[1] + 36)
        _steps(run, "v:U")
        _hold(r, set(), 40, lambda: False)
        if _actor_pos(r, 0)[2] in (135, 156, 157):
            _chat(r, 900, calm=60)
            return _golem_own(r) == k
        if _actor_pos(r, 0)[2] in (117, 30):
            break
    return False


def _golem_foot(run, k, limit=6000, field=None):
    """A manned golem (7 HP) against Rocket on foot: each dash costs it one while it walks (0) or is stunned (1); at 3 HP its driver gives up and it stands empty (10). It winds up 96 frames (4) and
    flies along its line (5, 31 frames): out of that line. `field` (x0, y0, x1, y1): solid ground between spikes, he
    waits there until it comes, to run after it costs more hearts than it has."""
    r = run.real
    K = pygame
    f, room, was, since, was_hit, hp = r.f, _room_id(r), None, r.f, -999, 7
    while r.f - f < limit and _room_id(r) == room:
        me, t = _actor_pos(r, 0), r.f
        ax, ay, es, left = _actor_pos(r, k)
        if left < hp:
            hp, was_hit = left, r.f                               # after the first hit the next ones follow at once
        if es == 10:
            return True
        if me[2] in (117, 30):
            return False
        if es != was:
            was, since = es, r.f
        if me[2] not in (0, 2):
            r.frame({K.K_z} if me[2] == 157 and r.f % 24 < 3 else set())
            continue
        dx, dy = ax - me[0], ay - me[1]
        if es in (4, 5) and min(abs(dx), abs(dy)) < 50 and max(abs(dx), abs(dy)) < 190 and (es == 5 or r.f - since > 24):
            sc = RealScene(r)
            floor = {q for q in _floor(r)[2] if sc.plane1[q[1] * sc.W + q[0]] not in (0x85, 0x86, 0x87, 0x88)}      # not onto the spikes
            ways = ((K.K_LEFT, -1, 0), (K.K_RIGHT, 1, 0)) if abs(dx) < abs(dy) else ((K.K_UP, 0, -1), (K.K_DOWN, 0, 1))
            ways = [w for w in ways if all((int(me[0] + w[1] * q) // 8, int(me[1] + w[2] * q) // 8) in floor for q in (10, 20, 30))]
            if ways:
                _hold(r, {max(ways, key=lambda w: abs(dx - w[1] * 30) + abs(dy - w[2] * 30))[0]}, 6, lambda: False)
        elif field and not (es == 1 or was_hit > r.f - 200 or field[0] - 85 < ax < field[2] + 85 and field[1] - 85 < ay < field[3] + 85):
            cx, cy = (field[0] + field[2]) / 2, (field[1] + field[3]) / 2
            if abs(me[0] - cx) + abs(me[1] - cy) > 24:
                _hold(r, ({K.K_RIGHT} if cx > me[0] + 6 else {K.K_LEFT} if cx < me[0] - 6 else set()) | ({K.K_DOWN} if cy > me[1] + 6 else {K.K_UP} if cy < me[1] - 6 else set()), 4, lambda: False)
        elif es in (0, 1):
            _strike(run, k, room, home=True, reach=80)
        if r.f == t:
            r.frame(())
    return False


def phase_crates(run):
    """204: over the spikes (they push him off, half a heart each 120 px) to the golem in the north-west; beaten on foot it stands empty. With it through the crates to the captive in the south-west
    (rocket cart), then through the crate wall east, past the other golem and north into the ring 216."""
    r = run.real
    K = pygame
    start = os.path.join(run.out, "crates_start.dst")
    r.save(start)
    for n in range(16):
        r.load(start)
        for _ in range(1 + 43 * n):
            r.frame(())
        k = 61
        _hold(r, {K.K_UP}, 24, lambda: False)                     # out of the doorway, else he slips back into 203
        ok = _room_id(r) == 204 and _steps(run, "g:480,455") and _straight(run, ((600, 455), (632, 430), (632, 310), (535, 290), (385, 275)))
        run.say("over the spikes, hearts", _actor_pos(r, 0)[3], r.pos())
        ok = ok and _golem_foot(run, k, limit=9000, field=(340, 232, 430, 316)) and _board_golem(run, k)
        run.say("crates, try", n + 1, "in the golem", ok, "hearts", _actor_pos(r, 0)[3])
        if ok:
            had = len(_saved(run))
            _golem_walk(run, ((140, 290),))
            _golem_punch(run, ((K.K_DOWN, 1, 425),))
            _golem_walk(run, ((143, 318),))
            _hold(r, set(), 30, lambda: False)
            r.frame({K.K_z})
            _hold(r, set(), 60, lambda: False)
            _steps(run, "g:150,400 g:160,470 g:176,482")
            _dash(r, K.K_UP, 30, 40)
            _chat(r, 3000, calm=100)
            _to_rocket(run, 95, 448)
            _chat(r, 1500, calm=700)
            run.say("home", had, "->", len(_saved(run)))
            ok = _board_golem(run, k) and _golem_walk(run, ((143, 280), (690, 300))) and _golem_punch(run, ((K.K_RIGHT, 0, 985),))
            _hold(r, set(), 30, lambda: False)
            r.frame({K.K_z})                                      # the way on is free: out, and past the other golem on foot, or beat it first when there are hearts enough
            _hold(r, set(), 60, lambda: False)
            if ok and _actor_pos(r, 0)[3] > 7 and _actor_pos(r, 18)[2] != 10:
                _steps(run, "g:1080,400")
                _golem_foot(run, 18, limit=3000)
            ok and _exit(run, 0x10, 216, tries=3)
            run.say("crates, try", n + 1, "ended in room", _room_id(r), r.pos(), "home", len(_saved(run)))
            if _room_id(r) == 216:
                _hold(r, set(), 60, lambda: False)
                run.checkpoint("crates")
                return True
    return False


def phase_cap_bluff(run):
    """Fifty slimes have to be home before the Goonins' hole opens. Callmigh Bluff: the captives of cave levels 2 (slot 12) and 1 (slot 11), down the wells, to the smiley carts of 152."""
    r = run.real
    if _room_id(r) in (0, 6):
        if _room_id(r) == 6 and not _steps(run, "g:200,190 g:200,330 g:132,345 g:132,390 x:D w:60"):
            return False
        phase_day4_trip_to_map(run)
        island_map_to_icon(run, "Callmigh Bluff", 5)
        story_control(run, "Callmigh Bluff", limit=6000, skip=300, every=120)
    x, y, room = (lambda: r.pos()[0]), (lambda: r.pos()[1]), (lambda: _room_id(r))
    old = len(_saved(run))
    if not _legs(run, [
            ("g:200,330 g:250,60 x:U w:40", lambda: room() == 153),
            ("g:225,3040 g:225,2860 g:384,2850 g:384,2700 x:U w:40", lambda: room() == 154),
            ("g:425,2560", lambda: y() < 2580)], tries=4):
        return False
    _catch_raider(run, (18,))                                     # both monkeys: up to level 2 on his head, where they do no harm, and thrown off just before the well
    if not _legs(run, [("g:432,2440 g:432,2404 c:12 w:30", lambda: y() < 2300)], tries=4):
        return False
    _goto(run, 345, 1976)
    _catch_raider(run, (19,), keep=True)
    _free_slime(run, 12)
    run.say("level 2: pile", _pile(run), "hearts", _actor_pos(r, 0)[3])
    _goto(run, 429, 2030)
    _hold(r, {pygame.K_UP}, 60, lambda: False)
    while _pile(run) and _type(r, _pile(run)[0]) == 42:
        _steps(run, "b:L")
    _legs(run, [("c:1 w:60", lambda: y() > 2300), ("g:384,2030 g:429,2030 h:U,60 c:1 w:60", lambda: y() > 2300)], tries=2)
    _goto(run, 330, 2580)
    _free_slime(run, 11)
    run.say("on his head", [(k, _type(r, k)) for k in _pile(run)], "hearts", _actor_pos(r, 0)[3])
    if not _haul(run, "g:384,2600 g:384,2660 x:D g:384,2720 g:384,2850 g:225,2860 g:225,3040 g:250,3120 x:D g:250,85"):
        return False
    _send_all(run, pygame.K_DOWN, (14, 15), (250, 85))
    run.say("home:", old, "->", len(_saved(run)), _saved(run)[:4])
    run.checkpoint("cap_bluff")
    return len(_saved(run)) >= old + 2


def phase_cap_tomb(run):
    """Captives of the Tomb that need no bomb any more: 91 (slot 10), 93 (slot 30), 98 (slot 20)."""
    ok = _trip(run, 2, "e:10 e:11 e:11 s:10 e:11 cart e:11 s:30 e:12 cart e:11 e:11 e:13 e:11 s:20 cart home")
    run.checkpoint("cap_tomb")
    return ok


def phase_cap_tomb2(run):
    """The far side of the Tomb over the terrace of 97: three captives in the corner of 105, one in 104 (its chest is carried about by raiders)."""
    ok = _trip(run, 2, "e:10 e:11 e:11 e:13 e:10 e:13 e:11 g:70,500 g:340,300 g:340,110 e:12 e:11 s:50 s:51 s:52 cart e:10 s:18 cart home")
    run.checkpoint("cap_tomb2")
    return ok


MT_117 = ("e:10 g:470,350 e:11 g:420,338 d:R d:R g:502,338 d:U g:560,250 g:620,235 x:R g:185,585 d:R g:430,560 g:520,470 g:384,350 g:440,290 g:530,215 g:410,120 g:410,40 x:U ")
MT_117_UP = "g:330,440 g:240,345 h:U,40 d:U w:20 g:240,240 g:268,235 h:UR,50 g:380,150 g:410,100 "


MT_115 = MT_117.split("g:185,585")[0]
MT3 = ("e:10 g:470,350 e:11 g:300,356 v:U w:20 s:9 g:300,300 v:D e:10 cart g:470,350 e:11 " + MT_117.split("e:11 ", 1)[1] + "g:330,440 " + MT_117_UP
       + "e:11 e:11 e:10 g:510,80 h:L,120 w:10 s:14 e:11 g:75,160 g:110,320 cart home")


def phase_cap_mount(run):
    """Mt. Krakatroda up to the gate room: captives of 117 (slot 16), 119 (slot 8) and 133 (slot 8)."""
    ok = _trip(run, 3, MT_117 + "g:330,440 s:16 cart " + MT_117_UP + "e:11 e:11 g:75,160 g:110,320 s:8 cart e:10 e:12 s:8 e:11 e:11 g:75,160 g:110,320 cart home")
    run.checkpoint("cap_mount")
    return ok


def phase_cap_mount2(run):
    """The mountain's back rooms through the well beside the town gate: 112 -> 125 -> 124 (slot 18) -> 123 -> 122 (slot 8) -> 121 (slot 8)."""
    ok = _trip(run, 3, "g:300,250 g:424,250 g:424,178 v:U w:60 g:225,150 d:D g:110,368 v:L w:120 s:18 cart e:11 e:11 s:8 cart e:11 s:8 e:12 cart home")
    run.checkpoint("cap_mount2")
    return ok


PHASES = [("boot", phase_boot), ("leaf", phase_leaf), ("garden_free", phase_garden_free), ("garden_town", phase_garden_town), ("town_to_forest", phase_town_to_forest), ("forest_play", phase_forest_play), ("forest_puzzles1", phase_forest_puzzles1), ("forest_puzzles2", phase_forest_puzzles2), ("forest_puzzles3", phase_forest_puzzles3), ("day2", phase_day2), ("trip2", phase_trip2), ("room4", phase_room4), ("back", phase_back), ("day3", phase_day3), ("trip3", phase_trip3), ("well_boss", phase_well_boss), ("boss_arena", phase_boss_arena), ("boss", phase_boss), ("rescue", phase_rescue), ("chase", phase_chase), ("chase_after", phase_chase_after), ("day4", phase_day4), ("to_tomb", phase_to_tomb), ("tomb", phase_tomb), ("tomb_cid", phase_tomb_cid), ("tank_start", phase_tank_start), ("tank_battle", phase_tank_battle), ("tank_won", phase_tank_won), ("day5", phase_day4), ("websy", phase_websy), ("websy_battle", phase_tank_battle), ("websy_storm", phase_storm), ("workshop", phase_workshop), ("tomb2", phase_tomb2), ("feathers", phase_feathers), ("tomb2_home", phase_tomb2_home), ("day6", phase_day4), ("tomb3", phase_tomb3), ("pickles", phase_pickles), ("tomb3_home", phase_tomb3_home), ("day7", phase_day4), ("tomb4", phase_tomb4), ("pyjamas", phase_pyjamas), ("slimechanic", phase_slimechanic), ("tomb5", phase_tomb5), ("duckles", phase_duckles), ("hooly", phase_hooly), ("mountain", phase_mountain), ("mountain2", phase_mountain2), ("scale", phase_scale), ("slival_ring", phase_slival_ring), ("slival", phase_slival), ("gate", phase_gate), ("fango", phase_fango), ("fango_tank", phase_fango_tank), ("web122", phase_web122), ("well", phase_well), ("statues", phase_statues), ("pot_belly", phase_pot_belly), ("krak_home", phase_krak_home), ("alchemy", phase_alchemy), ("tank_up", phase_tank_up), ("backwoods", phase_backwoods), ("wood1", phase_wood1), ("wood2", phase_wood2), ("wood3", phase_wood3), ("bo_ring", phase_bo_ring), ("slival2", phase_slival2), ("callmigh", phase_callmigh), ("bluff", phase_bluff), ("cap_bluff", phase_cap_bluff), ("cap_tomb", phase_cap_tomb), ("cap_tomb2", phase_cap_tomb2), ("cap_mount", phase_cap_mount), ("cap_mount2", phase_cap_mount2), ("cap_forest", phase_cap_forest), ("cap_forest2", phase_cap_forest2), ("cap_mount3", phase_cap_mount3), ("cap_mount4", phase_cap_mount4), ("cap_well", phase_cap_well), ("cap_wood", phase_cap_wood), ("cap_mount5", phase_cap_mount5), ("cap_tomb3", phase_cap_tomb3), ("goonins", phase_goonins), ("summit", phase_summit), ("top_ring", phase_top_ring), ("top_ring_raid", phase_top_ring_raid), ("long_rope", phase_long_rope), ("loon", phase_loon), ("loon_home", phase_loon_home), ("stage6", phase_stage6), ("trick_door_east", phase_trick_door_east), ("well_slimes", phase_well_slimes), ("coaster", phase_coaster), ("necropolis_west", phase_necropolis_west), ("necropolis_east", phase_necropolis_east), ("slival3", phase_slival3), ("spit", phase_spit), ("spit_home", phase_spit_home), ("tank_up2", phase_tank_up2), ("seeds", phase_seeds), ("stage7", phase_stage7), ("clawtress", phase_clawtress), ("golem", phase_golem), ("machines", phase_machines), ("arnie", phase_arnie), ("killers", phase_killers), ("rusty", phase_rusty), ("halls", phase_halls), ("crates", phase_crates), ("kitty", phase_kitty), ("ambush", phase_ambush), ("slival4", phase_slival4), ("don", phase_don), ("flucifer", phase_flucifer),
          ("prize_forest", phase_prize_forest), ("prize_statue", phase_prize_statue), ("prize_leaves", phase_prize_leaves), ("prize_crystal", phase_prize_crystal), ("prize_first", phase_prize_first), ("prize_garden", phase_prize_garden), ("prize_tanks6", phase_prize_tanks6), ("celebration", phase_celebration), ("prize_bluff", phase_prize_bluff), ("prize_cave", phase_prize_cave), ("prize_pen", phase_prize_pen), ("prize_tomb", phase_prize_tomb), ("prize_tank", phase_prize_tank), ("prize_yard", phase_prize_yard), ("prize_wires", phase_prize_wires), ("prize_pinball", phase_prize_pinball), ("prize_wall", phase_prize_wall)]
# measuring tools, no chapters: only by name (OUT NAME NAME), never part of a run over several phases
TOOLS = [("forest_chain", phase_forest_chain), ("forest_nav", phase_forest_nav), ("explore", phase_explore), ("story_chain", phase_story_chain),
         ("trip3_end", phase_trip3_end), ("trip4", phase_trip4), ("day4_trip", phase_day4_trip), ("pass_days", phase_pass_days), ("return_home", phase_return_home), ("day2_trip", phase_day2_trip)]   # the last six: detours of single days, parts of other phases


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    retry = 0                                              # --retry N: a failed phase is played again from its start, up to N times, 37 frames later each time (every repeat is logged)
    if "--retry" in sys.argv:
        retry = int(sys.argv[sys.argv.index("--retry") + 1])
        a.remove(str(retry))
    state = sys.argv[sys.argv.index("--state") + 1] if "--state" in sys.argv else None
    if state:
        a.remove(state)
    run = Run(a[0], state)
    todo = TOOLS if len(a) > 1 and a[1] in dict(TOOLS) else PHASES
    names = [n for n, _ in todo]
    lo = names.index(a[1]) if len(a) > 1 else 0
    hi = names.index(a[2]) if len(a) > 2 else len(names) - 1
    for name, fn in todo[lo:hi + 1]:
        run.checkpoint(name + "_start")
        start = os.path.join(run.out, "phase_start.dst")
        run.real.save(start)
        for t in range(retry + 1):
            if t:
                run.say("phase", name, "REPEAT", t, "from its start")
                run.real.load(start)
                run.layer, run.layer_sig = None, None
                for _ in range(37 * t):
                    run.real.frame(())
            ok = fn(run)
            if ok:
                break
        run.say("phase", name, "ok" if ok else "FAILED")
        if not ok:
            run.checkpoint(name + "_stuck")
            break
    run.checkpoint("end")


if __name__ == "__main__":
    main()
