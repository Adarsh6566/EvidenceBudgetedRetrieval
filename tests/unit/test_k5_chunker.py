"""K5 tests: the chunker (ebr.corpus.chunker), Validation Plan T-U12 and WM INV-R2.

  T-U12   Chunker: chunk boundaries as specified (Spec section 3.6); every EU inside exactly one chunk; an over-long ``docs``
          paragraph splits at a sentence boundary.
  INV-R2  Every EU lies fully inside exactly one chunk.
  T-I19   Unsupported sources and impossible inputs are refused with a structured error.

Only the ``docs`` / ``issues`` rule exists; the others are refused (see the module docstring). The paragraph-packing policy
and the sentence-boundary rule are provisional conventions (Spec section 3.6 is silent) and are pinned here as such.
"""

import pytest

from ebr.common import rng
from ebr.corpus import chunker as C


def words(n, prefix="w"):
    return " ".join(f"{prefix}{i}" for i in range(n))


def sentence(n, tag):
    """A sentence of exactly n tokens ending in a full stop."""
    return " ".join([f"{tag}{i}" for i in range(n - 1)] + [f"{tag}end."])


def paragraphs(*texts):
    return "\n\n".join(texts) + "\n"


def texts_of(text, spans):
    return [text[c.start : c.end] for c in spans]


# --------------------------------------------------------------------------- T-U12 boundaries


@pytest.mark.vp("T-U12")
def test_T_U12_one_short_paragraph_is_one_chunk_spanning_exactly_the_paragraph():
    text = "# Title\n\nsome words here\n"
    chunks = C.chunk_text(text, source="docs")
    assert [(c.start, c.end) for c in chunks] == [(0, len("# Title\n\nsome words here"))]
    assert chunks[0].tokens == len(text.split())


@pytest.mark.vp("T-U12")
def test_T_U12_paragraphs_are_packed_up_to_200_tokens_and_a_chunk_is_cut_only_between_paragraphs():
    p1, p2, p3 = words(100, "a"), words(100, "b"), words(100, "c")
    text = paragraphs(p1, p2, p3)
    chunks = C.chunk_text(text, source="docs")
    assert texts_of(text, chunks) == [p1 + "\n\n" + p2, p3]  # exactly 200 tokens fit; the third paragraph starts a new chunk
    assert [c.tokens for c in chunks] == [200, 100]


@pytest.mark.vp("T-U12")
def test_T_U12_201_tokens_do_not_fit_one_chunk():
    p1, p2 = words(100, "a"), words(101, "b")
    text = paragraphs(p1, p2)
    assert texts_of(text, C.chunk_text(text, source="docs")) == [p1, p2]


@pytest.mark.vp("T-U12")
def test_T_U12_an_over_long_paragraph_splits_at_a_sentence_boundary_into_pieces_of_at_most_200_tokens():
    sentences = [sentence(50, "s1_"), sentence(50, "s2_"), sentence(50, "s3_"), sentence(50, "s4_"), sentence(50, "s5_")]
    paragraph = " ".join(sentences)  # 250 tokens in one paragraph
    text = paragraphs(paragraph)
    pieces = texts_of(text, C.chunk_text(text, source="docs"))
    assert pieces == [" ".join(sentences[:4]), sentences[4]]
    assert all(len(p.split()) <= 200 and p.endswith(".") for p in pieces)


@pytest.mark.vp("T-U12")
def test_T_U12_a_paragraph_after_an_over_long_one_starts_a_new_chunk():
    long_paragraph = " ".join(sentence(120, f"x{i}_") for i in range(2))  # 240 tokens: pieces of 120 and 120
    tail = words(10, "t")
    text = paragraphs("# head", long_paragraph, tail)
    pieces = texts_of(text, C.chunk_text(text, source="docs"))
    assert pieces[0] == "# head" and pieces[-1] == tail and len(pieces) == 4


@pytest.mark.vp("T-U12")
def test_T_U12_a_single_sentence_longer_than_the_limit_cannot_be_split_and_is_refused():
    text = paragraphs(sentence(201, "z"))
    with pytest.raises(C.ChunkError) as info:
        C.chunk_text(text, source="docs")
    assert info.value.code == "SENTENCE_TOO_LONG"


@pytest.mark.vp("T-U12")
def test_T_U12_a_sentence_ends_only_at_a_terminator_followed_by_whitespace_or_the_end():
    para = "Version 3.5 is current and stable. See https://example.org/a.b for more! Done?"
    text = paragraphs(para + " " + " ".join(sentence(40, f"q{i}_") for i in range(5)))
    pieces = texts_of(text, C.chunk_text(text, source="docs"))
    assert all(p.endswith((".", "!", "?")) for p in pieces) and len(pieces) == 2
    assert "3.5" in pieces[0] and "example.org/a.b" in pieces[0]  # no cut inside 3.5 or a.b


@pytest.mark.vp("T-U12")
def test_T_U12_the_limit_counts_whitespace_tokens_including_tabs_and_repeated_spaces():
    text = "a  b\tc\nd\n\n" + words(197, "e") + "\n"
    chunks = C.chunk_text(text, source="docs")
    assert [c.tokens for c in chunks] == [4, 197]  # 4 + 197 = 201 tokens does not fit one chunk


@pytest.mark.vp("T-U12")
def test_T_U12_issues_follow_the_same_rule_as_docs_and_the_limit_can_be_set():
    text = paragraphs(words(60, "a"), words(60, "b"), words(60, "c"))
    assert C.chunk_text(text, source="issues") == C.chunk_text(text, source="docs")
    assert [c.tokens for c in C.chunk_text(text, source="docs", max_tokens=120)] == [120, 60]
    assert [c.tokens for c in C.chunk_text(text, source="docs", max_tokens=60)] == [60, 60, 60]


@pytest.mark.vp("T-U12")
def test_T_U12_empty_or_blank_text_has_no_chunks():
    assert C.chunk_text("", source="docs") == [] and C.chunk_text("\n\n  \n", source="docs") == []


@pytest.mark.vp("T-U12")
def test_T_U12_chunks_partition_the_text_chunk_text_never_starts_or_ends_with_whitespace():
    rnd = rng.stream(11, "split/remainder")
    for case in range(200):
        count = rnd.randint(1, 8)
        paras = []
        for i in range(count):
            n_sentences = rnd.randint(1, 9)
            paras.append(" ".join(sentence(rnd.randint(1, 70), f"p{case}_{i}_{j}_") for j in range(n_sentences)))
        text = paragraphs(*paras)
        chunks = C.chunk_text(text, source="docs")
        pieces = texts_of(text, chunks)
        assert all(c.tokens == len(t.split()) <= 200 and t == t.strip() for c, t in zip(chunks, pieces))
        assert [c.end <= d.start for c, d in zip(chunks, chunks[1:])] == [True] * (len(chunks) - 1)
        assert "".join("".join(t.split()) for t in pieces) == "".join(text.split())  # every non-blank character is in exactly one chunk, in order
        assert text[: chunks[0].start].strip() == "" and text[chunks[-1].end :].strip() == ""


# --------------------------------------------------------------------------- INV-R2 containment


@pytest.mark.vp("INV-R2")
def test_INV_R2_every_span_inside_a_paragraph_is_contained_in_exactly_one_chunk():
    text = paragraphs(words(150, "a"), words(150, "b"), words(10, "c"))
    chunks = C.chunk_text(text, source="docs")
    spans = [(text.index("a0"), text.index("a0") + 5), (text.index("b149"), text.index("b149") + 4), (text.index("c9"), text.index("c9") + 2)]
    assert C.contain_units(chunks, spans) == [0, 1, 1]


@pytest.mark.vp("INV-R2")
def test_INV_R2_a_span_that_straddles_two_chunks_or_lies_in_none_is_a_structured_error():
    text = paragraphs(words(150, "a"), words(150, "b"))
    chunks = C.chunk_text(text, source="docs")
    assert len(chunks) == 2
    straddle = (chunks[0].end - 3, chunks[1].start + 3)
    for span in (straddle, (chunks[0].end, chunks[0].end + 1), (len(text) + 5, len(text) + 9)):
        with pytest.raises(C.ChunkError) as info:
            C.contain_units(chunks, [span])
        assert info.value.code == "CONTAINMENT"


@pytest.mark.vp("INV-R2")
def test_INV_R2_a_sentence_cut_through_an_evidence_unit_is_detected():
    """If a paragraph is split inside an EU's sentence the contract fails loudly rather than mapping the EU twice."""
    text = paragraphs(" ".join(sentence(120, f"u{i}_") for i in range(2)))
    chunks = C.chunk_text(text, source="docs")
    across = (chunks[0].start + 5, chunks[1].end - 5)
    with pytest.raises(C.ChunkError):
        C.contain_units(chunks, [across])


# --------------------------------------------------------------------------- T-I19 refusals


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("source", ["meetings", "api_specs", "db", "wiki", "", None])
def test_T_I19_sources_without_an_implemented_rule_are_refused(source):
    with pytest.raises(C.ChunkError) as info:
        C.chunk_text("text\n", source=source)
    assert info.value.code == "SOURCE_UNSUPPORTED"


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("limit", [0, -1, 1.5, True, "200", None])
def test_T_I19_an_invalid_token_limit_is_refused(limit):
    with pytest.raises(C.ChunkError) as info:
        C.chunk_text("text\n", source="docs", max_tokens=limit)
    assert info.value.code == "LIMIT_INVALID"


@pytest.mark.vp("T-U12")
def test_T_U12_a_line_of_only_spaces_is_a_blank_line_and_paragraph_spans_exclude_surrounding_whitespace():
    text = "   alpha beta  \n  gamma\n   \n\t\n  delta  \n"
    chunks = C.chunk_text(text, source="docs")
    assert texts_of(text, chunks) == ["alpha beta  \n  gamma\n   \n\t\n  delta"]  # one chunk: 5 tokens, cut only at the ends
    assert C.chunk_text(text, source="docs", max_tokens=3) and [c.tokens for c in C.chunk_text(text, source="docs", max_tokens=3)] == [3, 1]
    assert texts_of(text, C.chunk_text(text, source="docs", max_tokens=3)) == ["alpha beta  \n  gamma", "delta"]
