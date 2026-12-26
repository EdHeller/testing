"""No tool or module defines the same top-level function twice: the later one silently replaces the first and breaks whoever used it."""
import ast, collections, glob, os, unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def doubles(source):
    names = collections.Counter(n.name for n in ast.parse(source).body if isinstance(n, (ast.FunctionDef, ast.ClassDef)))
    return [n for n, c in names.items() if c > 1]


class NoDoubleDefs(unittest.TestCase):
    def test_finds_a_double(self):
        self.assertEqual(doubles("def a(): pass\ndef b(): pass\ndef a(): pass\n"), ["a"])

    def test_project(self):
        paths = glob.glob(os.path.join(ROOT, "*", "*.py"))
        self.assertTrue(any(p.endswith("real_bot.py") for p in paths))
        for path in paths:
            with open(path, encoding="utf-8") as f:
                self.assertEqual(doubles(f.read()), [], os.path.basename(path))


if __name__ == "__main__":
    unittest.main()
