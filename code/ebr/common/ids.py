"""Salted opaque public IDs (M1-WORLD-MODEL-DESIGN section 2, 2.1; Gen section 3.3 ``ids/salt``).

Public ID shapes (WM section 2):

    doc_id      = "d_" + 12 hex   salted SHA-256 of doc_key
    chunk_id    = "c_" + 12 hex   salted SHA-256 of (doc_id, ordinal, chunk-text SHA-256)
    instance_id = "i_" + 16 hex   salted SHA-256 of the internal instance key

The contract fixes the *inputs* of each hash but not the byte layout. K1 pins this one, unambiguous
layout (an implementation choice, not an owner decision):

    digest = SHA256(salt || for each part: len(part_utf8) as 8 bytes big-endian || part_utf8)

``snapshot_id`` is not produced here: it derives from ``snapshot_hash`` (Reg C-2; Gen section 5.4) and
belongs to the snapshot module. The salt itself is 32 bytes from RNG stream ``ids/salt``; deriving it
is the world generator's job, so this module only takes the salt as a parameter.

IDs are opaque and no function here echoes any part of an internal key. IDs are for preventing
accidental leakage only (WM section 2.1); they do not defend against inversion by someone who holds
the seed and the scheme.
"""

from __future__ import annotations

import hashlib
import re

__all__ = [
    "SALT_BYTES",
    "DOC_ID_RE",
    "CHUNK_ID_RE",
    "INSTANCE_ID_RE",
    "salted_digest",
    "doc_id",
    "chunk_id",
    "instance_id",
]

SALT_BYTES = 32

DOC_ID_RE = re.compile(r"^d_[0-9a-f]{12}$")
CHUNK_ID_RE = re.compile(r"^c_[0-9a-f]{12}$")
INSTANCE_ID_RE = re.compile(r"^i_[0-9a-f]{16}$")

_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def _check_salt(salt: bytes) -> None:
    if not isinstance(salt, bytes) or len(salt) != SALT_BYTES:
        raise ValueError(f"id_salt must be exactly {SALT_BYTES} bytes")


def salted_digest(salt: bytes, *parts: str) -> str:
    """Full SHA-256 hex digest of ``salt`` and the length-prefixed UTF-8 ``parts``."""
    _check_salt(salt)
    if not parts:
        raise ValueError("at least one part is required")
    digest = hashlib.sha256()
    digest.update(salt)
    for part in parts:
        if not isinstance(part, str) or part == "":
            raise ValueError("parts must be non-empty strings")
        encoded = part.encode("utf-8")
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
    return digest.hexdigest()


def doc_id(salt: bytes, doc_key: str) -> str:
    return "d_" + salted_digest(salt, doc_key)[:12]


def chunk_id(salt: bytes, parent_doc_id: str, ordinal: int, chunk_text_sha256: str) -> str:
    if not DOC_ID_RE.match(parent_doc_id or ""):
        raise ValueError("parent_doc_id must be a public doc_id")
    if isinstance(ordinal, bool) or not isinstance(ordinal, int) or ordinal < 0:
        raise ValueError("ordinal must be a non-negative int")
    if not _SHA256_HEX_RE.match(chunk_text_sha256 or ""):
        raise ValueError("chunk_text_sha256 must be a lowercase SHA-256 hex digest")
    return "c_" + salted_digest(salt, parent_doc_id, str(ordinal), chunk_text_sha256)[:12]


def instance_id(salt: bytes, instance_key: str) -> str:
    return "i_" + salted_digest(salt, instance_key)[:16]
