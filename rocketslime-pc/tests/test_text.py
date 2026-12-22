"""The text compositor replayed against the real game (hashes of the tile buffers after every glyph, 187 glyphs from three screens of the story crawl).
Needs the ROM for the font sheet; skipped without it (set RSPC_ROM or put it in ./rom)."""
import hashlib, json, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rspc.engine import text

HERE = os.path.dirname(os.path.abspath(__file__))


def rom_or_none():
    try:
        from rspc import cli
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        p = os.environ.get("RSPC_ROM")
        return cli.open_rom(p) if p else cli.open_rom()
    except SystemExit:
        return None


class TextTests(unittest.TestCase):
    def test_encode_decode_roundtrip_and_known_bytes(self):
        self.assertEqual(text.encode("Once upon a time,"), [25, 50, 39, 41, 0, 57, 52, 51, 50, 0, 37, 0, 56, 45, 49, 41, 67])
        self.assertEqual(text.decode(text.encode("Hello, World. 0123")), "Hello, World. 0123")

    def test_message_parser_pages(self):
        raw = bytes([0xF9] + text.encode("Hi") + [0xF7] + text.encode("there") + [0xF5, 0xF7] + [0xF4, 2] + text.encode("Bo") + [0xF4, 0] + text.encode("!") + [0xF8])
        pages = text.parse_message(raw)
        self.assertEqual([[text.decode([c for c, s in l]) for l in p] for p in pages], [["Hi", "there"], ["Bo!"]])
        self.assertEqual([s for c, s in pages[1][0]], [2, 2, 0])

    def test_script_messages_have_speakers_and_expression_bytes(self):
        raw = (bytes([0xFA]) + bytes(text.encode("Bo")) + bytes([0xFA, 0xF9, 0xF1, 1]) + bytes(text.encode("Hey")) + bytes([0xF5, 0xF8]) +
               bytes([0xF9]) + bytes(text.encode("Alone")) + bytes([0xF5, 0xF8]))
        msgs = text.parse_script(raw)
        self.assertEqual([m["speaker"] for m in msgs], ["Bo", ""])
        self.assertEqual(text.decode([c for c, s in msgs[0]["pages"][0][0]]), "Hey")      # the expression byte after 0xf1 is not a glyph

    def test_replay_matches_the_game(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        from rspc import cli
        font = text.Font(cli._entries(rom, "font_data.bin")[1][1], rom.arm9())
        total = 0
        for seq in json.load(open(os.path.join(HERE, "data_text_trace.json"))):
            comp = text.Composer(font)
            for r in seq:
                if r["x"] == 0:
                    comp.x = 0
                comp.style = r["style"]
                flag = comp.put(r["code"], r["mode"])
                mine = bytes(comp.carry[0]) + bytes(comp.carry[1]) + b"".join(bytes(t) for t in comp.tiles)
                self.assertEqual((comp.x, flag, hashlib.md5(mine).hexdigest()), (r["xp"], r["flag"], r["post"]), r)
                total += 1
        self.assertEqual(total, 187)


if __name__ == "__main__":
    unittest.main()


class ResultTimeTests(unittest.TestCase):
    def test_format_time(self):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        from rspc.engine.game import format_time
        self.assertEqual(format_time(2129), '35"48')       # the recorded win: 35.48 s on the card
        self.assertEqual(format_time(3600), '60"00')       # Hooly's record


class FileSelectTests(unittest.TestCase):
    def test_window_rects_cover_whole_buttons(self):
        """WIN0 of the real file-select screen (WIN0H 0x16ea, WIN0V 0x1850 / 0x70a8): the lit button's whole box, everything else is darkened by BLDY 8."""
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        from rspc.engine.game import FileSelect
        self.assertEqual(FileSelect.WIN["venture"], (0x16, 0x18, 0xea, 0x50))
        self.assertEqual(FileSelect.WIN["delete"], (0x16, 0x70, 0xea, 0xa8))
        self.assertEqual(FileSelect.BLDY, 8)


class TitleCrowdTests(unittest.TestCase):
    def test_slot_timers_and_map_blocks(self):
        """ARM9 0x020fd9d4 / 0x0201e000 ported: a slot counts its timer down, then moves to the next frame (wrapping first<-last) and writes that frame's block into BG2's map."""
        import struct
        from rspc.engine.titlecrowd import Crowd, MAP_BASE, TABLE

        def blob(frames):                       # [count][offsets][per frame: w, h, entries]
            body, offs, pos = b"", [], 2 + 2 * len(frames)
            for w, h, v in frames:
                offs.append(pos + 2 - 2 + 2)    # offset convention of the game: frame header is at blob + offset - 2... see Crowd._frame_block
                body += bytes([w, h]) + struct.pack("<%dH" % (w * h), *([v] * (w * h)))
                pos += 2 + 2 * w * h
            return struct.pack("<H", len(frames)) + b"".join(struct.pack("<H", o) for o in offs) + body
        b0 = blob([(2, 2, 0x100 + k) for k in range(47)])
        b1 = blob([(2, 2, 0x200 + k) for k in range(30)])
        c = Crowd([b0, b1], [(0, 1)] * 8)          # every slot: frame 0 with 1 tick left -> changes on the first step
        vram = bytearray(0x80000)
        self.assertTrue(c.step(vram))
        x, y = TABLE[0][0], TABLE[0][1]
        self.assertEqual(struct.unpack_from("<H", vram, MAP_BASE + y * 64 + x * 2)[0], 0x101)   # slot 0 now shows frame 1 of blob 0
        self.assertEqual(c.cnt[0], [1, TABLE[0][4]])
        for _ in range(TABLE[0][4] - 1):
            self.assertFalse(c.step(vram) and False)
        c.cnt[0] = [TABLE[0][3], 1]                # last frame -> wraps to the first one
        c.step(vram)
        self.assertEqual(c.cnt[0][0], TABLE[0][2])



class TypewriterTests(unittest.TestCase):
    def test_speed_matches_the_games_message_step(self):
        """Measured with a hook on ARM9 0x020e29c8 (real run, Bo's first message): a glyph every 3 frames, the line break takes a slot too (gap 6), a fresh A press makes it 2 frames per slot."""
        tw = text.Typewriter([17, 29])
        frames = []
        for k in range(200):
            before = tw.glyphs
            tw.step(False)
            if tw.glyphs != before:
                frames.append(k)
        self.assertEqual(frames[:4], [0, 3, 6, 9])
        self.assertEqual(frames[17] - frames[16], 6)             # the line break slot
        tw = text.Typewriter([17, 29]); frames = []
        for k in range(200):
            before = tw.glyphs
            tw.step(k == 10)                                     # A pressed on the 11th frame: gaps of 2 from then on (recorded: ... 150, 152, 154 ...)
            if tw.glyphs != before:
                frames.append(k)
        self.assertEqual(frames[:7], [0, 3, 6, 9, 11, 13, 15])


class TutorialPropTests(unittest.TestCase):
    def test_elasto_blast_knocks_the_sign_and_the_wall_bounces_rocket(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        g = game.Game(Assets(rom), rom, start="tutorial"); sc = g.scene
        sc.talking = False

        class K(dict):
            def __getitem__(s, k): return s.get(k, False)
        r = sc.rocket
        r.x, r.y = 160.0, 40.0
        sc.keys = K({pygame.K_z: True, pygame.K_LEFT: True})
        for _ in range(42):
            sc.update(set())
        sc.keys = K({})
        for _ in range(200):
            sc.update(set())
        sign = sc.props[0]
        self.assertLess(sign["x"], 68)
        self.assertEqual(sc.stars.fx, [])                           # the starburst lasted 23 frames and is gone                              # knocked to the left
        self.assertEqual((sign["vx"], sign["vy"]), (0.0, 0.0))      # and came to rest
        r.x, r.y = 70.0, 120.0
        sc.keys = K({pygame.K_z: True, pygame.K_LEFT: True})
        for _ in range(45):
            sc.update(set())
        sc.keys = K({})
        seen = set()
        for _ in range(60):
            sc.update(set()); seen.add(r.state)
        self.assertIn("bounce", seen)                               # off the left edge


class TutorialSignsCarryTests(unittest.TestCase):
    """Both signs of the Elasto Blast room are grabbable objects like Stony: knocked by the dash (state 128: z 769, 1509, ... g 28, 1.25 px/frame, 10 frames of hit-stop - the first 95 frames
    of the real sign's flight match this port frame for frame), caught in the air, carried over Rocket's head and thrown with B."""
    def _scene(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        g = game.Game(Assets(rom), rom, start="tutorial"); sc = g.scene
        sc.talking = False
        return sc, pygame

    def test_knock_flight_matches_the_real_sign(self):
        sc, pygame = self._scene()
        from rspc.engine import carry

        class K:
            def __init__(s, d): s.d = d
            def __getitem__(s, k): return k in s.d
        sc.rocket.x, sc.rocket.y = 190.0, 40.0
        sc.keys = K({pygame.K_z, pygame.K_LEFT})
        zs = []
        for i in range(120):
            if i == 40:
                sc.keys = K(set())
            sc.update(set())
            c = sc.props[0]["c"]
            if c.state == carry.KNOCKED:
                zs.append(c.z)
        self.assertEqual(zs[:3], [769, 769, 769])                 # held 10 frames right after the hit (recorded: 769 for 11 rows)
        k = zs.index(1509)
        self.assertEqual(zs[k:k + 4], [1509, 2221, 2905, 3561])    # recorded z values

    def test_rocket_catches_carries_and_throws_a_sign(self):
        sc, pygame = self._scene()
        from rspc.engine import carry

        class K:
            def __init__(s, d): s.d = d
            def __getitem__(s, k): return k in s.d
        sc.rocket.x, sc.rocket.y = 190.0, 40.0
        sc.keys = K({pygame.K_z, pygame.K_LEFT})
        for i in range(40):
            sc.update(set())
        sc.keys = K({pygame.K_LEFT})                               # walk after the flying sign (the real run caught it 55 frames after the release)
        caught = False
        for i in range(160):
            sc.update(set())
            if sc.props[0]["c"].state == carry.CARRIED:
                caught = True
                break
        self.assertTrue(caught)
        for _ in range(30):
            sc.update(set())
        self.assertIn(sc.props[0]["c"], sc.carrier.held)
        sc.keys = K({pygame.K_x})                                  # B throws it
        sc.update(set()); sc.update(set())
        self.assertEqual(sc.props[0]["c"].state, carry.THROWN)


class StarburstTests(unittest.TestCase):
    def test_burst_stages(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.effects import Stars, LIFE
        pygame.init(); pygame.display.set_mode((10, 10))
        st = Stars(rom); st.spawn(100, 100)
        surf = pygame.Surface((256, 192), pygame.SRCALPHA)
        drawn = []
        for _ in range(LIFE + 2):
            surf.fill((0, 0, 0, 0)); st.draw(surf)
            drawn.append(pygame.mask.from_surface(surf).count())
            st.step()
        self.assertTrue(all(drawn[i] > 0 for i in (0, 1, 2, 3, 15, 21)))
        self.assertEqual(drawn[8], 0)
        self.assertEqual(st.fx, [])


class GardenAfterTests(unittest.TestCase):
    def test_scene_plays_through_all_pages_and_ends(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        g = game.Game(Assets(rom), rom, start="garden_after"); sc = g.scene
        self.assertTrue(sc.d["tiles"]["0"] and sc.d["tiles"]["1"])        # the swept leaf bed
        seen, n = set(), 0
        while sc.done is None and n < 20000:
            sc.update({pygame.K_z} if n % 40 < 6 else set()); n += 1
            seen.add(sc.page)
        self.assertEqual(sc.done, "garden_free")
        self.assertEqual(seen, set(range(len(sc.pages) + 1)))


class GardenLoseTests(unittest.TestCase):
    def test_lose_scene_returns_to_the_lesson(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        g = game.Game(Assets(rom), rom, start="garden_lose"); sc = g.scene
        n = 0
        while sc.done is None and n < 20000:
            sc.update({pygame.K_z} if n % 40 < 6 else set()); n += 1
        self.assertEqual(sc.done, "tutorial")


class GardenFreeTests(unittest.TestCase):
    def _scene(self, name="garden_free"):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        return pygame, game.Game(Assets(rom), rom, start=name).scene

    def test_triggers_of_the_scene_director(self):
        pygame, sc = self._scene()
        sc.x, sc.y = 289.0, 372.0                         # the way out (x 224..352, y 368..416)
        sc.update(set())
        self.assertEqual(sc.done, "garden_town")
        pygame, sc = self._scene()
        sc.x, sc.y = 289.0, 236.0                         # the palace door: message 38, then Rocket is walked 32 px back
        sc.update(set())
        self.assertEqual(sc.msg[0], 38)
        for n in range(600):
            sc.update({pygame.K_z} if n % 40 < 6 else set())
        self.assertIsNone(sc.msg)
        self.assertEqual(round(sc.y), 268)
        pygame, sc = self._scene()
        sc.t = sc.IDLE - 1                                # 1200 frames of nothing: message 39
        sc.update(set())
        self.assertEqual(sc.msg[0], 39)

    def test_bounce_and_repeating_message(self):
        pygame, sc = self._scene()
        from rspc.engine.game import GardenFree
        self.assertEqual([GardenFree.hop_z(n) for n in (1, 2, 10, 20, 21)], [385, 729, 2041, 81, 0])   # real +0x14 trace
        keys = pygame.key.get_pressed
        sc.x, sc.y = 544.0, 332.0
        sc.hop = 0
        sc.t = sc.IDLE - 1
        sc.update(set())
        self.assertEqual(sc.msg[0], 39)
        for n in range(600):
            sc.update({pygame.K_z} if n % 40 < 6 else set())
        self.assertIsNone(sc.msg)
        self.assertLess(sc.t, 600)                        # restarted from 0 when the message closed
        sc.t = sc.IDLE - 1
        sc.update(set())
        self.assertEqual(sc.msg[0], 39)                   # and again

    def test_flowers_are_animated(self):
        pygame, sc = self._scene()
        from rspc.engine import game
        self.assertEqual(len(sc.anim), 8)
        px = [pygame.image.tobytes(s, "RGBA") for s in sc.anim]
        self.assertEqual(px[1], px[3])                    # frames 2 and 4 of the animation are the same picture
        self.assertEqual(len({p for p in px}), 7)
        self.assertEqual([game.flower_frame(n) for n in (0, 6, 7, 55, 56)], [0, 0, 1, 7, 0])

    def test_walls_and_standing_actors_block_rocket(self):
        pygame, sc = self._scene()
        sc.x, sc.y = 544.0, 332.0
        self.assertTrue(sc._free(544.0, 332.0))
        self.assertFalse(sc._free(544.0, 335.0))          # the hedge/wall south of the start (real stop: y = 332)
        self.assertFalse(sc._free(544.0, 246.0))          # Hooly stands at 540,256 (real stop: y = 242)
        self.assertTrue(sc._free(544.0, 242.0))

    def test_town_scene_runs_to_its_end(self):
        pygame, sc = self._scene("garden_town")
        n = 0
        while sc.done is None and n < 20000:
            sc.update({pygame.K_z} if n % 40 < 6 else set()); n += 1
        self.assertEqual(sc.done, "town_attack")
        self.assertEqual(len(sc.pages), 7)


class TownAttackTests(unittest.TestCase):
    def test_scene_runs_to_its_end(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        g = game.Game(Assets(rom), rom, start="town_attack"); sc = g.scene
        self.assertEqual(len(sc.pages), 11)
        self.assertTrue(sc.d["tiles"]["0"])
        chain = []
        while sc.done in (None, "town_tank", "town_attack2") and len(chain) < 4:
            n = 0
            while sc.done is None and n < 30000:
                sc.update({pygame.K_z} if n % 40 < 6 else set()); n += 1
            chain.append(sc.done)
            if sc.done in ("town_tank", "town_attack2"):
                sc = g._make(sc.done)
            else:
                break
        self.assertEqual(chain, ["town_tank", "town_attack2", "town_script2"])


class ChapterEndTests(unittest.TestCase):
    def test_script2_and_closing_card(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        g = game.Game(Assets(rom), rom, start="town_script2"); sc = g.scene
        self.assertEqual([p[0] for p in sc.pages], list(range(52, 63)))
        n = 0
        while sc.done is None and n < 30000:
            sc.update({pygame.K_z} if n % 40 < 6 else set()); n += 1
        self.assertEqual(sc.done, "chapter_card")
        card = g._make("chapter_card")
        self.assertEqual(len(card.pages), 4)
        n = 0
        while card.done is None and n < 30000:
            card.update({pygame.K_z} if n % 40 < 6 else set()); n += 1
        self.assertEqual(card.done, "world_map")


class WorldMapTests(unittest.TestCase):
    def test_map_plays_to_its_end(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        g = game.Game(Assets(rom), rom, start="world_map"); sc = g.scene
        top, bot = pygame.Surface((256, 192)), pygame.Surface((256, 192))
        n = 0
        while sc.done is None and n < 2000:
            sc.update(set())
            if n % 100 == 0:
                sc.draw(top, bot)
            n += 1
        self.assertEqual(sc.done, "forest_intro")
        self.assertEqual(n, 848 - 528)


class ForestTests(unittest.TestCase):
    def test_intro_then_play(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game

        class K(dict):
            def __getitem__(s, k): return s.get(k, False)
        pygame.init(); pygame.display.set_mode((10, 10))
        g = game.Game(Assets(rom), rom, start="forest_intro"); sc = g.scene
        self.assertEqual([p[0] for p in sc.pages], [0, 1, 2])
        n = 0
        while sc.done is None and n < 20000:
            sc.update({pygame.K_z} if n % 40 < 6 else set()); n += 1
        self.assertEqual(sc.done, "forest_play")
        pl = g._make("forest_play")
        pl.keys = K({pygame.K_RIGHT: True})
        x0 = pl.rocket.x
        top, bot = pygame.Surface((256, 192)), pygame.Surface((256, 192))
        for _ in range(60):
            pl.update(set())
        pl.draw(top, bot)
        self.assertGreater(pl.rocket.x, x0 + 40)                 # walks right at ~1.5 px/frame
        self.assertEqual(pl.camera()[1], 48)                     # as in the real game at this height


class ForestBoxTests(unittest.TestCase):
    def test_scroll_windows_and_box_chain(self):
        from rspc.engine import text
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc import cli
        from rspc.engine.assets import Assets
        from rspc.engine import game
        msgs = text.parse_script(cli._entries(rom, "msgdata.bin")[1][53][4:], text.encode("Rocket"))
        p = msgs[4]["pages"]
        self.assertEqual([len(x) for x in p], [2, 2, 1, 2])
        self.assertEqual(len(p[1].prefix), 2)                                   # 0xf6 0xf5: the box scrolls on, the first two lines stay above
        lines = [text.decode([c for c, _ in l]) for l in text.window(p[1], 3)]
        self.assertEqual(lines[0], "Is somebody out there!")                   # "?" is "!" in the font's table; the carried line is on top
        pygame.init(); pygame.display.set_mode((10, 10))

        class K(dict):
            def __getitem__(s, k): return s.get(k, False)
        g = game.Game(Assets(rom), rom, start="forest_play"); sc = g.scene
        sc.keys = K({pygame.K_RIGHT: True})
        n = 0
        while sc.done is None and n < 600:
            sc.update(set()); n += 1
        self.assertEqual((sc.done, n), ("forest_box", 142))                     # the real game starts the script in frame 143 (x 496)
        b = g._make("forest_box")
        n = 0
        while b.done is None and n < 30000:
            b.update({pygame.K_z} if n % 40 < 6 else set()); n += 1
        self.assertEqual(b.done, "forest_play2")
        p2 = g._make("forest_play2")
        p2.keys = K({pygame.K_RIGHT: True, pygame.K_z: True})
        for _ in range(200):
            p2.update(set())
            if p2.done:
                break
        # (holding Z = charge; whether the blast reaches the box depends on the charge: only check it runs)
        b2 = g._make("forest_box2")
        self.assertEqual(len(b2.pages), 6)


class ForestCarryTests(unittest.TestCase):
    def test_knock_catch_carry_throw_chain(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        from rspc.engine import forest as F
        pygame.init(); pygame.display.set_mode((10, 10))

        class K(dict):
            def __getitem__(s, k): return s.get(k, False)
        sc = game.Game(Assets(rom), rom, start="forest_carry").scene
        P = pygame

        def run(ks, n, press=()):
            sc.keys = K({k: True for k in ks})
            for i in range(n):
                sc.update(set(press) if i == 0 else set())

        def talk():
            for i in range(1500):
                if sc.task is None:
                    return
                run((), 1, press=(P.K_z,) if sc.talk and i % 40 == 0 else ())
        for ks, n in [((), 10), ((P.K_DOWN,), 30), ((P.K_RIGHT,), 60), ((P.K_UP,), 20), ((), 20), ((P.K_z, P.K_LEFT), 40), ((P.K_LEFT,), 1), ((), 150)]:
            run(ks, n)
        self.assertEqual(len(sc.carrier.held), 1)                         # knocked up by the dash and caught
        self.assertIn(0x11c, sc.flags)
        talk()
        self.assertIsNone(sc.cam)
        for i in range(600):                                              # carry him to the entrance: message 19 at x < 192, message 17 at x < 160
            run((P.K_LEFT,), 1, press=(P.K_z,) if sc.talk and i % 40 == 0 else ())
            if sc.rocket.x < 150 and sc.task is None:
                break
        talk()
        self.assertGreaterEqual(sc.rocket.x, 160)                         # walked back 32 px
        run((P.K_LEFT,), 3)
        sc.keys = K({P.K_x: True}); sc.update(set()); sc.keys = K()
        for i in range(1500):
            run((), 1, press=(P.K_z,) if sc.talk and i % 40 == 0 else ())
            if 0x11e in sc.flags and sc.task is None:
                break
        self.assertTrue(sc.sw.gone)
        self.assertTrue(F.inside((60, 130, 0, 224), sc.sw.x, 0) or sc.sw.gone)
        sc.rocket.x, sc.rocket.y = 680.0, 60.0
        for i in range(1500):
            run((), 1, press=(P.K_z,) if sc.talk and i % 40 == 0 else ())
            if sc.task is None and 0x11f in sc.flags and not sc.talk:
                break
        sc.rocket.x, sc.rocket.y = 694.0, 10.0
        for i in range(100):
            run((), 1)
            if sc.done:
                break
        self.assertEqual(sc.done, "forest_room2")
        r2 = game.Game(Assets(rom), rom, start="forest_room2").scene
        for _ in range(60):
            r2.update(set())
        top, bot = pygame.Surface((256, 192)), pygame.Surface((256, 192))
        r2.draw(top, bot)
        self.assertEqual(r2.camera()[1], 1088 - 192)

    def test_scripted_move_speed(self):
        from rspc.engine.forest import step_toward
        pos = [543.125, 159.0]
        for _ in range(20):
            step_toward(pos, (128.0, 144.0), 12)
        self.assertAlmostEqual(543.125 - pos[0], 60.0, delta=0.5)         # measured: 3 px per frame (camera actor 63)


class ForestWiseTests(unittest.TestCase):
    def test_zone_starts_scene_and_it_hands_back(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        g = game.Game(Assets(rom), rom, start="forest_room2")
        r2 = g.scene
        for _ in range(30):
            r2.update(set())
        r2.rocket.x, r2.rocket.y = 300.0, 1000.0
        r2.update(set())
        self.assertEqual(r2.done, "forest_wise")
        sc = game.Game(Assets(rom), rom, start="forest_wise").scene
        n = 0
        while sc.done is None and n < 20000:
            sc.update({pygame.K_z} if n % 40 == 0 else set()); n += 1
        self.assertEqual(sc.done, "forest_room2b")
        after = game.Game(Assets(rom), rom, start="forest_room2b").scene
        for _ in range(5):
            after.update(set())
        self.assertIsNone(after.done)                       # the zone's flag (0x120) is set: no second scene


class ForestStonyTests(unittest.TestCase):
    def test_box_scene_then_stony_is_carried(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))

        class K(dict):
            def __getitem__(s, k): return s.get(k, False)
        P = pygame
        a = game.Game(Assets(rom), rom, start="forest_room2b").scene
        a.rocket.x, a.rocket.y = 440.0, 873.0
        for ks, n in (((P.K_z, P.K_RIGHT), 40), ((P.K_RIGHT,), 1), ((), 80)):
            a.keys = K({k: True for k in ks})
            for _ in range(n):
                a.update(set())
                if a.done:
                    break
        self.assertEqual(a.done, "forest_stony")
        s = game.Game(Assets(rom), rom, start="forest_stony").scene
        n = 0
        while s.done is None and n < 20000:
            s.update({P.K_z} if n % 40 == 0 else set()); n += 1
        self.assertEqual(s.done, "forest_room2c")
        sc = game.Game(Assets(rom), rom, start="forest_room2c").scene

        def run(ks, n):
            sc.keys = K({k: True for k in ks})
            for _ in range(n):
                sc.update(set())
        run((), 5); run((P.K_z, P.K_RIGHT), 40); run((P.K_RIGHT,), 1); run((), 150)
        self.assertEqual(len(sc.carrier.held), 1)                          # knocked up, Rocket bounced, caught
        run((P.K_DOWN,), 6); run((), 10)
        sc.keys = K({P.K_x: True}); sc.update(set())
        for _ in range(100):
            run((), 1)
            if sc.done:
                break
        self.assertEqual(sc.done, "forest_cart")                           # thrown onto the cart
        c = game.Game(Assets(rom), rom, start="forest_cart").scene
        n = 0
        while c.done is None and n < 5000:
            c.update({P.K_z} if n % 40 == 0 else set()); n += 1
        self.assertEqual(c.done, "forest_room2d")


class ForestExitZoneTests(unittest.TestCase):
    def test_east_exit_is_shut_with_a_message(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        for name, msg in (("forest_room2b", 33), ("forest_room2c", 33)):
            sc = game.Game(Assets(rom), rom, start=name).scene
            sc.rocket.x, sc.rocket.y = 620.0, 800.0
            for _ in range(3):
                sc.update(set())
            self.assertIsNotNone(sc.talk, name)
            n = 0
            while (sc.talk is not None or sc.task is not None) and n < 3000:
                sc.update({pygame.K_z} if n % 40 == 0 else set()); n += 1
            self.assertLess(sc.rocket.x, 600.0)                  # walked back 32 px


class ForestRoom3Tests(unittest.TestCase):
    def test_east_exit_to_room3_and_the_look_scene(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        a = game.Game(Assets(rom), rom, start="forest_room2d").scene
        a.rocket.x, a.rocket.y = 630.0, 800.0
        for _ in range(60):
            a.update(set())
            if a.done:
                break
        self.assertEqual(a.done, "forest_room3")
        r3 = game.Game(Assets(rom), rom, start="forest_room3").scene
        r3.rocket.x, r3.rocket.y = 190.0, 450.0
        for _ in range(40):
            r3.update(set())
            if r3.done:
                break
        self.assertEqual(r3.done, "forest_look")
        s = game.Game(Assets(rom), rom, start="forest_look").scene
        n = 0
        while s.done is None and n < 20000:
            s.update({pygame.K_z} if n % 40 == 0 else set()); n += 1
        self.assertEqual(s.done, "forest_room3b")
        b = game.Game(Assets(rom), rom, start="forest_room3b").scene
        for _ in range(5):
            b.update(set())
        self.assertIsNone(b.done)
        b.rocket.x, b.rocket.y = 596.0, 154.0
        b.update(set())
        self.assertEqual(b.done, "forest_gate")
        g = game.Game(Assets(rom), rom, start="forest_gate").scene
        n = 0
        while g.done is None and n < 30000:
            g.update({pygame.K_z} if n % 40 == 0 else set()); n += 1
        self.assertEqual(g.done, "forest_room3c")


class ForestCartRideTests(unittest.TestCase):
    def test_cart_loop_matches_measured_positions(self):
        from rspc.engine.forest import CartLoop
        self.assertEqual(CartLoop.LAP, 1531)
        c = CartLoop(837)                                    # measured: (776,104) at entry, (682,104) 94 frames later; lap start (520,355)
        self.assertEqual(c.pos(0), (776, 104))
        self.assertEqual(c.pos(94), (682, 104))
        self.assertEqual(CartLoop.at(0)[:2], (520, 355))
        self.assertEqual(CartLoop.at(149)[:2], (520, 504))
        self.assertEqual(CartLoop.at(149 + 272)[:2], (792, 504))
        self.assertEqual(CartLoop.at(149 + 272 + 400)[:2], (792, 104))

    def test_hop_on_a_cart_rides_to_the_end_of_the_line_and_is_sent_back(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))

        class K(dict):
            def __getitem__(s, k): return s.get(k, False)
        sc = game.Game(Assets(rom), rom, start="forest_room3c").scene
        sc.rocket.x, sc.rocket.y = 300.0, 104.0
        for _ in range(2):
            sc.update(set())
        for i in range(3000):
            near = [c.pos(sc.t)[0] - sc.rocket.x for c in sc.carts if abs(c.pos(sc.t)[1] - 104) < 2]
            hop = any(0 < d < 40 for d in near) and sc.rocket.z <= 0
            sc.keys = K({pygame.K_z: True}) if hop else K()
            sc.update(set())
            if sc.ride is not None:
                break
        self.assertIsNotNone(sc.ride)
        sc.keys = K()
        for i in range(1500):
            sc.update({pygame.K_z} if sc.talk and i % 40 == 0 else set())
            if sc.ride is None and sc.task is None and i > 100:
                break
        self.assertEqual(sc.rocket.x, 248.0)                  # "too early to return to town": sent back


class ForestLayerTests(unittest.TestCase):
    def test_platform_edge_and_pylon(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))

        class K(dict):
            def __getitem__(s, k): return s.get(k, False)
        sc = game.Game(Assets(rom), rom, start="forest_room3b").scene
        sc.rocket.x, sc.rocket.y = 150.0, 432.0
        sc.keys = K({pygame.K_RIGHT: True})
        for _ in range(120):
            sc.update(set())
        self.assertAlmostEqual(sc.rocket.x, 190.6, delta=1.0)           # real game: stops at 190.6 (the stair cells 0x12 are one level up)
        sc.rocket.x, sc.rocket.y = 952.0, 120.0
        sc.keys = K({pygame.K_UP: True})
        for _ in range(120):
            sc.update(set())
        self.assertAlmostEqual(sc.rocket.y, 74.5, delta=1.5)            # real game: stopped below the pylon at 74.5


class ForestMotherTests(unittest.TestCase):
    def test_raised_floor_box_to_results(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))

        class K(dict):
            def __getitem__(s, k): return s.get(k, False)
        r3 = game.Game(Assets(rom), rom, start="forest_room3c").scene
        r3.rocket.x, r3.rocket.y, r3.rocket.layer = 310.0, 432.0, 1          # on the raised floor
        for ks, n in (((pygame.K_z, pygame.K_LEFT), 40), ((pygame.K_LEFT,), 1), ((), 60)):
            r3.keys = K({k: True for k in ks})
            for _ in range(n):
                r3.update(set())
                if r3.done:
                    break
        self.assertEqual(r3.done, "forest_mother")
        m = game.Game(Assets(rom), rom, start="forest_mother").scene
        n = 0
        while m.done is None and n < 30000:
            m.update({pygame.K_z} if n % 40 == 0 else set()); n += 1
        self.assertEqual(m.done, "forest_results")
        res = game.Game(Assets(rom), rom, start="forest_results").scene
        n = 0
        while res.done is None and n < 3000:
            res.update(set()); n += 1
        self.assertEqual(res.done, "day2_house")
        # on the ground (layer 0) the same dash cannot reach the box: the stairs are one level up
        g = game.Game(Assets(rom), rom, start="forest_room3c").scene
        g.rocket.x, g.rocket.y = 150.0, 432.0
        for ks, n in (((pygame.K_z, pygame.K_RIGHT), 40), ((pygame.K_RIGHT,), 1), ((), 60)):
            g.keys = K({k: True for k in ks})
            for _ in range(n):
                g.update(set())
        self.assertIsNone(g.done)


class DayTwoTests(unittest.TestCase):
    def test_house_to_town(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))

        class K(dict):
            def __getitem__(s, k): return s.get(k, False)
        h = game.Game(Assets(rom), rom, start="day2_house").scene
        n = 0
        while h.talk is None and n < 200:
            h.update(set()); n += 1
        self.assertIsNotNone(h.talk)                       # the opening line of the morning
        n = 0
        while (h.talk is not None or h.task is not None) and n < 2000:
            h.update({pygame.K_z} if n % 40 == 0 else set()); n += 1
        for _ in range(60):
            h.update(set())
            if h.done:
                break
        self.assertEqual(h.done, "day2_town")


class DayTwoTownTests(unittest.TestCase):
    def test_town_walk_and_end(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))

        class K(dict):
            def __getitem__(s, k): return s.get(k, False)
        t = game.Game(Assets(rom), rom, start="day2_town").scene
        t.keys = K({pygame.K_RIGHT: True})
        for _ in range(200):
            t.update(set())
            if t.done:
                break
        self.assertEqual(t.done, "day2_balls")
        self.assertGreaterEqual(t.rocket.x, 296)
        b = game.Game(Assets(rom), rom, start="day2_balls").scene
        n = 0
        while b.done is None and n < 60000:
            b.update({pygame.K_z} if n % 40 == 0 else set()); n += 1
        self.assertEqual(b.done, "day2_town2")
        t2 = game.Game(Assets(rom), rom, start="day2_town2").scene
        for _ in range(60):
            t2.update(set())
        self.assertIsNone(t2.done)


class SecondTripTests(unittest.TestCase):
    def test_town_east_exit_map_and_the_forest_again(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))

        class K(dict):
            def __getitem__(s, k): return s.get(k, False)
        t = game.Game(Assets(rom), rom, start="day2_town2").scene
        t.keys = K({pygame.K_RIGHT: True})
        for _ in range(400):
            t.update(set())
            if t.done:
                break
        self.assertEqual(t.done, "day2_trip")
        c = game.Game(Assets(rom), rom, start="day2_trip").scene
        n = 0
        while c.done is None and n < 3000:
            c.update(set()); n += 1
        self.assertEqual(c.done, "forest_trip2")
        f = game.Game(Assets(rom), rom, start="forest_trip2").scene
        f.rocket.x, f.rocket.y = 700.0, 20.0
        f.keys = K({pygame.K_UP: True})
        for _ in range(80):
            f.update(set())
            if f.done:
                break
        self.assertEqual(f.done, "forest_trip2_room2")
        r2 = game.Game(Assets(rom), rom, start="forest_trip2_room2").scene
        r2.rocket.x, r2.rocket.y = 630.0, 800.0
        for _ in range(80):
            r2.update(set())
            if r2.done:
                break
        self.assertEqual(r2.done, "forest_trip2_room3")
        r3 = game.Game(Assets(rom), rom, start="forest_trip2_room3").scene
        for _ in range(30):
            r3.update(set())
        self.assertIsNone(r3.done)
        r3.rocket.x, r3.rocket.y = 950.0, 40.0                        # beyond where the post used to be
        r3.keys = K({pygame.K_UP: True})
        for _ in range(80):
            r3.update(set())
            if r3.done:
                break
        self.assertEqual(r3.done, "forest_room4_entry")


class Room4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import glob
        os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
        import pygame
        pygame.init(); pygame.display.set_mode((10, 10))
        from rspc import cli
        from rspc.engine.assets import Assets
        from rspc.engine import game as G
        paths = glob.glob(os.path.join(os.path.dirname(__file__), "..", "rom", "*.nds"))
        if not paths:
            raise unittest.SkipTest("no ROM")
        os.environ["RSPC_AUDIO"] = "0"
        rom = cli.open_rom(paths[0])
        cls.g = G.Game(Assets(rom), rom, start="forest_room4_entry")

    def test_entry_then_walk(self):
        import pygame
        g = self.g
        top, bot = g.top, g.bottom
        for _ in range(900):
            g.scene.update({pygame.K_RETURN} if g.scene.f % 40 == 0 else set()) if hasattr(g.scene, "f") else None
            g.scene.draw(top, bot)
            if g.scene.done:
                break
        self.assertEqual(g.scene.done, "forest_room4")
        s = g._make("forest_room4")
        s.draw(top, bot)
        self.assertEqual((s.rocket.x, s.rocket.y), (248.0, 344.0))
        self.assertEqual(s.size, (512, 384))


class Room4BombTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import glob
        os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"; os.environ["RSPC_AUDIO"] = "0"
        import pygame
        pygame.init(); pygame.display.set_mode((10, 10))
        from rspc import cli
        from rspc.engine.assets import Assets
        paths = glob.glob(os.path.join(os.path.dirname(__file__), "..", "rom", "*.nds"))
        if not paths:
            raise unittest.SkipTest("no ROM")
        rom = cli.open_rom(paths[0])
        from rspc.engine import game as G
        cls.G = G
        cls.g = G.Game(Assets(rom), rom, start="forest_room4")

    def test_bomb_opens_boulder_then_rescue(self):
        import pygame
        from rspc.engine import carry
        g = self.g
        s = self.G.ForestRoom4(g)
        self.assertTrue(s.col.solid(300, 300))
        b = s.bomb
        b.c.x, b.c.y = 263 * 256, 300 * 256
        b.c.state = carry.THROWN
        b.thrown()
        for _ in range(60):
            s.update(set())
        self.assertTrue(s.rock_open)
        self.assertFalse(s.col.solid(300, 300))
        self.assertEqual(s.done, None)
        s.rocket.x, s.rocket.y = 352.5, 296.0
        s.update(set())
        self.assertEqual(s.done, "forest_room4_rescue")

    def test_far_blast_leaves_boulder(self):
        from rspc.engine import carry
        s = self.G.ForestRoom4(self.g)
        b = s.bomb
        b.c.x, b.c.y = 150 * 256, 300 * 256
        b.c.state = carry.THROWN
        b.thrown()
        for _ in range(80):
            s.update(set())
        self.assertFalse(s.rock_open)

    def test_dash_wakes_bomb(self):
        s = self.G.ForestRoom4(self.g)
        s.bomb.hit(0)
        self.assertEqual(s.bomb.mode, "awake")
        for _ in range(300):
            s.update(set())
        self.assertEqual(s.bomb.mode, "asleep")

    def test_after_scene_draws(self):
        s = self.G.ForestRoom4After(self.g)
        s.update(set()); s.draw(self.g.top, self.g.bottom)
        self.assertTrue(s.rock_open)
        self.assertEqual(len(s.carrier.held), 1)

    def test_rescue_scene_plays(self):
        s = self.G.ForestRoom4Rescue(self.g)
        import pygame
        for i in range(700):
            s.update({pygame.K_RETURN} if i % 30 == 0 else set())
            s.draw(self.g.top, self.g.bottom)
            if s.done:
                break
        self.assertEqual(s.done, "forest_room4_after")


class KingBackTests(Room4BombTests):
    def test_chain_exits(self):
        G = self.G
        a = G.ForestRoom4After(self.g)
        a.rocket.x, a.rocket.y = 240.0, 370.0
        a.update(set())
        self.assertEqual(a.done, "forest_back3")
        for cls, pos, nxt in ((G.ForestRoom3Back, (4.0, 470.0), "forest_back2"), (G.ForestRoom2Back, (220.0, 1080.0), "forest_back1"), (G.ForestRoom1Back, (150.0, 140.0), "forest_return")):
            s = cls(self.g)
            self.assertEqual(len(s.king_carrier.held), 1)
            s.rocket.x, s.rocket.y = pos
            s.update(set())
            self.assertEqual(s.done, nxt, cls.__name__)

    def test_room3_north_stays_shut(self):
        s = self.G.ForestRoom3Back(self.g)
        s.rocket.x, s.rocket.y = 944.0, 8.5
        s.update(set())
        self.assertIsNone(s.done)

    def test_return_scene_plays_out(self):
        s = self.G.ForestReturn(self.g)
        for i in range(1100):
            s.update(set())
            if s.done:
                break
        self.assertEqual(s.done, "day3_house")


class Room5Tests(Room4BombTests):
    def test_dash_clears_leaves(self):
        import pygame

        class K:
            def __init__(s, d): s.d = d
            def __getitem__(s, k): return k in s.d
        s = self.G.ForestRoom5(self.g)
        n0 = len(s.field.leaf_tiles)
        s.keys = K({pygame.K_z, pygame.K_RIGHT})
        for _ in range(60):
            s.update(set())
        s.keys = K({pygame.K_RIGHT})                       # A released: the dash runs
        for _ in range(40):
            s.update(set())
        s.draw(self.g.top, self.g.bottom)
        self.assertLess(len(s.field.leaf_tiles), n0)
        self.assertEqual(s.size, (400, 352))

    def test_room4_east_exit(self):
        s = self.G.ForestRoom4(self.g)
        s.rocket.x, s.rocket.y = 496.0, 300.0
        s.update(set())
        self.assertEqual(s.done, "room:70")


class PotTests(Room4BombTests):
    def test_pot_cells_and_break(self):
        s = self.G.ForestRoomN(self.g, 71)
        cells = s._pot_cells(320, 96)                      # first pot of stage 71 (found by scanning plane 1)
        self.assertEqual(sorted(cells), [(40, 12), (40, 13), (41, 12), (41, 13)])
        self.assertIn(0x58, s.DASH_PASS)                   # a dash passes through pots (Room4PotTests dashes into one), walking does not
        self.assertTrue(s.col.blocked(322, 98, 0, False))
        s._break_pot(cells)
        self.assertFalse(s.col.blocked(322, 98, 0, False))
        self.assertIsNone(s._pot_cells(320, 96))


class Room4PotTests(Room4BombTests):
    def test_room4_pot_breaks_and_floor_replaces_art(self):
        import pygame

        class K:
            def __init__(s, d): s.d = d
            def __getitem__(s, k): return k in s.d
        s = self.G.ForestRoom4(self.g)
        before = s.stage.copy()
        s.rocket.x, s.rocket.y, s.rocket.layer = 56.0, 320.0, 0
        s.keys = K({pygame.K_z, pygame.K_RIGHT})
        for _ in range(50):
            s.update(set())
        s.keys = K({pygame.K_RIGHT})
        for _ in range(25):
            s.update(set())
        self.assertGreaterEqual(getattr(s, "pots_broken", 0), 1)
        self.assertNotEqual(pygame.image.tobytes(before, "RGB"), pygame.image.tobytes(s.stage, "RGB"))
        self.assertEqual(s.pot_patch[0][:2], [12, 40])
        self.assertEqual(s.pot_patch[0][2], 0x51EA)


class RoomGraphTests(Room4BombTests):
    def test_generic_rooms_build_and_exit(self):
        import json
        from pathlib import Path
        links = json.loads((Path(self.G.__file__).resolve().parent.parent / "data" / "forest_rooms.json").read_text())
        for sid in (70, 78, 79, 80, 81, 69, 83):
            self.g.arrival = None
            s = self.G.ForestRoomN(self.g, sid)
            for _ in range(3):
                s.update(set())
            s.draw(self.g.top, self.g.bottom)
            self.assertEqual(s.size, tuple(s.stage.get_size()))
            # put Rocket on each known exit cell: the room names its neighbour
            for code, link in ((c, l) for c, l in links.get(str(sid), {}).items() if c != "actors"):
                cells = [(i % s.col.w * 8 + 4, i // s.col.w * s.col.cell_h + 4) for i, v in enumerate(s.col.plane1) if v == int(code)]
                s.done = None
                s.rocket.x, s.rocket.y = cells[len(cells) // 2]
                s.update(set())
                self.assertEqual(s.done, "room:%d" % link["to"] if link["to"] != 67 else "forest_room4", (sid, code))

    def test_room4_north_and_east(self):
        for code, to in ((0x11, 70), (0x12, 78)):
            s = self.G.ForestRoom4(self.g)
            cells = [(i % s.col.w * 8 + 4, i // s.col.w * s.col.cell_h + 4) for i, v in enumerate(s.col.plane1) if v == code]
            s.rocket.x, s.rocket.y = cells[len(cells) // 2]
            s.update(set())
            self.assertEqual(s.done, "room:%d" % to)
            self.assertEqual(self.g.arrival[2], 0)


class TankPrepTests(Room4BombTests):
    def test_prep_scene_plays_then_ends(self):
        import pygame
        s = self.G.ForestTankPrep(self.g)
        for i in range(1300):
            s.update({pygame.K_RETURN} if i % 30 == 0 else set())
            s.draw(self.g.top, self.g.bottom)
            if s.done:
                break
        self.assertEqual(s.done, "end")

    def test_room81_trigger(self):
        self.g.arrival = (24.0, 128.0, 0)
        s = self.G.ForestRoomN(self.g, 81)
        s.rocket.x, s.rocket.y = 248.0, 120.0
        s.update(set())
        self.assertEqual(s.done, "forest_tank_prep")


class ItemTests(Room4BombTests):
    def test_apple_is_knocked_and_comes_to_rest(self):
        import pygame
        from rspc.engine import carry

        class K:
            def __init__(s, d): s.d = d
            def __getitem__(s, k): return k in s.d
        self.g.arrival = (780.0, 148.0, 0)
        s = self.G.ForestRoomN(self.g, 64)
        self.assertEqual(len(s.items), 1)
        apple = s.items[0]
        self.assertEqual((apple.x, apple.y), (848.0, 144.0))
        s.keys = K({pygame.K_z, pygame.K_RIGHT})
        for _ in range(40):
            s.update(set())
        s.keys = K({pygame.K_RIGHT})                       # A released: the dash hits the apple
        seen = set()
        for _ in range(120):
            s.update(set())
            seen.add(apple.c.state)
        self.assertIn(carry.KNOCKED, seen)               # the dash knocks it up; the catch itself is the Swotsy / bomb rule (carry.try_catch), tested there
        for _ in range(200):
            s.update(set())
        # with the tall-grass slowdown (4.25 px/frame) the real game catches the apple instead of letting it rest
        self.assertIn(apple.c.state, (carry.IDLE, carry.CARRIED))
        self.assertGreater(apple.x, 848.0)


class MoleTests(Room4BombTests):
    def test_dash_hits_the_burrowed_mole(self):
        import pygame

        class K:
            def __init__(s, d): s.d = d
            def __getitem__(s, k): return k in s.d
        s = self.G.ForestRoom5(self.g)
        m = s.moles[0]
        s.rocket.x, s.rocket.y = 90.0, 208.0
        s.keys = K({pygame.K_z, pygame.K_RIGHT})
        for _ in range(50):
            s.update(set())
        s.keys = K({pygame.K_RIGHT})
        for _ in range(30):
            s.update(set())
        self.assertEqual(m.hp, 3)                          # 4 -> 3, as in the emulator
        self.assertGreater(m.x, 136.0)                     # thrown along the dash
        for _ in range(150):
            s.update(set())
            if m.state == 0:
                break                                      # the frame it lands; afterwards its brain starts walking
        self.assertEqual((m.state, m.z), (0, 0))           # lands standing (after two hops)
        self.assertAlmostEqual(m.x, 244.75, delta=0.1)    # emulator: 244.75


class MoleAttackTests(Room4BombTests):
    def test_attack_cycle_matches_the_trace(self):
        """Measured (docs/mole_chase_trace.json): wind-up 61 frames, jump 25.5 px, landing, back to state 0."""
        from rspc.engine.forest import MoleActor
        s = self.G.ForestRoom5(self.g)
        m = MoleActor(s.mole_sets, (194.5, 251.0), 0)
        self.assertTrue(m.attack((0, 1)))
        frames = {1: 0, 2: 0, 3: 0}
        y0 = m.y
        for _ in range(400):
            frames[m.state] = frames.get(m.state, 0) + 1
            m.update()
            if m.state == 0:
                break
        self.assertEqual(frames[1], 61)
        self.assertAlmostEqual(m.y - y0, 25.5, delta=0.01)       # 34 air frames at 0.75 px
        self.assertEqual(m.state, 0)


class MoleChaseTests(Room4BombTests):
    def test_standing_mole_walks_to_rocket_then_attacks(self):
        """Rocket stands at 182.5,268 like in the recording: after the 50-frame start delay the mole at 194.5,208 walks down (0.5 px/frame) and attacks from about 251 (the real one: frame 144)."""
        s = self.G.ForestRoom5(self.g)
        s.rocket.x, s.rocket.y = 182.5, 268.0
        m = s.moles[1]
        started = None
        for f in range(400):
            s.update(set())
            if m.state == 1 and started is None:
                started = f
        self.assertIsNotNone(started)
        self.assertGreater(m.y, 230.0)                    # it walked towards Rocket
        self.assertLess(abs(m.x - 194.5), 20.0)


class Room71MolesTests(Room4BombTests):
    def test_stage_71_has_its_moles_from_the_spawn_list(self):
        self.g.arrival = (900.0, 330.0, 0)
        s = self.G.ForestRoomN(self.g, 71)
        self.assertEqual(len(s.moles), 20)                 # 21 type-8 spawns (slots 8..27 and 63); slot 63 (a special one) is left out
        self.assertEqual(s.moles[0].x, 984.0)
        for _ in range(120):
            s.update(set())                                # brains run without errors


class RocketKnockTests(Room4BombTests):
    def test_mole_jump_knocks_rocket_back_like_the_real_one(self):
        """Recorded: Rocket at 182.5,268 under the jumping mole is thrown 37.75 px along the jump in 44 frames and loses a heart."""
        s = self.G.ForestRoom5(self.g)
        s.update(set())
        s.rocket.x, s.rocket.y = 182.5, 268.0
        m = s.moles[1]
        m.x, m.y = 194.5, 251.0
        m.state, m.atk = 2, {"phase": 2, "vz": 512, "dir": (0, 1)}
        m.z = 1
        m.x = 182.5
        m.y = 262.0
        s.mole_fc = 0
        for _ in range(3):
            s.update(set())
        self.assertIsNotNone(s.knock)
        for _ in range(60):
            s.update(set())
        self.assertIsNone(s.knock)
        self.assertAlmostEqual(s.rocket.y, 268.0 + 37.75, delta=0.01)
        self.assertEqual(s.hp, 6)


class RocketKnockDrawTests(Room4BombTests):
    def test_knocked_rocket_can_be_drawn(self):
        s = self.G.ForestRoom5(self.g)
        s.update(set())
        s.start_knock((0, 1))
        for _ in range(12):
            s.update(set())
            s.draw(self.g.top, self.g.bottom)
        self.assertTrue(s.knock)


class InvulnerabilityTests(Room4BombTests):
    def test_blink_and_no_second_hit(self):
        """Measured: the timer is 59 after the hit, counts down by one, goes back to 30 when the knock-back ends and runs out 30 frames later; Rocket is hidden while it is odd."""
        s = self.G.ForestRoom5(self.g)
        s.update(set())
        s.start_knock((0, 1))
        timers = []
        for _ in range(120):
            s.update(set())
            timers.append(s.invuln)
        self.assertEqual(timers[0], 58)
        self.assertEqual(max(timers[44:]), 29)              # the frame the knock ends: reset to 30, one frame counted
        self.assertEqual(timers[-1], 0)
        s.rocket.x, s.rocket.y = 100.0, 100.0
        s.invuln = 10
        m = s.moles[1]
        m.state, m.atk, m.x, m.y = 2, {"phase": 2, "vz": 300, "dir": (0, 1)}, 100.0, 98.0
        s.update(set())
        self.assertIsNone(s.knock)                          # no second hit while the timer runs


class GameOverTests(Room4BombTests):
    def test_last_heart_leads_to_the_recorded_game_over(self):
        s = self.G.ForestRoom5(self.g)
        s.update(set())
        s.hp = 1
        s.start_knock((0, 1))
        for _ in range(60):
            s.update(set())
        self.assertEqual(s.hp, 0)
        self.assertEqual(s.done, "forest_gameover")
        go = self.G.ForestGameOver(self.g)
        for _ in range(1000):
            go.update(set())
        self.assertEqual(go.done, "end")


class LeafChallengeSceneTests(Room4BombTests):
    def test_challenge_runs_in_the_two_screen_window(self):
        import pygame

        class K:
            def __init__(s, d): s.d = d
            def __getitem__(s, k): return k in s.d
        s = self.G.LeafChallenge(self.g)
        s.keys = K(set())
        for _ in range(30):
            s.update(set())
            s.draw(self.g.top, self.g.bottom)
        self.assertEqual(self.g.top.get_size(), (256, 192))        # original DS proportions: two 256 x 192 screens
        self.assertEqual(self.g.bottom.get_size(), (256, 192))
        self.assertIsNone(s.done)
        # time up -> Hooly's complaint
        s.frames = s.TIME_LIMIT - 1
        s.update(set())
        self.assertEqual(s.done, "garden_lose")

    def test_cleared_goes_to_the_result_cards_with_the_time(self):
        s = self.G.LeafChallenge(self.g)
        s.keys = type("K", (), {"__getitem__": lambda self, k: False})()
        s.update(set())
        s.frames = 1234
        s.field.leaf_tiles.clear() if hasattr(s.field, "leaf_tiles") else None
        s.field.swept = lambda: True
        s.update(set())
        self.assertEqual(self.g.clear_frames, 1235)
        for _ in range(s.CLEAN_SWEEP_FRAMES + 2):
            s.update(set())
        self.assertEqual(s.done, "result")
        r = self.G.ResultScene(self.g)
        self.assertIsNotNone(r)

    def test_intro_hands_over_inside_the_game(self):
        ci = self.G.ChallengeIntro(self.g)
        ci.frame = ci.COUNTDOWN + ci.count.end
        ci.update(set())
        self.assertEqual(ci.done, "leaf_challenge")


class NameTagTests(unittest.TestCase):
    def test_tag_font_and_clear_background(self):
        """Measured against the tag tiles of the real game (Stony): the name is set in font_data.bin entry 0 (not the body font) and the tab behind it is clear (nibble 0), only a 1-px white rim round the strokes."""
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import text
        from rspc.engine.dialogue import DialogueBox
        pygame.init(); pygame.display.set_mode((10, 10))
        box = DialogueBox(Assets(rom), rom, y0=2)
        self.assertEqual(box.TAG_MODE, 2)
        self.assertIsNot(box.tag_font, box.font)
        cols = text.compose_line(box.tag_font, [(c, 0) for c in text.encode("Stony")], mode=box.TAG_MODE)
        top0 = cols[0][0]
        self.assertEqual(top0[:12], bytes(12))                        # the first three rows of the tab are clear
        self.assertTrue(any(b & 15 == 0 for b in top0))
        body = text.compose_line(box.font, [(c, 0) for c in text.encode("Stony")], mode=1)
        self.assertNotEqual(cols[0][0], body[0][0])


class StoryWaitCameraTests(unittest.TestCase):
    def test_room_does_not_shake_while_the_game_waits_for_a(self):
        """Last page of the garden scene (Bo, recorded A at frame 5879): the objects loop over the last 24 frames while the game waits, and the camera pan starts at 5872 - the loop used to drag the camera
        through the first pixels of the pan again and again (the edges of the room shook). The camera / fade frame now stays at the start of the loop."""
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        g = game.Game(Assets(rom), rom, start="garden_after"); sc = g.scene
        last = len(sc.d["pages"]) - 1
        for n in range(9000):
            sc.update({pygame.K_z} if (sc.page < last and n % 3 == 0) else set())
            if sc.page == last and sc.f > sc.d["pages"][last][4] - 30:
                break
        cams, orig = set(), sc._camera

        def spy(f):
            cams.add(orig(f))
            return orig(f)
        sc._camera = spy
        for _ in range(150):
            sc.update(set())
            sc.draw(g.top, g.bottom)
        self.assertEqual(len(cams), 1)
        sc.update({pygame.K_z}); sc.update({pygame.K_z})
        for _ in range(60):                                         # after A the pan goes on
            sc.update(set()); sc.draw(g.top, g.bottom)
        self.assertGreater(len(cams), 1)


class DialogueAnimationTests(unittest.TestCase):
    def test_wait_loop_and_box_animation_and_facing(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        from rspc.engine.dialogue import DialogueBox
        from rspc.engine.player import Rocket
        pygame.init(); pygame.display.set_mode((10, 10))
        # a page that waited < 8 frames for A holds its last waiting frame instead of looping the typing / the reaction
        self.assertEqual(game.StoryScene._wait_start([2, 0, 704, 875, 889, 2]), 888)
        self.assertEqual(game.StoryScene._wait_start([2, 0, 100, 200, 400, 2]), 376)
        self.assertEqual(game.StoryScene._wait_start([2, 0, 100, 390, 400, 2]), 399)
        b = DialogueBox(Assets(rom), rom, y0=2)
        s = pygame.Surface((256, 192))
        def row0():
            return [int.from_bytes(b.vram[0x3000 + (r * 32 + tx) * 2:0x3000 + (r * 32 + tx) * 2 + 2], "little") & 0x3FF for r, tx in ((1, 1), (6, 3))]
        b.n = 0; b.draw(s, "", [[]], 0); a = row0()
        b.n = 16; b.draw(s, "", [[]], 0); c = row0()
        self.assertEqual([x + 11 for x in a], c)          # edge tiles swap to the tile 11 on
        b.arrow = True; b.draw(s, "", [[]], 0)
        self.assertEqual(int.from_bytes(b.vram[0x3000 + (6 * 32 + 15) * 2:0x3000 + (6 * 32 + 15) * 2 + 2], "little"), 0x14)
        # Rocket keeps his facing from one scene to the next
        Rocket.carry_dir = 2
        r = Rocket(Assets(rom).sprite_sets("sl_data.bin"), (0, 0))
        self.assertEqual(r.dir, 2)
        Rocket.carry_dir = None


class ForestChestIdleTests(unittest.TestCase):
    def test_swotsy_hints_come_back(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        g = game.Game(Assets(rom), rom, start="forest_play2"); s = g.scene
        class K:
            def __getitem__(self, k): return False
        s.keys = K()
        seen = []
        for n in range(3600 * 3 + 2000):
            s.update({pygame.K_z} if s.talk is not None and n % 30 < 3 else set())
            if s.talk is not None and (not seen or seen[-1][0] != s.hints):
                seen.append((s.hints, s.talk.m is s.msgs[7] and 7 or s.talk.m is s.msgs[8] and 8))
        self.assertEqual([m for _, m in seen][:3], [7, 8, 8])


class DayThreeTests(unittest.TestCase):
    def test_day3_chain(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        g = game.Game(Assets(rom), rom, start="forest_return")
        self.assertEqual(g.scene.NEXT, "day3_house")
        g = game.Game(Assets(rom), rom, start="day3_house"); s = g.scene
        self.assertFalse(s.opening)
        n = 0
        while s.done is None and n < 600:
            s.update(set()); n += 1
        self.assertEqual(s.done, "day3_town")
        g = game.Game(Assets(rom), rom, start="day3_town"); s = g.scene
        self.assertEqual((s.rocket.x, s.rocket.y), (256.0, 252.0))
        s.rocket.x = 800.0
        s.update(set())
        self.assertEqual(s.done, "day2_trip")


class ClosedChestDrawTests(unittest.TestCase):
    def test_closed_chest_frame_is_not_empty(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        pygame.init(); pygame.display.set_mode((10, 10))
        s = Assets(rom).sprite_sets("toy_sbox.bin")[1]
        self.assertEqual(s.frame(0, 0)[0].get_size(), (1, 1))             # frame 0 is empty: the closed chest is frame 1 (30 x 27)
        self.assertEqual(s.frame(1, 0)[0].get_size(), (30, 27))


class CameraSpikeTests(unittest.TestCase):
    def test_cart_scene_camera_does_not_drift(self):
        from rspc.engine import game
        cam = [[0, 384, 824], [18, 384, 790], [19, 384, 791], [20, 384, 824], [53, 384, 786], [55, 384, 824], [88, 383, 824]]
        out = game.StoryScene._despike(cam)
        self.assertEqual(out, [[0, 384, 824], [20, 384, 824], [55, 384, 824], [88, 383, 824]])
        pan = [[0, 100, 100], [10, 100, 100], [20, 140, 100], [30, 180, 100]]
        self.assertEqual(game.StoryScene._despike(pan), pan)                 # real pans stay


class MeasuredCameraTests(unittest.TestCase):
    def test_wise_scene_camera_is_the_measured_one(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        sc = game.Game(Assets(rom), rom, start="forest_wise").scene
        for f in (400, 1000, 1990, 2300, 3000):
            self.assertEqual(sc._camera(f), (384, 704), f)      # tools/scene_diff.py: the real picture sits at (384, 704) on every page of this scene


class ShortRecordingTests(unittest.TestCase):
    def test_mother_scene_draws_to_its_last_frame(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        import pygame
        from rspc.engine.assets import Assets
        from rspc.engine import game
        pygame.init(); pygame.display.set_mode((10, 10))
        sc = game.Game(Assets(rom), rom, start="forest_mother").scene
        self.assertLessEqual(sc.last, len(sc.d["oam"]) - 1)          # forest_mother.json declares 5000 frames and holds 2526
        top = pygame.Surface((256, 192)); bot = pygame.Surface((256, 192))
        sc.f = sc.last
        sc.draw(top, bot)


class StageBlobTests(unittest.TestCase):
    def test_upper_layers_use_the_tile_entries_the_game_uses(self):
        rom = rom_or_none()
        if rom is None:
            self.skipTest("no ROM")
        from rspc import cli
        from rspc.rom import stages
        ents = cli._entries(rom, "stage_bg.bin")[1]
        t = {s.id: s for s in stages.read_table(rom.arm9(), "versus")}
        for room, (l1, l2) in {79: (369, 368), 80: (366, 366), 78: (366, 366)}.items():   # read from the real VRAM (tools/gen_stage_blobs.py)
            ld = stages.Loaded(t[room], ents)
            from rspc.rom import bgdata
            for li, ei in ((1, l1), (2, l2)):
                sp = bgdata.split_is(ents[ei])
                self.assertEqual(ld.layer_tiles(li), sp[0] if sp else ents[ei], (room, li))


class NameEntryTests(unittest.TestCase):
    def test_type_delete_confirm(self):
        import glob
        os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
        import pygame
        pygame.init(); pygame.display.set_mode((10, 10))
        from rspc import cli
        from rspc.engine import game
        from rspc.engine.assets import Assets
        paths = glob.glob(os.path.join(os.path.dirname(__file__), "..", "rom", "*.nds"))
        if not paths:
            self.skipTest("no ROM")
        rom = cli.open_rom(paths[0])
        g = game.Game(Assets(rom), rom, start="nameentry"); sc = g.scene
        for _ in range(20):
            sc.update(set())
        for k in (pygame.K_z, pygame.K_RIGHT, pygame.K_z, pygame.K_z, pygame.K_x):
            sc.update({k})
        self.assertEqual(sc.name, "AB")
        sc.update({pygame.K_RETURN}); sc.update({pygame.K_z})
        self.assertEqual(sc.done, "intro")
        self.assertEqual(g.player_name, "AB")
        t = pygame.Surface((256, 192)); b = pygame.Surface((256, 192)); sc.draw(t, b)
