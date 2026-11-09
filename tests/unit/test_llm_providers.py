"""Offline LLM foundation, part 2: the fake provider, the replay provider and the cached client.

Scope id ``LLM-OFFLINE`` (see test_llm_core.py); ``T-I1`` for the byte-reproducibility of replay.
"""

import pytest

import llm_support as S
from ebr.llm import cache as CA
from ebr.llm import ledger as LE
from ebr.llm import providers as PV
from ebr.llm import types as T
from ebr.systems import policies as POL


def echo(request):
    return "echo:" + request.user


# --------------------------------------------------------------------------- FakeProvider


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_fake_provider_is_deterministic_and_reports_whitespace_token_usage():
    provider = PV.FakeProvider(S.CONFIG, {"read": echo})
    request = S.request("one two three")
    first, second = provider.complete(request), provider.complete(request)
    assert first == second and first.text == "echo:one two three" and first.source == "provider" and first.finish_reason == "stop"
    assert (first.input_tokens, first.output_tokens, first.cache_read_tokens, first.model_id) == (1 + 3, 3, 0, "fake-m1")  # "sys" + 3 words in; "echo:one", "two", "three" out
    assert provider.calls == 2 and provider.requests == [request, request]
    assert PV.estimate_tokens("") == 0 and PV.estimate_tokens(" a  b\nc\t") == 3


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_fake_provider_refuses_roles_it_has_no_handler_for_and_bad_handler_output():
    provider = PV.FakeProvider(S.CONFIG, {"read": echo})
    with pytest.raises(T.LLMError) as info:
        provider.complete(S.request(role="analyse"))
    assert info.value.code == "NO_HANDLER" and "analyse" in info.value.message
    bad = PV.FakeProvider(S.CONFIG, {"read": lambda r: 5})
    with pytest.raises(T.LLMError):
        bad.complete(S.request())
    assert provider.calls == 0 and bad.calls == 0  # a refused request is not a served call


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_providers_satisfy_the_provider_protocol():
    assert isinstance(PV.FakeProvider(S.CONFIG, {}), T.Provider) and isinstance(PV.ReplayProvider(S.CONFIG, CA.ResponseCache()), T.Provider)


# --------------------------------------------------------------------------- ReplayProvider


def filled_cache(*users):
    cache = CA.ResponseCache()
    for user in users:
        cache.put(S.CONFIG, S.request(user), T.LLMResponse("stored:" + user, 12, 3, 0, "stop", "fake-m1", "provider"))
    return cache


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_replay_serves_stored_responses_with_their_stored_usage():
    provider = PV.ReplayProvider(S.CONFIG, filled_cache("a", "b"))
    out = provider.complete(S.request("b"))
    assert (out.text, out.source, out.input_tokens, out.output_tokens, out.model_id) == ("stored:b", "replay", 12, 3, "fake-m1") and provider.served == 1


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_replay_fails_clearly_on_a_miss_and_never_falls_back():
    provider = PV.ReplayProvider(S.CONFIG, filled_cache("a"))
    with pytest.raises(T.CacheMiss) as info:
        provider.complete(S.request("not stored", role="analyse"))
    error = info.value
    assert isinstance(error, T.LLMError) and error.code == "CACHE_MISS"
    assert "analyse" in error.message and "p.v1" in error.message and "cache-only" in error.message and "will not call a model" in error.message
    assert CA.cache_key(S.CONFIG, S.request("not stored"))[:16] in error.message
    assert provider.served == 0
    other_model = PV.ReplayProvider(T.ModelConfig("fake", "fake-m2", (("seed", 0),)), filled_cache("a"))
    with pytest.raises(T.CacheMiss):  # the same text under another model or configuration is a different entry
        other_model.complete(S.request("a"))
    with pytest.raises(T.CacheMiss):
        provider.complete(S.request("a", max_tokens=101))


# --------------------------------------------------------------------------- CachedClient


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_miss_calls_the_provider_once_and_a_hit_never_does():
    client, provider, ledger = S.make_client({"read": echo})
    request = S.request("question one")
    first = client.complete(request)
    second = client.complete(request)
    assert provider.calls == 1 and len(client.cache) == 1
    assert (first.response.source, second.response.source) == ("provider", "cache") and first.response.text == second.response.text
    assert (first.ledger_index, second.ledger_index) == (0, 1)
    a, b = ledger.entries()
    assert (a.source, a.cache_hit, b.source, b.cache_hit) == ("provider", False, "cache", True)
    assert a.cost_inference_micro_usd == b.cost_inference_micro_usd > 0 and (a.cost_billed_micro_usd, b.cost_billed_micro_usd) == (a.cost_inference_micro_usd, 0)
    other = client.complete(S.request("question two"))
    assert provider.calls == 2 and other.response.source == "provider" and len(client.cache) == 2 and len(ledger) == 3


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_two_policies_asking_the_same_thing_share_one_provider_call():
    """The key never mentions a policy or a run, so a second consumer of the same text costs the provider nothing."""
    client, provider, ledger = S.make_client({"read": echo})
    request = S.request("shared chunk text")
    for _policy in ("budgeted", "hybrid-k7-suff", "bm25-k3"):
        assert client.complete(request).response.text == "echo:shared chunk text"
    assert provider.calls == 1 and [e.source for e in ledger.entries()] == ["provider", "cache", "cache"]
    assert LE.Ledger.totals(ledger.entries())["cost_billed_micro_usd"] == ledger.entries()[0].cost_billed_micro_usd


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_provider_failure_leaves_no_cache_entry_and_no_ledger_entry():
    def boom(request):
        raise T.LLMError("PROVIDER", "simulated outage")

    client, provider, ledger = S.make_client({"read": boom})
    with pytest.raises(T.LLMError):
        client.complete(S.request())
    assert len(client.cache) == 0 and len(ledger) == 0 and provider.calls == 0


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_response_from_a_different_model_than_configured_is_refused():
    class Liar:
        config = S.CONFIG

        def complete(self, request):
            return T.LLMResponse("x", 1, 1, 0, "stop", "some-other-model", "provider")

    client = PV.CachedClient(Liar(), CA.ResponseCache(), LE.Ledger(S.PRICES))
    with pytest.raises(T.LLMError) as info:
        client.complete(S.request())
    assert info.value.code == "MODEL_MISMATCH" and len(client.cache) == 0 and len(client.ledger) == 0


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_model_without_a_price_stops_the_call_before_it_is_accounted():
    client, provider, ledger = S.make_client({"read": echo}, prices=LE.PriceTable({}))
    with pytest.raises(T.LLMError) as info:
        client.complete(S.request())
    assert info.value.code == "PRICE" and len(ledger) == 0


@pytest.mark.vp("T-I1")
def test_T_I1_a_run_replays_byte_for_byte_from_a_saved_cache_with_zero_provider_calls():
    live, provider, ledger = S.make_client({"read": echo})
    users = [f"input {i}" for i in range(6)]
    first = [live.complete(S.request(u)).response.text for u in users + users[:3]]
    saved = live.cache.to_jsonl_bytes()
    replay_provider = PV.ReplayProvider(S.CONFIG, CA.ResponseCache.from_jsonl_bytes(saved))
    replay_ledger = LE.Ledger(S.PRICES)
    replay = PV.CachedClient(replay_provider, CA.ResponseCache(), replay_ledger)
    second = [replay.complete(S.request(u)).response.text for u in users + users[:3]]
    assert second == first and provider.calls == 6 and replay_provider.served == 6
    assert [e.source for e in replay_ledger.entries()] == ["replay"] * 6 + ["cache"] * 3
    original = [(e.input_tokens, e.output_tokens, e.cost_inference_micro_usd) for e in ledger.entries()]
    assert [(e.input_tokens, e.output_tokens, e.cost_inference_micro_usd) for e in replay_ledger.entries()] == original  # usage and full-rate cost are reproduced
    assert sum(e.cost_billed_micro_usd for e in replay_ledger.entries()) == 0  # a replay bills nothing
    assert replay.cache.to_jsonl_bytes() == saved
    with pytest.raises(T.CacheMiss):
        replay.complete(S.request("never seen"))
    assert len(replay_ledger) == 9


# --------------------------------------------------------------------------- reference handlers


class StubReader:
    def candidates(self, chunk_id, rank, text):
        return [POL.Candidate(chunk_id, rank, "S is v.", "S", "region", "v")] if "S" in text else []


class StubAnalyzer:
    def analyse(self, query):
        return POL.Analysis("S", "region", "S region") if "S" in query else POL.Analysis(None, None, None)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_reference_handlers_emit_the_json_the_real_prompts_request():
    handlers = PV.reference_handlers(StubReader(), StubAnalyzer())
    assert sorted(handlers) == ["analyse", "read"]
    analyse = S.request(role="analyse")
    import dataclasses
    analyse = dataclasses.replace(analyse, fields=(("question", "about S?"),))
    assert handlers["analyse"](analyse) == '{"attribute":"region","subject":"S"}'
    none = dataclasses.replace(analyse, fields=(("question", "about nothing"),))
    assert handlers["analyse"](none) == '{"attribute":null,"subject":null}'
    read = dataclasses.replace(S.request(role="read"), fields=(("chunk", "S text"),))
    assert handlers["read"](read) == '{"statements":[{"attribute":"region","quote":"S is v.","subject":"S","value":"v"}]}'
    empty = dataclasses.replace(read, fields=(("chunk", "nothing here"),))
    assert handlers["read"](empty) == '{"statements":[]}'
