"""K8 tests: defect assignment (ebr.defects.assign), split (ebr.split.split) and the instance inventory (ebr.inventory.instances).

  T-U8    Split allocation: largest remainder over the cells, dev exactly 3/5 of the total, every cell within floor/ceil.
  T-I4    Counts: the assignment cells equal the Spec 5.2 table (the algorithm run on the pilot table with synthetic questions).
  T-I7    60/40 separation: all instances of a question share its split; 180/120 instances; T7 9/6; R1 clean-answerable 51/34.
  T-I10   The assignment is shared across the two defect seeds.
  T-U6    Every stream the code opens is in the Gen 3.3 catalogue.
  T-I1    Deterministic: same inputs, same bytes, whatever the input order.
  T-I19   Invalid inputs and tampered outputs are refused with a structured error.
  INV-I1, INV-I2, INV-I4, INV-I6  Instance inventory invariants (WM section 7).

Eligibility is an INPUT of the assignment (the Defects 2.3 predicates need the defect transforms and are not implemented).
Every eligibility map in these tests is a stated test assumption, not a derived result. The pilot-sized tests use synthetic
question stand-ins (base_qid and qtype only) with the real Spec 5.2 table.
"""

import ast
import collections
import dataclasses
import glob
import json
import os
import re

import pytest

from ebr.common import canonical, ids, rng
from ebr.defects import assign as A
from ebr.inventory import instances as I
from ebr.questions import generate as Q
from ebr.split import split as S
from ebr.world import generate as g

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SALT = bytes(range(32))
Stub = collections.namedtuple("Stub", "base_qid qtype")
SPEC_COUNTS = {"T1": 15, "T2": 12, "T3": 20, "T4": 14, "T5": 12, "T6": 12, "T7": 15}


def pilot_questions():
    out, number = [], 0
    for qtype in A.QTYPES:
        for _ in range(SPEC_COUNTS[qtype]):
            number += 1
            out.append(Stub(f"q{number:03d}", qtype))
    return out


def everything_eligible(questions):  # test assumption: the cell counts, not eligibility, drive this run
    return {q.base_qid: A.MODES for q in questions}


def pilot_assignment(seed=4001):
    qs = pilot_questions()
    return qs, A.assign_defects(qs, everything_eligible(qs), A.SPEC_5_2_TABLE, assignment_seed=seed)


def cell_counts(qs, assignment):
    qtype = {q.base_qid: q.qtype for q in qs}
    counts = {}
    for row in assignment.rows:
        counts[(qtype[row.base_qid], row.mode)] = counts.get((qtype[row.base_qid], row.mode), 0) + 1
    return counts


def raises(exc, code, fn, *args, **kwargs):
    with pytest.raises(exc) as info:
        fn(*args, **kwargs)
    assert info.value.code == code, info.value
    return info.value


def toy_flow(seed=7):
    world = g.generate_world(json.load(open(os.path.join(REPO, "tests", "fixtures", "toy_config.json"), encoding="utf-8")), 1001)
    qs = Q.generate_questions(world, question_seed=seed, counts={"T1": 5, "T4": 5, "T7": 5})
    table = {("T1", "fatal"): 1, ("T1", "redundant"): 1, ("T1", "both_present"): 1, ("T1", "outdated_only_silent"): 1, ("T1", "near_miss"): 1,
             ("T4", "fatal"): 1, ("T4", "both_present"): 1, ("T4", "outdated_only_signalled"): 2, ("T4", "outdated_only_silent"): 1,
             ("T7", "near_miss"): 5}
    elig = {q.base_qid: (("near_miss",) if q.qtype == "T7" else A.MODES) for q in qs}  # test assumption
    assignment = A.assign_defects(qs, elig, table, assignment_seed=4001)
    split = S.split_questions(qs, assignment, split_seed=3001)
    return world, qs, elig, table, assignment, split


# --------------------------------------------------------------------------- T-I4: the table and the assignment


@pytest.mark.vp("T-I4")
def test_T_I4_the_spec_table_constant_matches_spec_5_2_row_column_and_grand_totals():
    rows = {t: sum(n for (qt, _), n in A.SPEC_5_2_TABLE.items() if qt == t) for t in A.QTYPES}
    assert rows == SPEC_COUNTS
    columns = {m: sum(n for (_, md), n in A.SPEC_5_2_TABLE.items() if md == m) for m in A.MODES}
    assert columns == {"fatal": 15, "redundant": 10, "both_present": 12, "outdated_only_signalled": 9, "outdated_only_silent": 4,
                       "near_miss": 25, "resolvable": 12, "genuine": 13}
    per_defect = {d: sum(n for (_, md), n in A.SPEC_5_2_TABLE.items() if A.MODE_TYPE[md] == d) for d in set(A.MODE_TYPE.values())}
    assert per_defect == {"missing": 25, "outdated": 25, "irrelevant": 25, "conflicting": 25}
    assert sum(A.SPEC_5_2_TABLE.values()) == 100


@pytest.mark.vp("T-I4")
def test_T_I4_the_pilot_assignment_cells_equal_the_spec_table_and_every_question_gets_one_mode():
    qs, assignment = pilot_assignment()
    assert len(assignment.rows) == 100 and [r.base_qid for r in assignment.rows] == sorted(q.base_qid for q in qs)
    counts = cell_counts(qs, assignment)
    assert counts == {cell: n for cell, n in A.SPEC_5_2_TABLE.items() if n > 0}
    assert sum(1 for r in assignment.rows if r.mode == "outdated_only_silent") == 4
    assert all(r.defect_type == A.MODE_TYPE[r.mode] for r in assignment.rows)
    assert assignment.accepted_attempt == 0 and assignment.rejected_attempts == ()


@pytest.mark.vp("T-I4")
def test_T_I4_eligibility_is_enforced_and_the_walk_prefers_the_most_constrained_cells():
    qs = [Stub(f"q{i:03d}", "T1") for i in range(1, 5)]
    table = {("T1", "fatal"): 1, ("T1", "redundant"): 1, ("T1", "both_present"): 1, ("T1", "near_miss"): 1}
    elig = {"q001": ("fatal", "redundant", "both_present", "near_miss"), "q002": ("fatal", "redundant"), "q003": ("fatal",), "q004": ("near_miss", "both_present")}
    for seed in range(20):
        result = A.assign_defects(qs, elig, table, assignment_seed=seed)
        for row in result.rows:
            assert row.mode in elig[row.base_qid]
        assert {r.mode for r in result.rows} == {m for (_, m) in table}
    assert {r.base_qid: r.mode for r in A.assign_defects(qs, elig, table, assignment_seed=0).rows}["q003"] == "fatal"


@pytest.mark.vp("T-I4")
def test_T_I4_cell_order_is_diagnostic_first_then_ascending_eligible_count_then_type_and_mode():
    table = {("T1", "fatal"): 1, ("T1", "outdated_only_silent"): 1, ("T4", "fatal"): 1, ("T4", "near_miss"): 1, ("T7", "near_miss"): 1, ("T4", "redundant"): 0}
    counts = {("T1", "fatal"): 9, ("T1", "outdated_only_silent"): 30, ("T4", "fatal"): 3, ("T4", "near_miss"): 3, ("T7", "near_miss"): 1, ("T4", "redundant"): 0}
    assert A._cell_order(table, counts) == [("T1", "outdated_only_silent"), ("T7", "near_miss"), ("T4", "fatal"), ("T4", "near_miss"), ("T1", "fatal")]


# --------------------------------------------------------------------------- retries and the trace


def clash_case():
    """Three questions, three cells, each eligible for two of the questions: some attempts dead-end, others succeed."""
    qs = [Stub("q001", "T1"), Stub("q002", "T1"), Stub("q003", "T1")]
    elig = {"q001": ("fatal", "both_present"), "q002": ("fatal", "redundant"), "q003": ("redundant", "both_present")}
    table = {("T1", "fatal"): 1, ("T1", "redundant"): 1, ("T1", "both_present"): 1}
    return qs, elig, table


@pytest.mark.vp("T-I1")
def test_T_I1_a_dead_end_restarts_with_the_next_attempt_and_the_trace_records_it():
    qs, elig, table = clash_case()
    results = {seed: A.assign_defects(qs, elig, table, assignment_seed=seed) for seed in range(40)}
    retried = [seed for seed, r in results.items() if r.accepted_attempt > 0]
    assert retried and any(r.accepted_attempt == 0 for r in results.values())
    r = results[retried[0]]
    assert r.rejected_attempts == tuple((k, "cell_infeasible") for k in range(r.accepted_attempt))
    trace = json.loads(A.assignment_trace_json_bytes(r))
    assert trace == {"accepted_attempt": r.accepted_attempt, "rejected_attempts": [{"attempt": k, "reason": "cell_infeasible"} for k in range(r.accepted_attempt)]}
    # the assignment file holds the rows only, so it carries no trace of the attempts
    assert b"attempt" not in A.assignment_json_bytes(r)
    for result in results.values():
        assert {x.base_qid: x.mode for x in result.rows}.keys() == {"q001", "q002", "q003"}
        assert sorted(x.mode for x in result.rows) == ["both_present", "fatal", "redundant"]


@pytest.mark.vp("T-I19")
def test_T_I19_an_assignment_that_cannot_be_completed_fails_after_all_attempts_and_a_short_cell_fails_at_once():
    qs = [Stub("q001", "T1"), Stub("q002", "T1")]
    both_need_q001 = {"q001": ("fatal", "redundant"), "q002": ()}
    table = {("T1", "fatal"): 1, ("T1", "redundant"): 1}
    error = raises(A.AssignmentError, "ATTEMPTS_EXHAUSTED", A.assign_defects, qs, both_need_q001, table, assignment_seed=1)
    assert str(A.MAX_ATTEMPTS) in error.message
    raises(A.AssignmentError, "CELL_UNSATISFIABLE", A.assign_defects, qs, {"q001": ("fatal",), "q002": ()}, {("T1", "fatal"): 2}, assignment_seed=1)
    assert A.MAX_ATTEMPTS == 100


# --------------------------------------------------------------------------- determinism and streams


@pytest.mark.vp("T-I1")
def test_T_I1_assignment_is_identical_across_runs_and_independent_of_input_order():
    qs, elig, table = clash_case()
    first = A.assignment_json_bytes(A.assign_defects(qs, elig, table, assignment_seed=5))
    reordered = A.assign_defects(list(reversed(qs)), dict(reversed(list(elig.items()))), dict(reversed(list(table.items()))), assignment_seed=5)
    assert first == A.assignment_json_bytes(reordered)
    pilot = pilot_questions()
    base = A.assign_defects(pilot, everything_eligible(pilot), A.SPEC_5_2_TABLE, assignment_seed=4001)
    flipped = A.assign_defects(list(reversed(pilot)), everything_eligible(pilot), dict(reversed(list(A.SPEC_5_2_TABLE.items()))), assignment_seed=4001)
    assert A.assignment_json_bytes(base) == A.assignment_json_bytes(flipped) and A.assignment_trace_json_bytes(base) == A.assignment_trace_json_bytes(flipped)
    assert len({A.assignment_json_bytes(pilot_assignment(s)[1]) for s in range(6)}) > 1  # the seed matters


@pytest.mark.vp("T-U6")
def test_T_U6_every_stream_key_assignment_and_split_open_is_in_the_catalogue():
    world, qs, elig, table, assignment, split = toy_flow()
    rng.reset_used_keys()
    assignment = A.assign_defects(qs, elig, table, assignment_seed=4001)
    S.split_questions(qs, assignment, split_seed=3001)
    keys = rng.used_keys()
    assert rng.uncatalogued(keys) == []
    assert any(k.startswith("assign/T1/") and "/attempt-0" in k for k in keys) and "split/remainder" in keys
    assert any(k.startswith("split/cell/T7/near_miss") for k in keys)


# --------------------------------------------------------------------------- T-I19: assignment inputs and tampering


@pytest.mark.vp("T-I19")
def test_T_I19_invalid_assignment_inputs_are_refused_with_the_reason():
    qs, elig, table = clash_case()

    def bad(code, questions=qs, eligibility=elig, tbl=table):
        raises(A.AssignmentError, code, A.assign_defects, questions, eligibility, tbl, assignment_seed=1)

    bad("QUESTION_INVALID", [Stub("", "T1")] + qs[1:], elig)
    bad("QUESTION_INVALID", [Stub("q001", "T9")] + qs[1:])
    bad("QUESTION_INVALID", [object()])
    bad("QUESTION_DUPLICATE", qs + [Stub("q001", "T1")])
    bad("QUESTIONS_EMPTY", [], {})
    bad("ELIGIBILITY_KEYS", eligibility={k: v for k, v in elig.items() if k != "q001"})
    bad("ELIGIBILITY_KEYS", eligibility={**elig, "q999": ()})
    bad("ELIGIBILITY_KEYS", eligibility=None)
    bad("ELIGIBILITY_MODES", eligibility={**elig, "q001": ("bogus",)})
    bad("ELIGIBILITY_MODES", eligibility={**elig, "q001": ("fatal", "fatal")})
    bad("ELIGIBILITY_MODES", eligibility={**elig, "q001": "fatal"})
    bad("TABLE_INVALID", tbl=[("T1", "fatal")])
    bad("TABLE_INVALID", tbl={**table, ("T1", "bogus"): 0})
    bad("TABLE_INVALID", tbl={**table, ("T9", "fatal"): 0})
    bad("TABLE_INVALID", tbl={**table, ("T1", "fatal"): -1})
    bad("TABLE_INVALID", tbl={**table, ("T1", "fatal"): True})
    bad("TABLE_INVALID", tbl={**table, ("T1", "fatal"): 1.0})
    bad("TABLE_INVALID", tbl={**table, "T1": 1})
    bad("TABLE_INVALID", tbl={**table, 5: 1})
    bad("TABLE_INVALID", tbl={**table, None: 1})
    bad("TABLE_ROW", tbl={("T1", "fatal"): 2, ("T1", "redundant"): 1, ("T1", "both_present"): 1})
    bad("TABLE_ROW", tbl={**table, ("T4", "fatal"): 1})


@pytest.mark.vp("T-I19")
def test_T_I19_validation_rejects_a_tampered_assignment_or_trace():
    qs, assignment = pilot_assignment()
    elig, table = everything_eligible(qs), A.SPEC_5_2_TABLE
    A.validate_assignment(assignment, qs, elig, table)

    def rejected(changed, code, e=elig):
        raises(A.AssignmentError, code, A.validate_assignment, changed, qs, e, table)

    rows = list(assignment.rows)
    rejected(dataclasses.replace(assignment, rows=tuple(rows[1:])), "ROWS")
    rejected(dataclasses.replace(assignment, rows=tuple(reversed(rows))), "ROWS")
    rejected(dataclasses.replace(assignment, rows=(dataclasses.replace(rows[0], defect_type="outdated" if rows[0].defect_type != "outdated" else "missing"),) + tuple(rows[1:])), "ROW_MODE")
    rejected(dataclasses.replace(assignment, rows=(dataclasses.replace(rows[0], mode="bogus"),) + tuple(rows[1:])), "ROW_MODE")
    narrowed = {**elig, rows[0].base_qid: tuple(m for m in A.MODES if m != rows[0].mode)}
    rejected(assignment, "NOT_ELIGIBLE", narrowed)
    other = next(r for r in rows if r.mode != rows[0].mode and r.defect_type == rows[0].defect_type)
    swapped = list(rows)
    swapped[0] = dataclasses.replace(rows[0], mode=other.mode)  # one cell gains a question, another loses it
    rejected(dataclasses.replace(assignment, rows=tuple(swapped)), "CELL_COUNT")
    rejected(dataclasses.replace(assignment, accepted_attempt=3), "TRACE")
    rejected(dataclasses.replace(assignment, accepted_attempt=100), "TRACE")
    # the accepted attempt is checked on its own, not only through the rejected list it implies
    rejected(dataclasses.replace(assignment, accepted_attempt=100, rejected_attempts=tuple((k, "cell_infeasible") for k in range(100))), "TRACE")
    rejected(dataclasses.replace(assignment, accepted_attempt=-1, rejected_attempts=()), "TRACE")
    rejected(dataclasses.replace(assignment, accepted_attempt=True), "TRACE")
    rejected(dataclasses.replace(assignment, accepted_attempt=1, rejected_attempts=((0, "other"),)), "TRACE")
    rejected(dataclasses.replace(assignment, accepted_attempt=2, rejected_attempts=((0, "cell_infeasible"),)), "TRACE")


# --------------------------------------------------------------------------- T-U8, T-I7: the split


def pilot_split(seed=3001, assignment_seed=4001):
    qs, assignment = pilot_assignment(assignment_seed)
    return qs, assignment, S.split_questions(qs, assignment, split_seed=seed)


@pytest.mark.vp("T-U8")
def test_T_U8_dev_is_exactly_60_the_t7_cell_gets_9_and_every_cell_is_floor_or_ceil_of_0_6n():
    qs, assignment, split = pilot_split()
    side = dict(split.rows)
    assert sum(v == "dev" for v in side.values()) == 60 and sum(v == "heldout" for v in side.values()) == 40
    qtype = {q.base_qid: q.qtype for q in qs}
    mode = {r.base_qid: r.mode for r in assignment.rows}
    cells = {}
    for qid, s_ in side.items():
        cell = cells.setdefault((qtype[qid], mode[qid]), [0, 0])
        cell[0] += 1
        cell[1] += s_ == "dev"
    for (t, m), (size, dev) in cells.items():
        assert (3 * size) // 5 <= dev <= -(-3 * size // 5), (t, m, size, dev)
    assert cells[("T7", "near_miss")] == [15, 9]
    assert split.cells == tuple((t, m, cells[(t, m)][0], cells[(t, m)][1]) for t, m in sorted(cells, key=lambda c: (A.QTYPES.index(c[0]), A.MODES.index(c[1]))))


@pytest.mark.vp("T-U8")
def test_T_U8_the_extra_dev_places_go_to_the_cells_with_the_largest_remainders():
    for seed in range(8):
        _, _, split = pilot_split(seed)
        got_ceil = {(t, m): dev > (3 * size) // 5 for t, m, size, dev in split.cells}
        remainder = {(t, m): (3 * size) % 5 for t, m, size, dev in split.cells}
        assert all(not got_ceil[c] or remainder[c] > 0 for c in got_ceil)  # a cell with no remainder is exact
        for a in got_ceil:
            for b in got_ceil:
                assert not (got_ceil[a] and not got_ceil[b] and remainder[b] > remainder[a]), (seed, a, b)
        assert sum(1 for c in got_ceil.values() if c) == sum(remainder.values()) // 5


@pytest.mark.vp("T-U8")
def test_T_U8_same_seed_same_allocation_a_different_split_seed_changes_membership_not_counts():
    qs, assignment, base = pilot_split(3001)
    again = S.split_questions(list(reversed(qs)), dataclasses.replace(assignment, rows=tuple(reversed(assignment.rows))), split_seed=3001)
    assert S.splits_json_bytes(base) == S.splits_json_bytes(again) and base.cells == again.cells
    members = {tuple(q for q, s_ in pilot_split(seed)[2].rows if s_ == "dev") for seed in range(6)}
    assert len(members) > 1
    for seed in range(6):
        result = pilot_split(seed)[2]
        assert sum(dev for _, _, _, dev in result.cells) == 60


@pytest.mark.vp("T-U8")
def test_T_U8_remainder_ties_are_broken_by_the_seeded_permutation():
    # four equal cells of size 3 (quota 1.8): floor 1 each, total 4 * 3 = 12 -> 3N/5 needs N=15 so add a cell of size 3
    qs = [Stub(f"q{i:03d}", "T1") for i in range(1, 16)]
    modes = ["fatal", "redundant", "both_present", "outdated_only_signalled", "near_miss"]
    table = {("T1", m): 3 for m in modes}
    assignment = A.assign_defects(qs, {q.base_qid: A.MODES for q in qs}, table, assignment_seed=1)
    winners = set()
    for seed in range(30):
        result = S.split_questions(qs, assignment, split_seed=seed)
        assert sum(dev for *_, dev in result.cells) == 9 and all(d in (1, 2) for *_, d in result.cells)
        winners.add(tuple(m for _, m, _, d in result.cells if d == 1))
    assert len(winners) > 1  # which cell is rounded down depends on the seed, and only on the seed


@pytest.mark.vp("T-I7")
def test_T_I7_all_instances_of_a_question_share_its_split_180_120_t7_9_6_and_r1_51_34():
    qs, assignment, split = pilot_split()
    instances = I.build_instances(qs, assignment, split, id_salt=SALT)
    assert len(instances) == 300
    side = dict(split.rows)
    by_question = {}
    for inst in instances:
        by_question.setdefault(inst.base_qid, set()).add(inst.split)
    assert all(by_question[qid] == {side[qid]} for qid in side)
    assert sum(i.split == "dev" for i in instances) == 180 and sum(i.split == "heldout" for i in instances) == 120
    t7 = {q.base_qid for q in qs if q.qtype == "T7"}
    assert sum(side[q] == "dev" for q in t7) == 9 and sum(side[q] == "heldout" for q in t7) == 6
    non_t7 = [q.base_qid for q in qs if q.qtype != "T7"]
    assert (sum(side[q] == "dev" for q in non_t7), sum(side[q] == "heldout" for q in non_t7)) == (51, 34)


@pytest.mark.vp("T-I19")
def test_T_I19_split_refuses_an_inexact_total_and_inconsistent_inputs():
    qs = [Stub(f"q{i:03d}", "T1") for i in range(1, 13)]  # 3 * 12 / 5 is not an integer
    assignment = A.assign_defects(qs, {q.base_qid: A.MODES for q in qs}, {("T1", "fatal"): 12}, assignment_seed=1)
    raises(S.SplitError, "TOTAL_NOT_EXACT", S.split_questions, qs, assignment, split_seed=1)
    raises(S.SplitError, "TOTAL_NOT_EXACT", S.split_questions, [], dataclasses.replace(assignment, rows=()), split_seed=1)
    qs5, assignment5, split5 = pilot_split()
    raises(S.SplitError, "ASSIGNMENT_MISMATCH", S.split_questions, qs5[1:], assignment5, split_seed=1)
    raises(S.SplitError, "ASSIGNMENT_MISMATCH", S.split_questions, qs5, dataclasses.replace(assignment5, rows=assignment5.rows[1:]), split_seed=1)
    raises(S.SplitError, "QUESTION_DUPLICATE", S.split_questions, qs5 + [qs5[0]], assignment5, split_seed=1)
    bad_mode = dataclasses.replace(assignment5, rows=(dataclasses.replace(assignment5.rows[0], mode="bogus"),) + assignment5.rows[1:])
    raises(S.SplitError, "CELL_INVALID", S.split_questions, qs5, bad_mode, split_seed=1)


@pytest.mark.vp("T-I19")
def test_T_I19_validation_rejects_a_tampered_split():
    qs, assignment, split = pilot_split()
    S.validate_split(split, qs, assignment)
    rows = list(split.rows)

    def rejected(result, code):
        raises(S.SplitError, code, S.validate_split, result, qs, assignment)

    rejected(dataclasses.replace(split, rows=tuple(rows[1:])), "ROWS")
    rejected(dataclasses.replace(split, rows=tuple(reversed(rows))), "ROWS")
    rejected(dataclasses.replace(split, rows=((rows[0][0], "test"),) + tuple(rows[1:])), "ROWS")
    flip = next(i for i, (_, s_) in enumerate(rows) if s_ == "dev")
    rejected(dataclasses.replace(split, rows=tuple((q, "heldout") if i == flip else (q, s_) for i, (q, s_) in enumerate(rows))), "TOTAL")
    qtype = {q.base_qid: q.qtype for q in qs}
    mode = {r.base_qid: r.mode for r in assignment.rows}
    t7 = [q for q, _ in rows if qtype[q] == "T7"]
    t7_dev = [q for q in t7 if dict(rows)[q] == "dev"]
    other_cell = [q for q, s_ in rows if qtype[q] != "T7" and s_ == "heldout"][0]
    moved = {**dict(rows), t7_dev[0]: "heldout", t7_dev[1]: "heldout", other_cell: "dev", [q for q, s_ in rows if qtype[q] != "T7" and s_ == "heldout"][1]: "dev"}
    rejected(dataclasses.replace(split, rows=tuple(sorted(moved.items()))), "CELL_BOUNDS")
    rejected(dataclasses.replace(split, cells=split.cells[:-1]), "REPORT")


@pytest.mark.vp("T-I1")
def test_T_I1_split_bytes_are_deterministic_and_have_exactly_the_documented_fields():
    _, _, split = pilot_split()
    data = S.splits_json_bytes(split)
    assert data == S.splits_json_bytes(pilot_split()[2])
    rows = json.loads(data)
    assert len(rows) == 100 and all(sorted(r) == ["base_qid", "split"] for r in rows) and [r["base_qid"] for r in rows] == sorted(r["base_qid"] for r in rows)
    assert json.loads(A.assignment_json_bytes(pilot_assignment()[1]))[0].keys() == {"base_qid", "defect_type", "mode"}


# --------------------------------------------------------------------------- the instance inventory


@pytest.mark.vp("INV-I1")
def test_INV_I1_every_question_has_one_clean_and_one_defect_instance_per_seed_with_the_same_mode():
    qs, assignment, split = pilot_split()
    instances = I.build_instances(qs, assignment, split, id_salt=SALT)
    assert len(instances) == 300 and sum(i.condition == "clean" for i in instances) == 100 and sum(i.condition == "defect" for i in instances) == 200
    mode = {r.base_qid: r for r in assignment.rows}
    variant = {"missing": "C_missing", "outdated": "C_outdated", "irrelevant": "C_irrelevant", "conflicting": "C_conflict"}
    for q in qs:
        mine = sorted(i.instance_key for i in instances if i.base_qid == q.base_qid)
        v = variant[mode[q.base_qid].defect_type]
        assert mine == sorted([f"{q.base_qid}@clean", f"{q.base_qid}@{v}@s11", f"{q.base_qid}@{v}@s23"])
    sample = next(i for i in instances if i.defect_seed == 23)
    assert sample.snapshot_key == sample.instance_key.split("@", 1)[1] and sample.variant in variant.values()
    assert next(i for i in instances if i.condition == "clean").snapshot_key == "clean"


@pytest.mark.vp("INV-I2")
def test_INV_I2_diagnostic_instances_are_the_silent_defect_instances_8_and_scored_are_292_with_196_per_set():
    qs, assignment, split = pilot_split()
    instances = I.build_instances(qs, assignment, split, id_salt=SALT)
    silent = {r.base_qid for r in assignment.rows if r.mode == "outdated_only_silent"}
    diagnostic = [i for i in instances if i.diagnostic]
    assert len(diagnostic) == 8 and {i.base_qid for i in diagnostic} == silent and all(i.condition == "defect" for i in diagnostic)
    assert all(i.scored == (not i.diagnostic) for i in instances) and sum(i.scored for i in instances) == 292
    for seed in (11, 23):
        evaluation_set = [i for i in instances if i.scored and (i.condition == "clean" or i.defect_seed == seed)]
        assert len(evaluation_set) == 196


@pytest.mark.vp("INV-I4")
def test_INV_I4_the_inventory_follows_the_split_per_question():
    world, qs, elig, table, assignment, split = toy_flow()
    instances = I.build_instances(qs, assignment, split, id_salt=world.id_salt)
    side = dict(split.rows)
    assert len(instances) == 45 and all(i.split == side[i.base_qid] for i in instances)
    assert sum(i.split == "dev" for i in instances) == 27 and sum(i.split == "heldout" for i in instances) == 18


@pytest.mark.vp("INV-I6")
def test_INV_I6_keys_are_unique_ids_are_unique_opaque_and_depend_on_the_salt():
    qs, assignment, split = pilot_split()
    instances = I.build_instances(qs, assignment, split, id_salt=SALT)
    assert len({i.instance_key for i in instances}) == 300 == len({i.instance_id for i in instances})
    assert all(ids.INSTANCE_ID_RE.match(i.instance_id) for i in instances)
    assert all(i.instance_id == ids.instance_id(SALT, i.instance_key) for i in instances)
    assert not any(i.base_qid in i.instance_id or "C_" in i.instance_id for i in instances)
    other = I.build_instances(qs, assignment, split, id_salt=bytes(32))
    assert {i.instance_id for i in other}.isdisjoint({i.instance_id for i in instances})
    assert I.instances_json_bytes(instances) == I.instances_json_bytes(I.build_instances(qs, assignment, split, id_salt=SALT))
    assert sorted(json.loads(I.instances_json_bytes(instances))[0]) == sorted(["instance_key", "instance_id", "base_qid", "condition", "variant", "defect_seed", "snapshot_key", "split", "diagnostic", "scored"])


@pytest.mark.vp("T-I10")
def test_T_I10_the_assignment_is_shared_across_the_two_defect_seeds_25_targets_per_variant():
    qs, assignment, split = pilot_split()
    instances = I.build_instances(qs, assignment, split, id_salt=SALT)
    for variant in ("C_missing", "C_outdated", "C_irrelevant", "C_conflict"):
        s11 = sorted(i.base_qid for i in instances if i.variant == variant and i.defect_seed == 11)
        s23 = sorted(i.base_qid for i in instances if i.variant == variant and i.defect_seed == 23)
        assert s11 == s23 and len(s11) == 25
    changed = I.build_instances(qs, assignment, split, id_salt=SALT, defect_seeds=(12, 23))
    assert {i.instance_key for i in changed if i.defect_seed == 23} == {i.instance_key for i in instances if i.defect_seed == 23}
    assert {i.instance_key for i in changed if i.defect_seed == 12}.isdisjoint({i.instance_key for i in instances})
    assert A.assignment_json_bytes(pilot_assignment()[1]) == A.assignment_json_bytes(pilot_assignment()[1])


@pytest.mark.vp("T-I19")
def test_T_I19_the_inventory_refuses_inconsistent_inputs_and_seeds():
    qs, assignment, split = pilot_split()
    raises(I.InventoryError, "INPUTS_DISAGREE", I.build_instances, qs[1:], assignment, split, id_salt=SALT)
    raises(I.InventoryError, "INPUTS_DISAGREE", I.build_instances, qs, dataclasses.replace(assignment, rows=assignment.rows[1:]), split, id_salt=SALT)
    raises(I.InventoryError, "INPUTS_DISAGREE", I.build_instances, qs, assignment, dataclasses.replace(split, rows=split.rows[1:]), id_salt=SALT)
    raises(I.InventoryError, "INPUTS_DISAGREE", I.build_instances, qs + [qs[0]], assignment, split, id_salt=SALT)
    bad_row = dataclasses.replace(assignment, rows=(dataclasses.replace(assignment.rows[0], defect_type="irrelevant" if assignment.rows[0].defect_type != "irrelevant" else "missing"),) + assignment.rows[1:])
    raises(I.InventoryError, "ROW_INVALID", I.build_instances, qs, bad_row, split, id_salt=SALT)
    raises(I.InventoryError, "ROW_INVALID", I.build_instances, qs, assignment, dataclasses.replace(split, rows=((split.rows[0][0], "test"),) + split.rows[1:]), id_salt=SALT)
    for seeds in ((), (11, 11), (-1, 3), (True,), (1.0,), "11", None):
        raises(I.InventoryError, "SEEDS_INVALID", I.build_instances, qs, assignment, split, id_salt=SALT, defect_seeds=seeds)


@pytest.mark.vp("T-I19")
def test_T_I19_validation_rejects_tampered_instances():
    qs, assignment, split = pilot_split()
    instances = I.build_instances(qs, assignment, split, id_salt=SALT)
    I.validate_instances(instances, qs, assignment, split)

    def rejected(changed, code):
        raises(I.InventoryError, code, I.validate_instances, tuple(changed), qs, assignment, split)

    items = list(instances)
    silent = next(i for i in items if i.diagnostic)
    clean = next(i for i in items if i.condition == "clean")
    at = items.index(clean)
    rejected(items[1:], "INV-I1")
    rejected(list(reversed(items)), "KEYS")
    rejected(items + [items[0]], "KEYS")
    rejected([dataclasses.replace(clean, instance_id="i_zz")] + items[1:] if at == 0 else [dataclasses.replace(items[0], instance_id="i_zz")] + items[1:], "IDS")
    rejected([dataclasses.replace(items[0], instance_id=items[1].instance_id)] + items[1:], "IDS")
    rejected([i for i in items if i.base_qid != items[0].base_qid], "COVERAGE")
    other_side = "heldout" if clean.split == "dev" else "dev"
    rejected([dataclasses.replace(i, split=other_side) if i is clean else i for i in items], "INV-I4")
    rejected([dataclasses.replace(i, diagnostic=False, scored=True) if i is silent else i for i in items], "INV-I2")
    rejected([dataclasses.replace(i, scored=True) if i is silent else i for i in items], "INV-I2")
    rejected([dataclasses.replace(i, condition="defect") if i is clean else i for i in items], "INV-I2")
    rejected([dataclasses.replace(i, snapshot_key="x") if i is clean else i for i in items], "INV-I2")
    rejected([dataclasses.replace(i, defect_seed=99) if i is silent else i for i in items], "INV-I2")
    rejected([dataclasses.replace(i, variant="C_missing") if i is silent else i for i in items], "INV-I2")
    rejected([dataclasses.replace(i, diagnostic=True, scored=False) if i is clean else i for i in items], "INV-I2")
    rejected([dataclasses.replace(i, diagnostic=True) if i is clean else i for i in items], "INV-I2")  # scored flag still right
    rejected([dataclasses.replace(i, diagnostic=False) if i is silent else i for i in items], "INV-I2")  # scored flag still right


@pytest.mark.vp("T-I1")
def test_T_I1_golden_hashes_pin_the_walk_order_the_permutations_and_the_tie_breaks():
    """A change to a cell order, stream key, permutation use or tie-break changes these hashes (as the K1 vectors do)."""
    import hashlib

    def digest(data):
        return hashlib.sha256(data).hexdigest()

    qs, assignment, split = pilot_split()
    assert digest(A.assignment_json_bytes(assignment)) == "b095eb7a0bec46fd1186c3d0ee13c59fe4ded8e4965b6f08f3273bc67cc2931a"
    assert digest(S.splits_json_bytes(split)) == "dce1ee45177840738376d1c98bc62cb093459c46faf8cb646a0ead8bc1a1f76a"
    assert digest(I.instances_json_bytes(I.build_instances(qs, assignment, split, id_salt=SALT))) == "b4652bb66f2309e0e0cc8290a5f160e7b01c5b6540104675ce735fd60cb12be2"
    clash_qs, elig, table = clash_case()
    retried = A.assign_defects(clash_qs, elig, table, assignment_seed=3)
    assert retried.accepted_attempt == 1 and [r.mode for r in retried.rows] == ["fatal", "redundant", "both_present"]
    assert digest(A.assignment_trace_json_bytes(retried)) == "d49f19e60c800ac0ce7cfbc35958ca09176d71d67621c00089957db885cf6668"


# --------------------------------------------------------------------------- the toy flow with K7 questions


@pytest.mark.vp("T-I1")
def test_T_I1_the_k7_questions_flow_through_assignment_split_and_inventory_deterministically():
    first = toy_flow()
    second = toy_flow()
    assert A.assignment_json_bytes(first[4]) == A.assignment_json_bytes(second[4])
    assert S.splits_json_bytes(first[5]) == S.splits_json_bytes(second[5])
    assert I.instances_json_bytes(I.build_instances(first[1], first[4], first[5], id_salt=first[0].id_salt)) == \
        I.instances_json_bytes(I.build_instances(second[1], second[4], second[5], id_salt=second[0].id_salt))
    t7 = {q.base_qid for q in first[1] if q.qtype == "T7"}
    assert {r.mode for r in first[4].rows if r.base_qid in t7} == {"near_miss"}
    assert sum(1 for _, s_ in first[5].rows if s_ == "dev") == 9


@pytest.mark.vp("T-U8")
def test_T_U8_k8_traceability_every_test_maps_to_exactly_one_known_requirement():
    plan_text = open(os.path.join(REPO, "docs", "M1-VALIDATION-PLAN.md"), encoding="utf-8").read()
    wm_text = open(os.path.join(REPO, "docs", "M1-WORLD-MODEL-DESIGN.md"), encoding="utf-8").read()
    known = {"T-U8", "T-I4", "T-I7", "T-I10", "T-U6", "T-I1", "T-I19", "INV-I1", "INV-I2", "INV-I4", "INV-I6"}
    for requirement in sorted(known):
        source = wm_text if requirement.startswith("INV-") else plan_text
        assert re.search(rf"^\| {re.escape(requirement)} \|", source, flags=re.M), requirement
    covered, count = set(), 0
    for path in sorted(glob.glob(os.path.join(HERE, "test_k8_*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_") and "k8_traceability" not in node.name:
                ids_ = {d.args[0].value for d in node.decorator_list
                        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "vp"}
                assert len(ids_) == 1 and ids_ <= known, (path, node.name, ids_)
                assert node.name.startswith("test_" + next(iter(ids_)).replace("-", "_") + "_"), node.name
                covered |= ids_
                count += 1
    assert covered == known and count > 0, sorted(known - covered)
