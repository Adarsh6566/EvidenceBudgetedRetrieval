"""Dev / held-out split (S6, K8): largest-remainder allocation over the (type, mode) cells (Spec 8.1; Gen 3.6).

* Cells are (question type, assigned mode) with their sizes taken from the assignment. Each cell's dev quota is 3/5 of its
  size, in exact integer arithmetic: each cell gets ``floor(3n/5)`` dev places and the remaining places (up to 3N/5 in
  total) go to the cells with the largest fractional remainder ``(3n mod 5)/5``.
* Ties between equal remainders are broken by the stream ``split/remainder`` (one permutation of the cells in canonical
  order; the cell's position in it is its rank). This is a provisional reading of "ties are broken by split/remainder".
* Inside a cell, the dev members are the first ``k`` of the cell's members (base_qid order) permuted by
  ``split/cell/<qtype>/<mode>``.
* All three instances of a base question share its split (the split is per base question).
* Only the overall 3N/5 is exact (Spec 8.1: "only the overall 60/40 is exact"). For N not a multiple of 5 the target is not
  an integer and the Spec does not say how to round it, so such a total is refused rather than guessed.

The realised per-cell split is returned as ``cells`` (Spec 8.1 asks for it to be reported); ``splits.json`` holds only the
WM 3.9 rows ``base_qid, split``. File layout (a canonical JSON array sorted by base_qid) is provisional.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from ebr.common import canonical, rng
from ebr.defects.assign import MODES, QTYPES

__all__ = ["SplitError", "SplitResult", "split_questions", "validate_split", "splits_json_bytes", "DEV", "HELDOUT"]

DEV, HELDOUT = "dev", "heldout"
_NUM, _DEN = 3, 5  # dev quota 0.6


class SplitError(ValueError):
    def __init__(self, code: str, where: str, message: str) -> None:
        super().__init__(f"{code} at {where}: {message}")
        self.code = code
        self.where = where
        self.message = message


@dataclass(frozen=True)
class SplitResult:
    rows: tuple  # ((base_qid, split), ...) sorted by base_qid
    cells: tuple  # ((qtype, mode, size, dev), ...) in canonical cell order


def _cells(questions: Sequence, assignment) -> dict:
    """{(qtype, mode): [base_qid, ...]} with members sorted; checks that questions and assignment agree."""
    qtypes: dict = {}
    for q in questions:
        if q.base_qid in qtypes:
            raise SplitError("QUESTION_DUPLICATE", q.base_qid, "duplicate base_qid")
        qtypes[q.base_qid] = q.qtype
    modes = {r.base_qid: r.mode for r in assignment.rows}
    if sorted(modes) != sorted(qtypes) or len(modes) != len(assignment.rows):
        raise SplitError("ASSIGNMENT_MISMATCH", "assignment", "the assignment must have exactly one row per question")
    cells: dict = {}
    for qid in sorted(qtypes):
        if qtypes[qid] not in QTYPES or modes[qid] not in MODES:
            raise SplitError("CELL_INVALID", qid, f"unknown type {qtypes[qid]!r} or mode {modes[qid]!r}")
        cells.setdefault((qtypes[qid], modes[qid]), []).append(qid)
    return cells


def _order(cell: tuple) -> tuple:
    return QTYPES.index(cell[0]), MODES.index(cell[1])


def split_questions(questions: Sequence, assignment, *, split_seed: int) -> SplitResult:
    """The split. Raises ``SplitError``; for example if 3N/5 is not an integer."""
    cells = _cells(questions, assignment)
    total = sum(len(members) for members in cells.values())
    if total == 0 or (_NUM * total) % _DEN != 0:
        raise SplitError("TOTAL_NOT_EXACT", "questions", f"{_NUM}/{_DEN} of {total} questions is not an integer; the rounding is not specified")
    order = sorted(cells, key=_order)
    quota = {cell: _NUM * len(cells[cell]) // _DEN for cell in order}
    leftover = _NUM * total // _DEN - sum(quota.values())
    ranking = list(order)
    rng.stream(split_seed, "split/remainder").shuffle(ranking)
    rank = {cell: position for position, cell in enumerate(ranking)}
    by_remainder = sorted(order, key=lambda c: (-((_NUM * len(cells[c])) % _DEN), rank[c]))
    for cell in by_remainder[:leftover]:
        quota[cell] += 1
    dev: dict = {}
    for cell in order:
        members = list(cells[cell])
        rng.stream(split_seed, f"split/cell/{cell[0]}/{cell[1]}").shuffle(members)
        for qid in members[: quota[cell]]:
            dev[qid] = None
    rows = tuple((qid, DEV if qid in dev else HELDOUT) for qid in sorted(q for members in cells.values() for q in members))
    report = tuple((cell[0], cell[1], len(cells[cell]), quota[cell]) for cell in order)
    result = SplitResult(rows, report)
    validate_split(result, questions, assignment)
    return result


def validate_split(result: SplitResult, questions: Sequence, assignment) -> None:
    """Coverage, exact total, per-cell bounds and a consistent report. Raises ``SplitError``."""
    cells = _cells(questions, assignment)
    total = sum(len(members) for members in cells.values())
    if [qid for qid, _ in result.rows] != sorted(q for members in cells.values() for q in members):
        raise SplitError("ROWS", "splits", "exactly one row per question, sorted by base_qid")
    side = dict(result.rows)
    if any(value not in (DEV, HELDOUT) for value in side.values()):
        raise SplitError("ROWS", "splits", "split must be 'dev' or 'heldout'")
    if sum(1 for v in side.values() if v == DEV) != _NUM * total // _DEN:
        raise SplitError("TOTAL", "splits", f"dev must hold exactly {_NUM * total // _DEN} of {total} questions")
    expected = []
    for cell in sorted(cells, key=_order):
        size = len(cells[cell])
        dev = sum(1 for qid in cells[cell] if side[qid] == DEV)
        if not _NUM * size // _DEN <= dev <= -(-_NUM * size // _DEN):
            raise SplitError("CELL_BOUNDS", f"{cell[0]}/{cell[1]}", f"dev {dev} of {size} is outside floor/ceil of {_NUM}/{_DEN} of the cell")
        expected.append((cell[0], cell[1], size, dev))
    if tuple(expected) != tuple(result.cells):
        raise SplitError("REPORT", "cells", "the per-cell report does not match the rows")


def splits_json_bytes(result: SplitResult) -> bytes:
    """``splits.json``: the WM 3.9 rows ``base_qid, split``."""
    return canonical.canonical_bytes([{"base_qid": qid, "split": side} for qid, side in result.rows])
