# Change your team name to Group_xx
TEAM_NAME = 'Group_17'

# NOTE: you CAN change this cell
# If you want to use your own database, download it here
# !gdown ...

# NOTE: you CAN change this cell
# Add more to your needs
# you must place ALL pip install here
# !pip install editdistance

# NOTE: you CAN change this cell
# import your library here
import time
import math
import re
import unicodedata
from collections import namedtuple

# NOTE: you MUST change this cell
# New methods / functions must be written under class Solution.
class Solution:
    # ------------------------------------------------------------ constants
    # vocabulary (copy of src/aliases.json)
    _CFG = {
        "prefixes": {
            "ward": [
                "phường",
                "p",
                "xã",
                "x",
                "thị trấn",
                "tt",
                "khu phố",
                "kp",
                "tổ",
                "thôn"
            ],
            "province": [
                "tỉnh",
                "t",
                "thành phố",
                "tp"
            ],
            "district": [
                "thị xã",
                "tx",
                "quận",
                "q",
                "huyện",
                "h"
            ],
            "street": [
                "đường",
                "đ",
                "d",
                "phố",
                "ngõ",
                "hẻm",
                "ngách",
                "kiệt",
                "số nhà"
            ]
        },
        "alley_prefixes": [
            "ngõ",
            "hẻm",
            "ngách",
            "kiệt",
            "số nhà"
        ],
        "accent_required": [
            "tổ"
        ],
        "mid_part_prefixes": [
            "tp",
            "tt",
            "tx",
            "kp",
            "phường",
            "thị trấn",
            "thành phố",
            "tỉnh",
            "huyện",
            "quận",
            "thị xã",
            "xã"
        ],
        "glued_prefixes": [
            "p",
            "t",
            "tp",
            "tt",
            "tx",
            "h",
            "x",
            "q",
            "kp"
        ],
        "digit_glued_prefixes": [
            "p",
            "q",
            "kp"
        ],
        "country_suffixes": [
            "việt nam",
            "vietnam",
            "vn"
        ],
        "province_aliases": {
            "hcm": "ho chi minh",
            "hcmc": "ho chi minh",
            "tphcm": "ho chi minh",
            "sg": "ho chi minh",
            "sai gon": "ho chi minh",
            "saigon": "ho chi minh",
            "hn": "ha noi",
            "hanoi": "ha noi",
            "dn": "da nang",
            "danang": "da nang"
        },
        "token_aliases": {
            "ql": "quoc lo",
            "cmt8": "cach mang thang 8",
            "cmtt8": "cach mang thang 8",
            "nkkn": "nam ky khoi nghia",
            "ntmk": "nguyen thi minh khai",
            "dbp": "dien bien phu",
            "thd": "tran hung dao"
        },
        "date_streets": {
            "1/5": "1 thang 5",
            "2/9": "2 thang 9",
            "3/2": "3 thang 2",
            "3/4": "3 thang 4",
            "19/5": "19 thang 5",
            "19/8": "19 thang 8",
            "23/9": "23 thang 9",
            "30/4": "30 thang 4",
            "30/10": "30 thang 10"
        },
        "variants": {
            "si": "sy",
            "ki": "ky",
            "li": "ly",
            "mi": "my",
            "qui": "quy"
        }
    }

    _CONSONANTS = set("bcdfghjklmnpqrstvwxz")
    _DIGRAPH = {"th", "tr", "ph", "qu"}  # valid Vietnamese onsets that begin with t/h/x/p/q
    _SEPARATORS = re.compile(r"[,;|\n\r]+|\s+[-–—]+\s+|[–—]+")
    _TOKEN = re.compile(r"[^\W_]+(?:[/-][^\W_]+)*\.?")
    _NUMBER = re.compile(r"\d+[a-z]?(?:[/-]\d+[a-z]?)*")
    _QL_DIGIT = re.compile(r"ql(\d\w*)")
    _BARE_CACHE_SIZE = 4096

    FIELD_TO_KEY = {"province": "provinces", "ward": "wards", "street": "streets"}
    ALIAS_TABLES = ("province_aliases", "token_aliases")  # alias -> normalized name

    # lookup limits
    MAX_DISTANCE = 3          # edits allowed in a whole name
    CHARS_PER_EDIT = 4        # one edit per 4 query characters, spaces included
    LONG_WORD = 6             # words this long may take 2 edits, shorter ones 1
    SPACE_EDIT_COST = 1       # a missing or an extra space
    NEAR_CACHE_SIZE = 100000  # the near-word cache is emptied at this size

    # segmentation weights; cost unit: 1.0 = one token the parser cannot explain
    FIELDS = ("province", "ward", "street")  # fill order: right to left
    SKIP = 1.0             # unexplained token right of the street
    LEAD_SKIP = 0.25       # unexplained token left of the street
    DIST_WEIGHT = 0.6      # per edit reported by lookup
    MAX_REL_DIST = 0.3     # hits with distance / len(span) above this are ignored
    CROSS_PART = 1.0       # per comma boundary inside one span
    HINT_MISMATCH = 0.75   # span sits in a part whose prefix names another field
    NULL_COST = {"province": 2.5, "ward": 2.0, "street": 1.5}
    PROVINCE_TAIL = 2      # at most this many unexplained tokens after the province
    DEFAULT_MAX_SPAN = 8   # longest span tried when the database is unknown
    SPAN_CAP = 10          # never try spans longer than this
    _WORD = re.compile(r"\w+")

    # ---------------------------------------------------------------- types
    class TrieNode:
        __slots__ = ("children", "entries", "shortest_key", "longest_key")

        def __init__(self):
            self.children = {}                # next letter or word -> node
            self.entries = []                 # positions of the keys that end here
            self.shortest_key = math.inf      # shortest key passing through here
            self.longest_key = 0              # longest key passing through here

    SpaceEdit = namedtuple("SpaceEdit", "name_words query_words_used cost")
    WordOptions = namedtuple("WordOptions", "near_words space_edits")
    Vocabulary = namedtuple("Vocabulary", "words word_set trie near_cache")
    FieldIndex = namedtuple("FieldIndex", "trie names")
    Index = namedtuple("Index", "fields vocabulary")
    Segment = namedtuple("Segment", "field start end entry distance cost")

    # ------------------------------------------------------ preparation
    def __init__(
        self,
        list_province: list[str],
        list_ward: list[str],
        list_street: list[str]
    ): # list province, ward, street
        self.list_province = list_province
        self.list_ward = list_ward
        self.list_street = list_street

        # write your preprocess here, add more method if needed
        self.db = {
            "provinces": self._clean_list(list_province),
            "wards": self._clean_list(list_ward),
            "streets": self._clean_list(list_street),
        }
        self._setup_normalizer()
        self._index = None
        self._index_db = None
        self._max_span = {}
        self._parse("")  # builds the index once, so the first timed call is fast

    @staticmethod
    def _clean_list(values):
        """Strip, drop blanks / non-strings / duplicates, keep first-seen order."""
        seen = set()
        out = []
        for v in values:
            if not isinstance(v, str):
                continue
            s = v.strip().lstrip("﻿").strip()
            if s and s not in seen:
                seen.add(s)
                out.append(s)
        return out

    def _setup_normalizer(self):
        """Tables derived from the vocabulary."""
        cfg = self._CFG
        self._bare_cache = {}
        self._ALLEY = {self._cfg_words(w) for w in cfg["alley_prefixes"]}
        self._NEED_ACCENT = {self._cfg_words(w) for w in cfg["accent_required"]}
        # bare tuple -> (hint field, allowed accented spellings, is_alley)
        self._PREFIX = {}
        for field, names in cfg["prefixes"].items():
            for w in names:
                acc = self._cfg_words(w)
                key = tuple(self._bare(x) for x in acc)
                entry = self._PREFIX.setdefault(key, (field, set(), acc in self._ALLEY))
                entry[1].add(acc)
        self._MAX_PREFIX = max(len(k) for k in self._PREFIX)
        self._MID = {self._cfg_words(w) for w in cfg["mid_part_prefixes"]}
        self._GLUED = set(cfg["glued_prefixes"])
        self._DIGIT_GLUED = re.compile(
            r"(%s)(\d+)" % "|".join(sorted(cfg["digit_glued_prefixes"], key=len, reverse=True)))
        self._COUNTRY = [tuple(self._bare(x) for x in w.split()) for w in cfg["country_suffixes"]]
        self._PROVINCE_ALIAS = {tuple(k.split()): v.split() for k, v in cfg["province_aliases"].items()}
        self._TOKEN_ALIAS = {k: v.split() for k, v in cfg["token_aliases"].items()}
        self._DATE = {k: v.split() for k, v in cfg["date_streets"].items()}
        self._VARIANT = cfg["variants"]

    # ------------------------------------------------------ normalization
    @staticmethod
    def _strip_accents(text):
        """Remove Vietnamese diacritics; 'đ' is mapped by hand."""
        text = text.replace("đ", "d").replace("Đ", "D")
        text = unicodedata.normalize("NFD", text)
        return "".join(c for c in text if unicodedata.category(c) != "Mn")

    def _bare(self, word):
        """Lowercase, accent-free form of one word (cached)."""
        out = self._bare_cache.get(word)
        if out is None:
            if len(self._bare_cache) >= self._BARE_CACHE_SIZE:
                self._bare_cache.clear()
            out = self._bare_cache[word] = self._strip_accents(word).lower()
        return out

    @staticmethod
    def _cfg_words(entry):
        return tuple(entry.lower().split())

    def _split_glued(self, word, first):
        """Split glued words in original case: PhườngTuần, TPĐà, TQuảng, Tlong."""
        pieces = []
        start = 0
        for k in range(1, len(word)):
            if word[k].isupper() and word[k - 1].islower():  # lower -> UPPER boundary
                # a one-letter left piece (hCáy, gNãi) is a typo unless it is a glued
                # prefix letter opening the part (TQuảng)
                if k - start == 1 and not (first and not pieces and self._bare(word[start]) in self._GLUED):
                    continue
                pieces.append(word[start:k])
                start = k
        pieces.append(word[start:])
        out = []
        for p in pieces:
            k = next((i for i, c in enumerate(p) if c.islower()), -1)
            # run of capitals then lowercase: the last capital starts the next word (TPĐà, PBồ)
            if (k >= 2 and p[:k - 1].isalpha() and self._bare(p[:k - 1]) in self._GLUED
                    and not (k == 2 and self._bare(p[0]).lower() == self._bare(p[1]).lower())):  # TTiêm, HHóa: doubled letter
                out.extend((p[:k - 1], p[k - 1:]))
            else:
                out.append(p)
        if first and len(out) == 1:
            w = out[0]
            s = self._bare(w)
            # 'Tlong': capital + prefix letter + a consonant cluster no Vietnamese word starts with
            if (len(s) >= 3 and w[0].isupper() and w[1:].islower() and s[0] in "thxpq"
                    and s[1] in self._CONSONANTS and s[:2] not in self._DIGRAPH and s[:2] not in self._GLUED
                    and s not in self._TOKEN_ALIAS and (s,) not in self._PROVINCE_ALIAS):
                out = [w[0], w[1:]]
        return out

    def _tokenize(self, part):
        """Turn one comma-separated part into tokens (accented, bare, followed by a dot)."""
        toks = []
        for m in self._TOKEN.finditer(part):
            w = m.group(0)
            dotted = w.endswith(".")
            if dotted:
                w = w[:-1]
            if ("-" in w or "/" in w) and not any(c.isdigit() for c in w):
                subs = re.split(r"[/-]", w)  # Việt-Trung -> two words
            else:
                subs = [w]
            for si, sub in enumerate(subs):
                pieces = self._split_glued(sub, first=not toks)
                for pi, p in enumerate(pieces):
                    last = si == len(subs) - 1 and pi == len(pieces) - 1
                    acc = p.lower()
                    toks.append((acc, self._bare(acc), dotted and last))
        if toks:  # P3, Q1, KP2 at the start of a part
            m = self._DIGIT_GLUED.fullmatch(toks[0][1])
            if m:
                toks[0:1] = [(m.group(1), m.group(1), False), (m.group(2), m.group(2), toks[0][2])]
        return toks

    def _match_prefix(self, toks, i, at_start):
        """Return (length, field, is_alley) if a prefix begins at toks[i], else None."""
        for n in range(min(self._MAX_PREFIX, len(toks) - i), 0, -1):
            window = toks[i:i + n]
            entry = self._PREFIX.get(tuple(t[1] for t in window))
            if entry is None:
                continue
            acc = tuple(t[0] for t in window)
            bare = tuple(t[1] for t in window)
            if acc != bare and acc not in entry[1]:
                continue  # accented, but not the prefix spelling: phương, quản, ...
            if acc == bare and bare in self._NEED_ACCENT:
                continue  # 'to' may be a name (Tô Hiệu); only 'tổ' is a prefix
            if not at_start and not (n == 1 and window[0][2]) and acc not in self._MID:
                continue  # mid-part: only dotted single words or safe long forms
            return n, entry[0], entry[2]
        return None

    def _clean_part(self, toks):
        """Strip prefixes and house numbers; expand date streets. Returns (tokens, hint)."""
        n = len(toks)
        i = 0
        hint = None
        alley = False
        street_prefix = False
        while i < n:
            m = self._match_prefix(toks, i, True)
            if (m and i > 0 and hint is not None and m[0] == 1 and len(toks[i][1]) == 1
                    and not toks[i][2]):
                m = None  # chained one-letter prefix needs a dot: 'Thành phố H Chí Minh'
            if m and i + m[0] < n:  # always keep at least one token
                hint = hint or m[1]
                alley = alley or m[2]
                street_prefix = street_prefix or (m[1] == "street" and not m[2])
                i += m[0]
                continue
            bare = toks[i][1]
            if alley and bare == "so" and i + 2 < n and self._NUMBER.fullmatch(toks[i + 1][1]):
                i += 2  # 'Ngõ Số 177 ...': alley number written with 'số'
                continue
            admin = hint in ("ward", "district", "province")  # 'Phường 12': number is the name
            if not admin and self._NUMBER.fullmatch(bare) and i + 1 < n and toks[i + 1][1] != "thang":
                i += 1  # house / alley number; '2 Tháng 9' is kept
                if i + 1 < n and len(toks[i][1]) == 1 and toks[i][1].isalpha() and (toks[i][1],) not in self._PREFIX:
                    i += 1  # '74/59 B Đường ...'
                continue
            break
        out = []
        j = i
        while j < n:
            m = self._match_prefix(toks, j, False) if j > i else None
            if m:
                j += m[0]
                continue
            bare = toks[j][1]
            if j == i and bare in self._DATE and (street_prefix or n - i == 1) and not alley:
                out.extend(self._DATE[bare])
            elif bare in self._TOKEN_ALIAS:
                out.extend(self._TOKEN_ALIAS[bare])
            elif self._QL_DIGIT.fullmatch(bare):
                out.extend(["quoc", "lo", self._QL_DIGIT.fullmatch(bare).group(1)])
            else:
                out.append(bare)
            j += 1
        return out, hint

    def _drop_country(self, parts):
        """Remove a trailing 'Việt Nam' / 'VN' from the last part (in place)."""
        if not parts:
            return
        last = parts[-1]
        for suffix in self._COUNTRY:
            k = len(suffix)
            if len(last) >= k and tuple(last[-k:]) == suffix:
                del last[-k:]
                return

    def _expand_provinces(self, parts):
        """Expand province abbreviations (HCM, HN, DN, SG) at the end of a part (in place)."""
        for idx, toks in enumerate(parts):
            for k in (2, 1):
                if len(toks) < k:
                    continue
                repl = self._PROVINCE_ALIAS.get(tuple(toks[-k:]))
                if repl is not None and (idx == len(parts) - 1 or len(toks) == k):
                    parts[idx] = toks[:-k] + repl
                    break

    def _normalize_parts(self, text):
        """Full pipeline; returns (tokens, prefix hint) for every non-empty part."""
        if not text:
            return []
        text = unicodedata.normalize("NFC", text).replace("_", " ")
        cleaned = []
        for raw in self._SEPARATORS.split(text):
            toks = self._tokenize(raw)
            if toks:
                cleaned.append(self._clean_part(toks))
        parts = [c[0] for c in cleaned]
        self._drop_country(parts)
        self._expand_provinces(parts)
        result = []
        for toks, (_, hint) in zip(parts, cleaned):
            toks = [self._VARIANT.get(t, t) for t in toks]
            if toks:
                result.append((toks, hint))
        return result

    def _normalize(self, text):
        """Lowercase, accent-free tokens without house number or admin prefixes."""
        return [t for toks, _ in self._normalize_parts(text) for t in toks]

    # ------------------------------------------------------ lookup (trie)
    def _max_distance(self, text):
        """Edits allowed for a whole query: one per CHARS_PER_EDIT characters, at most MAX_DISTANCE."""
        return min(self.MAX_DISTANCE, len(text) // self.CHARS_PER_EDIT)

    def _word_bound(self, word):
        """Edits allowed inside one query word."""
        if any(c.isdigit() for c in word):
            return 0  # 'so 8' must never become 'so 9'
        if len(word) >= self.LONG_WORD:
            return 2
        return 1

    def _insert(self, root, key, entries):
        """Add `key` to the trie and attach `entries` to its last node."""
        node = root
        for symbol in key:
            if symbol not in node.children:
                node.children[symbol] = self.TrieNode()
            node = node.children[symbol]
            node.shortest_key = min(node.shortest_key, len(key))
            node.longest_key = max(node.longest_key, len(key))
        for entry in entries:
            if entry not in node.entries:
                node.entries.append(entry)

    @staticmethod
    def _keep_smaller(found, entry, distance):
        """Store `distance` for `entry` unless a smaller one is stored already."""
        if entry not in found or distance < found[entry]:
            found[entry] = distance

    @staticmethod
    def _next_row(query, letter, previous_letter, row_above, row_two_above):
        """Edit-distance row after adding `letter` to the key (insert, delete, replace, swap)."""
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

    def _find_near_words(self, root, word, bound):
        """Return {vocabulary position: distance} for every key within `bound` edits of `word`."""
        found = {}

        def visit(node, letter, previous_letter, row_above, row_two_above):
            if node.shortest_key > len(word) + bound or node.longest_key < len(word) - bound:
                return  # every key below is too long or too short
            row = self._next_row(word, letter, previous_letter, row_above, row_two_above)
            if row[-1] <= bound:
                for entry in node.entries:
                    self._keep_smaller(found, entry, row[-1])
            if min(row) > bound:
                return  # longer keys cannot do better than this row
            for next_letter, child in node.children.items():
                visit(child, next_letter, letter, row, row_above)

        first_row = list(range(len(word) + 1))  # empty key against word[:j]
        for letter, child in root.children.items():
            visit(child, letter, None, first_row, None)
        return found

    @staticmethod
    def _follow(node, words):
        """Node reached by following `words` from `node`, or None."""
        for word in words:
            if word not in node.children:
                return None
            node = node.children[word]
        return node

    @staticmethod
    def _matching_children(node, near_words):
        """(child, distance) for every near word that is a child of `node`."""
        if len(node.children) < len(near_words):  # loop over the smaller side
            return [(child, near_words[w]) for w, child in node.children.items() if w in near_words]
        return [(node.children[w], d) for w, d in near_words.items() if w in node.children]

    def _find_names(self, root, options, bound):
        """Return {name position: distance} for names the query can be read as within `bound` edits."""
        found = {}

        def visit(node, position, spent):
            if position == len(options):  # every query word is read
                for entry in node.entries:
                    self._keep_smaller(found, entry, spent)
                return
            for child, distance in self._matching_children(node, options[position].near_words):
                if spent + distance <= bound:
                    visit(child, position + 1, spent + distance)
            for edit in options[position].space_edits:
                child = self._follow(node, edit.name_words)
                if child is not None and spent + edit.cost <= bound:
                    visit(child, position + edit.query_words_used, spent + edit.cost)

        visit(root, 0, 0)
        return found

    @staticmethod
    def _unique_names(entries):
        """Strings of a database list, duplicates dropped, order kept."""
        if not isinstance(entries, (list, tuple)):
            return []
        names = []
        seen = set()
        for entry in entries:
            if isinstance(entry, str) and entry not in seen:
                seen.add(entry)
                names.append(entry)
        return names

    def _name_keys(self, names):
        """Normalized key -> positions of the names with that key."""
        keys = {}
        for position, name in enumerate(names):
            key = tuple(self._normalize(name))
            if key:
                keys[key] = keys.get(key, []) + [position]
        return keys

    def _add_alias_keys(self, keys):
        """Add the aliases as extra keys: 'hcm' -> the 'ho chi minh' names (in place)."""
        for table in self.ALIAS_TABLES:
            for alias, expansion in self._CFG.get(table, {}).items():
                target = tuple(expansion.split())
                if target in keys:  # only aliases of names in this list
                    alias_key = tuple(alias.split())
                    keys[alias_key] = keys.get(alias_key, []) + keys[target]

    def _word_trie(self, keys):
        """Word trie holding the given keys."""
        root = self.TrieNode()
        for key, positions in keys.items():
            self._insert(root, key, positions)
        return root

    def _build_vocabulary(self, words):
        """Character trie holding the given words."""
        root = self.TrieNode()
        for position, word in enumerate(words):
            self._insert(root, word, [position])
        return self.Vocabulary(list(words), set(words), root, {})

    @staticmethod
    def _distinct_words(keys):
        """Every word of the keys once, in first-seen order."""
        words = []
        seen = set()
        for key in keys:
            for word in key:
                if word not in seen:
                    seen.add(word)
                    words.append(word)
        return words

    def _build_index(self, db):
        """Build the index for all three fields and keep it."""
        if not isinstance(db, dict):
            db = {}
        fields = {}
        all_keys = []
        for field, db_key in self.FIELD_TO_KEY.items():
            names = self._unique_names(db.get(db_key))
            keys = self._name_keys(names)
            self._add_alias_keys(keys)
            fields[field] = self.FieldIndex(self._word_trie(keys), names)
            all_keys.extend(keys)
        self._index = self.Index(fields, self._build_vocabulary(self._distinct_words(all_keys)))
        return self._index

    def _near_words(self, vocabulary, word):
        """Vocabulary word -> distance, for the words within word bound of `word`."""
        found = self._find_near_words(vocabulary.trie, word, self._word_bound(word))
        return {vocabulary.words[position]: distance for position, distance in found.items()}

    def _missing_space_edits(self, vocabulary, word):
        """Ways to cut `word` into two vocabulary words: 'namky' -> 'nam ky'."""
        edits = []
        for cut in range(1, len(word)):
            left, right = word[:cut], word[cut:]
            if left in vocabulary.word_set and right in vocabulary.word_set:
                edits.append(self.SpaceEdit((left, right), 1, self.SPACE_EDIT_COST))
        return edits

    def _extra_space_edit(self, vocabulary, word, next_word):
        """`word` + `next_word` as one vocabulary word ('kh oi' -> 'khoi'), or None."""
        joined = word + next_word
        if joined in vocabulary.word_set:
            return self.SpaceEdit((joined,), 2, self.SPACE_EDIT_COST)
        return None

    def _cached_options(self, vocabulary, word):
        """Options of `word` on its own, computed once and kept in the cache."""
        if word not in vocabulary.near_cache:
            if len(vocabulary.near_cache) >= self.NEAR_CACHE_SIZE:
                vocabulary.near_cache.clear()
            vocabulary.near_cache[word] = self.WordOptions(self._near_words(vocabulary, word),
                                                           self._missing_space_edits(vocabulary, word))
        return vocabulary.near_cache[word]

    def _query_options(self, vocabulary, words):
        """Options at every query position."""
        options = []
        for i, word in enumerate(words):
            word_options = self._cached_options(vocabulary, word)
            extra = self._extra_space_edit(vocabulary, word, words[i + 1]) if i + 1 < len(words) else None
            if extra is not None:  # new object: the cached options must not change
                word_options = self.WordOptions(word_options.near_words, word_options.space_edits + [extra])
            options.append(word_options)
        return options

    def _lookup(self, text, field):
        """Return (entry, distance) for every entry within the edit bound of `text`, closest first."""
        index = self._index
        if not isinstance(text, str) or not isinstance(field, str) or not isinstance(index, self.Index):
            return []
        if field not in index.fields or not text.split():
            return []
        target = index.fields[field]
        found = self._find_names(target.trie, self._query_options(index.vocabulary, text.split()),
                                 self._max_distance(text))
        ranked = sorted((distance, position) for position, distance in found.items())  # ties: database order
        return [(target.names[position], distance) for distance, position in ranked]

    # ------------------------------------------------------ segmentation
    def _ensure_index(self, db):
        """Build the lookup index once per database object."""
        if self._index_db is not db:
            self._build_index(db)
            self._max_span = {
                field: min(self.SPAN_CAP, max((len(self._normalize(e)) for e in db.get(key, [])), default=1))
                for field, key in self.FIELD_TO_KEY.items()
            }
            self._index_db = db

    def _raw_words(self, text):
        """Accented lowercase words, used only to compare candidates with the raw input."""
        return self._WORD.findall(unicodedata.normalize("NFC", text).casefold())

    @staticmethod
    def _share(words, pool):
        """Fraction of words found in pool."""
        return sum(w in pool for w in words) / len(words) if words else 0.0

    def _tie_break(self, entries, raw):
        """Among entries at the same distance, prefer the one whose words the raw input contains."""
        if len(entries) == 1 or not raw:
            return entries[0]
        raw_words = self._raw_words(raw)
        accented, bare = set(raw_words), {self._strip_accents(w) for w in raw_words}

        def key(entry):
            words = self._raw_words(entry)
            return (-self._share(words, accented),
                    -self._share([self._strip_accents(w) for w in words], bare), len(words))

        return min(entries, key=key)  # min() keeps the first entry among equal keys

    def _best_hit(self, text, field, raw):
        """Closest acceptable (entry, distance) for one span, or None."""
        hits = [h for h in (self._lookup(text, field) or []) if isinstance(h, (tuple, list)) and len(h) == 2]
        if not hits:
            return None
        dist = min(int(d) for _, d in hits)
        if dist > self.MAX_REL_DIST * len(text):
            return None
        return self._tie_break([e for e, d in hits if int(d) == dist], raw), dist

    def _segment(self, tokens, part_of, hints, raw, max_span):
        """Cheapest segmentation: the matched segments (dynamic programming over token positions)."""
        n = len(tokens)
        if part_of is None or len(part_of) != n:
            part_of = [0] * n
        spans = max_span or {}
        memo = {}

        def hit(i, j, field):
            text = " ".join(tokens[i:j])
            key = (text, field)
            if key not in memo:
                memo[key] = self._best_hit(text, field, raw)
            return memo[key]

        def match_cost(i, j, field, dist):
            cost = self.DIST_WEIGHT * dist + self.CROSS_PART * (part_of[j - 1] - part_of[i])
            p = part_of[i]
            if hints and p == part_of[j - 1] and p < len(hints) and hints[p] not in (None, field):
                cost += self.HINT_MISMATCH
            return cost

        nf = len(self.FIELDS)
        inf = float("inf")
        # cost[f][j]: cheapest way to explain tokens[:j] when fields f.. are still open
        cost = [[inf] * (n + 1) for _ in range(nf + 1)]
        back = [[()] * (n + 1) for _ in range(nf + 1)]
        for j in range(n + 1):
            cost[nf][j] = self.LEAD_SKIP * j
        for f in range(nf - 1, -1, -1):
            field = self.FIELDS[f]
            limit = spans.get(field, self.DEFAULT_MAX_SPAN)
            for j in range(n + 1):
                best, choice = inf, ()
                first = j if (f == 0 and n - j > self.PROVINCE_TAIL) else max(0, j - limit)
                for i in range(first, j):  # longest span first wins ties
                    h = hit(i, j, field)
                    if h is not None:
                        c = cost[f + 1][i] + match_cost(i, j, field, h[1])
                        if c < best:
                            best, choice = c, ("match", i, h[0], h[1])
                c = cost[f + 1][j] + self.NULL_COST[field]
                if c < best:
                    best, choice = c, ("null",)
                if j > 0 and cost[f][j - 1] + self.SKIP < best:
                    best, choice = cost[f][j - 1] + self.SKIP, ("skip",)
                cost[f][j], back[f][j] = best, choice

        segments = []
        f, j = 0, n
        while f < nf:
            choice = back[f][j]
            if choice[0] == "match":
                _, i, entry, dist = choice
                segments.append(self.Segment(self.FIELDS[f], i, j, entry, dist,
                                             match_cost(i, j, self.FIELDS[f], dist)))
                f, j = f + 1, i
            elif choice[0] == "null":
                f += 1
            else:
                j -= 1
        return segments

    def _parse(self, address):
        """Parse one address against the database; '' for a field that is not found."""
        result = {"street": "", "ward": "", "province": ""}
        if not isinstance(address, str):
            return result
        self._ensure_index(self.db)
        run = self._normalize_parts(address)
        tokens = [t for toks, _ in run for t in toks]
        part_of = [p for p, (toks, _) in enumerate(run) for _ in toks]
        hints = [hint for _, hint in run]
        for s in self._segment(tokens, part_of, hints, address, self._max_span):
            result[s.field] = s.entry
        return result

    def process(self, s: str):
        # write your process string here
        try:
            res = self._parse(s)
        except Exception:
            res = {}
        return {
            "province": res.get("province", ""),
            "ward": res.get("ward", ""),
            "street": res.get("street", ""),
        }
