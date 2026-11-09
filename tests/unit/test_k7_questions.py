"""K7 tests: question generation (ebr.questions.generate) for the supported types T1, T4 and T7.

  T-U14   Filter F1 (a single answer value): the only filter that is implemented. F2 to F4 are not run (see the module).
  T-U6    Every random stream the generator opens is in the Gen section 3.3 catalogue.
  T-I1    Same inputs give the same bytes, independent of input order; a different seed changes the selection.
  T-I19   Unsupported or invalid inputs are refused with a structured error; every generated question is accepted by K6.
  INV-Q1  Type counts equal the requested counts (the Spec 4.1 counts need the pilot world and are a config choice).
  INV-Q2  No service appears in more than the allowed share of questions (all-services/all-teams coverage is not enforced).
  INV-Q5  Exclusivity: no fact lies on two questions' paths.
  INV-Q6  T7: the missing attribute is undefined for the entity (the near-miss half needs the defect predicates).

T-U15 (eligibility predicates) and filters F2 to F4 are blocked and have no tests. Expected values are derived here from the
world's facts, not by calling the code under test.
"""

import ast
import dataclasses
import glob
import json
import os
import re

import pytest

from ebr.common import rng
from ebr.corpus import snapshot as S
from ebr.gold import compute as G
from ebr.questions import generate as Q
from ebr.render import plan as P
from ebr.world import catalogue as cat
from ebr.world import generate as g

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SEED = 1001
COUNTS = {"T1": 4, "T4": 3, "T7": 2}


def load(name):
    with open(os.path.join(REPO, "tests", "fixtures", name), encoding="utf-8") as handle:
        return json.load(handle)


def world():
    return g.generate_world(load("toy_config.json"), SEED)


def make(seed=7, counts=None, **kwargs):
    w = world()
    return w, Q.generate_questions(w, question_seed=seed, counts=counts or COUNTS, **kwargs)


def raises(code, *args, **kwargs):
    with pytest.raises(Q.QuestionError) as info:
        Q.generate_questions(*args, **kwargs)
    assert info.value.code == code, info.value
    return info.value


def current_facts(w):
    return {f.fact_id: f for f in w.facts if f.valid_to is None}


def chain_length(w, fact):
    return sum(1 for f in w.facts if f.subject == fact.subject and f.attribute == fact.attribute)


def t1_pool(w):
    return sorted(f.fact_id for f in current_facts(w).values() if f.fact_kind != "derived" and f.value.t != "entity")


def t4_pool(w):
    return sorted(i for i in t1_pool(w) if chain_length(w, current_facts(w)[i]) > 1)


# --------------------------------------------------------------------------- INV-Q1: counts, ids, order


@pytest.mark.vp("INV-Q1")
def test_INV_Q1_counts_per_type_equal_the_request_and_ids_are_consecutive_in_type_order():
    w, qs = make()
    assert [q.qtype for q in qs] == ["T1"] * 4 + ["T4"] * 3 + ["T7"] * 2
    assert [q.base_qid for q in qs] == [f"q{i:03d}" for i in range(1, 10)]
    w2, only_t1 = make(counts={"T1": 3})
    assert [q.qtype for q in only_t1] == ["T1"] * 3 and [q.base_qid for q in only_t1] == ["q001", "q002", "q003"]
    assert [q.qtype for q in make(counts={"T1": 0, "T4": 2})[1]] == ["T4", "T4"]


@pytest.mark.vp("INV-Q1")
def test_INV_Q1_the_whole_candidate_pool_can_be_requested_and_one_more_fails_without_retry():
    w = world()
    n1, n4 = len(t1_pool(w)), len(t4_pool(w))
    qs = Q.generate_questions(w, question_seed=3, counts={"T4": n4, "T1": n1 - n4}, max_service_share=None)
    assert sorted(q.path[0] for q in qs) == t1_pool(w)  # T4 first, T1 takes the rest: nothing is used twice
    error = raises("QUOTA_EXHAUSTED", w, question_seed=3, counts={"T4": n4, "T1": n1 - n4 + 1}, max_service_share=None)
    assert error.where == "T1" and "accepted" in error.message
    raises("QUOTA_EXHAUSTED", w, question_seed=3, counts={"T4": n4 + 1}, max_service_share=None)
    raises("QUOTA_EXHAUSTED", w, question_seed=3, counts={"T7": len(w.entities) + 1}, max_service_share=None)


# --------------------------------------------------------------------------- T-U14: F1 and valid paths


@pytest.mark.vp("T-U14")
def test_T_U14_f1_every_question_fact_is_the_single_current_fact_of_its_chain_and_a_valid_candidate():
    w, qs = make(counts={"T1": 5, "T4": 4})
    current = current_facts(w)
    for q in qs:
        (fact_id,) = q.path
        fact = current[fact_id]  # raises if the path fact is not a current fact
        assert sum(1 for f in w.facts if f.chain_id == fact.chain_id and f.valid_to is None) == 1
        assert fact.fact_kind != "derived" and fact.value.t != "entity"
        assert q.anchor_fact_ids == q.reserved_fact_ids == q.path and q.candidate_key == fact_id
        assert q.answer_kind == ("date" if fact.value.t == "date" else "value") and q.unit == fact.unit
        if q.qtype == "T4":
            assert chain_length(w, fact) > 1


@pytest.mark.vp("T-U14")
def test_T_U14_f1_negative_cases_a_history_link_an_entity_value_or_a_chain_with_two_current_facts_are_rejected():
    w, qs = make(counts={"T1": 2})
    base = qs[0]
    old = next(f for f in w.facts if f.valid_to is not None and f.attribute == "value_days")
    entity_fact = next(f for f in current_facts(w).values() if f.value.t == "entity")
    for path, code in (((old.fact_id,), "PATH_FACT"), ((entity_fact.fact_id,), "PATH_FACT"), (("F9999",), "PATH_FACT")):
        bad = dataclasses.replace(base, path=path, anchor_fact_ids=path, reserved_fact_ids=path, candidate_key=path[0])
        with pytest.raises(Q.QuestionError) as info:
            Q.validate_questions([bad, qs[1]], w)
        assert info.value.code == code
    two_current = dataclasses.replace(w, facts=tuple(dataclasses.replace(f, valid_to=None) if f.fact_id == old.fact_id else f for f in w.facts))
    raises("HISTORY_INVALID", two_current, question_seed=1, counts={"T1": 1})


@pytest.mark.vp("T-U14")
def test_T_U14_t4_needs_history_and_t1_may_use_a_chain_with_or_without_it():
    w = world()
    flat = [i for i in t1_pool(w) if i not in t4_pool(w)]
    assert flat and t4_pool(w)  # the toy world has both kinds, so the contrast below is real
    qs = Q.generate_questions(w, question_seed=5, counts={"T4": len(t4_pool(w))}, max_service_share=None)
    assert sorted(q.path[0] for q in qs) == t4_pool(w)
    flat_t4 = dataclasses.replace(qs[0], path=(flat[0],), anchor_fact_ids=(flat[0],), reserved_fact_ids=(flat[0],), candidate_key=flat[0])
    with pytest.raises(Q.QuestionError) as info:
        Q.validate_questions([flat_t4], w)
    assert info.value.code == "PATH_FACT"
    flat_fact = current_facts(w)[flat[0]]
    flat_t1 = dataclasses.replace(flat_t4, qtype="T1", answer_kind="date" if flat_fact.value.t == "date" else "value", unit=flat_fact.unit, services=Q._involved(w, [flat_fact.subject])[0], teams=Q._involved(w, [flat_fact.subject])[1])
    Q.validate_questions([flat_t1], w, max_service_share=None)


# --------------------------------------------------------------------------- INV-Q5 and INV-Q2


@pytest.mark.vp("INV-Q5")
def test_INV_Q5_no_fact_lies_on_two_questions_paths_and_the_validator_rejects_a_shared_fact():
    w, qs = make(seed=11, counts={"T1": 5, "T4": 4})
    paths = [f for q in qs for f in q.path]
    assert len(paths) == len(set(paths)) == 9
    twin = dataclasses.replace(qs[1], base_qid="q003", qtype="T1", path=qs[0].path, anchor_fact_ids=qs[0].path, reserved_fact_ids=qs[0].path,
                               candidate_key=qs[0].path[0], answer_kind=qs[0].answer_kind, unit=qs[0].unit, services=qs[0].services, teams=qs[0].teams)
    with pytest.raises(Q.QuestionError) as info:
        Q.validate_questions([qs[0], qs[1], twin], w, max_service_share=None)
    assert info.value.code in ("EXCLUSIVITY", "QUESTION_DUPLICATE")
    duplicate_fact = dataclasses.replace(qs[0], base_qid="q002", qtype="T4", candidate_key="other", path=qs[0].path)
    with pytest.raises(Q.QuestionError) as info:
        Q.validate_questions([qs[0], duplicate_fact], w, max_service_share=None)
    assert info.value.code in ("EXCLUSIVITY", "PATH_SHAPE", "PATH_FACT")


@pytest.mark.vp("INV-Q2")
def test_INV_Q2_no_service_exceeds_the_share_and_the_cap_arithmetic_is_exact():
    w = world()
    for share, total, cap in (((1, 4), 8, 2), ((1, 2), 6, 3), ((1, 3), 7, 2), ((1, 4), 3, 0)):
        if cap == 0:
            continue
        qs = Q.generate_questions(w, question_seed=2, counts={"T1": total}, max_service_share=share)
        per_service = {}
        for q in qs:
            subject = current_facts(w)[q.path[0]].subject
            if subject.startswith("svc:"):
                per_service[subject] = per_service.get(subject, 0) + 1
        assert max(per_service.values(), default=0) <= cap, (share, total, per_service)
    # without a cap the same request may put more than the allowed share on one service
    capped = Q.generate_questions(w, question_seed=2, counts={"T1": 8}, max_service_share=(1, 8))
    assert sum(1 for q in capped if q.services) <= 3 * 1


@pytest.mark.vp("INV-Q2")
def test_INV_Q2_the_validator_rejects_a_list_that_breaks_the_cap_and_a_bad_share():
    w = world()
    service_facts = sorted(f.fact_id for f in current_facts(w).values() if f.subject == "svc:label-svc" and f.value.t != "entity")
    _, base = make(counts={"T1": 1})
    chosen = []
    for number, fact_id in enumerate(service_facts[:3], start=1):
        fact = current_facts(w)[fact_id]
        chosen.append(dataclasses.replace(base[0], base_qid=f"q{number:03d}", path=(fact_id,), anchor_fact_ids=(fact_id,), reserved_fact_ids=(fact_id,),
                                          candidate_key=fact_id, answer_kind="date" if fact.value.t == "date" else "value", unit=fact.unit,
                                          services=("svc:label-svc",), teams=()))
    Q.validate_questions(chosen, w, max_service_share=None)
    with pytest.raises(Q.QuestionError) as info:
        Q.validate_questions(chosen, w, max_service_share=(1, 4))
    assert info.value.code == "SERVICE_CAP"
    for share in ((0, 4), (5, 4), (1, 0), (1,), [1, 4], (True, 4), (1.0, 4), "1/4"):
        raises("SHARE_INVALID", w, question_seed=1, counts={"T1": 1}, max_service_share=share)


# --------------------------------------------------------------------------- INV-Q6: T7


@pytest.mark.vp("INV-Q6")
def test_INV_Q6_t7_attributes_are_undefined_for_the_entity_and_each_entity_is_asked_once():
    w, qs = make(counts={"T7": 6}, max_service_share=None)
    entities = {e.entity_id: e for e in w.entities}
    catalogue_attributes = sorted({spec.attribute for spec in cat.CATALOGUE})
    assert len({q.t7_entity_id for q in qs}) == 6
    for q in qs:
        entity = entities[q.t7_entity_id]
        assert not any(f.subject == entity.entity_id and f.attribute == q.t7_missing_attribute for f in w.facts)
        assert not any(spec.etype == entity.etype and spec.attribute == q.t7_missing_attribute for spec in cat.CATALOGUE)
        assert q.t7_missing_attribute in catalogue_attributes
        assert (q.path, q.anchor_fact_ids, q.reserved_fact_ids, q.answer_kind, q.world_answerable) == ((), (), (), None, False)
        assert q.candidate_key == f"{q.t7_entity_id}|{q.t7_missing_attribute}"


@pytest.mark.vp("INV-Q6")
def test_INV_Q6_the_validator_rejects_a_defined_attribute_an_unknown_entity_and_wrong_t7_fields():
    w, qs = make(counts={"T7": 2}, max_service_share=None)
    first = qs[0]
    service = next(e.entity_id for e in w.entities if e.etype == "service")
    for change, code in (
        ({"t7_entity_id": service, "t7_missing_attribute": "tier", "candidate_key": f"{service}|tier", "services": (service,)}, "T7_ATTRIBUTE"),
        ({"t7_entity_id": "svc:nope", "candidate_key": "svc:nope|x"}, "T7_ENTITY"),
        ({"t7_entity_id": None}, "T7_ENTITY"),
        ({"candidate_key": "wrong"}, "T7_KEY"),
        ({"path": ("F0016",)}, "FIELDS"),
        ({"answer_kind": "value"}, "FIELDS"),
        ({"world_answerable": True}, "FIELDS"),
    ):
        with pytest.raises(Q.QuestionError) as info:
            Q.validate_questions([dataclasses.replace(first, **change)], w, max_service_share=None)
        assert info.value.code == code, (change, info.value)


# --------------------------------------------------------------------------- T-I1 and T-U6: determinism and streams


@pytest.mark.vp("T-I1")
def test_T_I1_repeated_runs_give_identical_bytes_and_a_different_seed_changes_the_selection():
    w = world()
    first = Q.questions_jsonl_bytes(Q.generate_questions(w, question_seed=7, counts=COUNTS))
    assert first == Q.questions_jsonl_bytes(Q.generate_questions(world(), question_seed=7, counts=COUNTS))
    assert first.endswith(b"\n") and first.count(b"\n") == 9
    others = {Q.questions_jsonl_bytes(Q.generate_questions(w, question_seed=s, counts=COUNTS)) for s in range(10)}
    assert len(others) > 3  # the seed matters


@pytest.mark.vp("T-I1")
def test_T_I1_input_order_of_entities_and_facts_does_not_change_the_questions():
    w = world()
    shuffled = dataclasses.replace(w, facts=tuple(reversed(w.facts)), entities=tuple(reversed(w.entities)))
    for seed in (1, 2, 3):
        assert Q.generate_questions(w, question_seed=seed, counts=COUNTS) == Q.generate_questions(shuffled, question_seed=seed, counts=COUNTS)


@pytest.mark.vp("T-I1")
def test_T_I1_a_type_stream_is_independent_of_the_other_types_requested():
    w = world()
    solo = Q.generate_questions(w, question_seed=4, counts={"T7": 3}, max_service_share=None)
    mixed = Q.generate_questions(w, question_seed=4, counts={"T1": 2, "T4": 2, "T7": 3}, max_service_share=None)
    assert [q.candidate_key for q in solo] == [q.candidate_key for q in mixed if q.qtype == "T7"]


@pytest.mark.vp("T-U6")
def test_T_U6_every_stream_key_the_generator_opens_is_in_the_catalogue():
    w = world()  # building the world opens world streams; only the generator's own keys are checked here
    rng.reset_used_keys()
    Q.generate_questions(w, question_seed=7, counts=COUNTS)
    keys = rng.used_keys()
    assert rng.uncatalogued(keys) == []
    assert [k for k in keys if k.startswith("questions/candidates/")] == ["questions/candidates/T1", "questions/candidates/T4", "questions/candidates/T7"]
    assert all(k.startswith("questions/") for k in keys) and len([k for k in keys if k.startswith("questions/t7/")]) == 2


# --------------------------------------------------------------------------- T-I19: K6 and refusals


@pytest.mark.vp("T-I19")
def test_T_I19_every_generated_question_is_accepted_and_validated_by_k6():
    w = world()
    snap = S.build_clean_snapshot(w, P.parse_pool(load("toy_pool.json")), world_seed=SEED)
    stated = {u.fact_id for u in snap.eus}
    for seed in range(6):
        qs = Q.generate_questions(w, question_seed=seed, counts={"T1": 6, "T4": 4, "T7": 4}, max_service_share=None)
        queries = Q.to_gold_queries(qs)
        assert [x.question_id for x in queries] == [q.base_qid for q in qs]
        records = G.compute_all(queries, w, snap.eus)
        for record, query, q in zip(records, queries, qs):
            G.validate_gold(record, query, w, snap.eus)
            if q.qtype == "T7":
                assert (record.gold_response_type, record.world_answerable) == ("abstain", False)
            else:
                assert record.gold_response_type == ("answer" if q.path[0] in stated else "abstain")
                assert record.to_dict()["answer_schema"] == q.to_dict()["answer_schema"]


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("qtype", ["T2", "T3", "T5", "T6"])
def test_T_I19_blocked_question_types_are_refused_even_with_a_zero_count(qtype):
    raises("UNSUPPORTED_QTYPE", world(), question_seed=1, counts={"T1": 1, qtype: 0})
    raises("UNSUPPORTED_QTYPE", world(), question_seed=1, counts={qtype: 2})


@pytest.mark.vp("T-I19")
def test_T_I19_invalid_counts_and_types_are_refused():
    w = world()
    raises("QTYPE_UNKNOWN", w, question_seed=1, counts={"T9": 1})
    for counts in ({}, None, [], {"T1": -1}, {"T1": 1.0}, {"T1": True}, {"T1": "2"}, {"T1": 0}, {"T1": 1000}):
        raises("COUNTS_INVALID", w, question_seed=1, counts=counts)


@pytest.mark.vp("T-I19")
def test_T_I19_the_validator_rejects_malformed_question_lists():
    w, qs = make(counts={"T1": 2, "T4": 1, "T7": 1}, max_service_share=None)

    def rejected(items, code, **kwargs):
        with pytest.raises(Q.QuestionError) as info:
            Q.validate_questions(items, w, max_service_share=None, **kwargs)
        assert info.value.code == code, (code, info.value)

    Q.validate_questions(qs, w, max_service_share=None)
    rejected(["not a question"], "QUESTION_TYPE")
    rejected([qs[1], qs[0], qs[2], qs[3]], "ID_ORDER")  # ids no longer consecutive from q001 in list order
    rejected(list(qs[:2]) + [dataclasses.replace(qs[2], base_qid="q004")], "ID_ORDER")
    rejected([dataclasses.replace(qs[0], base_qid="q01")], "ID_ORDER")
    rejected([qs[0], dataclasses.replace(qs[1], base_qid="q002", candidate_key=qs[0].candidate_key, path=qs[0].path)], "QUESTION_DUPLICATE")
    rejected([dataclasses.replace(qs[0], qtype="T2")], "UNSUPPORTED_QTYPE")
    rejected([dataclasses.replace(qs[0], qtype="T8")], "QTYPE_UNKNOWN")
    rejected([qs[0], qs[1], qs[3], dataclasses.replace(qs[2], base_qid="q004")], "ID_ORDER")
    renumbered = [dataclasses.replace(qs[3], base_qid="q001"), dataclasses.replace(qs[0], base_qid="q002")]
    rejected(renumbered, "ID_ORDER")  # T7 before T1: type order is T1, T4, T7
    rejected([dataclasses.replace(qs[0], path=qs[0].path * 2)], "PATH_SHAPE")
    rejected([dataclasses.replace(qs[0], anchor_fact_ids=())], "PATH_SHAPE")
    rejected([dataclasses.replace(qs[0], reserved_fact_ids=())], "PATH_SHAPE")
    rejected([dataclasses.replace(qs[0], candidate_key="F0001")], "PATH_SHAPE")
    rejected([dataclasses.replace(qs[0], answer_kind="date")], "ANSWER_SCHEMA")
    rejected([dataclasses.replace(qs[0], unit="furlongs")], "ANSWER_SCHEMA")
    rejected([dataclasses.replace(qs[0], world_answerable=False)], "FIELDS")
    rejected([dataclasses.replace(qs[0], t7_entity_id="svc:x")], "FIELDS")
    rejected([dataclasses.replace(qs[0], services=("svc:made-up",))], "SERVICES_TEAMS")
    rejected([dataclasses.replace(qs[0], teams=("team:made-up",))], "SERVICES_TEAMS")


# --------------------------------------------------------------------------- serialisation


@pytest.mark.vp("T-I1")
def test_T_I1_serialised_questions_have_exactly_the_documented_fields_and_no_invented_text():
    w, qs = make()
    lines = Q.questions_jsonl_bytes(qs).decode("utf-8").splitlines()
    records = [json.loads(line) for line in lines]
    assert [r["base_qid"] for r in records] == [q.base_qid for q in qs]
    expected = ["answer_schema", "anchor_fact_ids", "base_qid", "path", "qtype", "reserved_fact_ids", "services", "t7_entity_id",
                "t7_missing_attribute", "teams", "world_answerable"]
    for record in records:
        assert sorted(record) == sorted(expected)
        assert not {"text", "template_id", "fillers", "text_sha256", "eligible_modes"} & set(record)
    t4 = next(r for r in records if r["qtype"] == "T4")
    assert t4["world_answerable"] is True and t4["answer_schema"]["kind"] in ("value", "date")


@pytest.mark.vp("INV-Q2")
def test_INV_Q2_the_cap_binds_somewhere_and_is_never_exceeded_across_many_seeds():
    w = world()
    assert [Q._cap(total, share) for total, share in ((8, (1, 4)), (6, (1, 2)), (7, (1, 3)), (3, (1, 4)), (100, (1, 4)), (5, None))] == [2, 3, 2, 0, 25, None]
    reached = 0
    for seed in range(40):
        qs = Q.generate_questions(w, question_seed=seed, counts={"T1": 8})
        per_service = {}
        for q in qs:
            for svc in q.services:
                per_service[svc] = per_service.get(svc, 0) + 1
        assert max(per_service.values(), default=0) <= 2, (seed, per_service)
        reached += 2 in per_service.values()
    assert reached > 0  # the cap actually constrained some selections


@pytest.mark.vp("T-I1")
def test_T_I1_golden_selection_for_a_fixed_world_and_seed():
    """Pins candidate order (sorted by fact ID, then the seeded permutation): a change here changes every question file."""
    _, qs = make(seed=7)
    assert [q.candidate_key for q in qs] == ["F0027", "F0055", "F0024", "F0061", "F0048", "F0019", "F0042",
                                              "person:ana-l|served_by", "apiver:labels-v2|auth_scope"]


@pytest.mark.vp("T-U14")
def test_T_U14_derived_facts_are_never_candidates_and_a_derived_path_is_rejected():
    w = world()
    derived = dataclasses.replace(w, facts=tuple(
        dataclasses.replace(f, fact_kind="derived", derived_from=("F0021",)) if f.fact_id == "F0016" else f for f in w.facts))
    pool_without = [i for i in t1_pool(w) if i != "F0016"]
    assert "F0016" in t1_pool(w)
    qs = Q.generate_questions(derived, question_seed=3, counts={"T1": len(pool_without)}, max_service_share=None)
    assert sorted(q.path[0] for q in qs) == pool_without
    raises("QUOTA_EXHAUSTED", derived, question_seed=3, counts={"T1": len(pool_without) + 1}, max_service_share=None)
    _, base = make(counts={"T1": 1})
    bad = dataclasses.replace(base[0], path=("F0016",), anchor_fact_ids=("F0016",), reserved_fact_ids=("F0016",), candidate_key="F0016",
                              services=("svc:tracking-svc",), teams=(), answer_kind="value", unit=None)
    with pytest.raises(Q.QuestionError) as info:
        Q.validate_questions([bad], derived, max_service_share=None)
    assert info.value.code == "PATH_FACT"


@pytest.mark.vp("INV-Q5")
def test_INV_Q5_the_validator_rejects_one_fact_used_by_a_t1_and_a_t4_question():
    w = world()
    fact_id = t4_pool(w)[0]
    fact = current_facts(w)[fact_id]
    services, teams = Q._involved(w, [fact.subject])
    base = dict(candidate_key=fact_id, answer_kind="date" if fact.value.t == "date" else "value", unit=fact.unit, path=(fact_id,),
                anchor_fact_ids=(fact_id,), reserved_fact_ids=(fact_id,), services=services, teams=teams, world_answerable=True,
                t7_entity_id=None, t7_missing_attribute=None)
    t1, t4 = Q.Question("q001", "T1", **base), Q.Question("q002", "T4", **base)
    with pytest.raises(Q.QuestionError) as info:
        Q.validate_questions([t1, t4], w, max_service_share=None)
    assert info.value.code == "EXCLUSIVITY" and "q001" in info.value.message


@pytest.mark.vp("INV-Q6")
def test_INV_Q6_the_t7_pool_is_exactly_the_attributes_of_other_types_not_defined_or_stated_for_the_entity():
    w = world()
    for entity in w.entities:
        own = {spec.attribute for spec in cat.CATALOGUE if spec.etype == entity.etype}
        others = {spec.attribute for spec in cat.CATALOGUE if spec.etype != entity.etype}
        stated = {f.attribute for f in w.facts if f.subject == entity.entity_id}
        assert Q._t7_pool(w, entity) == sorted(others - own - stated)
        assert not set(Q._t7_pool(w, entity)) & own


@pytest.mark.vp("INV-Q6")
def test_INV_Q6_an_attribute_name_shared_with_another_type_is_still_excluded_when_the_entitys_own_type_defines_it(monkeypatch):
    w = world()
    clash = cat.AttributeSpec("person", "tier", cat.ValueSpec("str"), "org", "docs", False)  # "tier" is also a service attribute
    monkeypatch.setattr(cat, "CATALOGUE", cat.CATALOGUE + (clash,))
    service = next(e for e in w.entities if e.etype == "service")
    person = next(e for e in w.entities if e.etype == "person")
    assert "tier" not in Q._t7_pool(w, service) and "tier" not in Q._t7_pool(w, person)
    team = next(e for e in w.entities if e.etype == "team")
    assert "tier" in Q._t7_pool(w, team)


@pytest.mark.vp("INV-Q6")
def test_INV_Q6_an_entity_with_no_undefined_attribute_is_skipped_not_failed(monkeypatch):
    w = world()
    only_service = tuple(spec for spec in cat.CATALOGUE if spec.etype == "service")
    monkeypatch.setattr(cat, "CATALOGUE", only_service)  # now every service entity has an empty pool
    eligible = [e for e in w.entities if e.etype != "service"]
    qs = Q.generate_questions(w, question_seed=1, counts={"T7": len(eligible)}, max_service_share=None)
    assert sorted(q.t7_entity_id for q in qs) == sorted(e.entity_id for e in eligible)
    raises("QUOTA_EXHAUSTED", w, question_seed=1, counts={"T7": len(eligible) + 1}, max_service_share=None)


@pytest.mark.vp("T-U6")
def test_T_U6_k7_traceability_every_test_maps_to_exactly_one_known_requirement():
    plan_text = open(os.path.join(REPO, "docs", "M1-VALIDATION-PLAN.md"), encoding="utf-8").read()
    wm_text = open(os.path.join(REPO, "docs", "M1-WORLD-MODEL-DESIGN.md"), encoding="utf-8").read()
    known = {"T-U14", "T-U6", "T-I1", "T-I19", "INV-Q1", "INV-Q2", "INV-Q5", "INV-Q6"}
    for requirement in sorted(known):
        source = wm_text if requirement.startswith("INV-") else plan_text
        assert re.search(rf"^\| {re.escape(requirement)} \|", source, flags=re.M), requirement
    covered, count = set(), 0
    for path in sorted(glob.glob(os.path.join(HERE, "test_k7_*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_") and "k7_traceability" not in node.name:
                ids_ = {d.args[0].value for d in node.decorator_list
                        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "vp"}
                assert len(ids_) == 1 and ids_ <= known, (path, node.name, ids_)
                assert node.name.startswith("test_" + next(iter(ids_)).replace("-", "_") + "_"), node.name
                covered |= ids_
                count += 1
    assert covered == known and count > 0, sorted(known - covered)
