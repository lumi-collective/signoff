"""The plugin's Python files and how they load each other: the rules that keep the split into modules safe."""
import ast
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import support
from support import ROOT, patch_all

FOLDER = ROOT / "plugin" / "signoff"
# Each file and the files it imports at its top. Nobody imports signoff: run as __main__, it would load a second
# time, with classes of its own that an except clause of the first would not catch.
GRAPH = {"signoff": {"common", "hooks"}, "common": set(), "hooks": {"common"}, "rounds": {"common"},
         "history": {"common", "rounds"}, "inbox": {"common", "rounds", "history"}, "oslayer": set()}
# The only imports of a file beside it inside a function or a branch: main() loads the rest after the hooks'
# branches, __getattr__ gives signoff.<name> to the tests, and inbox.py loads oslayer on Windows only.
LATE = {("signoff", "main"): {"history", "inbox", "rounds"},
        ("signoff", "__getattr__"): {"common", "history", "hooks", "inbox", "rounds"},
        ("inbox", "If"): {"oslayer"}}


def parse(name):
    return ast.parse((FOLDER / (name + ".py")).read_text(encoding="utf-8"))


def siblings(node):
    """The files of the folder (and signoff) that node imports, anywhere inside it."""
    found = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Import):
            found |= {a.name for a in n.names if a.name in GRAPH}
        elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module in GRAPH:
            found.add(n.module)
    return found


class Modules(unittest.TestCase):
    def test_the_files_are_these(self):
        self.assertEqual({p.stem for p in FOLDER.glob("*.py")}, set(GRAPH))

    @unittest.skipUnless(hasattr(sys, "stdlib_module_names"), "sys.stdlib_module_names came in Python 3.10")
    def test_no_file_takes_the_name_of_a_standard_module(self):
        # signoff.py puts its folder first on sys.path, so a file there named as a standard module would hide it.
        for name in GRAPH:
            self.assertNotIn(name, sys.stdlib_module_names)
            self.assertFalse((ROOT / "tests" / (name + ".py")).exists(), name)

    def test_json_is_parsed_in_common_only(self):
        # common.json_loads caps an integer's digits on every Python, as 3.11 and later do on their own.
        for name in GRAPH:
            if name != "common":
                self.assertFalse("json.loads(" in (FOLDER / (name + ".py")).read_text(encoding="utf-8"), name)

    def test_the_import_graph(self):
        for name in GRAPH:
            tree = parse(name)
            top = set()
            for node in tree.body:
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    top |= siblings(node)
            self.assertEqual(top, GRAPH[name], name)
            self.assertNotIn("signoff", siblings(tree), name)
        left = dict(GRAPH)  # no cycle: some file always imports none of the others left
        while left:
            free = [n for n, deps in left.items() if not deps & set(left)]
            self.assertTrue(free, left)
            for n in free:
                del left[n]

    def test_oslayer_loads_ctypes_inside_its_functions_only(self):
        # It loads on every OS (the tests import it), and the inbox imports it on Windows only (AD-41).
        top = set()
        for node in parse("oslayer").body:
            if isinstance(node, ast.Import):
                top |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                top.add(node.module)
        self.assertNotIn("ctypes", top)
        self.assertIn("ctypes", {a.name for n in ast.walk(parse("oslayer")) if isinstance(n, ast.Import)
                                 for a in n.names})

    def test_a_file_beside_is_imported_inside_a_function_only_where_listed(self):
        # A long run (an inbox, a waiter) holds every module from its start: an import later could meet a plugin
        # folder swapped out under it.
        found = {}
        for name in GRAPH:
            for node in parse(name).body:
                if not isinstance(node, (ast.Import, ast.ImportFrom)) and siblings(node):
                    found[(name, getattr(node, "name", type(node).__name__))] = siblings(node)
        self.assertEqual(found, LATE)

    def test_main_loads_the_rest_in_one_place_after_the_hooks_branches(self):
        main = next(n for n in parse("signoff").body if isinstance(n, ast.FunctionDef) and n.name == "main")
        at = [i for i, n in enumerate(main.body) if siblings(n)]
        # One run of import statements in main's own body, not inside a branch.
        self.assertEqual(at, list(range(at[0], at[0] + 3)))
        self.assertTrue(all(isinstance(main.body[i], ast.ImportFrom) for i in at))
        # Before them, only the hooks' family of commands returns: each branch's test names one of its words.
        words = set()
        for n in main.body[:at[0]]:
            if isinstance(n, ast.If) and any(isinstance(s, ast.Return) for s in n.body):
                words |= {c.value for c in ast.walk(n.test) if isinstance(c, ast.Constant) and isinstance(c.value, str)}
        self.assertEqual(words - {"inbox"}, {"home", "hook", "requests", "done"})

    def test_a_start_without_dont_write_bytecode_flags_writes_no_pycache(self):
        # Signoff writes nothing in the plugin folder: signoff.py turns bytecode off before it imports the others.
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "plugin" / "signoff"
            copy.mkdir(parents=True)
            for p in FOLDER.iterdir():
                if p.is_file():  # the source only: a __pycache__ left there by an older run stays out
                    shutil.copyfile(str(p), str(copy / p.name))
            env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
            env["SIGNOFF_INBOX_HOME"] = str(Path(tmp) / "home")
            script = str(copy / "signoff.py")
            p = subprocess.run([sys.executable, "-I", script, "inbox", "home"], capture_output=True, env=env,
                               timeout=30)
            self.assertEqual((p.returncode, p.stdout.decode().strip()), (0, env["SIGNOFF_INBOX_HOME"]), p.stderr)
            p = subprocess.run([sys.executable, "-I", script, "inbox", "hook"], input=b"{}", capture_output=True,
                               env=env, timeout=30)
            self.assertEqual((p.returncode, p.stdout), (0, b""), p.stderr)
            # A relative folder: exit 1 once every module is loaded, with no inbox asked.
            p = subprocess.run([sys.executable, "-I", script, "inbox", "rows", "relative"], capture_output=True,
                               env=env, timeout=30)
            self.assertEqual((p.returncode, p.stdout), (1, b""), p.stderr)
            self.assertIn(b"absolute folder", p.stderr)
            self.assertEqual(list(Path(tmp).rglob("__pycache__")), [])

    def test_no_test_patches_the_signoff_module_itself(self):
        # signoff.<name> still reads every name, but a patch there reaches no code: patch_all patches where it runs.
        for path in sorted((ROOT / "tests").glob("*.py")):
            for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(n, ast.Call) or not n.args:
                    continue
                first = n.args[0]
                if isinstance(n.func, ast.Attribute) and n.func.attr in ("object", "multiple"):
                    self.assertFalse(isinstance(first, ast.Name) and first.id == "signoff", (path.name, n.lineno))
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    self.assertFalse(first.value.startswith("signoff.") and isinstance(n.func, ast.Attribute)
                                     and n.func.attr == "patch", (path.name, n.lineno))

    def test_patch_all_reaches_every_module_that_binds_the_name(self):
        self.assertEqual({m.__name__ for m in support.MODULES}, set(GRAPH))
        new = object()
        holders = [m for m in support.MODULES if "write_atomic" in vars(m)]
        self.assertGreater(len(holders), 1)
        with patch_all("write_atomic", new):
            for m in holders:
                self.assertIs(vars(m)["write_atomic"], new, m.__name__)
        for m in holders:
            self.assertIsNot(vars(m)["write_atomic"], new, m.__name__)

    def test_patch_all_refuses_a_name_only_signoff_binds(self):
        with self.assertRaises(AssertionError):
            with patch_all("main"):
                pass


if __name__ == "__main__":
    unittest.main()
