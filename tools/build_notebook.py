"""Build the course submission (Colab notebook + .py) from src/.

    python -m tools.build_notebook [--group Group_17] [--out submission]

Reads the lecturer's tools/template/GettingStarted_v2.ipynb and changes only the
team name, the imports and class Solution. Writes <out>/<group>/<group>.ipynb and <out>/<group>/<group>.py. src/ stays the
source of truth: the sources of src/normalize.py, src/lookup.py and src/parse.py
and src/aliases.json are embedded as string constants inside `class Solution`
(the template allows new code only under that class). Solution.__init__ execs
them into module objects named src.*, so the code runs unchanged and nothing is
read from disk. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# normalize.py loads aliases.json from disk; the build swaps exactly these lines
# for a load from the embedded text (and fails loudly if they ever change).
_ALIAS_LOAD = (
    '_ALIAS_PATH = os.path.join(os.path.dirname(__file__), "aliases.json")\n'
    'with open(_ALIAS_PATH, encoding="utf-8") as _f:\n'
    '    _CFG = json.load(_f)\n'
)
_ALIAS_EMBEDDED = (
    '# build_notebook: aliases.json text is injected by Solution (no file access)\n'
    '_CFG = json.loads(_ALIASES_JSON)\n'
)

SOLUTION_HEAD = '''\
class Solution:
{constants}

    def __init__(
        self,
        list_province: list[str],
        list_ward: list[str],
        list_street: list[str]
    ): # list province, ward, street
        self.list_province = list_province
        self.list_ward = list_ward
        self.list_street = list_street

        self._load_modules()
        self.db = {
            "provinces": self._clean(list_province),
            "wards": self._clean(list_ward),
            "streets": self._clean(list_street),
        }
        self._parse("", self.db)

    @staticmethod
    def _clean(values):
        seen = set()
        out = []
        for v in values:
            if not isinstance(v, str):
                continue
            s = v.strip().lstrip("\\ufeff").strip()
            if s and s not in seen:
                seen.add(s)
                out.append(s)
        return out

    def _load_modules(self):
        names = ("src", "src.normalize", "src.lookup", "src.parse")
        saved = {n: sys.modules.get(n) for n in names}
        try:
            pkg = types.ModuleType("src")
            pkg.__path__ = []
            sys.modules["src"] = pkg
            for short, source in (
                ("normalize", self._SRC_NORMALIZE),
                ("lookup", self._SRC_LOOKUP),
                ("parse", self._SRC_PARSE),
            ):
                mod = types.ModuleType("src." + short)
                mod.__package__ = "src"
                if short == "normalize":
                    mod._ALIASES_JSON = self._ALIASES_JSON
                sys.modules["src." + short] = mod
                setattr(pkg, short, mod)
                exec(compile(source, "<src/%s.py>" % short, "exec"), mod.__dict__)
            self._parse = sys.modules["src.parse"].parse
        finally:
            for n, old in saved.items():
                if old is None:
                    sys.modules.pop(n, None)
                else:
                    sys.modules[n] = old

    def process(self, s: str):
        try:
            res = self._parse(s, self.db) or {}
        except Exception:
            res = {}
        out = {}
        for key in ("province", "ward", "street"):
            val = res.get(key)
            out[key] = val if isinstance(val, str) else ""
        return out
'''


def _read(rel: str) -> str:
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def _literal(name: str, text: str) -> str:
    """Python source for `    name = (...)`: one repr() per line, exact round trip."""
    lines = text.splitlines(keepends=True)
    body = "\n".join("        " + repr(line) for line in lines) or "        ''"
    return f"    {name} = (\n{body}\n    )"


def solution_cell() -> str:
    normalize = _read("src/normalize.py")
    if normalize.count(_ALIAS_LOAD) != 1:
        raise SystemExit("build_notebook: the _ALIAS_PATH/open lines in src/normalize.py "
                         "changed; update _ALIAS_LOAD in tools/build_notebook.py")
    normalize = normalize.replace(_ALIAS_LOAD, _ALIAS_EMBEDDED)
    aliases = _read("src/aliases.json")
    json.loads(aliases)  # fail now, not in Colab
    constants = "\n\n".join([
        _literal("_ALIASES_JSON", aliases),
        _literal("_SRC_NORMALIZE", normalize),
        _literal("_SRC_LOOKUP", _read("src/lookup.py")),
        _literal("_SRC_PARSE", _read("src/parse.py")),
    ])
    return SOLUTION_HEAD.replace("{constants}", constants)


TEMPLATE = os.path.join(ROOT, "tools", "template", "GettingStarted_v2.ipynb")


def _template_cells(path: str = TEMPLATE):
    with open(path, encoding="utf-8") as f:
        nb = json.load(f)
    if len(nb["cells"]) != 7:
        raise SystemExit("build_notebook: the template must have 7 cells")
    return nb, ["".join(c["source"]) for c in nb["cells"]]


def _replace_once(text: str, old: str, new: str, what: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"build_notebook: expected one {old!r} in template {what}")
    return text.replace(old, new)


def make_cells(group: str, template_sources: List[str]) -> List[str]:
    """Template cells with only the allowed changes (cells 0, 3 and 4)."""
    cells = list(template_sources)
    cells[0] = _replace_once(cells[0], "'Group_01'", repr(group), "cell 0")
    cells[3] = cells[3].rstrip("\n") + "\nimport sys\nimport types\n"
    marker = "class Solution:\n"
    head, sep, _ = cells[4].partition(marker)
    if not sep:
        raise SystemExit("build_notebook: 'class Solution:' not found in template cell 4")
    cells[4] = head + solution_cell()
    return cells


def _py_text(cells: List[str]) -> str:
    """Cells 0 to 4 as a .py: shell lines (!) become comments."""
    out = []
    for c in cells[:5]:
        lines = [("# " + ln if ln.startswith("!") else ln) for ln in c.rstrip("\n").split("\n")]
        out.append("\n".join(lines))
    return "\n\n".join(out) + "\n"


def build(group: str, out: str) -> List[str]:
    template, sources = _template_cells()
    cells = make_cells(group, sources)
    nb = json.loads(json.dumps(template))
    for c, text in zip(nb["cells"], cells):
        c["source"] = text.splitlines(keepends=True)
        c["outputs"] = []
        c["execution_count"] = None
    folder = os.path.join(out, group)
    os.makedirs(folder, exist_ok=True)
    ipynb = os.path.join(folder, group + ".ipynb")
    py = os.path.join(folder, group + ".py")
    with open(ipynb, "w", encoding="utf-8") as f:
        json.dump(nb, f, ensure_ascii=False, indent=1)
        f.write("\n")
    with open(py, "w", encoding="utf-8") as f:
        f.write(_py_text(cells))
    return [ipynb, py]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--group", default="Group_17", help="team name (default Group_17)")
    ap.add_argument("--out", default="submission", help="output folder (default submission/)")
    args = ap.parse_args(argv)
    for path in build(args.group, args.out):
        print("wrote", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
