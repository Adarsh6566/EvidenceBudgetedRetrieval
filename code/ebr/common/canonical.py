"""Canonical serialisation, text normalisation and SHA-256 helpers.

Contracts: M1-GENERATOR-DESIGN section 4.1 (JSON / JSONL), 4.2 (rendered text),
4.5 (non-hashed metadata) and section 5 (hashes); Reg C-2 (no Python version in any hashed file).

Design rules enforced here:

* Output is UTF-8 without BOM, ``sort_keys=True``, compact separators, ``allow_nan=False``.
* There are no floats in any artifact: a float anywhere is a ``CanonicalError``.
* Only ``None``, ``bool``, ``int``, ``str``, ``list``/``tuple`` (as arrays) and ``dict`` with ``str``
  keys are serialisable. Sets, bytes and every other type are rejected, because their order or
  representation is not defined by the contract.
* Nothing in this module reads the clock, locale, platform or interpreter version, so such metadata
  cannot enter hashed content through this code path (``build_info.json`` is outside every hash).

Implementation choices where the contract is silent (documented, not decided by the owner):

* Section 4.2 says "tabs are converted to spaces" without a width: each tab becomes one U+0020.
* "No trailing whitespace" is implemented as stripping trailing U+0020 only, so that non-breaking
  and other Unicode spaces (which carry content) are never removed.
* Text that is empty after normalisation becomes ``"\\n"`` ("exactly one final newline").
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from typing import Any, Iterable, Mapping

__all__ = [
    "CanonicalError",
    "canonical_dumps",
    "canonical_bytes",
    "canonical_loads",
    "canonical_jsonl_bytes",
    "canonical_jsonl_loads",
    "normalise_text",
    "sha256_hex",
    "sha256_text",
    "sha256_canonical",
    "sha256_jsonl",
]


class CanonicalError(ValueError):
    """Raised for any value or input that the canonical contract does not allow."""


def _check(obj: Any, path: str = "$") -> None:
    """Reject anything outside the allowed JSON subset (no floats, sets, bytes, non-str keys)."""
    if obj is None or isinstance(obj, (bool, str, int)):
        return
    if isinstance(obj, float):
        raise CanonicalError(f"float is not allowed in a canonical artifact at {path}")
    if isinstance(obj, dict):
        for key, value in obj.items():
            if not isinstance(key, str):
                raise CanonicalError(f"non-string object key {key!r} at {path}")
            _check(value, f"{path}.{key}")
        return
    if isinstance(obj, (list, tuple)):
        for index, value in enumerate(obj):
            _check(value, f"{path}[{index}]")
        return
    raise CanonicalError(f"unsupported type {type(obj).__name__} at {path}")


def canonical_dumps(obj: Any) -> str:
    """Canonical JSON text of ``obj`` (Gen section 4.1)."""
    _check(obj)
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def canonical_bytes(obj: Any) -> bytes:
    """Canonical JSON as UTF-8 bytes, no BOM."""
    text = canonical_dumps(obj)
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError as exc:  # lone surrogates cannot be written as UTF-8
        raise CanonicalError(f"string is not encodable as UTF-8: {exc}") from exc


def _reject_float(token: str) -> Any:
    raise CanonicalError(f"float {token!r} is not allowed in a canonical artifact")


def _reject_constant(token: str) -> Any:
    raise CanonicalError(f"non-finite constant {token} is not allowed")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise CanonicalError(f"duplicate object key {key!r}")
        result[key] = value
    return result


def canonical_loads(data: str | bytes) -> Any:
    """Parse canonical JSON, rejecting floats, NaN/Infinity, duplicate keys and a BOM."""
    if isinstance(data, bytes):
        try:
            data = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise CanonicalError(f"input is not UTF-8: {exc}") from exc
    if data.startswith("﻿"):
        raise CanonicalError("a BOM is not allowed")
    try:
        return json.loads(
            data,
            parse_float=_reject_float,
            parse_constant=_reject_constant,
            object_pairs_hook=_no_duplicate_keys,
        )
    except json.JSONDecodeError as exc:
        raise CanonicalError(f"invalid JSON: {exc}") from exc


def canonical_jsonl_bytes(records: Iterable[Mapping[str, Any]], primary_key: str) -> bytes:
    """JSONL: one canonical record per line, ``\\n`` endings, final newline, sorted by primary key.

    Records are sorted by the UTF-8 bytes of ``record[primary_key]`` (Gen section 4.1). A missing,
    non-string or duplicate primary key is an error. No records give ``b""``.
    """
    keyed: list[tuple[bytes, str]] = []
    seen: dict[bytes, None] = {}
    for record in records:
        if not isinstance(record, Mapping) or primary_key not in record:
            raise CanonicalError(f"record lacks the primary key {primary_key!r}")
        key = record[primary_key]
        if not isinstance(key, str):
            raise CanonicalError(f"primary key {primary_key!r} must be a string")
        try:
            key_bytes = key.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise CanonicalError(f"primary key is not encodable as UTF-8: {exc}") from exc
        if key_bytes in seen:
            raise CanonicalError(f"duplicate primary key {key!r}")
        seen[key_bytes] = None
        keyed.append((key_bytes, canonical_dumps(record)))
    keyed.sort(key=lambda pair: pair[0])
    return "".join(line + "\n" for _, line in keyed).encode("utf-8")


def canonical_jsonl_loads(data: str | bytes) -> list[Any]:
    """Parse JSONL written by :func:`canonical_jsonl_bytes` (final newline required, no blank lines)."""
    if isinstance(data, bytes):
        try:
            data = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise CanonicalError(f"input is not UTF-8: {exc}") from exc
    if data == "":
        return []
    if "\r" in data:
        raise CanonicalError("JSONL must use \\n line endings only")
    if not data.endswith("\n"):
        raise CanonicalError("JSONL must end with a final newline")
    lines = data[:-1].split("\n")
    if any(line == "" for line in lines):
        raise CanonicalError("blank line in JSONL")
    return [canonical_loads(line) for line in lines]


def normalise_text(text: str) -> str:
    """Normalise rendered text (Gen section 4.2).

    NFC; ``\\r\\n`` and lone ``\\r`` become ``\\n``; each tab becomes one space; trailing U+0020 is
    stripped from every line; the result ends in exactly one ``\\n``. Offsets (``char_start`` /
    ``char_end``) are code-point indexes into the *returned* string, so they are defined only after
    normalisation, and normalisation is idempotent.
    """
    if not isinstance(text, str):
        raise TypeError("normalise_text expects str")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\t", " ")
    lines = [line.rstrip(" ") for line in text.split("\n")]
    return "\n".join(lines).rstrip("\n") + "\n"


def sha256_hex(data: bytes) -> str:
    """SHA-256 of raw bytes, lowercase hex."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("sha256_hex expects bytes")
    return hashlib.sha256(bytes(data)).hexdigest()


def sha256_text(text: str) -> str:
    """SHA-256 of the UTF-8 bytes of ``text`` (no normalisation is applied here)."""
    if not isinstance(text, str):
        raise TypeError("sha256_text expects str")
    try:
        return sha256_hex(text.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise CanonicalError(f"string is not encodable as UTF-8: {exc}") from exc


def sha256_canonical(obj: Any) -> str:
    """SHA-256 of the canonical JSON bytes of ``obj``."""
    return sha256_hex(canonical_bytes(obj))


def sha256_jsonl(records: Iterable[Mapping[str, Any]], primary_key: str) -> str:
    """SHA-256 of the canonical JSONL bytes of ``records``."""
    return sha256_hex(canonical_jsonl_bytes(records, primary_key))
