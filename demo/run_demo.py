"""K1-K6 demonstration: toy world -> clean snapshot -> gold answers, written to data/demo/toy_k1_k6/.

Run from the repository root:  .venv/Scripts/python demo/run_demo.py   (.venv/bin/python on Linux or macOS)

Only existing code is used; nothing here is research functionality. The gold queries are hand-written for the fixed demo
seed (K7 question generation does not exist yet), so the script checks that the demo facts are what it expects.
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "code"))

from ebr.common import canonical  # noqa: E402
from ebr.corpus import snapshot as snapshot_mod  # noqa: E402
from ebr.gold import compute as gold  # noqa: E402
from ebr.render import plan as plan_mod  # noqa: E402
from ebr.world import generate as gen  # noqa: E402

SEED = 1001
OUT = os.path.join(ROOT, "data", "demo", "toy_k1_k6")
CONFIG = os.path.join(ROOT, "tests", "fixtures", "toy_config.json")
POOL = os.path.join(ROOT, "tests", "fixtures", "toy_pool.json")

# (question_id, qtype, answer_kind, path, anchors, what it shows)
QUERIES = (
    ("q001", "T1", "value", ("F0021",), None, "single fact stated in docs -> answer"),
    ("q002", "T1", "date", ("F0061",), None, "date answer -> answer"),
    ("q003", "T1", "entity", ("F0057",), None, "entity answer -> answer"),
    ("q004", "T4", "value", ("F0060",), None, "fact with history: current value, not 277 or 334"),
    ("q005", "T2", "value", ("F0052", "F0028"), ("F0052",), "two hops, both stated -> answer"),
    ("q006", "T3", "value", ("F0034", "F0028"), ("F0034",), "first hop not stated in any rendered source -> abstain"),
)


def load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def main():
    config = load(CONFIG)
    world = gen.generate_world(config, SEED)
    world_path, salt_path = gen.write_world(world, config, os.path.join(OUT, "world"))

    snap = snapshot_mod.build_clean_snapshot(world, plan_mod.parse_pool(load(POOL)), world_seed=SEED)
    paths = snapshot_mod.write_snapshot(snap, public_root=os.path.join(OUT, "public"), hidden_root=os.path.join(OUT, "hidden"))

    queries = [
        gold.GoldQuery(qid, qtype, kind, path, anchors if anchors is not None else path[:1])
        for qid, qtype, kind, path, anchors, _ in QUERIES
    ]
    queries.append(gold.GoldQuery("q007", "T7", None, entity_id="svc:tracking-svc", missing_attribute="pager_number"))
    records = gold.compute_all(queries, world, snap.eus)
    by_id = {q.question_id: q for q in queries}
    for record in records:
        gold.validate_gold(record, by_id[record.question_id], world, snap.eus)

    gold_path = os.path.join(OUT, "hidden", "gold_clean.jsonl")
    with open(gold_path, "wb") as handle:
        handle.write(gold.gold_jsonl_bytes(records))
    queries_path = os.path.join(OUT, "hidden", "gold_queries.json")
    with open(queries_path, "wb") as handle:
        handle.write(canonical.canonical_bytes([
            {"question_id": q.question_id, "qtype": q.qtype, "answer_kind": q.answer_kind, "path": list(q.path),
             "anchor_fact_ids": list(q.anchor_fact_ids), "entity_id": q.entity_id, "missing_attribute": q.missing_attribute}
            for q in queries
        ]))

    summary = {
        "seed": SEED, "entities": len(world.entities), "facts": len(world.facts),
        "documents": len(snap.documents), "evidence_units": len(snap.eus), "chunks": len(snap.chunks),
        "facts_not_rendered": len(snap.not_rendered), "snapshot_id": snap.snapshot_id, "gold_records": len(records),
        "gold_by_type": {t: sum(1 for r in records if r.gold_response_type == t) for t in gold.SUPPORTED_RESPONSE_TYPES},
    }
    summary_path = os.path.join(OUT, "summary.json")
    with open(summary_path, "wb") as handle:
        handle.write(canonical.canonical_bytes(summary) + b"\n")

    print(f"K1-K6 demo, seed {SEED}, output {os.path.relpath(OUT, ROOT)}")
    print(f"  world     : {summary['entities']} entities, {summary['facts']} facts")
    print(f"  render    : {summary['documents']} documents, {summary['evidence_units']} evidence units, "
          f"{summary['chunks']} chunks, {summary['facts_not_rendered']} facts not rendered")
    print(f"  snapshot  : id {snap.snapshot_id}")
    print(f"  gold      : {summary['gold_records']} records, all validated; " + ", ".join(f"{k}={v}" for k, v in summary["gold_by_type"].items()))
    notes = {q[0]: q[5] for q in QUERIES}
    notes["q007"] = "attribute the world never defines -> abstain"
    for record in records:
        values = ", ".join(str(v) for v in record.gold_values) or "-"
        slots = sum(len(alt) for alt in record.required_evidence)
        print(f"    {record.question_id}  {record.gold_response_type:<10} value={values:<14} slots={slots}  # {notes[record.question_id]}")
    print("  files     :")
    for path in sorted([world_path, salt_path, *paths.values(), gold_path, queries_path, summary_path]):
        print("    " + os.path.relpath(path, ROOT).replace(os.sep, "/"))


if __name__ == "__main__":
    main()
