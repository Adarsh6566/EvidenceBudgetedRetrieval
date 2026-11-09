"""K1 tests for canonical serialisation, text normalisation and hash helpers.

Validation Plan rows implemented here (docs/M1-VALIDATION-PLAN.md section 1):
  T-U3  Canonical JSON      - identical bytes for different insertion orders; float, NaN, set raise.
  T-U4  Text normalisation  - CRLF, trailing spaces, NFD, tabs, missing final newline; code-point offsets.
  T-U5  Hash helpers        - hard-coded SHA-256 vectors for a byte string and a small JSONL.

Every expected value below is written by hand or was derived with ``hashlib`` outside the code under test.
"""

import pytest

from ebr.common import canonical as c

# --------------------------------------------------------------------------- T-U3


@pytest.mark.vp("T-U3")
def test_T_U3_insertion_order_does_not_change_bytes():
    a = {"b": [1, True, None, "x"], "a": {"d": "é", "c": -3}}
    b = {"a": {"c": -3, "d": "é"}, "b": [1, True, None, "x"]}
    assert list(a) != list(b) and list(a["a"]) != list(b["a"])  # genuinely different insertion order
    assert c.canonical_bytes(a) == c.canonical_bytes(b)
    assert c.canonical_dumps(a) == '{"a":{"c":-3,"d":"é"},"b":[1,true,null,"x"]}'


@pytest.mark.vp("T-U3")
def test_T_U3_output_is_utf8_without_bom_and_not_ascii_escaped():
    data = c.canonical_bytes({"k": "é"})
    assert data == b'{"k":"\xc3\xa9"}'
    assert not data.startswith(b"\xef\xbb\xbf")


@pytest.mark.vp("T-U3")
def test_T_U3_keys_sort_in_code_point_order():
    obj = {"\U00010000": 3, "b": 1, "￿": 2, "a": 0}
    assert c.canonical_dumps(obj) == '{"a":0,"b":1,"￿":2,"\U00010000":3}'


@pytest.mark.vp("T-U3")
@pytest.mark.parametrize(
    "bad",
    [
        1.5,
        0.0,
        -0.0,
        float("nan"),
        float("inf"),
        [1, 2.0],
        {"a": {"b": [3.25]}},
        {1, 2, 3},
        frozenset({1}),
        {"a": {1, 2}},
        b"bytes",
        {1: "non-string key"},
        object(),
    ],
)
def test_T_U3_floats_nan_sets_and_unsupported_types_raise(bad):
    with pytest.raises(c.CanonicalError):
        c.canonical_dumps(bad)


@pytest.mark.vp("T-U3")
def test_T_U3_tuples_serialise_as_arrays_and_bool_is_not_an_int():
    assert c.canonical_dumps((1, "a")) == '[1,"a"]'
    assert c.canonical_dumps([True, 1]) == "[true,1]"


@pytest.mark.vp("T-U3")
def test_T_U3_lone_surrogate_is_rejected_as_unencodable():
    with pytest.raises(c.CanonicalError):
        c.canonical_bytes({"k": "\ud800"})


@pytest.mark.vp("T-U3")
@pytest.mark.parametrize("text", ["1.5", "1e2", "1E2", "NaN", "Infinity", "-Infinity", '{"a":1,"a":2}', "﻿{}"])
def test_T_U3_loader_rejects_floats_constants_duplicate_keys_and_bom(text):
    with pytest.raises(c.CanonicalError):
        c.canonical_loads(text)


@pytest.mark.vp("T-U3")
def test_T_U3_round_trip():
    obj = {"b": [1, None, True], "a": "é"}
    assert c.canonical_loads(c.canonical_bytes(obj)) == obj


@pytest.mark.vp("T-U3")
def test_T_U3_jsonl_is_sorted_by_utf8_key_bytes_with_final_newline():
    records = [{"id": "\U00010000"}, {"id": "b"}, {"id": "￿"}, {"id": "a"}]
    expected = b'{"id":"a"}\n{"id":"b"}\n{"id":"\xef\xbf\xbf"}\n{"id":"\xf0\x90\x80\x80"}\n'
    assert c.canonical_jsonl_bytes(records, "id") == expected
    assert c.canonical_jsonl_bytes([], "id") == b""
    assert c.canonical_jsonl_loads(expected) == [{"id": "a"}, {"id": "b"}, {"id": "￿"}, {"id": "\U00010000"}]


@pytest.mark.vp("T-U3")
def test_T_U3_jsonl_rejects_missing_duplicate_and_non_string_keys_and_bad_layout():
    with pytest.raises(c.CanonicalError):
        c.canonical_jsonl_bytes([{"x": 1}], "id")
    with pytest.raises(c.CanonicalError):
        c.canonical_jsonl_bytes([{"id": "a"}, {"id": "a"}], "id")
    with pytest.raises(c.CanonicalError):
        c.canonical_jsonl_bytes([{"id": 1}], "id")
    for bad in ('{"id":"a"}', '{"id":"a"}\r\n', '{"id":"a"}\n\n'):
        with pytest.raises(c.CanonicalError):
            c.canonical_jsonl_loads(bad)


# --------------------------------------------------------------------------- T-U4


@pytest.mark.vp("T-U4")
def test_T_U4_crlf_trailing_spaces_nfd_tabs_and_missing_final_newline():
    source = "a\tb  \r\nCafé \r\n\n\n"  # tab, trailing spaces, CRLF, NFD e+acute, extra newlines
    assert c.normalise_text(source).encode("utf-8") == b"a b\nCaf\xc3\xa9\n"
    assert c.normalise_text("no final newline") == "no final newline\n"
    assert c.normalise_text("lone\rCR") == "lone\nCR\n"
    assert c.normalise_text("x\n\n\n") == "x\n"  # exactly one final newline


@pytest.mark.vp("T-U4")
def test_T_U4_normalisation_is_idempotent_and_keeps_interior_blank_lines():
    once = c.normalise_text("p1\r\n\r\n\tp2 \r\n")
    assert once == "p1\n\n p2\n"
    assert c.normalise_text(once) == once


@pytest.mark.vp("T-U4")
def test_T_U4_non_ascii_spaces_are_content_and_are_not_stripped():
    assert c.normalise_text("a ") == "a \n"  # NBSP is not U+0020


@pytest.mark.vp("T-U4")
def test_T_U4_empty_text_is_a_single_newline():
    assert c.normalise_text("") == "\n"  # implementation choice: "exactly one final newline"


@pytest.mark.vp("T-U4")
def test_T_U4_code_point_offsets_index_the_normalised_string_and_are_preserved():
    # "Z" follows an astral character (1 code point, 2 UTF-16 units, 4 UTF-8 bytes) and a
    # decomposed e+acute (2 code points that NFC composes into 1).
    source = "\U0001f600 Café Z\r\n"
    out = c.normalise_text(source)
    assert out == "\U0001f600 Café Z\n"
    start = 7  # code-point index of "Z", counted by hand: emoji(0) space(1) C(2) a(3) f(4) é(5) space(6) Z(7)
    assert out[start] == "Z" and out[start : start + 1] == "Z"
    assert len(out.encode("utf-8")) != len(out)  # code points, not bytes
    assert out.index("Z") == start
    # offsets are preserved when normalisation is applied again
    again = c.normalise_text(out)
    assert again == out and again[start] == "Z"
    # the span of the astral character
    assert out[0:1] == "\U0001f600"


@pytest.mark.vp("T-U4")
@pytest.mark.parametrize(
    "source, expected, y_offset, count_change",
    [
        ("Z é Y", "Z é Y\n", 4, "shrinks"),  # e + combining acute -> one code point
        ("Z 가 Y", "Z 가 Y\n", 4, "shrinks"),  # Hangul jamo pair -> one syllable
        ("Z ǟ Y", "Z ǟ Y\n", 4, "shrinks"),  # a + diaeresis + macron -> U+01DF (3 -> 1 code points)
        ("Z ̈́ Y", "Z ̈́ Y\n", 5, "grows"),  # U+0344 expands to two code points
        ("Z क़ Y", "Z क़ Y\n", 5, "grows"),  # composition-excluded character expands
        ("Z Å Y", "Z Å Y\n", 4, "same"),  # singleton: a different code point, same count
    ],
)
def test_T_U4_offsets_follow_the_normalised_string_when_nfc_changes_the_code_point_count(
    source, expected, y_offset, count_change
):
    """Expected strings and offsets are written by hand from the Unicode decompositions.

    Offsets (``char_start`` / ``char_end``) are code-point indexes into the NFC string (Gen section 4.2), so
    they must be computed on the normalised text. An offset taken from the pre-normalisation string would be
    wrong whenever NFC changes the number of code points before the span.
    """
    out = c.normalise_text(source)
    assert out == expected
    assert out.index("Z") == 0 and out.index("Y") == y_offset and out[y_offset] == "Y"
    before, after = len(source.rstrip()), len(out.rstrip("\n"))
    assert {"shrinks": after < before, "grows": after > before, "same": after == before}[count_change]
    if count_change != "same":
        assert source.index("Y") != out.index("Y")  # the pre-normalisation offset would be wrong
    assert c.normalise_text(out) == out  # idempotent, so offsets survive a second pass


@pytest.mark.vp("T-U4")
def test_T_U4_normalisation_is_not_compositional_so_spans_need_the_final_document():
    """Normalising pieces and joining them differs from normalising the whole (NFC across a boundary,
    trailing spaces, final newlines). Renderers must compute offsets on the fully normalised document."""
    assert c.normalise_text("e") + c.normalise_text("́") == "e\ń\n"
    assert c.normalise_text("é") == "é\n"
    assert c.normalise_text("x ") + c.normalise_text("y ") == "x\ny\n"
    assert c.normalise_text("x y ") == "x y\n"


@pytest.mark.vp("T-U4")
def test_T_U4_rejects_non_text():
    with pytest.raises(TypeError):
        c.normalise_text(b"bytes")  # type: ignore[arg-type]


# --------------------------------------------------------------------------- T-U5
# Vectors computed with hashlib outside the implementation (and, for "abc" and "", equal to the FIPS 180-4 examples).

SHA_ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
SHA_EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
SHA_JSONL = "5f10318b271c63076da32721df2e451b55ea5cd83c5387f17d45f613507d67af"  # b'{"id":"a","n":1}\n{"id":"b","n":2}\n'
SHA_CANON = "d3626ac30a87e6f7a6428233b3c68299976865fa5508e4267c5415c76af7a772"  # b'{"a":2,"b":1}'
SHA_E_ACUTE = "01f8bd0a7c2afdc9cc16f936379fccb176774507d1b8fce309078d65c5925455"  # '{"k":"é"}\n' as UTF-8


@pytest.mark.vp("T-U5")
def test_T_U5_known_byte_strings():
    assert c.sha256_hex(b"abc") == SHA_ABC
    assert c.sha256_hex(b"") == SHA_EMPTY
    assert c.sha256_text("abc") == SHA_ABC


@pytest.mark.vp("T-U5")
def test_T_U5_known_small_jsonl_and_canonical_object():
    records = [{"id": "b", "n": 2}, {"id": "a", "n": 1}]
    assert c.sha256_jsonl(records, "id") == SHA_JSONL
    assert c.sha256_canonical({"b": 1, "a": 2}) == SHA_CANON
    assert c.sha256_jsonl([{"k": "é"}], "k") == SHA_E_ACUTE


@pytest.mark.vp("T-U5")
def test_T_U5_hash_helpers_reject_wrong_types():
    with pytest.raises(TypeError):
        c.sha256_hex("text")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        c.sha256_text(b"bytes")  # type: ignore[arg-type]


@pytest.mark.vp("T-U5")
def test_T_U5_canonical_hash_never_sees_a_float_or_interpreter_metadata():
    import sys

    # Interpreter metadata can only enter if a caller passes it in; floats are always refused.
    with pytest.raises(c.CanonicalError):
        c.sha256_canonical({"python": 3.11})
    # The helper itself must not read the interpreter, platform, clock or locale.
    source = open(c.__file__, encoding="utf-8").read()
    for forbidden in ("import sys", "import platform", "import time", "import locale", "sys.version"):
        assert forbidden not in source
    assert sys.version_info >= (3, 11)
