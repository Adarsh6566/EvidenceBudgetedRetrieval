"""Multi-world, multi-configuration campaign: runs the experiment over several deterministic world seeds and chunk configurations.

THESE ARE DETERMINISTIC-EXTRACTION RESULTS, NOT LLM RESULTS. No model is called.

A campaign runs, for one question-wording set and one chunk configuration, the whole pipeline once per world seed (the world is
generated from the same config with a different ``world`` seed; question, assignment, split and defect seeds are the pilot values)
and reports each world on its own and the worlds pooled. Clean and missing-evidence instances are separate groups everywhere.

Chunk configurations:

* ``spec200``: the Spec 3.6 limit of 200 whitespace tokens. A page of this corpus is one chunk, so retrieval is page-level.
* ``stress16``: 16-token chunks, about one statement each. A STRESS configuration, not the Spec limit: it creates within-page
  competition. Its numbers are never mixed with ``spec200``.

Pooled statistics: Wilson 95% intervals for instance-level proportions (see ``stats``), and an exact paired sign test comparing
the budgeted policy with every other policy on the same instances. Latency is wall-clock and written to its own file.
"""

from __future__ import annotations

import os
from typing import Callable, Mapping, Optional, Sequence

from ebr.common import canonical
from ebr.experiment import evaluate as ev
from ebr.experiment import runner as run
from ebr.experiment import stats
from ebr.world import generate as gen

__all__ = ["CONFIGS", "WORLD_SEEDS", "run_configuration", "aggregate", "write_campaign", "PROPORTIONS"]

CONFIGS = {"spec200": 200, "stress16": 16}
WORLD_SEEDS = (1001, 1002, 1003, 1004, 1005)
CONFIG_NOTES = {"spec200": "Spec 3.6 chunk limit (200 tokens); pages are single chunks",
                "stress16": "STRESS configuration: 16-token chunks, not the Spec limit"}
# Instance-level proportions that get an interval. Slot-level and chunk-level rates (evidence recall / precision) have no interval:
# their units are not independent instances.
PROPORTIONS = ("task_success", "answer_coverage", "selective_accuracy", "correct_on_gold_answer", "wrong_answer_rate", "answered_when_gold_abstain",
               "unsupported_answer_rate", "off_target_answer_rate", "abstention_precision", "abstention_recall", "over_abstention",
               "evidence_coverage", "answers_citing_all_gold_evidence", "top1_hit_gold_evidence", "analysis_attribute_accuracy",
               "analysis_subject_accuracy_when_known")
PAIRED_GROUPS = ("clean_all", "missing@s11", "missing@s23")


def run_configuration(world_config: Mapping, pool, wording, lexicon: Mapping, *, max_tokens: int, world_seeds: Sequence[int] = WORLD_SEEDS,
                      clock: Optional[Callable[[], int]] = None) -> dict:
    """``{world_seed: (population, result)}`` for one chunk configuration and one wording set."""
    out = {}
    for world_seed in world_seeds:
        world = gen.generate_world(world_config, world_seed)
        population = run.build_population(world, pool, wording, seeds={**run.DEFAULT_SEEDS, "world": world_seed}, max_tokens=max_tokens)
        out[world_seed] = (population, run.run_experiment(population, lexicon, clock=clock))
    return out


def _with_intervals(entry: dict) -> dict:
    out = dict(entry)
    for key in PROPORTIONS:
        cell = entry.get(key)
        if isinstance(cell, dict):
            out[key] = {**cell, "ci95": stats.wilson(cell["num"], cell["den"])}
    out.pop("by_split", None)
    out.pop("by_qtype", None)
    return out


def _latency(timing: Sequence[dict]) -> dict:
    out = {}
    for policy in sorted({t["policy"] for t in timing}):
        values = sorted(t["latency_ns"] for t in timing if t["policy"] == policy)
        n = len(values)
        out[policy] = {"runs": n, "mean_ns": sum(values) // n, "p95_ns": values[(95 * n + 99) // 100 - 1], "max_ns": values[-1]}
    return out


def aggregate(worlds: Mapping, policy_names: Sequence[str] = run.POLICY_NAMES) -> dict:
    """Per-world and pooled results with intervals, paired comparisons against the budgeted policy, and analyser accuracy."""
    pooled_rows = []
    per_world = {}
    for world_seed in sorted(worlds):
        population, result = worlds[world_seed]
        per_world[str(world_seed)] = {
            policy: {group: _with_intervals(entry) for group, entry in groups.items()} for policy, groups in result["summary"].items()}
        pooled_rows.extend({**row, "world_seed": world_seed} for row in result["eval"])
    pooled = ev.summarise(pooled_rows, policy_names)
    pooled = {policy: {group: _with_intervals(entry) for group, entry in groups.items()} for policy, groups in pooled.items()}
    success = {(r["world_seed"], r["instance_id"], r["policy"]): r["success"] for r in pooled_rows}
    paired = {}
    for other in policy_names:
        if other == "budgeted":
            continue
        paired[f"budgeted_vs_{other}"] = {}
        for group in PAIRED_GROUPS:
            keys = sorted({(r["world_seed"], r["instance_id"]) for r in pooled_rows if r["policy"] == "budgeted" and ev._members(group, r)})
            first_only = sum(1 for k in keys if success[(*k, "budgeted")] and not success[(*k, other)])
            second_only = sum(1 for k in keys if success[(*k, other)] and not success[(*k, "budgeted")])
            paired[f"budgeted_vs_{other}"][group] = {**stats.sign_test(first_only, second_only), "pairs": len(keys)}
    timing = [t for _, result in worlds.values() for t in result["timing"]]
    return {
        "system_type": run.SYSTEM_TYPE, "worlds": sorted(worlds), "runs": len(pooled_rows), "per_world": per_world, "pooled": pooled, "paired_success": paired,
        "latency_ns": _latency(timing) if timing else None,
    }


def _cell(entry: dict, key: str) -> str:
    cell = entry.get(key)
    if not isinstance(cell, dict):
        return "-"
    ci = cell.get("ci95")
    return f"{cell['value']} [{ci['low']}-{ci['high']}]" if ci else cell["value"]


def report_text(title: str, notes: Sequence[str], agg: Mapping, policy_names: Sequence[str] = run.POLICY_NAMES) -> str:
    lines = [f"# {title}", ""] + [f"- {n}" for n in notes] + [""]
    columns = ("task_success", "answer_coverage", "wrong_answer_rate", "answered_when_gold_abstain", "over_abstention", "off_target_answer_rate", "unsupported_answer_rate")
    for group in ("clean_all", "clean_targets", "missing@s11", "missing@s23"):
        lines += [f"## {group} (pooled over worlds {agg['worlds']}; Wilson 95% interval in brackets)", "",
                  "| policy | n | " + " | ".join(columns) + " | calls | cost | cost (dedup) | evidence recall | evidence coverage |", "|---|---|" + "---|" * (len(columns) + 5)]
        for policy in policy_names:
            entry = agg["pooled"][policy].get(group)
            if entry:
                lines.append(f"| {policy} | {entry['n']} | " + " | ".join(_cell(entry, c) for c in columns) +
                             f" | {entry['mean_retrieval_calls']['value']} | {entry['mean_cost_proxy']['value']} | {entry['mean_cost_proxy_dedup']['value']} | {_cell(entry, 'evidence_recall')} | {_cell(entry, 'evidence_coverage')} |")
        lines.append("")
    lines += ["## Task success per world (clean_all / missing@s11)", "", "| world | " + " | ".join(policy_names) + " |", "|---|" + "---|" * len(policy_names)]
    for world, per in agg["per_world"].items():
        lines.append(f"| {world} | " + " | ".join(f"{per[p]['clean_all']['task_success']['value']} / {per[p]['missing@s11']['task_success']['value']}" for p in policy_names) + " |")
    lines += ["", "## Paired comparison of task success, budgeted against each other policy (exact sign test)", "",
              "| comparison | group | pairs | budgeted only | other only | p (two-sided) |", "|---|---|---|---|---|---|"]
    for name, groups in agg["paired_success"].items():
        for group, r in groups.items():
            lines.append(f"| {name} | {group} | {r['pairs']} | {r['first_only']} | {r['second_only']} | {r['p_two_sided']} |")
    analysis = agg["pooled"]["budgeted"]["clean_all"]
    lines += ["", "## Question analysis accuracy (identical for every policy)", "",
              f"- asked attribute recognised: {_cell(analysis, 'analysis_attribute_accuracy')}",
              f"- asked subject recognised, when the corpus mentions it: {_cell(analysis, 'analysis_subject_accuracy_when_known')}", ""]
    if agg.get("latency_ns"):
        lines += ["## Latency (wall-clock nanoseconds of the deterministic code; not reproducible)", "", "| policy | runs | mean | p95 | max |", "|---|---|---|---|---|"]
        lines += [f"| {p} | {v['runs']} | {v['mean_ns']} | {v['p95_ns']} | {v['max_ns']} |" for p, v in agg["latency_ns"].items()]
        lines.append("")
    return "\n".join(lines)


def write_campaign(worlds: Mapping, directory: str, *, title: str, notes: Sequence[str]) -> dict:
    """Writes every world's artifacts, the pooled aggregate, the report, and latency apart. Returns ``{relative path: sha256}`` of the deterministic files."""
    os.makedirs(directory, exist_ok=True)
    hashes = {}
    for world_seed in sorted(worlds):
        population, result = worlds[world_seed]
        sub = os.path.join(directory, f"world_{world_seed}")
        for name, digest in run.write_results(population, result, sub).items():
            hashes[f"world_{world_seed}/{name}"] = digest
    agg = aggregate(worlds)
    deterministic = dict(agg)
    latency = deterministic.pop("latency_ns")
    files = {"aggregate.json": canonical.canonical_bytes(deterministic), "report.md": report_text(title, notes, deterministic).encode("utf-8")}
    for name, data in files.items():
        with open(os.path.join(directory, name), "wb") as handle:
            handle.write(data)
        hashes[name] = canonical.sha256_hex(data)
    if latency:
        with open(os.path.join(directory, "latency.json"), "wb") as handle:
            handle.write(canonical.canonical_bytes({"note": "wall-clock; not reproducible; excluded from hashes", "per_policy": latency}))
    return hashes
