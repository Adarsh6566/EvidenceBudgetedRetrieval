"""K10 tests, robustness milestone: the statistics, multi-world campaigns, the 200-token and stress chunk configurations, the fair
baselines on real instances, and the new metrics.

  T-I1       campaigns are reproducible: byte-identical files for the same worlds and configuration, whatever else ran before.
  T-I12      clean and missing-evidence results stay separate in every aggregate; configurations are evaluated independently.
  K10-SCOPE  Everything else (statistics against independent formulas, per-world and pooled results, the fair baseline, the new
             metrics). See test_k10_systems.py for why this scope id exists.

These are deterministic-extraction results, not LLM results. The campaigns here use two world seeds to keep the suite fast; the
reported campaign uses five (demo/run_robustness.py).
"""

import functools
import json
import math

import pytest

import k10_support as K
from ebr.common import canonical
from ebr.experiment import campaign as C
from ebr.experiment import evaluate as EV
from ebr.experiment import runner as R
from ebr.experiment import stats as S
from ebr.gold import compute as G
from ebr.questions import render as RN
from ebr.render import plan as PL
from ebr.systems import policies as POL
from ebr.systems.index import Hit

WORLDS = (1001, 1002)


@functools.lru_cache(maxsize=None)
def campaign(config_name, wording_name="standard", worlds=WORLDS):
    file_name = {"standard": "toy_question_templates.json", "heldout": "heldout_question_templates.json"}[wording_name]
    return C.run_configuration(K.load("medium_config.json"), PL.parse_pool(K.load("toy_pool.json")), RN.parse_templates(K.load(file_name)), K.lexicon(),
                               max_tokens=C.CONFIGS[config_name], world_seeds=worlds)


def aggregate(config_name, wording_name="standard"):
    return C.aggregate(campaign(config_name, wording_name))


# --------------------------------------------------------------------------- statistics


def reference_wilson(k, n):
    z = 1.96
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_wilson_matches_an_independent_float_formula_and_is_rounded_outwards():
    for k, n in [(0, 10), (10, 10), (5, 10), (50, 100), (1, 3), (0, 1), (1, 1), (97, 400), (400, 400), (0, 400), (13, 26), (7, 120)]:
        result = S.wilson(k, n)
        low, high = reference_wilson(k, n)
        assert float(result["low"]) <= low + 1e-9 and low - float(result["low"]) < 1.1e-4, (k, n, result, low)
        assert float(result["high"]) >= high - 1e-9 and float(result["high"]) - high < 1.1e-4, (k, n, result, high)
        assert result["p"] == f"{k * 10000 // n // 10000}.{k * 10000 // n % 10000:04d}" and (result["k"], result["n"]) == (k, n)
        assert 0 <= float(result["low"]) <= float(result["p"]) <= float(result["high"]) <= 1
    assert S.wilson(0, 10)["low"] == "0.0000" and S.wilson(10, 10)["high"] == "1.0000"
    assert S.wilson(5, 10) == {"k": 5, "n": 10, "p": "0.5000", "low": "0.2365", "high": "0.7635"}
    assert S.wilson(0, 0) is None


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_wilson_rejects_invalid_counts():
    for k, n in [(-1, 5), (6, 5), (1.0, 5), (1, 5.0), (True, 5), (1, True), (1, -1), ("1", 5), (None, 5)]:
        with pytest.raises(ValueError):
            S.wilson(k, n)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_sign_test_is_exact():
    assert S.sign_test(0, 0) == {"first_only": 0, "second_only": 0, "p_two_sided": "1.0000"}
    assert S.sign_test(5, 0)["p_two_sided"] == "0.0625" and S.sign_test(0, 5)["p_two_sided"] == "0.0625"
    assert S.sign_test(3, 3)["p_two_sided"] == "1.0000" and S.sign_test(2, 1)["p_two_sided"] == "1.0000"
    assert S.sign_test(10, 2)["p_two_sided"] == "0.0386"  # 2 * (1 + 12 + 66) / 4096 = 0.03857, rounded up
    assert S.sign_test(6, 0)["p_two_sided"] == "0.0313" and S.sign_test(8, 0)["p_two_sided"] == "0.0079"
    for b, c in [(1, 9), (4, 4), (0, 20)]:
        n = b + c
        exact = min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2**n)
        assert 0 <= float(S.sign_test(b, c)["p_two_sided"]) - exact < 1.1e-4
    for b, c in [(-1, 0), (0, -1), (1.5, 0), (True, 0), ("1", 0)]:
        with pytest.raises(ValueError):
            S.sign_test(b, c)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_decimal_rounds_down_or_up_without_floats():
    from fractions import Fraction
    assert S.decimal(Fraction(1, 3)) == "0.3333" and S.decimal(Fraction(1, 3), up=True) == "0.3334" and S.decimal(Fraction(1, 2)) == "0.5000"
    assert S.decimal(Fraction(1, 2), up=True) == "0.5000" and S.decimal(Fraction(7, 4)) == "1.7500" and S.decimal(Fraction(0)) == "0.0000"
    assert S.decimal(Fraction(2, 3), 2) == "0.66" and S.decimal(Fraction(2, 3), 2, up=True) == "0.67"


# --------------------------------------------------------------------------- multiple worlds


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_each_world_is_a_different_deterministic_world_with_its_own_results():
    worlds = campaign("spec200")
    assert sorted(worlds) == [1001, 1002]
    (pop_a, res_a), (pop_b, res_b) = worlds[1001], worlds[1002]
    assert pop_a.world.id_salt != pop_b.world.id_salt and len(pop_a.world.facts) != len(pop_b.world.facts)
    assert {c.instance_id for c in pop_a.cases}.isdisjoint({c.instance_id for c in pop_b.cases})
    assert [r["run_id"] for r in res_a["eval"]] != [r["run_id"] for r in res_b["eval"]]
    assert pop_a.config["seeds"]["world"] == 1001 and pop_b.config["seeds"]["world"] == 1002
    # a world's results do not depend on which other worlds are in the campaign
    alone = campaign("spec200", "standard", (1002,))[1002][1]
    assert alone["eval"] == res_b["eval"] and alone["events"] == res_b["events"]


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_pooled_results_are_recomputed_from_the_rows_of_every_world_and_per_world_results_add_up():
    worlds = campaign("spec200")
    agg = C.aggregate(worlds)
    assert agg["worlds"] == [1001, 1002] and agg["runs"] == sum(len(res["eval"]) for _, res in worlds.values()) == 2 * 600
    assert sorted(agg["per_world"]) == ["1001", "1002"]
    for policy in R.POLICY_NAMES:
        for group in EV.GROUPS:
            pooled = agg["pooled"][policy][group]
            parts = [agg["per_world"][w][policy][group] for w in ("1001", "1002")]
            assert pooled["n"] == sum(p["n"] for p in parts)
            for key in ("task_success", "answer_coverage", "wrong_answer_rate"):
                assert pooled[key]["num"] == sum(p[key]["num"] for p in parts) and pooled[key]["den"] == sum(p[key]["den"] for p in parts)
            rows = [r for _, res in worlds.values() for r in res["eval"] if r["policy"] == policy and EV._members(group, r)]
            assert pooled["n"] == len(rows) and pooled["task_success"]["num"] == sum(r["success"] for r in rows)
    assert agg["pooled"]["budgeted"]["clean_all"]["n"] == 160 and agg["pooled"]["budgeted"]["missing@s11"]["n"] == sum(
        len(pop.assignment.rows) for pop, _ in worlds.values())


@pytest.mark.vp("T-I12")
def test_T_I12_clean_and_missing_groups_are_never_pooled_in_any_aggregate():
    agg = aggregate("spec200")
    for policy in R.POLICY_NAMES:
        assert sorted(agg["pooled"][policy]) == sorted(EV.GROUPS)
        total = sum(agg["pooled"][policy][g]["n"] for g in ("clean_all", "missing@s11", "missing@s23"))
        assert total == agg["runs"] // len(R.POLICY_NAMES)
        for world in agg["per_world"].values():
            assert world[policy]["clean_targets"]["gold_abstain"] == 0 and world[policy]["missing@s11"]["gold_answer"] == 0
    assert set(agg["paired_success"]) == {f"budgeted_vs_{p}" for p in R.POLICY_NAMES if p != "budgeted"}
    for comparison in agg["paired_success"].values():
        assert sorted(comparison) == sorted(C.PAIRED_GROUPS)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_intervals_are_attached_to_instance_level_proportions_only():
    entry = aggregate("spec200")["pooled"]["budgeted"]["clean_all"]
    for key in C.PROPORTIONS:
        cell = entry[key]
        if cell is not None:
            assert cell["ci95"] == S.wilson(cell["num"], cell["den"]) and float(cell["ci95"]["low"]) <= float(cell["value"]) + 1e-4
    for key in ("evidence_recall", "evidence_precision_with_gold_evidence", "mean_retrieval_calls", "mean_cost_proxy", "mean_cost_proxy_dedup"):
        assert "ci95" not in entry[key]  # slot-level, chunk-level and mean-type quantities get no interval
    assert "by_split" not in entry and "by_qtype" not in entry


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_paired_comparisons_count_discordant_instances_exactly():
    worlds = campaign("stress16")
    agg = C.aggregate(worlds)
    rows = {(w, r["instance_id"], r["policy"]): r for w, (_, res) in worlds.items() for r in res["eval"]}
    for other in ("hybrid-k3-suff", "hybrid-k3", "bm25-k3"):
        result = agg["paired_success"][f"budgeted_vs_{other}"]["clean_all"]
        keys = sorted({(w, i) for (w, i, p) in rows if p == "budgeted" and rows[(w, i, p)]["condition"] == "clean"})
        b = sum(rows[(*k, "budgeted")]["success"] and not rows[(*k, other)]["success"] for k in keys)
        c = sum(rows[(*k, other)]["success"] and not rows[(*k, "budgeted")]["success"] for k in keys)
        assert (result["first_only"], result["second_only"], result["pairs"]) == (b, c, len(keys)) == (b, c, 160)
        assert result["p_two_sided"] == S.sign_test(b, c)["p_two_sided"]


# --------------------------------------------------------------------------- chunk configurations


@pytest.mark.vp("T-I12")
def test_T_I12_the_200_token_configuration_is_the_spec_limit_and_the_16_token_one_is_a_labelled_stress_configuration():
    assert C.CONFIGS == {"spec200": 200, "stress16": 16}
    assert "Spec 3.6" in C.CONFIG_NOTES["spec200"] and "STRESS" in C.CONFIG_NOTES["stress16"] and "not the Spec limit" in C.CONFIG_NOTES["stress16"]
    for world_seed in WORLDS:
        spec, stress = campaign("spec200")[world_seed][0], campaign("stress16")[world_seed][0]
        pages = len(spec.clean.documents)
        assert len(spec.clean.chunks) == pages == len(stress.clean.documents)  # every page is one chunk at the Spec limit
        assert len(stress.clean.chunks) > pages
        assert spec.config["chunk_limit_tokens"] == 200 and stress.config["chunk_limit_tokens"] == 16
        assert spec.questions == stress.questions and [c.query for c in spec.cases] == [c.query for c in stress.cases]  # identical questions
        assert {u.eu_id for u in spec.clean.eus} == {u.eu_id for u in stress.clean.eus}  # identical evidence units
        assert {c.snapshot_key for c in spec.cases} == {c.snapshot_key for c in stress.cases} == {"clean", "C_missing@s11", "C_missing@s23"}


@pytest.mark.vp("T-I12")
def test_T_I12_a_configuration_is_evaluated_independently_of_the_other():
    both = campaign("spec200")[1001][1]["eval"]
    only = C.run_configuration(K.load("medium_config.json"), PL.parse_pool(K.load("toy_pool.json")), K.wording(), K.lexicon(),
                               max_tokens=200, world_seeds=(1001,))[1001][1]["eval"]
    assert only == both
    spec, stress = aggregate("spec200"), aggregate("stress16")
    assert spec["pooled"] != stress["pooled"] and spec["per_world"] != stress["per_world"]
    one_chunk = campaign("spec200")[1001][1]
    top1 = [r for r in one_chunk["eval"] if r["policy"] == "budgeted" and r["gold_slots"] > 0]
    assert top1 and sum(r["top1_hit_gold_evidence"] for r in top1) > len(top1) // 2  # page-level retrieval makes the first hit sufficient more often
    stress_top1 = [r for r in campaign("stress16")[1001][1]["eval"] if r["policy"] == "budgeted" and r["gold_slots"] > 0]
    assert sum(r["top1_hit_gold_evidence"] for r in stress_top1) < sum(r["top1_hit_gold_evidence"] for r in top1)


# --------------------------------------------------------------------------- the fair baseline and the comparison


def pooled(config="spec200", wording="standard"):
    return aggregate(config, wording)["pooled"]


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_fair_baselines_can_abstain_and_do_so_correctly_where_the_answer_biased_ones_do_not():
    for config in ("spec200", "stress16"):
        p = pooled(config)
        for fair in ("hybrid-k3-suff", "hybrid-k7-suff"):
            clean, missing = p[fair]["clean_all"], p[fair]["missing@s11"]
            assert clean["abstention_recall"]["num"] > 0.95 * clean["abstention_recall"]["den"]  # it abstains where the corpus cannot answer
            assert missing["task_success"]["num"] == missing["n"] and missing["answered_when_gold_abstain"]["num"] == 0
            assert clean["off_target_answer_rate"]["num"] == 0 or clean["off_target_answer_rate"]["num"] < 0.01 * clean["n"]
        for biased in ("bm25-k3", "hybrid-k3"):
            assert p[biased]["missing@s11"]["task_success"]["num"] <= 1  # at most one lucky abstention in 40 instances
            assert p[biased]["clean_all"]["abstention_recall"]["num"] < 0.7 * p[biased]["clean_all"]["abstention_recall"]["den"]  # they abstain only where nothing relates
            assert p[biased]["clean_all"]["abstention_recall"]["num"] < 0.8 * p["hybrid-k3-suff"]["clean_all"]["abstention_recall"]["num"]
            assert p[biased]["clean_all"]["off_target_answer_rate"]["num"] > 0.3 * p[biased]["clean_all"]["answer_coverage"]["num"]


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_fair_baselines_see_exactly_what_the_budgeted_policy_sees():
    worlds = campaign("stress16")
    for _, (pop, res) in worlds.items():
        events = {(e["instance_id"], e["policy"]): e for e in res["events"]}
        for case in pop.cases[:60]:
            queries = {events[(case.instance_id, p)]["query"] for p in R.POLICY_NAMES}
            analyses = {json.dumps(events[(case.instance_id, p)]["analysis"], sort_keys=True) for p in R.POLICY_NAMES}
            assert queries == {case.query} and len(analyses) == 1  # identical question and identical reading of it
            first_calls = {p: events[(case.instance_id, p)]["retrieval"][0] for p in ("hybrid-k3", "hybrid-k3-suff", "hybrid-k7-suff", "budgeted")}
            assert first_calls["hybrid-k3"]["results"] == first_calls["hybrid-k3-suff"]["results"]
            seven = [r["chunk_id"] for r in first_calls["hybrid-k7-suff"]["results"]]
            assert [r["chunk_id"] for r in first_calls["hybrid-k3-suff"]["results"]] == seven[:3]
            assert [r["chunk_id"] for r in first_calls["budgeted"]["results"]] == seven[:1]  # nested: the budgeted rounds are prefixes of the k7 ranking


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_budgeted_matches_the_fair_k7_baseline_in_quality_and_improves_on_the_k3_baseline_but_not_on_cost():
    """A regression pin for the headline finding, with the evidence for it: the advantage over answer-biased baselines is the
    sufficiency rule's abstention; over the fair k7 baseline there is no quality advantage and no cost advantage."""
    for config in ("spec200", "stress16"):
        agg = aggregate(config)
        p = agg["pooled"]
        for group in ("clean_all", "missing@s11", "missing@s23"):
            assert p["budgeted"][group]["task_success"]["num"] == p["hybrid-k7-suff"][group]["task_success"]["num"]
            assert agg["paired_success"]["budgeted_vs_hybrid-k7-suff"][group]["first_only"] == agg["paired_success"]["budgeted_vs_hybrid-k7-suff"][group]["second_only"] == 0
        assert p["budgeted"]["missing@s11"]["mean_cost_proxy"]["num"] > p["hybrid-k7-suff"]["missing@s11"]["mean_cost_proxy"]["num"]
        assert p["budgeted"]["missing@s11"]["mean_cost_proxy_dedup"]["num"] > p["hybrid-k7-suff"]["missing@s11"]["mean_cost_proxy_dedup"]["num"]
        assert p["budgeted"]["clean_all"]["task_success"]["num"] > p["hybrid-k3-suff"]["clean_all"]["task_success"]["num"]
        assert p["budgeted"]["clean_all"]["over_abstention"]["num"] == 0 and p["hybrid-k3-suff"]["clean_all"]["over_abstention"]["num"] > 0
        assert p["budgeted"]["clean_targets"]["mean_cost_proxy"]["num"] < p["hybrid-k7-suff"]["clean_targets"]["mean_cost_proxy"]["num"]  # cheaper when the first hit suffices
        assert p["budgeted"]["clean_all"]["mean_cost_proxy_dedup"]["num"] <= p["budgeted"]["clean_all"]["mean_cost_proxy"]["num"]


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_unseen_paraphrases_hurt_every_abstaining_policy_through_the_analyser_not_through_retrieval():
    standard, held = pooled("spec200", "standard"), pooled("spec200", "heldout")
    s_acc, h_acc = standard["budgeted"]["clean_all"]["analysis_attribute_accuracy"], held["budgeted"]["clean_all"]["analysis_attribute_accuracy"]
    assert s_acc["num"] == s_acc["den"] and h_acc["num"] < 0.8 * h_acc["den"]
    for policy in ("hybrid-k3-suff", "hybrid-k7-suff", "budgeted"):
        assert held[policy]["clean_all"]["over_abstention"]["num"] > 0.3 * held[policy]["clean_all"]["over_abstention"]["den"]
        assert standard[policy]["clean_all"]["over_abstention"]["num"] <= 0.1 * standard[policy]["clean_all"]["over_abstention"]["den"]
    assert held["budgeted"]["clean_all"]["task_success"]["num"] < standard["budgeted"]["clean_all"]["task_success"]["num"]
    # the analysis is the same for every policy, so the loss is common to all of them
    attribute = {held[p]["clean_all"]["analysis_attribute_accuracy"]["num"] for p in R.POLICY_NAMES}
    assert len(attribute) == 1


# --------------------------------------------------------------------------- the new row fields


def synthetic_case(asked=("svc:a", "region"), eu_fact=None, gold_type="answer", subject_known=True):
    gold = G.GoldRecord("q1", "clean", True, gold_type == "answer", gold_type, (("kind", "value"),), ("us-east",) if gold_type == "answer" else (),
                        ((("eu:F1:docs:0",),),) if gold_type == "answer" else (), ())
    eu_fact = {"eu:F1:docs:0": ("svc:a", "region"), "eu:F2:docs:0": ("svc:a", "tier")} if eu_fact is None else eu_fact
    return EV.Case("q1@clean", "i_0000000000000001", "q1", "T1", "clean", "dev", True, gold, "us-east" if gold_type == "answer" else None, "clean",
                   {"c_1": ("eu:F1:docs:0",), "c_2": ("eu:F2:docs:0",)}, {"eu:F1:docs:0": "us-east", "eu:F2:docs:0": "tier-1"}, "q?", "T1#0.0", "h",
                   asked, eu_fact, "svc-a", subject_known)


def output(values, cited, retrieved, analysis, calls=1, tokens=20, unique=12):
    hits = tuple(Hit(c, i + 1, 0, "0/1", "0/1") for i, c in enumerate(retrieved))
    claims = ((" ".join(values), tuple(cited)),) if values else ()
    return POL.SystemOutput("p", "q?", analysis, "answer" if values else "abstain", tuple(values), "t", claims, 0,
                            (POL.RetrievalCall("q", len(retrieved), "hybrid", None, hits),) * calls, (), calls, tokens, 100 * calls + tokens, unique)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_off_target_answers_cite_a_statement_about_something_else():
    case = synthetic_case()
    right = EV.evaluate_run(case, output(["us-east"], ["c_1"], ["c_1"], POL.Analysis("svc-a", "region", "f")))
    sibling = EV.evaluate_run(case, output(["tier-1"], ["c_2"], ["c_2"], POL.Analysis("svc-a", "region", "f")))
    assert (right["off_target_answer"], right["supported"]) == (False, True)
    assert (sibling["off_target_answer"], sibling["supported"], sibling["wrong_answer"]) == (True, True, True)  # supported by its citation, wrong for this question
    abstain = EV.evaluate_run(case, output([], [], ["c_2"], POL.Analysis(None, None, None)))
    assert abstain["off_target_answer"] is False
    absent = EV.evaluate_run(synthetic_case(eu_fact={}), output(["us-east"], ["c_1"], ["c_1"], POL.Analysis("svc-a", "region", "f")))
    assert absent["off_target_answer"] is True
    t7 = EV.evaluate_run(synthetic_case(asked=("svc:a", "pager"), gold_type="abstain"), output(["us-east"], ["c_1"], ["c_1"], POL.Analysis("svc-a", None, None)))
    assert t7["off_target_answer"] is True and t7["wrong_answer"] is True


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_analysis_fields_and_the_deduplicated_cost_are_recorded_per_run():
    case = synthetic_case()
    row = EV.evaluate_run(case, output(["us-east"], ["c_1"], ["c_1"], POL.Analysis("svc-a", "region", "f"), calls=2, tokens=30, unique=12))
    assert (row["analysis_attribute_ok"], row["analysis_subject_ok"], row["subject_known"]) == (True, True, True)
    assert (row["cost_proxy"], row["cost_proxy_dedup"], row["unique_tokens_read"], row["tokens_read"]) == (230, 212, 12, 30)
    bad = EV.evaluate_run(case, output(["us-east"], ["c_1"], ["c_1"], POL.Analysis("other", "tier", "f")))
    assert (bad["analysis_attribute_ok"], bad["analysis_subject_ok"]) == (False, False)
    unknown = EV.evaluate_run(synthetic_case(subject_known=False), output([], [], ["c_1"], POL.Analysis(None, "region", None)))
    assert (unknown["subject_known"], unknown["analysis_subject_ok"], unknown["analysis_attribute_ok"]) == (False, False, True)
    rows = [row, bad, unknown]
    summary = EV.summarise([{**r, "policy": "p", "condition": "clean"} for r in rows], ["p"])["p"]["clean_all"]
    assert summary["analysis_attribute_accuracy"] == EV.ratio(2, 3) and summary["analysis_subject_accuracy_when_known"] == EV.ratio(1, 2)
    assert summary["off_target_answer_rate"] == EV.ratio(0, 2) and summary["mean_cost_proxy_dedup"]["num"] == 212 + 112 + 112


# --------------------------------------------------------------------------- reproducibility of the campaign files


class FakeClock:
    def __init__(self):
        self.t = 0

    def __call__(self):
        self.t += 500
        return self.t


@pytest.mark.vp("T-I1")
def test_T_I1_campaign_files_are_byte_identical_across_runs_and_latency_stays_out_of_them(tmp_path):
    kwargs = dict(title="t", notes=["n"])
    worlds = campaign("stress16")
    a, b = tmp_path / "a", tmp_path / "b"
    hashes_a = C.write_campaign(worlds, str(a), **kwargs)
    fresh = C.run_configuration(K.load("medium_config.json"), PL.parse_pool(K.load("toy_pool.json")), K.wording(), K.lexicon(), max_tokens=16,
                                world_seeds=WORLDS, clock=FakeClock())
    hashes_b = C.write_campaign(fresh, str(b), **kwargs)
    assert hashes_a == hashes_b
    for name in hashes_a:
        assert (a / name).read_bytes() == (b / name).read_bytes()
    assert not (a / "latency.json").exists() and (b / "latency.json").exists()
    latency = json.loads((b / "latency.json").read_text(encoding="utf-8"))["per_policy"]
    assert set(latency) == set(R.POLICY_NAMES) and all(v["runs"] == 240 and v["mean_ns"] == 500 and v["max_ns"] == 500 for v in latency.values())
    report = (a / "report.md").read_text(encoding="utf-8")
    assert "Latency" not in report and "(exact sign test)" in report and "Wilson" in report and "hybrid-k7-suff" in report
    assert sorted(n for n in hashes_a if "/" not in n) == ["aggregate.json", "report.md"]
    assert sorted({n.split("/")[0] for n in hashes_a if "/" in n}) == ["world_1001", "world_1002"]
    aggregate_json = json.loads((a / "aggregate.json").read_text(encoding="utf-8"))
    assert "NOT an LLM" in aggregate_json["system_type"] and "latency_ns" not in aggregate_json


@pytest.mark.vp("T-I1")
def test_T_I1_campaign_artifacts_for_a_world_equal_the_single_world_artifacts(tmp_path):
    worlds = campaign("spec200")
    hashes = C.write_campaign(worlds, str(tmp_path / "c"), title="t", notes=[])
    pop, res = worlds[1002]
    single = R.write_results(pop, res, str(tmp_path / "s"))
    for name, digest in single.items():
        assert hashes[f"world_1002/{name}"] == digest


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_report_has_the_required_sections_and_names_the_system_type(tmp_path):
    worlds = campaign("spec200")
    C.write_campaign(worlds, str(tmp_path), title="Title here", notes=["DETERMINISTIC EXTRACTION, NOT AN LLM EVALUATION"])
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    for section in ("# Title here", "DETERMINISTIC EXTRACTION, NOT AN LLM EVALUATION", "## clean_all", "## clean_targets", "## missing@s11", "## missing@s23",
                    "## Task success per world", "## Paired comparison", "## Question analysis accuracy"):
        assert section in report, section
    for column in ("task_success", "wrong_answer_rate", "over_abstention", "off_target_answer_rate", "unsupported_answer_rate", "cost (dedup)", "evidence recall"):
        assert column in report, column


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_latency_percentiles_use_the_nearest_rank_rule_in_the_campaign_and_the_runner():
    timing = [{"policy": "a", "latency_ns": v} for v in range(20, 0, -1)] + [{"policy": "b", "latency_ns": 7}]
    expected_a = {"runs": 20, "mean_ns": 10, "p95_ns": 19, "max_ns": 20}  # sorted 1..20: ceil(0.95 * 20) = 19th value
    for compute in (C._latency, R._latency):
        result = compute(timing)
        assert result["a"] == expected_a and result["b"] == {"runs": 1, "mean_ns": 7, "p95_ns": 7, "max_ns": 7}
    hundred = [{"policy": "a", "latency_ns": v} for v in range(1, 101)]
    assert C._latency(hundred)["a"]["p95_ns"] == 95 and R._latency(hundred)["a"]["p95_ns"] == 95
    assert C._latency([{"policy": "a", "latency_ns": 5}] * 3)["a"]["p95_ns"] == 5
