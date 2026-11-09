"""Offline LLM foundation, part 4: ``LLMAnalyzer`` and ``LLMReader`` with scripted model output.

Scope id ``LLM-OFFLINE`` (see test_llm_core.py). Every model response here is scripted text, so each test controls exactly what the
"model" says, including malformed, ungrounded and unsupported output.
"""

import pytest

import llm_support as S
from ebr.llm import prompts as PR
from ebr.llm import roles as RO
from ebr.llm import types as T
from ebr.systems import policies as POL

QUESTION = "What is the deployment region of Alpha?"


def scripted(analyse=None, read=None, **kwargs):
    handlers = {}
    if analyse is not None:
        handlers["analyse"] = analyse if callable(analyse) else (lambda r: analyse)
    if read is not None:
        handlers["read"] = read if callable(read) else (lambda r: read)
    return S.make_client(handlers, **kwargs)


def analyser(analyse, **kwargs):
    client, provider, ledger = scripted(analyse=analyse)
    return RO.LLMAnalyzer(client, S.ATTRS, **kwargs), provider, ledger


def reader(read, **kwargs):
    client, provider, ledger = scripted(read=read)
    return RO.LLMReader(client, S.ATTRS, **kwargs), provider, ledger


# --------------------------------------------------------------------------- LLMAnalyzer


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_analyser_returns_an_analysis_with_the_question_subject_and_a_followup_focus():
    llm, provider, ledger = analyser(S.dumps({"subject": "Alpha", "attribute": "region"}))
    analysis = llm.analyse(QUESTION)
    assert analysis == POL.Analysis("Alpha", "region", "Alpha deployment region")
    assert [e.outcome for e in ledger.entries()] == ["ok"] and ledger.entries()[0].role == "analyse" and ledger.entries()[0].prompt_name == "analyse.v1"
    (request,) = provider.requests
    assert dict(request.fields) == {"question": QUESTION, "attributes": PR.format_attributes(S.ATTRS)}
    assert request.user == PR.ANALYSE_V1.render(dict(request.fields)).user and request.prompt_sha256 == PR.ANALYSE_V1.sha256
    assert QUESTION in request.user and "- region: deployment region; region" in request.user and "- tier: service tier; tier" in request.user


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_nulls_give_a_partial_analysis_and_no_focus():
    for payload, expected in [({"subject": "Alpha", "attribute": None}, POL.Analysis("Alpha", None, None)),
                              ({"subject": None, "attribute": "tier"}, POL.Analysis(None, "tier", None)),
                              ({"subject": None, "attribute": None}, POL.Analysis(None, None, None))]:
        llm, _, ledger = analyser(S.dumps(payload))
        assert llm.analyse(QUESTION) == expected and ledger.entries()[0].outcome == "ok"


@pytest.mark.vp("LLM-OFFLINE")
@pytest.mark.parametrize("text", [
    "Alpha, region", "```json\n{\"subject\": \"Alpha\", \"attribute\": \"region\"}\n```", "[\"Alpha\"]", "{\"subject\": \"Alpha\"}",
    "{\"subject\": \"Alpha\", \"attribute\": \"region\", \"confidence\": 1}", "{\"subject\": 7, \"attribute\": \"region\"}", "{\"subject\": \"Alpha\", \"attribute\": 1.5}",
])
def test_LLM_OFFLINE_a_malformed_analysis_yields_no_analysis_records_the_failure_and_raises_only_when_strict(text):
    llm, _, ledger = analyser(text)
    assert llm.analyse(QUESTION) == POL.Analysis(None, None, None) and ledger.entries()[0].outcome == "parse_error"
    strict, _, strict_ledger = analyser(text, strict=True)
    with pytest.raises(T.ParseError):
        strict.analyse(QUESTION)
    assert strict_ledger.entries()[0].outcome == "parse_error"


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_an_ungrounded_subject_or_unknown_attribute_is_dropped_and_counted():
    llm, _, ledger = analyser(S.dumps({"subject": "Beta", "attribute": "region"}))
    assert llm.analyse(QUESTION) == POL.Analysis(None, "region", None)
    assert (ledger.entries()[0].outcome, ledger.entries()[0].accepted, ledger.entries()[0].rejected) == ("grounding_error", 1, 1)
    llm, _, ledger = analyser(S.dumps({"subject": "Beta", "attribute": "colour"}))
    assert llm.analyse(QUESTION) == POL.Analysis(None, None, None)
    assert (ledger.entries()[0].outcome, ledger.entries()[0].accepted, ledger.entries()[0].rejected) == ("grounding_error", 0, 2)
    assert ledger.entries()[0].detail == "attribute_unknown,subject_not_in_question"
    llm, _, ledger = analyser(S.dumps({"subject": "alpha", "attribute": "tier"}))  # the subject must be copied exactly, case included
    assert llm.analyse(QUESTION) == POL.Analysis(None, "tier", None) and ledger.entries()[0].outcome == "grounding_error"


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_analyser_validates_its_inputs_and_caches_by_content():
    llm, provider, ledger = analyser(S.dumps({"subject": "Alpha", "attribute": "region"}))
    for bad in (None, 5, "", "   ", ["q"]):
        with pytest.raises(TypeError):
            llm.analyse(bad)
    assert provider.calls == 0 and len(ledger) == 0
    llm.analyse(QUESTION)
    llm.analyse(QUESTION)
    assert provider.calls == 1 and [e.source for e in ledger.entries()] == ["provider", "cache"]
    llm.analyse(QUESTION + " ")  # different text, different input
    assert provider.calls == 2
    with pytest.raises(ValueError):
        RO.LLMAnalyzer(llm.client, ())
    other = RO.LLMAnalyzer(llm.client, S.ATTRS[:1])  # another vocabulary is another prompt input and another cache entry
    other.analyse(QUESTION)
    assert provider.calls == 3
    hotter = RO.LLMAnalyzer(llm.client, S.ATTRS, temperature_milli=500)
    hotter.analyse(QUESTION)
    assert provider.calls == 4  # the configuration is part of the key


# --------------------------------------------------------------------------- LLMReader


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_reader_returns_verified_statements_as_candidates_with_the_callers_chunk_id_and_rank():
    llm, provider, ledger = reader(S.GOOD_STATEMENTS)
    found = llm.candidates("c_000000000007", 4, S.CHUNK)
    assert found == [POL.Candidate("c_000000000007", 4, "Alpha is deployed to us-east.", "Alpha", "region", "us-east"),
                     POL.Candidate("c_000000000007", 4, "The service tier of Alpha is tier-1.", "Alpha", "tier", "tier-1")]
    assert ledger.entries()[0].outcome == "ok" and ledger.entries()[0].role == "read" and ledger.entries()[0].prompt_name == "read.v1"
    (request,) = provider.requests
    assert dict(request.fields) == {"chunk": S.CHUNK, "attributes": PR.format_attributes(S.ATTRS)}
    assert "c_000000000007" not in request.user and "c_000000000007" not in request.system  # the chunk id and rank never reach the model
    assert S.CHUNK in request.user


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_same_text_under_different_chunk_ids_and_ranks_is_one_model_call():
    llm, provider, ledger = reader(S.GOOD_STATEMENTS)
    a = llm.candidates("c_a", 1, S.CHUNK)
    b = llm.candidates("c_b", 9, S.CHUNK)
    assert provider.calls == 1 and [e.source for e in ledger.entries()] == ["provider", "cache"]
    assert [(c.subject, c.attribute, c.value, c.sentence) for c in a] == [(c.subject, c.attribute, c.value, c.sentence) for c in b]
    assert (a[0].chunk_id, a[0].rank, b[0].chunk_id, b[0].rank) == ("c_a", 1, "c_b", 9)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_invalid_quotes_and_unsupported_values_never_become_candidates():
    payload = S.statements(
        ("Alpha", "region", "us-east", "Alpha is deployed to us-east."),            # good
        ("Alpha", "region", "eu-west", "Alpha is deployed to us-east."),            # value the quote does not state
        ("Alpha", "tier", "tier-2", "The service tier of Alpha is tier-2."),        # quote not in the text
        ("Alpha", "colour", "red", "Alpha is deployed to us-east."),               # attribute outside the vocabulary
        ("Beta", "region", "us-east", "Alpha is deployed to us-east."),            # subject the quote does not name
        ("Alpha", "region", "us-east", "Alpha is deployed to us-east."))           # duplicate
    llm, _, ledger = reader(payload)
    found = llm.candidates("c", 1, S.CHUNK)
    assert [(c.attribute, c.value) for c in found] == [("region", "us-east")]
    entry = ledger.entries()[0]
    assert (entry.outcome, entry.accepted, entry.rejected) == ("grounding_error", 1, 5)
    assert entry.detail == "attribute_unknown,duplicate,quote_not_in_text,subject_not_in_quote,value_not_in_quote"


@pytest.mark.vp("LLM-OFFLINE")
@pytest.mark.parametrize("text", [
    "I found: Alpha is deployed to us-east.", "```json\n{\"statements\": []}\n```", "{\"statements\": \"none\"}", "{\"statements\": [{\"subject\": \"Alpha\"}]}",
    "{\"statements\": [], \"note\": \"x\"}", "[]", "{\"statements\": [{\"subject\": \"A\", \"attribute\": \"region\", \"value\": 5, \"quote\": \"q\"}]}",
])
def test_LLM_OFFLINE_a_malformed_reading_yields_no_candidates_records_the_failure_and_raises_only_when_strict(text):
    llm, _, ledger = reader(text)
    assert llm.candidates("c", 1, S.CHUNK) == [] and ledger.entries()[0].outcome == "parse_error"
    strict, _, strict_ledger = reader(text, strict=True)
    with pytest.raises(T.ParseError):
        strict.candidates("c", 1, S.CHUNK)
    assert strict_ledger.entries()[0].outcome == "parse_error"


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_blank_chunk_costs_no_model_call_and_an_empty_answer_is_a_valid_reading():
    llm, provider, ledger = reader(S.dumps({"statements": []}))
    for blank in ("", "   ", "\n\n\t"):
        assert llm.candidates("c", 1, blank) == []
    assert provider.calls == 0 and len(ledger) == 0
    assert llm.candidates("c", 1, "text with no statements") == [] and ledger.entries()[0].outcome == "ok"
    with pytest.raises(ValueError):
        RO.LLMReader(llm.client, ())


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_reader_can_feed_a_policy_end_to_end_with_scripted_output():
    from ebr.systems.index import Index
    chunks = [{"chunk_id": "c_1", "doc_id": "d_000000000000", "source": "docs", "header": "Alpha", "text": S.CHUNK}]
    client, provider, ledger = scripted(analyse=S.dumps({"subject": "Alpha", "attribute": "region"}), read=S.GOOD_STATEMENTS)
    policy = POL.SufficiencySingleShot(Index(chunks), RO.LLMReader(client, S.ATTRS), RO.LLMAnalyzer(client, S.ATTRS), 3)
    out = policy.run(QUESTION)
    assert out.response_type == "answer" and out.final_values == ("us-east",) and out.cited_chunk_ids == ("c_1",)
    assert [e.role for e in ledger.entries()] == ["analyse", "read"] and provider.calls == 2
