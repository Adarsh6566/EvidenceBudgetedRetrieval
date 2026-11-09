"""Strict JSON parsing, schema validation and mechanical grounding of model output.

Two kinds of failure, kept apart on purpose:

* SCHEMA failures raise ``ParseError``: the response is not exactly one JSON object of the expected shape (prose around it, a markdown
  fence, extra or missing keys, wrong types, floats, duplicate keys). The whole response is unusable.
* GROUNDING failures reject single claims and say why: a quote that is not an exact substring of the supplied text, a value that the
  quote does not state, a subject the quote does not name, an attribute outside the vocabulary, a subject the question does not
  contain, a duplicate. A model can be right in shape and still invent; these checks are what stop an invented fact from becoming
  evidence. They are mechanical (exact substring and whole-token tests), never a judgment call.

A value or subject is "supported" by a quote when it occurs in the quote as a whole token, not glued to letters, digits, ``_`` or
``-`` (so ``30`` is not supported by ``2026-09-30``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Collection, List, Optional, Tuple

from ebr.common import canonical
from ebr.llm.types import ParseError

__all__ = ["parse_object", "whole_token", "Statement", "validate_analysis", "validate_statements", "REASONS"]

REASONS = ("empty_field", "attribute_unknown", "quote_not_in_text", "subject_not_in_quote", "value_not_in_quote", "duplicate",
           "subject_not_in_question")


def parse_object(text: str) -> dict:
    """The response as a dict, or ``ParseError``. Only whitespace may surround the single JSON object."""
    if not isinstance(text, str):
        raise ParseError("NOT_TEXT", f"a response is text, got {type(text).__name__}")
    stripped = text.strip()
    if not stripped:
        raise ParseError("EMPTY", "the response is empty")
    if not stripped.startswith("{"):
        raise ParseError("NOT_AN_OBJECT", "the response must start with a JSON object (no prose, no markdown fence)")
    try:
        value = canonical.canonical_loads(stripped)
    except canonical.CanonicalError as exc:
        raise ParseError("INVALID_JSON", str(exc)) from exc
    if not isinstance(value, dict):
        raise ParseError("NOT_AN_OBJECT", "the response must be a JSON object")
    return value


def whole_token(needle: str, haystack: str) -> bool:
    """``needle`` occurs in ``haystack`` and is not glued to letters, digits, '_' or '-' on either side."""
    return needle != "" and re.search(rf"(?<![0-9A-Za-z_-]){re.escape(needle)}(?![0-9A-Za-z_-])", haystack) is not None


def _exact_keys(where: str, obj: Any, keys: Tuple[str, ...]) -> None:
    if not isinstance(obj, dict) or sorted(obj) != sorted(keys):
        found = sorted(obj) if isinstance(obj, dict) else type(obj).__name__
        raise ParseError("SCHEMA", f"{where}: expected exactly the keys {sorted(keys)}, got {found}")


def validate_analysis(obj: dict, question: str, attribute_ids: Collection[str]) -> Tuple[Optional[str], Optional[str], List[str]]:
    """``(subject, attribute, rejections)``. A rejected part comes back as ``None`` with its reason."""
    _exact_keys("analysis", obj, ("subject", "attribute"))
    subject, attribute = obj["subject"], obj["attribute"]
    for name, value in (("subject", subject), ("attribute", attribute)):
        if value is not None and not isinstance(value, str):
            raise ParseError("SCHEMA", f"analysis.{name} must be a string or null, got {type(value).__name__}")
    rejections: List[str] = []
    if subject is not None and (subject == "" or not whole_token(subject, question)):  # a complete, case-exact occurrence, never a fragment
        rejections.append("subject_not_in_question" if subject != "" else "empty_field")
        subject = None
    if attribute is not None and attribute not in attribute_ids:
        rejections.append("attribute_unknown")
        attribute = None
    return subject, attribute, rejections


@dataclass(frozen=True)
class Statement:
    subject: str
    attribute: str
    value: str
    quote: str


def validate_statements(obj: dict, chunk_text: str, attribute_ids: Collection[str]) -> Tuple[List[Statement], List[Tuple[int, str]]]:
    """``(verified statements in response order, [(position, reason), ...])``."""
    _exact_keys("response", obj, ("statements",))
    items = obj["statements"]
    if not isinstance(items, list):
        raise ParseError("SCHEMA", f"response.statements must be a list, got {type(items).__name__}")
    parsed: List[Statement] = []
    for position, item in enumerate(items):
        _exact_keys(f"statements[{position}]", item, ("subject", "attribute", "value", "quote"))
        for name in ("subject", "attribute", "value", "quote"):
            if not isinstance(item[name], str):
                raise ParseError("SCHEMA", f"statements[{position}].{name} must be a string, got {type(item[name]).__name__}")
        parsed.append(Statement(item["subject"], item["attribute"], item["value"], item["quote"]))
    verified: List[Statement] = []
    rejected: List[Tuple[int, str]] = []
    seen = set()
    for position, s in enumerate(parsed):
        if "" in (s.subject, s.attribute, s.value, s.quote):
            reason = "empty_field"
        elif s.attribute not in attribute_ids:
            reason = "attribute_unknown"
        elif s.quote not in chunk_text:
            reason = "quote_not_in_text"
        elif not whole_token(s.subject, s.quote):
            reason = "subject_not_in_quote"
        elif not whole_token(s.value, s.quote):
            reason = "value_not_in_quote"
        elif s in seen:
            reason = "duplicate"
        else:
            seen.add(s)
            verified.append(s)
            continue
        rejected.append((position, reason))
    return verified, rejected
