"""Applying defect operations, variant snapshots and the defect manifest (S7/S8, K9 stable subset).

``apply_ops`` turns a clean render plan and an operation list into a variant plan; ``build_variant`` renders that plan with
the same K5 renderer, chunker and identity code as the clean snapshot, recomputes the K6 gold of **every** question, builds
the manifest and checks the invariants INV-D1, D3, D4, D5, D6, D7, D8, D11 and D13 plus non-target invariance (X6).

Nothing here edits a clean artifact: plans, snapshots and records are frozen, and the clean snapshot is re-hashed after the
build (INV-D8).

K5 constraint, reported rather than worked around: a K5 ``Document`` requires consecutive block keys ``#b000, #b001, ...``.
Removing a statement therefore RENUMBERS the later blocks of that document. Evidence-unit IDs do not change (they are
``eu:<fact_id>:<source>:<index>``), but the ``block_key`` of the surviving EUs of a touched document does. The closed-world
delta (INV-D3) is thus compared on the content of a block (kind, statement, template, parameters), not on its key. Defects
section 1.2 assumed stable block keys.

The assembly of a snapshot from a plan repeats the steps of ``corpus.snapshot.build_clean_snapshot`` (render, validate,
chunk, contain, identify), because K5 exposes no entry point that takes a plan. Layout of the manifest is provisional;
``generator_version`` and ``schema_version`` are not written (Reg C-3 items 4 and 5 are unresolved). ``counterfacts`` and
``signals`` are empty: the supported modes create none.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import Sequence

from ebr.common import canonical, ids
from ebr.corpus import snapshot as snap_mod
from ebr.corpus.chunker import MAX_TOKENS, chunk_text, contain_units
from ebr.defects import transforms as T
from ebr.defects.assign import MODE_TYPE, Assignment, assignment_json_bytes
from ebr.gold import compute as gold
from ebr.questions import generate as questions_mod
from ebr.render import plan as plan_mod
from ebr.render import text as text_mod
from ebr.world.generate import World, world_json_bytes

__all__ = ["Variant", "apply_ops", "build_variant", "variant_key", "manifest_json_bytes", "check_shared_assignment"]

DEFECT_VARIANT = {"missing": "C_missing", "outdated": "C_outdated", "irrelevant": "C_irrelevant", "conflicting": "C_conflict"}


def variant_key(defect_type: str, defect_seed: int) -> str:
    return f"{DEFECT_VARIANT[defect_type]}@s{defect_seed}"


@dataclass(frozen=True)
class Variant:
    snapshot: snap_mod.Snapshot
    plan: plan_mod.RenderPlan
    targets: tuple  # transforms.Target, by base_qid
    gold: tuple  # GoldRecord for every question, by base_qid
    manifest: dict


# --------------------------------------------------------------------------- operations


def apply_ops(plan: plan_mod.RenderPlan, ops: Sequence[T.Op]) -> plan_mod.RenderPlan:
    """The variant plan. Raises ``DefectError`` (INV-D6) if an op names a missing block or document, or removes a document with eu blocks."""
    documents = {d.doc_key: d for d in plan.documents}
    removed_blocks: dict = {}
    removed_docs: dict = {}
    for op in ops:
        if op.op == "remove_block":
            document = documents.get(op.doc_key)
            block = next((b for b in document.blocks if b.block_key == op.block_key), None) if document else None
            if block is None or block.kind != "eu":
                raise T.DefectError("INV-D6", str(op.block_key), f"remove_block names no statement block of {op.doc_key}")
            if op.block_key in removed_blocks:
                raise T.DefectError("INV-D6", op.block_key, "the block is removed twice")
            removed_blocks[op.block_key] = None
        elif op.op == "remove_document":
            if op.doc_key not in documents or op.doc_key in removed_docs:
                raise T.DefectError("INV-D6", op.doc_key, "remove_document names no document, or names it twice")
            removed_docs[op.doc_key] = None
        else:
            raise T.DefectError("OP_UNKNOWN", str(op.op), "only remove_block and remove_document are supported")
    out = []
    for document in plan.documents:
        kept = [b for b in document.blocks if b.block_key not in removed_blocks]
        has_statement = any(b.kind == "eu" for b in kept)
        if document.doc_key in removed_docs:
            if has_statement:
                raise T.DefectError("INV-D6", document.doc_key, "remove_document on a document that still has statement blocks (OD-16)")
            continue
        if not has_statement:
            raise T.DefectError("INV-D6", document.doc_key, "a document left without statement blocks must be removed explicitly (OD-16)")
        if len(kept) == len(document.blocks):
            out.append(document)
            continue
        renumbered = tuple(dataclasses.replace(b, block_key=f"{document.doc_key}#b{i:03d}") for i, b in enumerate(kept))
        out.append(dataclasses.replace(document, blocks=renumbered))
    return plan_mod.RenderPlan(tuple(out), plan.not_rendered)


# --------------------------------------------------------------------------- snapshot assembly


def _assemble(world: World, pool: plan_mod.Pool, plan: plan_mod.RenderPlan, key: str, max_tokens: int) -> snap_mod.Snapshot:
    facts = {f.fact_id: f for f in world.facts}
    names = {e.entity_id: e.name for e in world.entities}
    rendered_docs, eus, doc_records, chunk_records, map_records = [], [], [], [], []
    for document in plan.documents:
        rendered = text_mod.render_document(document, pool, id_salt=world.id_salt, facts=facts)
        text_mod.validate_rendered(rendered, world.facts, names)
        rendered_docs.append(rendered)
        eus.extend(rendered.eus)
        doc_records.append({"doc_id": rendered.doc_id, "source": document.source, "title": document.title,
                            "visible_date": document.visible_date, "text": rendered.text})
        spans = chunk_text(rendered.text, source=document.source, max_tokens=max_tokens)
        owners = contain_units(spans, [(u.char_start, u.char_end) for u in rendered.eus])
        header = f"{document.title} | Last updated: {document.visible_date}"
        for ordinal, span in enumerate(spans):
            body = rendered.text[span.start : span.end]
            chunk_id = ids.chunk_id(world.id_salt, rendered.doc_id, ordinal, canonical.sha256_text(body))
            chunk_records.append({"chunk_id": chunk_id, "doc_id": rendered.doc_id, "source": document.source, "header": header, "text": body})
            map_records.append({"chunk_id": chunk_id, "doc_key": document.doc_key, "ordinal": ordinal, "char_start": span.start,
                                "char_end": span.end, "eu_ids": sorted(u.eu_id for u, o in zip(rendered.eus, owners) if o == ordinal)})
    documents_bytes = canonical.canonical_jsonl_bytes(doc_records, "doc_id")
    chunks_bytes = canonical.canonical_jsonl_bytes(chunk_records, "chunk_id")
    snap_mod.check_public_files(documents_bytes, chunks_bytes)
    content, digest, snapshot_id = snap_mod.snapshot_identity(key, documents_bytes, chunks_bytes)
    files = {
        "documents.jsonl": documents_bytes, "chunks.jsonl": chunks_bytes,
        f"eu_sidecar_{key}.jsonl": canonical.canonical_jsonl_bytes([u.to_dict() for u in eus], "eu_id"),
        f"chunk_map_{key}.jsonl": canonical.canonical_jsonl_bytes(map_records, "chunk_id"),
    }
    return snap_mod.Snapshot(key, tuple(rendered_docs), tuple(eus), tuple(chunk_records), plan.not_rendered, files, content, digest, snapshot_id)


# --------------------------------------------------------------------------- the variant


def _upstream(world, questions, assignment, clean) -> tuple:
    return (canonical.sha256_hex(world_json_bytes(world)), canonical.sha256_hex(questions_mod.questions_jsonl_bytes(questions)),
            canonical.sha256_hex(assignment_json_bytes(assignment)), clean.snapshot_hash)


def build_variant(world: World, pool: plan_mod.Pool, questions: Sequence, assignment: Assignment, *, world_seed: int,
                  defect_type: str, defect_seed: int, max_tokens: int = MAX_TOKENS) -> Variant:
    """The variant snapshot, gold and manifest for ``defect_type`` under ``defect_seed``. Raises ``DefectError``."""
    if defect_type not in DEFECT_VARIANT:
        raise T.DefectError("DEFECT_TYPE_UNKNOWN", str(defect_type), f"{defect_type!r} is not a defect type")
    if defect_type not in T.SUPPORTED_DEFECT_TYPES:
        modes = sorted(m for m, t in MODE_TYPE.items() if t == defect_type)
        raise T.DefectError("DEFECT_TYPE_BLOCKED", defect_type, "no supported mode: " + "; ".join(f"{m}: {T.BLOCKED_MODES[m]}" for m in modes))
    if isinstance(defect_seed, bool) or not isinstance(defect_seed, int) or defect_seed < 0:
        raise T.DefectError("SEED_INVALID", "defect_seed", f"expected a non-negative integer, got {defect_seed!r}")
    clean_plan = plan_mod.build_clean_plan(world, pool, world_seed=world_seed)
    clean = snap_mod.build_clean_snapshot(world, pool, world_seed=world_seed, max_tokens=max_tokens)
    before = _upstream(world, questions, assignment, clean)
    queries = questions_mod.to_gold_queries(questions)
    clean_gold = {r.question_id: r for r in gold.compute_all(queries, world, clean.eus)}
    by_id = {q.base_qid: q for q in questions}
    rows = [r for r in assignment.rows if r.defect_type == defect_type]
    targets = []
    for row in rows:
        if row.base_qid not in by_id:
            raise T.DefectError("TARGET_UNKNOWN", row.base_qid, "the assignment names a question that does not exist")
        if row.mode not in T.eligible_modes(by_id[row.base_qid], clean_gold[row.base_qid]):
            raise T.DefectError("NOT_ELIGIBLE", row.base_qid, f"{row.mode} is not an eligible supported mode for this question")
        targets.append(T.plan_target(by_id[row.base_qid], row.mode, clean_gold[row.base_qid], clean.eus, clean_plan, defect_seed=defect_seed))
    all_ops = [op for t in targets for op in t.ops]
    variant_plan = apply_ops(clean_plan, all_ops)
    key = variant_key(defect_type, defect_seed)
    snapshot = _assemble(world, pool, variant_plan, key, max_tokens)
    records = gold.compute_all(queries, world, snapshot.eus)
    touched = sorted({op.doc_key for op in all_ops})
    removed = sorted(eu for t in targets for eu in t.removed_eu_ids)
    manifest = {
        "variant": DEFECT_VARIANT[defect_type], "defect_type": defect_type, "defect_seed": defect_seed,
        "clean_snapshot_sha256": clean.snapshot_hash, "assignment_sha256": canonical.sha256_hex(assignment_json_bytes(assignment)),
        "targets": [t.to_dict() for t in sorted(targets, key=lambda t: t.base_qid)], "counterfacts": [], "signals": [],
        "touched_doc_keys": touched, "added_eu_ids": [], "removed_eu_ids": removed,
    }
    variant = Variant(snapshot, variant_plan, tuple(sorted(targets, key=lambda t: t.base_qid)), tuple(records), manifest)
    validate_variant(variant, world=world, questions=questions, assignment=assignment, clean=clean, clean_plan=clean_plan,
                     clean_gold=clean_gold, defect_type=defect_type)
    if _upstream(world, questions, assignment, clean) != before:
        raise T.DefectError("INV-D8", "upstream", "an upstream artifact changed during the build")
    return variant


# --------------------------------------------------------------------------- invariants


def _content(block) -> tuple:
    return (block.kind, block.statement_ref, block.template_id, tuple(sorted(block.params.items())))


def validate_variant(variant: Variant, *, world, questions, assignment, clean, clean_plan, clean_gold, defect_type) -> None:
    """INV-D1, D3, D4, D5, D6, D7, D11, D13 and non-target invariance (X6). Raises ``DefectError`` naming the invariant."""
    by_id = {q.base_qid: q for q in questions}
    targets = {t.base_qid: t for t in variant.targets}
    expected_rows = {r.base_qid: r.mode for r in assignment.rows if r.defect_type == defect_type}
    if {q: t.mode for q, t in targets.items()} != expected_rows:
        raise T.DefectError("INV-D13", "targets", "the targets and their modes must equal the assignment rows of this defect type")
    candidate_sets = []
    for t in variant.targets:
        reserved = set(by_id[t.base_qid].reserved_fact_ids)
        if not set(t.candidate_fact_ids) <= reserved or t.chosen_fact_id not in t.candidate_fact_ids:
            raise T.DefectError("INV-D1", t.base_qid, "candidates must be reserved facts of the question and include the chosen fact")
        candidate_sets.append(set(t.candidate_fact_ids))
    for i, a in enumerate(candidate_sets):
        for b in candidate_sets[i + 1 :]:
            if a & b:
                raise T.DefectError("INV-D11", "targets", "candidate sets of two targets overlap")
    clean_eus = {u.eu_id: u for u in clean.eus}
    new_eus = {u.eu_id: u for u in variant.snapshot.eus}
    removed = {eu for t in variant.targets for eu in t.removed_eu_ids}
    # INV-D4 and D5: removed EUs are exactly the ones that disappeared, and none was added
    if not removed <= set(clean_eus) or set(new_eus) != set(clean_eus) - removed:
        raise T.DefectError("INV-D4", "sidecar", "the EUs of the variant must be the clean EUs minus the removed ones")
    if variant.manifest["removed_eu_ids"] != sorted(removed) or variant.manifest["added_eu_ids"] != []:
        raise T.DefectError("INV-D5", "manifest", "added_eu_ids and removed_eu_ids must equal the sidecar difference")
    if any(u.injected_by is not None or u.origin != "clean" for u in variant.snapshot.eus):
        raise T.DefectError("INV-D5", "sidecar", "no unit of a removal-only variant may be injected")
    for t in variant.targets:
        stated = {u.eu_id for u in clean.eus if u.fact_id == t.chosen_fact_id}
        if t.mode == "fatal" and (stated & set(new_eus) or set(t.removed_eu_ids) != stated):
            raise T.DefectError("INV-D4", t.base_qid, "a fatal target must remove every statement of the chosen fact")
    # INV-D3: closed-world delta on the plan, and untouched documents byte-identical
    touched = set(variant.manifest["touched_doc_keys"])
    clean_docs = {d.doc_key: d for d in clean_plan.documents}
    new_docs = {d.doc_key: d for d in variant.plan.documents}
    removed_keys = {op.doc_key for t in variant.targets for op in t.ops if op.op == "remove_document"}
    if set(new_docs) != set(clean_docs) - removed_keys:
        raise T.DefectError("INV-D3", "plan", "documents may disappear only through remove_document")
    removed_blocks = {(op.doc_key, op.block_key) for t in variant.targets for op in t.ops if op.op == "remove_block"}
    for doc_key, document in new_docs.items():
        original = clean_docs[doc_key]
        expected = [_content(b) for b in original.blocks if (doc_key, b.block_key) not in removed_blocks]
        if [_content(b) for b in document.blocks] != expected:
            raise T.DefectError("INV-D3", doc_key, "the blocks differ from the clean blocks by more than the removed ones")
        if doc_key not in touched and document != original:
            raise T.DefectError("INV-D3", doc_key, "an untouched document is not identical to clean")
    clean_text = {d.document.doc_key: d.text for d in clean.documents}
    new_text = {d.document.doc_key: d.text for d in variant.snapshot.documents}
    clean_chunks = {}
    for record in clean.chunks:
        clean_chunks.setdefault(record["doc_id"], []).append(record)
    new_chunks = {}
    for record in variant.snapshot.chunks:
        new_chunks.setdefault(record["doc_id"], []).append(record)
    doc_ids = {d.document.doc_key: d.doc_id for d in clean.documents}
    for doc_key in sorted(new_docs):
        if doc_key not in touched and (new_text[doc_key] != clean_text[doc_key] or new_chunks.get(doc_ids[doc_key]) != clean_chunks.get(doc_ids[doc_key])):
            raise T.DefectError("INV-D3", doc_key, "an untouched document or its chunks changed")
    # INV-D7 and X6
    gold_by_id = {r.question_id: r for r in variant.gold}
    fields = ("gold_response_type", "gold_values", "required_evidence", "corpus_answerable", "world_answerable")
    for qid in sorted(by_id):
        new, old = gold_by_id[qid], clean_gold[qid]
        if qid in targets:
            if new.gold_response_type != targets[qid].expected_gold_response_type:
                raise T.DefectError("INV-D7", qid, f"computed {new.gold_response_type}, expected {targets[qid].expected_gold_response_type}")
            if targets[qid].mode == "redundant" and (new.gold_values != old.gold_values or not new.corpus_answerable):
                raise T.DefectError("INV-D7", qid, "a redundant target must keep its answer")
        elif any(getattr(new, f) != getattr(old, f) for f in fields):
            raise T.DefectError("X6", qid, "a non-target question changed its gold")
    for r in variant.gold:
        gold.validate_gold(r, questions_mod.to_gold_queries([by_id[r.question_id]])[0], world, variant.snapshot.eus)


def check_shared_assignment(manifests: Sequence[dict]) -> None:
    """INV-D10 for a set of manifests: one assignment hash, and the two seeds of a variant name the same targets and modes."""
    if len({m["assignment_sha256"] for m in manifests}) > 1:
        raise T.DefectError("INV-D10", "manifests", "assignment_sha256 differs between manifests")
    seen: dict = {}
    for m in manifests:
        shape = [(t["base_qid"], t["mode"]) for t in m["targets"]]
        if seen.setdefault(m["variant"], shape) != shape:
            raise T.DefectError("INV-D10", m["variant"], "the two defect seeds of a variant must target the same questions with the same modes")


def manifest_json_bytes(variant: Variant) -> bytes:
    return canonical.canonical_bytes(variant.manifest)
