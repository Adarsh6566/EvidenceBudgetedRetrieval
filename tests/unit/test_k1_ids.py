"""K1 tests for opaque public IDs (Validation Plan T-U22).

  T-U22  Opaque IDs - generate public IDs for all internal key shapes. Expected: they match
         ``^d_[0-9a-f]{12}$`` / ``^c_...`` / ``^i_[0-9a-f]{16}$``; contain no internal substrings; are
         collision-free over 10^5 synthetic keys.

The three known-answer IDs below were derived with ``hashlib`` outside ``ebr.common.ids`` using the
layout documented in that module (salt, then each part as an 8-byte big-endian length and its UTF-8 bytes).
"""

import re

import pytest

from ebr.common import ids

SALT = bytes(range(32))

# Internal key shapes from WM section 2.
DOC_KEYS = ["docs:svc-page:pricing-svc", "api_specs:pricing:v3", "inj:C_conflict:s11:003", "docs:policy"]
INSTANCE_KEYS = ["q031@clean", "q031@C_conflict@s11", "q100@C_missing@s23"]

KNOWN_DOC = ("docs:svc-page:pricing-svc", "d_650508a257dc")
KNOWN_INSTANCE = ("q031@C_conflict@s11", "i_f2e065cb1b196d09")
KNOWN_CHUNK = (("d_000000000000", 0, "00" * 32), "c_d75cd59eb420")


def _segments(key):
    return [s for s in re.split(r"[:#@/_.\-]", key) if len(s) >= 4]


@pytest.mark.vp("T-U22")
def test_T_U22_known_answer_ids():
    assert ids.doc_id(SALT, KNOWN_DOC[0]) == KNOWN_DOC[1]
    assert ids.instance_id(SALT, KNOWN_INSTANCE[0]) == KNOWN_INSTANCE[1]
    parent, ordinal, text_hash = KNOWN_CHUNK[0]
    assert ids.chunk_id(SALT, parent, ordinal, text_hash) == KNOWN_CHUNK[1]


@pytest.mark.vp("T-U22")
def test_T_U22_formats_for_every_internal_key_shape():
    doc_ids = [ids.doc_id(SALT, key) for key in DOC_KEYS]
    assert all(re.fullmatch(r"d_[0-9a-f]{12}", i) and ids.DOC_ID_RE.match(i) for i in doc_ids)
    inst_ids = [ids.instance_id(SALT, key) for key in INSTANCE_KEYS]
    assert all(re.fullmatch(r"i_[0-9a-f]{16}", i) and ids.INSTANCE_ID_RE.match(i) for i in inst_ids)
    chunk_ids = [
        ids.chunk_id(SALT, doc, n, "ab" * 32) for doc in doc_ids for n in range(3)
    ]
    assert all(re.fullmatch(r"c_[0-9a-f]{12}", i) and ids.CHUNK_ID_RE.match(i) for i in chunk_ids)
    assert len(set(doc_ids + inst_ids + chunk_ids)) == len(doc_ids + inst_ids + chunk_ids)


@pytest.mark.vp("T-U22")
def test_T_U22_ids_contain_no_internal_substrings():
    assert any(_segments(k) for k in DOC_KEYS + INSTANCE_KEYS)  # the check is not vacuous
    for key in DOC_KEYS:
        public = ids.doc_id(SALT, key)
        assert key not in public
        assert not any(seg.lower() in public.lower() for seg in _segments(key)), (key, public)
    for key in INSTANCE_KEYS:
        public = ids.instance_id(SALT, key)
        assert key not in public
        assert not any(seg.lower() in public.lower() for seg in _segments(key)), (key, public)
    # neither the salt nor a parent doc_id leaks into a chunk ID
    doc = ids.doc_id(SALT, DOC_KEYS[0])
    chunk = ids.chunk_id(SALT, doc, 0, "ab" * 32)
    assert SALT.hex() not in chunk and doc[2:] not in chunk and ("ab" * 6) not in chunk


@pytest.mark.vp("T-U22")
def test_T_U22_collision_free_over_100000_synthetic_keys_per_kind():
    n = 100_000
    docs = {ids.doc_id(SALT, f"docs:synthetic:{i}") for i in range(n)}
    instances = {ids.instance_id(SALT, f"q{i % 100:03d}@C_synthetic@s{i}") for i in range(n)}
    parent = ids.doc_id(SALT, "docs:synthetic:0")
    chunks = {ids.chunk_id(SALT, parent, i, f"{i:064x}") for i in range(n)}
    assert len(docs) == len(instances) == len(chunks) == n


@pytest.mark.vp("T-U22")
def test_T_U22_ids_are_deterministic_and_depend_on_the_salt():
    other = bytes(reversed(SALT))
    assert ids.doc_id(SALT, "docs:a") == ids.doc_id(SALT, "docs:a")
    assert ids.doc_id(SALT, "docs:a") != ids.doc_id(other, "docs:a")
    assert ids.doc_id(SALT, "docs:a") != ids.doc_id(SALT, "docs:b")


@pytest.mark.vp("T-U22")
def test_T_U22_length_prefixing_prevents_ambiguous_part_boundaries():
    assert ids.salted_digest(SALT, "ab", "c") != ids.salted_digest(SALT, "a", "bc")


@pytest.mark.vp("T-U22")
@pytest.mark.parametrize("bad_salt", [b"", b"short", bytes(31), bytes(33), "a" * 32, None])
def test_T_U22_salt_must_be_exactly_32_bytes(bad_salt):
    with pytest.raises(ValueError):
        ids.doc_id(bad_salt, "docs:a")  # type: ignore[arg-type]


@pytest.mark.vp("T-U22")
def test_T_U22_invalid_inputs_are_rejected():
    parent = ids.doc_id(SALT, "docs:a")
    for call in (
        lambda: ids.doc_id(SALT, ""),
        lambda: ids.instance_id(SALT, ""),
        lambda: ids.chunk_id(SALT, "not-a-doc-id", 0, "ab" * 32),
        lambda: ids.chunk_id(SALT, parent, -1, "ab" * 32),
        lambda: ids.chunk_id(SALT, parent, True, "ab" * 32),
        lambda: ids.chunk_id(SALT, parent, 0, "AB" * 32),
        lambda: ids.chunk_id(SALT, parent, 0, "ab" * 31),
        lambda: ids.salted_digest(SALT),
    ):
        with pytest.raises(ValueError):
            call()
