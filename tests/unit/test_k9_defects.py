"""K9 tests: defect transforms (ebr.defects.transforms) and variants / manifests (ebr.defects.manifest), supported subset.

Supported: the ``missing`` defect (modes ``fatal`` and ``redundant``). Blocked and pinned as refused: ``outdated``,
``irrelevant`` and ``conflicting`` (every mode that adds a statement; see ``BLOCKED_MODES``).

  T-U16   fatal: every statement of the chosen fact is removed (restatements included), documents left empty are removed, gold abstain.
  T-U17   redundant: a proper subset of a multi-unit slot is removed, the alternative survives, the value is unchanged.
  T-U18   blocked modes (both_present, signalled, silent): refused with the reason, never approximated.
  T-U19   blocked mode near_miss.   T-U20  blocked modes resolvable / genuine.
  T-U21   apply and closed-world delta: a clean application passes; each tamper is detected with its invariant ID.
  T-I10   the assignment is shared across the two defect seeds (INV-D10) and variants do not depend on each other (INV-D12).
  T-I11   candidate sets of the targets are pairwise disjoint (INV-D11) and inside the reserved facts (INV-D1).
  T-I12   defect isolation: INV-D3 to D8 and X6; the clean snapshot and upstream artifacts are unchanged.
  T-U6    every stream key opened is in the catalogue.   T-I1  determinism.   T-I19  invalid cases.

Eligibility is computed by ``eligibility_map`` from the clean gold; the K5 clean corpus states every fact once, so no
question is redundant-eligible there, and the redundant cases use hand-built sidecars (clones of real units) as in the K6 tests.
"""

import ast
import dataclasses
import glob
import hashlib
import json
import os
import re

import pytest

from ebr.common import rng
from ebr.corpus import snapshot as S
from ebr.defects import assign as A
from ebr.defects import manifest as M
from ebr.defects import transforms as T
from ebr.gold import compute as G
from ebr.questions import generate as Q
from ebr.render import plan as P
from ebr.world import generate as g
from ebr.world import schema as s

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SEED = 1001


def load(name):
    with open(os.path.join(REPO, "tests", "fixtures", name), encoding="utf-8") as handle:
        return json.load(handle)


class Flow:
    """World, pool, K7 questions, clean snapshot, eligibility and a fatal-only K8 assignment over the eligible questions."""

    def __init__(self, question_seed=7, counts=None):
        self.world = g.generate_world(load("toy_config.json"), SEED)
        self.pool = P.parse_pool(load("toy_pool.json"))
        self.questions = Q.generate_questions(self.world, question_seed=question_seed, counts=counts or {"T1": 6, "T4": 4, "T7": 2}, max_service_share=None)
        self.clean = S.build_clean_snapshot(self.world, self.pool, world_seed=SEED)
        self.plan = P.build_clean_plan(self.world, self.pool, world_seed=SEED)
        self.eligibility = T.eligibility_map(self.questions, self.world, self.clean.eus)
        chosen = [q for q in self.questions if "fatal" in self.eligibility[q.base_qid]]
        table = {}
        for q in chosen:
            table[(q.qtype, "fatal")] = table.get((q.qtype, "fatal"), 0) + 1
        self.assignment = A.assign_defects(chosen, {q.base_qid: self.eligibility[q.base_qid] for q in chosen}, table, assignment_seed=4001)

    def variant(self, seed=11, defect_type="missing"):
        return M.build_variant(self.world, self.pool, self.questions, self.assignment, world_seed=SEED, defect_type=defect_type, defect_seed=seed)


def raises(code, fn, *args, **kwargs):
    with pytest.raises(T.DefectError) as info:
        fn(*args, **kwargs)
    assert info.value.code == code, info.value
    return info.value


def clean_record(flow, qid):
    queries = {x.question_id: x for x in Q.to_gold_queries(flow.questions)}
    return G.compute_gold(queries[qid], flow.world, flow.clean.eus)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def clone(template, fact, *, doc_key=None, block_key=None, index=0, role="current", slot=True):
    return dataclasses.replace(
        template, eu_id=f"eu:{fact.fact_id}:docs:{index}", fact_id=fact.fact_id, statement_ref=fact.fact_id,
        asserted_value=s.TypedValue(fact.value.t, fact.value.v), role=role, slot_eligible=slot,
        doc_key=doc_key or template.doc_key, block_key=block_key or template.block_key,
    )


def restated_case(flow):
    """The first eligible question, with a restatement of its fact added to the sidecar (a slot of two units)."""
    qid = next(q for q, modes in sorted(flow.eligibility.items()) if "fatal" in modes)
    question = next(q for q in flow.questions if q.base_qid == qid)
    fact = next(f for f in flow.world.facts if f.fact_id == question.path[0])
    original = next(u for u in flow.clean.eus if u.fact_id == fact.fact_id)
    other_doc = next(d for d in flow.plan.documents if d.doc_key != original.doc_key)
    extra = clone(original, fact, doc_key=other_doc.doc_key, block_key=other_doc.blocks[2].block_key, index=1, role="restatement")
    eus = tuple(flow.clean.eus) + (extra,)
    record = G.compute_gold(Q.to_gold_queries([question])[0], flow.world, eus)
    return question, fact, original, extra, eus, record


# --------------------------------------------------------------------------- eligibility


@pytest.mark.vp("T-U16")
def test_T_U16_eligibility_is_computed_from_the_clean_gold_and_the_reserved_slots():
    flow = Flow()
    stated = {u.fact_id for u in flow.clean.eus}
    for q in flow.questions:
        modes = flow.eligibility[q.base_qid]
        if q.qtype == "T7":
            assert modes == ()  # no required evidence to remove
        elif q.path[0] in stated:
            assert modes == ("fatal",)  # redundant needs a slot of at least two units; K5 states each fact once
        else:
            assert modes == ()  # the clean corpus cannot answer it, so there is nothing to remove
    assert any(modes for modes in flow.eligibility.values())
    assert not set().union(*[set(m) for m in flow.eligibility.values()]) & set(T.BLOCKED_MODES)


@pytest.mark.vp("T-U17")
def test_T_U17_a_slot_of_two_units_makes_a_question_redundant_eligible_too():
    flow = Flow()
    question, fact, original, extra, eus, record = restated_case(flow)
    assert len(record.required_evidence[0][0]) == 2
    assert T.eligible_modes(question, record) == ("fatal", "redundant")
    assert T.candidates(question, "redundant", record) == (fact.fact_id,)
    # not reserved facts are never candidates
    unreserved = dataclasses.replace(question, reserved_fact_ids=())
    assert T.eligible_modes(unreserved, record) == ()


@pytest.mark.vp("T-U19")
def test_T_U19_near_miss_is_blocked_and_never_listed_as_eligible():
    flow = Flow()
    record = clean_record(flow, flow.questions[0].base_qid)
    err = raises("MODE_BLOCKED", T.candidates, flow.questions[0], "near_miss", record)
    assert "question text" in err.message and "near_miss" in T.BLOCKED_MODES


@pytest.mark.vp("T-U18")
@pytest.mark.parametrize("mode", ["both_present", "outdated_only_signalled", "outdated_only_silent"])
def test_T_U18_outdated_modes_are_blocked_with_their_reason(mode):
    flow = Flow()
    record = clean_record(flow, flow.questions[0].base_qid)
    err = raises("MODE_BLOCKED", T.candidates, flow.questions[0], mode, record)
    assert err.message == T.BLOCKED_MODES[mode]
    raises("MODE_BLOCKED", T.plan_target, flow.questions[0], mode, record, flow.clean.eus, flow.plan, defect_seed=11)


@pytest.mark.vp("T-U20")
@pytest.mark.parametrize("mode", ["resolvable", "genuine"])
def test_T_U20_conflicting_modes_are_blocked_and_unknown_modes_are_refused(mode):
    flow = Flow()
    record = clean_record(flow, flow.questions[0].base_qid)
    raises("MODE_BLOCKED", T.candidates, flow.questions[0], mode, record)
    raises("MODE_UNKNOWN", T.candidates, flow.questions[0], "made_up", record)
    assert set(T.BLOCKED_MODES) | set(T.SUPPORTED_MODES) == set(A.MODES) and not set(T.BLOCKED_MODES) & set(T.SUPPORTED_MODES)


@pytest.mark.vp("T-U18")
def test_T_U18_unsupported_defect_types_are_refused_with_every_blocked_mode_named():
    flow = Flow()
    for defect_type, modes in (("outdated", ["both_present", "outdated_only_signalled", "outdated_only_silent"]), ("irrelevant", ["near_miss"]),
                               ("conflicting", ["genuine", "resolvable"])):
        err = raises("DEFECT_TYPE_BLOCKED", flow.variant, 11, defect_type)
        assert all(m in err.message for m in modes)
    raises("DEFECT_TYPE_UNKNOWN", flow.variant, 11, "made_up")


# --------------------------------------------------------------------------- T-U16: fatal


@pytest.mark.vp("T-U16")
def test_T_U16_fatal_removes_every_statement_of_the_chosen_fact_including_an_unlisted_restatement():
    flow = Flow()
    question, fact, original, extra, eus, record = restated_case(flow)
    target = T.plan_target(question, "fatal", record, eus, flow.plan, defect_seed=11)
    assert target.chosen_fact_id == fact.fact_id and target.expected_gold_response_type == "abstain"
    assert sorted(target.removed_eu_ids) == sorted([original.eu_id, extra.eu_id])  # both statements, not only the one in E*
    blocks = {(op.doc_key, op.block_key) for op in target.ops if op.op == "remove_block"}
    assert blocks == {(original.doc_key, original.block_key), (extra.doc_key, extra.block_key)}
    assert target.stream_keys == (f"defect/fatal/{question.base_qid}/choice",) and target.mode == "fatal" and target.defect_type == "missing"


@pytest.mark.vp("T-U16")
def test_T_U16_a_variant_has_no_statement_of_the_chosen_facts_and_gold_abstains_for_every_target():
    flow = Flow()
    variant = flow.variant()
    assert len(variant.targets) == len(flow.assignment.rows) >= 2
    states = {u.fact_id for u in variant.snapshot.eus}
    gold_by_id = {r.question_id: r for r in variant.gold}
    for target in variant.targets:
        assert target.chosen_fact_id not in states
        record = gold_by_id[target.base_qid]
        assert (record.gold_response_type, record.corpus_answerable, record.world_answerable) == ("abstain", False, True)
        assert record.gold_values == () and record.required_evidence == ()
        clean_ids = {u.eu_id for u in flow.clean.eus if u.fact_id == target.chosen_fact_id}
        assert set(target.removed_eu_ids) == clean_ids


@pytest.mark.vp("T-U16")
def test_T_U16_a_document_left_without_a_statement_is_removed_and_others_keep_theirs():
    flow = Flow()
    question, fact, original, extra, eus, record = restated_case(flow)
    target = T.plan_target(question, "fatal", record, eus, flow.plan, defect_seed=11)
    removed_docs = [op.doc_key for op in target.ops if op.op == "remove_document"]
    for document in flow.plan.documents:
        removed = {op.block_key for op in target.ops if op.op == "remove_block" and op.doc_key == document.doc_key}
        remaining = [b for b in document.blocks if b.kind == "eu" and b.block_key not in removed]
        if removed and not remaining:
            assert document.doc_key in removed_docs
        else:
            assert document.doc_key not in removed_docs


@pytest.mark.vp("T-U16")
def test_T_U16_a_one_statement_page_is_removed_with_its_statement_and_the_variant_has_one_page_fewer():
    flow = Flow()
    fact = next(f for f in flow.world.facts if f.attribute == "oncall_rotation" and f.valid_to is None)
    page = next(d for d in flow.plan.documents if d.doc_key.startswith("docs:team-page:") and fact.subject.split(":", 1)[1] in d.doc_key)
    assert sum(b.kind == "eu" for b in page.blocks) == 1
    stub = Q.Question("q050", "T1", fact.fact_id, "value", None, (fact.fact_id,), (fact.fact_id,), (fact.fact_id,), (), (fact.subject,), True, None, None)
    record = G.compute_gold(Q.to_gold_queries([stub])[0], flow.world, flow.clean.eus)
    target = T.plan_target(stub, "fatal", record, flow.clean.eus, flow.plan, defect_seed=3)
    assert Op_kinds(target) == ["remove_block", "remove_document"] and target.ops[1].doc_key == page.doc_key
    questions = list(flow.questions) + [stub]
    assignment = A.assign_defects([stub], {"q050": ("fatal",)}, {("T1", "fatal"): 1}, assignment_seed=1)
    variant = M.build_variant(flow.world, flow.pool, questions, assignment, world_seed=SEED, defect_type="missing", defect_seed=3)
    assert len(variant.snapshot.documents) == len(flow.clean.documents) - 1
    assert page.doc_key not in {d.document.doc_key for d in variant.snapshot.documents}
    assert variant.manifest["touched_doc_keys"] == [page.doc_key]
    gold_q50 = next(r for r in variant.gold if r.question_id == "q050")
    assert (gold_q50.gold_response_type, gold_q50.corpus_answerable) == ("abstain", False)


def Op_kinds(target):
    return [op.op for op in target.ops]


# --------------------------------------------------------------------------- T-U17: redundant


@pytest.mark.vp("T-U17")
def test_T_U17_redundant_removes_a_proper_subset_the_alternative_survives_and_the_value_is_unchanged():
    flow = Flow()
    question, fact, original, extra, eus, record = restated_case(flow)
    seen = set()
    for seed in range(12):
        target = T.plan_target(question, "redundant", record, eus, flow.plan, defect_seed=seed)
        assert len(target.removed_eu_ids) == 1 and set(target.removed_eu_ids) < {original.eu_id, extra.eu_id}
        assert target.expected_gold_response_type == "answer" and Op_kinds(target) == ["remove_block"]
        seen.add(target.removed_eu_ids)
        left = tuple(u for u in eus if u.eu_id not in target.removed_eu_ids)
        after = G.compute_gold(Q.to_gold_queries([question])[0], flow.world, left)
        assert after.gold_response_type == "answer" and after.gold_values == record.gold_values
        assert set(after.required_evidence[0][0]) < set(record.required_evidence[0][0])  # E* strictly smaller
    assert len(seen) == 2  # the seed decides which unit stays


@pytest.mark.vp("T-U17")
def test_T_U17_redundant_needs_a_reserved_fact_with_two_units_and_a_hand_built_plan_cannot_realise_it():
    flow = Flow()
    qid = next(q for q, m in flow.eligibility.items() if m)
    question = next(q for q in flow.questions if q.base_qid == qid)
    raises("NOT_ELIGIBLE", T.plan_target, question, "redundant", clean_record(flow, qid), flow.clean.eus, flow.plan, defect_seed=1)
    q2, fact, original, extra, eus, record = restated_case(flow)
    target = T.plan_target(q2, "redundant", record, eus, flow.plan, defect_seed=1)
    # the K5 plan states a fact once, so the restatement block does not exist in it: applying the ops is refused
    removing_extra = T.Op("remove_block", extra.doc_key, "docs:svc-page:nope#b009")
    raises("INV-D6", M.apply_ops, flow.plan, [removing_extra])
    assert target.ops


# --------------------------------------------------------------------------- T-U21: apply and tamper


def checked(flow, variant, **over):
    kwargs = dict(world=flow.world, questions=flow.questions, assignment=flow.assignment, clean=flow.clean, clean_plan=flow.plan,
                  clean_gold={r.question_id: r for r in G.compute_all(Q.to_gold_queries(flow.questions), flow.world, flow.clean.eus)},
                  defect_type="missing")
    kwargs.update(over)
    return M.validate_variant(variant, **kwargs)


@pytest.mark.vp("T-U21")
def test_T_U21_a_clean_application_passes_and_each_tamper_is_detected_with_its_invariant():
    flow = Flow()
    variant = flow.variant()
    checked(flow, variant)
    # (a) silently edit an unrelated block of a touched document
    docs = list(variant.plan.documents)
    edited = next(d for d in docs if d.doc_key in variant.manifest["touched_doc_keys"])
    blocks = list(edited.blocks)
    blocks[2] = dataclasses.replace(blocks[2], params={**blocks[2].params, "value": "tampered"})
    tampered = dataclasses.replace(variant, plan=P.RenderPlan(tuple(dataclasses.replace(d, blocks=tuple(blocks)) if d is edited else d for d in docs), variant.plan.not_rendered))
    raises("INV-D3", checked, flow, tampered)
    # (a') edit an untouched document
    untouched = next(d for d in docs if d.doc_key not in variant.manifest["touched_doc_keys"])
    ublocks = list(untouched.blocks)
    ublocks[2] = dataclasses.replace(ublocks[2], params={**ublocks[2].params, "value": "tampered"})
    raises("INV-D3", checked, flow, dataclasses.replace(variant, plan=P.RenderPlan(tuple(dataclasses.replace(d, blocks=tuple(ublocks)) if d is untouched else d for d in docs), variant.plan.not_rendered)))
    # (b) drop one op's effect: the clean sidecar is presented although the manifest lists removals
    raises("INV-D4", checked, flow, dataclasses.replace(variant, snapshot=flow.clean))
    # (c) add an unlisted EU
    extra = dataclasses.replace(variant.snapshot.eus[0], eu_id="eu:F0099:docs:0", fact_id="F0099", statement_ref="F0099")
    raises("INV-D4", checked, flow, dataclasses.replace(variant, snapshot=dataclasses.replace(variant.snapshot, eus=variant.snapshot.eus + (extra,))))
    # manifest provenance
    raises("INV-D5", checked, flow, dataclasses.replace(variant, manifest={**variant.manifest, "added_eu_ids": ["eu:F0001:docs:0"]}))
    raises("INV-D5", checked, flow, dataclasses.replace(variant, manifest={**variant.manifest, "removed_eu_ids": []}))
    injected = dataclasses.replace(variant.snapshot.eus[0], injected_by="C_missing@s11:q001:0", origin="injected")
    raises("INV-D5", checked, flow, dataclasses.replace(variant, snapshot=dataclasses.replace(variant.snapshot, eus=(injected,) + variant.snapshot.eus[1:])))


@pytest.mark.vp("T-U21")
def test_T_U21_apply_ops_rejects_operations_that_name_nothing_or_leave_a_page_empty():
    flow = Flow()
    doc = flow.plan.documents[0]
    statement = doc.blocks[2].block_key
    raises("INV-D6", M.apply_ops, flow.plan, [T.Op("remove_block", doc.doc_key, "docs:svc-page:nope#b002")])
    raises("INV-D6", M.apply_ops, flow.plan, [T.Op("remove_block", "docs:svc-page:nope", statement)])
    raises("INV-D6", M.apply_ops, flow.plan, [T.Op("remove_block", doc.doc_key, doc.blocks[0].block_key)])  # a header is not removable
    raises("INV-D6", M.apply_ops, flow.plan, [T.Op("remove_block", doc.doc_key, statement)] * 2)
    raises("INV-D6", M.apply_ops, flow.plan, [T.Op("remove_document", "docs:svc-page:nope", None)])
    raises("INV-D6", M.apply_ops, flow.plan, [T.Op("remove_document", doc.doc_key, None)] * 2)
    raises("INV-D6", M.apply_ops, flow.plan, [T.Op("remove_document", doc.doc_key, None)])  # still has statements (OD-16)
    everything = [T.Op("remove_block", doc.doc_key, b.block_key) for b in doc.blocks if b.kind == "eu"]
    raises("INV-D6", M.apply_ops, flow.plan, everything)  # emptied but not removed
    raises("OP_UNKNOWN", M.apply_ops, flow.plan, [T.Op("add_block", doc.doc_key, statement)])
    out = M.apply_ops(flow.plan, everything + [T.Op("remove_document", doc.doc_key, None)])
    assert [d.doc_key for d in out.documents] == [d.doc_key for d in flow.plan.documents[1:]]
    assert flow.plan.documents[0] is doc  # the clean plan is not edited


@pytest.mark.vp("T-U21")
def test_T_U21_removal_renumbers_the_later_blocks_but_keeps_eu_ids_and_other_content():
    flow = Flow()
    doc = next(d for d in flow.plan.documents if sum(b.kind == "eu" for b in d.blocks) >= 3)
    victim = doc.blocks[3]
    out = M.apply_ops(flow.plan, [T.Op("remove_block", doc.doc_key, victim.block_key)])
    new = next(d for d in out.documents if d.doc_key == doc.doc_key)
    assert [b.block_key for b in new.blocks] == [f"{doc.doc_key}#b{i:03d}" for i in range(len(doc.blocks) - 1)]
    assert [(b.statement_ref, b.template_id, b.params) for b in new.blocks] == [(b.statement_ref, b.template_id, b.params) for b in doc.blocks if b is not victim]
    assert [d for d in out.documents if d.doc_key != doc.doc_key] == [d for d in flow.plan.documents if d.doc_key != doc.doc_key]


# --------------------------------------------------------------------------- T-I12, T-I11, T-I10


@pytest.mark.vp("T-I12")
def test_T_I12_untouched_documents_chunks_and_non_target_gold_are_identical_to_clean():
    flow = Flow()
    variant = flow.variant()
    touched = set(variant.manifest["touched_doc_keys"])
    clean_text = {d.document.doc_key: d.text for d in flow.clean.documents}
    new_text = {d.document.doc_key: d.text for d in variant.snapshot.documents}
    assert touched and any(k not in touched for k in new_text)
    for key in new_text:
        if key not in touched:
            assert new_text[key] == clean_text[key]
    clean_chunk_ids = {c["chunk_id"] for c in flow.clean.chunks}
    untouched_ids = {d.doc_id for d in variant.snapshot.documents if d.document.doc_key not in touched}
    assert {c["chunk_id"] for c in variant.snapshot.chunks if c["doc_id"] in untouched_ids} <= clean_chunk_ids
    clean_gold = {r.question_id: r for r in G.compute_all(Q.to_gold_queries(flow.questions), flow.world, flow.clean.eus)}
    targets = {t.base_qid for t in variant.targets}
    non_targets = [r for r in variant.gold if r.question_id not in targets]
    assert non_targets and all(
        (r.gold_response_type, r.gold_values, r.required_evidence, r.corpus_answerable) ==
        (clean_gold[r.question_id].gold_response_type, clean_gold[r.question_id].gold_values, clean_gold[r.question_id].required_evidence, clean_gold[r.question_id].corpus_answerable)
        for r in non_targets)
    assert len(variant.gold) == len(flow.questions)


@pytest.mark.vp("T-I12")
def test_T_I12_the_clean_snapshot_and_all_upstream_artifacts_are_unchanged_by_building_variants():
    flow = Flow()
    before = (sha(g.world_json_bytes(flow.world)), sha(Q.questions_jsonl_bytes(flow.questions)), sha(A.assignment_json_bytes(flow.assignment)),
              {k: sha(v) for k, v in flow.clean.files.items()}, flow.plan)
    flow.variant(11)
    flow.variant(23)
    rebuilt = S.build_clean_snapshot(flow.world, flow.pool, world_seed=SEED)
    after = (sha(g.world_json_bytes(flow.world)), sha(Q.questions_jsonl_bytes(flow.questions)), sha(A.assignment_json_bytes(flow.assignment)),
             {k: sha(v) for k, v in flow.clean.files.items()}, flow.plan)
    assert before == after
    assert {k: sha(v) for k, v in rebuilt.files.items()} == before[3] and rebuilt.snapshot_id == flow.clean.snapshot_id


@pytest.mark.vp("T-I12")
def test_T_I12_a_non_target_that_shares_a_target_fact_is_a_side_effect_and_fails_the_build():
    flow = Flow()
    target_qid = flow.assignment.rows[0].base_qid
    target_q = next(q for q in flow.questions if q.base_qid == target_qid)
    twin = dataclasses.replace(next(q for q in flow.questions if q.base_qid != target_qid and q.qtype == "T1"), path=target_q.path,
                               anchor_fact_ids=target_q.path, reserved_fact_ids=(), answer_kind=target_q.answer_kind, unit=target_q.unit)
    questions = [twin if q.base_qid == twin.base_qid else q for q in flow.questions]
    err = raises("X6", M.build_variant, flow.world, flow.pool, questions, flow.assignment, world_seed=SEED, defect_type="missing", defect_seed=11)
    assert err.where == twin.base_qid


@pytest.mark.vp("T-I11")
def test_T_I11_candidate_sets_are_pairwise_disjoint_reserved_facts_and_overlap_is_detected():
    flow = Flow()
    variant = flow.variant()
    seen = []
    by_id = {q.base_qid: q for q in flow.questions}
    for t in variant.targets:
        assert set(t.candidate_fact_ids) <= set(by_id[t.base_qid].reserved_fact_ids)
        assert not set(t.candidate_fact_ids) & set(seen)
        seen.extend(t.candidate_fact_ids)
    a, b = variant.targets[0], variant.targets[1]
    overlapping = tuple(dataclasses.replace(t, candidate_fact_ids=a.candidate_fact_ids, chosen_fact_id=a.chosen_fact_id) if t is b else t for t in variant.targets)
    questions = [dataclasses.replace(q, reserved_fact_ids=q.reserved_fact_ids + a.candidate_fact_ids) if q.base_qid == b.base_qid else q for q in flow.questions]
    raises("INV-D11", checked, flow, dataclasses.replace(variant, targets=overlapping), questions=questions)
    outside = tuple(dataclasses.replace(t, candidate_fact_ids=("F0001",)) if t is a else t for t in variant.targets)
    raises("INV-D1", checked, flow, dataclasses.replace(variant, targets=outside))
    raises("INV-D1", checked, flow, dataclasses.replace(variant, targets=tuple(dataclasses.replace(t, chosen_fact_id="F0001") if t is a else t for t in variant.targets)))


@pytest.mark.vp("T-I10")
def test_T_I10_the_two_seeds_share_the_assignment_and_variants_do_not_depend_on_each_other():
    flow = Flow()
    v11, v23 = flow.variant(11), flow.variant(23)
    M.check_shared_assignment([v11.manifest, v23.manifest])
    assert v11.manifest["assignment_sha256"] == v23.manifest["assignment_sha256"] == sha(A.assignment_json_bytes(flow.assignment))
    assert [(t["base_qid"], t["mode"]) for t in v11.manifest["targets"]] == [(t["base_qid"], t["mode"]) for t in v23.manifest["targets"]]
    assert (v11.snapshot.snapshot_key, v23.snapshot.snapshot_key) == ("C_missing@s11", "C_missing@s23")
    alone = Flow().variant(23)  # INV-D12: building seed 23 alone gives the same artifacts
    assert alone.snapshot.files == v23.snapshot.files and M.manifest_json_bytes(alone) == M.manifest_json_bytes(v23)
    bad = {**v23.manifest, "assignment_sha256": "0" * 64}
    raises("INV-D10", M.check_shared_assignment, [v11.manifest, bad])
    shape = {**v23.manifest, "targets": v23.manifest["targets"][1:]}
    raises("INV-D10", M.check_shared_assignment, [v11.manifest, shape])


@pytest.mark.vp("T-I10")
def test_T_I10_the_manifest_has_the_documented_fields_and_the_assignment_must_match_the_targets():
    flow = Flow()
    variant = flow.variant(11)
    manifest = variant.manifest
    assert sorted(manifest) == sorted(["variant", "defect_type", "defect_seed", "clean_snapshot_sha256", "assignment_sha256", "targets", "counterfacts",
                                       "signals", "touched_doc_keys", "added_eu_ids", "removed_eu_ids"])
    assert (manifest["variant"], manifest["defect_type"], manifest["defect_seed"]) == ("C_missing", "missing", 11)
    assert manifest["clean_snapshot_sha256"] == flow.clean.snapshot_hash and manifest["counterfacts"] == [] and manifest["signals"] == []
    target = manifest["targets"][0]
    assert sorted(target) == sorted(["base_qid", "mode", "defect_type", "defect_seed", "candidate_fact_ids", "chosen", "ops", "added_eu_ids",
                                     "removed_eu_ids", "expected_gold_response_type", "stream_keys"])
    assert manifest["removed_eu_ids"] == sorted(eu for t in manifest["targets"] for eu in t["removed_eu_ids"])
    # the assignment decides the targets: a mode different from the manifest's is detected
    shifted = dataclasses.replace(flow.assignment, rows=tuple(dataclasses.replace(r, mode="redundant") if i == 0 else r for i, r in enumerate(flow.assignment.rows)))
    raises("INV-D13", checked, flow, variant, assignment=shifted)


# --------------------------------------------------------------------------- T-I1, T-U6, T-I19


@pytest.mark.vp("T-I1")
def test_T_I1_variants_are_byte_identical_across_runs_and_independent_of_input_order():
    flow = Flow()
    first = flow.variant(11)
    second = Flow().variant(11)
    assert first.snapshot.files == second.snapshot.files and M.manifest_json_bytes(first) == M.manifest_json_bytes(second)
    reordered = M.build_variant(flow.world, flow.pool, list(reversed(flow.questions)), flow.assignment, world_seed=SEED, defect_type="missing", defect_seed=11)
    assert M.manifest_json_bytes(reordered) == M.manifest_json_bytes(first) and reordered.snapshot.files == first.snapshot.files
    assert sorted(first.snapshot.files) == sorted(["documents.jsonl", "chunks.jsonl", "eu_sidecar_C_missing@s11.jsonl", "chunk_map_C_missing@s11.jsonl"])


@pytest.mark.vp("T-I1")
def test_T_I1_the_defect_seed_decides_the_choice_among_candidates():
    flow = Flow()
    question, fact, original, extra, eus, record = restated_case(flow)
    wide = dataclasses.replace(question, reserved_fact_ids=(fact.fact_id,))
    chosen = {T.plan_target(wide, "fatal", record, eus, flow.plan, defect_seed=seed).chosen_fact_id for seed in range(10)}
    assert chosen == {fact.fact_id}  # one candidate: the seed cannot change it
    # a two-fact path: both reserved, so the seed picks which fact is removed
    two = next((p for p in [("F0052", "F0028")] if all(any(u.fact_id == f for u in flow.clean.eus) for f in p)), None)
    assert two is not None
    q2 = Q.Question("q500", "T2", "F0052", "value", None, two, (two[0],), two, (), (), True, None, None)
    rec = G.compute_gold(Q.to_gold_queries([q2])[0], flow.world, flow.clean.eus)
    picks = {T.plan_target(q2, "fatal", rec, flow.clean.eus, flow.plan, defect_seed=seed).chosen_fact_id for seed in range(30)}
    assert picks == set(two)


@pytest.mark.vp("T-I1")
def test_T_I1_golden_hashes_pin_the_choice_streams_and_the_variant_identity():
    flow = Flow()
    variant = flow.variant(11)
    assert variant.snapshot.snapshot_id == "59f42739aa696402"
    assert sha(M.manifest_json_bytes(variant)) == "5e4c0299984d10d6487a7efed865aef406a400f6df18906bfc45f343d645fe53"
    other = flow.variant(23)
    assert (other.snapshot.snapshot_id, sha(M.manifest_json_bytes(other))) == ("5e3f2ec785d47655", "bf21f2ea0baac2f01ff600bcb21f0b4097e7bd9b605b88f33a3be80dc3d3a07c")
    assert [t.base_qid for t in variant.targets] == ["q002", "q004", "q010"]


@pytest.mark.vp("T-U6")
def test_T_U6_every_stream_key_the_transforms_open_is_in_the_catalogue():
    flow = Flow()
    rng.reset_used_keys()
    flow.variant(11)
    question, fact, original, extra, eus, record = restated_case(flow)
    T.plan_target(question, "redundant", record, eus, flow.plan, defect_seed=1)
    keys = rng.used_keys()
    assert rng.uncatalogued(keys) == [] and all(k.startswith("defect/") or k.startswith("assign/") or k.startswith("questions/") or k.startswith("render/") or k.startswith("world/") or k.startswith("ids/") for k in keys)
    assert any(k.startswith("defect/fatal/") and k.endswith("/choice") for k in keys) and any(k.startswith("defect/redundant/") for k in keys)


@pytest.mark.vp("T-I19")
def test_T_I19_invalid_variant_requests_are_refused():
    flow = Flow()
    for seed in (True, -1, 1.5, "11", None):
        raises("SEED_INVALID", flow.variant, seed)
    ghost = dataclasses.replace(flow.assignment, rows=(dataclasses.replace(flow.assignment.rows[0], base_qid="q999"),) + flow.assignment.rows[1:])
    raises("TARGET_UNKNOWN", M.build_variant, flow.world, flow.pool, flow.questions, ghost, world_seed=SEED, defect_type="missing", defect_seed=11)
    t7 = next(q for q in flow.questions if q.qtype == "T7")
    t7_row = dataclasses.replace(flow.assignment.rows[0], base_qid=t7.base_qid)
    raises("NOT_ELIGIBLE", M.build_variant, flow.world, flow.pool, flow.questions, dataclasses.replace(flow.assignment, rows=(t7_row,)), world_seed=SEED, defect_type="missing", defect_seed=11)
    redundant = dataclasses.replace(flow.assignment.rows[0], mode="redundant")
    raises("NOT_ELIGIBLE", M.build_variant, flow.world, flow.pool, flow.questions, dataclasses.replace(flow.assignment, rows=(redundant,)), world_seed=SEED, defect_type="missing", defect_seed=11)


@pytest.mark.vp("T-I19")
def test_T_I19_k8_can_assign_from_the_eligibility_map_and_unavailable_modes_are_infeasible():
    flow = Flow()
    assert all(isinstance(modes, tuple) and set(modes) <= set(T.SUPPORTED_MODES) for modes in flow.eligibility.values())
    qs = [q for q in flow.questions if q.qtype != "T7"]
    with pytest.raises(A.AssignmentError) as info:  # a blocked mode can never be satisfied from this eligibility
        A.assign_defects(qs, {q.base_qid: flow.eligibility[q.base_qid] for q in qs}, {("T1", "near_miss"): sum(q.qtype == "T1" for q in qs), ("T4", "near_miss"): sum(q.qtype == "T4" for q in qs)}, assignment_seed=1)
    assert info.value.code == "CELL_UNSATISFIABLE"
    assert flow.assignment.rows and {r.mode for r in flow.assignment.rows} == {"fatal"}


@pytest.mark.vp("T-U16")
def test_T_U16_fatal_also_removes_a_statement_of_the_fact_that_is_not_slot_eligible_and_redundant_never_does():
    flow = Flow()
    question, fact, original, extra, eus, record = restated_case(flow)
    other_doc = next(d for d in flow.plan.documents if d.doc_key not in (original.doc_key, extra.doc_key))
    hidden = clone(original, fact, doc_key=other_doc.doc_key, block_key=other_doc.blocks[2].block_key, index=2, role="distractor", slot=False)
    with_hidden = tuple(eus) + (hidden,)
    target = T.plan_target(question, "fatal", record, with_hidden, flow.plan, defect_seed=1)
    assert hidden.eu_id in target.removed_eu_ids and len(target.removed_eu_ids) == 3
    for seed in range(12):
        thin = T.plan_target(question, "redundant", record, with_hidden, flow.plan, defect_seed=seed)
        assert hidden.eu_id not in thin.removed_eu_ids and len(thin.removed_eu_ids) == 1


@pytest.mark.vp("T-I12")
def test_T_I12_only_the_requested_defect_type_is_targeted_and_other_rows_are_left_alone():
    flow = Flow()
    t7 = next(q for q in flow.questions if q.qtype == "T7")
    extra = A.AssignmentRow(t7.base_qid, "outdated", "both_present")
    mixed = dataclasses.replace(flow.assignment, rows=tuple(sorted(flow.assignment.rows + (extra,), key=lambda r: r.base_qid)))
    variant = M.build_variant(flow.world, flow.pool, flow.questions, mixed, world_seed=SEED, defect_type="missing", defect_seed=11)
    assert [t.base_qid for t in variant.targets] == [r.base_qid for r in flow.assignment.rows]
    assert variant.manifest["assignment_sha256"] == sha(A.assignment_json_bytes(mixed)) != sha(A.assignment_json_bytes(flow.assignment))


@pytest.mark.vp("T-U21")
def test_T_U21_more_tampers_a_dropped_document_an_edited_untouched_page_text_chunks_and_the_manifest_lists():
    flow = Flow()
    variant = flow.variant()
    touched = set(variant.manifest["touched_doc_keys"])
    docs = list(variant.plan.documents)
    untouched = next(d for d in docs if d.doc_key not in touched)
    # a document disappears without a remove_document op
    gone = P.RenderPlan(tuple(d for d in docs if d is not untouched), variant.plan.not_rendered)
    raises("INV-D3", checked, flow, dataclasses.replace(variant, plan=gone))
    # an untouched page changes in a field the block comparison does not see
    other = dataclasses.replace(untouched, about=("svc:somebody-else",))
    raises("INV-D3", checked, flow, dataclasses.replace(variant, plan=P.RenderPlan(tuple(other if d is untouched else d for d in docs), variant.plan.not_rendered)))
    # the rendered text of an untouched page changes
    rendered = list(variant.snapshot.documents)
    victim = next(r for r in rendered if r.document.doc_key == untouched.doc_key)
    edited = dataclasses.replace(victim, text=victim.text + "x\n")
    raises("INV-D3", checked, flow, dataclasses.replace(variant, snapshot=dataclasses.replace(variant.snapshot, documents=tuple(edited if r is victim else r for r in rendered))))
    # only a chunk of an untouched page changes
    chunks = list(variant.snapshot.chunks)
    at = next(i for i, c in enumerate(chunks) if c["doc_id"] == victim.doc_id)
    chunks[at] = {**chunks[at], "text": chunks[at]["text"] + " x"}
    raises("INV-D3", checked, flow, dataclasses.replace(variant, snapshot=dataclasses.replace(variant.snapshot, chunks=tuple(chunks))))
    # the gold type of a target differs from the mode's expectation, and the target lists must name every statement of a fatal fact
    forged = tuple(dataclasses.replace(t, expected_gold_response_type="answer") if t is variant.targets[0] else t for t in variant.targets)
    raises("INV-D7", checked, flow, dataclasses.replace(variant, targets=forged))
    first = variant.targets[0]
    dropped = tuple(dataclasses.replace(t, removed_eu_ids=()) if t is first else t for t in variant.targets)
    brought_back = tuple(u for u in flow.clean.eus if u.eu_id in first.removed_eu_ids)
    snapshot = dataclasses.replace(variant.snapshot, eus=tuple(sorted(variant.snapshot.eus + brought_back, key=lambda u: u.eu_id)))
    manifest = {**variant.manifest, "removed_eu_ids": sorted(eu for t in dropped for eu in t.removed_eu_ids)}
    err = raises("INV-D4", checked, flow, dataclasses.replace(variant, targets=dropped, snapshot=snapshot, manifest=manifest))
    assert "fatal target" in err.message


@pytest.mark.vp("T-I12")
def test_T_I12_the_redundant_expectation_and_the_isolation_of_required_evidence_are_checked():
    flow = Flow()
    variant = flow.variant()
    first = variant.targets[0]
    redundant = tuple(dataclasses.replace(t, mode="redundant") if t is first else t for t in variant.targets)
    rows = tuple(dataclasses.replace(r, mode="redundant") if r.base_qid == first.base_qid else r for r in flow.assignment.rows)
    err = raises("INV-D7", checked, flow, dataclasses.replace(variant, targets=redundant), assignment=dataclasses.replace(flow.assignment, rows=rows))
    assert "keep its answer" in err.message
    non_target = next(r.question_id for r in variant.gold if r.question_id not in {t.base_qid for t in variant.targets})
    clean_gold = {r.question_id: r for r in G.compute_all(Q.to_gold_queries(flow.questions), flow.world, flow.clean.eus)}
    clean_gold[non_target] = dataclasses.replace(clean_gold[non_target], required_evidence=((("eu:F0000:docs:0",),),))
    err = raises("X6", checked, flow, variant, clean_gold=clean_gold)
    assert err.where == non_target


@pytest.mark.vp("T-U16")
def test_T_U16_k9_traceability_every_test_maps_to_exactly_one_known_requirement():
    plan_text = open(os.path.join(REPO, "docs", "M1-VALIDATION-PLAN.md"), encoding="utf-8").read()
    known = {"T-U16", "T-U17", "T-U18", "T-U19", "T-U20", "T-U21", "T-I1", "T-I10", "T-I11", "T-I12", "T-I19", "T-U6"}
    for requirement in sorted(known):
        assert re.search(rf"^\| {re.escape(requirement)} \|", plan_text, flags=re.M), requirement
    covered, count = set(), 0
    for path in sorted(glob.glob(os.path.join(HERE, "test_k9_*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_") and "k9_traceability" not in node.name:
                ids_ = {d.args[0].value for d in node.decorator_list
                        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "vp"}
                assert len(ids_) == 1 and ids_ <= known, (path, node.name, ids_)
                assert node.name.startswith("test_" + next(iter(ids_)).replace("-", "_") + "_"), node.name
                covered |= ids_
                count += 1
    assert covered == known and count > 0, sorted(known - covered)
