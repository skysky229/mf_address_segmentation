"""Tests for src/lookup.py (owner: person 2).

A small list plus typo'd queries, checking the expected entries and distances.
Queries are written as normalize() returns them (lowercase, no accents).
"""
import math
import random
import unittest
from unittest import mock

from src import lookup as lookup_module
from src.lookup import Index, build_index, build_vocabulary, find_near_words, lookup, max_distance, word_bound

HCM = "Thành phố Hồ Chí Minh"
HA_NOI = "Hà Nội"
DA_NANG = "Đà Nẵng"
BEN_THANH = "Phường Bến Thành"
NKKN = "Nam Kỳ Khởi Nghĩa"
LY_THUONG_KIET = "Lý Thường Kiệt"
LE_LOI = "Lê Lợi"
LE_LAI = "Lê Lai"
TRAN = "Trần Hưng Đạo"
TRAN_TYPO = "Trấn Hưng Đạo"  # same normalized form as TRAN, later in the list
DANG_THAI_THAN = "Đặng Thái Thân"
HAI_BA_TRUNG = "Hai Bà Trưng"
SO_8 = "Đường Số 8"

DB = {
    "provinces": [HCM, HA_NOI, DA_NANG, "Tỉnh Bình Dương"],
    "wards": [BEN_THANH, "Phường 1", "Phường 12"],
    "streets": [NKKN, LY_THUONG_KIET, LE_LOI, LE_LAI, TRAN, TRAN_TYPO, DANG_THAI_THAN, HAI_BA_TRUNG, SO_8],
}


# ---------------------------------------------------------------- reference implementations

def reference_edit_distance(a: str, b: str) -> int:
    """Textbook full-table edit distance with swaps (optimal string alignment)."""
    table = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        table[i][0] = i
    for j in range(len(b) + 1):
        table[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            replace_cost = 0 if a[i - 1] == b[j - 1] else 1
            table[i][j] = min(table[i - 1][j] + 1,                  # delete
                              table[i][j - 1] + 1,                  # insert
                              table[i - 1][j - 1] + replace_cost)   # replace
            if i >= 2 and j >= 2 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                table[i][j] = min(table[i][j], table[i - 2][j - 2] + 1)  # swap
    return table[len(a)][len(b)]


def reference_name_distance(query: str, name: str) -> float:
    """Cheapest reading of the query words as the name words, by the rules of src/lookup.py.

    best[i][j] = cheapest way to read query words i, i+1, ... as name words j, j+1, ...
    (infinity if it is impossible).
    """
    q = query.split()
    n = name.split()
    best = [[math.inf] * (len(n) + 2) for _ in range(len(q) + 2)]
    best[len(q)][len(n)] = 0
    for i in range(len(q) - 1, -1, -1):
        for j in range(len(n) - 1, -1, -1):
            distance = reference_edit_distance(q[i], n[j])
            if distance <= word_bound(q[i]):
                best[i][j] = min(best[i][j], distance + best[i + 1][j + 1])
            if j + 1 < len(n) and q[i] == n[j] + n[j + 1]:         # missing space
                best[i][j] = min(best[i][j], 1 + best[i + 1][j + 2])
            if i + 1 < len(q) and q[i] + q[i + 1] == n[j]:         # extra space
                best[i][j] = min(best[i][j], 1 + best[i + 2][j + 1])
    return best[0][0]


# ---------------------------------------------------------------- tests

class TestExact(unittest.TestCase):
    def setUp(self):
        self.index = build_index(DB)

    def test_exact_returns_original_string(self):
        self.assertEqual(lookup("nam ky khoi nghia", "street", self.index), [(NKKN, 0)])

    def test_prefix_of_database_name_is_not_part_of_the_key(self):
        self.assertEqual(lookup("ben thanh", "ward", self.index), [(BEN_THANH, 0)])
        self.assertEqual(lookup("ho chi minh", "province", self.index), [(HCM, 0)])

    def test_names_with_the_same_key_come_in_database_order(self):
        self.assertEqual(lookup("tran hung dao", "street", self.index), [(TRAN, 0), (TRAN_TYPO, 0)])

    def test_unknown_returns_empty(self):
        self.assertEqual(lookup("hai ba trieu dong", "street", self.index), [])

    def test_unknown_field_returns_empty(self):
        self.assertEqual(lookup("ben thanh", "district", self.index), [])

    def test_fields_are_separate(self):
        self.assertEqual(lookup("ben thanh", "street", self.index), [])
        self.assertEqual(lookup("binh duong", "province", self.index), [("Tỉnh Bình Dương", 0)])
        self.assertEqual(lookup("binh duong", "ward", self.index), [])


class TestTypos(unittest.TestCase):
    """Typo'd queries: expected entries and distances."""

    CASES = [
        # query, field, expected hits
        ("nam ky koi nghia", "street", [(NKKN, 1)]),              # deleted letter
        ("nam ky khoii nghia", "street", [(NKKN, 1)]),            # inserted letter
        ("nam ky khoi nghie", "street", [(NKKN, 1)]),             # replaced letter
        ("nam ky koi ngia", "street", [(NKKN, 2)]),               # one typo in two words
        ("ang thai than", "street", [(DANG_THAI_THAN, 1)]),       # OCR lost the first letter
        ("e loi", "street", [(LE_LOI, 1)]),                       # ... of a two-letter word
        ("ly thoung kiet", "street", [(LY_THUONG_KIET, 1)]),      # swapped neighbours = 1 edit
        ("nam ky khoi ngiha", "street", [(NKKN, 1)]),             # swap in a short word
        ("le loi", "street", [(LE_LOI, 0), (LE_LAI, 1)]),         # sorted by distance
        ("le lo", "street", [(LE_LOI, 1)]),                       # "lai" is 2 edits from "lo"
        ("tran hung dau", "street", [(TRAN, 1), (TRAN_TYPO, 1)]),
        ("namky khoi nghia", "street", [(NKKN, 1)]),              # missing space
        ("hai batrung", "street", [(HAI_BA_TRUNG, 1)]),
        ("nam ky kh oi nghia", "street", [(NKKN, 1)]),            # extra space
        ("namky koi nghia", "street", [(NKKN, 2)]),               # missing space and a typo
        ("ben thnh", "ward", [(BEN_THANH, 1)]),
        ("benthanh", "ward", [(BEN_THANH, 1)]),
        ("ha noj", "province", [(HA_NOI, 1)]),
        ("ho chi mnh", "province", [(HCM, 1)]),
    ]

    def setUp(self):
        self.index = build_index(DB)

    def test_typo_cases(self):
        for query, field, expected in self.CASES:
            with self.subTest(query=query):
                self.assertEqual(lookup(query, field, self.index), expected)


class TestBounds(unittest.TestCase):
    def setUp(self):
        self.index = build_index(DB)

    def test_total_bound_grows_with_query_length(self):
        cases = [("", 0), ("abc", 0), ("abcd", 1), ("abcdefg", 1), ("abcdefgh", 2),
                 ("abcdefghijk", 2), ("abcdefghijkl", 3), ("a" * 40, 3)]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(max_distance(text), expected)

    def test_word_bound_grows_with_word_length(self):
        cases = [("e", 1), ("an", 1), ("khoi", 1), ("nghia", 1), ("thuong", 2), ("nghieng", 2)]
        for word, expected in cases:
            with self.subTest(word=word):
                self.assertEqual(word_bound(word), expected)

    def test_numbers_must_match_exactly(self):
        for word in ["1", "12", "8a", "30/4"]:
            with self.subTest(word=word):
                self.assertEqual(word_bound(word), 0)
        self.assertEqual(lookup("so 9", "street", self.index), [])
        self.assertEqual(lookup("so 8", "street", self.index), [(SO_8, 0)])
        self.assertEqual(lookup("sp 8", "street", self.index), [(SO_8, 1)])

    def test_short_query_must_match_exactly(self):
        self.assertEqual(lookup("hcn", "province", self.index), [])  # 3 characters: no edit allowed
        self.assertEqual(lookup("13", "ward", self.index), [])
        self.assertEqual(lookup("12", "ward", self.index), [("Phường 12", 0)])

    def test_more_edits_than_the_total_bound(self):
        # 1 edit in each of 4 words: every word is within its own bound, the total (3) is not
        self.assertEqual(lookup("nnam kyy khooi nghiaa", "street", self.index), [])

    def test_more_edits_than_the_word_bound(self):
        self.assertEqual(lookup("nam ky kh nghia", "street", self.index), [])  # "kh" is 2 edits from "khoi"

    def test_glued_halves_must_be_exact_words(self):
        self.assertEqual(lookup("namky koi nghia", "street", self.index), [(NKKN, 2)])
        self.assertEqual(lookup("namki khoi nghia", "street", self.index), [])  # "ki" is not a known word

    def test_extra_words_are_not_dropped(self):
        self.assertEqual(lookup("nam ky khoi nghia ben", "street", self.index), [])
        self.assertEqual(lookup("ky khoi nghia", "street", self.index), [])


class TestAliases(unittest.TestCase):
    def setUp(self):
        self.index = build_index(DB)

    def test_province_alias_keys(self):
        cases = [("hcm", HCM), ("tphcm", HCM), ("sai gon", HCM), ("hn", HA_NOI), ("danang", DA_NANG)]
        for alias, expected in cases:
            with self.subTest(alias=alias):
                self.assertEqual(lookup(alias, "province", self.index), [(expected, 0)])

    def test_token_alias_keys(self):
        self.assertEqual(lookup("nkkn", "street", self.index), [(NKKN, 0)])

    def test_alias_keys_only_in_the_field_of_their_name(self):
        self.assertEqual(lookup("hcm", "street", self.index), [])
        self.assertEqual(lookup("nkkn", "province", self.index), [])

    def test_alias_of_a_name_missing_from_the_list_is_not_added(self):
        index = build_index({"provinces": [HA_NOI]})
        self.assertEqual(lookup("hcm", "province", index), [])
        self.assertEqual(lookup("hn", "province", index), [(HA_NOI, 0)])


class TestBadInput(unittest.TestCase):
    def setUp(self):
        self.index = build_index(DB)

    def test_bad_queries_return_empty(self):
        for text in [None, 12, "", "   "]:
            with self.subTest(text=text):
                self.assertEqual(lookup(text, "street", self.index), [])

    def test_bad_field_returns_empty(self):
        for field in [None, ["street"], "streets"]:
            with self.subTest(field=field):
                self.assertEqual(lookup("le loi", field, self.index), [])

    def test_bad_index_returns_empty(self):
        self.assertEqual(lookup("le loi", "street", {"street": {}}), [])

    def test_bad_database_builds_an_empty_index(self):
        for db in [None, {}, {"streets": "Lê Lợi"}, {"streets": [None, 3, ""]}]:
            with self.subTest(db=db):
                index = build_index(db)
                self.assertIsInstance(index, Index)
                self.assertEqual(lookup("le loi", "street", index), [])

    def test_duplicate_names_are_returned_once(self):
        index = build_index({"streets": [LE_LOI, LE_LOI]})
        self.assertEqual(lookup("le loi", "street", index), [(LE_LOI, 0)])

    def test_near_word_cache_is_emptied_when_full(self):
        with mock.patch.object(lookup_module, "NEAR_CACHE_SIZE", 2):
            for query in ["le loi", "le lai", "nam ky koi nghia"]:
                lookup(query, "street", self.index)
                self.assertLessEqual(len(self.index.vocabulary.near_cache), 2)
            self.assertEqual(lookup("le loi", "street", self.index), [(LE_LOI, 0), (LE_LAI, 1)])

    def test_lookup_without_index_uses_the_last_index_built(self):
        build_index({"streets": [LE_LAI]})
        self.assertEqual(lookup("le lai", "street"), [(LE_LAI, 0)])
        build_index(DB)
        self.assertEqual(lookup("le lai", "street"), [(LE_LAI, 0), (LE_LOI, 1)])


class TestAgainstReference(unittest.TestCase):
    """The trie searches must give exactly what the reference implementations give."""

    LETTERS = "abcn"  # few letters, so random words are often close to each other

    def setUp(self):
        self.rng = random.Random(7)

    def random_word(self, shortest=1, longest=7):
        length = self.rng.randint(shortest, longest)
        letters = [self.rng.choice(self.LETTERS) for _ in range(length)]
        return "".join(letters)

    def typo(self, word):
        """The word with one random insertion, deletion, replacement or swap."""
        i = self.rng.randrange(len(word))
        kind = self.rng.choice(["insert", "delete", "replace", "swap"])
        if kind == "insert":
            return word[:i] + self.rng.choice(self.LETTERS) + word[i:]
        if kind == "delete" and len(word) > 1:
            return word[:i] + word[i + 1:]
        if kind == "swap" and i + 1 < len(word):
            return word[:i] + word[i + 1] + word[i] + word[i + 2:]
        return word[:i] + self.rng.choice(self.LETTERS) + word[i + 1:]

    def noisy(self, name):
        """The name with random typos, and sometimes two words glued or one word split."""
        words = []
        for word in name.split():
            if self.rng.random() < 0.4:
                word = self.typo(word)
            words.append(word)
        roll = self.rng.random()
        if roll < 0.2 and len(words) >= 2:
            words = [words[0] + words[1]] + words[2:]
        elif roll < 0.4 and len(words[0]) >= 2:
            cut = self.rng.randrange(1, len(words[0]))
            words = [words[0][:cut], words[0][cut:]] + words[1:]
        return " ".join(words)

    def test_near_word_search_matches_full_table(self):
        words = sorted(set(self.random_word() for _ in range(300)))
        vocabulary = build_vocabulary(words)
        for _ in range(300):
            query = self.random_word()
            bound = self.rng.randint(0, 3)
            expected = {}
            for position, word in enumerate(words):
                distance = reference_edit_distance(query, word)
                if distance <= bound:
                    expected[position] = distance
            with self.subTest(query=query, bound=bound):
                self.assertEqual(find_near_words(vocabulary.trie, query, bound), expected)

    def test_edits_in_the_middle_of_a_word(self):
        vocabulary = build_vocabulary(["abxcd", "acbd"])  # an insertion, and a swap
        self.assertEqual(find_near_words(vocabulary.trie, "abcd", 1), {0: 1, 1: 1})

    def test_lookup_matches_the_reference(self):
        names = set()
        for _ in range(300):
            word_count = self.rng.randint(1, 3)
            names.add(" ".join(self.random_word(2, 5) for _ in range(word_count)))
        names = sorted(names)
        index = build_index({"streets": names})
        for _ in range(300):
            query = self.noisy(self.rng.choice(names))
            expected = []
            for name in names:
                distance = reference_name_distance(query, name)
                if distance <= max_distance(query):
                    expected.append((distance, name))
            expected.sort()
            with self.subTest(query=query):
                self.assertEqual(lookup(query, "street", index), [(name, d) for d, name in expected])


if __name__ == "__main__":
    unittest.main()
