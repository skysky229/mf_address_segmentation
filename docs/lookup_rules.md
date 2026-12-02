# Fuzzy lookup (src/lookup.py)

`parse()` cuts an address into pieces and asks `lookup()` what each piece
could be. `lookup()` answers with the database names that are close to the
piece, even when the piece has typos.

```python
build_index(db)                      # once, from the three lists
lookup("ly thoung kiet", "street")   # -> [("Lý Thường Kiệt", 1)]
```

The input is already normalized (lowercase, no accents, see
`docs/normalization_rules.md`). The answer is a list of
`(original database name, distance)`, closest first. The distance is the
number of edits between the input and the name.

## What counts as one edit

| Edit | Example (input → name) |
|---|---|
| Add, remove or change one letter | `dang thai thann` → `Đặng Thái Thân` |
| Swap two neighbouring letters | `ly thoung kiet` → `Lý Thường Kiệt` |
| A missing space | `lythuong kiet` → `Lý Thường Kiệt` |
| An extra space | `ly thu ong kiet` → `Lý Thường Kiệt` |

Each of these examples has distance 1.

How many edits are allowed:

- **In the whole input:** one per 4 characters (spaces count), at most 3.
  So `hcm` (3 characters) must match exactly, while `ly thoung kiet`
  (14 characters) may have up to 3 edits.
- **In one word:** 1 edit, or 2 for words of 6 or more letters. A word that
  contains a digit must match exactly, so `so 8` is never read as `so 9`.
- A missing or extra space only counts when the words on both sides are real
  words from the database.
- Whole words are never added or dropped.

## The index

`build_index()` builds two kinds of trie. A trie is a tree where keys that
start the same share the same path from the root.

**One word trie per field.** Each edge is a whole word, and the names end at
the nodes:

```text
root ─ ly ─ thuong ─ kiet        → Lý Thường Kiệt
     └ dang ─ thai ─ than        → Đặng Thái Thân
```

The keys are the normalized names, so `Thành phố Hồ Chí Minh` is stored as
`ho chi minh`. The short forms in `src/aliases.json` are added as extra keys,
so `hcm` also leads to `Hồ Chí Minh`.

**One character trie for the vocabulary.** The vocabulary holds every distinct
word of every name, stored letter by letter:

```text
root ─ t ─ h ─ u ─ o ─ n ─ g     → thuong
             └ a ─ i             → thai
```

## How lookup() works

Take `lookup("ly thoung kiet", "street")`.

**Step 1: find the near words of each input word.** For `thoung`, walk the
character trie and compute the edit distance to every vocabulary word. This is
the usual edit-distance table, but computed along the trie: the table has one
row per letter of the vocabulary word, so `thuong` and `thai` share the rows
for `t` and `h`. Two checks stop the walk early:

- if every word below a node is too long or too short to be close, skip the
  node;
- if every value in a row is already over the limit, the words below can only
  be worse, so stop.

The result for `thoung` contains `thuong` at distance 1. Each word's result is
kept in a cache, because `parse()` asks about the same words many times.

**Step 2: walk the word trie.** Start at the root and read the input words one
by one. At each node, follow only the children that are near words of the
current input word (or a missing/extra space), and add up the distances:

```text
root ─ ly (0) ─ thuong (1) ─ kiet (0)   total 1 ≤ 3  → Lý Thường Kiệt
```

Every name reached after the last input word, within the limit, is in the
answer.

## Results

On the public test, `python -m tools.evaluate --db data/db/public_db.json
--cases data/public/test.json` gives 200/200 (100%), against 195/200 (97.5%)
with exact matching (see `docs/parse_rules.md`). Average time per address is
1–2 ms.

## Not supported

- An added or dropped word: `thuong kiet` does not match `Lý Thường Kiệt`.
- A typo inside a word that is also missing a space.
- More than one missing or extra space inside one input word.

## Try it

```bash
python -m unittest tests.test_lookup
python -m tools.evaluate --db data/db/public_db.json --cases data/public/test.json
python -m tools.benchmark_lookup        # build and query time on 24,000 names
```
