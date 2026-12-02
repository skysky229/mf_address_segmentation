"""Build the course submission (Colab notebook + .py).

    python -m tools.build_notebook [--group Group_17] [--out submission]

Copies the lecturer's tools/template/GettingStarted_v2.ipynb and changes only:
the team name (cell 0), the imports `class Solution` needs (cell 3) and the
class itself (cell 4), taken from tools/template/solution_class.py.
Writes <out>/<group>/<group>.ipynb and <out>/<group>/<group>.py (cells 0 to 4,
`!` shell lines turned into comments). Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "tools", "template", "GettingStarted_v2.ipynb")
SOLUTION = os.path.join(ROOT, "tools", "template", "solution_class.py")

# stdlib imports the class needs, appended to template cell 3 after `import time`
EXTRA_IMPORTS = (
    "import math",
    "import re",
    "import unicodedata",
    "from collections import namedtuple",
)


def _template():
    with open(TEMPLATE, encoding="utf-8") as f:
        nb = json.load(f)
    if len(nb["cells"]) != 7:
        raise SystemExit("build_notebook: the template must have 7 cells")
    return nb, ["".join(c["source"]) for c in nb["cells"]]


def _replace_once(text: str, old: str, new: str, what: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"build_notebook: expected one {old!r} in template {what}")
    return text.replace(old, new)


def make_cells(group: str, sources: List[str]) -> List[str]:
    """Template cells with only the allowed changes (cells 0, 3 and 4)."""
    cells = list(sources)
    cells[0] = _replace_once(cells[0], "'Group_01'", repr(group), "cell 0")
    cells[3] = cells[3].rstrip("\n") + "\n" + "\n".join(EXTRA_IMPORTS) + "\n"
    head, sep, _ = cells[4].partition("class Solution:\n")
    if not sep:
        raise SystemExit("build_notebook: 'class Solution:' not found in template cell 4")
    with open(SOLUTION, encoding="utf-8") as f:
        body = f.read()
    if not body.startswith("class Solution:\n"):
        raise SystemExit("build_notebook: solution_class.py must start with 'class Solution:'")
    cells[4] = head + body
    return cells


def _py_text(cells: List[str]) -> str:
    out = []
    for c in cells[:5]:
        lines = [("# " + ln if ln.startswith("!") else ln) for ln in c.rstrip("\n").split("\n")]
        out.append("\n".join(lines))
    return "\n\n".join(out) + "\n"


def build(group: str, out: str) -> List[str]:
    template, sources = _template()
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
