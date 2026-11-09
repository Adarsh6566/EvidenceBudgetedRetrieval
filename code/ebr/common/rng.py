"""Keyed counter-mode SHA-256 random streams (M1-GENERATOR-DESIGN section 3.2 and 3.3).

    stream_state(seed, key) = SHA256(b"ebr-rng-v1\\x00" + str(seed).encode() + b"\\x00" + key.encode("utf-8"))
    block(i)                = SHA256(stream_state + i.to_bytes(8, "big"))      # i = 0, 1, 2, ...

Each block yields four big-endian 64-bit words, consumed in order. Nothing here uses ``random``,
``numpy``, ``hash()``, floating point, the clock or the interpreter version.

Implementation choices where the contract is silent:

* ``randbelow(1)`` still consumes one word (the contract draws until ``w < floor(2^64/n)*n``).
* ``shuffle`` is Fisher-Yates over indexes ``len-1 .. 1``; index 0 is not drawn (``randbelow(1)``
  would be a no-op that only consumes a word).
* ``choice`` / ``shuffle`` / ``sample`` reject ``set``, ``frozenset`` and ``dict`` inputs, because the
  contract requires a sequence "already in canonical order".
"""

from __future__ import annotations

import hashlib
import re
from typing import Callable, Iterator, MutableSequence, Optional, Sequence, TypeVar

__all__ = [
    "Stream",
    "stream",
    "KEY_PATTERNS",
    "catalogue_matches",
    "used_keys",
    "reset_used_keys",
    "uncatalogued",
]

T = TypeVar("T")

_PREFIX = b"ebr-rng-v1\x00"
_WORD_BITS = 64

# ---- stream key catalogue (Gen section 3.3). A key is <stage>/<purpose>/<stable-record-key>. ----
# (seed kind, pattern). "<k>" is a decimal retry index; any other <name> is a slash-free token.
KEY_PATTERNS: tuple[tuple[str, str], ...] = (
    ("world", "world/entity-names/<etype>"),
    ("world", "world/value/<subject>/<attribute>"),
    ("world", "world/history/<subject>/<attribute>"),
    ("world", "world/relation/<subject>/<attribute>"),
    ("world", "world/incidents/<inc_id>"),
    ("world", "world/deployments/<dep_id>"),
    ("world", "world/meetings/<mtg_id>"),
    ("world", "ids/salt"),
    ("world", "render/hosting/<fact_id>"),
    ("world", "render/doc/<doc_key>"),
    ("question", "questions/candidates/<qtype>"),
    ("question", "questions/template/<candidate_key>"),
    ("question", "questions/t7/<entity_id>"),
    ("assignment", "assign/<qtype>/<mode>/attempt-<k>"),
    ("split", "split/cell/<qtype>/<mode>"),
    ("split", "split/remainder"),
    ("defect", "defect/<mode>/<base_qid>/choice"),
    ("defect", "defect/<mode>/<base_qid>/host"),
    ("defect", "defect/<mode>/<base_qid>/value"),
    ("defect", "defect/<mode>/<base_qid>/render"),
)


def _compile(pattern: str) -> "re.Pattern[str]":
    parts = re.split(r"(<[a-z_]+>)", pattern)
    regex = ""
    for part in parts:
        if part == "<k>":
            regex += "[0-9]+"
        elif part.startswith("<") and part.endswith(">"):
            regex += "[^/]+"
        else:
            regex += re.escape(part)
    return re.compile("^" + regex + "$")


_COMPILED = tuple((kind, pattern, _compile(pattern)) for kind, pattern in KEY_PATTERNS)


def catalogue_matches(key: str) -> list[str]:
    """Patterns of the Gen section 3.3 catalogue that match ``key`` (a valid key matches exactly one)."""
    return [pattern for _, pattern, compiled in _COMPILED if compiled.match(key)]


# ---- instrumentation for the key-catalogue test (T-U6 d). A dict, never iterated unsorted. ----
_USED_KEYS: dict[str, int] = {}


def used_keys() -> list[str]:
    """Keys passed to :func:`stream` since the last reset, sorted."""
    return sorted(_USED_KEYS)


def reset_used_keys() -> None:
    _USED_KEYS.clear()


def uncatalogued(keys: Sequence[str]) -> list[str]:
    """The keys among ``keys`` that match no catalogue pattern."""
    return [key for key in keys if not catalogue_matches(key)]


def _randbelow(next_word: Callable[[], int], n: int, bits: int = _WORD_BITS) -> int:
    """Rejection sampling: draw words until ``w < floor(2^bits / n) * n``; return ``w % n``."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError("randbelow requires an integer n >= 1")
    span = 1 << bits
    if n > span:
        raise ValueError("n exceeds the word range")
    limit = (span // n) * n
    while True:
        word = next_word()
        if word < limit:
            return word % n


def _require_ordered(seq: object) -> None:
    if isinstance(seq, (set, frozenset, dict)):
        raise TypeError("sequence must be in canonical order; sets and dicts are not allowed")


class Stream:
    """A deterministic stream of 64-bit words with the primitives of Gen section 3.2."""

    def __init__(self, seed: int, key: str, *, _words: Optional[Iterator[int]] = None) -> None:
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise TypeError("seed must be an int")
        if not isinstance(key, str):
            raise TypeError("key must be a str")
        self._state = hashlib.sha256(
            _PREFIX + str(seed).encode() + b"\x00" + key.encode("utf-8")
        ).digest()
        self._block = 0
        self._buffer: list[int] = []
        self._words = _words

    @classmethod
    def from_words(cls, words: Iterator[int]) -> "Stream":
        """A stream over a caller-supplied word source (used to test the primitives)."""
        return cls(0, "test-word-source", _words=iter(words))

    def u64(self) -> int:
        """The next 64-bit word."""
        if self._words is not None:
            word = next(self._words)
            if not 0 <= word < (1 << _WORD_BITS):
                raise ValueError("word out of 64-bit range")
            return word
        if not self._buffer:
            digest = hashlib.sha256(self._state + self._block.to_bytes(8, "big")).digest()
            self._block += 1
            self._buffer = [int.from_bytes(digest[8 * i : 8 * i + 8], "big") for i in range(4)]
        return self._buffer.pop(0)

    def randbelow(self, n: int) -> int:
        return _randbelow(self.u64, n)

    def randint(self, lo: int, hi: int) -> int:
        if hi < lo:
            raise ValueError("randint requires hi >= lo")
        return lo + self.randbelow(hi - lo + 1)

    def choice(self, seq: Sequence[T]) -> T:
        _require_ordered(seq)
        if len(seq) == 0:
            raise IndexError("choice from an empty sequence")
        return seq[self.randbelow(len(seq))]

    def shuffle(self, items: MutableSequence[T]) -> None:
        """In-place Fisher-Yates from the last index down to index 1."""
        _require_ordered(items)
        for i in range(len(items) - 1, 0, -1):
            j = self.randbelow(i + 1)
            items[i], items[j] = items[j], items[i]

    def sample(self, seq: Sequence[T], k: int) -> list[T]:
        """``shuffle(copy(seq))[:k]``; ``seq`` is not modified."""
        _require_ordered(seq)
        if isinstance(k, bool) or not isinstance(k, int) or not 0 <= k <= len(seq):
            raise ValueError("sample size out of range")
        pool = list(seq)
        self.shuffle(pool)
        return pool[:k]

    def bernoulli(self, num: int, den: int) -> bool:
        """``randbelow(den) < num`` with integer probabilities only."""
        for value in (num, den):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError("bernoulli takes integers only")
        if den < 1 or not 0 <= num <= den:
            raise ValueError("bernoulli requires 0 <= num <= den and den >= 1")
        return self.randbelow(den) < num


def stream(seed: int, key: str) -> Stream:
    """Open the stream for ``(seed, key)`` and record the key for the catalogue test."""
    result = Stream(seed, key)
    _USED_KEYS[key] = _USED_KEYS.get(key, 0) + 1
    return result
