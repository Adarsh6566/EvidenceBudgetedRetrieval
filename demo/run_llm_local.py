"""Small local LLM evaluation: 20 development questions, five policies, a local Ollama model, compared with the deterministic baseline.

NOT DETERMINISTIC. A local language model is called (http://localhost:11434 only). Needs EBR_OLLAMA_ENABLE=1. No paid API, no download.

Run from the repository root:
    EBR_OLLAMA_ENABLE=1 .venv/Scripts/python demo/run_llm_local.py [--model qwen3:8b] [--cases 20] [--out llm_local_qwen3_8b_dev20_v1] [--dry-run]

--dry-run prints the selected questions and stops (no model call, nothing written).
Writes data/experiments/<out>/ and REFUSES to run if that folder already exists (no result is ever overwritten):
  config.json, selected_cases.json          what was run and why these questions
  eval_llm.jsonl, eval_deterministic.jsonl  one row per (question, policy) with the usual evaluation fields (+ an ``llm`` block for the LLM rows)
  responses_llm.jsonl, events_llm.jsonl     answers, analyses, retrieval calls and decisions of the LLM runs
  llm_calls.jsonl                           one row per model call (role, outcome, tokens, latency, finish reason), per run
  failures.json                             JSON / grounding / empty / provider failures, counted and listed SEPARATELY from token usage
  usage.json                                token usage, split by role and by whether the provider was really called
  reader_check.json                         LLM reader versus the evidence units of every retrieved chunk (evaluator side)
  summary.json, comparison.json, report.md  aggregates and the LLM-vs-deterministic comparison
  cache.jsonl                               every complete model response (verified JSONL): the run can be replayed offline
  latency.json                              wall-clock numbers (not reproducible)
This script is the only place that reads a clock.
"""

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "code"))

from ebr.common import canonical  # noqa: E402
from ebr.experiment import evaluate as ev  # noqa: E402
from ebr.experiment import runner  # noqa: E402
from ebr.experiment import stats  # noqa: E402
from ebr.llm import cache as cache_mod  # noqa: E402
from ebr.llm import ledger as led  # noqa: E402
from ebr.llm import limitations, providers, roles, vocabulary  # noqa: E402
from ebr.llm import systems as llm_systems  # noqa: E402
from ebr.llm.types import FAILURE_OUTCOMES, LLMError  # noqa: E402
from ebr.questions import render  # noqa: E402
from ebr.render import plan as plan_mod  # noqa: E402
from ebr.systems.index import Index  # noqa: E402
from ebr.world import generate as world_gen  # noqa: E402
from ebr_live import ollama  # noqa: E402

DATA = os.path.join(ROOT, "data", "experiments")
POLICIES = runner.POLICY_NAMES
MAX_CONSECUTIVE_PROVIDER_ERRORS = 3


def load(name):
    with open(os.path.join(ROOT, "tests", "fixtures", name), encoding="utf-8") as handle:
        return json.load(handle)


def select_cases(cases, n):
    """Deterministic stratified pick from the development split: round-robin over (question type, condition), hash order inside a stratum."""
    strata = {}
    for case in cases:
        if case.split == "dev":
            strata.setdefault((case.qtype, case.condition), []).append(case)
    for members in strata.values():
        members.sort(key=lambda c: canonical.sha256_text(c.instance_key))
    total = sum(len(v) for v in strata.values())
    if total < n:
        raise SystemExit(f"only {total} development instances exist; cannot select {n}")
    picked = []
    while len(picked) < n:
        for key in sorted(strata):
            if strata[key] and len(picked) < n:
                picked.append(strata[key].pop(0))
    return picked


def pct(value):
    return None if value is None else value["value"]


def mean(values, scale=1):
    if not values:
        return None
    tenths = (sum(values) * 10 + len(values) * scale // 2) // (len(values) * scale)  # float-free (canonical artifacts forbid floats); values are non-negative
    return f"{tenths // 10}.{tenths % 10}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=os.environ.get(ollama.MODEL_VARIABLE, "qwen3:8b"))
    parser.add_argument("--cases", type=int, default=20)
    parser.add_argument("--out", default="llm_local_qwen3_8b_dev20_v1")
    parser.add_argument("--num-ctx", type=int, default=4096)
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    out_dir = os.path.join(DATA, args.out)
    if os.path.exists(out_dir):
        raise SystemExit(f"{out_dir} already exists; choose another --out (existing results are never overwritten)")

    world = world_gen.generate_world(load("medium_config.json"), runner.DEFAULT_SEEDS["world"])
    pool = plan_mod.parse_pool(load("toy_pool.json"))
    lexicon = load("toy_attribute_lexicon.json")
    population = runner.build_population(world, pool, render.parse_templates(load("toy_question_templates.json")))
    selected = select_cases(population.cases, args.cases)
    table = {}
    for c in selected:
        table.setdefault((c.qtype, c.condition, c.gold.gold_response_type), []).append(c.instance_key)
    print(f"selected {len(selected)} of {sum(1 for c in population.cases if c.split == 'dev')} development instances")
    for key in sorted(table):
        print("  ", key, len(table[key]))
    if args.dry_run:
        for c in selected:
            print(f"  {c.instance_key:<28} {c.qtype} {c.condition:<12} gold={c.gold.gold_response_type:<7} {c.query}")
        return

    provider = ollama.OllamaProvider.from_environment(model_id=args.model, num_ctx=args.num_ctx, think="off", timeout_seconds=args.timeout)
    cache = cache_mod.ResponseCache()
    ledger = led.Ledger(ollama.local_prices(provider.config))
    client = providers.CachedClient(provider, cache, ledger)
    attributes = vocabulary.default_attributes()
    reader, analyser = roles.LLMReader(client, attributes), roles.LLMAnalyzer(client, attributes)  # ONE of each for every policy and snapshot
    installed = provider.list_models()
    if args.model not in installed and f"{args.model}:latest" not in installed:
        raise SystemExit(f"model {args.model!r} is not installed locally (installed: {installed}); nothing was downloaded")

    os.makedirs(out_dir)  # exist_ok=False: never overwrites
    frames = {key: list(values) for key, values in population.pool.frames.items()}
    det_systems = {key: runner.build_systems(s.chunks, frames, lexicon) for key, s in population.snapshots.items()}
    llm_policies = {key: llm_systems.build_policies(Index(s.chunks), reader, analyser) for key, s in population.snapshots.items()}
    clock = time.perf_counter_ns

    det_rows, det_wall = [], {}
    for case in selected:
        for name in POLICIES:
            start = clock()
            output = det_systems[case.snapshot_key][name].run(case.query)
            det_wall[(case.instance_key, name)] = clock() - start
            det_rows.append(ev.evaluate_run(case, output))

    llm_rows, responses, events, call_rows = [], [], [], []
    nominal = {}  # (prompt hash, input hash) -> latency of the first real call: what a run would cost with no cache help
    retrieved = {}
    consecutive_errors = 0
    started = clock()
    for index, case in enumerate(selected, 1):
        for name in POLICIES:
            run_start = clock()
            output = llm_policies[case.snapshot_key][name].run(case.query)
            wall_ns = clock() - run_start
            entries = ledger.drain()
            for e in entries:
                if e.source == "provider" and e.outcome != "provider_error":
                    nominal.setdefault((e.prompt_sha256, e.input_sha256), e.latency_ms)
            consecutive_errors = consecutive_errors + 1 if any(e.outcome == "provider_error" for e in entries) else 0
            row = ev.evaluate_run(case, output)
            run_id = row["run_id"]
            provider_calls = [e for e in entries if e.source == "provider"]
            failures = led.failure_counts(entries)
            row["llm"] = {
                "model_calls": len(entries), "provider_calls": len(provider_calls), "cache_hits": sum(e.cache_hit for e in entries),
                "analyse_calls": sum(e.role == "analyse" for e in entries), "read_calls": sum(e.role == "read" for e in entries),
                "input_tokens": sum(e.input_tokens for e in entries), "output_tokens": sum(e.output_tokens for e in entries),
                "billed_input_tokens": sum(e.input_tokens for e in provider_calls), "billed_output_tokens": sum(e.output_tokens for e in provider_calls),
                "failures": failures, "run_clean": led.run_is_clean(entries), "claims_accepted": sum(e.accepted for e in entries),
                "claims_rejected": sum(e.rejected for e in entries),
                "abstention_evidence_based": bool(led.abstention_is_evidence_based(output.response_type, entries)) if not row["answered"] else None,
                "provider_latency_ms": sum(e.latency_ms for e in provider_calls),
                "nominal_latency_ms": sum(nominal.get((e.prompt_sha256, e.input_sha256), 0) for e in entries),
                "wall_ms": wall_ns // 1_000_000,
            }
            llm_rows.append(row)
            for k, e in enumerate(entries):
                call_rows.append({"run_id": run_id, "seq": k, **{f: getattr(e, f) for f in e.__dataclass_fields__ if f not in ("prompt_sha256", "model_id")}})
            for chunk_id in output.retrieved_chunk_ids:
                retrieved.setdefault((case.snapshot_key, chunk_id), None)
            responses.append({"run_id": run_id, "policy": name, "response_type": output.response_type, "final_values": list(output.final_values),
                              "answer_text": output.answer_text, "claims": [{"text": t, "citations": list(c)} for t, c in output.claims]})
            events.append({"run_id": run_id, "policy": name, "query": output.query, "analysis": {"subject": output.analysis.subject, "attribute": output.analysis.attribute},
                           "retrieval": [runner._call_dict(c) for c in output.calls], "decisions": list(output.decisions)})
            if consecutive_errors >= MAX_CONSECUTIVE_PROVIDER_ERRORS:
                with open(os.path.join(out_dir, "ABORTED.txt"), "w", encoding="utf-8") as handle:
                    handle.write(f"stopped after {consecutive_errors} consecutive provider errors at case {index}, policy {name}; results are incomplete\n")
                with open(os.path.join(out_dir, "cache.jsonl"), "wb") as handle:
                    handle.write(cache.to_jsonl_bytes())
                raise SystemExit("the local server stopped answering; aborted (partial cache saved)")
        print(f"  case {index}/{len(selected)} {case.instance_key} done ({(clock() - started) // 1_000_000_000} s elapsed)", flush=True)
    total_wall_s = (clock() - started) / 1e9
    with open(os.path.join(out_dir, "cache.jsonl"), "wb") as handle:  # save the model's work first, whatever happens next
        handle.write(cache.to_jsonl_bytes())

    # reader check (evaluator side): every retrieved chunk read once more (a cache hit), compared with the evidence units it contains
    case_of = {c.snapshot_key: c for c in selected}
    check_rows = []
    for (snapshot_key, chunk_id), _ in sorted(retrieved.items()):
        snapshot = population.snapshots[snapshot_key]
        chunk = next(c for c in snapshot.chunks if c["chunk_id"] == chunk_id)
        ctx = case_of[snapshot_key]
        truth = {(ctx.eu_fact[eu][1], ev._norm(ctx.eu_text[eu])) for eu in ctx.chunk_eus.get(chunk_id, ()) if eu in ctx.eu_text}
        found = {(c.attribute, ev._norm(c.value)) for c in reader.candidates(chunk_id, 0, chunk["text"])}
        check_rows.append({"snapshot": snapshot_key, "chunk_id": chunk_id, "truth": len(truth), "found": len(found), "both": len(truth & found)})
    ledger.drain()
    tp = sum(r["both"] for r in check_rows)
    reader_check = {"note": "Compared on (attribute, normalised value) pairs against the evidence units inside each retrieved chunk; subject names are not compared.",
                    "chunks": len(check_rows), "evidence_pairs": sum(r["truth"] for r in check_rows), "extracted_pairs": sum(r["found"] for r in check_rows),
                    "matched_pairs": tp, "recall": stats.wilson(tp, sum(r["truth"] for r in check_rows)), "precision": stats.wilson(tp, sum(r["found"] for r in check_rows)),
                    "chunks_exactly_right": sum(r["truth"] == r["found"] == r["both"] for r in check_rows), "rows": check_rows}

    # aggregates
    det_summary, llm_summary = ev.summarise(det_rows, POLICIES), ev.summarise(llm_rows, POLICIES)
    overall = {"deterministic": {p: ev._aggregate([r for r in det_rows if r["policy"] == p]) for p in POLICIES},
               "llm": {p: ev._aggregate([r for r in llm_rows if r["policy"] == p]) for p in POLICIES}}
    keyed = lambda rows: {(r["instance_key"], r["policy"]): r for r in rows}  # noqa: E731
    det_by, llm_by = keyed(det_rows), keyed(llm_rows)
    comparison = {}
    for p in POLICIES:
        pairs = [(llm_by[(c.instance_key, p)], det_by[(c.instance_key, p)]) for c in selected]
        llm_only = sum(1 for a, b in pairs if a["success"] and not b["success"])
        det_only = sum(1 for a, b in pairs if b["success"] and not a["success"])
        llm_runs = [r for r in llm_rows if r["policy"] == p]
        abst = [r for r in llm_runs if not r["answered"]]
        comparison[p] = {
            "task_success": {"llm": stats.wilson(sum(a["success"] for a, _ in pairs), len(pairs)), "deterministic": stats.wilson(sum(b["success"] for _, b in pairs), len(pairs)),
                             "sign_test_llm_only_vs_deterministic_only": stats.sign_test(llm_only, det_only)},
            "metrics": {m: {"llm": pct(overall["llm"][p][m]), "deterministic": pct(overall["deterministic"][p][m])} for m in (
                "task_success", "correct_on_gold_answer", "wrong_answer_rate", "unsupported_answer_rate", "off_target_answer_rate", "answered_when_gold_abstain",
                "over_abstention", "abstention_precision", "abstention_recall", "answer_coverage", "analysis_attribute_accuracy", "analysis_subject_accuracy_when_known",
                "evidence_coverage", "mean_retrieval_calls", "mean_tokens_read")},
            "abstentions": {"total": len(abst), "evidence_based": sum(bool(r["llm"]["abstention_evidence_based"]) for r in abst),
                            "failure_induced": sum(not r["llm"]["abstention_evidence_based"] for r in abst)},
            "mean_model_calls_per_run": mean([r["llm"]["model_calls"] for r in llm_runs]),
            "mean_provider_calls_per_run": mean([r["llm"]["provider_calls"] for r in llm_runs]),
            "mean_latency_ms": {"llm_provider_paid": mean([r["llm"]["provider_latency_ms"] for r in llm_runs]),
                                "llm_nominal_no_cache": mean([r["llm"]["nominal_latency_ms"] for r in llm_runs]),
                                "llm_wall": mean([r["llm"]["wall_ms"] for r in llm_runs]),
                                "deterministic_wall": mean([det_wall[(c.instance_key, p)] // 1_000 for c in selected], scale=1000)},
        }

    all_calls = [e for e in call_rows]
    failure_rows = [r for r in call_rows if r["outcome"] in FAILURE_OUTCOMES]
    failures_doc = {"classes": list(FAILURE_OUTCOMES), "note": "Failures are never counted as evidence-based abstentions; token usage is reported in usage.json.",
                    "model_calls_total": len(all_calls), "counts_all_calls": {o: sum(1 for r in all_calls if r["outcome"] == o) for o in ("ok",) + FAILURE_OUTCOMES},
                    "counts_provider_calls_only": {o: sum(1 for r in all_calls if r["outcome"] == o and r["source"] == "provider") for o in ("ok",) + FAILURE_OUTCOMES},
                    "by_role": {role: {o: sum(1 for r in all_calls if r["role"] == role and r["outcome"] == o) for o in ("ok",) + FAILURE_OUTCOMES} for role in ("analyse", "read")},
                    "claims_accepted": sum(r["accepted"] for r in all_calls), "claims_rejected": sum(r["rejected"] for r in all_calls),
                    "rejection_reasons": {}, "runs_with_any_failure": sum(not r["llm"]["run_clean"] for r in llm_rows), "runs": len(llm_rows), "failures": failure_rows}
    for r in all_calls:
        for reason in filter(None, r["detail"].split(",")):
            if r["outcome"] in ("ok", "grounding_error"):
                failures_doc["rejection_reasons"][reason] = failures_doc["rejection_reasons"].get(reason, 0) + 1
    real = [r for r in all_calls if r["source"] == "provider"]
    usage = {"note": "inference tokens count every model call a run used (cache hits included); provider tokens are what the local model really processed.",
             "model": args.model, "num_ctx": args.num_ctx, "think": "off", "cost_usd": 0,
             "inference": {"calls": len(all_calls), "input_tokens": sum(r["input_tokens"] for r in all_calls), "output_tokens": sum(r["output_tokens"] for r in all_calls)},
             "provider": {"calls": len(real), "input_tokens": sum(r["input_tokens"] for r in real), "output_tokens": sum(r["output_tokens"] for r in real)},
             "by_role_provider": {role: {"calls": sum(1 for r in real if r["role"] == role), "input_tokens": sum(r["input_tokens"] for r in real if r["role"] == role),
                                         "output_tokens": sum(r["output_tokens"] for r in real if r["role"] == role)} for role in ("analyse", "read")},
             "cache_hit_calls": len(all_calls) - len(real), "distinct_requests": len(cache), "incomplete_not_cached": sum(1 for r in real if r["finish_reason"] not in ("stop", "end_turn", "stop_sequence"))}
    config = {"system_type": "LLM reader and analyser (local Ollama); retrieval policies unchanged", "model": args.model, "num_ctx": args.num_ctx, "think": "off",
              "format": "json", "seed": 0, "temperature": 0, "host": ollama.BASE_URL, "cases": len(selected), "policies": list(POLICIES), "split": "dev",
              "population": "medium world, standard question wording, 16-token chunks (the K10 experiment population)",
              "prompt_hashes": {"analyse.v1": roles.ANALYSE_V1.sha256, "read.v1": roles.READ_V1.sha256}, "limitations": list(limitations.EXPERIMENT_LIMITATIONS),
              "shared": "one provider, client, cache, ledger, reader and analyser for all five policies and all snapshots"}
    selected_doc = [{"instance_key": c.instance_key, "qtype": c.qtype, "condition": c.condition, "split": c.split, "gold_type": c.gold.gold_response_type, "query": c.query} for c in selected]
    latency = {"note": "wall-clock; not reproducible", "total_llm_wall_seconds": round(total_wall_s, 1), "per_policy": {p: comparison[p]["mean_latency_ms"] for p in POLICIES}}

    files = {
        "config.json": canonical.canonical_bytes(config), "selected_cases.json": canonical.canonical_bytes(selected_doc),
        "eval_llm.jsonl": canonical.canonical_jsonl_bytes(llm_rows, "run_id"), "eval_deterministic.jsonl": canonical.canonical_jsonl_bytes(det_rows, "run_id"),
        "responses_llm.jsonl": canonical.canonical_jsonl_bytes(responses, "run_id"), "events_llm.jsonl": canonical.canonical_jsonl_bytes(events, "run_id"),
        "llm_calls.jsonl": b"".join(canonical.canonical_dumps(r).encode("utf-8") + b"\n" for r in call_rows),
        "failures.json": canonical.canonical_bytes(failures_doc), "usage.json": canonical.canonical_bytes(usage), "reader_check.json": canonical.canonical_bytes(reader_check),
        "summary.json": canonical.canonical_bytes({"llm": llm_summary, "deterministic": det_summary, "overall_pooled": {k: {p: v for p, v in d.items()} for k, d in overall.items()}}),
        "comparison.json": canonical.canonical_bytes(comparison), "cache.jsonl": cache.to_jsonl_bytes(),
    }
    for name, data in files.items():
        with open(os.path.join(out_dir, name), "wb") as handle:
            handle.write(data)
    with open(os.path.join(out_dir, "latency.json"), "w", encoding="utf-8") as handle:
        json.dump(latency, handle, indent=2)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as handle:
        handle.write(report(config, selected, comparison, failures_doc, usage, reader_check, latency))
    manifest = {name: canonical.sha256_hex(data) for name, data in files.items()}
    with open(os.path.join(out_dir, "manifest.json"), "wb") as handle:
        handle.write(canonical.canonical_bytes({"note": "latency.json is excluded (wall-clock); LLM outputs are replayable from cache.jsonl, not reproducible by rerunning", "files": manifest}))
    print(f"\nwrote {out_dir}\n")
    print(report(config, selected, comparison, failures_doc, usage, reader_check, latency))


def report(config, selected, comparison, failures, usage, reader_check, latency):
    lines = [f"# Local LLM evaluation: {config['model']} (thinking off, context {config['num_ctx']}), {config['cases']} development questions", ""]
    lines += ["## Questions", "", "| type | condition | gold | n |", "|---|---|---|---|"]
    groups = {}
    for c in selected:
        groups[(c.qtype, c.condition, c.gold.gold_response_type)] = groups.get((c.qtype, c.condition, c.gold.gold_response_type), 0) + 1
    lines += [f"| {k[0]} | {k[1]} | {k[2]} | {v} |" for k, v in sorted(groups.items())]
    lines += ["", "## LLM versus deterministic (same 20 instances, same policies; pooled over clean and missing-evidence instances)", ""]
    metrics = ("task_success", "correct_on_gold_answer", "wrong_answer_rate", "unsupported_answer_rate", "off_target_answer_rate", "answered_when_gold_abstain",
               "over_abstention", "abstention_precision", "abstention_recall", "analysis_attribute_accuracy", "analysis_subject_accuracy_when_known",
               "evidence_coverage", "mean_retrieval_calls")
    lines += ["| metric | " + " | ".join(f"{p} (LLM / det)" for p in POLICIES) + " |", "|---|" + "---|" * len(POLICIES)]
    for m in metrics:
        lines.append(f"| {m} | " + " | ".join(f"{comparison[p]['metrics'][m]['llm']} / {comparison[p]['metrics'][m]['deterministic']}" for p in POLICIES) + " |")
    lines.append("| task success (Wilson 95%) | " + " | ".join(
        f"{comparison[p]['task_success']['llm']['k']}/{comparison[p]['task_success']['llm']['n']} [{comparison[p]['task_success']['llm']['low']}-{comparison[p]['task_success']['llm']['high']}] / "
        f"{comparison[p]['task_success']['deterministic']['k']}/{comparison[p]['task_success']['deterministic']['n']} [{comparison[p]['task_success']['deterministic']['low']}-{comparison[p]['task_success']['deterministic']['high']}]"
        for p in POLICIES) + " |")
    lines.append("| paired sign test (LLM-only wins, det-only wins, p) | " + " | ".join(
        f"{comparison[p]['task_success']['sign_test_llm_only_vs_deterministic_only']['first_only']}, {comparison[p]['task_success']['sign_test_llm_only_vs_deterministic_only']['second_only']}, "
        f"{comparison[p]['task_success']['sign_test_llm_only_vs_deterministic_only']['p_two_sided']}" for p in POLICIES) + " |")
    lines += ["", "## Abstentions and cost per run", "", "| policy | abstentions | evidence-based | failure-induced | model calls/run | provider calls/run | latency ms paid | latency ms no-cache | latency ms det |",
              "|---|---|---|---|---|---|---|---|---|"]
    for p in POLICIES:
        c = comparison[p]
        lines.append(f"| {p} | {c['abstentions']['total']} | {c['abstentions']['evidence_based']} | {c['abstentions']['failure_induced']} | {c['mean_model_calls_per_run']} | "
                     f"{c['mean_provider_calls_per_run']} | {c['mean_latency_ms']['llm_provider_paid']} | {c['mean_latency_ms']['llm_nominal_no_cache']} | {c['mean_latency_ms']['deterministic_wall']} |")
    lines += ["", "## Failures (separate from token usage)", "", f"- model calls: {failures['model_calls_total']}; counts by class (all calls): {failures['counts_all_calls']}",
              f"- provider calls only: {failures['counts_provider_calls_only']}", f"- by role: {failures['by_role']}",
              f"- claims accepted {failures['claims_accepted']}, rejected {failures['claims_rejected']}; reasons {failures['rejection_reasons']}",
              f"- runs with any failure: {failures['runs_with_any_failure']} of {failures['runs']}", "", "## Token usage", "",
              f"- inference (every call a run used): {usage['inference']}", f"- provider (really processed by the model): {usage['provider']}", f"- by role (provider): {usage['by_role_provider']}",
              f"- cache-hit calls: {usage['cache_hit_calls']}; distinct requests: {usage['distinct_requests']}; cost 0 (local)", "", "## Reader check", "",
              f"- {reader_check['chunks']} retrieved chunks; evidence pairs {reader_check['evidence_pairs']}, extracted {reader_check['extracted_pairs']}, matched {reader_check['matched_pairs']}; "
              f"recall {pct(reader_check['recall'] and {'value': reader_check['recall']['p']})}, precision {pct(reader_check['precision'] and {'value': reader_check['precision']['p']})}; "
              f"chunks exactly right {reader_check['chunks_exactly_right']}", "", f"Total LLM wall time: {latency['total_llm_wall_seconds']} s.", "", "## Limitations", ""]
    lines += [f"- {text}" for text in config["limitations"]]
    lines += ["- 20 instances is a pilot: intervals are wide and clean/missing instances of one question are not independent.",
              "- Local model output is not deterministic; results are replayable from cache.jsonl, not reproducible by rerunning.",
              "- Latency of cached calls is credited at the original latency in the 'no-cache' column; the first policy to need a call pays it in the 'paid' column."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    try:
        main()
    except LLMError as exc:
        raise SystemExit(f"{exc.code}: {exc.message}")
