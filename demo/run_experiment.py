"""Retrieval experiment: three local policies on the supported clean and missing-evidence instances.

DETERMINISTIC EXTRACTION ONLY: no language model, no API call. The numbers say nothing about LLM behaviour.

Run from the repository root:  .venv/Scripts/python demo/run_experiment.py   (.venv/bin/python on Linux or macOS)

Writes data/experiments/retrieval_v2/ (ignored by Git). This script is the only place that reads a clock: latency goes to
timing.json and is excluded from the reproducibility hashes in manifest.json.
"""

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "code"))

from ebr.experiment import runner  # noqa: E402
from ebr.questions import render  # noqa: E402
from ebr.render import plan as plan_mod  # noqa: E402
from ebr.world import generate as gen  # noqa: E402

OUT = os.path.join(ROOT, "data", "experiments", "retrieval_v2")


def load(name):
    with open(os.path.join(ROOT, "tests", "fixtures", name), encoding="utf-8") as handle:
        return json.load(handle)


def value(entry, key):
    cell = entry.get(key)
    return cell["value"] if isinstance(cell, dict) else "-"


def main():
    seeds = runner.DEFAULT_SEEDS
    world = gen.generate_world(load("medium_config.json"), seeds["world"])
    population = runner.build_population(world, plan_mod.parse_pool(load("toy_pool.json")), render.parse_templates(load("toy_question_templates.json")))
    lexicon = load("toy_attribute_lexicon.json")
    result = runner.run_experiment(population, lexicon, clock=time.perf_counter_ns)
    hashes = runner.write_results(population, result, OUT)
    summary = result["summary"]
    cases = population.cases
    print(f"Retrieval experiment ({runner.SYSTEM_TYPE}), output {os.path.relpath(OUT, ROOT)}")
    print(f"  world: {len(world.entities)} entities, {len(world.facts)} facts; corpus: {len(population.clean.documents)} pages, "
          f"{len(population.clean.chunks)} chunks (limit {runner.CHUNK_TOKENS} tokens), {len(population.clean.eus)} evidence units")
    print(f"  population: {len(population.questions)} questions; {len(cases)} instances "
          f"({sum(c.condition == 'clean' for c in cases)} clean, {sum(c.condition.startswith('missing') for c in cases)} missing-evidence); {len(result['eval'])} runs")
    print("  example query: " + cases[0].query)
    columns = ("task_success", "answer_coverage", "wrong_answer_rate", "answered_when_gold_abstain", "unsupported_answer_rate", "top1_hit_gold_evidence",
               "evidence_coverage", "mean_retrieval_calls", "mean_cost_proxy")
    heads = ("success", "answered", "wrong", "ans|abstain", "unsupported", "top1 hit", "ev coverage", "calls", "cost")
    print("  " + "policy".ljust(10) + "group".ljust(15) + "n".rjust(4) + "".join(h.rjust(13) for h in heads))
    for policy in runner.POLICY_NAMES:
        for group, entry in summary[policy].items():
            print("  " + policy.ljust(10) + group.ljust(15) + str(entry["n"]).rjust(4) + "".join(value(entry, c).rjust(13) for c in columns))
    print("  retrieve-more diagnostics (budgeted): " + "; ".join(
        f"{group}: resolved after >1 call {entry['gold_answer_resolved_by_more_retrieval']}, abstained after >1 call {entry['gold_abstain_after_more_retrieval']}, calls {entry['retrieval_calls_histogram']}"
        for group, entry in summary["budgeted"].items()))
    latency = json.load(open(os.path.join(OUT, "timing.json"), encoding="utf-8"))["per_policy"]
    print("  latency (ns, not reproducible): " + "; ".join(f"{p} mean {v['mean_ns']} p95 {v['p95_ns']} max {v['max_ns']}" for p, v in latency.items()))
    print("  deterministic artifact hashes:")
    for name, digest in sorted(hashes.items()):
        print(f"    {name}  {digest}")


if __name__ == "__main__":
    main()
