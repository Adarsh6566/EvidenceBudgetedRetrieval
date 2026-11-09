"""LLM layer refinement: failure classification.

Scope id ``LLM-OFFLINE`` (see test_llm_core.py). Four failure classes (parse_error, provider_error, grounding_error, empty_response) stay
separately observable in the ledger, degrade gracefully by default, raise under ``strict=True``, and are never reported as evidence-based
abstentions.
"""

import pytest

import llm_support as S
from ebr.llm import ledger as LE
from ebr.llm import roles as RO
from ebr.llm import systems as SY
from ebr.llm import types as T
from ebr.systems import policies as POL
from ebr.systems.index import Index

QUESTION = "What is the deployment region of Alpha?"
CHUNKS = [{"chunk_id": "c_1", "doc_id": "d_000000000000", "source": "docs", "header": "Alpha", "text": S.CHUNK}]
GOOD_ANALYSIS = S.dumps({"subject": "Alpha", "attribute": "region"})
NO_ANALYSIS = POL.Analysis(None, None, None)


def outage(request):
    raise T.ProviderError("RATE_LIMIT", "simulated rate limit")


def stack(analyse, read, **kwargs):
    client, provider, ledger = S.make_client({"analyse": analyse if callable(analyse) else (lambda r: analyse),
                                              "read": read if callable(read) else (lambda r: read)})
    return RO.LLMAnalyzer(client, S.ATTRS, **kwargs), RO.LLMReader(client, S.ATTRS, **kwargs), provider, ledger, client


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_outcome_vocabulary_is_closed_and_the_four_failures_are_a_subset():
    assert T.OUTCOMES == ("unchecked", "ok", "parse_error", "provider_error", "grounding_error", "empty_response")
    assert T.FAILURE_OUTCOMES == ("parse_error", "provider_error", "grounding_error", "empty_response")
    assert set(T.FAILURE_OUTCOMES) < set(T.OUTCOMES) and not {"ok", "unchecked"} & set(T.FAILURE_OUTCOMES)
    for cls in (T.ProviderError, T.GroundingError, T.EmptyResponse, T.ParseError):
        assert issubclass(cls, T.LLMError)
    assert not issubclass(T.CacheMiss, T.ProviderError) and not issubclass(T.ProviderError, T.CacheMiss)


@pytest.mark.vp("LLM-OFFLINE")
@pytest.mark.parametrize("text", ["", "   ", "\n\t\n"])
def test_LLM_OFFLINE_blank_text_is_an_empty_response_not_a_parse_error(text):
    analyser, reader, _, ledger, _ = stack(text, text)
    assert analyser.analyse(QUESTION) == NO_ANALYSIS and reader.candidates("c", 1, S.CHUNK) == []
    assert [(e.role, e.outcome) for e in ledger.entries()] == [("analyse", "empty_response"), ("read", "empty_response")]
    assert LE.failure_counts(ledger.entries()) == {"parse_error": 0, "provider_error": 0, "grounding_error": 0, "empty_response": 2}
    strict_a, strict_r, _, _, _ = stack(text, text, strict=True)
    with pytest.raises(T.EmptyResponse):
        strict_a.analyse(QUESTION)
    with pytest.raises(T.EmptyResponse):
        strict_r.candidates("c", 1, S.CHUNK)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_non_json_and_schema_violations_are_parse_errors_with_a_reason_code():
    analyser, reader, _, ledger, _ = stack("Alpha, region", S.dumps({"statements": [{"subject": "Alpha"}]}))
    assert analyser.analyse(QUESTION) == NO_ANALYSIS and reader.candidates("c", 1, S.CHUNK) == []
    assert [(e.outcome, e.detail) for e in ledger.entries()] == [("parse_error", "NOT_AN_OBJECT"), ("parse_error", "SCHEMA")]
    assert LE.failure_counts(ledger.entries())["parse_error"] == 2 and LE.failure_counts(ledger.entries())["empty_response"] == 0
    strict_a, strict_r, _, _, _ = stack("Alpha, region", S.dumps({"statements": [{"subject": "Alpha"}]}), strict=True)
    with pytest.raises(T.ParseError):
        strict_a.analyse(QUESTION)
    with pytest.raises(T.ParseError):
        strict_r.candidates("c", 1, S.CHUNK)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_grounding_failures_keep_the_verified_claims_and_count_accepted_and_rejected():
    mixed = S.statements(("Alpha", "region", "us-east", "Alpha is deployed to us-east."), ("Alpha", "tier", "tier-9", "The service tier of Alpha is tier-9."))
    analyser, reader, _, ledger, _ = stack(S.dumps({"subject": "Gamma", "attribute": "region"}), mixed)
    assert analyser.analyse(QUESTION) == POL.Analysis(None, "region", None)
    found = reader.candidates("c", 1, S.CHUNK)
    assert [(c.attribute, c.value) for c in found] == [("region", "us-east")]
    first, second = ledger.entries()
    assert (first.outcome, first.accepted, first.rejected, first.detail) == ("grounding_error", 1, 1, "subject_not_in_question")
    assert (second.outcome, second.accepted, second.rejected, second.detail) == ("grounding_error", 1, 1, "quote_not_in_text")
    strict_a, strict_r, _, _, _ = stack(S.dumps({"subject": "Gamma", "attribute": "region"}), mixed, strict=True)
    with pytest.raises(T.GroundingError):
        strict_a.analyse(QUESTION)
    with pytest.raises(T.GroundingError):
        strict_r.candidates("c", 1, S.CHUNK)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_repeated_identical_statement_is_dropped_without_being_a_failure():
    twice = S.statements(*([("Alpha", "region", "us-east", "Alpha is deployed to us-east.")] * 2))
    _, reader, _, ledger, _ = stack(GOOD_ANALYSIS, twice, strict=True)
    assert len(reader.candidates("c", 1, S.CHUNK)) == 1
    entry = ledger.entries()[0]
    assert (entry.outcome, entry.accepted, entry.rejected, entry.detail) == ("ok", 1, 1, "duplicate")


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_an_empty_but_valid_result_is_ok_not_a_failure():
    analyser, reader, _, ledger, _ = stack(S.dumps({"subject": None, "attribute": None}), S.dumps({"statements": []}), strict=True)
    assert analyser.analyse(QUESTION) == NO_ANALYSIS and reader.candidates("c", 1, S.CHUNK) == []
    assert [e.outcome for e in ledger.entries()] == ["ok", "ok"] and LE.run_is_clean(ledger.entries())


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_provider_error_is_recorded_degrades_gracefully_and_is_not_cached():
    analyser, reader, provider, ledger, client = stack(outage, outage)
    assert analyser.analyse(QUESTION) == NO_ANALYSIS and reader.candidates("c", 1, S.CHUNK) == []
    entries = ledger.entries()
    assert [(e.role, e.outcome, e.detail, e.source, e.finish_reason) for e in entries] == [
        ("analyse", "provider_error", "RATE_LIMIT", "provider", "error"), ("read", "provider_error", "RATE_LIMIT", "provider", "error")]
    assert all((e.input_tokens, e.output_tokens, e.cost_inference_micro_usd, e.cost_billed_micro_usd, e.cache_hit) == (0, 0, 0, 0, False) for e in entries)
    assert LE.failure_counts(entries)["provider_error"] == 2 and len(client.cache) == 0
    strict_a, strict_r, _, strict_ledger, _ = stack(outage, outage, strict=True)
    with pytest.raises(T.ProviderError):
        strict_a.analyse(QUESTION)
    with pytest.raises(T.ProviderError):
        strict_r.candidates("c", 1, S.CHUNK)
    assert [e.outcome for e in strict_ledger.entries()] == ["provider_error", "provider_error"]  # recorded even when raised


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_transient_provider_error_does_not_poison_a_later_identical_call():
    state = {"n": 0}

    def flaky(request):
        state["n"] += 1
        if state["n"] == 1:
            raise T.ProviderError("TIMEOUT", "first call fails")
        return GOOD_ANALYSIS

    analyser, _, provider, ledger, _ = stack(flaky, "{}")
    assert analyser.analyse(QUESTION) == NO_ANALYSIS
    assert analyser.analyse(QUESTION) == POL.Analysis("Alpha", "region", "Alpha deployment region")
    assert [e.outcome for e in ledger.entries()] == ["provider_error", "ok"] and provider.calls == 1


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_replay_misses_and_other_errors_still_stop_the_run_instead_of_degrading():
    def broken(request):
        raise T.LLMError("PROVIDER", "a bug, not an outage")
    analyser, _, _, ledger, _ = stack(broken, broken)
    with pytest.raises(T.LLMError):
        analyser.analyse(QUESTION)
    assert len(ledger) == 0  # configuration/bug errors leave no ledger entry and are not swallowed
    from ebr.llm import cache as CA
    from ebr.llm import providers as PV
    ledger2 = LE.Ledger(S.PRICES)
    replay_client = PV.CachedClient(PV.ReplayProvider(S.CONFIG, CA.ResponseCache()), CA.ResponseCache(), ledger2)
    with pytest.raises(T.CacheMiss):
        RO.LLMAnalyzer(replay_client, S.ATTRS).analyse(QUESTION)
    assert len(ledger2) == 0


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_ledger_health_helpers_treat_unchecked_and_empty_runs_as_not_clean():
    ledger = LE.Ledger(S.PRICES)
    assert not LE.run_is_clean(())  # no call at all is not evidence
    index = ledger.record(S.request("a"), T.LLMResponse("x", 1, 1, 0, "stop", "fake-m1"))
    assert not LE.run_is_clean(ledger.entries())  # unchecked
    ledger.set_outcome(index, "ok")
    assert LE.run_is_clean(ledger.entries()) and LE.abstention_is_evidence_based("abstain", ledger.entries())
    assert not LE.abstention_is_evidence_based("answer", ledger.entries())
    ledger.set_outcome(index, "grounding_error", accepted=0, rejected=1)
    assert not LE.run_is_clean(ledger.entries()) and not LE.abstention_is_evidence_based("abstain", ledger.entries())
    with pytest.raises(T.LLMError):
        ledger.set_outcome(index, "ok", accepted=-1)


def run_policy(analyse, read, name="hybrid-k3-suff"):
    analyser, reader, _, ledger, _ = stack(analyse, read)
    policy = SY.build_policies(Index(CHUNKS), reader, analyser)[name]
    return policy.run(QUESTION), ledger.drain()


@pytest.mark.vp("LLM-OFFLINE")
@pytest.mark.parametrize("analyse, read, failure", [
    ("not json", S.GOOD_STATEMENTS, "parse_error"),
    ("", S.GOOD_STATEMENTS, "empty_response"),
    (GOOD_ANALYSIS, "", "empty_response"),
    (GOOD_ANALYSIS, "{", "parse_error"),
    (outage, S.GOOD_STATEMENTS, "provider_error"),
    (GOOD_ANALYSIS, outage, "provider_error"),
    (S.dumps({"subject": "Zed", "attribute": "region"}), S.GOOD_STATEMENTS, "grounding_error"),
    (GOOD_ANALYSIS, S.statements(("Alpha", "region", "us-east", "invented sentence")), "grounding_error"),
])
def test_LLM_OFFLINE_a_policy_that_abstains_after_a_model_failure_is_not_an_evidence_based_abstention(analyse, read, failure):
    output, entries = run_policy(analyse, read)
    assert output.response_type == "abstain"
    assert failure in {e.outcome for e in entries} and LE.failure_counts(entries)[failure] >= 1
    assert not LE.run_is_clean(entries) and not LE.abstention_is_evidence_based(output.response_type, entries)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_clean_abstention_with_no_matching_statement_is_evidence_based():
    chunks_text_without_answer = S.dumps({"statements": []})
    output, entries = run_policy(GOOD_ANALYSIS, chunks_text_without_answer)
    assert output.response_type == "abstain" and [e.outcome for e in entries] == ["ok", "ok"]
    assert LE.abstention_is_evidence_based(output.response_type, entries)
