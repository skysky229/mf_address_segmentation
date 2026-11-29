"""Benchmark build_index() and lookup() on 24,000 names (owner: person 2).

Usage:
    python -m tools.benchmark_lookup
    python -m tools.benchmark_lookup --n 24000 --db data/db/public_db.json --queries 2000

The street list of --db is padded to --n names made of syllables from that
database, so the names look like real ones.

Three kinds of street query are timed:
    exact   a normalized street name
    typo    the same with one letter deleted (tools.generate.typo)
    miss    the last word of one name followed by the first two words of
            another, which usually matches nothing
Each kind is timed "cold" (near-word cache emptied before every query) and
"warm" (cache already filled).
"""
from __future__ import annotations

import argparse
import random
import time
from typing import Dict, List

from src.db_loader import load_db
from src.lookup import Index, build_index, lookup
from src.normalize import normalize
from tools.generate import typo


def pad_streets(db: Dict[str, List[str]], n: int, rng: random.Random) -> None:
    """Add made-up street names until there are n (changes db in place)."""
    syllables = set()
    for names in db.values():
        for name in names:
            syllables.update(name.split())
    syllables = sorted(syllables)
    taken = set(db["streets"])
    while len(db["streets"]) < n:
        word_count = rng.choice([2, 2, 3, 3, 3, 4])
        name = " ".join(rng.choice(syllables) for _ in range(word_count))
        if name not in taken:
            taken.add(name)
            db["streets"].append(name)


def miss_query(first_name: str, second_name: str) -> str:
    """Last word of the first name + first two words of the second name."""
    first_words = normalize(first_name)
    second_words = normalize(second_name)
    return " ".join(first_words[-1:] + second_words[:2])


def time_queries(queries: List[str], index: Index, cold: bool) -> List[float]:
    """Seconds taken by each street lookup."""
    times = []
    for query in queries:
        if cold:
            index.vocabulary.near_cache.clear()
        start = time.perf_counter()
        lookup(query, "street", index)
        times.append(time.perf_counter() - start)
    return times


def summary(times: List[float]) -> str:
    """Average and maximum in microseconds."""
    average = sum(times) / len(times) * 1e6
    maximum = max(times) * 1e6
    return f"avg {average:6.0f} us  max {maximum:6.0f} us"


def main() -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description="build_index() and lookup() speed")
    parser.add_argument("--n", type=int, default=24000, help="number of street names")
    parser.add_argument("--db", default="data/db/public_db.json", help="database to start from")
    parser.add_argument("--queries", type=int, default=2000, help="queries per kind")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    db = load_db(args.db)
    pad_streets(db, args.n, rng)
    print(f"db: {len(db['provinces'])} provinces, {len(db['wards'])} wards, {len(db['streets'])} streets")

    start = time.perf_counter()
    index = build_index(db)
    print(f"build_index : {time.perf_counter() - start:.3f} s")

    streets = db["streets"]
    queries = {"exact": [], "typo": [], "miss": []}
    for _ in range(args.queries):
        name = rng.choice(streets)
        queries["exact"].append(" ".join(normalize(name)))
        queries["typo"].append(" ".join(normalize(typo(name, rng))))
        queries["miss"].append(miss_query(rng.choice(streets), rng.choice(streets)))

    for kind, kind_queries in queries.items():
        cold = time_queries(kind_queries, index, cold=True)
        warm = time_queries(kind_queries, index, cold=False)
        print(f"lookup {kind:5} : cold {summary(cold)}   warm {summary(warm)}")


if __name__ == "__main__":
    main()
