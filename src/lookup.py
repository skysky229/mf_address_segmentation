"""Fuzzy lookup against the database lists (owner: person 2).

Interface:
    build_index(db) -> Index
    lookup(text, field, index=None) -> [(entry, distance), ...] sorted by distance

`text` is already normalized (space-joined tokens); lookup() does no cleaning
of its own. Entries returned are the ORIGINAL database strings. field is
"province", "ward" or "street".

Algorithm: every word of every name is stored in a character trie (the
vocabulary), and the names of each field in a word trie, one word per edge.
A walk of the character trie finds, for each query word, the vocabulary words
within a few edits. A walk of the word trie along those words finds the names.
Rules and a worked example are in docs/lookup_rules.md.
"""
from __future__ import annotations

import math
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

from src.normalize import _CFG, normalize  # _CFG: the aliases.json that normalize() loaded

FIELD_TO_KEY = {"province": "provinces", "ward": "wards", "street": "streets"}
ALIAS_TABLES = ("province_aliases", "token_aliases")  # alias -> normalized name

# -------------------------------------------------------------------- limits

MAX_DISTANCE = 3          # edits allowed in a whole name
CHARS_PER_EDIT = 4        # one edit per 4 query characters, spaces included
LONG_WORD = 6             # words this long may take 2 edits, shorter ones 1
SPACE_EDIT_COST = 1       # a missing or an extra space
NEAR_CACHE_SIZE = 100000  # the near-word cache is emptied at this size


def max_distance(text: str) -> int:
    """Edits allowed for a whole query: one per CHARS_PER_EDIT characters, at most MAX_DISTANCE."""
    return min(MAX_DISTANCE, len(text) // CHARS_PER_EDIT)


def word_bound(word: str) -> int:
    """Edits allowed inside one query word."""
    if any(c.isdigit() for c in word):
        return 0  # 'so 8' must never become 'so 9'
    if len(word) >= LONG_WORD:
        return 2
    return 1


# ---------------------------------------------------------------------- trie

class TrieNode:
    """One trie node. Keys are strings (character trie) or tuples of words (word trie)."""

    __slots__ = ("children", "entries", "shortest_key", "longest_key")  # less memory per node

    def __init__(self) -> None:
        self.children: Dict[str, TrieNode] = {}  # next letter or word -> node
        self.entries: List[int] = []             # positions of the keys that end here
        self.shortest_key = math.inf             # shortest key passing through here
        self.longest_key = 0                     # longest key passing through here


def _insert(root: TrieNode, key: Sequence[str], entries: List[int]) -> None:
    """Add `key` to the trie and attach `entries` to its last node."""
    node = root
    for symbol in key:
        if symbol not in node.children:
            node.children[symbol] = TrieNode()
        node = node.children[symbol]
        node.shortest_key = min(node.shortest_key, len(key))
        node.longest_key = max(node.longest_key, len(key))
    for entry in entries:
        if entry not in node.entries:
            node.entries.append(entry)


def _keep_smaller(found: Dict[int, int], entry: int, distance: int) -> None:
    """Store `distance` for `entry` unless a smaller one is stored already."""
    if entry not in found or distance < found[entry]:
        found[entry] = distance


# ------------------------------------------------------------- edit distance
# An edit is: insert, delete or replace a letter, or swap two neighbouring
# letters. row[j] = edits between the key read so far and query[:j]; each trie
# node adds one letter to the key, so each node gets one row.

def _next_row(query: str, letter: str, previous_letter: Optional[str],
              row_above: List[int], row_two_above: Optional[List[int]]) -> List[int]:
    """Edit-distance row after adding `letter` to the key."""
    row = [row_above[0] + 1]
    for j in range(1, len(query) + 1):
        replace = row_above[j - 1] if query[j - 1] == letter else row_above[j - 1] + 1
        delete = row_above[j] + 1  # `letter` is extra in the key
        insert = row[j - 1] + 1    # query[j - 1] is missing from the key
        best = min(replace, delete, insert)
        if row_two_above and j >= 2 and query[j - 1] == previous_letter and query[j - 2] == letter:
            best = min(best, row_two_above[j - 2] + 1)  # swap: 'thoung' -> 'thuong'
        row.append(best)
    return row


def find_near_words(root: TrieNode, word: str, bound: int) -> Dict[int, int]:
    """Return {vocabulary position: distance} for every key within `bound` edits of `word`."""
    found: Dict[int, int] = {}

    def visit(node: TrieNode, letter: str, previous_letter: Optional[str],
              row_above: List[int], row_two_above: Optional[List[int]]) -> None:
        if node.shortest_key > len(word) + bound or node.longest_key < len(word) - bound:
            return  # every key below is too long or too short
        row = _next_row(word, letter, previous_letter, row_above, row_two_above)
        if row[-1] <= bound:
            for entry in node.entries:
                _keep_smaller(found, entry, row[-1])
        if min(row) > bound:
            return  # longer keys cannot do better than this row
        for next_letter, child in node.children.items():
            visit(child, next_letter, letter, row, row_above)

    first_row = list(range(len(word) + 1))  # empty key against word[:j]
    for letter, child in root.children.items():
        visit(child, letter, None, first_row, None)
    return found


# --------------------------------------------------------------- name search

class SpaceEdit(NamedTuple):
    """Read `query_words_used` query words as `name_words`: a space is missing or extra."""

    name_words: Tuple[str, ...]
    query_words_used: int
    cost: int


class WordOptions(NamedTuple):
    """Ways to read the query from one word position on."""

    near_words: Dict[str, int]    # name word -> distance to this query word
    space_edits: List[SpaceEdit]


def _follow(node: TrieNode, words: Tuple[str, ...]) -> Optional[TrieNode]:
    """Node reached by following `words` from `node`, or None."""
    for word in words:
        if word not in node.children:
            return None
        node = node.children[word]
    return node


def _matching_children(node: TrieNode, near_words: Dict[str, int]) -> List[Tuple[TrieNode, int]]:
    """(child, distance) for every near word that is a child of `node`."""
    if len(node.children) < len(near_words):  # loop over the smaller side
        return [(child, near_words[w]) for w, child in node.children.items() if w in near_words]
    return [(node.children[w], d) for w, d in near_words.items() if w in node.children]


def _find_names(root: TrieNode, options: List[WordOptions], bound: int) -> Dict[int, int]:
    """Return {name position: distance} for names the query can be read as within `bound` edits."""
    found: Dict[int, int] = {}

    def visit(node: TrieNode, position: int, spent: int) -> None:
        if position == len(options):  # every query word is read
            for entry in node.entries:
                _keep_smaller(found, entry, spent)
            return
        for child, distance in _matching_children(node, options[position].near_words):
            if spent + distance <= bound:
                visit(child, position + 1, spent + distance)
        for edit in options[position].space_edits:
            child = _follow(node, edit.name_words)
            if child is not None and spent + edit.cost <= bound:
                visit(child, position + edit.query_words_used, spent + edit.cost)

    visit(root, 0, 0)
    return found


# --------------------------------------------------------------------- index

class Vocabulary(NamedTuple):
    """Every distinct word of every name, in a character trie."""

    words: List[str]                    # position -> word
    word_set: Set[str]
    trie: TrieNode
    near_cache: Dict[str, WordOptions]  # query word -> its options, filled by lookup()


class FieldIndex(NamedTuple):
    """Word trie of one field; trie entries are positions in `names`."""

    trie: TrieNode
    names: List[str]


class Index(NamedTuple):
    """One word trie per field and the shared vocabulary."""

    fields: Dict[str, FieldIndex]
    vocabulary: Vocabulary


_cache: Optional[Index] = None  # last index built; used when lookup() gets no index


def _unique_names(entries) -> List[str]:
    """Strings of a database list, duplicates dropped, order kept."""
    if not isinstance(entries, (list, tuple)):
        return []
    names: List[str] = []
    seen: Set[str] = set()
    for entry in entries:
        if isinstance(entry, str) and entry not in seen:
            seen.add(entry)
            names.append(entry)
    return names


def _name_keys(names: List[str]) -> Dict[Tuple[str, ...], List[int]]:
    """Normalized key -> positions of the names with that key."""
    keys: Dict[Tuple[str, ...], List[int]] = {}
    for position, name in enumerate(names):
        key = tuple(normalize(name))
        if key:
            keys[key] = keys.get(key, []) + [position]
    return keys


def _add_alias_keys(keys: Dict[Tuple[str, ...], List[int]]) -> None:
    """Add the aliases of aliases.json as extra keys: 'hcm' -> the 'ho chi minh' names (in place)."""
    for table in ALIAS_TABLES:
        for alias, expansion in _CFG.get(table, {}).items():
            target = tuple(expansion.split())
            if target in keys:  # only aliases of names in this list
                alias_key = tuple(alias.split())
                keys[alias_key] = keys.get(alias_key, []) + keys[target]


def _word_trie(keys: Dict[Tuple[str, ...], List[int]]) -> TrieNode:
    """Word trie holding the given keys."""
    root = TrieNode()
    for key, positions in keys.items():
        _insert(root, key, positions)
    return root


def build_vocabulary(words: List[str]) -> Vocabulary:
    """Character trie holding the given words."""
    root = TrieNode()
    for position, word in enumerate(words):
        _insert(root, word, [position])
    return Vocabulary(list(words), set(words), root, {})


def build_index(db: Dict[str, List[str]]) -> Index:
    """Build the index for all three fields and keep it as the module cache."""
    global _cache
    if not isinstance(db, dict):
        db = {}
    fields: Dict[str, FieldIndex] = {}
    all_keys: List[Tuple[str, ...]] = []
    for field, db_key in FIELD_TO_KEY.items():
        names = _unique_names(db.get(db_key))
        keys = _name_keys(names)
        _add_alias_keys(keys)
        fields[field] = FieldIndex(_word_trie(keys), names)
        all_keys.extend(keys)
    _cache = Index(fields, build_vocabulary(_distinct_words(all_keys)))
    return _cache


def _distinct_words(keys: List[Tuple[str, ...]]) -> List[str]:
    """Every word of the keys once, in first-seen order."""
    words: List[str] = []
    seen: Set[str] = set()
    for key in keys:
        for word in key:
            if word not in seen:
                seen.add(word)
                words.append(word)
    return words


# -------------------------------------------------------------------- lookup

def _near_words(vocabulary: Vocabulary, word: str) -> Dict[str, int]:
    """Vocabulary word -> distance, for the words within word_bound(word) edits of `word`."""
    found = find_near_words(vocabulary.trie, word, word_bound(word))
    return {vocabulary.words[position]: distance for position, distance in found.items()}


def _missing_space_edits(vocabulary: Vocabulary, word: str) -> List[SpaceEdit]:
    """Ways to cut `word` into two vocabulary words: 'namky' -> 'nam ky'."""
    edits = []
    for cut in range(1, len(word)):
        left, right = word[:cut], word[cut:]
        if left in vocabulary.word_set and right in vocabulary.word_set:
            edits.append(SpaceEdit((left, right), 1, SPACE_EDIT_COST))
    return edits


def _extra_space_edit(vocabulary: Vocabulary, word: str, next_word: str) -> Optional[SpaceEdit]:
    """`word` + `next_word` as one vocabulary word ('kh oi' -> 'khoi'), or None."""
    joined = word + next_word
    if joined in vocabulary.word_set:
        return SpaceEdit((joined,), 2, SPACE_EDIT_COST)
    return None


def _cached_options(vocabulary: Vocabulary, word: str) -> WordOptions:
    """Options of `word` on its own, computed once and kept in the cache."""
    if word not in vocabulary.near_cache:
        if len(vocabulary.near_cache) >= NEAR_CACHE_SIZE:
            vocabulary.near_cache.clear()
        vocabulary.near_cache[word] = WordOptions(_near_words(vocabulary, word),
                                                  _missing_space_edits(vocabulary, word))
    return vocabulary.near_cache[word]


def _query_options(vocabulary: Vocabulary, words: List[str]) -> List[WordOptions]:
    """Options at every query position."""
    options = []
    for i, word in enumerate(words):
        word_options = _cached_options(vocabulary, word)
        extra = _extra_space_edit(vocabulary, word, words[i + 1]) if i + 1 < len(words) else None
        if extra is not None:  # new object: the cached options must not change
            word_options = WordOptions(word_options.near_words, word_options.space_edits + [extra])
        options.append(word_options)
    return options


def lookup(text: str, field: str, index: Optional[Index] = None) -> List[Tuple[str, int]]:
    """Return (entry, distance) for every entry within the edit bound of `text`, closest first."""
    index = index if index is not None else _cache
    if not isinstance(text, str) or not isinstance(field, str) or not isinstance(index, Index):
        return []
    if field not in index.fields or not text.split():
        return []
    target = index.fields[field]
    found = _find_names(target.trie, _query_options(index.vocabulary, text.split()), max_distance(text))
    ranked = sorted((distance, position) for position, distance in found.items())  # ties: database order
    return [(target.names[position], distance) for distance, position in ranked]
