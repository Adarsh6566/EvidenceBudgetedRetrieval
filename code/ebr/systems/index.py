"""Local retrieval over the PUBLIC chunks of one snapshot: BM25, a trigram-similarity stand-in for a dense encoder, and RRF.

Spec section 11.1 names BM25, a small local embedding model, RRF (k_rrf = 60) and a cross-encoder. This stack is stdlib-only
and deterministic, so:

* BM25 is ``ebr.questions.bm25_min`` (k1 = 1.2, b = 0.75, integer-scaled scores, ties by chunk_id) over TEXT NORMALISED BY THIS
  INDEX: lowercase, every character outside a-z and 0-9 becomes a space (so ``tracking-svc?`` is the tokens ``tracking`` and
  ``svc``, and a question's punctuation never hides a name).
* The "dense" leg is a STAND-IN, not an embedding: Dice similarity of character trigram sets of the normalised text (exact
  rationals). It rewards sub-word overlap that BM25 misses, nothing more.
* Fusion is RRF with k_rrf = 60 over the top-50 of each leg, in exact rational arithmetic. There is no reranker.

The API follows Spec section 11: ``search(query, k, source=None)``. This module sees public chunk records only
(``chunk_id, doc_id, source, header, text``) and imports nothing from the world, gold or defect packages (Spec section 8.3 L1).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Optional, Sequence

from ebr.questions import bm25_min

__all__ = ["Hit", "Index", "RRF_K", "TOP_N", "normalise"]

RRF_K = 60
TOP_N = 50
PUBLIC_FIELDS = ("chunk_id", "doc_id", "source", "header", "text")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalise(text: str) -> str:
    """Lowercase, non-alphanumerics to single spaces."""
    return _NON_ALNUM.sub(" ", text.lower()).strip()


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    rank: int
    bm25: int  # scaled integer score
    dice: str  # exact rational "num/den"
    rrf: str  # exact rational "num/den"


def _trigrams(normalised: str) -> frozenset:
    padded = "  " + normalised + "  "
    return frozenset(padded[i : i + 3] for i in range(len(padded) - 2))


def _fraction(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


class Index:
    """An index frozen over one snapshot's public chunks."""

    def __init__(self, chunks: Sequence[dict]) -> None:
        for chunk in chunks:
            if sorted(chunk) != sorted(PUBLIC_FIELDS):
                raise ValueError(f"an index takes public chunk records only, got fields {sorted(chunk)}")
        self.chunks = tuple(sorted(chunks, key=lambda c: c["chunk_id"]))
        self._text = {c["chunk_id"]: normalise(c["header"] + " " + c["text"]) for c in self.chunks}
        self._grams = {chunk_id: _trigrams(text) for chunk_id, text in self._text.items()}
        digest = hashlib.sha256()
        for chunk_id in sorted(self._text):
            digest.update(chunk_id.encode("utf-8") + b"\x00" + self._text[chunk_id].encode("utf-8") + b"\x00")
        self.index_hash = digest.hexdigest()

    def chunk(self, chunk_id: str) -> dict:
        return next(c for c in self.chunks if c["chunk_id"] == chunk_id)

    def _pool(self, source: Optional[str]) -> list:
        return [c["chunk_id"] for c in self.chunks if source is None or c["source"] == source]

    def search(self, query: str, k: int, source: Optional[str] = None, *, mode: str = "hybrid") -> list:
        """The top ``k`` hits. ``mode`` is ``bm25`` (BM25 only) or ``hybrid`` (BM25 and trigram Dice fused by RRF)."""
        if isinstance(k, bool) or not isinstance(k, int) or k < 1:
            raise ValueError(f"k must be a positive integer, got {k!r}")
        if mode not in ("bm25", "hybrid"):
            raise ValueError(f"mode must be 'bm25' or 'hybrid', got {mode!r}")
        pool = self._pool(source)
        wanted = normalise(query)
        lexical = bm25_min.rank([(chunk_id, self._text[chunk_id]) for chunk_id in pool], wanted)
        bm25 = dict(lexical)
        grams = _trigrams(wanted)
        dice = {}
        for chunk_id in pool:
            other = self._grams[chunk_id]
            dice[chunk_id] = Fraction(2 * len(grams & other), len(grams) + len(other)) if grams or other else Fraction(0)
        if mode == "bm25":
            ordered = [chunk_id for chunk_id, _ in lexical]
            rrf = {chunk_id: Fraction(0) for chunk_id in ordered}
        else:
            by_dice = sorted(pool, key=lambda c: (-dice[c], c))
            rrf = {chunk_id: Fraction(0) for chunk_id in pool}
            for ranking in ([c for c, _ in lexical][:TOP_N], by_dice[:TOP_N]):
                for position, chunk_id in enumerate(ranking, start=1):
                    rrf[chunk_id] += Fraction(1, RRF_K + position)
            ordered = sorted(pool, key=lambda c: (-rrf[c], c))
        return [Hit(chunk_id, rank, bm25[chunk_id], _fraction(dice[chunk_id]), _fraction(rrf[chunk_id]))
                for rank, chunk_id in enumerate(ordered[:k], start=1)]
