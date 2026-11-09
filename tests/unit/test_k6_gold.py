"""K6 tests: the gold function (ebr.gold.compute), Validation Plan T-U11 and the shared integration checks.

  T-U11  Gold function: the Spec 6.2 rows that are approved and unambiguous (answer, no complete alternative, silent
         staleness), T7, multi-hop and temporal resolution, evidence completeness, hand-written expectations.
  T-I1   The same inputs give the same gold bytes, independent of input order.
  T-I19  Unsupported or invalid cases are refused with a structured error; invalid gold records fail validation.

The Spec 6.2 rows for a signalled change and for a genuine conflict (OD-8; resolve(), the manifest, OD-3 item 3b) and the
T5 and T6 types are blocked; the tests pin that they are refused, not guessed.

Expected values are written from the toy world by reading its facts, never by calling the code under test.
"""

import ast
import dataclasses
import glob
import hashlib
import json
import os
import re

import pytest

from ebr.common import canonical
from ebr.corpus import snapshot as S
from ebr.gold import compute as G
from ebr.render import plan as P
from ebr.world import generate as g
from ebr.world import schema as s

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SEED = 1001


def load(name):
    with open(os.path.join(REPO, "tests", "fixtures", name), encoding="utf-8") as handle:
        return json.load(handle)


def make():
    world = g.generate_world(load("toy_config.json"), SEED)
    snap = S.build_clean_snapshot(world, P.parse_pool(load("toy_pool.json")), world_seed=SEED)
    return world, snap


def fact(world, fact_id):
    return next(f for f in world.facts if f.fact_id == fact_id)


def clone(template, f, *, index=0, role="current", slot=True):
    """An EU for fact f, copied from a real clean EU (K2-valid by construction)."""
    return dataclasses.replace(
        template, eu_id=f"eu:{f.fact_id}:docs:{index}", fact_id=f.fact_id, statement_ref=f.fact_id,
        asserted_value=s.TypedValue(f.value.t, f.value.v), role=role, slot_eligible=slot,
    )


def eu_of(snap, fact_id):
    return next(u for u in snap.eus if u.fact_id == fact_id)


def q(qid, qtype, kind, path, anchors=None, **extra):
    return G.GoldQuery(qid, qtype, kind, tuple(path), tuple(anchors if anchors is not None else path[:1]), **extra)


def raises(code, *args, **kwargs):
    with pytest.raises(G.GoldError) as info:
        G.compute_gold(*args, **kwargs)
    assert info.value.code == code, info.value
    return info.value


# --------------------------------------------------------------------------- T-U11: rows and types


@pytest.mark.vp("T-U11")
def test_T_U11_a_single_hop_value_is_answered_with_its_one_evidence_unit_and_exact_fields():
    world, snap = make()
    record = G.compute_gold(q("q001", "T1", "value", ["F0021"]), world, snap.eus)
    expected_from = record.to_dict()["computed_from"]
    assert record.to_dict() == {
        "question_id": "q001", "corpus_variant": "clean", "defect": None, "world_answerable": True, "corpus_answerable": True,
        "gold_response_type": "answer", "answer_schema": {"kind": "value"}, "gold_values": ["ap-south"], "aliases": {},
        "numeric_tolerance": 0, "required_evidence": [{"alternative": "A1", "slots": [["eu:F0021:docs:0"]]}],
        "conflict_evidence": None, "computed_from": expected_from,
    }
    assert sorted(expected_from) == ["sidecar_sha256", "world_sha256"]


@pytest.mark.vp("T-U11")
def test_T_U11_the_answer_schema_carries_the_unit_of_the_answer_fact():
    world, snap = make()
    record = G.compute_gold(q("q002", "T4", "value", ["F0060"]), world, snap.eus)
    assert record.to_dict()["answer_schema"] == {"kind": "value", "unit": "days"}
    assert record.gold_values == (260,)


@pytest.mark.vp("T-U11")
def test_T_U11_date_and_entity_answers_use_the_world_value_itself():
    world, snap = make()
    date_record = G.compute_gold(q("q003", "T1", "date", ["F0061"]), world, snap.eus)
    entity_record = G.compute_gold(q("q004", "T1", "entity", ["F0057"]), world, snap.eus)
    assert (date_record.gold_values, date_record.to_dict()["answer_schema"]) == (("2026-01-10",), {"kind": "date"})
    assert (entity_record.gold_values, entity_record.to_dict()["answer_schema"]) == (("svc:label-svc",), {"kind": "entity"})


@pytest.mark.vp("T-U11")
def test_T_U11_temporal_resolution_returns_the_current_value_not_a_superseded_one():
    """F0059 (277) and F0058 (334) are older links of the chain of F0060 (260); the chain is read from the world."""
    world, snap = make()
    chain = [f for f in world.facts if f.chain_id == "policy:audit-log-retention|value_days"]
    assert [f.value.v for f in chain] == [334, 277, 260] and [f.valid_to is None for f in chain] == [False, False, True]
    assert G.compute_gold(q("q005", "T4", "value", ["F0060"]), world, snap.eus).gold_values == (260,)
    # a history link is never accepted as the path fact, even though the sidecar could hold a superseded unit for it
    raises("PATH_NOT_CURRENT", q("q006", "T4", "value", ["F0059"]), world, snap.eus)


@pytest.mark.vp("T-U11")
def test_T_U11_the_reference_date_is_applied_through_k3_and_an_inconsistent_date_is_refused():
    world, snap = make()
    query = q("q007", "T1", "value", ["F0021"])
    assert G.compute_gold(query, world, snap.eus, reference_date="2026-09-30") == G.compute_gold(query, world, snap.eus)
    raises("HISTORY_INVALID", query, world, snap.eus, reference_date="2025-01-01")  # facts start after this date
    with pytest.raises(Exception):
        G.compute_gold(query, world, snap.eus, reference_date="2026-9-30")


@pytest.mark.vp("T-U11")
def test_T_U11_gold_values_follow_the_world_not_the_evidence_text():
    """Moving every span and rewriting the document date leaves the answer and the evidence references unchanged."""
    world, snap = make()
    query = q("q008", "T2", "value", ["F0052", "F0028"], ["F0052"])
    moved = tuple(dataclasses.replace(u, char_start=u.char_start + 7, char_end=u.char_end + 7, doc_date="2020-01-01") for u in snap.eus)
    base = G.compute_gold(query, world, snap.eus)
    other = G.compute_gold(query, world, moved)
    assert (base.gold_values, base.required_evidence) == (other.gold_values, other.required_evidence)
    assert base.computed_from != other.computed_from  # the sidecar hash records the different input
    tree = ast.parse(open(os.path.join(REPO, "code", "ebr", "gold", "compute.py"), encoding="utf-8").read())
    attributes = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not attributes & {"text", "char_start", "char_end", "doc_date", "doc_key", "block_key"}  # spans and page text are never read


@pytest.mark.vp("T-U11")
def test_T_U11_a_two_hop_path_yields_one_alternative_with_one_slot_per_hop_in_hop_order():
    world, snap = make()
    record = G.compute_gold(q("q009", "T2", "value", ["F0052", "F0028"], ["F0052"]), world, snap.eus)
    assert record.gold_response_type == "answer" and record.gold_values == ("ap-south",)
    assert record.required_evidence == ((("eu:F0052:docs:0",), ("eu:F0028:docs:0",)),)


@pytest.mark.vp("T-U11")
def test_T_U11_a_three_hop_path_and_restatements_in_one_slot():
    world, snap = make()
    template = eu_of(snap, "F0021")
    extra = [clone(template, fact(world, i)) for i in ("F0034", "F0022", "F0001")]
    restatement = clone(template, fact(world, "F0001"), index=1, role="restatement")
    eus = tuple(snap.eus) + tuple(extra) + (restatement,)
    record = G.compute_gold(q("q010", "T3", "entity", ["F0034", "F0022", "F0001"], ["F0034"]), world, eus)
    assert record.gold_values == ("person:tomas-w",)
    assert record.required_evidence == ((("eu:F0034:docs:0",), ("eu:F0022:docs:0",), ("eu:F0001:docs:0", "eu:F0001:docs:1")),)
    G.validate_gold(record, q("q010", "T3", "entity", ["F0034", "F0022", "F0001"], ["F0034"]), world, eus)


@pytest.mark.vp("T-U11")
def test_T_U11_spec_6_2_no_complete_alternative_abstains_and_carries_no_values_or_evidence():
    world, snap = make()
    query = q("q011", "T3", "value", ["F0034", "F0028"], ["F0034"])  # F0034 (served_by) is not stated in docs
    record = G.compute_gold(query, world, snap.eus)
    assert (record.gold_response_type, record.world_answerable, record.corpus_answerable) == ("abstain", True, False)
    assert record.gold_values == () and record.required_evidence == ()
    assert record.to_dict()["conflict_evidence"] is None


@pytest.mark.vp("T-U11")
def test_T_U11_t7_is_world_unanswerable_and_abstains():
    world, snap = make()
    query = G.GoldQuery("q012", "T7", None, entity_id="svc:tracking-svc", missing_attribute="pager_number")
    record = G.compute_gold(query, world, snap.eus)
    assert (record.gold_response_type, record.world_answerable, record.corpus_answerable) == ("abstain", False, False)
    assert record.to_dict()["answer_schema"] is None and record.gold_values == () and record.required_evidence == ()


@pytest.mark.vp("T-U11")
def test_T_U11_spec_6_2_silent_staleness_is_diagnostic_only_when_an_anchor_has_a_superseded_unit_and_no_current_unit():
    world, snap = make()
    template = eu_of(snap, "F0021")
    stale = clone(template, fact(world, "F0059"), role="superseded", slot=False)
    without_current = tuple(u for u in snap.eus if u.fact_id != "F0060") + (stale,)
    query = q("q013", "T4", "value", ["F0060"])
    record = G.compute_gold(query, world, without_current)
    assert (record.gold_response_type, record.corpus_answerable, record.gold_values, record.required_evidence) == ("diagnostic", False, (), ())
    # the current unit is present as well: a complete alternative, so an answer
    assert G.compute_gold(query, world, tuple(snap.eus) + (stale,)).gold_response_type == "answer"
    # no superseded unit at all: plain abstain
    assert G.compute_gold(query, world, tuple(u for u in snap.eus if u.fact_id != "F0060")).gold_response_type == "abstain"
    # a superseded unit of a chain that is not the anchor's does not make it diagnostic
    other = G.compute_gold(q("q014", "T4", "value", ["F0060"]), world, tuple(u for u in snap.eus if u.fact_id != "F0060") + (clone(template, fact(world, "F0026"), role="superseded", slot=False),))
    assert other.gold_response_type == "abstain"
    # only the anchor counts: stale evidence for the second hop, anchor is the first hop
    two_hop = q("q015", "T2", "value", ["F0052", "F0028"], ["F0052"])
    mixed = tuple(u for u in snap.eus if u.fact_id != "F0028")
    assert G.compute_gold(two_hop, world, mixed).gold_response_type == "abstain"


@pytest.mark.vp("T-U11")
def test_T_U11_diagnostic_needs_the_anchor_itself_stale_and_unstated_and_a_superseded_role():
    world, snap = make()
    template = eu_of(snap, "F0021")
    none_of = lambda *ids: tuple(u for u in snap.eus if u.fact_id not in ids)
    # the anchor has a current unit and a superseded unit, a later hop is unstated: abstain, not diagnostic
    query = q("q016", "T2", "entity", ["F0005", "F0013"], ["F0005"])
    eus = none_of() + (clone(template, fact(world, "F0005")), clone(template, fact(world, "F0004"), role="superseded", slot=False))
    assert G.compute_gold(query, world, eus).gold_response_type == "abstain"
    # the anchor is the second hop: its own slot decides, not the first hop's
    query = q("q017", "T3", "value", ["F0057", "F0027"], ["F0027"])
    stale = clone(template, fact(world, "F0026"), role="superseded", slot=False)
    assert G.compute_gold(query, world, none_of() + (stale,)).gold_response_type == "diagnostic"
    # a unit of the anchor's chain that does not have the superseded role is not staleness
    query = q("q018", "T4", "value", ["F0060"])
    distractor = clone(template, fact(world, "F0059"), role="distractor", slot=False)
    assert G.compute_gold(query, world, none_of("F0060") + (distractor,)).gold_response_type == "abstain"


@pytest.mark.vp("T-U11")
def test_T_U11_only_slot_eligible_units_fill_a_slot_so_a_distractor_never_completes_an_alternative():
    world, snap = make()
    template = eu_of(snap, "F0021")
    query = q("q019", "T1", "value", ["F0060"])
    distractor = clone(template, fact(world, "F0060"), index=1, role="distractor", slot=False)
    only_distractor = tuple(u for u in snap.eus if u.fact_id != "F0060") + (distractor,)
    assert G.compute_gold(query, world, only_distractor).gold_response_type == "abstain"
    with_current = tuple(snap.eus) + (distractor,)
    record = G.compute_gold(query, world, with_current)
    assert record.required_evidence == ((("eu:F0060:docs:0",),),)  # the distractor is not in the slot
    G.validate_gold(record, query, world, with_current)


@pytest.mark.vp("T-I1")
def test_T_I1_a_batch_is_returned_in_question_id_order_whatever_the_input_order():
    world, snap = make()
    queries = [q("q092", "T1", "value", ["F0021"]), q("q090", "T1", "value", ["F0016"]), q("q091", "T1", "value", ["F0033"])]
    assert [r.question_id for r in G.compute_all(queries, world, snap.eus)] == ["q090", "q091", "q092"]


@pytest.mark.vp("T-U11")
def test_T_U11_every_clean_current_fact_is_answered_iff_it_is_stated_in_the_snapshot():
    world, snap = make()
    stated = {u.fact_id: u.eu_id for u in snap.eus}
    checked = 0
    for f in world.facts:
        if f.valid_to is not None:
            continue
        kind = "entity" if f.value.t == "entity" else "date" if f.value.t == "date" else "value"
        query = q(f"q{checked:03d}", "T1", kind, [f.fact_id])
        record = G.compute_gold(query, world, snap.eus)
        G.validate_gold(record, query, world, snap.eus)
        if f.fact_id in stated:
            assert (record.gold_response_type, record.gold_values, record.required_evidence) == ("answer", (f.value.v,), (((stated[f.fact_id],),),))
        else:
            assert record.gold_response_type == "abstain"
        checked += 1
    assert checked == sum(1 for f in world.facts if f.valid_to is None) and len(stated) == 14


# --------------------------------------------------------------------------- T-I1: determinism


@pytest.mark.vp("T-I1")
def test_T_I1_gold_bytes_are_identical_across_runs_and_independent_of_input_order():
    world, snap = make()
    queries = [q("q020", "T1", "value", ["F0021"]), q("q021", "T4", "value", ["F0060"]), q("q022", "T2", "value", ["F0052", "F0028"], ["F0052"]),
               q("q023", "T3", "value", ["F0034", "F0028"], ["F0034"]), G.GoldQuery("q024", "T7", None, entity_id="team:tern", missing_attribute="budget")]
    first = G.gold_jsonl_bytes(G.compute_all(queries, world, snap.eus))
    world2, snap2 = make()  # a separate build, queries and sidecar in reverse order
    second = G.gold_jsonl_bytes(G.compute_all(list(reversed(queries)), world2, tuple(reversed(snap2.eus))))
    assert first == second and first.endswith(b"\n") and first.count(b"\n") == 5
    lines = [json.loads(line) for line in first.decode("utf-8").splitlines()]
    assert [r["question_id"] for r in lines] == ["q020", "q021", "q022", "q023", "q024"]
    assert [r["gold_response_type"] for r in lines] == ["answer", "answer", "answer", "abstain", "abstain"]


@pytest.mark.vp("T-I1")
def test_T_I1_computed_from_hashes_match_an_independent_derivation_and_react_to_inputs():
    world, snap = make()
    record = G.compute_gold(q("q025", "T1", "value", ["F0021"]), world, snap.eus)
    lines = sorted(canonical.canonical_dumps(u.to_dict()) for u in snap.eus)
    key = lambda u: u.eu_id.encode("utf-8")
    ordered = [canonical.canonical_dumps(u.to_dict()) for u in sorted(snap.eus, key=key)]
    reference = hashlib.sha256(("".join(line + "\n" for line in ordered)).encode("utf-8")).hexdigest()
    assert lines and dict(record.computed_from)["sidecar_sha256"] == reference
    assert dict(record.computed_from)["world_sha256"] == hashlib.sha256(g.world_json_bytes(world)).hexdigest()
    changed = G.compute_gold(q("q025", "T1", "value", ["F0021"]), world, tuple(snap.eus[:-1]) if snap.eus[-1].fact_id != "F0021" else snap.eus)
    assert dict(changed.computed_from)["sidecar_sha256"] != reference


@pytest.mark.vp("T-I1")
def test_T_I1_serialised_records_have_exactly_the_documented_fields_and_nothing_invented():
    world, snap = make()
    data = G.gold_jsonl_bytes(G.compute_all([q("q026", "T1", "value", ["F0021"])], world, snap.eus))
    (record,) = canonical.canonical_jsonl_loads(data)
    assert sorted(record) == sorted(["question_id", "corpus_variant", "defect", "world_answerable", "corpus_answerable", "gold_response_type",
                                     "answer_schema", "gold_values", "aliases", "numeric_tolerance", "required_evidence", "conflict_evidence", "computed_from"])
    assert record["aliases"] == {} and record["numeric_tolerance"] == 0 and record["defect"] is None and "gold_claims" not in record


# --------------------------------------------------------------------------- T-I19: refusals


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("qtype", ["T5", "T6"])
def test_T_I19_comparison_and_aggregation_questions_are_unsupported(qtype):
    world, snap = make()
    raises("UNSUPPORTED_QTYPE", q("q030", qtype, "value", ["F0021"]), world, snap.eus)


@pytest.mark.vp("T-I19")
def test_T_I19_unknown_types_and_malformed_queries_are_refused():
    world, snap = make()
    raises("QTYPE_UNKNOWN", q("q031", "T9", "value", ["F0021"]), world, snap.eus)
    raises("QUERY_TYPE", "not a query", world, snap.eus)
    raises("QUERY_ID", q("", "T1", "value", ["F0021"]), world, snap.eus)
    raises("QUERY_TYPE", G.GoldQuery("q032", "T1", "value", ["F0021"], ("F0021",)), world, snap.eus)


@pytest.mark.vp("T-I19")
def test_T_I19_signal_counterfact_and_ownership_units_are_refused_not_interpreted():
    world, snap = make()
    template = eu_of(snap, "F0021").to_dict()
    signal = s.EvidenceUnit.from_dict({**template, "eu_id": "eu:F0060sig.s11:issues:0", "fact_id": "F0060", "statement_kind": "signal",
                                       "statement_ref": "F0060sig.s11", "source": "issues", "asserted_value": None, "role": "signal",
                                       "slot_eligible": False, "origin": "injected", "injected_by": "C_outdated@s11:q012:0"})
    counterfact = s.EvidenceUnit.from_dict({**template, "eu_id": "eu:F0060x.s11:docs:0", "fact_id": "F0060", "statement_kind": "counterfact",
                                            "statement_ref": "F0060x.s11", "asserted_value": {"t": "int", "v": 999}, "role": "conflict",
                                            "slot_eligible": False, "origin": "injected", "injected_by": "C_conflict@s11:q031:2"})
    row = s.EvidenceUnit.from_dict({**template, "eu_id": "eu:F0015:db:0", "fact_id": "F0015", "statement_ref": "F0015", "source": "db",
                                    "unit_kind": "ownership_row", "doc_key": "db:ownership", "block_key": "db:ownership#b001",
                                    "asserted_value": {"t": "entity", "v": "team:kestrel"}})
    query = q("q033", "T1", "value", ["F0021"])
    for unit, code in ((signal, "UNSUPPORTED_SIGNAL"), (counterfact, "UNSUPPORTED_CONFLICT"), (row, "UNSUPPORTED_UNIT")):
        raises(code, query, world, tuple(snap.eus) + (unit,))


@pytest.mark.vp("T-I19")
def test_T_I19_an_invalid_sidecar_is_refused_with_the_k2_reason():
    world, snap = make()
    bad = dataclasses.replace(snap.eus[0], fact_id="F9999", statement_ref="F9999", eu_id="eu:F9999:docs:0")
    error = raises("EU_INVALID", q("q034", "T1", "value", ["F0021"]), world, tuple(snap.eus) + (bad,))
    assert "F9999" in error.message
    duplicate = tuple(snap.eus) + (snap.eus[0],)
    raises("EU_INVALID", q("q034", "T1", "value", ["F0021"]), world, duplicate)


@pytest.mark.vp("T-I19")
def test_T_I19_invalid_paths_are_refused_with_the_reason():
    world, snap = make()
    raises("PATH_LENGTH", q("q035", "T1", "value", ["F0052", "F0028"]), world, snap.eus)
    raises("PATH_LENGTH", q("q035", "T2", "value", ["F0021"]), world, snap.eus)
    raises("PATH_LENGTH", q("q035", "T3", "value", ["F0034", "F0022", "F0001", "F0005"]), world, snap.eus)
    raises("PATH_LENGTH", q("q035", "T4", "value", []), world, snap.eus)
    raises("PATH_DUPLICATE", q("q036", "T2", "value", ["F0021", "F0021"]), world, snap.eus)
    raises("PATH_FACT_UNKNOWN", q("q037", "T1", "value", ["F9999"]), world, snap.eus)
    raises("PATH_BROKEN", q("q038", "T2", "value", ["F0052", "F0021"]), world, snap.eus)  # F0052 -> label-svc, F0021 is tracking-svc
    raises("PATH_BROKEN", q("q038", "T2", "value", ["F0021", "F0028"]), world, snap.eus)  # F0021 is not entity-valued
    raises("ANCHOR_INVALID", q("q039", "T2", "value", ["F0052", "F0028"], []), world, snap.eus)
    raises("ANCHOR_INVALID", q("q039", "T2", "value", ["F0052", "F0028"], ["F0021"]), world, snap.eus)


@pytest.mark.vp("T-I19")
def test_T_I19_the_answer_kind_must_agree_with_the_value_type_of_the_last_fact():
    world, snap = make()
    for kind, path in (("entity", ["F0021"]), ("date", ["F0021"]), ("value", ["F0057"]), ("value", ["F0061"]), ("entity", ["F0061"]),
                       ("date", ["F0057"]), ("count", ["F0021"]), ("boolean", ["F0021"]), (None, ["F0021"])):
        raises("ANSWER_KIND", q("q040", "T1", kind, path), world, snap.eus)


@pytest.mark.vp("T-I19")
def test_T_I19_derived_facts_are_unsupported():
    world, snap = make()
    original = fact(world, "F0016")
    derived = dataclasses.replace(original, fact_kind="derived", derived_from=("F0021",))
    other = dataclasses.replace(world, facts=tuple(derived if f.fact_id == "F0016" else f for f in world.facts))
    raises("UNSUPPORTED_DERIVED", q("q041", "T1", "value", ["F0016"]), other, snap.eus)


@pytest.mark.vp("T-I19")
def test_T_I19_t7_shape_entity_and_attribute_are_checked():
    world, snap = make()
    ok = dict(entity_id="svc:tracking-svc", missing_attribute="pager_number")
    for query, code in (
        (G.GoldQuery("q042", "T7", "value", **ok), "T7_SHAPE"),
        (G.GoldQuery("q042", "T7", None, ("F0021",), **ok), "T7_SHAPE"),
        (G.GoldQuery("q042", "T7", None, (), ("F0021",), **ok), "T7_SHAPE"),
        (G.GoldQuery("q042", "T7", None, entity_id="svc:nope", missing_attribute="x"), "T7_ENTITY"),
        (G.GoldQuery("q042", "T7", None, entity_id=None, missing_attribute="x"), "T7_ENTITY"),
        (G.GoldQuery("q042", "T7", None, entity_id="svc:tracking-svc", missing_attribute=""), "T7_ATTRIBUTE"),
        (G.GoldQuery("q042", "T7", None, entity_id="svc:tracking-svc", missing_attribute=None), "T7_ATTRIBUTE"),
        (G.GoldQuery("q042", "T7", None, entity_id="svc:tracking-svc", missing_attribute="tier"), "T7_DEFINED"),
    ):
        raises(code, query, world, snap.eus)


@pytest.mark.vp("T-I19")
def test_T_I19_an_invalid_world_history_is_refused():
    world, snap = make()
    broken = dataclasses.replace(world, facts=tuple(f for f in world.facts if f.fact_id != "F0036"))  # that chain (not stated in docs) has no current fact
    raises("HISTORY_INVALID", q("q043", "T1", "value", ["F0021"]), broken, snap.eus)


@pytest.mark.vp("T-I19")
def test_T_I19_duplicate_question_ids_are_refused_in_a_batch():
    world, snap = make()
    with pytest.raises(G.GoldError) as info:
        G.compute_all([q("q044", "T1", "value", ["F0021"]), q("q044", "T1", "value", ["F0016"])], world, snap.eus)
    assert info.value.code == "QUERY_DUPLICATE"


# --------------------------------------------------------------------------- validation against facts and references


def answered():
    world, snap = make()
    query = q("q050", "T2", "value", ["F0052", "F0028"], ["F0052"])
    return world, snap, query, G.compute_gold(query, world, snap.eus)


@pytest.mark.vp("T-I19")
def test_T_I19_a_correct_record_validates_and_abstain_records_validate():
    world, snap, query, record = answered()
    G.validate_gold(record, query, world, snap.eus)
    abstain_query = q("q051", "T3", "value", ["F0034", "F0028"], ["F0034"])
    G.validate_gold(G.compute_gold(abstain_query, world, snap.eus), abstain_query, world, snap.eus)
    t7 = G.GoldQuery("q052", "T7", None, entity_id="team:tern", missing_attribute="budget")
    G.validate_gold(G.compute_gold(t7, world, snap.eus), t7, world, snap.eus)


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("change,code", [
    ({"gold_values": ("us-east",)}, "VALUE"),
    ({"gold_values": ()}, "VALUE"),
    ({"gold_values": ("ap-south", "us-east")}, "VALUE"),
    ({"gold_response_type": "answer_with_conflict"}, "RESPONSE_TYPE"),
    ({"gold_response_type": "bogus"}, "RESPONSE_TYPE"),
    ({"corpus_variant": "C_missing"}, "VARIANT"),
    ({"question_id": "q999"}, "RECORD_QUESTION"),
    ({"world_answerable": False}, "WORLD_ANSWERABLE"),
    ({"corpus_answerable": False}, "ANSWER_SHAPE"),
    ({"required_evidence": ()}, "EVIDENCE_SHAPE"),
    ({"required_evidence": ((("eu:F0052:docs:0",),),)}, "EVIDENCE_SHAPE"),
    ({"required_evidence": ((("eu:F0052:docs:0",), ()),)}, "SLOT"),
    ({"required_evidence": ((("eu:F0052:docs:0",), ("eu:F0028:docs:0", "eu:F0028:docs:0")),)}, "SLOT"),
    ({"required_evidence": ((("eu:F0052:docs:0",), ("eu:F9999:docs:0",)),)}, "EVIDENCE_UNKNOWN"),
    ({"required_evidence": ((("eu:F0052:docs:0",), ("eu:F0033:docs:0",)),)}, "EVIDENCE_MISMATCH"),
    ({"required_evidence": ((("eu:F0028:docs:0",), ("eu:F0052:docs:0",)),)}, "EVIDENCE_MISMATCH"),
])
def test_T_I19_validation_rejects_tampered_records(change, code):
    world, snap, query, record = answered()
    with pytest.raises(G.GoldError) as info:
        G.validate_gold(dataclasses.replace(record, **change), query, world, snap.eus)
    assert info.value.code == code, info.value


@pytest.mark.vp("T-I19")
def test_T_I19_validation_rejects_unsorted_slots_and_slots_that_omit_a_restatement():
    world, snap = make()
    template = eu_of(snap, "F0021")
    restatement = clone(template, fact(world, "F0028"), index=1, role="restatement")
    eus = tuple(snap.eus) + (restatement,)
    query = q("q053", "T2", "value", ["F0052", "F0028"], ["F0052"])
    record = G.compute_gold(query, world, eus)
    assert record.required_evidence[0][1] == ("eu:F0028:docs:0", "eu:F0028:docs:1")
    G.validate_gold(record, query, world, eus)
    short = dataclasses.replace(record, required_evidence=((record.required_evidence[0][0], ("eu:F0028:docs:0",)),))
    with pytest.raises(G.GoldError) as info:
        G.validate_gold(short, query, world, eus)
    assert info.value.code == "EVIDENCE_INCOMPLETE"
    unsorted_ = dataclasses.replace(record, required_evidence=((record.required_evidence[0][0], ("eu:F0028:docs:1", "eu:F0028:docs:0")),))
    with pytest.raises(G.GoldError) as info:
        G.validate_gold(unsorted_, query, world, eus)
    assert info.value.code == "SLOT"


@pytest.mark.vp("T-I19")
def test_T_I19_validation_rejects_evidence_that_is_not_slot_eligible_or_asserts_another_value():
    world, snap, query, record = answered()
    unit = eu_of(snap, "F0028")
    ineligible = dataclasses.replace(unit, role="distractor", slot_eligible=False)
    eus = tuple(ineligible if u is unit else u for u in snap.eus)
    with pytest.raises(G.GoldError) as info:
        G.validate_gold(record, query, world, eus)
    assert info.value.code == "EVIDENCE_MISMATCH"
    wrong_value = dataclasses.replace(unit, asserted_value=s.TypedValue("enum", "us-east"))
    with pytest.raises(G.GoldError) as info:  # the unit itself disagrees with the world fact, so the sidecar is refused
        G.compute_gold(query, world, tuple(wrong_value if u is unit else u for u in snap.eus))
    assert info.value.code == "EU_INVALID"
    with pytest.raises(G.GoldError) as info:  # validation does not trust the sidecar: a cited unit asserting another value fails
        G.validate_gold(record, query, world, tuple(wrong_value if u is unit else u for u in snap.eus))
    assert info.value.code == "EVIDENCE_VALUE"


@pytest.mark.vp("T-I19")
def test_T_I19_validation_applies_the_reference_date_and_reports_an_inconsistent_history_as_a_gold_error():
    world, snap, query, record = answered()
    G.validate_gold(record, query, world, snap.eus, reference_date="2026-12-31")
    with pytest.raises(G.GoldError) as info:
        G.validate_gold(record, query, world, snap.eus, reference_date="2025-01-01")
    assert info.value.code == "HISTORY_INVALID"


@pytest.mark.vp("T-I19")
def test_T_I19_validation_rejects_abstain_records_that_carry_values_or_evidence():
    world, snap = make()
    query = q("q054", "T3", "value", ["F0034", "F0028"], ["F0034"])
    record = G.compute_gold(query, world, snap.eus)
    for change in ({"gold_values": ("x",)}, {"required_evidence": ((("eu:F0028:docs:0",),),)}, {"corpus_answerable": True}):
        with pytest.raises(G.GoldError) as info:
            G.validate_gold(dataclasses.replace(record, **change), query, world, snap.eus)
        assert info.value.code == "ABSTAIN_SHAPE"


# --------------------------------------------------------------------------- traceability


@pytest.mark.vp("T-U11")
def test_T_U11_k6_traceability_every_test_maps_to_exactly_one_known_requirement():
    plan_text = open(os.path.join(REPO, "docs", "M1-VALIDATION-PLAN.md"), encoding="utf-8").read()
    known = {"T-U11", "T-I1", "T-I19"}
    for requirement in sorted(known):
        assert re.search(rf"^\| {re.escape(requirement)} \|", plan_text, flags=re.M), requirement
    covered, count = set(), 0
    for path in sorted(glob.glob(os.path.join(HERE, "test_k6_*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_") and "k6_traceability" not in node.name:
                ids_ = {d.args[0].value for d in node.decorator_list
                        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "vp"}
                assert len(ids_) == 1 and ids_ <= known, (path, node.name, ids_)
                assert node.name.startswith("test_" + next(iter(ids_)).replace("-", "_") + "_"), node.name
                covered |= ids_
                count += 1
    assert covered == known and count > 0, sorted(known - covered)
