import glob
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))


class LifterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from rspc import cli
        from rspc.arm.dis import Image
        import arm_lift
        paths = glob.glob(os.path.join(HERE, "rom", "*.nds"))
        if not paths:
            raise unittest.SkipTest("no ROM")
        cls.rom = cli.open_rom(paths[0])
        cls.a9 = cls.rom.arm9()
        cls.img = Image(bytes(cls.a9))
        cls.img.cs_reg = arm_lift.cs_reg_factory(cls.img)
        cls.lift = staticmethod(arm_lift.lift)

    def _start(self, t):
        import struct
        return struct.unpack_from("<I", self.a9, 0x0212DD9C - 0x02000000 + 4 * t)[0]

    def test_field_setter_lifts_to_actor_row(self):
        ok, src = self.lift(self.img, self._start(47), "cmd_47")
        self.assertTrue(ok)
        self.assertIn("actors[", src)
        self.assertIn("set_u8(0xb6", src)

    def test_flag_command_has_if_else_and_flag_calls(self):
        ok, src = self.lift(self.img, self._start(26), "cmd_26")
        self.assertTrue(ok)
        self.assertIn("flag_set(", src)
        self.assertIn("flag_clear(", src)
        self.assertIn("else:", src)

    def test_loops_become_while(self):
        ok, src = self.lift(self.img, self._start(18), "cmd_18")
        self.assertTrue(ok)
        self.assertIn("while True:", src)

    def test_whole_table_mostly_lifts(self):
        import struct
        good = total = 0
        for t in range(64):
            for base in (0x0212DD9C, 0x0212DF18):
                a = struct.unpack_from("<I", self.a9, base - 0x02000000 + 4 * t)[0]
                if not a:
                    continue
                total += 1
                try:
                    good += bool(self.lift(self.img, a, "c")[0])
                except Exception:
                    pass
        self.assertGreaterEqual(good, 90)
        self.assertGreaterEqual(total, 90)

    def test_big_irregular_routine_lifts_as_a_block_machine(self):
        """The 7.6 KB actor mover has gotos into shared blocks: the fallback lifts it completely and the result compiles."""
        ok, src = self.lift(self.img, 0x02032474, "mover")
        self.assertTrue(ok)
        self.assertIn("while True:", src)
        compile(src, "mover", "exec")


class ExactLifterTests(unittest.TestCase):
    """rspc/arm/lift.py (the exact, executable lifter) must translate every routine; tools/arm_difftest.py checks its results against the real CPU."""

    @classmethod
    def setUpClass(cls):
        from rspc import cli
        from rspc.arm.dis import Image
        paths = glob.glob(os.path.join(HERE, "rom", "*.nds"))
        if not paths:
            raise unittest.SkipTest("no ROM")
        cls.img = Image(bytes(cli.open_rom(paths[0]).arm9()))

    def test_every_routine_lifts(self):
        import re
        from rspc.arm import lift as L
        bad = []
        for a in self.img.functions():
            src = L.lift(self.img, a)
            compile(src, "x", "exec")
            for line in src.splitlines():
                m = re.match(r"^ {12}raise Unsupported\((['\"])(.*?)(?: at [0-9a-f]+)?\1", line)
                if m and not m.group(2).startswith(("bad jump", "fell off")):
                    bad.append((hex(a), m.group(2)))
        self.assertEqual(bad, [])

    def test_runtime_executes_small_routines(self):
        from rspc.arm import lift as L
        rt = L.Runtime(self.img)
        rt.mem.w8(0x02300000, 0x12)
        rt.mem.w8(0x02300001, 0x34)
        rt.R[0], rt.R[1] = 0x02300000, 0x02300100
        rt.R[13], rt.R[14] = 0x023F0000, 0xFFFF0000
        rt.call(0x020AA1DC)                     # the script argument reader: u16 big endian
        self.assertEqual(rt.mem.r16(0x02300100), 0x1234)
        self.assertEqual(rt.R[0], 0x02300002)

    def test_bios_division(self):
        from rspc.arm import lift as L
        rt = L.Runtime(self.img)
        rt.R[0], rt.R[1] = (-7) & 0xFFFFFFFF, 2
        rt.swi(9)
        self.assertEqual((rt.R[0], rt.R[1], rt.R[3]), ((-3) & 0xFFFFFFFF, (-1) & 0xFFFFFFFF, 3))


class ReadableLifterCoverage(LifterTests):
    def test_every_routine_gets_a_compilable_draft(self):
        good = comp = total = 0
        for a in self.img.functions()[:400]:                    # a sample in the test; tools/arm_lift.py --coverage does all 2921
            total += 1
            ok, src = self.lift(self.img, a, "r")
            good += bool(ok)
            try:
                compile(src, "r", "exec"); comp += 1
            except SyntaxError:
                pass
        self.assertEqual((good, comp), (total, total))
