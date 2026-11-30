"""Identifiers of the multi-user layer: users (``u_<32 hex>``) and workspaces (``w_<32 hex>``).

One pattern validates every identifier of this layer. The reserved ``LEGACY_WORKSPACE_ID`` (``w_`` followed by 32 zeros) matches it too: it holds
everything that existed before workspaces were introduced, and (in local, single-user mode) it is the workspace the application uses. Generators
never return it and ``new_user_id`` / ``new_workspace_id`` are the only places that create identifiers.

Documents, chunks and queries keep their own identifiers (``d_<12 hex>``, ``c_<12 hex>``, an integer); they are unique only WITHIN a workspace.
"""

from __future__ import annotations

import re
import secrets
from typing import Any

__all__ = ["LEGACY_WORKSPACE_ID", "ID_PATTERN", "USER_ID_RE", "WORKSPACE_ID_RE", "DOC_ID_RE", "new_user_id", "new_workspace_id", "check_workspace_id",
           "check_user_id", "check_doc_id", "is_workspace_id", "postgres_check", "sqlite_check", "InvalidIdentifier"]

ID_PATTERN = r"^[uw]_[0-9a-f]{32}$"
USER_ID_RE = re.compile(r"^u_[0-9a-f]{32}\Z")  # \Z, not $: "$" would also accept a trailing newline
WORKSPACE_ID_RE = re.compile(r"^w_[0-9a-f]{32}\Z")
DOC_ID_RE = re.compile(r"^d_[0-9a-f]{12}\Z")
LEGACY_WORKSPACE_ID = "w_" + "0" * 32


class InvalidIdentifier(ValueError):
    """An identifier does not have the required shape. The message never echoes the offending value."""


def new_user_id() -> str:
    return "u_" + secrets.token_hex(16)


def new_workspace_id() -> str:
    while True:  # the reserved id is 2**-128 likely; the loop makes "never" literal
        value = "w_" + secrets.token_hex(16)
        if value != LEGACY_WORKSPACE_ID:
            return value


def _check(value: Any, pattern: "re.Pattern", what: str) -> str:
    if not isinstance(value, str) or not pattern.match(value):
        raise InvalidIdentifier(f"{what} must match {pattern.pattern}")
    return value


def check_workspace_id(value: Any) -> str:
    return _check(value, WORKSPACE_ID_RE, "workspace_id")


def check_user_id(value: Any) -> str:
    return _check(value, USER_ID_RE, "user_id")


def check_doc_id(value: Any) -> str:
    return _check(value, DOC_ID_RE, "doc_id")


def is_workspace_id(value: Any) -> bool:
    return isinstance(value, str) and WORKSPACE_ID_RE.match(value) is not None


def postgres_check(column: str, prefix: str) -> str:
    """The ``CHECK`` expression PostgreSQL migrations use for an identifier column (``prefix`` is ``u`` or ``w``)."""
    return f"{column} ~ '^{prefix}_[0-9a-f]{{32}}$'"


def sqlite_check(column: str, prefix: str) -> str:
    """The equivalent SQLite expression: fixed length, fixed prefix, and no character outside ``0-9a-f`` after it."""
    return f"length({column}) = 34 AND substr({column}, 1, 2) = '{prefix}_' AND substr({column}, 3) NOT GLOB '*[^0-9a-f]*'"
