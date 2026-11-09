"""LLM layer: only normally completed responses are cached; incomplete ones keep their ledger records.

Scope id ``LLM-OFFLINE`` (see test_llm_core.py).
"""

import pytest

import llm_support as S
from ebr.llm import cache as CA
from ebr.llm import ledger as LE
from ebr.llm import providers as PV
from ebr.llm import roles as RO
from ebr.llm import systems as SY
from ebr.llm import types as T
from ebr.systems import policies as POL
from ebr.systems.index import Index

QUESTION = "What is the deployment region of Alpha?"
GOOD = S.dumps({"subject": "Alpha", "attribute": "region"})
CHUNKS = [{"chunk_id": "c_1", "doc_id": "d_000000000000", "source": "docs", "header": "Alpha", "text": S.CHUNK}]


class Scripted:
    """A provider that replays a list of (text, finish_reason) answers, then repeats the last one."""

    def __init__(self, *answers):
        self.config, self.answers, self.calls = S.CONFIG, list(answers), 0

    def complete(self, request):
        text, finish = self.answers[min(self.calls, len(self.answers) - 1)]
        self.calls += 1
        return T.LLMResponse(text, 100, 20, 0, finish, self.config.model_id, "provider")


def client_for(*answers):
    provider = Scripted(*answers)
    cache, ledger = CA.ResponseCache(), LE.Ledger(S.PRICES)
    return PV.CachedClient(provider, cache, ledger), provider, cache, ledger


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_normal_finish_reasons_are_exactly_the_documented_set():
    assert T.NORMAL_FINISH_REASONS == ("stop", "end_turn", "stop_sequence")


@pytest.mark.vp("LLM-OFFLINE")
@pytest.mark.parametrize("finish", ["stop", "end_turn", "stop_sequence"])
def test_LLM_OFFLINE_a_normally_finished_response_is_cached_and_served_again_from_the_cache(finish):
    client, provider, cache, ledger = client_for((GOOD, finish))
    analyser = RO.LLMAnalyzer(client, S.ATTRS)
    analyser.analyse(QUESTION)
    analyser.analyse(QUESTION)
    assert len(cache) == 1 and provider.calls == 1 and [e.source for e in ledger.entries()] == ["provider", "cache"]
    assert [e.outcome for e in ledger.entries()] == ["ok", "ok"]


@pytest.mark.vp("LLM-OFFLINE")
@pytest.mark.parametrize("finish", ["length", "max_tokens", "refusal", "error", "", "something_new"])
def test_LLM_OFFLINE_an_incomplete_response_is_not_cached_but_is_ledgered_with_its_real_finish_reason_and_cost(finish):
    client, provider, cache, ledger = client_for((GOOD, finish))
    analyser = RO.LLMAnalyzer(client, S.ATTRS)
    analyser.analyse(QUESTION)
    analyser.analyse(QUESTION)  # an identical call asks the provider again
    assert len(cache) == 0 and provider.calls == 2
    entries = ledger.entries()
    assert [(e.source, e.cache_hit, e.finish_reason) for e in entries] == [("provider", False, finish)] * 2
    assert all(e.cost_billed_micro_usd == e.cost_inference_micro_usd > 0 and (e.input_tokens, e.output_tokens) == (100, 20) for e in entries)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_an_incomplete_response_is_a_parse_error_even_when_its_text_happens_to_parse():
    client, _, cache, ledger = client_for((GOOD, "length"))
    assert RO.LLMAnalyzer(client, S.ATTRS).analyse(QUESTION) == POL.Analysis(None, None, None)
    entry = ledger.entries()[0]
    assert (entry.outcome, entry.detail, entry.finish_reason) == ("parse_error", "INCOMPLETE", "length")
    strict_client, _, _, strict_ledger = client_for((GOOD, "max_tokens"))
    with pytest.raises(T.ParseError) as info:
        RO.LLMAnalyzer(strict_client, S.ATTRS, strict=True).analyse(QUESTION)
    assert info.value.code == "INCOMPLETE" and strict_ledger.entries()[0].outcome == "parse_error"
    reader_client, _, reader_cache, reader_ledger = client_for((S.GOOD_STATEMENTS, "length"))
    assert RO.LLMReader(reader_client, S.ATTRS).candidates("c", 1, S.CHUNK) == []
    assert reader_ledger.entries()[0].outcome == "parse_error" and len(reader_cache) == 0 and len(cache) == 0


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_blank_text_stays_an_empty_response_even_when_it_was_cut_off():
    client, _, cache, ledger = client_for(("", "length"))
    RO.LLMAnalyzer(client, S.ATTRS).analyse(QUESTION)
    assert ledger.entries()[0].outcome == "empty_response" and len(cache) == 0


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_truncated_answer_never_blocks_a_later_complete_answer_for_the_same_input():
    client, provider, cache, ledger = client_for(("{\"subject\": \"Al", "length"), (GOOD, "stop"))
    analyser = RO.LLMAnalyzer(client, S.ATTRS)
    assert analyser.analyse(QUESTION) == POL.Analysis(None, None, None)
    assert analyser.analyse(QUESTION).subject == "Alpha"  # no CACHE_CONFLICT: the truncated text was never stored
    assert analyser.analyse(QUESTION).subject == "Alpha"
    assert [(e.source, e.outcome) for e in ledger.entries()] == [("provider", "parse_error"), ("provider", "ok"), ("cache", "ok")]
    assert len(cache) == 1 and provider.calls == 2


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_policy_that_abstains_after_a_truncated_response_is_not_an_evidence_based_abstention():
    client, _, cache, ledger = client_for((GOOD, "length"))
    policy = SY.build_policies(Index(CHUNKS), RO.LLMReader(client, S.ATTRS), RO.LLMAnalyzer(client, S.ATTRS))["hybrid-k3-suff"]
    out = policy.run(QUESTION)
    assert out.response_type == "abstain" and len(cache) == 0
    assert LE.failure_counts(ledger.entries())["parse_error"] >= 1 and not LE.abstention_is_evidence_based(out.response_type, ledger.entries())


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_replay_of_a_cache_built_from_complete_answers_only_still_serves_everything():
    client, _, cache, _ = client_for((GOOD, "stop"))
    RO.LLMAnalyzer(client, S.ATTRS).analyse(QUESTION)
    replay_ledger = LE.Ledger(S.PRICES)
    replay = PV.CachedClient(PV.ReplayProvider(S.CONFIG, CA.ResponseCache.from_jsonl_bytes(cache.to_jsonl_bytes())), CA.ResponseCache(), replay_ledger)
    assert RO.LLMAnalyzer(replay, S.ATTRS).analyse(QUESTION).subject == "Alpha" and replay_ledger.entries()[0].source == "replay"
