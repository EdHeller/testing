import glob, os, unittest
import numpy as np


class SoundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from rspc import cli
        from rspc.rom.sdat import Sdat
        paths = glob.glob(os.path.join(os.path.dirname(__file__), "..", "rom", "*.nds"))
        if not paths:
            raise unittest.SkipTest("no ROM")
        cls.sdat = Sdat(cli.open_rom(paths[0]).read("sound_data.sdat"))

    def test_records(self):
        self.assertEqual(self.sdat.names["SEQ"][33], "BGM_001")
        self.assertEqual(self.sdat.seq_info(40)["bank"], 7)

    def test_song_renders_and_loops(self):
        from rspc.rom.sseq import song, RATE
        intro, body = song(self.sdat, 44)
        self.assertGreater(len(body) / RATE, 20)
        self.assertGreater(np.abs(body).max(), 1000)

    def test_effect_is_short(self):
        from rspc.rom.sseq import song, RATE
        a, b = song(self.sdat, 100)
        self.assertIsNone(b)
        self.assertLess(len(a) / RATE, 5)

    def test_scene_table(self):
        from rspc.engine.audio import bgm_for
        self.assertEqual(bgm_for("forest_play", None), 40)
        self.assertEqual(bgm_for("unknown", 44), 44)
