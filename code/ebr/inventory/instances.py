"""Instance inventory (WM 3.9 ``Instance``; Spec 5.4), the part of S9 that K8 needs: ``instances.json``.

Every base question has three instances: one clean and one per defect seed, the two defect instances realising the
question's single assigned mode (Spec 5.2, 5.4). Keys follow WM section 2: ``<base_qid>@clean`` and
``<base_qid>@<variant>@s<seed>``; the snapshot key is ``clean`` or ``<variant>@s<seed>``; the public ``instance_id`` is the
K1 salted ID of the key. A defect instance is diagnostic iff its mode is ``outdated_only_silent``; diagnostic instances are
not scored. The variant names are the Spec 5.3 names (``conflicting`` defects live in ``C_conflict``).

NOT here (K10 owns them, in this module's later versions): ``evaluation_sets.json``, ``reuse_declarations.json``, sealing
and the dev / held-out gold partition. ``instances.json`` layout (a canonical JSON array sorted by instance_key) is
provisional.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from ebr.common import canonical, ids
from ebr.defects.assign import DIAGNOSTIC_MODE, MODES, MODE_TYPE
from ebr.split.split import DEV, HELDOUT

__all__ = ["InventoryError", "Instance", "DEFECT_VARIANT", "build_instances", "validate_instances", "instances_json_bytes"]

DEFECT_VARIANT = {"missing": "C_missing", "outdated": "C_outdated", "irrelevant": "C_irrelevant", "conflicting": "C_conflict"}
DEFAULT_SEEDS = (11, 23)


class InventoryError(ValueError):
    def __init__(self, code: str, where: str, message: str) -> None:
        super().__init__(f"{code} at {where}: {message}")
        self.code = code
        self.where = where
        self.message = message


@dataclass(frozen=True)
class Instance:
    instance_key: str
    instance_id: str
    base_qid: str
    condition: str  # clean | defect
    variant: str  # clean | C_<type>
    defect_seed: object  # None or int
    snapshot_key: str
    split: str
    diagnostic: bool
    scored: bool

    def to_dict(self) -> dict:
        return {
            "instance_key": self.instance_key, "instance_id": self.instance_id, "base_qid": self.base_qid,
            "condition": self.condition, "variant": self.variant, "defect_seed": self.defect_seed,
            "snapshot_key": self.snapshot_key, "split": self.split, "diagnostic": self.diagnostic, "scored": self.scored,
        }


def _check_seeds(defect_seeds: Sequence) -> tuple:
    if (not isinstance(defect_seeds, (tuple, list)) or len(defect_seeds) < 1 or len(set(defect_seeds)) != len(defect_seeds)
            or any(isinstance(s, bool) or not isinstance(s, int) or s < 0 for s in defect_seeds)):
        raise InventoryError("SEEDS_INVALID", "defect_seeds", f"expected distinct non-negative integers, got {defect_seeds!r}")
    return tuple(defect_seeds)


def build_instances(questions: Sequence, assignment, split, *, id_salt: bytes, defect_seeds: Sequence = DEFAULT_SEEDS) -> tuple:
    """The instances sorted by key. Raises ``InventoryError`` if the questions, assignment and split disagree."""
    seeds = _check_seeds(defect_seeds)
    qids = sorted(q.base_qid for q in questions)
    modes = {r.base_qid: r for r in assignment.rows}
    sides = dict(split.rows)
    if len(set(qids)) != len(qids) or sorted(modes) != qids or sorted(sides) != qids:
        raise InventoryError("INPUTS_DISAGREE", "inventory", "questions, assignment and split must cover the same base questions once")
    out = []
    for qid in qids:
        row, side = modes[qid], sides[qid]
        if row.mode not in MODES or MODE_TYPE[row.mode] != row.defect_type or row.defect_type not in DEFECT_VARIANT or side not in (DEV, HELDOUT):
            raise InventoryError("ROW_INVALID", qid, f"invalid assignment {row.defect_type!r}/{row.mode!r} or split {side!r}")
        key = f"{qid}@clean"
        out.append(Instance(key, ids.instance_id(id_salt, key), qid, "clean", "clean", None, "clean", side, False, True))
        variant = DEFECT_VARIANT[row.defect_type]
        diagnostic = row.mode == DIAGNOSTIC_MODE
        for seed in seeds:
            key = f"{qid}@{variant}@s{seed}"
            out.append(Instance(key, ids.instance_id(id_salt, key), qid, "defect", variant, seed, f"{variant}@s{seed}", side, diagnostic, not diagnostic))
    result = tuple(sorted(out, key=lambda i: i.instance_key))
    validate_instances(result, questions, assignment, split, defect_seeds=seeds)
    return result


def validate_instances(instances: Sequence, questions: Sequence, assignment, split, *, defect_seeds: Sequence = DEFAULT_SEEDS) -> None:
    """INV-I1, I2, I4 (per question) and I6 plus consistency with the assignment and split. Raises ``InventoryError``."""
    seeds = _check_seeds(defect_seeds)
    qids = sorted(q.base_qid for q in questions)
    modes = {r.base_qid: r for r in assignment.rows}
    sides = dict(split.rows)
    keys = [i.instance_key for i in instances]
    if keys != sorted(keys) or len(set(keys)) != len(keys):
        raise InventoryError("KEYS", "instances", "instance keys must be unique and sorted")
    public = [i.instance_id for i in instances]
    if len(set(public)) != len(public) or any(not ids.INSTANCE_ID_RE.match(p) for p in public):
        raise InventoryError("IDS", "instances", "instance_id values must be unique and opaque (i_ + 16 hex)")
    per_question: dict = {}
    for inst in instances:
        per_question.setdefault(inst.base_qid, []).append(inst)
    if sorted(per_question) != qids:
        raise InventoryError("COVERAGE", "instances", "every base question needs instances, and no others")
    for qid in qids:
        row = modes[qid]
        mine = sorted(per_question[qid], key=lambda i: i.instance_key)
        variant = DEFECT_VARIANT[row.defect_type]
        expected = sorted([f"{qid}@clean"] + [f"{qid}@{variant}@s{s}" for s in seeds])
        if [i.instance_key for i in mine] != expected:
            raise InventoryError("INV-I1", qid, f"expected instances {expected}")
        if {i.split for i in mine} != {sides[qid]}:
            raise InventoryError("INV-I4", qid, "all instances of a question must share its split")
        for inst in mine:
            clean = inst.instance_key.endswith("@clean")
            diagnostic = (not clean) and row.mode == DIAGNOSTIC_MODE
            shape = ("clean", "clean", None, "clean") if clean else ("defect", variant, int(inst.instance_key.rsplit("@s", 1)[1]), inst.instance_key.split("@", 1)[1])
            if ((inst.condition, inst.variant, inst.defect_seed, inst.snapshot_key) != shape or inst.diagnostic != diagnostic
                    or inst.scored != (not diagnostic)):
                raise InventoryError("INV-I2", inst.instance_key, "condition, variant, seed, snapshot key, diagnostic or scored flag is wrong")


def instances_json_bytes(instances: Sequence) -> bytes:
    return canonical.canonical_bytes([i.to_dict() for i in instances])
