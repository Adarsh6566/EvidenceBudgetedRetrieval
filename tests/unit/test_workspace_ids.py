"""Identifiers of the multi-user layer: one validator, a reserved legacy workspace that matches it, generators that never return it."""

import re
import sqlite3

import pytest

from ebr_api import ids as I


def test_every_generated_identifier_and_the_reserved_legacy_id_match_the_one_pattern():
    pattern = re.compile(I.ID_PATTERN)
    generated = [I.new_user_id() for _ in range(50)] + [I.new_workspace_id() for _ in range(50)]
    assert all(pattern.match(v) for v in generated + [I.LEGACY_WORKSPACE_ID])
    assert I.LEGACY_WORKSPACE_ID == "w_" + "0" * 32 and I.is_workspace_id(I.LEGACY_WORKSPACE_ID)
    assert len(set(generated)) == len(generated) and I.LEGACY_WORKSPACE_ID not in generated


def test_the_generators_never_return_the_reserved_id(monkeypatch):
    values = iter(["0" * 32, "0" * 32, "a" * 32])
    monkeypatch.setattr(I.secrets, "token_hex", lambda n: next(values))
    assert I.new_workspace_id() == "w_" + "a" * 32


@pytest.mark.parametrize("value", [None, 5, "", "w_", "w_" + "0" * 31, "w_" + "0" * 33, "W_" + "0" * 32, "w_" + "G" * 32, "u_" + "0" * 32, "w_" + "A" * 32,
                                   " w_" + "0" * 32, "w_" + "0" * 32 + "\n", "w-" + "0" * 32])
def test_malformed_workspace_ids_are_rejected_without_echoing_them(value):
    assert not I.is_workspace_id(value)
    with pytest.raises(I.InvalidIdentifier) as caught:
        I.check_workspace_id(value)
    assert repr(value) not in str(caught.value) or value in (None, "", 5)


def test_user_and_document_validators_are_distinct_shapes():
    assert I.check_user_id("u_" + "1" * 32) and I.check_doc_id("d_" + "a" * 12)
    for bad, check in (("w_" + "1" * 32, I.check_user_id), ("d_" + "a" * 11, I.check_doc_id), ("c_" + "a" * 12, I.check_doc_id)):
        with pytest.raises(I.InvalidIdentifier):
            check(bad)


GOOD = ["w_" + "0" * 32, "w_" + "0123456789abcdef" * 2]
BAD = ["w_" + "0" * 31, "w_" + "0" * 33, "x_" + "0" * 32, "w_" + "0" * 31 + "G", "w_" + "0" * 31 + "A", "w_" + "0" * 31 + " ", "w_" + "0" * 31 + "\n", ""]


def test_the_sqlite_check_accepts_exactly_the_same_values_as_the_pattern():
    db = sqlite3.connect(":memory:")
    db.execute(f"CREATE TABLE t (w TEXT CHECK ({I.sqlite_check('w', 'w')}))")
    for value in GOOD + BAD:
        accepted = True
        try:
            db.execute("INSERT INTO t VALUES (?)", (value,))
        except sqlite3.IntegrityError:
            accepted = False
        assert accepted == bool(I.WORKSPACE_ID_RE.match(value)), repr(value)


def test_the_postgres_check_expression_is_the_same_pattern():
    assert I.postgres_check("workspace_id", "w") == "workspace_id ~ '^w_[0-9a-f]{32}$'"
    assert I.postgres_check("user_id", "u") == "user_id ~ '^u_[0-9a-f]{32}$'"
