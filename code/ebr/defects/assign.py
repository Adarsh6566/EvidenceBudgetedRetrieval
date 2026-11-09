"""Defect assignment (S5, K8): which base question receives which defect mode (Spec 5.2; Gen 3.4 step 2; WM 3.9).

``assign_defects`` is a deterministic walk with a bounded retry index, not re-seeding:

* The Spec 5.2 table (cells = question type x mode, with a count) is a parameter. ``SPEC_5_2_TABLE`` is the pilot table.
* Cells are filled in a fixed order: the diagnostic cells (``outdated_only_silent``) first, then the other cells by
  ascending number of eligible questions. Cells of the same rank are ordered by type (T1..T7), then by mode (table column
  order). The tie rule is a provisional reading of "diagnostic and most constrained first, then by ascending number of
  eligible questions" (Gen 3.4); the eligible count is taken before any assignment.
* A cell takes its first ``n`` questions, skipping those already assigned, from the permutation of its eligible questions
  given by the stream ``assign/<qtype>/<mode>/attempt-<k>`` (the eligible questions in base_qid order are permuted).
* If a cell cannot be filled the whole assignment restarts with ``attempt-<k+1>``, up to ``attempt-99``; then it fails and
  nothing is returned. The accepted attempt and the rejected attempts (reason ``cell_infeasible``) form the trace
  (``assignment_trace.json``); ``assignment.json`` holds only the rows, so its hash does not depend on the attempt index.

**Eligibility is an input, not computed.** Which question may receive which mode comes from the Defects 2.3 predicates
(hitting sets, admissible removal sets, the distractor pool, authority placements), which need the defect transforms (K9)
and are not implemented. ``eligibility`` maps every base_qid to the modes it may receive; this module only enforces it. The
Spec 5.3 disjointness of the modified facts (INV-D11 and the D1 to D3 comparison-unit decision) is not checked here: it
needs the candidate sets ``cand(q, mode)``. File layouts (canonical JSON arrays sorted by base_qid) are provisional.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from ebr.common import canonical, rng

__all__ = [
    "AssignmentError", "AssignmentRow", "Assignment", "QTYPES", "MODES", "MODE_TYPE", "DIAGNOSTIC_MODE", "SPEC_5_2_TABLE",
    "MAX_ATTEMPTS", "assign_defects", "validate_assignment", "assignment_json_bytes", "assignment_trace_json_bytes",
]

QTYPES = ("T1", "T2", "T3", "T4", "T5", "T6", "T7")
MODES = ("fatal", "redundant", "both_present", "outdated_only_signalled", "outdated_only_silent", "near_miss", "resolvable", "genuine")
MODE_TYPE = {
    "fatal": "missing", "redundant": "missing", "both_present": "outdated", "outdated_only_signalled": "outdated",
    "outdated_only_silent": "outdated", "near_miss": "irrelevant", "resolvable": "conflicting", "genuine": "conflicting",
}
DIAGNOSTIC_MODE = "outdated_only_silent"
MAX_ATTEMPTS = 100  # attempt-0 .. attempt-99
REJECT_REASON = "cell_infeasible"

# Spec 5.2, columns in MODES order: fatal, redundant, both, signalled, silent, near-miss, resolvable, genuine.
_SPEC_ROWS = {
    "T1": (3, 2, 2, 1, 1, 2, 2, 2), "T2": (2, 2, 1, 1, 0, 2, 2, 2), "T3": (4, 3, 2, 2, 1, 2, 3, 3), "T4": (2, 1, 5, 4, 2, 0, 0, 0),
    "T5": (2, 1, 2, 1, 0, 2, 2, 2), "T6": (2, 1, 0, 0, 0, 2, 3, 4), "T7": (0, 0, 0, 0, 0, 15, 0, 0),
}
SPEC_5_2_TABLE = {(qtype, mode): n for qtype, row in _SPEC_ROWS.items() for mode, n in zip(MODES, row)}


class AssignmentError(ValueError):
    def __init__(self, code: str, where: str, message: str) -> None:
        super().__init__(f"{code} at {where}: {message}")
        self.code = code
        self.where = where
        self.message = message


@dataclass(frozen=True)
class AssignmentRow:
    base_qid: str
    defect_type: str
    mode: str


@dataclass(frozen=True)
class Assignment:
    rows: tuple  # AssignmentRow, sorted by base_qid
    accepted_attempt: int
    rejected_attempts: tuple  # ((attempt, reason), ...)


def _cell_order(table: Mapping, eligible_count: Mapping) -> list:
    cells = [cell for cell in sorted(table, key=lambda c: (QTYPES.index(c[0]), MODES.index(c[1]))) if table[cell] > 0]
    return sorted(cells, key=lambda c: (c[1] != DIAGNOSTIC_MODE, eligible_count[c], QTYPES.index(c[0]), MODES.index(c[1])))


def _check_inputs(questions: Sequence, eligibility: Mapping, table: Mapping) -> dict:
    """Returns {base_qid: qtype} after checking the questions, the eligibility map and the table."""
    qtypes: dict = {}
    for q in questions:
        qid, qtype = getattr(q, "base_qid", None), getattr(q, "qtype", None)
        if not isinstance(qid, str) or not qid or qtype not in QTYPES:
            raise AssignmentError("QUESTION_INVALID", str(qid), f"a question needs a base_qid and a type in {list(QTYPES)}, got {qtype!r}")
        if qid in qtypes:
            raise AssignmentError("QUESTION_DUPLICATE", qid, "duplicate base_qid")
        qtypes[qid] = qtype
    if not qtypes:
        raise AssignmentError("QUESTIONS_EMPTY", "questions", "there are no questions to assign")
    if not isinstance(eligibility, Mapping) or sorted(eligibility) != sorted(qtypes):
        raise AssignmentError("ELIGIBILITY_KEYS", "eligibility", "eligibility must have exactly one entry per question")
    for qid in sorted(eligibility):
        modes = eligibility[qid]
        if not isinstance(modes, (tuple, list)) or any(m not in MODES for m in modes) or len(set(modes)) != len(modes):
            raise AssignmentError("ELIGIBILITY_MODES", qid, f"expected distinct modes from {list(MODES)}, got {modes!r}")
    if not isinstance(table, Mapping):
        raise AssignmentError("TABLE_INVALID", "table", "the table must map (qtype, mode) to a count")
    for cell in sorted(table, key=repr):
        n = table[cell]
        if (not isinstance(cell, tuple) or len(cell) != 2 or cell[0] not in QTYPES or cell[1] not in MODES
                or isinstance(n, bool) or not isinstance(n, int) or n < 0):
            raise AssignmentError("TABLE_INVALID", repr(cell), f"cells are (type, mode) with a non-negative integer count, got {n!r}")
    for qtype in QTYPES:
        have = sum(1 for t in qtypes.values() if t == qtype)
        want = sum(n for (t, _), n in table.items() if t == qtype)
        if have != want:
            raise AssignmentError("TABLE_ROW", qtype, f"the table assigns {want} {qtype} questions, there are {have}")
    return qtypes


def assign_defects(questions: Sequence, eligibility: Mapping, table: Mapping, *, assignment_seed: int) -> Assignment:
    """The deterministic assignment. Raises ``AssignmentError``; nothing is produced on failure."""
    qtypes = _check_inputs(questions, eligibility, table)
    eligible = {
        cell: sorted(qid for qid in qtypes if qtypes[qid] == cell[0] and cell[1] in eligibility[qid]) for cell in table
    }
    for cell in sorted(table, key=lambda c: (QTYPES.index(c[0]), MODES.index(c[1]))):
        if table[cell] > len(eligible[cell]):
            raise AssignmentError("CELL_UNSATISFIABLE", f"{cell[0]}/{cell[1]}", f"{table[cell]} needed, {len(eligible[cell])} eligible")
    order = _cell_order(table, {cell: len(eligible[cell]) for cell in table})
    rejected: list = []
    for attempt in range(MAX_ATTEMPTS):
        taken: dict = {}
        feasible = True
        for cell in order:
            pool = list(eligible[cell])
            rng.stream(assignment_seed, f"assign/{cell[0]}/{cell[1]}/attempt-{attempt}").shuffle(pool)
            chosen = [qid for qid in pool if qid not in taken][: table[cell]]
            if len(chosen) < table[cell]:
                feasible = False
                break
            for qid in chosen:
                taken[qid] = cell[1]
        if feasible:
            rows = tuple(AssignmentRow(qid, MODE_TYPE[taken[qid]], taken[qid]) for qid in sorted(taken))
            result = Assignment(rows, attempt, tuple(rejected))
            validate_assignment(result, questions, eligibility, table)
            return result
        rejected.append((attempt, REJECT_REASON))
    raise AssignmentError("ATTEMPTS_EXHAUSTED", "assignment", f"no feasible assignment in {MAX_ATTEMPTS} attempts")


def validate_assignment(assignment: Assignment, questions: Sequence, eligibility: Mapping, table: Mapping) -> None:
    """Rows against the questions, eligibility and table; the trace against the attempt rules. Raises ``AssignmentError``."""
    qtypes = _check_inputs(questions, eligibility, table)
    rows = assignment.rows
    if [r.base_qid for r in rows] != sorted(qtypes):
        raise AssignmentError("ROWS", "assignment", "exactly one row per question, sorted by base_qid")
    counts: dict = {}
    for r in rows:
        if r.mode not in MODES or r.defect_type != MODE_TYPE[r.mode]:
            raise AssignmentError("ROW_MODE", r.base_qid, f"mode {r.mode!r} with defect type {r.defect_type!r} is not a valid pair")
        if r.mode not in eligibility[r.base_qid]:
            raise AssignmentError("NOT_ELIGIBLE", r.base_qid, f"{r.mode} is not an eligible mode for this question")
        cell = (qtypes[r.base_qid], r.mode)
        counts[cell] = counts.get(cell, 0) + 1
    for cell in sorted(set(counts) | set(table), key=lambda c: (QTYPES.index(c[0]), MODES.index(c[1]))):
        if counts.get(cell, 0) != table.get(cell, 0):
            raise AssignmentError("CELL_COUNT", f"{cell[0]}/{cell[1]}", f"assigned {counts.get(cell, 0)}, the table says {table.get(cell, 0)}")
    accepted = assignment.accepted_attempt
    if isinstance(accepted, bool) or not isinstance(accepted, int) or not 0 <= accepted < MAX_ATTEMPTS:
        raise AssignmentError("TRACE", "accepted_attempt", f"expected 0 to {MAX_ATTEMPTS - 1}, got {accepted!r}")
    if tuple(assignment.rejected_attempts) != tuple((k, REJECT_REASON) for k in range(accepted)):
        raise AssignmentError("TRACE", "rejected_attempts", "the rejected attempts must be 0..accepted-1, each 'cell_infeasible'")


def assignment_json_bytes(assignment: Assignment) -> bytes:
    """``assignment.json``: the rows only (WM 3.9), so the hash is independent of the attempt index."""
    return canonical.canonical_bytes([{"base_qid": r.base_qid, "defect_type": r.defect_type, "mode": r.mode} for r in assignment.rows])


def assignment_trace_json_bytes(assignment: Assignment) -> bytes:
    """``assignment_trace.json``: ``accepted_attempt`` and ``rejected_attempts`` (Gen 3.4, Reg C-3)."""
    return canonical.canonical_bytes({
        "accepted_attempt": assignment.accepted_attempt,
        "rejected_attempts": [{"attempt": k, "reason": reason} for k, reason in assignment.rejected_attempts],
    })
