"""Registry of ARM9 routines that have a Python port: address -> (python target, how it was verified).
tools/arm_catalog.py reads this to report coverage; add a line whenever a routine is ported."""
PORTED = {
    # --- effects / leaves
    0x020c3028: ("rspc.engine.leaves.Leaf.step", "tests/test_leaf_exact.py: 7 leaves x 330 frames, every field"),
    0x020c368c: ("rspc.engine.leaves.Leaf.__init__", "spawn offsets / velocity formula, tests/test_leaves.py"),
    0x020c3858: ("rspc.engine.leaves.LeafField._paint", "tests/test_leaves.py"),
    0x02017a8c: ("rspc.engine.leaves.Blink", "tests/test_leaves.py::BlinkReplayTests"),
    0x02017bc8: ("rspc.engine.leaves.Blink.step", "tests/test_leaves.py::BlinkReplayTests"),
    # --- water / terrain effects
    0x02019b28: ("rspc.engine.rng.GameRng.next", "tests/test_water.py: 90 recorded draws"),
    0x0202b6b4: ("rspc.engine.water.WaterFx.cell", "tests/test_water.py (cell flags, solid dummy outside)"),
    0x020c4184: ("rspc.engine.water.WaterFx.step", "tests/test_water.py: right/left/up walks, spawn frames and positions exact (walking branch only)"),
    0x020c434c: ("rspc.engine.leaves.LeafField.step", "tests/test_leaves.py: 12 recorded dashes (leaf-bed branch); water branch in WaterFx.step"),
    0x02090c98: ("rspc.engine.water.WaterFx.cart_trail", "RNG sequence exact; spawn rule read from ARM (speed 0x18 branch not ported)"),
    # --- sprite objects
    0x0201b1f0: ("rspc.rom.sprite.Animator.set_anim", "docs/arm9_notes.md"),
    0x0201a800: ("rspc.rom.sprite.Animator.tick", "docs/arm9_notes.md"),
    0x0201ac50: ("rspc.engine.assets.SpriteSet.frame", "affine anchor test"),
    # --- grabbable objects / carry
    0x02040a4c: ("rspc.engine.carry.Carryable.step", "tests/test_carry.py (throw_left, 129 frames)"),
    0x020312c8: ("rspc.engine.carry.Carryable.grab", "partially verified"),
    0x0202fbc8: ("rspc.engine.carry.Carryable.throw", "tests/test_carry.py"),
    0x02037778: ("rspc.engine.carry.approach", "tests/test_carry.py"),
}
