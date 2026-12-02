"""Build the course submission (Colab notebook + .py) from src/.

    python -m tools.build_notebook [--group Group_xx] [--out submission]

Writes <out>/<group>/<group>.ipynb and <out>/<group>/<group>.py. src/ stays the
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

CELL0 = (
    "# Change your team name to Group_xx\n"
    "TEAM_NAME = '{group}'\n"
)

CELL1 = (
    "# NOTE: you CAN change this cell\n"
    "# If you want to use your own database, download it here\n"
    "# We use only the lecturer's lists, so there is nothing to download.\n"
)

CELL2 = (
    "# NOTE: you CAN change this cell\n"
    "# Add more to your needs\n"
    "# you must place ALL pip install here\n"
    "# Nothing to install: the solution uses only the Python standard library.\n"
)

CELL3 = (
    "# NOTE: you CAN change this cell\n"
    "# import your library here\n"
    "import sys\n"
    "import time\n"
    "import types\n"
)

CELL5 = '''\
# Download public test
# (replaced at grading; only here so the notebook runs by itself)
!rm -rf test.json
!gdown --fuzzy https://drive.google.com/file/d/18qzaHmx9-fcKPi4gTq304G2JvXy_g6XW/view?usp=sharing -O test.json
!gdown --fuzzy https://drive.google.com/file/d/1PHRkRLRaO2vFivLbcPJsaxjvZ7K_I3lU/view?usp=drive_link -O list_province.txt
# TODO: paste the two download URLs from the original GettingStarted_v2 template
# (they were not captured). Without them list_ward.txt / list_street.txt are missing.
# !gdown --fuzzy <URL of list_ward.txt> -O list_ward.txt
# !gdown --fuzzy <URL of list_street.txt> -O list_street.txt
'''

CELL6 = '''\
# Scoring cell (replaced at grading). Reconstructed from the part of the template
# that was captured; the end follows the documented rules: per-field correct counts,
# score = correct / (3 * cases) * 10, average / max time per call.
def _judge_normalize(s: str, context=None):
    return s

EXCEL_FILE = f'{TEAM_NAME}.xlsx'

import json
import time
with open('test.json') as f:
    data = json.load(f)

with open("list_province.txt") as f:
    list_province = f.read().strip().splitlines()

with open("list_ward.txt") as f:
    list_ward = f.read().strip().splitlines()

with open("list_street.txt") as f:
    list_street = f.read().strip().splitlines()

summary_only = True
df = []
solution = Solution(
    list_province=list_province,
    list_ward=list_ward,
    list_street=list_street,
)
timer = []
correct = 0
for test_idx, data_point in enumerate(data):
    address = data_point["address"]

    ok = 0
    try:
        answer = data_point["result"]
        answer["province_normalized"] = _judge_normalize(answer["province"])
        answer["ward_normalized"] = _judge_normalize(answer["ward"])
        answer["street_normalized"] = _judge_normalize(answer["street"])

        start = time.perf_counter_ns()
        result = solution.process(address)
        finish = time.perf_counter_ns()
        timer.append(finish - start)
        result["province_normalized"] = _judge_normalize(result["province"])
        result["ward_normalized"] = _judge_normalize(result["ward"])
        result["street_normalized"] = _judge_normalize(result["street"])

        province_correct = int(answer["province_normalized"] == result["province_normalized"])
        ward_correct = int(answer["ward_normalized"] == result["ward_normalized"])
        street_correct = int(answer["street_normalized"] == result["street_normalized"])
        ok = province_correct + ward_correct + street_correct
        correct += ok
        df.append({
            "address": address,
            "province_correct": province_correct,
            "ward_correct": ward_correct,
            "street_correct": street_correct,
            "time_ms": (finish - start) / 1e6,
        })
    except Exception as e:
        if not summary_only:
            print(f"case {test_idx} failed: {e}")

total = 3 * len(data)
score = correct / total * 10 if total else 0.0
print(f"Per-field correct: province {sum(r['province_correct'] for r in df)}, "
      f"ward {sum(r['ward_correct'] for r in df)}, "
      f"street {sum(r['street_correct'] for r in df)} (of {len(data)})")
print(f"Correct fields: {correct}/{total}")
print(f"Score: {score:.2f}/10")
if timer:
    print(f"Time per call: avg {sum(timer) / len(timer) / 1e9:.6f} s, max {max(timer) / 1e9:.6f} s")
'''

SOLUTION_HEAD = '''\
# NOTE: you MUST change this cell
# New methods / functions must be written under class Solution.
class Solution:
    # ---- sources of src/*.py and src/aliases.json, embedded verbatim by tools/build_notebook.py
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

        # preprocess: load the embedded modules, clean the lists, build the index once
        self._load_modules()
        self.db = {
            "provinces": self._clean(list_province),
            "wards": self._clean(list_ward),
            "streets": self._clean(list_street),
        }
        self._parse("", self.db)  # warm up: builds the index so the first timed call is fast

    @staticmethod
    def _clean(values):
        # same as src/db_loader._clean: strip, drop blanks and duplicates, keep order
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
        # exec the embedded sources into modules src, src.normalize, src.lookup, src.parse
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
            # leave the interpreter's module table as we found it
            for n, old in saved.items():
                if old is None:
                    sys.modules.pop(n, None)
                else:
                    sys.modules[n] = old

    def process(self, s: str):
        # answer for one address; never raises, never returns None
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


def cell(kind: str, source: str) -> dict:
    lines = source.splitlines(keepends=True)
    base = {"cell_type": kind, "metadata": {}, "source": lines}
    if kind == "code":
        base.update({"execution_count": None, "outputs": []})
    return base


def build(group: str, out: str) -> List[str]:
    cells = [
        CELL0.format(group=group),
        CELL1,
        CELL2,
        CELL3,
        solution_cell(),
        CELL5,
        CELL6,
    ]
    nb = {
        "cells": [cell("code", c) for c in cells],
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    for c in nb["cells"]:
        c["id"] = f"cell-{nb['cells'].index(c)}"
    folder = os.path.join(out, group)
    os.makedirs(folder, exist_ok=True)
    ipynb = os.path.join(folder, group + ".ipynb")
    py = os.path.join(folder, group + ".py")
    with open(ipynb, "w", encoding="utf-8") as f:
        json.dump(nb, f, ensure_ascii=False, indent=1)
        f.write("\n")
    with open(py, "w", encoding="utf-8") as f:
        f.write("\n\n".join(c.rstrip("\n") for c in (cells[0], cells[3], cells[4])) + "\n")
    return [ipynb, py]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--group", default="Group_xx", help="team name (default Group_xx)")
    ap.add_argument("--out", default="submission", help="output folder (default submission/)")
    args = ap.parse_args(argv)
    for path in build(args.group, args.out):
        print("wrote", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
