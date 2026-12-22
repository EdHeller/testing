import os, sys, unittest, importlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rspc.arm.ported import PORTED


class RegistryTests(unittest.TestCase):
    def test_every_registered_target_exists(self):
        for addr, (target, _) in PORTED.items():
            first = target.split(" ")[0]
            parts = first.split(".")
            for k in range(len(parts), 0, -1):
                try:
                    obj = importlib.import_module(".".join(parts[:k])); break
                except ImportError:
                    continue
            else:
                self.fail(f"{addr:08x}: no module for {target}")
            for name in parts[k:]:
                self.assertTrue(hasattr(obj, name), f"{addr:08x}: {target} missing {name}")
                obj = getattr(obj, name)


if __name__ == "__main__":
    unittest.main()
