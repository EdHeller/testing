import glob, os, unittest


class SpawnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from rspc import cli
        paths = glob.glob(os.path.join(os.path.dirname(__file__), "..", "rom", "*.nds"))
        if not paths:
            raise unittest.SkipTest("no ROM")
        cls.rom = cli.open_rom(paths[0])

    def test_room4_list_matches_the_running_game(self):
        from rspc.rom.spawns import room_spawns
        got = {(e["type"], e["slot"], e["x"], e["y"]) for e in room_spawns(self.rom, 67)}
        self.assertEqual(got, {(5, 8, 64, 112), (26, 9, 64, 336), (8, 11, 104, 152), (9, 12, 312, 56), (12, 16, 448, 152)})

    def test_other_rooms(self):
        from rspc.rom.spawns import room_spawns
        self.assertEqual({(e["type"], e["x"], e["y"]) for e in room_spawns(self.rom, 70)}, {(8, 136, 208), (8, 216, 208)})
        self.assertIn((65, 200, 120), {(e["type"], e["x"], e["y"]) for e in room_spawns(self.rom, 81)})
        self.assertEqual(room_spawns(self.rom, 73), [])
