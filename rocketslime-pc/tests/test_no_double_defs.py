"""No tool or module defines the same top-level function twice: the later one silently replaces the first and breaks whoever used it."""
import ast, collections, glob, os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def test_no_double_defs():
    bad = []
    for path in glob.glob(os.path.join(ROOT, "*", "*.py")):
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        names = collections.Counter(n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)))
        bad += ["%s: %s" % (os.path.basename(path), n) for n, c in names.items() if c > 1]
    assert not bad, bad


if __name__ == "__main__":
    test_no_double_defs()
    print("ok")
