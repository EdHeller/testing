import unittest

from rspc.engine import script_cmds as S


class FakeActor:
    def __init__(self):
        self.mem = {}

    def poke(self, off, v):
        self.mem[off] = v

    def peek(self, off):
        return self.mem.get(off, 0)


class FakeEnv:
    def __init__(self):
        self.flags, self.actors, self.events = set(), {}, []

    def flag_set(self, n): self.flags.add(n)
    def flag_clear(self, n): self.flags.discard(n)
    def flag_get(self, n): return n in self.flags
    def actor(self, i): return self.actors.setdefault(i, FakeActor())
    def alias(self, i): return {0x64: 7, 0x65: 9}[i]
    def language(self): return 1
    def result(self): return 1


class ScriptCmdTests(unittest.TestCase):
    """Behaviour read from the lifted drafts (docs/lifted/script_handlers.py) of the game's own handlers."""

    def test_flag_command(self):
        e = FakeEnv()
        S.START[26](e, bytes([1, 0x01, 0x2B]))           # set flag 0x12b
        self.assertIn(0x12B, e.flags)
        S.START[26](e, bytes([0, 0x01, 0x2B]))           # clear it
        self.assertNotIn(0x12B, e.flags)

    def test_actor_field_commands(self):
        e = FakeEnv()
        S.START[47](e, bytes([5, 0x80]))                 # actor 5 -> state 0x80
        S.START[43](e, bytes([5, 1]))                    # layer 1
        S.START[39](e, bytes([0x64]))                    # alias 0x64 = actor 7: deleted
        self.assertEqual(e.actors[5].mem, {0xB6: 0x80, 0x23: 1})
        self.assertEqual(e.actors[7].mem, {0xB4: 0})

    def test_set_anim(self):
        e = FakeEnv()
        n = S.START[10](e, bytes([0x65, 0x01, 0x01, 0x23, 0x00, 0xFF]))      # actor alias 0x65 (= 9): async, animation 0x123, direction -1
        self.assertEqual(e.actors[9].mem, {0xA8: 0x123, 0xB5: 0xFF})
        self.assertEqual(n, 6)                                 # a type 10 command has 6 argument bytes (all 1138 in the ROM)
        self.assertTrue(e.async_next)

    def test_actor_op_command(self):
        from rspc.engine import script_env
        e = script_env.ActorEnv()
        S.START[18](e, (1).to_bytes(4, "big") + (18).to_bytes(4, "big") + (7).to_bytes(4, "big"))     # async, op 18 (a global byte), param 7
        self.assertEqual(e.globals["aed8"], 7)
        self.assertTrue(e.async_next)
        S.START[18](e, (0).to_bytes(4, "big") + (999).to_bytes(4, "big"))                              # an op without a port is counted
        self.assertEqual(e.unported_ops, {999: 1})

    def test_global_store_ops(self):
        from rspc.engine import script_env, actor_ops
        e = script_env.ActorEnv()
        w = lambda op, *ps: b"".join(x.to_bytes(4, "big", signed=True) for x in (0, op) + ps)
        S.START[18](e, w(1, 5)); S.START[18](e, w(19, 0x12345)); S.START[18](e, w(101, 3)); S.START[18](e, w(75))
        self.assertEqual(e.ram[(0x0220ECC0, 1)], 1)
        self.assertEqual(e.ram[(0x0213B070, 2)], 0x2345)          # truncated to the u16 the game stores
        self.assertEqual(e.ram[(0x0213B000, 4)], 2)
        self.assertEqual(e.ram[(0x022156F8 + 0x64, 2)], 0x80)

    def test_unlock_op_reads_the_games_table(self):
        import glob, os
        from pathlib import Path
        from rspc import cli
        from rspc.engine import script_env
        roms = glob.glob(os.path.join(str(Path(__file__).resolve().parent.parent / "rom"), "*.nds"))
        if not roms:
            self.skipTest("no ROM")
        e = script_env.ActorEnv(arm9=cli.open_rom(roms[0]).arm9())
        w = lambda op, *ps: b"".join(x.to_bytes(4, "big", signed=True) for x in (0, op) + ps)
        S.START[18](e, w(122, 83))                                  # id 83 is entry 2 of the table
        self.assertIn(946, e.flags)
        S.START[18](e, w(122, 82))
        self.assertIn(945, e.flags)

    def test_carried_items_op(self):
        from rspc.engine import script_env
        e = script_env.ActorEnv()
        w = lambda op, *ps: b"".join(x.to_bytes(4, "big", signed=True) for x in (0, op) + ps)
        e.ram[(0x0213AF40, 1)] = 3
        e.actor(3).poke(0xF0, 7); e.actor(7).poke(0xB4, 152 + 4)             # carries an item (id 4)
        e.actor(3).poke(0xF1, 8); e.actor(8).poke(0xB4, 100)                  # and a creature
        S.START[18](e, w(25, 2))
        self.assertIn(("item", 4), e.events)
        self.assertEqual(e.actor(7).peek(0xB4), 0)                            # param 2 releases the item
        self.assertEqual(e.actor(3).peek(0xF0), 0xFF)
        self.assertEqual(e.actor(8).peek(0xB4), 100)                          # the creature is only dropped with param 0
        S.START[18](e, w(25, 0))
        self.assertEqual(e.actor(8).peek(0xB4), 0)

    def test_condition_ops(self):
        from rspc.engine import script_env
        e = script_env.ActorEnv()
        w = lambda op, *ps: b"".join(x.to_bytes(4, "big", signed=True) for x in (0, op) + ps)
        S.START[18](e, w(18, 37))                      # global byte := 37
        e.ram[(0x0213B1A8 + 2 * 2, 2)] = 1 << 5        # bit 37 = word 2, bit 5
        S.START[18](e, w(104))
        self.assertEqual(e.ram[(0x02213F18, 1)], 1)
        e.ram[(0x0213B1A8 + 2 * 2, 2)] = 0
        S.START[18](e, w(104))
        self.assertEqual(e.ram[(0x02213F18, 1)], 2)

    def test_award_op(self):
        from rspc.engine import script_env
        e = script_env.ActorEnv()
        w = lambda op, *ps: b"".join(x.to_bytes(4, "big", signed=True) for x in (0, op) + ps)
        S.START[18](e, w(18, 9)); S.START[18](e, w(131, 40))
        self.assertIn(("award", 209), e.events)
        self.assertTrue(e.ram[(0x0213B1A8, 2)] & (1 << 9))         # bit 9 is now set
        e.events.clear(); S.START[18](e, w(131, 9))                 # the same bit as the test: nothing happens twice
        self.assertEqual(e.events, [])

    def test_generic_decode_follows_the_games_layouts(self):
        # type 10 [actor][flag][anim u16][dir u16]; type 21 has no arguments; type 82 has variable blocks
        self.assertEqual(S.decode(10, bytes([0, 1, 0, 0x1C, 0, 5])), [("actor", 0), ("flag", 1), ("u16", 0x1C), ("u16", 5)])
        self.assertIsNone(S.decode(82, bytes(0)))           # variable-block commands keep their raw bytes
        self.assertEqual(len(S.decode(3, bytes(12))), 6)    # type 3: its handler steps over one byte inline (inferred pad)
        self.assertTrue(S.layouts()[10]["ok"])

    def test_place_actor(self):
        e = FakeEnv()
        S.START[2](e, bytes([6, 3]) + (320).to_bytes(4, "big") + (688).to_bytes(4, "big") + (0).to_bytes(4, "big"))
        self.assertEqual(e.actors[6].mem, {0x1F: 3, 0xC0: 3, 0x00: 320 << 8, 0x04: 688 << 8, 0x14: 0})
        S.START[2](e, bytes([7, 0xFF]) + bytes(12))
        self.assertNotIn(0x1F, e.actors[7].mem)

    def test_remove_and_nothing(self):
        e = FakeEnv()
        e.actor(4).poke(0xB4, 8)
        S.START[55](e, bytes([4]))
        self.assertEqual(e.actors[4].mem[0xB4], 0)
        S.START[55](e, bytes([5]))                       # an empty slot: nothing to release
        self.assertEqual(S.START[21](e, bytes([0])), 1)

    def test_flag_and_random_ops(self):
        from rspc.engine import script_env
        e = script_env.ActorEnv()
        w = lambda op, *ps: b"".join(x.to_bytes(4, "big", signed=True) for x in (0, op) + ps)
        S.START[18](e, w(32, 5, 1)); S.START[18](e, w(55, 5, 1))
        self.assertEqual(e.actor(5).peek(0x118), (1 << 9) | (1 << 4))
        S.START[18](e, w(32, 5, 0))
        self.assertEqual(e.actor(5).peek(0x118), 1 << 4)
        e.rng.seed(0)
        S.START[18](e, w(70, 6))
        self.assertEqual(e.actor(6).peek(0xB6), 161)
        e.rng.seed(0)
        want = 1 if (e.rng.next() & 15) == 0 else 0
        self.assertEqual(e.actor(6).peek(0xDC), want)

    def test_actor_id_rules(self):
        e = FakeEnv()
        self.assertEqual(S.resolve_actor(e, 0xFF), 0xFF)
        self.assertEqual(S.resolve_actor(e, 0x65), 9)
        with self.assertRaises(ValueError):
            S.resolve_actor(e, 0x50)

    def test_language_pick(self):
        e = FakeEnv()
        used, v = S.language_pick(e, bytes([3, 4]))
        self.assertEqual((used, v), (2, 3))
        used, v = S.language_pick(e, bytes([0xFF, 4]))
        self.assertEqual(v, None)


class TerrainTests(unittest.TestCase):
    def test_codes(self):
        from rspc.engine import terrain
        self.assertEqual(terrain.effect(0x23), {"layer": 1})
        self.assertEqual(terrain.effect(0x37), {"layer": 1})
        self.assertEqual(terrain.effect(0x24), {"layer": 0})
        self.assertEqual(terrain.effect(0x62), {"push": (0, 3)})
        self.assertEqual(terrain.effect(0x87), {"walk": 2})
        self.assertEqual(terrain.effect(0x40), {})
