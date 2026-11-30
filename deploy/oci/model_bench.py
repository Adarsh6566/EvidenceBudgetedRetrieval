"""Benchmark of candidate small, quantized models for the engine's two prompts, on the machine that will serve them (standard library plus the repository's own code).

    python3 deploy/oci/model_bench.py --model qwen3:1.7b --model qwen3:4b-instruct-2507-q4_K_M --out bench-model.json
    python3 deploy/oci/model_bench.py --address 172.17.0.1 --model <tag> --reads 12 --analyses 12

It goes through EXACTLY the path the application uses: the allow-listed transport (a literal private address, the two permitted requests), ``OllamaProvider`` with the same
settings as ``ebr_api.app.build_provider`` (context 4096, thinking off, JSON mode), the same prompts (``analyse.v1``, ``read.v1``), the 17-attribute vocabulary, ``LLMReader`` /
``LLMAnalyzer`` and the grounding checks that decide what the engine accepts. So "correct" here means "accepted by the engine and equal to what the text says".

What it measures, per model: the first call (model load; it dominates after a restart or an idle unload), then per call latency (p50, p95, max), reader precision and recall over
a fixed set of passages (each with a distractor entity and a sentence that states no fact), analyser accuracy over a fixed set of questions, and the engine's own failure counts
(provider errors, empty and unparsable answers, grounding rejections). It also estimates one whole question as one analysis plus three reads (the default policy reads
up to three passages) and compares it with the limits (90 s per model call, 240 s per question).

It makes NO claim that a model is suitable. The thresholds below are a PROPOSAL to be argued about and may be changed on the command line; a model that meets them has only
passed this fixed, small, synthetic set, on this machine, with nothing else running. Run it while no pilot user is asking questions (it uses the single model slot), and
read ``ollama ps`` (PROCESSOR must say 100% CPU, SIZE is the resident memory) and ``free -m`` while it runs. The corpus is generated, contains nothing private, and is the same on
every run, so numbers from different models and different days are comparable.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "code"))

from ebr.llm import ledger as led  # noqa: E402
from ebr.llm import providers, roles, vocabulary  # noqa: E402
from ebr.llm.cache import ResponseCache  # noqa: E402
from ebr_api.model_transport import MODEL_PORT, AllowListedTransport  # noqa: E402
from ebr_live import ollama  # noqa: E402

ENTITIES = ["Orion Gateway", "Quartz Ledger", "Nimbus Relay", "Atlas Index", "Helix Queue", "Cobalt Vault", "Ember Cache", "Zephyr Broker"]
REGIONS = ["eu-central", "us-west", "ap-south", "eu-north", "us-east", "ap-east"]
TEAMS = ["Payments", "Search", "Identity", "Storage", "Billing", "Messaging"]
PROPOSED = {"read_recall": 0.90, "read_precision": 0.95, "analyse_accuracy": 0.90, "clean_calls": 0.95, "question_p95_seconds": 120.0}

# (attribute id, sentence template, value) ; the value must appear in the sentence exactly as written
FACTS = [
    ("region", "{E} runs in the {v} region.", lambda i: REGIONS[i % len(REGIONS)]),
    ("owner_team", "The {E} service is maintained by the {v} team.", lambda i: TEAMS[i % len(TEAMS)]),
    ("retention_days", "{E} keeps stored data for {v} days before removing it.", lambda i: str(30 + 15 * (i % 6))),
    ("rate_limit_rps", "{E} accepts at most {v} requests per second.", lambda i: str(100 * (1 + i % 7))),
    ("timeout_ms", "A request to {E} is abandoned after {v} milliseconds.", lambda i: str(250 * (1 + i % 8))),
    ("tier", "{E} is classified as {v}.", lambda i: f"tier-{1 + i % 4}"),
]
QUESTIONS = {
    "region": "In which region does {E} run?",
    "owner_team": "Which team maintains {E}?",
    "retention_days": "How many days does {E} keep stored data?",
    "rate_limit_rps": "What is the maximum number of requests per second {E} accepts?",
    "timeout_ms": "After how many milliseconds is a request to {E} abandoned?",
    "tier": "What tier is {E}?",
}
FILLER = "The on-call engineers review this component every quarter and the change log is kept with the runbook."


def read_cases(n):
    """n passages: two facts about the subject, one fact about a DIFFERENT entity (a distractor that must not be attributed to the subject), one sentence that states no fact."""
    cases = []
    for i in range(n):
        subject, other = ENTITIES[i % len(ENTITIES)], ENTITIES[(i + 3) % len(ENTITIES)]
        a, b, c = FACTS[i % len(FACTS)], FACTS[(i + 2) % len(FACTS)], FACTS[(i + 4) % len(FACTS)]
        sentences, expected = [], set()
        for fact, entity in ((a, subject), (b, subject), (c, other)):
            value = fact[2](i + len(sentences))
            sentences.append(fact[1].format(E=entity, v=value))
            expected.add((entity, fact[0], value))
        text = f"# {subject}\n\n{sentences[0]} {FILLER} {sentences[1]}\n\n{sentences[2]}"
        cases.append((f"c{i}", text, expected))
    return cases


def analyse_cases(n):
    cases = []
    for i in range(n):
        subject = ENTITIES[(i * 3) % len(ENTITIES)]
        attribute = FACTS[i % len(FACTS)][0]
        cases.append((QUESTIONS[attribute].format(E=subject), subject, attribute))
    return cases


def percentile(values, p):
    if not values:
        return float("nan")
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(p / 100 * (len(ordered) - 1))))]


def run_model(provider, reads, analyses, log=print):
    """Runs the fixed cases through the engine's own reader and analyser with ``provider``; returns a dict of measurements."""
    model = provider.config.model_id
    installed = provider.list_models()  # raises ProviderError if the server is unreachable: reported as the model's result
    if model not in installed and f"{model}:latest" not in installed:
        raise RuntimeError(f"{model} is not installed on the model server (installed: {', '.join(installed) or 'none'}); `ollama pull` it first")
    ledger = led.Ledger(led.PriceTable({model: led.ModelPrice(0, 0)}))
    client = providers.CachedClient(provider, ResponseCache(), ledger)
    attributes = vocabulary.default_attributes()
    reader, analyser = roles.LLMReader(client, attributes), roles.LLMAnalyzer(client, attributes)
    out = {"model": model}
    started = time.monotonic()
    analyser.analyse("In which region does Warm Up Service run?")  # the first call loads the model
    out["first_call_seconds"] = round(time.monotonic() - started, 1)
    read_times, tp = [], [0, 0, 0]
    for chunk_id, text, expected in reads:
        started = time.monotonic()
        found = {(c.subject, c.attribute, c.value) for c in reader.candidates(chunk_id, 1, text)}
        read_times.append(time.monotonic() - started)
        tp[0] += len(found & expected)
        tp[1] += len(found - expected)
        tp[2] += len(expected - found)
        log(f"  read {chunk_id}: {len(found & expected)}/{len(expected)} found, {len(found - expected)} wrong, {read_times[-1]:.1f}s")
    answers, analyse_times = 0, []
    for question, subject, attribute in analyses:
        started = time.monotonic()
        result = analyser.analyse(question)
        analyse_times.append(time.monotonic() - started)
        answers += int(result.subject == subject and result.attribute == attribute)
        log(f"  analyse {'ok ' if (result.subject, result.attribute) == (subject, attribute) else 'BAD'} {question} -> {result.subject!r}, {result.attribute!r}, {analyse_times[-1]:.1f}s")
    entries = ledger.entries()
    calls = len(entries)
    clean = sum(1 for e in entries if e.outcome == "ok")
    if clean == 0:
        raise RuntimeError(f"not one call succeeded ({led.failure_counts(entries)}); the model cannot be used with these settings")
    out.update({
        "read_precision": round(tp[0] / (tp[0] + tp[1]), 3) if tp[0] + tp[1] else 0.0,
        "read_recall": round(tp[0] / (tp[0] + tp[2]), 3) if tp[0] + tp[2] else 0.0,
        "analyse_accuracy": round(answers / len(analyses), 3) if analyses else 0.0,
        "clean_calls": round(clean / calls, 3) if calls else 0.0,
        "failures": led.failure_counts(entries),
        "read_seconds": {"p50": round(statistics.median(read_times), 1), "p95": round(percentile(read_times, 95), 1), "max": round(max(read_times), 1)},
        "analyse_seconds": {"p50": round(statistics.median(analyse_times), 1), "p95": round(percentile(analyse_times, 95), 1), "max": round(max(analyse_times), 1)},
    })
    out["question_estimate_seconds"] = {"p50": round(out["analyse_seconds"]["p50"] + 3 * out["read_seconds"]["p50"], 1), "p95": round(out["analyse_seconds"]["p95"] + 3 * out["read_seconds"]["p95"], 1)}
    return out


def verdict(result, thresholds):
    """Which of the PROPOSED thresholds the measurements meet. Informational: passing is not a claim of suitability."""
    return {
        "read_recall": result["read_recall"] >= thresholds["read_recall"],
        "read_precision": result["read_precision"] >= thresholds["read_precision"],
        "analyse_accuracy": result["analyse_accuracy"] >= thresholds["analyse_accuracy"],
        "clean_calls": result["clean_calls"] >= thresholds["clean_calls"],
        "question_p95_seconds": result["question_estimate_seconds"]["p95"] <= thresholds["question_p95_seconds"],
        "call_under_provider_limit": max(result["read_seconds"]["max"], result["analyse_seconds"]["max"]) < 90,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="deploy/oci/model_bench.py")
    parser.add_argument("--model", action="append", required=True, help="an Ollama model tag, as `ollama list` shows it (repeatable)")
    parser.add_argument("--address", default=os.environ.get("EBR_MODEL_ADDRESS", "172.17.0.1"), help="literal private address of the model server (the host's Docker bridge address)")
    parser.add_argument("--port", type=int, default=MODEL_PORT, help="only for tests; the deployment always uses 11434")
    parser.add_argument("--reads", type=int, default=12)
    parser.add_argument("--analyses", type=int, default=12)
    parser.add_argument("--timeout", type=float, default=90.0, help="seconds per model call (the application uses 90)")
    parser.add_argument("--out", default=None, help="write the measurements as JSON")
    parser.add_argument("--min-read-recall", dest="t_read_recall", type=float, default=PROPOSED["read_recall"])
    parser.add_argument("--min-read-precision", dest="t_read_precision", type=float, default=PROPOSED["read_precision"])
    parser.add_argument("--min-analyse-accuracy", dest="t_analyse_accuracy", type=float, default=PROPOSED["analyse_accuracy"])
    parser.add_argument("--min-clean-calls", dest="t_clean_calls", type=float, default=PROPOSED["clean_calls"])
    parser.add_argument("--max-question-p95", dest="t_question_p95_seconds", type=float, default=PROPOSED["question_p95_seconds"], help="seconds, one analysis plus three reads")
    args = parser.parse_args(argv)
    thresholds = {name: getattr(args, "t_" + name) for name in PROPOSED}
    transport = AllowListedTransport(args.address, args.port)
    reads, analyses = read_cases(args.reads), analyse_cases(args.analyses)
    results = []
    for tag in args.model:
        print(f"== {tag}  (address {transport.address}:{transport.port}, {len(reads)} passages, {len(analyses)} questions)", flush=True)
        provider = ollama.OllamaProvider(ollama.make_config(tag, num_ctx=4096, think="off"), enabled=True, timeout_seconds=args.timeout, transport=transport)
        try:
            result = run_model(provider, reads, analyses, log=lambda line: print(line, flush=True))
        except Exception as exc:  # noqa: BLE001  (a model that is not installed, or an unreachable server, is a result too)
            result = {"model": tag, "error": f"{type(exc).__name__}: {exc}"}
            print(f"  FAILED: {result['error']}")
        else:
            result["meets_proposed_thresholds"] = verdict(result, thresholds)
        results.append(result)
    print("\nSUMMARY (thresholds are a proposal, not a finding; see the module docstring)")
    print(f"{'model':42} {'first':>6} {'readP50':>8} {'readP95':>8} {'anaP50':>7} {'recall':>7} {'prec':>6} {'ana':>5} {'clean':>6} {'q p95':>7}  meets")
    for r in results:
        if "error" in r:
            print(f"{r['model']:42} ERROR {r['error'][:90]}")
            continue
        met = all(r["meets_proposed_thresholds"].values())
        print(f"{r['model']:42} {r['first_call_seconds']:>5}s {r['read_seconds']['p50']:>7}s {r['read_seconds']['p95']:>7}s {r['analyse_seconds']['p50']:>6}s {r['read_recall']:>7} {r['read_precision']:>6} "
              f"{r['analyse_accuracy']:>5} {r['clean_calls']:>6} {r['question_estimate_seconds']['p95']:>6}s  {'all thresholds' if met else 'NOT all: ' + ','.join(k for k, v in r['meets_proposed_thresholds'].items() if not v)}")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump({"thresholds": thresholds, "results": results}, handle, indent=2)
        print(f"\nwritten to {args.out}")
    return 0 if all("error" not in r for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
