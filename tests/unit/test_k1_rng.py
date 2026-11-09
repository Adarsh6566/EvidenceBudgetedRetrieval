"""K1 tests for the keyed RNG (Validation Plan T-U6, a to d).

NON-CIRCULARITY. Every expected number in this file was derived independently of ``ebr.common.rng``:
by a short standalone script that uses only ``hashlib`` and Python integers and was written directly
from M1-GENERATOR-DESIGN section 3.2 (it does not import ``ebr``). The script's output is pasted below as
constants. Two further checks rebuild the first words in-test with ``hashlib`` so a pasted constant
cannot silently drift from the contract.
"""

import hashlib
import re

import pytest

from ebr.common import rng

SEED, KEY = 1001, "world/value/svc:a/rate_limit_rps"

# (1001, KEY): the first five u64 words (T-U6 a).
WORDS_1001_A = [
    14510534051954276537,
    16425923490040966046,
    5088374426479901316,
    4777771691358338133,
    4445122674616973913,
]
WORD_5_OF_1001_A = 11673467443807071252  # word index 5 = the second word of block 1
WORDS_1002_A = [  # same key, seed 1002
    4133711004535333352,
    12019151071953078190,
    11260121362504925168,
    8612520440131959836,
    15054983917934291524,
]
WORDS_1001_B = [  # seed 1001, key with subject svc:b
    7885490169677269760,
    16382728479282101627,
    1364104718208199449,
    2459831216295215790,
    4281256401174818667,
]
WORDS_1001_HISTORY = [  # seed 1001, key world/history/svc:a/rate_limit_rps
    2701932526613484728,
    16239604127580387585,
    6023612240960891597,
    4036030925721322069,
    8938628985827674523,
]


def _hashlib_words(seed, key, count):
    """Second, in-test derivation straight from the contract text (hashlib only)."""
    state = hashlib.sha256(b"ebr-rng-v1\x00" + str(seed).encode() + b"\x00" + key.encode("utf-8")).digest()
    out, block = [], 0
    while len(out) < count:
        digest = hashlib.sha256(state + block.to_bytes(8, "big")).digest()
        out += [int.from_bytes(digest[8 * j : 8 * j + 8], "big") for j in range(4)]
        block += 1
    return out[:count]


# --------------------------------------------------------------------------- T-U6 (a) known answers


@pytest.mark.vp("T-U6")
def test_T_U6a_known_answer_vectors_for_the_specified_stream():
    s = rng.stream(SEED, KEY)
    assert [s.u64() for _ in range(5)] == WORDS_1001_A


@pytest.mark.vp("T-U6")
def test_T_U6a_pasted_constants_agree_with_a_fresh_hashlib_derivation():
    assert _hashlib_words(SEED, KEY, 5) == WORDS_1001_A
    assert _hashlib_words(SEED, KEY, 6)[5] == WORD_5_OF_1001_A
    assert _hashlib_words(1002, KEY, 5) == WORDS_1002_A
    assert _hashlib_words(1001, "world/value/svc:b/rate_limit_rps", 5) == WORDS_1001_B


@pytest.mark.vp("T-U6")
def test_T_U6a_the_word_stream_continues_across_the_block_boundary():
    s = rng.stream(SEED, KEY)
    words = [s.u64() for _ in range(6)]
    assert words[:5] == WORDS_1001_A and words[5] == WORD_5_OF_1001_A


@pytest.mark.vp("T-U6")
def test_T_U6a_stream_separation_by_key_and_sensitivity_to_seed():
    s2 = rng.stream(1002, KEY)
    assert [s2.u64() for _ in range(5)] == WORDS_1002_A
    sb = rng.stream(1001, "world/value/svc:b/rate_limit_rps")
    assert [sb.u64() for _ in range(5)] == WORDS_1001_B
    sh = rng.stream(1001, "world/history/svc:a/rate_limit_rps")
    assert [sh.u64() for _ in range(5)] == WORDS_1001_HISTORY
    assert len({tuple(WORDS_1001_A), tuple(WORDS_1002_A), tuple(WORDS_1001_B), tuple(WORDS_1001_HISTORY)}) == 4


@pytest.mark.vp("T-U6")
def test_T_U6a_two_streams_with_the_same_seed_and_key_are_independent_replays():
    a, b = rng.stream(SEED, KEY), rng.stream(SEED, KEY)
    assert [a.u64() for _ in range(7)] == [b.u64() for _ in range(7)]


@pytest.mark.vp("T-U6")
def test_T_U6a_seed_and_key_types_are_checked():
    with pytest.raises(TypeError):
        rng.stream("1001", KEY)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        rng.stream(True, KEY)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        rng.stream(1001, b"key")  # type: ignore[arg-type]


# --------------------------------------------------------------------------- T-U6 (b) unbiased randbelow


@pytest.mark.vp("T-U6")
@pytest.mark.parametrize("n", [1, 2, 3, 5, 6, 7, 10, 100, 255, 256])
def test_T_U6b_randbelow_is_exactly_uniform_by_exhaustive_enumeration(n):
    """Feed every word of an 8-bit word source once through the same rejection rule."""
    bits = 8
    accepted = {}
    for word in range(1 << bits):
        words = iter([word])
        try:
            value = rng._randbelow(lambda it=words: next(it), n, bits)
        except StopIteration:
            continue  # rejected: the source ran out; counted below
        accepted[value] = accepted.get(value, 0) + 1
    limit = ((1 << bits) // n) * n
    assert sum(accepted.values()) == limit
    assert set(accepted) == set(range(n))
    assert set(accepted.values()) == {limit // n}  # every residue is equally likely: no modulo bias


@pytest.mark.vp("T-U6")
def test_T_U6b_rejection_boundary_at_64_bits_with_a_mocked_word_source():
    top = (1 << 64) - 1
    # n = 3: floor(2^64 / 3) * 3 = 2^64 - 1, so the single word 2^64 - 1 is rejected and the next is used.
    s = rng.Stream.from_words(iter([top, 5]))
    assert s.randbelow(3) == 5 % 3
    # n = 10: limit 2^64 - 6; words >= limit are rejected, the last accepted word is 2^64 - 7.
    limit = ((1 << 64) // 10) * 10
    assert limit == (1 << 64) - 6
    s = rng.Stream.from_words(iter([limit, limit + 5, limit - 1]))
    assert s.randbelow(10) == (limit - 1) % 10
    # n = 1 never rejects but still consumes one word.
    s = rng.Stream.from_words(iter([123, 456]))
    assert s.randbelow(1) == 0 and s.u64() == 456
    # n = 2^64 accepts every word.
    s = rng.Stream.from_words(iter([top]))
    assert s.randbelow(1 << 64) == top


@pytest.mark.vp("T-U6")
@pytest.mark.parametrize("bad", [0, -1, (1 << 64) + 1, 2.0, "3", True, None])
def test_T_U6b_randbelow_rejects_invalid_n(bad):
    with pytest.raises(ValueError):
        rng.stream(SEED, KEY).randbelow(bad)  # type: ignore[arg-type]


@pytest.mark.vp("T-U6")
def test_T_U6b_randbelow_matches_the_independent_reference_values():
    # word % 10 for the pasted words, none of which falls at or above the rejection limit
    s = rng.stream(SEED, KEY)
    assert [s.randbelow(10) for _ in range(6)] == [7, 6, 6, 3, 3, 2]
    assert [w % 10 for w in WORDS_1001_A + [WORD_5_OF_1001_A]] == [7, 6, 6, 3, 3, 2]


# --------------------------------------------------------------------------- T-U6 (c) deterministic operations


@pytest.mark.vp("T-U6")
def test_T_U6c_randint_choice_bernoulli_match_independent_reference_values():
    s = rng.stream(SEED, KEY)
    assert [s.randint(5, 9) for _ in range(4)] == [7, 6, 6, 8]
    s = rng.stream(SEED, KEY)
    assert [s.choice(list("abcdef")) for _ in range(3)] == ["f", "c", "a"]
    s = rng.stream(SEED, KEY)
    assert [s.bernoulli(1, 4) for _ in range(6)] == [False, False, True, False, False, True]


@pytest.mark.vp("T-U6")
def test_T_U6c_shuffle_and_sample_match_independent_reference_values():
    items = list(range(10))
    rng.stream(SEED, KEY).shuffle(items)
    assert items == [9, 1, 5, 0, 2, 3, 6, 4, 8, 7]
    original = list(range(10))
    assert rng.stream(SEED, KEY).sample(original, 3) == [9, 1, 5]
    assert original == list(range(10))  # sample does not modify its input


@pytest.mark.vp("T-U6")
def test_T_U6c_shuffle_and_sample_are_deterministic_and_permutations():
    for _ in range(3):
        a, b = list(range(50)), list(range(50))
        rng.stream(7, "split/remainder").shuffle(a)
        rng.stream(7, "split/remainder").shuffle(b)
        assert a == b and sorted(a) == list(range(50)) and a != list(range(50))
    assert sorted(rng.stream(7, "split/remainder").sample(list(range(20)), 20)) == list(range(20))
    assert rng.stream(7, "split/remainder").sample([], 0) == []


@pytest.mark.vp("T-U6")
def test_T_U6c_sample_is_a_prefix_of_the_shuffle():
    full = list(range(12))
    rng.stream(5, "split/remainder").shuffle(full)
    assert rng.stream(5, "split/remainder").sample(list(range(12)), 5) == full[:5]


@pytest.mark.vp("T-U6")
def test_T_U6c_operations_reject_unordered_inputs_and_bad_arguments():
    s = rng.stream(SEED, KEY)
    for unordered in ({1, 2, 3}, frozenset({1, 2}), {"a": 1}):
        with pytest.raises(TypeError):
            s.choice(unordered)  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            s.sample(unordered, 1)  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            s.shuffle(unordered)  # type: ignore[arg-type]
    with pytest.raises(IndexError):
        s.choice([])
    with pytest.raises(ValueError):
        s.sample([1, 2], 3)
    with pytest.raises(ValueError):
        s.randint(5, 4)
    with pytest.raises(TypeError):
        s.bernoulli(1.0, 4)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        s.bernoulli(5, 4)
    assert s.bernoulli(0, 5) is False and s.bernoulli(5, 5) is True


@pytest.mark.vp("T-U6")
def test_T_U6c_a_shuffle_of_zero_or_one_items_draws_no_words():
    s = rng.Stream.from_words(iter([]))  # any draw would raise StopIteration
    s.shuffle([])
    s.shuffle([1])
    assert s.sample([1], 1) == [1]


# --------------------------------------------------------------------------- T-U6 (d) key catalogue


def _example(pattern):
    sample = {"<k>": "3"}
    return re.sub(r"<[a-z_]+>", lambda m: sample.get(m.group(0), "x-1"), pattern)


@pytest.mark.vp("T-U6")
def test_T_U6d_catalogue_has_the_gen_3_3_patterns_without_duplicates():
    patterns = [pattern for _, pattern in rng.KEY_PATTERNS]
    assert len(patterns) == len(set(patterns)) == 20
    assert {kind for kind, _ in rng.KEY_PATTERNS} == {"world", "question", "assignment", "split", "defect"}


@pytest.mark.vp("T-U6")
def test_T_U6d_no_two_purposes_share_a_key():
    """Each pattern's example key matches that pattern and no other: no key can serve two purposes."""
    for _, pattern in rng.KEY_PATTERNS:
        example = _example(pattern)
        assert rng.catalogue_matches(example) == [pattern], (pattern, example)


@pytest.mark.vp("T-U6")
def test_T_U6d_instrumentation_collects_every_key_used_and_all_are_catalogued():
    rng.reset_used_keys()
    keys = [
        KEY,
        "world/history/svc:a/rate_limit_rps",
        "ids/salt",
        "defect/fatal/q031/choice",
        "assign/T6/fatal/attempt-0",
        "split/remainder",
    ]
    for key in keys:
        rng.stream(SEED, key).u64()
    assert rng.used_keys() == sorted(keys)
    assert rng.uncatalogued(rng.used_keys()) == []
    rng.reset_used_keys()
    assert rng.used_keys() == []


@pytest.mark.vp("T-U6")
def test_T_U6d_an_uncatalogued_key_is_detected():
    rng.reset_used_keys()
    rng.stream(SEED, "world/value/oops").u64()  # missing the attribute segment
    rng.stream(SEED, "shortcut/purpose/x").u64()
    assert rng.uncatalogued(rng.used_keys()) == ["shortcut/purpose/x", "world/value/oops"]
    rng.reset_used_keys()


@pytest.mark.vp("T-U6")
def test_T_U6d_attempt_index_must_be_a_decimal_integer():
    assert rng.catalogue_matches("assign/T6/fatal/attempt-12") == ["assign/<qtype>/<mode>/attempt-<k>"]
    assert rng.catalogue_matches("assign/T6/fatal/attempt-x") == []
