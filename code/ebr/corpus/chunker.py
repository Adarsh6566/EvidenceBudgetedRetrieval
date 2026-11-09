"""Chunker (Spec section 3.6), K5 stable subset: the ``docs`` / ``issues`` rule.

Rule implemented (Spec section 3.6): paragraph-aligned chunks of at most 200 tokens, where a token is a whitespace-separated
word; a paragraph longer than 200 tokens is split at sentence boundaries. The ``meetings``, ``api_specs`` and ``db``
rules are not implemented: ``meetings`` and ``api_specs`` need renderers that do not exist yet, and ``db`` depends on D-6
(one chunk per partition, Reg B1 option R). Asking for them raises ``ChunkError``.

Provisional conventions (Spec section 3.6 is silent):

* A paragraph is a maximal run of non-blank lines; paragraphs are separated by blank lines.
* Consecutive paragraphs are packed greedily into one chunk while the total stays within the limit; a chunk is cut only
  between paragraphs, or between sentences inside an over-long paragraph.
* A chunk's span runs from the start of its first paragraph (or sentence) to the end of its last one, so it can contain
  blank lines but never starts or ends with whitespace. Text between chunks is whitespace only.
* A sentence ends at ``.``, ``!`` or ``?`` followed by whitespace or the end of the paragraph. A single sentence longer than
  the limit cannot be split and raises ``ChunkError``.
* The limit counts the chunk text only, not the header that the snapshot repeats on every chunk.

Spans are code-point offsets into the document text, the same offsets the evidence units use (Gen section 4.2).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

__all__ = ["MAX_TOKENS", "ChunkError", "ChunkSpan", "chunk_text", "contain_units"]

MAX_TOKENS = 200
_SUPPORTED_SOURCES = ("docs", "issues")
_SENTENCE_RE = re.compile(r"\S.*?(?:[.!?](?=\s|$)|$)", re.S)


class ChunkError(ValueError):
    """A document cannot be chunked as specified, or chunks violate the renderer contract."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ChunkSpan:
    start: int
    end: int
    tokens: int


def _tokens(text: str) -> int:
    return len(text.split())


def _paragraphs(text: str) -> list[tuple[int, int]]:
    """Spans of the paragraphs: runs of lines that contain a non-whitespace character. A line of only spaces is blank.
    Each span starts at its first non-whitespace character and ends after its last one."""
    spans: list[tuple[int, int]] = []
    start = end = -1
    position = 0
    for line in text.split("\n"):
        line_end = position + len(line)
        stripped = line.strip()
        if stripped:
            if start < 0:
                start = position + len(line) - len(line.lstrip())
            end = line_end - (len(line) - len(line.rstrip()))
        elif start >= 0:
            spans.append((start, end))
            start = -1
        position = line_end + 1
    if start >= 0:
        spans.append((start, end))
    return spans


def _pieces(text: str, start: int, end: int, limit: int) -> list[tuple[int, int]]:
    """Split one over-long paragraph [start, end) into sentence-aligned pieces of at most ``limit`` tokens."""
    pieces: list[tuple[int, int]] = []
    current_start = current_end = -1
    for match in _SENTENCE_RE.finditer(text, start, end):
        s_start, s_end = match.start(), match.end()
        while s_end > s_start and text[s_end - 1].isspace():
            s_end -= 1
        if s_end <= s_start:
            continue
        if _tokens(text[s_start:s_end]) > limit:
            raise ChunkError("SENTENCE_TOO_LONG", f"a sentence of {_tokens(text[s_start:s_end])} tokens exceeds {limit} and cannot be split")
        if current_start >= 0 and _tokens(text[current_start:s_end]) <= limit:
            current_end = s_end
            continue
        if current_start >= 0:
            pieces.append((current_start, current_end))
        current_start, current_end = s_start, s_end
    if current_start >= 0:
        pieces.append((current_start, current_end))
    return pieces


def chunk_text(text: str, *, source: str, max_tokens: int = MAX_TOKENS) -> list[ChunkSpan]:
    """Chunk spans of ``text`` for ``source`` in document order. Raises ``ChunkError`` for an unsupported source."""
    if source not in _SUPPORTED_SOURCES:
        raise ChunkError("SOURCE_UNSUPPORTED", f"the chunking rule for {source!r} is not implemented in the K5 subset")
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens < 1:
        raise ChunkError("LIMIT_INVALID", f"max_tokens must be a positive integer, got {max_tokens!r}")
    chunks: list[ChunkSpan] = []
    open_start = open_end = -1  # the chunk being packed

    def close() -> None:
        nonlocal open_start, open_end
        if open_start >= 0:
            chunks.append(ChunkSpan(open_start, open_end, _tokens(text[open_start:open_end])))
        open_start = open_end = -1

    for p_start, p_end in _paragraphs(text):
        if _tokens(text[p_start:p_end]) > max_tokens:
            close()
            for piece_start, piece_end in _pieces(text, p_start, p_end, max_tokens):
                chunks.append(ChunkSpan(piece_start, piece_end, _tokens(text[piece_start:piece_end])))
            continue
        if open_start >= 0 and _tokens(text[open_start:p_end]) <= max_tokens:
            open_end = p_end
        else:
            close()
            open_start, open_end = p_start, p_end
    close()
    return chunks


def contain_units(chunks: Sequence[ChunkSpan], spans: Sequence[tuple[int, int]]) -> list[int]:
    """For each (start, end) span, the index of the one chunk that contains it (Spec section 3.6 containment).

    Raises ``ChunkError`` if a span is contained in no chunk or in more than one (renderer contract, INV-R2).
    """
    owners = []
    for start, end in spans:
        holders = [i for i, c in enumerate(chunks) if c.start <= start and end <= c.end]
        if len(holders) != 1:
            raise ChunkError("CONTAINMENT", f"span ({start}, {end}) is contained in {len(holders)} chunks, expected exactly 1")
        owners.append(holders[0])
    return owners
