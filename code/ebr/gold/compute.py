"""Gold function (K6 stable subset): the Spec section 6.1 gold record for clean-snapshot questions.

``compute_gold(query, world, eus)`` is a pure function of the question, the world model and the evidence-unit sidecar.
It reads the **world** for the answer (current facts from K3 ``resolve_world``) and the **sidecar** only for evidence
references; it never reads rendered text.

Supported (each row is stated in an approved document):

* Question types T1 to T4 with a fixed relation path of current, non-derived facts (Spec 2.3, 4.1; WM 3.7 ``path``) and
  answer kinds ``value``, ``entity`` and ``date``. The answer is the resolved value of the last path fact.
* T7 (world-unanswerable): gold ``abstain`` (Spec 6.2 row 2).
* Spec 6.2 rows 1, 2 and 4: ``answer`` when one alternative has every slot non-empty; ``abstain`` when no alternative is
  complete; ``diagnostic`` when no alternative is complete, an anchor has a surviving superseded EU but no current EU,
  and no signal EU exists. ``required_evidence`` is empty for abstain and diagnostic (Spec section 9: E* is empty for
  them).

Not supported, and refused with a ``GoldError`` rather than guessed:

* T5 (comparison) and T6 (aggregation): pairwise/threshold form (INV-C6), partitions (Reg D-6), the count states.
* ``answer_with_conflict`` and every counterfact EU: it needs WM section 4 ``resolve()`` (not implemented; OD-7, OD-9,
  OD-2), the defect manifest, the per-side record of Reg OD-3 item 3b (no field name), and the EU-ID form of
  counterfact EUs (Spec 2.1 against WM 2).
* Signal EUs and Spec 6.2 row 3 (``abstain`` when signalled): OD-8 is not approved.
* ``ownership_row`` EUs (OD-12), record rows and index entries, derived facts (OD-5), several alternatives per question.

Fields not produced, because no approved document fixes their form: ``aliases`` is always empty, ``gold_claims`` (the
claim wording), ``instance_id`` (the clean instance key form), ``plan_sha256`` in ``computed_from``, and an
``answer_schema`` for T7. ``gold_values`` holds the world value itself (an entity ID for an entity answer). The question
type to answer kind table of Spec 4.1 is not enforced beyond the kind agreeing with the value type of the last fact.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Optional, Sequence

from ebr.common import canonical
from ebr.world import precedence as prec
from ebr.world import schema as s
from ebr.world.generate import World, world_json_bytes

__all__ = [
    "GoldError", "GoldQuery", "GoldRecord", "compute_gold", "compute_all", "validate_gold", "gold_jsonl_bytes",
    "SUPPORTED_QTYPES", "SUPPORTED_RESPONSE_TYPES",
]

SUPPORTED_QTYPES = ("T1", "T2", "T3", "T4", "T7")
SUPPORTED_RESPONSE_TYPES = ("answer", "abstain", "diagnostic")
_HOPS = {"T1": (1, 1), "T2": (2, 2), "T3": (2, 3), "T4": (1, 2)}
_KINDS = ("value", "entity", "date")


class GoldError(ValueError):
    def __init__(self, code: str, where: str, message: str) -> None:
        super().__init__(f"{code} at {where}: {message}")
        self.code = code
        self.where = where
        self.message = message


@dataclass(frozen=True)
class GoldQuery:
    """The part of ``BaseQuestion`` (WM 3.7) that gold needs. Question text and templates are not involved."""

    question_id: str
    qtype: str
    answer_kind: Optional[str]  # value | entity | date; None for T7
    path: tuple = ()  # fact_ids in hop order
    anchor_fact_ids: tuple = ()
    entity_id: Optional[str] = None  # T7 only
    missing_attribute: Optional[str] = None  # T7 only


@dataclass(frozen=True)
class GoldRecord:
    question_id: str
    corpus_variant: str
    world_answerable: bool
    corpus_answerable: bool
    gold_response_type: str
    answer_schema: Optional[tuple]  # (("kind", k), ("unit", u)?), None for T7
    gold_values: tuple
    required_evidence: tuple  # alternatives -> slots -> eu_ids
    computed_from: tuple  # (("sidecar_sha256", h), ("world_sha256", h))

    def to_dict(self) -> dict:
        return {
            "question_id": self.question_id, "corpus_variant": self.corpus_variant, "defect": None,
            "world_answerable": self.world_answerable, "corpus_answerable": self.corpus_answerable,
            "gold_response_type": self.gold_response_type,
            "answer_schema": None if self.answer_schema is None else dict(self.answer_schema),
            "gold_values": list(self.gold_values), "aliases": {}, "numeric_tolerance": 0,
            "required_evidence": [
                {"alternative": f"A{i + 1}", "slots": [list(slot) for slot in alt]} for i, alt in enumerate(self.required_evidence)
            ],
            "conflict_evidence": None, "computed_from": dict(self.computed_from),
        }


# --------------------------------------------------------------------------- inputs


def _check_query(query: GoldQuery) -> None:
    if not isinstance(query, GoldQuery):
        raise GoldError("QUERY_TYPE", "<query>", "expected a GoldQuery")
    if not isinstance(query.question_id, str) or not query.question_id:
        raise GoldError("QUERY_ID", "<query>", "question_id must be a non-empty string")
    where = query.question_id
    if query.qtype in ("T5", "T6"):
        raise GoldError("UNSUPPORTED_QTYPE", where, f"{query.qtype} is not supported (comparison form INV-C6, partitions D-6)")
    if query.qtype not in SUPPORTED_QTYPES:
        raise GoldError("QTYPE_UNKNOWN", where, f"{query.qtype!r} is not a question type")
    if not isinstance(query.path, tuple) or not isinstance(query.anchor_fact_ids, tuple):
        raise GoldError("QUERY_TYPE", where, "path and anchor_fact_ids must be tuples")


def _check_eus(eus: Sequence[s.EvidenceUnit], world: World) -> None:
    try:
        s.validate_evidence_units(list(eus), list(world.facts))
    except s.SchemaError as exc:
        raise GoldError("EU_INVALID", "sidecar", str(exc)) from exc
    for unit in eus:
        if unit.role == "signal":
            raise GoldError("UNSUPPORTED_SIGNAL", unit.eu_id, "signal units need OD-8, which is not approved")
        if unit.statement_kind == "counterfact":
            raise GoldError("UNSUPPORTED_CONFLICT", unit.eu_id, "counterfact units need resolve(), the defect manifest and OD-3 item 3b")
        if unit.unit_kind != "text":
            raise GoldError("UNSUPPORTED_UNIT", unit.eu_id, f"unit_kind {unit.unit_kind!r} is not supported (ownership rows depend on OD-12)")


def _check_path(query: GoldQuery, facts: Mapping[str, s.Fact], current: Mapping[str, s.Fact]) -> tuple:
    where = query.question_id
    low, high = _HOPS[query.qtype]
    if not low <= len(query.path) <= high:
        raise GoldError("PATH_LENGTH", where, f"{query.qtype} has {low} to {high} hops, got {len(query.path)}")
    if len(set(query.path)) != len(query.path):
        raise GoldError("PATH_DUPLICATE", where, "a fact appears twice on the path")
    hops = []
    for fact_id in query.path:
        fact = facts.get(fact_id)
        if fact is None:
            raise GoldError("PATH_FACT_UNKNOWN", where, f"{fact_id!r} is not a fact of the world")
        if fact.fact_kind == "derived":
            raise GoldError("UNSUPPORTED_DERIVED", where, f"{fact_id} is a derived fact (OD-5)")
        if current[fact.chain_id].fact_id != fact_id:
            raise GoldError("PATH_NOT_CURRENT", where, f"{fact_id} is not the current fact of {fact.chain_id}")
        hops.append(fact)
    for before, after in zip(hops, hops[1:]):
        if before.value.t != "entity" or before.value.v != after.subject:
            raise GoldError("PATH_BROKEN", where, f"the value of {before.fact_id} is not the subject of {after.fact_id}")
    if not query.anchor_fact_ids or any(a not in query.path for a in query.anchor_fact_ids):
        raise GoldError("ANCHOR_INVALID", where, "anchor_fact_ids must be a non-empty subset of the path")
    last = hops[-1]
    if query.answer_kind not in _KINDS:
        raise GoldError("ANSWER_KIND", where, f"answer_kind must be one of {list(_KINDS)}, got {query.answer_kind!r}")
    if query.answer_kind in ("entity", "date"):
        agrees = last.value.t == query.answer_kind
    else:
        agrees = last.value.t not in ("entity", "date")
    if not agrees:
        raise GoldError("ANSWER_KIND", where, f"answer_kind {query.answer_kind!r} does not fit a {last.value.t} value")
    return tuple(hops)


def _check_t7(query: GoldQuery, world: World) -> None:
    where = query.question_id
    if query.path or query.anchor_fact_ids or query.answer_kind is not None:
        raise GoldError("T7_SHAPE", where, "a T7 question has no path, anchors or answer kind")
    if query.entity_id not in [e.entity_id for e in world.entities]:
        raise GoldError("T7_ENTITY", where, f"{query.entity_id!r} is not an entity of the world")
    if not isinstance(query.missing_attribute, str) or not query.missing_attribute:
        raise GoldError("T7_ATTRIBUTE", where, "missing_attribute must be a non-empty string")
    if any(f.subject == query.entity_id and f.attribute == query.missing_attribute for f in world.facts):
        raise GoldError("T7_DEFINED", where, f"the world defines {query.missing_attribute} for {query.entity_id}")


def _resolve(world: World, reference_date: str) -> dict:
    try:
        return prec.resolve_world(list(world.facts), reference_date=reference_date)
    except prec.HistoryError as exc:
        raise GoldError("HISTORY_INVALID", "world", str(exc)) from exc


def _slots(hops: Sequence[s.Fact], eus: Sequence[s.EvidenceUnit]) -> tuple:
    return tuple(
        tuple(sorted(u.eu_id for u in eus if u.fact_id == fact.fact_id and u.statement_kind == "fact" and u.slot_eligible))
        for fact in hops
    )


def _digests(world: World, eus: Sequence[s.EvidenceUnit]) -> tuple:
    sidecar = canonical.canonical_jsonl_bytes([u.to_dict() for u in eus], "eu_id")
    return (("sidecar_sha256", canonical.sha256_hex(sidecar)), ("world_sha256", canonical.sha256_hex(world_json_bytes(world))))


# --------------------------------------------------------------------------- the function


def compute_gold(query: GoldQuery, world: World, eus: Sequence[s.EvidenceUnit], *, reference_date: str = prec.SPEC_REFERENCE_DATE) -> GoldRecord:
    """The gold record of one clean-snapshot question. Raises ``GoldError`` for anything outside the supported subset."""
    _check_query(query)
    _check_eus(eus, world)
    current = _resolve(world, reference_date)
    facts = {f.fact_id: f for f in world.facts}
    computed_from = _digests(world, eus)
    if query.qtype == "T7":
        _check_t7(query, world)
        return GoldRecord(query.question_id, "clean", False, False, "abstain", None, (), (), computed_from)
    hops = _check_path(query, facts, current)
    slots = _slots(hops, eus)
    last = hops[-1]
    schema = (("kind", query.answer_kind),) + ((("unit", last.unit),) if last.unit is not None else ())
    if all(slots):
        return GoldRecord(query.question_id, "clean", True, True, "answer", schema, (last.value.v,), (slots,), computed_from)
    response = "abstain"
    for anchor_id in query.anchor_fact_ids:
        chain = [f.fact_id for f in world.facts if f.chain_id == facts[anchor_id].chain_id]
        stale = any(u.role == "superseded" and u.fact_id in chain for u in eus)
        if stale and not slots[query.path.index(anchor_id)]:
            response = "diagnostic"
    return GoldRecord(query.question_id, "clean", True, False, response, schema, (), (), computed_from)


def compute_all(queries: Sequence[GoldQuery], world: World, eus: Sequence[s.EvidenceUnit], *, reference_date: str = prec.SPEC_REFERENCE_DATE) -> tuple:
    """Gold records in question_id order. Duplicate question IDs are an error."""
    ids = [q.question_id for q in queries]
    if len(set(ids)) != len(ids):
        raise GoldError("QUERY_DUPLICATE", "queries", "question_id values must be unique")
    return tuple(compute_gold(q, world, eus, reference_date=reference_date) for q in sorted(queries, key=lambda q: q.question_id))


def gold_jsonl_bytes(records: Sequence[GoldRecord]) -> bytes:
    return canonical.canonical_jsonl_bytes([r.to_dict() for r in records], "question_id")


# --------------------------------------------------------------------------- validation


def validate_gold(record: GoldRecord, query: GoldQuery, world: World, eus: Sequence[s.EvidenceUnit], *, reference_date: str = prec.SPEC_REFERENCE_DATE) -> None:
    """Check a gold record against the world facts and the sidecar. Raises ``GoldError``; never recomputes the record."""
    where = record.question_id
    if record.question_id != query.question_id:
        raise GoldError("RECORD_QUESTION", where, "the record belongs to another question")
    if record.gold_response_type not in SUPPORTED_RESPONSE_TYPES:
        raise GoldError("RESPONSE_TYPE", where, f"{record.gold_response_type!r} is not a supported response type")
    if record.corpus_variant != "clean":
        raise GoldError("VARIANT", where, "only the clean snapshot is supported")
    if record.world_answerable != (query.qtype != "T7"):
        raise GoldError("WORLD_ANSWERABLE", where, "world_answerable disagrees with the question type")
    if record.gold_response_type != "answer":
        if record.gold_values or record.required_evidence or record.corpus_answerable:
            raise GoldError("ABSTAIN_SHAPE", where, "abstain and diagnostic carry no values or evidence and are not corpus-answerable")
        return
    if query.qtype == "T7" or not record.corpus_answerable:
        raise GoldError("ANSWER_SHAPE", where, "an answer needs a world-answerable, corpus-answerable question")
    by_eu = {u.eu_id: u for u in eus}
    facts = {f.fact_id: f for f in world.facts}
    last = facts[query.path[-1]]
    resolved = _resolve(world, reference_date)[last.chain_id]
    if record.gold_values != (resolved.value.v,):
        raise GoldError("VALUE", where, f"gold_values {list(record.gold_values)} differ from the current value of {last.chain_id}")
    if len(record.required_evidence) != 1 or len(record.required_evidence[0]) != len(query.path):
        raise GoldError("EVIDENCE_SHAPE", where, "expected one alternative with one slot per path fact")
    for fact_id, slot in zip(query.path, record.required_evidence[0]):
        if not slot or list(slot) != sorted(set(slot)):
            raise GoldError("SLOT", where, f"the slot of {fact_id} is empty, unsorted or has duplicates")
        for eu_id in slot:
            unit = by_eu.get(eu_id)
            if unit is None:
                raise GoldError("EVIDENCE_UNKNOWN", where, f"{eu_id} is not in the sidecar")
            if unit.statement_kind != "fact" or unit.fact_id != fact_id or not unit.slot_eligible or unit.role not in s.SLOT_ROLES:
                raise GoldError("EVIDENCE_MISMATCH", where, f"{eu_id} is not a slot-eligible statement of {fact_id}")
            if unit.asserted_value != facts[fact_id].value:
                raise GoldError("EVIDENCE_VALUE", where, f"{eu_id} asserts a different value than {fact_id}")
    if record.required_evidence[0] != _slots([facts[i] for i in query.path], eus):
        raise GoldError("EVIDENCE_INCOMPLETE", where, "a slot-eligible statement of a path fact is missing from its slot")
