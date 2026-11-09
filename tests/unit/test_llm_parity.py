"""Offline LLM foundation, part 5: the fake provider reproduces the deterministic baseline exactly, and all policies share one reader and analyser.

Everything runs on the real generated population (the medium world, clean snapshot and both missing-evidence snapshots) with the
fake provider driven by the deterministic ``Reader`` and ``QueryAnalyzer``. The deterministic experiment code is only READ here, as the
reference; it is not modified.

  T-I1       reproducibility: parity with the deterministic baseline, and byte-for-byte replay with zero provider calls.
  LLM-OFFLINE  shared collaborators, one model and prompt set, ledger accounting, prompt contents.
"""

import functools
import re

import pytest

import k10_support as K
from ebr.experiment import runner as R
from ebr.llm import cache as CA
from ebr.llm import ledger as LE
from ebr.llm import prompts as PR
from ebr.llm import providers as PV
from ebr.llm import roles as RO
from ebr.llm import systems as SY
from ebr.llm import types as T
from ebr.llm import vocabulary as VOC
from ebr.systems import policies as POL
from ebr.systems.index import normalise

def config_for(snapshot_key):
    """The fake reproduces the DETERMINISTIC analyser, which reads the snapshot's corpus; so its configuration names the corpus. A real model's analysis
    depends on the question alone and needs no such parameter (see the report: this is where the approved query-extracted subject design differs)."""
    return T.ModelConfig("fake", "fake-reference-v1", (("corpus", snapshot_key),))


PRICES = LE.PriceTable({"fake-reference-v1": LE.ModelPrice(3_000_000, 15_000_000)})
INTERNAL_ID = re.compile(r"F\d{4}|eu:|\bq\d{3}\b|C_(missing|outdated|irrelevant|conflict)|@s\d+|\bfatal\b|\bsuperseded\b|\bdistractor\b|\bgold\b|\bsidecar\b")


def parity_attributes():
    """TEST-ONLY. The independent descriptions of the production vocabulary, with each follow-up phrase set to the deterministic analyser's
    own phrase (its first cue, normalised) so follow-up queries stay byte-identical to the baseline. The fake provider ignores descriptions;
    this derivation of phrases from the lexicon exists nowhere in production code."""
    lexicon = K.lexicon()
    return tuple(PR.AttributeSpec(s.attribute_id, s.description, normalise(lexicon[s.attribute_id][0])) for s in VOC.default_attributes())


def frames():
    return {k: list(v) for k, v in K.population().pool.frames.items()}


@functools.lru_cache(maxsize=1)
def deterministic():
    pop = K.population()
    return {key: R.build_systems(snap.chunks, frames(), K.lexicon()) for key, snap in pop.snapshots.items()}


class Rig:
    """One LLM-backed stack per snapshot: shared provider, cache, ledger, reader, analyser; the five policies built around them."""

    def __init__(self, provider_factory=None, cache=None):  # provider_factory(config, reader, analyser) -> Provider
        pop = K.population()
        det = deterministic()
        self.ledger = LE.Ledger(PRICES)
        self.cache = cache if cache is not None else CA.ResponseCache()
        self.providers, self.readers, self.analysers, self.policies = {}, {}, {}, {}
        attributes = parity_attributes()
        for key in pop.snapshots:
            reference = det[key]["budgeted"]
            provider = (provider_factory or (lambda c, r, a: PV.FakeProvider(c, PV.reference_handlers(r, a))))(config_for(key), reference.reader, reference.analyzer)
            client = PV.CachedClient(provider, self.cache, self.ledger)
            self.providers[key] = provider
            self.readers[key], self.analysers[key] = RO.LLMReader(client, attributes), RO.LLMAnalyzer(client, attributes)
            self.policies[key] = SY.build_policies(reference.index, self.readers[key], self.analysers[key])


@functools.lru_cache(maxsize=1)
def full_run():
    """Runs every case under every policy with the LLM stack; returns (rig, [(case, policy name, llm output, ledger entries of that run)])."""
    rig = Rig()
    rows = []
    for case in K.population().cases:
        for name in R.POLICY_NAMES:
            output = rig.policies[case.snapshot_key][name].run(case.query)
            rows.append((case, name, output, rig.ledger.drain()))
    return rig, rows


# --------------------------------------------------------------------------- parity with the deterministic baseline


@pytest.mark.vp("T-I1")
def test_T_I1_the_fake_backed_reader_and_analyser_return_exactly_what_the_deterministic_ones_return():
    pop, det = K.population(), deterministic()
    rig = Rig()
    checked = 0
    for key, snap in pop.snapshots.items():
        reference = det[key]["budgeted"]
        for chunk in snap.chunks:
            assert rig.readers[key].candidates(chunk["chunk_id"], 3, chunk["text"]) == reference.reader.candidates(chunk["chunk_id"], 3, chunk["text"])
            checked += 1
    for case in pop.cases:
        assert rig.analysers[case.snapshot_key].analyse(case.query) == det[case.snapshot_key]["budgeted"].analyzer.analyse(case.query)
        checked += 1
    assert checked == sum(len(s.chunks) for s in pop.snapshots.values()) + len(pop.cases) == 246
    assert all(e.outcome == "ok" for e in rig.ledger.entries())  # nothing was malformed, rejected or ungrounded


@pytest.mark.vp("T-I1")
def test_T_I1_every_policy_output_with_the_fake_llm_equals_the_deterministic_output_on_every_case():
    det = deterministic()
    _, rows = full_run()
    assert len(rows) == len(K.population().cases) * len(R.POLICY_NAMES) == 600
    differing = [(c.instance_key, name) for c, name, output, _ in rows if output != det[c.snapshot_key][name].run(c.query)]
    assert differing == []  # SystemOutput equality: analysis, calls and scores, decisions, claims, citations, values, confidence, cost proxies
    assert {output.response_type for _, _, output, _ in rows} == {"answer", "abstain"}
    assert {name for _, name, _, _ in rows} == set(R.POLICY_NAMES)


# --------------------------------------------------------------------------- one reader, one analyser, one configuration


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_all_five_policies_hold_the_very_same_reader_analyser_and_index_objects():
    rig = Rig()
    for key, policies in rig.policies.items():
        assert sorted(policies) == sorted(R.POLICY_NAMES)
        reader, analyser = rig.readers[key], rig.analysers[key]
        index = policies["budgeted"].index
        for name, policy in policies.items():
            assert policy.reader is reader and policy.analyzer is analyser and policy.index is index, name
        assert len({id(p.reader) for p in policies.values()}) == len({id(p.analyzer) for p in policies.values()}) == 1
        assert reader.client is analyser.client and reader.client.cache is rig.cache and reader.client.ledger is rig.ledger  # one client, one cache, one ledger
    assert len({id(c.client) for c in rig.readers.values()} | {id(c.client) for c in rig.analysers.values()}) == len(rig.policies)  # one client per snapshot
    assert len({id(r.client.cache) for r in rig.readers.values()}) == 1  # and the cache is shared by all of them


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_shared_policy_builder_uses_the_same_policies_and_parameters_as_the_experiment_runner():
    det = deterministic()["clean"]
    rig = Rig()
    built = rig.policies["clean"]
    assert list(built) == list(det) == list(R.POLICY_NAMES)
    for name in R.POLICY_NAMES:
        assert type(built[name]) is type(det[name]) and built[name].name == det[name].name
        for attribute in ("k", "schedule"):
            assert getattr(built[name], attribute, None) == getattr(det[name], attribute, None), (name, attribute)
        assert built[name].index.index_hash == det[name].index.index_hash
    assert set(SY.POLICY_PARAMETERS) == set(R.POLICY_NAMES)
    for name, parameters in SY.POLICY_PARAMETERS.items():
        for attribute, expected in parameters.items():
            assert getattr(built[name], attribute) == expected


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_every_request_of_the_whole_run_uses_one_model_one_configuration_and_exactly_two_prompts():
    rig, rows = full_run()
    requests = [r for provider in rig.providers.values() for r in provider.requests]
    assert {(p.config.provider, p.config.model_id) for p in rig.providers.values()} == {("fake", "fake-reference-v1")}  # one model for every policy
    assert {p.config for p in rig.providers.values()} == {config_for(k) for k in K.population().snapshots}  # per corpus only because of the fake (see config_for)
    assert {r.prompt_sha256 for r in requests} == {PR.ANALYSE_V1.sha256, PR.READ_V1.sha256}
    assert {(r.max_tokens, r.temperature_milli) for r in requests} == {(PR.ANALYSE_V1.max_tokens, 0), (PR.READ_V1.max_tokens, 0)}
    ledger_entries = [e for _, _, _, entries in rows for e in entries]
    assert {e.model_id for e in ledger_entries} == {"fake-reference-v1"} and {e.prompt_name for e in ledger_entries} == {"analyse.v1", "read.v1"}


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_every_policy_sees_the_identical_analysis_and_reading_of_the_same_inputs():
    _, rows = full_run()
    by_case = {}
    for case, name, output, _ in rows:
        by_case.setdefault(case.instance_key, {})[name] = output
    for outputs in by_case.values():
        assert len({(o.query, o.analysis) for o in outputs.values()}) == 1  # the same question, read the same way, by every policy
    cost_of = {}
    for case, name, output, entries in rows:
        analyse = [e for e in entries if e.role == "analyse"]
        assert len(analyse) == 1
        cost_of.setdefault(case.instance_key, set()).add((analyse[0].input_sha256, analyse[0].input_tokens, analyse[0].output_tokens, analyse[0].cost_inference_micro_usd))
    assert all(len(v) == 1 for v in cost_of.values())  # and is charged the same for it


# --------------------------------------------------------------------------- the ledger of a run


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_run_reads_exactly_the_chunks_it_retrieves_and_nothing_else_no_index_time_scan():
    _, rows = full_run()
    for case, name, output, entries in rows:
        reads = [e for e in entries if e.role == "read"]
        assert len(entries) == 1 + len(reads)
        assert len(reads) == sum(len(call.hits) for call in output.calls), (case.instance_key, name)  # one read per returned chunk, per call
        assert entries[0].role == "analyse"


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_reuse_is_charged_at_full_rate_but_only_distinct_inputs_are_billed():
    rig, rows = full_run()
    every = [e for _, _, _, entries in rows for e in entries]
    billed = [e for e in every if not e.cache_hit]
    assert len(billed) == sum(p.calls for p in rig.providers.values()) == len(rig.cache)  # one billed call per distinct (configuration, prompt, input)
    assert len(every) > 10 * len(billed)  # five policies, three snapshots and repeated rounds reuse almost everything
    totals = LE.Ledger.totals(tuple(every))
    assert totals["cost_billed_micro_usd"] == sum(e.cost_inference_micro_usd for e in billed) < totals["cost_inference_micro_usd"]
    same_input = {}
    for case, _, _, entries in rows:
        for e in entries:
            same_input.setdefault((case.snapshot_key, e.prompt_sha256, e.input_sha256), set()).add((e.input_tokens, e.output_tokens, e.cost_inference_micro_usd))
    assert all(len(v) == 1 for v in same_input.values())  # a reused answer is charged exactly what its first use cost


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_policies_that_read_more_chunks_pay_more_reading_cost_at_full_rate():
    _, rows = full_run()
    cost = {}
    for case, name, output, entries in rows:
        if case.condition == "missing@s11":
            cost.setdefault(name, []).append(sum(e.cost_inference_micro_usd for e in entries if e.role == "read"))
    mean = {name: sum(values) for name, values in cost.items()}
    assert mean["hybrid-k7-suff"] > mean["hybrid-k3-suff"] > 0 and mean["budgeted"] > mean["hybrid-k7-suff"]  # budgeted re-reads on a missing-evidence instance


# --------------------------------------------------------------------------- prompts carry public inputs only


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_prompts_contain_only_the_question_or_the_chunk_text_and_the_public_attribute_list():
    rig, _ = full_run()
    pop = K.population()
    questions = {c.query for c in pop.cases}
    chunk_texts = {c["text"] for snap in pop.snapshots.values() for c in snap.chunks}
    listing = PR.format_attributes(parity_attributes())
    seen_roles = set()
    for provider in rig.providers.values():
        for request in provider.requests:
            fields = dict(request.fields)
            seen_roles.add(request.role)
            assert fields["attributes"] == listing
            if request.role == "analyse":
                assert sorted(fields) == ["attributes", "question"] and fields["question"] in questions
                assert request.user == PR.ANALYSE_V1.render(fields).user
            else:
                assert sorted(fields) == ["attributes", "chunk"] and fields["chunk"] in chunk_texts
                assert request.user == PR.READ_V1.render(fields).user
            assert not INTERNAL_ID.search(request.system + "\n" + request.user), request.user[:200]
    assert seen_roles == {"analyse", "read"}


# --------------------------------------------------------------------------- replay


@pytest.mark.vp("T-I1")
def test_T_I1_a_saved_cache_replays_the_whole_run_with_zero_provider_calls_and_identical_outputs():
    rig, rows = full_run()
    saved = rig.cache.to_jsonl_bytes()
    pop, det = K.population(), deterministic()
    replay_cache = CA.ResponseCache.from_jsonl_bytes(saved)
    served = []

    def factory(config, reader, analyser):
        provider = PV.ReplayProvider(config, replay_cache)
        served.append(provider)
        return provider

    replay = Rig(provider_factory=factory)
    for case, name, output, entries in rows[::7]:  # a spread of cases and policies, to keep the suite fast
        again = replay.policies[case.snapshot_key][name].run(case.query)
        assert again == output == det[case.snapshot_key][name].run(case.query)
    ledger = replay.ledger.entries()
    assert ledger and {e.source for e in ledger} <= {"replay", "cache"} and all(e.cache_hit and e.cost_billed_micro_usd == 0 for e in ledger)
    assert sum(p.served for p in served) > 0 and replay.cache.to_jsonl_bytes() != b""
    # a question the saved run never asked cannot be answered: the replay fails clearly instead of reaching for a model
    unseen = pop.cases[0].query + " Please answer briefly."
    with pytest.raises(T.CacheMiss) as info:
        replay.policies["clean"]["budgeted"].run(unseen)
    assert "cache-only" in info.value.message and "analyse" in info.value.message
