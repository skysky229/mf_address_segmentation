"""Tests for tools/build_notebook.py: the generated submission scores like the template."""
import ast
import importlib.util
import json
import os
import tempfile
import time
import unittest

from tools.build_notebook import build

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC = os.path.join(ROOT, "data", "public")
GROUP = "Group_test"
TEMPLATE = os.path.join(ROOT, "tools", "template", "GettingStarted_v2.ipynb")


def _read_list(name):
    with open(os.path.join(PUBLIC, name)) as f:  # exactly like the template
        return f.read().strip().splitlines()


class TestBuildNotebook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.ipynb, cls.py = build(GROUP, cls.tmp.name)
        spec = importlib.util.spec_from_file_location("generated_submission", cls.py)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls.solution = mod.Solution(
            list_province=_read_list("list_province.txt"),
            list_ward=_read_list("list_ward.txt"),
            list_street=_read_list("list_street.txt"),
        )
        with open(os.path.join(PUBLIC, "test.json")) as f:
            cls.data = json.load(f)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_public_cases_scored_per_field(self):
        correct = 0
        times = []
        for case in self.data:
            start = time.perf_counter()
            res = self.solution.process(case["address"])
            times.append(time.perf_counter() - start)
            for field in ("province", "ward", "street"):
                self.assertIsInstance(res[field], str)
                correct += int(res[field] == case["result"][field])
        self.assertEqual(len(self.data), 200)
        self.assertEqual(correct, 3 * len(self.data))
        self.assertLess(sum(times) / len(times), 0.01)
        self.assertLess(max(times), 0.1)

    def test_no_none_on_odd_input(self):
        for text in ("", "garbage !!!", "   ", "đđđ", None, 42):
            res = self.solution.process(text)
            self.assertEqual(set(res), {"province", "ward", "street"})
            for v in res.values():
                self.assertIsInstance(v, str)
        self.assertEqual(self.solution.process(""), {"province": "", "ward": "", "street": ""})

    def test_only_class_solution_at_module_level(self):
        with open(self.py, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        names = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
        self.assertEqual(names, ["Solution"])

    def test_notebook_equals_template_except_allowed_changes(self):
        with open(TEMPLATE, encoding="utf-8") as f:
            tpl = json.load(f)
        with open(self.ipynb, encoding="utf-8") as f:
            nb = json.load(f)
        self.assertEqual(nb["metadata"], tpl["metadata"])
        self.assertEqual(nb["nbformat"], tpl["nbformat"])
        self.assertEqual(nb["nbformat_minor"], tpl["nbformat_minor"])
        self.assertEqual(len(nb["cells"]), 7)
        for c in nb["cells"]:
            self.assertEqual(c["outputs"], [])
            self.assertIsNone(c["execution_count"])
        for i in (1, 2, 5, 6):
            self.assertEqual(nb["cells"][i], tpl["cells"][i], f"cell {i}")
        text = ["".join(c["source"]) for c in nb["cells"]]
        t = ["".join(c["source"]) for c in tpl["cells"]]
        self.assertEqual(text[0], t[0].replace("'Group_01'", f"'{GROUP}'"))
        self.assertEqual(text[3], t[3].rstrip("\n") + "\nimport sys\nimport types\n")
        head = "# NOTE: you MUST change this cell\n# New methods / functions must be written under class Solution.\n"
        self.assertTrue(text[4].startswith(head + "class Solution:\n"))
        self.assertTrue(t[4].startswith(head))
        self.assertIn("!pip install editdistance", text[2])

    def test_py_is_cells_0_to_4(self):
        with open(self.ipynb, encoding="utf-8") as f:
            nb = json.load(f)
        with open(self.py, encoding="utf-8") as f:
            py = f.read()
        expected = []
        for c in nb["cells"][:5]:
            lines = "".join(c["source"]).rstrip("\n").split("\n")
            expected.append("\n".join("# " + ln if ln.startswith("!") else ln for ln in lines))
        self.assertEqual(py, "\n\n".join(expected) + "\n")
        self.assertIn("# !pip install editdistance", py)
        self.assertFalse(any(ln.startswith("!") for ln in py.split("\n")))

    def test_does_not_leak_into_sys_modules(self):
        import sys
        before = {k: sys.modules.get(k) for k in ("src", "src.parse")}
        self.solution._load_modules()
        self.assertEqual(before, {k: sys.modules.get(k) for k in ("src", "src.parse")})


if __name__ == "__main__":
    unittest.main()
