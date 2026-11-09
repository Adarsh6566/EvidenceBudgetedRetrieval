"""Minimal BM25 (Gen section 8 module table: ``questions/bm25_min.py``; k1 = 1.2, b = 0.75, whitespace tokens, lowercase).

This is the single documented place where floating point is allowed (determinism lint exemption). Scores are computed with
``math.log``, rounded to 12 decimal places and returned as INTEGERS (score * 10**12), so no float leaves this module and no
float enters a serialized artifact. Ties are broken by ``chunk_id`` (Gen section 8 note).

Formula (Lucene form): ``idf(t) = ln(1 + (N - df + 0.5) / (df + 0.5))`` and
``score = sum over distinct query tokens of idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * len / avglen))``.

Gen section 8 names this module for the F3 generator filter; the K10 retrieval baseline reuses it (documented difference
from the M9 retriever, which the Spec leaves to ``bm25s`` / ``rank_bm25``, not available here).
"""

from __future__ import annotations

import math
from typing import Sequence

__all__ = ["K1", "B", "SCALE", "tokens", "rank"]

K1 = 1.2
B = 0.75
SCALE = 10**12


def tokens(text: str) -> list:
    return text.lower().split()


def rank(documents: Sequence, query: str) -> list:
    """``documents`` is ``[(chunk_id, text), ...]``. Returns ``[(chunk_id, scaled_int_score), ...]``, best first, ties by chunk_id."""
    docs = [(chunk_id, tokens(text)) for chunk_id, text in documents]
    if not docs:
        return []
    count = len(docs)
    average = sum(len(t) for _, t in docs) / count
    frequency: dict = {}
    for _, toks in docs:
        for term in sorted(set(toks)):
            frequency[term] = frequency.get(term, 0) + 1
    terms = sorted(set(tokens(query)))
    scored = []
    for chunk_id, toks in docs:
        score = 0.0
        for term in terms:
            df = frequency.get(term, 0)
            if df == 0:
                continue
            tf = toks.count(term)
            if tf == 0:
                continue
            idf = math.log(1 + (count - df + 0.5) / (df + 0.5))
            norm = tf + K1 * (1 - B + B * len(toks) / average) if average else tf
            score += idf * tf * (K1 + 1) / norm
        scored.append((chunk_id, round(score * SCALE)))
    return sorted(scored, key=lambda item: (-item[1], item[0]))
