"""Defect transforms (S7, K9 stable subset): eligibility and plan operations for the ``missing`` defect.

Supported (Defects section 3.1, 3.2 and the Spec 5.1 ``Missing`` row):

* ``fatal``: pick one reserved slot of q's clean evidence (the minimal hitting set of a single alternative is any one slot),
  remove **every** block that states that fact anywhere in the corpus (including an unlisted restatement; X5), and remove a
  document left without any ``eu`` block (OD-16). Expected gold ``abstain``.
* ``redundant``: pick a reserved fact whose slot holds at least two evidence units and remove a proper, non-empty subset of
  them (realisation (b)); the alternative stays complete. Expected gold ``answer`` with the same value.

The seeded choices (the fact for ``fatal``/``redundant``, the size and members of the removed subset) are provisional
readings of "the seed chooses": they use ``defect/<mode>/<base_qid>/choice`` with the defect seed as the stream seed.

``cand(q, mode)`` (Defects 2.3): ``fatal``: the reserved facts of the path whose slot is non-empty and whose clean gold is
``answer``; ``redundant``: the reserved path facts with at least two slot units. Eligible iff ``cand`` is non-empty.
Realisation (a) of ``redundant`` (remove a whole alternative) needs a second alternative; K6 builds one alternative per
question, so it is not generated.

Blocked, and never silently approximated (``BLOCKED_MODES``): every mode that must ADD a statement. K5's renderer states
only current facts with role ``current``, its ``Document`` rejects injected origin and signal blocks, and the semantics are
open: ``outdated_only_signalled`` (OD-8 signal units), ``both_present`` and ``outdated_only_silent`` (a rendered superseded
statement, role ``superseded``), ``near_miss`` (distractor statements, role ``distractor``, and the question text used by the
D(q) ranking), ``resolvable`` and ``genuine`` (counterfacts, WM section 4 ``resolve()``, OD-7, the EU-ID form of counterfact
EUs). The ``outdated``, ``irrelevant`` and ``conflicting`` defect types therefore have no supported mode.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Optional, Sequence

from ebr.common import rng
from ebr.gold import compute as gold
from ebr.questions import generate as questions_mod
from ebr.world import schema as s

__all__ = [
    "DefectError", "Op", "Target", "SUPPORTED_MODES", "SUPPORTED_DEFECT_TYPES", "BLOCKED_MODES", "candidates", "eligible_modes",
    "eligibility_map", "plan_target",
]

SUPPORTED_MODES = ("fatal", "redundant")
SUPPORTED_DEFECT_TYPES = ("missing",)
BLOCKED_MODES = {
    "both_present": "adds a rendered superseded statement (role superseded); the K5 renderer states only current facts as role current",
    "outdated_only_signalled": "adds a signal block; signal units need OD-8, which is not approved",
    "outdated_only_silent": "removes the current statements and adds a rendered superseded statement; the K5 renderer cannot render one",
    "near_miss": "adds distractor statements (role distractor) chosen by lexical closeness to the question text, which does not exist yet",
    "resolvable": "adds a counterfact; needs WM section 4 resolve(), the counterfact EU-ID form (Spec 2.1 against WM 2) and OD-7",
    "genuine": "adds a counterfact that must tie under resolve(); same blockers as resolvable, plus the OD-3 per-side record",
}


class DefectError(ValueError):
    def __init__(self, code: str, where: str, message: str) -> None:
        super().__init__(f"{code} at {where}: {message}")
        self.code = code
        self.where = where
        self.message = message


@dataclass(frozen=True)
class Op:
    op: str  # remove_block | remove_document
    doc_key: str
    block_key: Optional[str]

    def to_dict(self) -> dict:
        return {"op": self.op, "doc_key": self.doc_key, "block_key": self.block_key}


@dataclass(frozen=True)
class Target:
    base_qid: str
    mode: str
    defect_type: str
    defect_seed: int
    candidate_fact_ids: tuple
    chosen_fact_id: str
    ops: tuple
    removed_eu_ids: tuple
    expected_gold_response_type: str
    stream_keys: tuple

    def to_dict(self) -> dict:
        return {
            "base_qid": self.base_qid, "mode": self.mode, "defect_type": self.defect_type, "defect_seed": self.defect_seed,
            "candidate_fact_ids": list(self.candidate_fact_ids), "chosen": {"fact_id": self.chosen_fact_id},
            "ops": [op.to_dict() for op in self.ops], "added_eu_ids": [], "removed_eu_ids": list(self.removed_eu_ids),
            "expected_gold_response_type": self.expected_gold_response_type, "stream_keys": list(self.stream_keys),
        }


def _slots(question, record: gold.GoldRecord) -> dict:
    """{fact_id: slot eu_ids} of the clean single alternative, or {} when q has no complete alternative."""
    if record.gold_response_type != "answer":
        return {}
    return dict(zip(question.path, record.required_evidence[0]))


def candidates(question, mode: str, record: gold.GoldRecord) -> tuple:
    """``cand(q, mode)`` for a supported mode (sorted fact IDs). Raises ``DefectError`` for a blocked or unknown mode."""
    if mode in BLOCKED_MODES:
        raise DefectError("MODE_BLOCKED", mode, BLOCKED_MODES[mode])
    if mode not in SUPPORTED_MODES:
        raise DefectError("MODE_UNKNOWN", str(mode), f"{mode!r} is not a defect mode")
    slots = _slots(question, record)
    reserved = set(question.reserved_fact_ids)
    need = 1 if mode == "fatal" else 2
    return tuple(sorted(f for f, slot in slots.items() if f in reserved and len(slot) >= need))


def eligible_modes(question, record: gold.GoldRecord) -> tuple:
    """The supported modes q is eligible for (in ``SUPPORTED_MODES`` order). Blocked modes are never listed: see ``BLOCKED_MODES``."""
    return tuple(mode for mode in SUPPORTED_MODES if candidates(question, mode, record))


def eligibility_map(questions: Sequence, world, eus: Sequence[s.EvidenceUnit]) -> dict:
    """{base_qid: eligible supported modes}, from the clean gold of every question; the input K8 expects.

    Modes in ``BLOCKED_MODES`` are absent for every question because they cannot be generated, not because the question
    fails their predicates (which are not evaluated).
    """
    queries = questions_mod.to_gold_queries(questions)
    records = gold.compute_all(queries, world, eus)
    by_id = {r.question_id: r for r in records}
    return {q.base_qid: eligible_modes(q, by_id[q.base_qid]) for q in questions}


def plan_target(question, mode: str, record: gold.GoldRecord, eus: Sequence[s.EvidenceUnit], plan, *, defect_seed: int) -> Target:
    """The operations for one target, computed from the clean artifacts and this target's stream only (Defects 1.4)."""
    cand = candidates(question, mode, record)
    where = question.base_qid
    if not cand:
        raise DefectError("NOT_ELIGIBLE", where, f"{where} is not eligible for {mode}")
    key = f"defect/{mode}/{question.base_qid}/choice"
    stream = rng.stream(defect_seed, key)
    chosen = stream.choice(list(cand))
    stating = sorted((u for u in eus if u.fact_id == chosen and u.statement_kind == "fact"), key=lambda u: u.eu_id)
    if mode == "fatal":
        removed = stating  # every statement of the fact, restatements included (Defects 3.1 step 2)
    else:
        slot = sorted(_slots(question, record)[chosen])
        by_id = {u.eu_id: u for u in stating}
        count = stream.randint(1, len(slot) - 1)  # a proper, non-empty subset
        removed = [by_id[i] for i in sorted(stream.sample(slot, count))]
    blocks = [Op("remove_block", u.doc_key, u.block_key) for u in removed]
    gone = {u.block_key for u in removed}
    ops = list(blocks)
    for document in plan.documents:
        left = [b for b in document.blocks if b.kind == "eu" and b.block_key not in gone]
        if any(u.doc_key == document.doc_key for u in removed) and not left:
            ops.append(Op("remove_document", document.doc_key, None))  # OD-16: no eu block left
    expected = "abstain" if mode == "fatal" else "answer"
    return Target(question.base_qid, mode, "missing", defect_seed, cand, chosen, tuple(ops), tuple(u.eu_id for u in removed), expected, (key,))
