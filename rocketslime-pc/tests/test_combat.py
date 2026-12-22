import unittest
from rspc.engine import combat


class V:
    def __init__(self, hp): self.hp, self.flags, self.state, self.z, self.stop = hp, 1 << 25 | 1 << 4, 0, 0, 0


class CombatTests(unittest.TestCase):
    def test_damage_and_death(self):
        v = V(5)
        self.assertFalse(combat.take_hit(v, 2))
        self.assertEqual((v.hp, v.state, v.stop, v.z), (3, 0x80, 10, 1))
        self.assertFalse(v.flags & (1 << 25))
        self.assertTrue(combat.take_hit(v, 9))
        self.assertEqual(v.hp, 0)

    def test_matches_the_emulator_hit_on_a_mole(self):
        """Recorded in DeSmuME (room 70, dash into the mole at 136,208): hit points 4 -> 3, state 5/6 -> 0x80, hit-stop 10 counting down, flags word 0x3 -> 0xb0003."""
        v = V(4)
        v.flags = 3
        combat.take_hit(v, 1)
        self.assertEqual((v.hp, v.state, v.stop, v.flags), (3, 0x80, 10, 0xB0003))

    def test_friendly_attacker_does_no_damage(self):
        v = V(5)
        combat.take_hit(v, 3, attacker_kind=1, same_side=True)
        self.assertEqual(v.hp, 5)


if __name__ == "__main__":
    unittest.main()
