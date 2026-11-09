"""Offline LLM foundation, part 1: typed structures, prompt templates, the content-addressed cache and integer money.

All tests carry ``LLM-OFFLINE``: the Validation Plan has no row for the LLM layer (it is outside the M1 benchmark), so this scope id
stands in rather than borrowing an unrelated plan row. No test here touches a network, a clock or a credential.
"""

import dataclasses

import pytest

import llm_support as S
from ebr.common import canonical
from ebr.llm import cache as CA
from ebr.llm import ledger as LE
from ebr.llm import prompts as PR
from ebr.llm import types as T


# --------------------------------------------------------------------------- ModelConfig, LLMRequest, LLMResponse


@pytest.mark.vp("LLM-OFFLINE")
@pytest.mark.parametrize("args", [
    ("", "m"), ("p", ""), (" p", "m"), ("p", "m "), (None, "m"), ("p", 5),
    ("p", "m", [("a", 1)]), ("p", "m", (("b", 1), ("a", 2))), ("p", "m", (("a", 1), ("a", 2))), ("p", "m", (("a", 1.5),)),
    ("p", "m", (("a", True),)), ("p", "m", (("", 1),)), ("p", "m", (("a", 1, 2),)), ("p", "m", ("a",)),
])
def test_LLM_OFFLINE_invalid_model_configurations_are_rejected(args):
    with pytest.raises(T.LLMError) as info:
        T.ModelConfig(*args)
    assert info.value.code == "CONFIG"


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_model_config_is_its_identity_and_gives_canonical_key_material():
    config = T.ModelConfig("fake", "m", (("a", 1), ("b", "x")))
    assert config.material() == {"provider": "fake", "model_id": "m", "params": {"a": 1, "b": "x"}}
    assert config == T.ModelConfig("fake", "m", (("a", 1), ("b", "x"))) and config != T.ModelConfig("fake", "m")


@pytest.mark.vp("LLM-OFFLINE")
@pytest.mark.parametrize("over", [
    {"role": ""}, {"prompt_name": ""}, {"user": ""}, {"system": 5}, {"prompt_sha": "short"}, {"prompt_sha": "G" * 64}, {"prompt_sha": "A" * 64},
    {"max_tokens": 0}, {"max_tokens": -1}, {"max_tokens": True}, {"max_tokens": 1.5}, {"temperature_milli": -1}, {"temperature_milli": 0.0},
    {"temperature_milli": True},
])
def test_LLM_OFFLINE_invalid_requests_are_rejected(over):
    with pytest.raises(T.LLMError) as info:
        S.request(**over)
    assert info.value.code == "REQUEST"


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_request_hashes_its_rendered_input_and_exposes_its_fields():
    r = dataclasses.replace(S.request("some input"), fields=(("a", "1"), ("b", "2")))
    assert r.input_sha256 == canonical.sha256_text("some input") and r.field("b") == "2"
    with pytest.raises(T.LLMError):
        r.field("c")
    assert T.LLMRequest("r", "n", "a" * 64, "", "u", 1, 0).system == ""  # an empty system text is allowed


@pytest.mark.vp("LLM-OFFLINE")
@pytest.mark.parametrize("over", [
    {"text": 5}, {"finish_reason": None}, {"model_id": 1}, {"input_tokens": -1}, {"output_tokens": 1.0}, {"cache_read_tokens": True}, {"source": "live"},
])
def test_LLM_OFFLINE_invalid_responses_are_rejected(over):
    good = dict(text="t", input_tokens=1, output_tokens=1, cache_read_tokens=0, finish_reason="stop", model_id="m", source="provider")
    T.LLMResponse(**good)
    with pytest.raises(T.LLMError) as info:
        T.LLMResponse(**{**good, **over})
    assert info.value.code == "RESPONSE"
    assert set(T.SOURCES) == {"provider", "cache", "replay"}


# --------------------------------------------------------------------------- prompts


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_prompt_templates_render_strictly_and_hash_their_content():
    template = PR.PromptTemplate("t.v1", "read", "sys", "A <<x>> and <<y>> and <<x>>.", ("x", "y"), 50)
    request = template.render({"x": "1", "y": "2"})
    assert request.user == "A 1 and 2 and 1." and request.role == "read" and request.prompt_name == "t.v1" and request.max_tokens == 50
    assert request.prompt_sha256 == template.sha256 and dict(request.fields) == {"x": "1", "y": "2"} and request.temperature_milli == 0
    assert template.render({"x": "1", "y": "2"}, temperature_milli=300).temperature_milli == 300
    for bad in ({"x": "1"}, {"x": "1", "y": "2", "z": "3"}, {}, {"x": "1", "y": 2}, {"x": "<<y>>", "y": "2"}):
        with pytest.raises(T.LLMError) as info:
            template.render(bad)
        assert info.value.code == "PROMPT"
    for other in (dataclasses.replace(template, name="t.v2"), dataclasses.replace(template, system="sys2"), dataclasses.replace(template, max_tokens=51),
                  dataclasses.replace(template, user="A <<x>> and <<y>>."), dataclasses.replace(template, role="analyse")):
        assert other.sha256 != template.sha256


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_template_must_declare_exactly_the_fields_it_uses():
    with pytest.raises(T.LLMError):
        PR.PromptTemplate("t", "r", "s", "uses <<x>>", ("x", "y"), 5)
    with pytest.raises(T.LLMError):
        PR.PromptTemplate("t", "r", "s", "uses <<x>> and <<y>>", ("x",), 5)
    with pytest.raises(T.LLMError):
        PR.PromptTemplate("t", "r", "system has <<x>>", "uses <<x>>", ("x",), 5)
    assert PR.PromptTemplate("t", "r", "s", "no fields", (), 5).render({}).user == "no fields"


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_shipped_prompts_are_pinned_and_take_only_public_inputs():
    assert PR.ANALYSE_V1.fields == ("attributes", "question") and PR.READ_V1.fields == ("attributes", "chunk")
    assert (PR.ANALYSE_V1.role, PR.READ_V1.role) == ("analyse", "read")
    assert PR.ANALYSE_V1.sha256 == "984598826907d8bde88d138e5138abca1ff90112557b029e386cbe6c301dc1cb" and PR.READ_V1.sha256 == "a0d6b321eeac0a8c75933dd4819e460b273ff423394618646eae9a9fe81dd332"  # an edit to a prompt changes its hash and every cache key
    for template in (PR.ANALYSE_V1, PR.READ_V1):
        assert "JSON" in template.system and template.user.count("<<") == len(template.fields)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_attribute_specs_are_validated_and_listed_in_id_order():
    for bad in (("", "d", "p"), ("a", " ", "p"), ("a", "d", ""), ("a", "two\nlines", "p"), (None, "d", "p")):
        with pytest.raises(T.LLMError) as info:
            PR.AttributeSpec(*bad)
        assert info.value.code == "ATTRIBUTE"
    specs = (PR.AttributeSpec("tier", "service tier", "t"), PR.AttributeSpec("region", "deployment region", "r"))
    assert PR.format_attributes(specs) == "- region: deployment region\n- tier: service tier"


# --------------------------------------------------------------------------- cache key


def key(config=S.CONFIG, **over):
    return CA.cache_key(config, S.request(**over))


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_cache_key_covers_provider_model_configuration_prompt_and_rendered_input():
    base = key()
    assert base == key() and len(base) == 64
    assert key(S.CONFIG) != key(T.ModelConfig("other", "fake-m1", (("seed", 0),)))
    assert key(S.CONFIG) != key(T.ModelConfig("fake", "fake-m2", (("seed", 0),)))
    assert key(S.CONFIG) != key(T.ModelConfig("fake", "fake-m1", (("seed", 1),)))
    assert key(S.CONFIG) != key(T.ModelConfig("fake", "fake-m1"))
    for over in ({"user": "other input"}, {"prompt_sha": "b" * 64}, {"max_tokens": 101}, {"temperature_milli": 1}):
        assert key(**over) != base, over


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_cache_key_has_no_room_for_a_policy_a_run_a_chunk_or_a_rank():
    base = key()
    assert key(role="analyse") == base and key(prompt_name="renamed") == base and key(system="another system") == base  # only the template HASH counts
    with_fields = dataclasses.replace(S.request(), fields=(("question", "q"),))
    assert CA.cache_key(S.CONFIG, with_fields) == base  # fields are derived from the rendered input and add nothing
    assert sorted(CA.key_material(S.CONFIG, S.request())) == ["input_sha256", "max_tokens", "model_id", "params", "prompt_sha256", "provider", "temperature_milli"]
    a = PR.READ_V1.render({"chunk": "same text", "attributes": "- x: y"})
    b = PR.READ_V1.render({"chunk": "same text", "attributes": "- x: y"})
    assert CA.cache_key(S.CONFIG, a) == CA.cache_key(S.CONFIG, b)


# --------------------------------------------------------------------------- cache


def response(text="t", model="fake-m1", source="provider", **over):
    kwargs = dict(text=text, input_tokens=10, output_tokens=5, cache_read_tokens=0, finish_reason="stop", model_id=model, source=source)
    kwargs.update(over)
    return T.LLMResponse(**kwargs)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_cache_stores_and_returns_responses_marked_as_cache():
    cache = CA.ResponseCache()
    req = S.request()
    assert len(cache) == 0 and cache.get(CA.cache_key(S.CONFIG, req)) is None
    k = cache.put(S.CONFIG, req, response("answer"))
    assert k == CA.cache_key(S.CONFIG, req) and len(cache) == 1 and cache.keys() == [k]
    hit = cache.get(k)
    assert (hit.text, hit.source, hit.input_tokens, hit.output_tokens, hit.finish_reason, hit.model_id) == ("answer", "cache", 10, 5, "stop", "fake-m1")
    assert cache.put(S.CONFIG, req, response("answer", source="provider")) == k and len(cache) == 1  # the same answer again is idempotent
    with pytest.raises(T.LLMError) as info:
        cache.put(S.CONFIG, req, response("a different answer"))
    assert info.value.code == "CACHE_CONFLICT" and cache.get(k).text == "answer"
    with pytest.raises(T.LLMError):
        cache.put(S.CONFIG, req, response("answer", output_tokens=6))


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_cache_round_trips_through_canonical_jsonl_sorted_by_key():
    cache = CA.ResponseCache()
    for i in range(5):
        cache.put(S.CONFIG, S.request(f"input {i}"), response(f"answer {i}"))
    data = cache.to_jsonl_bytes()
    assert data.endswith(b"\n") and data.count(b"\n") == 5
    loaded = CA.ResponseCache.from_jsonl_bytes(data)
    assert loaded.keys() == cache.keys() and loaded.to_jsonl_bytes() == data
    assert all(loaded.get(k).text == cache.get(k).text for k in cache.keys())
    reversed_order = CA.ResponseCache()
    for i in reversed(range(5)):
        reversed_order.put(S.CONFIG, S.request(f"input {i}"), response(f"answer {i}"))
    assert reversed_order.to_jsonl_bytes() == data  # insertion order never matters
    assert len(CA.ResponseCache.from_jsonl_bytes(b"")) == 0 and CA.ResponseCache().to_jsonl_bytes() == b""


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_tampered_or_malformed_cache_file_is_refused():
    cache = CA.ResponseCache()
    cache.put(S.CONFIG, S.request("one"), response("a"))
    cache.put(S.CONFIG, S.request("two"), response("b"))
    records = canonical.canonical_jsonl_loads(cache.to_jsonl_bytes())

    def dump(items):
        return b"".join(canonical.canonical_bytes(r) + b"\n" for r in items)

    def broken(mutate):
        items = [dict(r) for r in records]
        mutate(items)
        with pytest.raises(T.LLMError) as info:
            CA.ResponseCache.from_jsonl_bytes(dump(items))
        assert info.value.code == "CACHE_FILE"

    broken(lambda items: items[0].update(response={**items[0]["response"], "text": "forged"}))  # text no longer matches its hash
    broken(lambda items: items[0].update(material={**items[0]["material"], "provider": "evil"}))  # key no longer matches its material
    broken(lambda items: items[0].update(key="0" * 64))
    broken(lambda items: items[0].pop("response_sha256"))
    broken(lambda items: items[0].update(extra=1))
    broken(lambda items: items[0].update(response={"text": "x"}))
    broken(lambda items: items.reverse())  # not sorted by key
    broken(lambda items: items.append(dict(items[1])))  # duplicate key
    bad_tokens = dict(records[0])
    bad_tokens["response"] = {**bad_tokens["response"], "input_tokens": -1}
    bad_tokens["response_sha256"] = canonical.sha256_canonical(bad_tokens["response"])
    with pytest.raises(T.LLMError):
        CA.ResponseCache.from_jsonl_bytes(dump([bad_tokens]))
    with pytest.raises(Exception):
        CA.ResponseCache.from_jsonl_bytes(b"not json\n")


# --------------------------------------------------------------------------- money and the ledger


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_money_is_integer_micro_usd_rounded_up_per_call():
    price = LE.ModelPrice(3_000_000, 15_000_000)  # 3 and 15 USD per million tokens
    assert LE.call_cost_micro_usd(1000, 500, price) == 10_500
    assert LE.call_cost_micro_usd(0, 0, price) == 0
    assert LE.call_cost_micro_usd(1, 0, LE.ModelPrice(1, 1)) == 1  # a tiny call still costs at least one micro-USD
    assert LE.call_cost_micro_usd(1_000_000, 0, LE.ModelPrice(1, 1)) == 1 and LE.call_cost_micro_usd(1_000_001, 0, LE.ModelPrice(1, 1)) == 2
    assert LE.call_cost_micro_usd(123_456_789, 987_654_321, price) == -(-(123_456_789 * 3_000_000 + 987_654_321 * 15_000_000) // 1_000_000)
    assert LE.call_cost_micro_usd(10, 10, LE.ModelPrice(0, 0)) == 0 and isinstance(LE.call_cost_micro_usd(7, 7, price), int)
    for bad in (-1, 1.5, True, None, "3"):
        with pytest.raises(T.LLMError):
            LE.ModelPrice(bad, 1)
        with pytest.raises(T.LLMError):
            LE.ModelPrice(1, bad)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_an_unknown_model_has_no_price_and_is_never_free():
    with pytest.raises(T.LLMError) as info:
        S.PRICES.price("mystery")
    assert info.value.code == "PRICE" and "mystery" in info.value.message
    ledger = LE.Ledger(S.PRICES)
    with pytest.raises(T.LLMError):
        ledger.record(S.request(), response(model="mystery"))
    assert len(ledger) == 0


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_ledger_charges_full_price_for_reuse_but_bills_only_provider_calls():
    ledger = LE.Ledger(S.PRICES)
    req = S.request()
    billed = ledger.record(req, response(input_tokens=1000, output_tokens=500))
    cached = ledger.record(req, response(input_tokens=1000, output_tokens=500, source="cache"))
    replayed = ledger.record(req, response(input_tokens=1000, output_tokens=500, source="replay", cache_read_tokens=7))
    first, second, third = ledger.entries()
    assert (billed, cached, replayed) == (0, 1, 2)
    assert (first.source, first.cache_hit, first.cost_inference_micro_usd, first.cost_billed_micro_usd) == ("provider", False, 10_500, 10_500)
    assert (second.source, second.cache_hit, second.cost_inference_micro_usd, second.cost_billed_micro_usd) == ("cache", True, 10_500, 0)
    assert (third.source, third.cache_hit, third.cost_inference_micro_usd, third.cost_billed_micro_usd, third.cache_read_tokens) == ("replay", True, 10_500, 0, 7)
    assert (first.role, first.model_id, first.prompt_name, first.prompt_sha256, first.input_sha256, first.finish_reason) == \
        ("read", "fake-m1", "p.v1", "a" * 64, req.input_sha256, "stop") and first.outcome == "unchecked"
    totals = LE.Ledger.totals(ledger.entries())
    assert totals == {"calls": 3, "cache_hits": 2, "input_tokens": 3000, "output_tokens": 1500, "cache_read_tokens": 7,
                      "cost_inference_micro_usd": 31_500, "cost_billed_micro_usd": 10_500, "latency_ms": 0}
    assert all(isinstance(v, int) for v in totals.values())


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_outcomes_are_set_per_entry_and_drain_empties_the_ledger():
    ledger = LE.Ledger(S.PRICES)
    ledger.record(S.request("a"), response())
    ledger.record(S.request("b"), response())
    ledger.set_outcome(1, "grounding_error", accepted=1, rejected=2, detail="attribute_unknown")
    assert [e.outcome for e in ledger.entries()] == ["unchecked", "grounding_error"]
    assert (ledger.entries()[1].accepted, ledger.entries()[1].rejected, ledger.entries()[1].detail) == (1, 2, "attribute_unknown")
    for bad_outcome in ("rejected:2", "unchecked", "", "OK"):
        with pytest.raises(T.LLMError):
            ledger.set_outcome(1, bad_outcome)
    for bad in (-1, 2, 99):
        with pytest.raises(T.LLMError):
            ledger.set_outcome(bad, "ok")
    drained = ledger.drain()
    assert len(drained) == 2 and len(ledger) == 0 and ledger.drain() == () and drained[1].outcome == "grounding_error"
    with pytest.raises(T.LLMError):
        ledger.set_outcome(0, "ok")  # the entry belongs to a drained run
    assert LE.Ledger.totals(()) == {"calls": 0, "cache_hits": 0, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
                                    "cost_inference_micro_usd": 0, "cost_billed_micro_usd": 0, "latency_ms": 0}
