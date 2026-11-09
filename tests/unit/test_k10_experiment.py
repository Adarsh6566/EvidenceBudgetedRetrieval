"""K10 tests, experiment layer: the population, the runs, the metrics and the written results.

  T-I12      Defect isolation as seen by the experiment: missing-evidence instances come from the K9 variant, the removed evidence
             cannot be retrieved, and clean and missing results are reported separately, never pooled.
  T-I13      Provenance: every chunk and evidence ID in a result exists in that instance's snapshot, and the gold evidence IDs
             exist in the snapshot the gold was computed for.
  T-I1       Reproducibility: two runs give byte-identical deterministic artifacts; latency is outside them.
  K10-SCOPE  Everything else about the experiment, including that the retrieve-more path and the abstain-after-search path are
             exercised by real generated instances (see test_k10_systems.py for why this scope id exists).

Only the supported benchmark subset is evaluated: clean instances and ``missing`` / ``fatal`` instances. Blocked defect modes are
asserted absent. These are deterministic-extraction results, never LLM results; the artifacts say so.
"""

import json

import pytest

import k10_support as K
from ebr.common import canonical
from ebr.experiment import evaluate as EV
from ebr.experiment import runner as R
from ebr.gold import compute as G
from ebr.systems import policies as POL
from ebr.systems.index import Hit


def population():
    return K.population()


def result():
    return K.result()


# --------------------------------------------------------------------------- population


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_population_is_the_supported_subset_clean_for_every_question_and_missing_for_the_assigned_ones():
    pop = population()
    assert sorted({c.condition for c in pop.cases}) == ["clean", "missing@s11", "missing@s23"]  # no outdated, irrelevant or conflicting instance
    assigned = [r.base_qid for r in pop.assignment.rows]
    assert len(assigned) == 20 and {r.mode for r in pop.assignment.rows} == {"fatal"}
    clean = [c for c in pop.cases if c.condition == "clean"]
    assert sorted(c.base_qid for c in clean) == sorted(q.base_qid for q in pop.questions) and len(clean) == 80
    for seed in (11, 23):
        missing = [c for c in pop.cases if c.condition == f"missing@s{seed}"]
        assert sorted(c.base_qid for c in missing) == sorted(assigned)
        assert all(c.instance_key == f"{c.base_qid}@C_missing@s{seed}" and c.snapshot_key == f"C_missing@s{seed}" for c in missing)
    assert {c.qtype for c in pop.cases} == {"T1", "T4", "T7"} and len({c.instance_id for c in pop.cases}) == len(pop.cases) == 120
    assert len({c.query for c in clean}) == 80 and all(c.query for c in pop.cases)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_corpus_gives_retrieval_real_competition():
    pop = population()
    corpus = pop.clean
    assert len(corpus.documents) == 25 and len(corpus.chunks) == 54 and len(corpus.eus) == 53
    services = [e.name for e in pop.world.entities if e.etype == "service"]
    assert len(services) == 12 and not any(a in b for a in services for b in services if a != b)  # no name contains another
    near = [(a, b) for a in services for b in services if a < b and set(a.split("-")) & set(b.split("-")) - {"svc"}]
    assert len(near) >= 4  # services that share a name token ("label-svc" / "label-archive-svc", ...)
    gold_types = [c.gold.gold_response_type for c in pop.cases if c.condition == "clean"]
    assert gold_types.count("answer") == 26 and gold_types.count("abstain") == 54  # answerable, unanswerable-by-corpus and T7
    assert {c.qtype for c in pop.cases if c.gold.gold_response_type == "abstain" and c.condition == "clean"} == {"T1", "T4", "T7"}
    config = pop.config
    assert config["chunk_limit_tokens"] == 16 and "NOT an LLM" in config["system_type"] and "Spec 3.6 says 200" in config["chunk_limit_note"]


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_splits_come_from_k8_for_assigned_questions_and_the_rest_are_unassigned():
    pop = population()
    side = dict(pop.split.rows)
    assert sum(v == "dev" for v in side.values()) == 12 and sum(v == "heldout" for v in side.values()) == 8
    for c in pop.cases:
        assert c.split == side.get(c.base_qid, "unassigned") and c.paired_target == (c.base_qid in side)
    assert len(pop.config["clean_only_questions"]) == 60 and set(pop.config["clean_only_questions"]).isdisjoint(side)
    assert len(pop.config["screened_out_page_interaction"]) == 4 and set(pop.config["screened_out_page_interaction"]).isdisjoint(side)


@pytest.mark.vp("T-I12")
def test_T_I12_missing_instances_have_abstain_gold_and_their_removed_evidence_is_never_retrievable():
    pop, res = population(), result()
    removed = {seed: {eu for t in v.targets for eu in t.removed_eu_ids} for seed, v in pop.variants.items()}
    missing_rows = [r for r in res["eval"] if r["condition"].startswith("missing")]
    assert len(missing_rows) == 2 * 20 * 5
    for row in missing_rows:
        seed = int(row["condition"].split("@s")[1])
        assert row["gold_type"] == "abstain" and row["gold_slots"] == 0 and not set(row["retrieved_eu_ids"]) & removed[seed]
        assert row["snapshot_key"] == f"C_missing@s{seed}"
    clean_targets = [r for r in res["eval"] if r["condition"] == "clean" and r["paired_target"]]
    assert len(clean_targets) == 20 * 5 and all(r["gold_type"] == "answer" for r in clean_targets)


@pytest.mark.vp("T-I12")
def test_T_I12_clean_and_missing_results_are_reported_separately_and_never_pooled():
    summary = result()["summary"]
    for policy in R.POLICY_NAMES:
        assert sorted(summary[policy]) == sorted(EV.GROUPS)
        assert summary[policy]["clean_all"]["n"] == 80 and summary[policy]["clean_targets"]["n"] == 20
        assert summary[policy]["missing@s11"]["n"] == summary[policy]["missing@s23"]["n"] == 20
        assert summary[policy]["clean_targets"]["gold_abstain"] == 0 and summary[policy]["missing@s11"]["gold_answer"] == 0


# --------------------------------------------------------------------------- runs and provenance


@pytest.mark.vp("T-I13")
def test_T_I13_every_chunk_and_evidence_id_in_a_result_exists_in_the_instances_snapshot():
    pop, res = population(), result()
    by_id = {c.instance_id: c for c in pop.cases}
    chunk_ids = {key: {c["chunk_id"] for c in snap.chunks} for key, snap in pop.snapshots.items()}
    eu_ids = {key: {u.eu_id for u in snap.eus} for key, snap in pop.snapshots.items()}
    assert len(res["eval"]) == len(res["events"]) == len(res["responses"]) == 120 * 5
    for row, event, response in zip(res["eval"], res["events"], res["responses"]):
        assert row["run_id"] == event["run_id"] == response["run_id"] and row["policy"] == event["policy"]
        case = by_id[row["instance_id"]]
        key = case.snapshot_key
        shown = {r["chunk_id"] for call in event["retrieval"] for r in call["results"]}
        assert shown == set(row["retrieved_chunk_ids"]) <= chunk_ids[key] and set(row["cited_chunk_ids"]) <= shown
        assert set(row["retrieved_eu_ids"]) <= eu_ids[key] and set(row["cited_eu_ids"]) <= set(row["retrieved_eu_ids"])
        assert [c["citations"] for c in response["claims"]] == ([row["cited_chunk_ids"]] if response["claims"] else [])
        assert event["query"] == case.query == row["query"]
        for call in event["retrieval"]:
            assert [r["rank"] for r in call["results"]] == list(range(1, len(call["results"]) + 1))
        assert event["decisions"][-1]["action"] in ("answer", "abstain") and response["n_ret"] == len(event["retrieval"]) == row["n_ret"]
        assert (response["response_type"] == "answer") == (event["decisions"][-1]["action"] == "answer")
    for case in pop.cases:  # the gold evidence is evidence of the snapshot the gold was computed for
        for alternative in case.gold.required_evidence:
            for slot in alternative:
                assert set(slot) <= eu_ids[case.snapshot_key]


@pytest.mark.vp("T-I13")
def test_T_I13_a_cited_chunk_really_contains_the_evidence_unit_it_is_credited_with():
    pop, res = population(), result()
    sidecar = {key: {u.eu_id: u for u in snap.eus} for key, snap in pop.snapshots.items()}
    by_id = {c.instance_id: c for c in pop.cases}
    checked = 0
    for row in res["eval"]:
        key = by_id[row["instance_id"]].snapshot_key
        chunk_text = {c["chunk_id"]: c["text"] for c in pop.snapshots[key].chunks}
        documents = {d.doc_id: d for d in pop.snapshots[key].documents}
        for eu in row["cited_eu_ids"]:
            unit = sidecar[key][eu]
            sentence = documents[unit.doc_id].text[unit.char_start : unit.char_end]
            assert any(sentence in chunk_text[c] for c in row["cited_chunk_ids"])
            checked += 1
    assert checked > 200


# --------------------------------------------------------------------------- the retrieval behaviour on real instances


def rows(policy=None, **match):
    return [r for r in result()["eval"] if (policy is None or r["policy"] == policy) and all(r[k] == v for k, v in match.items())]


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_retrieve_more_path_resolves_real_instances_where_top1_is_insufficient():
    events = {e["run_id"]: e for e in result()["events"]}
    resolved = [r for r in rows("budgeted") if r["resolved_by_more_retrieval"]]
    assert len(resolved) == 11 and all(r["condition"] == "clean" and r["gold_type"] == "answer" and r["success"] for r in resolved)
    assert {r["n_ret"] for r in resolved} == {2, 3}
    for r in resolved:
        event = events[r["run_id"]]
        assert [d["action"] for d in event["decisions"]][:-1] == ["retrieve_more"] * (r["n_ret"] - 1) and event["decisions"][-1]["action"] == "answer"
        assert not r["top1_hit_gold_evidence"]  # the first call's top chunk did not carry the evidence
        first_top = event["retrieval"][0]["results"][0]["chunk_id"]
        assert first_top not in r["cited_chunk_ids"] and r["cited_chunk_ids"][0] in {x["chunk_id"] for call in event["retrieval"][1:] for x in call["results"]}
    sufficient_first = [r for r in rows("budgeted", gold_type="answer") if r["n_ret"] == 1]
    assert len(sufficient_first) == 15 and all(r["top1_hit_gold_evidence"] and r["success"] for r in sufficient_first)
    assert len(rows("budgeted", gold_type="answer")) == 26 and all(r["success"] for r in rows("budgeted", gold_type="answer"))


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_abstention_after_exhausting_the_budget_is_exercised_for_clean_and_missing_instances():
    events = {e["run_id"]: e for e in result()["events"]}
    exhausted = [r for r in rows("budgeted") if r["abstained_after_more_retrieval"]]
    assert len(exhausted) == 63 and all(r["gold_type"] == "abstain" and r["success"] for r in exhausted)
    assert {r["condition"] for r in exhausted} == {"clean", "missing@s11", "missing@s23"}
    for r in exhausted:
        decisions = events[r["run_id"]]["decisions"]
        assert [d["action"] for d in decisions][-1] == "abstain" and r["n_ret"] in (2, 3)
    early = [r for r in rows("budgeted", gold_type="abstain") if r["n_ret"] == 1]
    assert len(early) == 31 and all("not recognised" in events[r["run_id"]]["decisions"][0]["reason"] for r in early)
    assert all(not r["answered"] for r in rows("budgeted", gold_type="abstain"))


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_single_shot_policies_pay_one_call_and_answer_wrongly_where_evidence_is_missing_or_unreached():
    for policy in ("bm25-k3", "hybrid-k3"):
        assert all(r["n_ret"] == 1 for r in rows(policy))
        missing = rows(policy, condition="missing@s11")
        assert all(r["answered"] and r["wrong_answer"] for r in missing)  # the right statement was removed, a near-miss statement is returned
        assert not any(r["success"] for r in missing)
        t7 = rows(policy, condition="clean", qtype="T7")
        assert t7 and sum(r["answered"] for r in t7) > 0
    failed = [r for r in rows("hybrid-k3", condition="clean", paired_target=True) if r["gold_type"] == "answer" and not r["success"]]
    assert len(failed) == 1 and failed[0]["wrong_answer"] and not failed[0]["coverage_ev"]  # the top-3 missed the statement and it answered from a sibling
    assert not [r for r in rows("bm25-k3", condition="clean", paired_target=True) if not r["success"]]


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_budgeted_policy_buys_its_abstentions_with_retrieval_cost():
    summary = result()["summary"]
    cost = lambda p, g: summary[p][g]["mean_cost_proxy"]["num"] / summary[p][g]["n"]
    assert cost("budgeted", "missing@s11") > 2 * cost("hybrid-k3", "missing@s11")
    assert cost("budgeted", "clean_targets") > cost("hybrid-k3", "clean_targets") > 0
    assert summary["budgeted"]["missing@s11"]["task_success"]["value"] == "1.0000" and summary["hybrid-k3"]["missing@s11"]["task_success"]["value"] == "0.0000"
    assert summary["budgeted"]["clean_all"]["over_abstention"]["value"] == "0.0000"
    assert summary["hybrid-k3"]["clean_all"]["abstention_recall"]["num"] < 54


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_aggregates_recompute_from_the_per_run_rows():
    res = result()
    for policy in R.POLICY_NAMES:
        for group in EV.GROUPS:
            members = [r for r in res["eval"] if r["policy"] == policy and EV._members(group, r)]
            entry = res["summary"][policy][group]
            assert entry["n"] == len(members)
            assert entry["task_success"]["num"] == sum(1 for r in members if r["success"])
            assert entry["answer_coverage"]["num"] == sum(1 for r in members if r["response_type"] == "answer")
            assert entry["mean_cost_proxy"]["num"] == sum(r["cost_proxy"] for r in members) and entry["max_cost_proxy"] == max(r["cost_proxy"] for r in members)
            assert entry["mean_retrieval_calls"]["num"] == sum(r["n_ret"] for r in members)
            assert entry["gold_answer_resolved_by_more_retrieval"] == sum(1 for r in members if r["resolved_by_more_retrieval"])
            assert sum(entry["retrieval_calls_histogram"].values()) == entry["n"]
            assert sum(v["n"] for v in entry["by_split"].values()) == entry["n"] == sum(v["n"] for v in entry["by_qtype"].values())


# --------------------------------------------------------------------------- metrics on constructed cases


def synthetic_case(gold_values=(260,), required=(("eu:F1:docs:0",), ("eu:F2:docs:0",)), kind="value", gold_type="answer"):
    gold = G.GoldRecord("q1", "clean", True, gold_type == "answer", gold_type, (("kind", kind),), tuple(gold_values) if gold_type == "answer" else (),
                        (tuple(required),) if gold_type == "answer" else (), ())
    chunk_eus = {"c_1": ("eu:F1:docs:0",), "c_2": ("eu:F2:docs:0",), "c_3": ("eu:F9:docs:0",)}
    eu_text = {"eu:F1:docs:0": "260", "eu:F2:docs:0": "Kestrel", "eu:F9:docs:0": "999"}
    return EV.Case("q1@clean", "i_0000000000000001", "q1", "T1", "clean", "dev", True, gold, "260" if gold_type == "answer" else None, "clean", chunk_eus, eu_text, "q?", "T1#0", "h")


def output(response_type, values=(), cited=(), retrieved=("c_1",), policy="p"):
    calls = (POL.RetrievalCall("q", len(retrieved), "hybrid", None, tuple(Hit(c, i + 1, 0, "0/1", "0/1") for i, c in enumerate(retrieved))),)
    claims = ((" ".join(values), tuple(cited)),) if response_type == "answer" else ()
    return POL.SystemOutput(policy, "q?", POL.Analysis(None, None, None), response_type, tuple(values), "t", claims, 0, calls, (), 1, 10, 110, 8)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_evaluation_of_one_run_follows_the_spec_formulas():
    case = synthetic_case()
    ok = EV.evaluate_run(case, output("answer", ("260",), cited=("c_1",), retrieved=("c_1", "c_2")))
    assert (ok["correct"], ok["supported"], ok["success"], ok["wrong_answer"]) == (True, True, True, False)
    assert (ok["gold_slots"], ok["slots_hit_retrieved"], ok["slots_hit_cited"], ok["coverage_ev"], ok["cited_gold_evidence"]) == (2, 2, 1, True, False)
    assert (ok["retrieved_chunks"], ok["relevant_chunks"], ok["cost_proxy"], ok["n_ret"]) == (2, 2, 110, 1)
    assert ok["top1_hit_gold_evidence"] is False and ok["resolved_by_more_retrieval"] is False
    unsupported = EV.evaluate_run(case, output("answer", ("260",), cited=("c_2",), retrieved=("c_1", "c_2")))
    assert (unsupported["correct"], unsupported["supported"], unsupported["success"]) == (True, False, False)
    wrong = EV.evaluate_run(case, output("answer", ("999",), cited=("c_3",), retrieved=("c_3",)))
    assert (wrong["correct"], wrong["supported"], wrong["success"], wrong["wrong_answer"]) == (False, True, False, True)
    assert (wrong["slots_hit_retrieved"], wrong["relevant_chunks"], wrong["coverage_ev"]) == (0, 0, False)
    abstain = EV.evaluate_run(case, output("abstain"))
    assert (abstain["answered"], abstain["correct"], abstain["success"], abstain["supported"], abstain["wrong_answer"]) == (False, False, False, None, False)
    case_abstain = synthetic_case(gold_type="abstain")
    right = EV.evaluate_run(case_abstain, output("abstain"))
    over = EV.evaluate_run(case_abstain, output("answer", ("260",), cited=("c_1",)))
    assert (right["correct"], right["success"], right["gold_slots"]) == (True, True, 0)
    assert (over["correct"], over["success"], over["wrong_answer"], over["coverage_ev"]) == (False, False, True, False)
    assert EV.evaluate_run(case, output("answer", (" 260 ",), cited=("c_1",)))["correct"]


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_partial_evidence_is_not_complete_coverage_and_abstention_precision_counts_abstentions():
    case = synthetic_case()
    partial = EV.evaluate_run(case, output("answer", ("260",), cited=("c_1",), retrieved=("c_1",)))
    assert (partial["slots_hit_retrieved"], partial["coverage_ev"]) == (1, False)  # one of two required slots found
    full = EV.evaluate_run(case, output("answer", ("260",), cited=("c_1", "c_2"), retrieved=("c_1", "c_2")))
    assert (full["coverage_ev"], full["cited_gold_evidence"]) == (True, True)
    abstain_case = synthetic_case(gold_type="abstain")
    rows = [
        {**EV.evaluate_run(abstain_case, output("abstain")), "policy": "p", "condition": "clean"},                       # right abstention
        {**EV.evaluate_run(case, output("abstain")), "policy": "p", "condition": "clean"},                               # wrong abstention
        {**EV.evaluate_run(abstain_case, output("answer", ("260",), cited=("c_1",))), "policy": "p", "condition": "clean"},  # answered, gold abstain
        {**EV.evaluate_run(case, output("answer", ("260",), cited=("c_1",), retrieved=("c_1", "c_2"))), "policy": "p", "condition": "clean"},
    ]
    summary = EV.summarise(rows, ["p"])["p"]["clean_all"]
    assert summary["abstention_precision"] == EV.ratio(1, 2)  # 1 of the 2 abstentions was right
    assert summary["abstention_recall"] == EV.ratio(1, 2) and summary["over_abstention"] == EV.ratio(1, 2)
    assert summary["answered_when_gold_abstain"] == EV.ratio(1, 2) and summary["wrong_answer_rate"] == EV.ratio(1, 4)
    assert summary["task_success"] == EV.ratio(2, 4) and summary["selective_accuracy"] == EV.ratio(1, 2)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_rates_are_exact_truncated_decimals_and_empty_denominators_are_undefined():
    assert EV.ratio(1, 3) == {"num": 1, "den": 3, "value": "0.3333"}
    assert EV.ratio(2, 3)["value"] == "0.6666" and EV.ratio(5, 5)["value"] == "1.0000" and EV.ratio(0, 7)["value"] == "0.0000"
    assert EV.ratio(7, 4)["value"] == "1.7500" and EV.ratio(3, 0) is None


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_unknown_policies_are_refused():
    with pytest.raises(ValueError):
        R.run_experiment(population(), K.lexicon(), ("magic",))
    narrow = R.run_experiment(population(), K.lexicon(), ("budgeted",))
    assert sorted(narrow["summary"]) == ["budgeted"] and len(narrow["eval"]) == 120


# --------------------------------------------------------------------------- reproducibility and files


class FakeClock:
    def __init__(self):
        self.t = 0

    def __call__(self):
        self.t += 1000
        return self.t


@pytest.mark.vp("T-I1")
def test_T_I1_two_runs_write_byte_identical_deterministic_artifacts_and_latency_stays_outside_them(tmp_path):
    pop = population()
    a, b = tmp_path / "a", tmp_path / "b"
    hashes_a = R.write_results(pop, R.run_experiment(pop, K.lexicon(), clock=FakeClock()), str(a))
    rebuilt = R.build_population(K.world(), K.pool(), K.wording())  # a fresh build, not the cached objects
    hashes_b = R.write_results(rebuilt, R.run_experiment(rebuilt, K.lexicon()), str(b))
    assert hashes_a == hashes_b
    for name in hashes_a:
        assert (a / name).read_bytes() == (b / name).read_bytes()
    assert (a / "timing.json").exists() and not (b / "timing.json").exists()
    timing = json.loads((a / "timing.json").read_text(encoding="utf-8"))
    assert len(timing["runs"]) == 600 and set(timing["per_policy"]) == set(R.POLICY_NAMES)
    assert all(t["latency_ns"] == 1000 for t in timing["runs"]) and timing["per_policy"]["budgeted"]["p95_ns"] == 1000
    manifest = json.loads((a / "manifest.json").read_text(encoding="utf-8"))
    assert sorted(manifest["artifacts"]) == ["config.json", "eval.jsonl", "events.jsonl", "instances.jsonl", "responses.jsonl", "summary.json"]
    for name, digest in manifest["artifacts"].items():
        assert canonical.sha256_hex((a / name).read_bytes()) == digest
    assert manifest["runs"] == 600 and manifest["instances"] == 120 and "timing.json" not in manifest["artifacts"]


@pytest.mark.vp("T-I1")
def test_T_I1_golden_hashes_pin_the_whole_experiment(tmp_path):
    hashes = R.write_results(population(), result(), str(tmp_path))
    assert hashes["eval.jsonl"] == "79d5710ec50dae25dfc9e6b291cc0085c84947f7c6f5cbb91e76df2e2630d2a5" and hashes["events.jsonl"] == "72985aa5a9b7e1d6e16121bbbaf6777ca59b01306a483a05307ae3072fcee1fd" and hashes["instances.jsonl"] == "0dd3f671822c20845c36d230b87a563ca2d01ec66c331afc37313e88582ede0d"


@pytest.mark.vp("T-I1")
def test_T_I1_results_are_machine_readable_traceable_and_say_what_they_are(tmp_path):
    R.write_results(population(), result(), str(tmp_path))
    rows_ = canonical.canonical_jsonl_loads((tmp_path / "eval.jsonl").read_bytes())
    required = {"run_id", "policy", "condition", "split", "query", "gold_type", "response_type", "correct", "success", "supported", "wrong_answer",
                "retrieved_chunk_ids", "cited_chunk_ids", "retrieved_eu_ids", "cited_eu_ids", "n_ret", "tokens_read", "cost_proxy", "top1_hit_gold_evidence"}
    assert all(required <= set(r) for r in rows_) and len(rows_) == 600
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert "NOT an LLM" in summary["system_type"] and summary["policies"]["budgeted"]["clean_all"]["task_success"]["value"] == "1.0000"
    for name in ("config.json", "manifest.json"):
        assert "NOT an LLM" in (tmp_path / name).read_text(encoding="utf-8")
    instances = canonical.canonical_jsonl_loads((tmp_path / "instances.jsonl").read_bytes())
    assert all(i["instance_id"].startswith("i_") and i["query"].endswith("?") for i in instances)
    responses = canonical.canonical_jsonl_loads((tmp_path / "responses.jsonl").read_bytes())
    assert all({"response_type", "final_values", "claims", "answer_confidence_permille"} <= set(r) for r in responses)
    events = canonical.canonical_jsonl_loads((tmp_path / "events.jsonl").read_bytes())
    assert all({"query", "analysis", "retrieval", "decisions"} <= set(e) for e in events)
