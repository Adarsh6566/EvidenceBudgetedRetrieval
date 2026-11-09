"""Robustness campaign: five policies, five world seeds, two chunk configurations, two question-wording sets.

DETERMINISTIC EXTRACTION ONLY: no language model, no API call. Nothing here says anything about LLM behaviour.

Run from the repository root:  .venv/Scripts/python demo/run_robustness.py   (.venv/bin/python on Linux or macOS)

Writes data/experiments/robustness_v3/<wording>/<config>/ (ignored by Git), one folder per combination:
  world_<seed>/   the per-world artifacts (config, instances, events, responses, eval, summary, manifest, timing)
  aggregate.json  per-world and pooled results with Wilson intervals, paired sign tests, analyser accuracy
  report.md       the same as tables
  latency.json    wall-clock latency (not reproducible, excluded from the hashes)
and manifest.json at the top with the SHA-256 of every deterministic file. This script is the only place that reads a clock.
"""

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "code"))

from ebr.common import canonical  # noqa: E402
from ebr.experiment import campaign, runner  # noqa: E402
from ebr.questions import render  # noqa: E402
from ebr.render import plan as plan_mod  # noqa: E402

OUT = os.path.join(ROOT, "data", "experiments", "robustness_v3")
WORDINGS = {"standard": "toy_question_templates.json", "heldout": "heldout_question_templates.json"}


def load(name):
    with open(os.path.join(ROOT, "tests", "fixtures", name), encoding="utf-8") as handle:
        return json.load(handle)


def show(label, agg):
    columns = ("task_success", "wrong_answer_rate", "over_abstention", "off_target_answer_rate")
    print(f"\n== {label}: pooled over worlds {agg['worlds']} ({agg['runs']} runs) ==")
    print("  " + "policy".ljust(16) + "group".ljust(13) + "n".rjust(5) + "".join(c.replace("_", " ")[:18].rjust(26) for c in columns) + "calls".rjust(7) + "cost".rjust(9))
    for policy in runner.POLICY_NAMES:
        for group in ("clean_all", "missing@s11"):
            entry = agg["pooled"][policy][group]
            cells = "".join(campaign._cell(entry, c).rjust(26) for c in columns)
            print("  " + policy.ljust(16) + group.ljust(13) + str(entry["n"]).rjust(5) + cells + entry["mean_retrieval_calls"]["value"].rjust(7) + entry["mean_cost_proxy"]["value"].rjust(9))
    analysis = agg["pooled"]["budgeted"]["clean_all"]
    print(f"  question analysis: attribute recognised {campaign._cell(analysis, 'analysis_attribute_accuracy')}; subject recognised when known {campaign._cell(analysis, 'analysis_subject_accuracy_when_known')}")
    for name, groups in agg["paired_success"].items():
        if name in ("budgeted_vs_hybrid-k7-suff", "budgeted_vs_hybrid-k3-suff"):
            for group, r in groups.items():
                print(f"  {name} {group}: budgeted only {r['first_only']}, other only {r['second_only']}, p {r['p_two_sided']} over {r['pairs']} pairs")


def main():
    world_config, lexicon = load("medium_config.json"), load("toy_attribute_lexicon.json")
    pool = plan_mod.parse_pool(load("toy_pool.json"))
    manifest = {"system_type": runner.SYSTEM_TYPE, "world_seeds": list(campaign.WORLD_SEEDS), "files": {}}
    print(f"Robustness campaign ({runner.SYSTEM_TYPE}); output {os.path.relpath(OUT, ROOT)}")
    for wording_name, file_name in WORDINGS.items():
        wording = render.parse_templates(load(file_name))
        for config_name, max_tokens in campaign.CONFIGS.items():
            worlds = campaign.run_configuration(world_config, pool, wording, lexicon, max_tokens=max_tokens, clock=time.perf_counter_ns)
            title = f"Retrieval robustness: {wording_name} wording, {config_name}"
            notes = ["DETERMINISTIC EXTRACTION, NOT AN LLM EVALUATION", f"chunking: {campaign.CONFIG_NOTES[config_name]}",
                     f"question wording: {wording_name} ({file_name})", f"world seeds: {list(campaign.WORLD_SEEDS)}"]
            directory = os.path.join(OUT, wording_name, config_name)
            hashes = campaign.write_campaign(worlds, directory, title=title, notes=notes)
            manifest["files"].update({f"{wording_name}/{config_name}/{k}": v for k, v in hashes.items()})
            agg = json.load(open(os.path.join(directory, "aggregate.json"), encoding="utf-8"))
            show(f"{wording_name} wording / {config_name} ({campaign.CONFIG_NOTES[config_name]})", agg)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "manifest.json"), "wb") as handle:
        handle.write(canonical.canonical_bytes(manifest))
    print(f"\n{len(manifest['files'])} deterministic files hashed in {os.path.relpath(os.path.join(OUT, 'manifest.json'), ROOT)}")


if __name__ == "__main__":
    main()
