"""Document ingestion: validate, chunk with the research core's chunker, assign public ids.

Ids follow the core's scheme (``d_<12 hex>``, ``c_<12 hex>``) with a fixed application salt. A document's key is the SHA-256 of its source,
title, date and text, so ingesting the same document twice is idempotent. Chunk text is a verbatim slice of the document text (so a quote
copied from a chunk is a substring of the document too). The chunk header is ``<title> | Last updated: <date>``, as in the core.
"""

from __future__ import annotations

import hashlib
import re
from typing import Optional

from ebr.common import canonical, ids
from ebr.corpus import chunker

__all__ = ["IngestError", "prepare_document", "SOURCES", "MAX_TEXT_CHARS", "MAX_TITLE_CHARS", "DEFAULT_CHUNK_TOKENS"]

SOURCES = ("docs", "issues")
MAX_TEXT_CHARS = 200_000
MAX_TITLE_CHARS = 200
DEFAULT_CHUNK_TOKENS = 200  # Spec 3.6
SALT = hashlib.sha256(b"ebr_api.application.salt.v1").digest()[: ids.SALT_BYTES]


class IngestError(ValueError):
    pass


_CONTROL_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")  # tab, newline and carriage return are allowed in text
_CONTROL_LINE = re.compile(r"[\x00-\x1f\x7f]")


def check_text(value: str, what: str, *, single_line: bool = False) -> None:
    """Rejects what cannot be stored or hashed safely: unpaired surrogates (not encodable as UTF-8) and control characters."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise IngestError(f"{what} contains characters that cannot be encoded as UTF-8") from None
    if (_CONTROL_LINE if single_line else _CONTROL_TEXT).search(value):
        raise IngestError(f"{what} contains control characters")


def prepare_document(title: str, text: str, *, source: str = "docs", visible_date: Optional[str] = None, created_at: str = "",
                     max_tokens: int = DEFAULT_CHUNK_TOKENS) -> tuple:
    """``(document record, [chunk records])`` ready for the store."""
    if not isinstance(title, str) or not title.strip() or len(title) > MAX_TITLE_CHARS or "\n" in title:
        raise IngestError(f"title must be a non-empty single line of at most {MAX_TITLE_CHARS} characters")
    if not isinstance(text, str) or not text.strip():
        raise IngestError("text must be non-empty")
    if len(text) > MAX_TEXT_CHARS:
        raise IngestError(f"text is longer than {MAX_TEXT_CHARS} characters")
    if source not in SOURCES:
        raise IngestError(f"source must be one of {list(SOURCES)}")
    check_text(title, "title", single_line=True)
    check_text(text, "text")
    date = (visible_date or "undated").strip()
    check_text(date, "visible_date", single_line=True)
    if not date or "\n" in date or len(date) > 40:
        raise IngestError("visible_date must be a short single line")
    title = title.strip()
    doc_key = canonical.sha256_text("\x00".join((source, title, date, text)))
    doc_id = ids.doc_id(SALT, doc_key)
    try:
        spans = chunker.chunk_text(text, source=source, max_tokens=max_tokens)
    except chunker.ChunkError as exc:
        raise IngestError(str(exc)) from exc
    if not spans:
        raise IngestError("the text contains nothing to index")
    header = f"{title} | Last updated: {date}"
    chunks = []
    for ordinal, span in enumerate(spans):
        body = text[span.start:span.end]
        chunks.append({"chunk_id": ids.chunk_id(SALT, doc_id, ordinal, canonical.sha256_text(body)), "doc_id": doc_id, "ordinal": ordinal,
                       "source": source, "header": header, "text": body})
    document = {"doc_id": doc_id, "source": source, "title": title, "visible_date": date, "text": text,
                "text_sha256": canonical.sha256_text(text), "created_at": created_at}
    return document, chunks
