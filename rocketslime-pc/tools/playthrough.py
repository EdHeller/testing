#!/usr/bin/env python3
"""playthrough [START_SCENE] [MAX_FRAMES_PER_SCENE]: the bot plays the port with real inputs only (tools/bot.py): arrow keys, A (Z), B (X), START (Enter). It never moves Rocket or sets a flag.
Story / cinematic scenes are driven by pressing A every few frames; live rooms by a policy per scene (POLICIES below: a generator that yields the keys held on each frame - walking uses a
path search over the room's own terrain test). A scene that neither ends nor has a policy that finishes it is reported STUCK with a screenshot in $RSPC_WORK/playthrough/. Needs RSPC_ROM; no emulator.
BOT_CAPTURE=DIR keeps both screens (one 256x384 picture, upper on top) every BOT_CAPTURE_EVERY frames (300) as NNNNNN_scene_frame.png for side-by-side checks (tools/shot_diff.py); keep them outside the project."""
import json, math, os, random, sys, time
os.environ.setdefault("SDL_VIDEODRIVER", "dummy"); os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pygame
import bot as B
from bot import walk, hold, idle, dash_dir, aim_dash, pos, Keys, A, START, LEFT, DOWN
from rspc import cli
from rspc.engine.assets import Assets
from rspc.engine import game

W = B.walk


def walk_to(x, y, radius=3.0, timeout=2400):
    def pol(sc):
        yield from walk(sc, (x, y), radius=radius, timeout=timeout)
        while not sc.done:                                       # at the goal: keep pressing towards it (the exit is the edge / the door beyond)
            px, py = pos(sc)
            yield B.keys_toward(x - px, y - py, 0.3)
    return pol


def name_entry(sc):
    """Type a name: walk the cursor over the letter board to R, O, C, K, E, T (the arrows move it; A types), then START and Yes."""
    board = {}
    for blk, rows in enumerate((sc.LEFT, sc.RIGHT)):
        pass
    for k in (pygame.K_RIGHT, pygame.K_RIGHT):
        yield set(), {k}
        yield set(), set()
    for _ in range(3):
        yield set(), {pygame.K_z}
        for _ in range(4):
            yield set()
    yield set(), {START}
    for _ in range(30):
        yield set()
    yield set(), {pygame.K_z}


def tutorial(sc):
    """Read Hooly's message (A), then practise as the lesson says: Elasto Blast the sign, catch it, throw it with B, and press START to leave."""
    while sc.talking:
        yield set()
    p = sc.props[0]
    yield from aim_dash(sc, (p["x"], p["y"]), from_dist=70.0)
    for _ in range(40):                                        # the sign flies up; stand where it comes down and catch it (A while standing under it)
        yield set()
    for _ in range(300):
        if sc.carrier.held:
            break
        pr = sc.props[0]
        x, y = pos(sc)
        yield (B.keys_toward(pr["x"] - x, pr["y"] - y, 6.0), {pygame.K_z}) if (_ % 20 == 0) else B.keys_toward(pr["x"] - x, pr["y"] - y, 6.0)
    if sc.carrier.held:
        yield from hold({pygame.K_RIGHT}, 20)
        yield from hold({pygame.K_x}, 4)                       # B: throw it
        yield from idle(40)
    yield set(), {START}


def random_dir(_r=__import__('random').Random(7)):
    return _r.randrange(8)


def leaf_challenge(sc):
    """Clear the leaf bed with Elasto Blasts: pick the line (8 directions, from a spot on a 24 px grid) that crosses most of the leaf cells left, walk to its start, dash along it; repeat."""
    import math
    blocked = B.blocker(sc)
    free = [(sx, sy) for sx in range(16, 250, 8) for sy in range(16, 186, 8) if not blocked(sx, sy)]
    tried, last = set(), None                                     # lines that cleared nothing: not again before the leaves change
    while not sc.done and not sc.cleared:
        tiles = set(sc.field.leaf_tiles)
        if tiles != last:
            tried, last = set(), tiles
        if not tiles:
            yield set()
            continue
        near = {}
        for t in tiles:
            for ox, oy in sc.field.NEIGHBOURS:               # the cells a flying Rocket clears around the one he is over (the game's own rule)
                near.setdefault((t[0] - ox, t[1] - oy), []).append(t)
        x, y = pos(sc)
        best = None
        for sx, sy in free:
            for d in range(8):
                if (sx, sy, d) in tried:
                    continue
                dx, dy = B.DIRS[d]
                hit = set()
                for k in range(0, 48, 3):
                    for t in near.get((int(sx + dx * k) >> 3, int(sy + dy * k) >> 3), ()):
                        hit.add(t)
                if not hit:
                    continue
                score = len(hit) / (math.hypot(sx - x, sy - y) / 1.5 + 70)
                if best is None or score > best[0]:
                    best = (score, sx, sy, d)
        if best is None:                                          # the last stragglers: finer grid of start spots, every step along the line
            for sx in range(8, 252, 4):
                for sy in range(8, 188, 4):
                    if blocked(sx, sy):
                        continue
                    for d in range(8):
                        if (sx, sy, d) in tried:
                            continue
                        dx, dy = B.DIRS[d]
                        hit = set()
                        for k in range(0, 48, 2):
                            for t in near.get((int(sx + dx * k) >> 3, int(sy + dy * k) >> 3), ()):
                                hit.add(t)
                        if hit:
                            score = len(hit) / (math.hypot(sx - x, sy - y) / 1.5 + 70)
                            if best is None or score > best[0]:
                                best = (score, sx, sy, d)
        if best is None:
            sc_tiles = sorted(tiles)[0]                       # nothing lines up: walk onto the leaf itself and dash from there
            yield from walk(sc, (sc_tiles[0] * 8 + 4, sc_tiles[1] * 8 + 4), radius=3.0, timeout=400)
            yield from dash_dir(random_dir(), charge=20, fly=45)
            continue
        _s, sx, sy, d = best
        tried.add((sx, sy, d))
        yield from walk(sc, (sx, sy), radius=1.2, timeout=400)      # tile-exact: the line was chosen for this very pixel
        yield from dash_dir(d, charge=20, fly=45)


def forest_play2(sc):
    """Swotsy shut in the box: stand in line with it and Elasto Blast it open."""
    while not sc.done:
        bx, by = sc.BOX[0], sc.BOX[1]
        x, y = pos(sc)
        yield from walk(sc, (bx - 90.0, by), radius=3.0, timeout=600)
        yield from dash_dir(2, charge=24, fly=60)
        yield from idle(30)


def forest_carry(sc):
    """Knock Swotsy up with a blast, catch him in the air, carry him west to the entrance and throw him home with B; then go north to the letter and out."""
    from rspc.engine import carry
    while not sc.done and not sc.carrier.held and 0x11c not in sc.flags:
        while sc.task is not None or sc.talk is not None:
            yield set()
        x, y = pos(sc)
        yield from walk(sc, (sc.sw.x - 80.0, sc.sw.y), radius=3.0, timeout=600)
        yield from dash_dir(2, charge=24, fly=14)
        for _ in range(240):                                      # he flies up and comes down: stand under him (the catch is automatic when Rocket is on the ground and close)
            if sc.carrier.held or sc.sw.c.state == carry.IDLE and 0x11b not in sc.flags:
                break
            x, y = pos(sc)
            yield B.keys_toward(sc.sw.x - x, sc.sw.y - y, 3.0)
    while sc.task is not None or sc.talk is not None or sc.lock:       # the scene's messages and camera swing
        yield set()
    # carry him to the west end of the room, face left and throw him towards town
    yield from walk(sc, (178.0, 144.0), radius=4.0, timeout=1500)
    yield from hold({LEFT}, 8)
    yield from hold({pygame.K_x}, 4)                           # B: throw
    while sc.task is not None or sc.talk is not None or sc.lock:
        yield set()
    yield from idle(120)
    yield from walk(sc, (690.0, 60.0), radius=8.0, timeout=3000)
    while sc.task is not None or sc.talk is not None:
        yield set()
    yield from walk(sc, (694.0, 4.0), radius=10.0, timeout=1200)
    while not sc.done:                                         # the exit needs y <= 12: keep pressing up
        yield {B.UP}


def busy(sc):
    return getattr(sc, "task", None) is not None or getattr(sc, "talk", None) is not None


def fetch(sc, get, tries=12):
    """Get a carryable (Swotsy, Stony, a sign...) into Rocket's arms: blast it from a distance, then chase it while it bounces; blast it again when it lies still.
    get() -> (carryable, x, y) in pixels."""
    from rspc.engine import carry
    for _ in range(tries):
        if sc.done or sc.carrier.held:
            return True
        while busy(sc):
            yield set()
        c, ox, oy = get()
        if c.state == carry.IDLE:
            yield from aim_dash(sc, (ox, oy), from_dist=60.0, charge=22, fly=10)
        for _k in range(120):
            c, ox, oy = get()
            if sc.carrier.held or sc.done:
                return True
            if c.state == carry.IDLE and _k > 10:
                break
            x, y = pos(sc)
            yield B.keys_toward(ox - x, oy - y, 3.0)
    return bool(sc.carrier.held)


def forest_room2b(sc):
    """The box with Stony: stand in line with it and blast it."""
    while not sc.done:
        bx, by = sc.BOX[0], sc.BOX[1]
        yield from walk(sc, (bx - 90.0, by), radius=3.0, timeout=900)
        yield from dash_dir(2, charge=24, fly=40)


def forest_room2c(sc):
    """Stony is out: blast him, catch him, carry him to the cart's end and throw him onto the cart."""
    sx, sy = sc.CART
    while not sc.done:
        yield from fetch(sc, lambda: (sc.stony.c, sc.stony.x, sc.stony.y))
        if sc.done:
            return
        while busy(sc) or sc.lock:
            yield set()
        yield from walk(sc, (sx, sy - 52.0), radius=3.0, timeout=900)          # north of the cart, facing south as he walks the last steps
        yield from hold({DOWN}, 3)
        yield from hold({pygame.K_x}, 4)
        yield from idle(90)


def forest_room3c(sc):
    """Mother Glooperior's box stands on the raised floor of the mound: find the ramp up to layer 1, stand left of the box and blast it."""
    while not sc.done:
        bx, by = sc.BOX[0], sc.BOX[1]
        yield from walk(sc, (bx - 60.0, by), radius=36.0, timeout=2400, layer=1)
        yield from hold({pygame.K_RIGHT}, 2)
        yield from dash_dir(2, charge=24, fly=40)


def forest_room4(sc):
    """Room 4: wake the sleeping rockbomb with a blast, catch it, carry it to the boulder, throw it and stand clear; then walk to the prisoner's box behind it."""
    from rspc.engine import carry
    while not sc.done and not sc.rock_open:
        if not sc.carrier.held:
            if sc.bomb.gone:
                yield set(); continue
            yield from fetch(sc, lambda: (sc.bomb.c, sc.bomb.x, sc.bomb.y), tries=6)
            if not sc.carrier.held:
                continue
        x0, y0, x1, y1 = sc.blast["rock"]
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        # stand west of the boulder, about 96 px from its face (a thrown bomb flies 2 px a frame and goes off 40 frames after the throw, so it must land short of the face: a wall turns it back), face east and throw
        spot = (x0 - 96.0, cy)
        yield from walk(sc, spot, radius=3.0, timeout=1500)
        yield from hold({pygame.K_RIGHT}, 2)
        yield from hold({pygame.K_x}, 4)
        yield from idle(150)
    if sc.rock_open and not sc.done:
        bx, by = sc.BOXES[0]
        yield from walk(sc, (bx, by), radius=12.0, timeout=2400)
        yield from idle(30)


# scene name -> policy(scene) -> generator of key states. Written as a player would play the room.
POLICIES = {
    "nameentry": name_entry,
    "tutorial": tutorial,
    "leaf_challenge": leaf_challenge,
    "forest_play2": forest_play2,
    "forest_room2b": forest_room2b,
    "forest_room2c": forest_room2c,
    "forest_room3c": forest_room3c,
    "forest_room4": forest_room4,
    "forest_carry": forest_carry,
    "garden_free": walk_to(289.0, 392.0),                 # the way out to the south
    "forest_play": walk_to(520.0, 144.0),
    "forest_room2": walk_to(300.0, 900.0),
    "forest_room2d": walk_to(650.0, 800.0),
    "forest_back3": walk_to(2.0, 470.0, radius=10.0),
    "forest_back2": walk_to(220.0, 1075.0),
    "forest_back1": walk_to(100.0, 140.0),
    "forest_room3": walk_to(190.0, 460.0),
    "forest_trip2": walk_to(700.0, 8.0),
    "forest_trip2_room2": walk_to(650.0, 800.0),
    "forest_trip2_room3": walk_to(948.0, 0.0),
    "forest_room3b": walk_to(600.0, 150.0),
    "forest_room4_after": walk_to(244.0, 372.0),
    "day3_town": walk_to(820.0, 436.0),
    "day2_town": walk_to(320.0, 275.0),
    "day2_town2": walk_to(820.0, 436.0),
}


def jittered(gen, rng):
    """BOT_JITTER=seed: a player is never frame-exact. Wait a random time before starting, and now and then stand still or tap an arrow for a few frames."""
    for _ in range(rng.randrange(0, 200)):
        yield set()
    for out in gen:
        yield out
        if rng.random() < 0.004:
            for _ in range(rng.randrange(5, 60)):
                yield set()
        elif rng.random() < 0.003:
            k = rng.choice([B.UP, B.DOWN, B.LEFT, B.RIGHT])
            for _ in range(rng.randrange(3, 20)):
                yield {k}


def save_state(outdir, name, g, sc, log):
    """A stuck bot leaves a replayable state: the scene it was in and every input it gave there (no game data). tools/stuck_state.py FILE rebuilds the scene and plays the inputs back."""
    r = getattr(sc, "rocket", None)
    d = dict(scene=name, start_from=name, arrival=list(g.arrival) if g.arrival else None, player_name=getattr(g, "player_name", None), frames=sum(c for _h, _p, c in log),
             at=dict(x=pos(sc)[0], y=pos(sc)[1], layer=getattr(r, "layer", None), state=getattr(r, "state", None)), inputs=[[[pygame.key.name(k) for k in h], [pygame.key.name(k) for k in p], c] for h, p, c in log])
    fn = os.path.join(outdir, "stuck_%s.json" % name)
    json.dump(d, open(fn, "w"))
    print("state saved:", fn, flush=True)


def main():
    start = sys.argv[1] if len(sys.argv) > 1 else "opening"
    per = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
    pygame.init(); pygame.display.set_mode((256, 384))
    keys = Keys()
    pygame.key.get_pressed = lambda: keys                      # the scenes read the held keys here
    rom = cli.open_rom(os.environ["RSPC_ROM"])
    g = game.Game(Assets(rom), rom, start=start)
    outdir = os.path.join(os.environ.get("RSPC_WORK", "."), "playthrough"); os.makedirs(outdir, exist_ok=True)
    capdir = os.environ.get("BOT_CAPTURE")
    capevery = int(os.environ.get("BOT_CAPTURE_EVERY", "300"))
    stop_after = int(os.environ.get("BOT_STOP_AFTER", "0"))
    if capdir:
        os.makedirs(capdir, exist_ok=True)
    n, since, name = 0, 0, start
    top = pygame.Surface((256, 192)); bot = pygame.Surface((256, 192))
    t0 = time.time()
    jitter = random.Random(int(os.environ["BOT_JITTER"])) if os.environ.get("BOT_JITTER") else None
    rec_path = os.environ.get("BOT_RECORD")                  # write every frame's keys (run-length) and where the scenes change: tools/side_by_side.py replays them on the real game
    rec, marks, trace = [], [], []
    gen, cur = None, None
    log = []                                                   # the inputs of the current scene: [held, pressed, frames] runs
    while n < 600000:
        sc = g.scene
        pressed = set()
        if sc is not cur:
            cur = sc
            pol = POLICIES.get(name)
            gen = pol(sc) if pol else None
            if gen is not None and jitter is not None:
                gen = jittered(gen, jitter)
            log = []
        if g._fade_out is None and not getattr(sc, "done", None):
            held = set()
            if gen is not None:
                try:
                    out = next(gen)
                    held, pressed = (out if isinstance(out, tuple) else (out, set()))
                except StopIteration:
                    gen = None
            if (since % 24) < 3 and not (held & {A}):
                pressed = set(pressed) | {pygame.K_z}                  # A through the dialogue boxes
            keys.held = set(held)
            rec.append((tuple(sorted(pygame.key.name(k) for k in held)), tuple(sorted(pygame.key.name(k) for k in pressed))))
            row = [sorted(held), sorted(pressed)]
            if log and log[-1][:2] == row:
                log[-1][2] += 1
            else:
                log.append(row + [1])
            sc.update(pressed)
            if len(rec) % 4 == 0:
                if getattr(sc, "rocket", None) is not None or hasattr(sc, "x"):
                    trace.append((len(rec), name) + tuple(round(v, 3) for v in pos(sc)))
            if stop_after and len(rec) >= stop_after:
                break
        else:
            keys.held = set()
            rec.append(((), ()))
            if g._fade_out is None:
                sc.update(set())
        if sc.done and g._fade_out is None:
            nxt = sc.done
            print("%-22s %6d frames  -> %s" % (name, since, nxt), flush=True)
            marks.append((name, len(rec), nxt))
            if nxt in ("quit", "end", "leaf") or name == "day3_town":
                break
            g.scene = g._make(nxt); name, since = nxt, 0
            continue
        try:
            sc.draw(top, bot)
        except Exception as e:
            print("DRAW ERROR in", name, repr(e)); break
        if capdir and len(rec) % capevery == 0:
            both = pygame.Surface((256, 384)); both.blit(top, (0, 0)); both.blit(bot, (0, 192))
            pygame.image.save(both, os.path.join(capdir, "%06d_%s_%05d.png" % (len(rec), name, since)))
        n += 1; since += 1
        if since > per:
            pygame.image.save(bot, os.path.join(outdir, "stuck_%s.png" % name))
            save_state(outdir, name, g, sc, log)
            print("STUCK in %s after %d frames (screenshot in %s)" % (name, since, outdir)); break
    if rec_path:
        runs = []
        for r in rec:
            if runs and runs[-1][0] == r:
                runs[-1][1] += 1
            else:
                runs.append([r, 1])
        json.dump(dict(runs=[[list(r[0][0]), list(r[0][1]), r[1]] for r in runs], marks=marks, trace=trace), open(rec_path, "w"))
    print("total frames", n, "seconds", round(time.time() - t0))


if __name__ == "__main__":
    main()
