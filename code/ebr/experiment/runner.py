"""The retrieval experiment: build the supported benchmark population, run the policies, evaluate and write the results.

THIS IS A DETERMINISTIC-EXTRACTION EXPERIMENT, NOT AN LLM EVALUATION. No language model is called anywhere.

Population (everything comes from the existing K1-K9 code plus the question renderer):

* K4 world (the medium fixture config: many entities, near-colliding service names), K7 questions (T1, T4, T7), K5 clean snapshot
  with a small chunk limit (``max_tokens``, default 16; the Spec value is 200, see below), K6 gold, question text from
  ``questions.render``.
* The ``fatal``-eligible questions (K9), screened for page interactions and trimmed to a multiple of 5 (K8 needs 3N/5 to be an
  integer), are assigned the mode ``fatal`` by K8, split dev / heldout, and get a K9 ``C_missing`` variant per defect seed. The
  trimmed and screened-out questions stay as clean-only instances, split ``unassigned``.

Instances evaluated: the clean instance of every question, and the ``C_missing@s<seed>`` instance of every assigned question.
Not evaluated, because blocked upstream: outdated / irrelevant / conflicting defects, ``redundant``, diagnostic instances.

Chunk limit: a page of this corpus is far below 200 tokens, so with the Spec limit every page is one chunk and retrieval has no
within-page competition. The experiment therefore chunks at 16 tokens (about one statement per chunk, the page title repeated in
every chunk header). This deviates from Spec 3.6 and makes chunk statistics non-comparable with the pilot.

Every policy receives only the question text (a string). The systems are built from the public chunks, the corpus wording frames and
the question-wording phrase list; they never see gold, the evidence sidecar, the chunk-to-evidence map or the question's path.

Time is injected: this module imports no clock. Without a clock no latency is recorded; latency goes to its own file and is excluded
from the reproducibility hashes.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable, Mapping, Optional, Sequence

from ebr.common import canonical, ids
from ebr.corpus import snapshot as snap_mod
from ebr.defects import assign as assign_mod
from ebr.defects import manifest as manifest_mod
from ebr.defects import transforms as transforms_mod
from ebr.experiment import evaluate as ev
from ebr.gold import compute as gold_mod
from ebr.inventory import instances as inventory_mod
from ebr.questions import generate as questions_mod
from ebr.questions import render as render_mod
from ebr.render import plan as plan_mod
from ebr.split import split as split_mod
from ebr.systems import policies as pol
from ebr.systems.index import Index
from ebr.world.generate import World, world_json_bytes

__all__ = ["Population", "build_population", "build_systems", "run_experiment", "write_results", "POLICY_NAMES", "DEFAULT_COUNTS",
           "DEFAULT_SEEDS", "CHUNK_TOKENS", "SYSTEM_TYPE"]

POLICY_NAMES = ("bm25-k3", "hybrid-k3", "hybrid-k3-suff", "hybrid-k7-suff", "budgeted")
DEFAULT_COUNTS = {"T1": 40, "T4": 20, "T7": 20}
DEFAULT_SEEDS = {"world": 1001, "question": 7, "assignment": 4001, "split": 3001, "defect": (11, 23)}
CHUNK_TOKENS = 16
SYSTEM_TYPE = "deterministic extraction (rule-based reader); NOT an LLM evaluation"


@dataclass(frozen=True)
class Population:
    world: World
    pool: plan_mod.Pool
    wording: render_mod.QuestionTemplates
    questions: tuple
    rendered: Mapping  # base_qid -> RenderedQuestion
    clean: snap_mod.Snapshot
    variants: Mapping  # defect seed -> manifest.Variant
    assignment: object
    split: object
    cases: tuple  # evaluate.Case
    snapshots: Mapping  # snapshot_key -> Snapshot
    config: dict


def _chunk_eus(snapshot: snap_mod.Snapshot) -> dict:
    records = canonical.canonical_jsonl_loads(snapshot.files[f"chunk_map_{snapshot.snapshot_key}.jsonl"])
    return {r["chunk_id"]: tuple(r["eu_ids"]) for r in records}


def build_population(world: World, pool: plan_mod.Pool, wording: render_mod.QuestionTemplates, *, seeds: Mapping = DEFAULT_SEEDS,
                     counts: Mapping = DEFAULT_COUNTS, max_tokens: int = CHUNK_TOKENS) -> Population:
    questions = questions_mod.generate_questions(world, question_seed=seeds["question"], counts=counts)
    rendered = {r.base_qid: r for r in render_mod.render_questions(questions, world, wording, question_seed=seeds["question"])}
    clean = snap_mod.build_clean_snapshot(world, pool, world_seed=seeds["world"], max_tokens=max_tokens)
    eligibility = transforms_mod.eligibility_map(questions, world, clean.eus)
    eligible = sorted((q for q in questions if "fatal" in eligibility[q.base_qid]), key=lambda q: q.base_qid)
    # Defects 1.4: targets are planned independently, and a combination that empties a page fails loudly at application. K8 does not
    # screen for it, so candidates are taken in question order and skipped when their ops, added to the accepted ones, cannot be applied.
    clean_plan = plan_mod.build_clean_plan(world, pool, world_seed=seeds["world"])
    clean_gold_all = {r.question_id: r for r in gold_mod.compute_all(questions_mod.to_gold_queries(questions), world, clean.eus)}
    accepted, accumulated, screened = [], [], []
    for q in eligible:
        ops = list(transforms_mod.plan_target(q, "fatal", clean_gold_all[q.base_qid], clean.eus, clean_plan, defect_seed=0).ops)
        try:
            manifest_mod.apply_ops(clean_plan, accumulated + ops)
        except transforms_mod.DefectError:
            screened.append(q.base_qid)
            continue
        accepted.append(q)
        accumulated += ops
    assigned = accepted[: len(accepted) - len(accepted) % 5]
    if not assigned:
        raise ValueError("no question is fatal-eligible in groups of five; change the counts or the seeds")
    table: dict = {}
    for q in assigned:
        table[(q.qtype, "fatal")] = table.get((q.qtype, "fatal"), 0) + 1
    assignment = assign_mod.assign_defects(assigned, {q.base_qid: eligibility[q.base_qid] for q in assigned}, table, assignment_seed=seeds["assignment"])
    split = split_mod.split_questions(assigned, assignment, split_seed=seeds["split"])
    instances = {i.instance_key: i for i in inventory_mod.build_instances(assigned, assignment, split, id_salt=world.id_salt, defect_seeds=tuple(seeds["defect"]))}
    variants = {seed: manifest_mod.build_variant(world, pool, questions, assignment, world_seed=seeds["world"], defect_type="missing", defect_seed=seed,
                                                 max_tokens=max_tokens) for seed in seeds["defect"]}
    names = {e.entity_id: e.name for e in world.entities}
    facts = {f.fact_id: f for f in world.facts}
    side = dict(split.rows)
    snapshots = {"clean": clean, **{v.snapshot.snapshot_key: v.snapshot for v in variants.values()}}
    contexts = {key: (_chunk_eus(snapshot), {u.eu_id: plan_mod.render_value(facts[u.fact_id], names) for u in snapshot.eus}) for key, snapshot in snapshots.items()}

    def gold_text(record):
        if record.gold_response_type != "answer":
            return None
        value = record.gold_values[0]
        return names[value] if record.to_dict()["answer_schema"]["kind"] == "entity" else str(value)

    reader = pol.Reader({key: list(values) for key, values in pool.frames.items()})
    eu_fact = {key: {u.eu_id: (facts[u.fact_id].subject, facts[u.fact_id].attribute) for u in snapshot.eus} for key, snapshot in snapshots.items()}
    known = {key: set(pol.corpus_subjects(Index(snapshot.chunks), reader)) for key, snapshot in snapshots.items()}

    def asked(q):
        return (q.t7_entity_id, q.t7_missing_attribute) if q.qtype == "T7" else (facts[q.path[0]].subject, facts[q.path[0]].attribute)

    cases = []
    for q in questions:
        key = f"{q.base_qid}@clean"
        inst = instances.get(key)
        chunk_eus, eu_text = contexts["clean"]
        r = rendered[q.base_qid]
        cases.append(ev.Case(key, inst.instance_id if inst else ids.instance_id(world.id_salt, key), q.base_qid, q.qtype, "clean",
                             side.get(q.base_qid, "unassigned"), q.base_qid in side, clean_gold_all[q.base_qid], gold_text(clean_gold_all[q.base_qid]),
                             "clean", chunk_eus, eu_text, r.text, r.template_id, r.text_sha256, asked(q), eu_fact["clean"],
                             names[asked(q)[0]], names[asked(q)[0]] in known["clean"]))
    for seed, variant in sorted(variants.items()):
        variant_gold = {r.question_id: r for r in variant.gold}
        chunk_eus, eu_text = contexts[variant.snapshot.snapshot_key]
        for target in variant.targets:
            q = next(x for x in questions if x.base_qid == target.base_qid)
            inst = instances[f"{q.base_qid}@C_missing@s{seed}"]
            record = variant_gold[q.base_qid]
            r = rendered[q.base_qid]
            cases.append(ev.Case(inst.instance_key, inst.instance_id, q.base_qid, q.qtype, f"missing@s{seed}", inst.split, True, record, gold_text(record),
                                 variant.snapshot.snapshot_key, chunk_eus, eu_text, r.text, r.template_id, r.text_sha256, asked(q),
                                 eu_fact[variant.snapshot.snapshot_key], names[asked(q)[0]], names[asked(q)[0]] in known[variant.snapshot.snapshot_key]))
    config = {
        "system_type": SYSTEM_TYPE,
        "seeds": {k: list(v) if isinstance(v, tuple) else v for k, v in seeds.items()}, "counts": dict(counts), "chunk_limit_tokens": max_tokens,
        "chunk_limit_note": "Spec 3.6 says 200; a small limit is used so pages span several chunks (non-comparable with the pilot)",
        "assigned_questions": [q.base_qid for q in assigned], "screened_out_page_interaction": screened,
        "clean_only_questions": sorted(q.base_qid for q in questions if q.base_qid not in side),
        "retrieval": {"bm25": "ebr.questions.bm25_min k1=1.2 b=0.75 over alphanumeric-normalised text", "dense_stand_in": "character-trigram Dice",
                      "fusion": "RRF k=60, top-50 per leg", "reranker": None},
        "policies": {"bm25-k3": {"mode": "bm25", "k": 3, "abstains": "only if nothing extracted or nothing relates to the question"},
                     "hybrid-k3": {"mode": "hybrid", "k": 3, "abstains": "only if nothing extracted or nothing relates to the question"},
                     "hybrid-k3-suff": {"mode": "hybrid", "k": 3, "calls": 1, "abstains": "sufficiency rule shared with budgeted"},
                     "hybrid-k7-suff": {"mode": "hybrid", "k": 7, "calls": 1, "abstains": "sufficiency rule shared with budgeted"},
                     "budgeted": {"mode": "hybrid", "schedule_k": [1, 3, 7], "last_round_query": "analysed '<subject> <attribute phrase>'"}},
        "policy_inputs": "the question text only; public chunks; corpus wording frames; attribute cue lexicon; entity names observed in the corpus",
        "cost_proxy": f"{pol.COST_PER_CALL} * retrieval calls + whitespace tokens of returned chunks",
        "question_wording_sha256": canonical.sha256_canonical({"phrases": dict(wording.phrases), "templates": {k: list(v) for k, v in wording.templates.items()}}),
    }
    return Population(world, pool, wording, tuple(questions), rendered, clean, variants, assignment, split, tuple(cases), snapshots, config)


def build_systems(chunks: Sequence[dict], frames: Mapping, lexicon: Mapping, names: Sequence[str] = ()) -> dict:
    """All policies over PUBLIC data only: chunk records, wording frames, the attribute cue lexicon. Subjects come from the corpus."""
    index = Index(chunks)
    reader = pol.Reader(frames)
    analyzer = pol.QueryAnalyzer(lexicon, tuple(pol.corpus_subjects(index, reader)) + tuple(names))
    return {"bm25-k3": pol.BM25Policy(index, reader, analyzer, 3), "hybrid-k3": pol.HybridPolicy(index, reader, analyzer, 3),
            "hybrid-k3-suff": pol.SufficiencySingleShot(index, reader, analyzer, 3), "hybrid-k7-suff": pol.SufficiencySingleShot(index, reader, analyzer, 7),
            "budgeted": pol.BudgetedPolicy(index, reader, analyzer, (1, 3, 7))}


def _call_dict(call: pol.RetrievalCall) -> dict:
    return {"query": call.query, "k": call.k, "mode": call.mode, "source": call.source,
            "results": [{"chunk_id": h.chunk_id, "rank": h.rank, "score_bm25": h.bm25, "score_dice": h.dice, "score_rrf": h.rrf} for h in call.hits]}


def run_experiment(population: Population, lexicon: Mapping, policy_names: Sequence[str] = POLICY_NAMES, *, clock: Optional[Callable[[], int]] = None) -> dict:
    """Runs every policy on every case with the question text as the only input. Returns the artifacts as Python objects."""
    for name in policy_names:
        if name not in POLICY_NAMES:
            raise ValueError(f"unknown policy {name!r}; expected one of {list(POLICY_NAMES)}")
    frames = {key: list(values) for key, values in population.pool.frames.items()}
    systems = {key: build_systems(snapshot.chunks, frames, lexicon) for key, snapshot in population.snapshots.items()}
    indexes = {key: s["hybrid-k3"].index.index_hash for key, s in systems.items()}
    events, responses, evals, timing = [], [], [], []
    for case in population.cases:
        for name in policy_names:
            policy = systems[case.snapshot_key][name]
            start = clock() if clock else None
            output = policy.run(case.query)
            elapsed = clock() - start if clock else None
            row = ev.evaluate_run(case, output)
            run_id = row["run_id"]
            analysis = {"subject": output.analysis.subject, "attribute": output.analysis.attribute}
            events.append({"run_id": run_id, "instance_id": case.instance_id, "policy": name, "query": output.query, "analysis": analysis,
                           "retrieval": [_call_dict(c) for c in output.calls], "decisions": list(output.decisions)})
            responses.append({"run_id": run_id, "instance_id": case.instance_id, "policy": name, "response_type": output.response_type,
                              "answer_text": output.answer_text, "final_values": list(output.final_values),
                              "claims": [{"text": t, "citations": list(c)} for t, c in output.claims],
                              "answer_confidence_permille": output.answer_confidence_permille, "n_ret": output.n_ret,
                              "tokens_read": output.tokens_read, "cost_proxy": output.cost_proxy})
            evals.append(row)
            if clock:
                timing.append({"run_id": run_id, "policy": name, "latency_ns": elapsed})
    return {"events": events, "responses": responses, "eval": evals, "timing": timing, "summary": ev.summarise(evals, policy_names),
            "indexes": dict(sorted(indexes.items()))}


def _latency(timing: Sequence[dict]) -> dict:
    out = {}
    for policy in sorted({t["policy"] for t in timing}):
        values = sorted(t["latency_ns"] for t in timing if t["policy"] == policy)
        n = len(values)
        out[policy] = {"runs": n, "mean_ns": sum(values) // n, "p95_ns": values[(95 * n + 99) // 100 - 1], "max_ns": values[-1]}
    return out


def write_results(population: Population, result: dict, directory: str) -> dict:
    """Writes the artifacts and returns ``{file name: sha256}`` of the deterministic ones. ``timing.json`` is excluded from the hashes."""
    os.makedirs(directory, exist_ok=True)
    instances = [{"instance_id": c.instance_id, "instance_key": c.instance_key, "base_qid": c.base_qid, "qtype": c.qtype, "condition": c.condition,
                  "split": c.split, "paired_target": c.paired_target, "snapshot_key": c.snapshot_key, "gold_type": c.gold.gold_response_type,
                  "gold_values": list(c.gold.gold_values), "gold_text": c.gold_text, "query": c.query, "template_id": c.template_id,
                  "query_sha256": c.text_sha256, "gold_required_evidence": [[list(slot) for slot in alt] for alt in c.gold.required_evidence]}
                 for c in population.cases]
    files = {
        "config.json": canonical.canonical_bytes(population.config),
        "instances.jsonl": canonical.canonical_jsonl_bytes(instances, "instance_id"),
        "events.jsonl": canonical.canonical_jsonl_bytes(result["events"], "run_id"),
        "responses.jsonl": canonical.canonical_jsonl_bytes(result["responses"], "run_id"),
        "eval.jsonl": canonical.canonical_jsonl_bytes(result["eval"], "run_id"),
        "summary.json": canonical.canonical_bytes({"system_type": SYSTEM_TYPE, "policies": result["summary"]}),
    }
    hashes = {name: canonical.sha256_hex(data) for name, data in files.items()}
    manifest = {
        "system_type": SYSTEM_TYPE, "artifacts": hashes, "index_hashes": result["indexes"],
        "snapshot_ids": {key: s.snapshot_id for key, s in sorted(population.snapshots.items())},
        "world_sha256": canonical.sha256_hex(world_json_bytes(population.world)),
        "assignment_sha256": canonical.sha256_hex(assign_mod.assignment_json_bytes(population.assignment)),
        "splits_sha256": canonical.sha256_hex(split_mod.splits_json_bytes(population.split)),
        "runs": len(result["eval"]), "instances": len(population.cases),
    }
    files["manifest.json"] = canonical.canonical_bytes(manifest)
    for name, data in files.items():
        with open(os.path.join(directory, name), "wb") as handle:
            handle.write(data)
    if result["timing"]:
        timing = {"note": "wall-clock latency of the deterministic policies; not reproducible and excluded from the manifest hashes",
                  "per_policy": _latency(result["timing"]), "runs": result["timing"]}
        with open(os.path.join(directory, "timing.json"), "wb") as handle:
            handle.write(canonical.canonical_bytes(timing))
    return hashes
