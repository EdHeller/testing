import glob
import json
import os
import unittest
from pathlib import Path

from rspc.engine import script

HERE = Path(__file__).resolve().parent


def rom_blob():
    from rspc import cli
    roms = glob.glob(os.path.join(os.environ.get("RSPC_ROM_DIR", str(HERE.parent / "rom")), "*.nds")) if not os.environ.get("RSPC_ROM") else [os.environ["RSPC_ROM"]]
    if not roms:
        return None
    return cli._entries(cli.open_rom(roms[0]), "ppt_data.bin")[1][6]


class Stub(script.Env):
    """Unported commands: finish at once, except where a test says otherwise."""


class DispatcherTests(unittest.TestCase):
    def _cmds(self, spec):
        out, pos = [], 0
        for t, args in spec:
            out.append(script.Command(pos, t, bytes(args)))
            pos += len(args) + 2
        return out

    def test_wait_blocks_for_exactly_n_frames_and_instant_commands_chain(self):
        vm = script.ScriptVM(self._cmds([(17, [0, 1]), (5, [0, 0, 0, 3]), (17, [0, 2]), (1, [])]))
        while vm.step():
            pass
        frames = [(f, t) for f, _p, t, _s in vm.log]
        self.assertEqual(frames, [(0, 17), (0, 5), (3, 17), (3, 1)])      # wait 3 started at 0 -> next command at 3

    def test_barrier_waits_for_running_slots(self):
        class E(script.Env):
            PER_FRAME = {56: True}

            def start(self, vm, slot, cmd):
                slot.flags |= script.ASYNC          # a mover that runs on its own for 5 frames
                slot.actor = 0x32
                slot.data["left"] = 5

            def tick(self, vm, slot):
                slot.data["left"] -= 1
                return slot.data["left"] > 0
        vm = script.ScriptVM(self._cmds([(56, [0x32]), (9, [0x32]), (17, [0, 1]), (1, [])]), E())
        while vm.step():
            pass
        self.assertEqual([(f, t) for f, _p, t, _s in vm.log], [(0, 56), (0, 9), (5, 17), (5, 1)])


class RealTraceTests(unittest.TestCase):
    def test_waits_of_the_town_script_match_the_real_game(self):
        blob = rom_blob()
        if blob is None:
            self.skipTest("no ROM")
        cmds = script.extract(blob, 0xB03)
        self.assertEqual(len(cmds), 83)                                  # the real run executed 83 commands up to the end at 0xd88
        trace = json.loads((HERE / "fixtures" / "vm_trace_town.json").read_text())
        self.assertEqual([p for _f, p, _t, _s in trace], [c.pos for c in cmds])
        self.assertEqual([t for _f, _p, t, _s in trace], [c.type for c in cmds])
        n = 0
        for i, c in enumerate(cmds[:-1]):
            if c.type == 5:
                self.assertEqual(trace[i + 1][0] - trace[i][0], c.u32(0), hex(c.pos))   # the next command runs n frames after the wait
                n += 1
        self.assertGreaterEqual(n, 6)


class ActorEnvTests(unittest.TestCase):
    def test_town_script_runs_with_the_actor_table(self):
        blob = rom_blob()
        if blob is None:
            self.skipTest("no ROM")
        from rspc.engine import script_env
        env, vm = script_env.run(blob, 0xB03)
        self.assertTrue(vm.finished)
        self.assertEqual(len(vm.log), 83)
        self.assertTrue(any(e[0] == "anim" for e in env.events))        # the type 10 commands ran through script_cmds.set_anim


class WalkCommandTests(unittest.TestCase):
    def test_walk_to_a_point(self):
        from rspc.engine import script_env
        env = script_env.ActorEnv()
        env.actor(3).poke(0, 100 << 8)
        env.actor(3).poke(4, 100 << 8)
        # [actor 3][async 0][dir 0xff][x 110][y 100][speed 4]: 4 sub-steps of 0.25 px = 1 px per frame
        args = bytes([3, 0, 0xFF]) + (110).to_bytes(4, "big") + (100).to_bytes(4, "big") + bytes([4])
        cmds = [script.Command(0, 23, args), script.Command(15, 1, b"")]
        vm = script.ScriptVM(cmds, env)
        frames = 0
        while vm.step() and frames < 100:
            frames += 1
        self.assertTrue(vm.finished)
        self.assertEqual(env.actor(3).peek(0), 110 << 8)
        self.assertTrue(9 <= frames <= 12)                 # 10 px at 1 px per frame


class HopAndSpawnTests(unittest.TestCase):
    def test_hop_lands_and_spawn_sets_the_type(self):
        from rspc.engine import script_env
        env = script_env.ActorEnv()
        hop = bytes([2, 0, 0xFF]) + (512 >> 8 << 0).to_bytes(4, "big") + bytes([0])             # vz 2 (x256 = 512), no walking
        cmds = [script.Command(0, 54, bytes([9, 77])), script.Command(4, 4, hop), script.Command(20, 1, b"")]
        vm = script.ScriptVM(cmds, env)
        n = 0
        while vm.step() and n < 200:
            n += 1
        self.assertTrue(vm.finished)
        self.assertEqual(env.actor(9).peek(0xB4), 77)
        self.assertEqual(env.actor(2).peek(0x14), 0)
        self.assertTrue(10 <= n <= 20)                      # vz 512, gravity 64: 8 frames up and 8 down


class FlagTestAndPickTests(unittest.TestCase):
    def test_flag_test_sets_the_result_that_pick_reads(self):
        from rspc.engine import script_env
        env = script_env.ActorEnv(flags={0x123})
        cmds = [script.Command(0, 27, (0x123).to_bytes(2, "big")), script.Command(5, 19, bytes([7, 8])),
                script.Command(9, 27, (0x124).to_bytes(2, "big")), script.Command(14, 19, bytes([7, 8])), script.Command(18, 1, b"")]
        vm = script.ScriptVM(cmds, env)
        while vm.step():
            pass
        self.assertEqual([e for e in env.events if e[0] == "pick"], [("pick", 7), ("pick", 8)])


class HopToTests(unittest.TestCase):
    def test_hop_to_moves_towards_the_target_and_lands(self):
        from rspc.engine import script_env
        env = script_env.ActorEnv()
        env.actor(2).poke(0, 100 << 8)
        env.actor(2).poke(4, 100 << 8)
        a = bytes([2, 0, 0xFF]) + (4).to_bytes(4, "big") + bytes([4]) + (140).to_bytes(4, "big") + (100).to_bytes(4, "big") + bytes([0, 1])
        vm = script.ScriptVM([script.Command(0, 31, a), script.Command(20, 1, b"")], env)
        n = 0
        while vm.step() and n < 200:
            n += 1
        self.assertTrue(vm.finished)
        self.assertEqual(env.actor(2).peek(0x14), 0)
        self.assertGreater(env.actor(2).peek(0), 100 << 8)       # it moved towards the target (+x)
        self.assertIn(("land_effect", 2), env.events)


if __name__ == "__main__":
    unittest.main()


class FlagBitCommandTests(unittest.TestCase):
    def test_actor_flag_bit_command(self):
        from rspc.engine import script_env
        env = script_env.ActorEnv()
        vm = script.ScriptVM([script.Command(0, 35, bytes([5, 1])), script.Command(4, 36, bytes([0, 8, 0, 0, 30])), script.Command(9, 1, b"")], env)
        while vm.step():
            pass
        self.assertEqual(env.actor(5).peek(0x118), 2)
        self.assertIn(("alpha", 8, 0, 30), env.events)


class ScreenCentreCommandTests(unittest.TestCase):
    def test_actor_to_the_middle_of_the_screen(self):
        from rspc.engine import script_env
        env = script_env.ActorEnv()
        env.camera = (100 << 8, 50 << 8)
        vm = script.ScriptVM([script.Command(0, 52, bytes([7])), script.Command(3, 1, b"")], env)
        while vm.step():
            pass
        self.assertEqual((env.actor(7).peek(0) >> 8, env.actor(7).peek(4) >> 8), (228, 146))
