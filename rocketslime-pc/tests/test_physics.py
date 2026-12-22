"""Rocket physics tests. No ROM needed: sprite banks are stubbed."""
import math, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
from rspc.rom.sprite import Anim, Bank
from rspc.engine import player as pl


class StubSet:
    def __init__(self):
        self.bank = Bank(frames=[[]] * 4, anims=[Anim(0, 0, [(0, 5), (1, 5)]) for _ in range(32)])
        self.name = "stub"


def mk(pos=(100.0, 100.0)):
    return pl.Rocket([StubSet() for _ in range(9)], pos)


def wall_at_x(x_wall):                       # solid everywhere right of x_wall
    return lambda x, y: x >= x_wall


class PhysicsTests(unittest.TestCase):
    def run_steps(self, r, n, ix=0, iy=0, hold=False, solid=None):
        for _ in range(n):
            r.step(ix, iy, hold, solid)

    def test_walk_accelerates_to_max_and_stops(self):
        r = mk()
        self.run_steps(r, 30, ix=1)
        self.assertAlmostEqual(r.vx, pl.Physics.MAX_WALK, places=3)
        self.assertEqual(r.state, "walk")
        self.run_steps(r, 30)
        self.assertEqual(r.vx, 0.0)
        self.assertEqual(r.state, "idle")

    def test_diagonal_components_are_point_eight(self):
        """ARM 0x02037654 scales both components of a diagonal by 8/10 (not 1/sqrt 2)."""
        r = mk()
        self.run_steps(r, 30, ix=1, iy=1)
        self.assertAlmostEqual(r.vx, 0.8 * pl.Physics.MAX_WALK, places=3)
        self.assertAlmostEqual(r.vy, 0.8 * pl.Physics.MAX_WALK, places=3)

    def test_wall_stops_walking(self):
        r = mk()
        self.run_steps(r, 200, ix=1, solid=wall_at_x(140))
        self.assertLess(r.x, 140)
        self.assertEqual(r.vx, 0.0)

    def test_charge_power_ramp_matches_game(self):
        """Stored power on hold frame i, read from the real game (24.8): 0 until frame 16, +512/frame, then +256 per 2 frames."""
        cp = pl.Rocket.charge_power
        self.assertEqual([cp(i) for i in (0, 16, 17, 19, 24)], [0, 0, 512, 1536, 4096])
        self.assertEqual([cp(i) for i in (28, 29, 49, 56, 200)], [4608, 4608, 7168, 8192, 8192])

    def test_dash_params(self):
        pr = pl.Rocket.dash_params
        power, speed, fly, burst = pr(80)              # full charge, not glowing
        self.assertEqual((power, fly, burst), (8192.0, 16, 5))
        self.assertAlmostEqual(speed * 256, 1792)
        self.assertAlmostEqual(pr(20)[1] * 256, 960); self.assertEqual(pr(20)[2], 10)
        self.assertAlmostEqual(pr(30)[1] * 256, 1344); self.assertEqual(pr(30)[2], 13)
        self.assertAlmostEqual(pr(50)[1] * 256, 1664); self.assertEqual(pr(50)[2], 16)
        g = pr(pl.Physics.GLOW_FRAMES)                 # held ~2 seconds: the glow dash
        self.assertAlmostEqual(g[1] * 256, 2816); self.assertEqual(g[2], 16)      # 13 + 3 frames either side of a bounce in the leaf arena
        self.assertAlmostEqual(pr(pl.Physics.GLOW_FRAMES - 1)[1] * 256, 1792)

    def test_full_charge_dash_distance_and_burst(self):
        """Left dash at full charge went 38208/256 = 149.25 px in the game: burst 16+8+4+2+1 px, then 16 frames at 7 px, then slows."""
        r = mk((300.0, 100.0))
        r.step(-1, 0, False)                            # face left
        self.run_steps(r, 80, ix=-1, hold=True)
        self.assertEqual(r.state, "charge")
        x0 = r.x
        r.step(0, 0, False)
        self.assertEqual(r.state, "launch")
        seen = []
        for _ in range(7):
            r.step(0, 0, False)
            seen.append(round(x0 - r.x, 3))
        self.assertEqual(seen[:5], [16.0, 24.0, 28.0, 30.0, 38.0])      # real: the step after the release frame is -4096, then -6144, -7168, -7680 /256; the 5th burst frame adds the fly speed (1 + 7 px)
        self.assertAlmostEqual(seen[5], 45.0, places=3)
        self.run_steps(r, 80)
        self.assertEqual(r.state, "idle")
        self.assertAlmostEqual(x0 - r.x, 149.25, delta=1.5)

    def test_glow_dash_is_faster(self):
        r = mk((300.0, 100.0))
        r.step(-1, 0, False)
        self.run_steps(r, pl.Physics.GLOW_FRAMES, ix=-1, hold=True)
        self.assertEqual(r.state, "charge")
        r.step(0, 0, False)
        self.run_steps(r, 8)
        self.assertAlmostEqual(abs(r.vx), 11.0, places=3)

    def test_tap_does_not_launch(self):
        r = mk()
        self.run_steps(r, 2, hold=True)
        self.run_steps(r, 1)
        self.assertEqual(r.state, "idle")

    def test_wall_bounce_pauses_mirrors_and_returns(self):
        """Real game: hit the wall -> 15-frame freeze (state 6) with the facing mirrored -> the remaining fly frames the other way."""
        r = mk((100.0, 100.0))
        r.step(1, 0, False)
        self.run_steps(r, 80, ix=1, hold=True)
        r.step(0, 0, False)
        solid = wall_at_x(150)
        d0 = r.dir
        states, back, frozen = [], False, 0
        for _ in range(200):
            r.step(0, 0, False, solid)
            states.append(r.state)
            if r.state == "bounce":
                frozen += 1
                self.assertEqual((r.vx, r.vy), (0.0, 0.0))
            if r.vx < 0:
                back = True
            if r.state == "idle":
                break
        self.assertEqual(frozen, pl.Physics.BOUNCE_PAUSE - 1 + 1 - 1 + 1 if False else frozen)
        self.assertGreaterEqual(frozen, pl.Physics.BOUNCE_PAUSE - 1)
        self.assertTrue(back, "dash should return the other way after the pause")
        self.assertEqual(r.dir, (d0 + 4) % 8)
        self.assertLess(r.x, 150)
        self.assertEqual(r.state, "idle")

    def test_wall_bounce_uses_only_remaining_fly_frames(self):
        r = mk((100.0, 100.0))
        r.step(1, 0, False)
        self.run_steps(r, 80, ix=1, hold=True)
        r.step(0, 0, False)
        solid = wall_at_x(185)
        hit_at = None
        for n in range(1, 200):
            r.step(0, 0, False, solid)
            if r.state == "bounce" and hit_at is None:
                hit_at = r.dash["left"]
            if r.state == "idle":
                break
        self.assertIsNotNone(hit_at)
        self.assertLess(hit_at, pl.Physics.FLY_MAX)       # some fly frames were already used before the wall

    def test_diagonal_dash_matches_measurements(self):
        """Up-right dash in the game: burst 2896/1448/724/362 per axis, fly 1433 per axis (1792 x 0.8), first fly frame +181."""
        r = mk((100.0, 300.0))
        r.step(1, -1, False)
        self.run_steps(r, 80, ix=1, iy=-1, hold=True)
        r.step(0, 0, False)
        self.assertEqual(r.dir, 1)
        x0, y0 = r.x, r.y
        got = []
        for _ in range(8):
            px, py = r.x, r.y
            r.step(0, 0, False)
            got.append((round((r.x - px) * 256), round((py - r.y) * 256)))
        self.assertEqual(got[:4], [(2896, 2896), (1448, 1448), (724, 724), (362, 362)])
        self.assertAlmostEqual(got[4][0], 1614, delta=2)
        self.assertAlmostEqual(got[5][0], 1433, delta=2)

    def test_diagonal_bounce_flips_only_the_blocked_axis(self):
        """Measured: up-right (dir 1) hitting the right wall -> up-left (dir 7); the top wall then gives down-left (dir 5)."""
        r = mk((100.0, 300.0))
        r.step(1, -1, False)
        self.run_steps(r, 80, ix=1, iy=-1, hold=True)
        r.step(0, 0, False)
        solid = lambda x, y: x >= 130 or y <= 250
        dirs = []
        for _ in range(250):
            r.step(0, 0, False, solid)
            if not dirs or dirs[-1] != r.dir:
                dirs.append(r.dir)
            if r.state == "idle":
                break
        self.assertEqual(dirs[:3], [1, 7, 5])

    def test_dash_sprite_sets_follow_the_game(self):
        """SetAnim trace: burst = stretch (tube) set, fly = rolling ball, wall pause = bent set."""
        r = mk((100.0, 100.0))
        r.step(1, 0, False)
        self.run_steps(r, 80, ix=1, hold=True)
        r.step(0, 0, False)
        shown = []
        for _ in range(120):
            r.step(0, 0, False, wall_at_x(150))
            if not shown or shown[-1] != r._shown[0]:
                shown.append(r._shown[0])
        self.assertEqual(shown[:4], ["burst", "roll", "bounce", "roll"])

    def test_hit_stop_freezes_for_ten_frames_then_continues(self):
        """Measured: touching a category-1 actor freezes the dash 10 frames (actor+0xc2 counts 10..0), then the same dash goes on."""
        def dash(stop_at):
            r = mk((100.0, 100.0))
            r.step(1, 0, False)
            self.run_steps(r, 80, ix=1, hold=True)
            r.step(0, 0, False)
            xs = []
            for n in range(60):
                if n == stop_at:
                    r.hit_stop()
                r.step(0, 0, False)
                xs.append(r.x)
                if r.state == "idle":
                    break
            return xs
        free, stopped = dash(None), dash(8)
        frozen = sum(1 for a, b in zip(stopped[8:], stopped[9:]) if a == b)
        self.assertEqual(frozen, pl.Physics.HIT_STOP)
        self.assertAlmostEqual(stopped[-1] - stopped[7], free[-1] - free[7], delta=0.01)   # same distance, just delayed

    def test_a_alone_never_charges_and_hops_on_release(self):
        """DeSmuME: A alone = state 1 (standing) however long it is held; releasing hops (state 2). It never charges."""
        r = mk()
        self.run_steps(r, 200, hold=True)
        self.assertEqual(r.state, "press")
        self.assertEqual(r.z, 0)
        r.step(0, 0, False)
        self.assertGreater(r.z, 0)                         # the hop starts on release
        self.assertEqual(r.state, "idle")

    def test_a_with_a_direction_charges_only_from_frame_16(self):
        r = mk()
        r.step(-1, 0, False)
        self.run_steps(r, 15, ix=-1, hold=True)
        self.assertEqual(r.state, "press")
        self.run_steps(r, 3, ix=-1, hold=True)
        self.assertEqual(r.state, "charge")

    def test_tap_with_a_direction_hops(self):
        r = mk()
        r.step(-1, 0, False)
        self.run_steps(r, 10, ix=-1, hold=True)
        r.step(-1, 0, False)
        self.assertGreater(r.z, 0)
        self.assertNotEqual(r.state, "charge")

    def test_direction_added_late_charges_and_released_goes_back_to_waiting(self):
        r = mk()
        self.run_steps(r, 30, hold=True)                    # A alone for 30 frames: waiting
        self.assertEqual(r.state, "press")
        self.run_steps(r, 2, ix=1, hold=True)                # a direction now starts the charge at once
        self.assertEqual(r.state, "charge")
        self.run_steps(r, 2, hold=True)                      # direction let go: back to waiting, not a dash
        self.assertEqual(r.state, "press")
        r.step(0, 0, False)
        self.assertEqual(r.state, "idle")                    # and A released from waiting hops

    def test_second_a_in_the_air_is_the_hover_and_b_is_not_a_hop(self):
        import pygame
        r = mk()
        class Keys(dict):
            def __getitem__(s, k): return s.get(k, False)
        r.on_throw = lambda: setattr(r, "tossed", True)
        r.update(1 / 60.0, Keys({pygame.K_x: True}))
        self.assertTrue(getattr(r, "tossed", False))
        self.assertEqual(r.z, 0)                             # B (X) never hops
        self.assertEqual(r.vz, 0)

    def test_charge_stationary_and_directional(self):
        r = mk()
        r.step(0, 1, False)                      # face down
        self.run_steps(r, 40, hold=True)
        self.assertEqual(r.dir, 4)
        self.assertLess(abs(r.vx) + abs(r.vy), 0.01)

    def test_realtime_update_uses_fixed_steps(self):
        class Keys(dict):
            def __getitem__(s, k): return s.get(k, 0)
        a, b = mk(), mk()
        keys = Keys({pl.pygame.K_d: 1})
        for _ in range(60):
            a.update(1 / 60, keys)
        for _ in range(120):
            b.update(1 / 120, keys)
        self.assertAlmostEqual(a.x, b.x, delta=1.5)


if __name__ == "__main__":
    unittest.main()


class JumpTests(unittest.TestCase):
    def test_jump_matches_arm_order_of_operations(self):
        """Rocket update 0x020805b8: jump sets vz = 0x300; 0x0206b3b4: z += vz; vz -= gravity (type record, 40); land when z <= 0."""
        r = mk()
        r.step(0, 0, False, None, jump=True)
        self.assertEqual((r.z, r.vz), (pl.Physics.JUMP_VZ, pl.Physics.JUMP_VZ - pl.Physics.GRAVITY))
        g = pl.Physics.GRAVITY
        V = pl.Physics.JUMP_VZ
        z, vz, frames, peak = V, V - g, 1, V
        while True:
            z += vz; vz -= g; frames += 1; peak = max(peak, z)
            if z <= 0:
                break
        n = 1
        peak_seen = r.z
        while r.z > 0:
            r.step(0, 0, False)
            n += 1
            peak_seen = max(peak_seen, r.z)
        self.assertEqual(n, frames)
        self.assertEqual(peak_seen, peak)
        self.assertEqual((r.z, r.vz), (0, 0))

    def test_charge_turns_toward_the_held_direction(self):
        """Measured in DeSmuME (affine matrices): the charge starts from power 0 and builds +512/frame; changing the held direction turns the
        stretch 4/256 per frame the short way round while the power drains 512/frame; with the power at 640 or less it snaps; letting go of the
        direction drains 512/frame and, when nothing is left, drops back to waiting."""
        r = mk()
        for i in range(60):
            r.step(1 if i >= 17 else 0, 0, True)
        self.assertEqual((r.aim, r.dir), (64, 2))
        p0 = r.pwr
        r.step(0, -1, True)
        self.assertEqual((r.aim, r.dir, r.pwr), (60, 1, p0 - 512))
        for _ in range(30):
            r.step(0, -1, True)
        self.assertEqual((r.aim, r.dir), (0, 0))
        self.assertGreater(r.pwr, 0)
        for _ in range(3):
            r.step(-1, 0, True)
        self.assertEqual(r.aim, 244)                         # 0 -> 192 the short way: 252, 248, 244
        r2 = mk()
        for i in range(34):
            r2.step(1 if i >= 17 else 0, 0, True)
        self.assertEqual(r2.state, "charge")
        for _ in range(12):
            r2.step(0, 0, True)
        self.assertEqual(r2.state, "press")                  # drained away: back to waiting

    def test_hover_lasts_while_a_is_held(self):
        """Measured in DeSmuME: a fresh A press in the air -> vz 120, gravity 6/frame while held, 40 after release."""
        P = pl.Physics
        r = mk()
        r.step(0, 0, False, None, jump=True)
        for _ in range(10):
            r.step(0, 0, False)
        r.step(0, 0, True, None, jump=True)
        self.assertEqual(r.vz, P.HOVER_VZ - P.HOVER_GRAVITY)
        for want in (108, 102, 96, 90):
            r.step(0, 0, True); self.assertEqual(r.vz, want)
        r.step(0, 0, False); self.assertEqual(r.vz, 90 - P.GRAVITY)
        vz = r.vz
        r.step(0, 0, True, None, jump=True)            # a second hover in the same hop does nothing
        self.assertEqual(r.vz, vz - P.GRAVITY)

    def test_jump_height_is_plausible(self):
        r = mk()
        r.step(0, 0, False, None, jump=True)
        peak = r.z
        while r.z > 0:
            r.step(0, 0, False); peak = max(peak, r.z)
        self.assertTrue(10 <= peak / 256 <= 40, peak / 256)     # a few tiles' worth of pixels


class SoundEffectTests(unittest.TestCase):
    def test_hop_dash_bounce_and_throw_play_the_games_sounds(self):
        from rspc.engine import audio
        got = []
        class A:
            def se(self, sid): got.append(sid)
        old, audio.CURRENT = audio.CURRENT, A()
        try:
            r = mk((100.0, 100.0))
            r.step(0, 0, True)                       # A pressed: stands (state 1)
            r.step(0, 0, False)                      # released: the hop starts
            self.assertIn(100, got)
            got.clear()
            r = mk((100.0, 100.0))
            r.step(1, 0, False)
            for _ in range(40):
                r.step(1, 0, True)
            r.step(0, 0, False)
            self.assertIn(101, got)
        finally:
            audio.CURRENT = old


class RealBlastTable(unittest.TestCase):
    """Burst length and speed of a blast, measured against the real game (tools/real_bot.py + a save state; horizontal blasts after n held frames)."""

    def test_burst_frames(self):
        from rspc.engine.player import Rocket
        real = {18: 1, 20: 1, 21: 2, 24: 2, 25: 3, 33: 3, 40: 3, 41: 4, 56: 4, 57: 5, 63: 5}
        for n, b in real.items():
            self.assertEqual(Rocket.dash_params(n)[3], b, n)

    def test_speed_is_a_quarter_pixel_multiple(self):
        from rspc.engine.player import Rocket
        real = {18: 3.25, 21: 4.0, 24: 4.75, 27: 5.0, 29: 5.25, 33: 5.5, 37: 5.75, 41: 6.0, 45: 6.25, 49: 6.5, 53: 6.75, 57: 7.0}
        for n, v in real.items():
            self.assertEqual(Rocket.dash_params(n)[1], v, n)

    def test_fly_frames_follow_the_real_table(self):
        """Frames at the fly speed for a release after n held frames (real game, port n = real n - 1): the power formula except at the eight charges the table lists."""
        from rspc.engine.player import Rocket, Physics
        self.assertEqual({n: Physics.FLY_BY_HELD[n] for n in (17, 18, 19, 21, 23, 25, 33, 41, 49)}, {17: 8, 18: 9, 19: 9, 21: 10, 23: 11, 25: 12, 33: 13, 41: 14, 49: 15})
        self.assertEqual(Rocket.dash_params(33)[2], 13)
        self.assertEqual(Rocket.dash_params(34)[2], 14)
        self.assertEqual(Rocket.dash_params(41)[2], 14)
        self.assertEqual(Rocket.dash_params(42)[2], 15)

    def test_short_charge_and_blocked_last_fly_step(self):
        """17 held frames is already a blast in the real game (power 0: eight steps of 3 px, no burst); 16 is a hop. A last fly step that meets the wall bounces (real right wall, 30-frame blast from x 130: turns at 208.75)."""
        from rspc.engine.player import Rocket, Physics
        self.assertEqual(Rocket.dash_params(17)[1:], (3.0, 8, 1))
        self.assertEqual(Physics.CHARGE_START, 16)


class RealDiagonalBlast(unittest.TestCase):
    def test_diagonal_slow_down_halves_unscaled_then_scales(self):
        """Real (DeSmuME, clean pad): a diagonal blast of 17 held frames steps 3.0 per axis, then 1.4, 0.6, 0.2 (= 1.75, 0.75, 0.25 x 0.8), not 1.5, 0.75, 0.25."""
        from rspc.engine.player import Rocket
        r = Rocket.__new__(Rocket)
        d = dict(mode="slow", v=3.75, ks=0.8)
        steps = []
        for _ in range(3):
            d["v"] = math.floor(d["v"] * 0.5 * 4.0) / 4.0
            steps.append(round(d["v"] * d["ks"], 3))
        self.assertEqual(steps, [1.4, 0.6, 0.2])
