"""Question generation (K7 stable subset): structural base questions for T1, T4 and T7, with K6 ``GoldQuery`` inputs.

``generate_questions(world, question_seed=..., counts=...)`` follows the Gen section 3.4 deterministic walk: for each
type, the candidate tuples are put in canonical (sorted) order, permuted by the stream ``questions/candidates/<qtype>``,
and accepted in that order while the rules below hold. There is no retry and no re-seeding: if a quota cannot be met the
call fails with ``QUOTA_EXHAUSTED`` (a declared input, the world config or the counts, must change).

Supported, each from an approved document:

* **T1** single fact (Spec 4.1: 1 hop, value answer): a current, non-derived, non-entity-valued fact.
* **T4** temporal (Spec 4.1; Gen 3.5: "all T4 anchors have history by type definition"): as T1, and the fact's chain has
  more than one link. Only the one-hop form is generated (the two-hop form does not say which hop carries the history).
* **T7** unanswerable by construction (Spec 4.1): a real entity and an attribute the world never defines for it.
* Acceptance rules of Gen 3.4 step 1 that are implemented: (a) F1 uniqueness (the fact is the single current fact of its
  chain, from K3), (b) the service-spread cap (Spec 4.3 step 2: no service in more than 25% of questions), (c) exclusivity
  (WM INV-Q5: no fact is on two questions' paths; reserved facts are the anchors, there are no derived facts).

Provisional conventions where the documents are silent (each pinned by a test):

* T7 attribute pool: attributes the catalogue defines for other entity types, minus those defined for this entity's type or
  stated for it. The Spec says only "an attribute the world model never defines".
* A question's ``services`` / ``teams`` are the service / team entities among its path subjects (and the T7 entity).
* Question IDs ``q001``... follow the order T1, T4, T7, then acceptance order within a type (WM 3.7 says "canonical order"
  and Gen 5.1 does not define it).
* Answer kind: ``date`` for a date value, else ``value`` (entity-valued facts are not T1/T4 candidates).

Not supported, and refused: T2, T3 (same-source against cross-source needs the hosting of every source, and filters F2, F3),
T5 and T6 (pairwise form INV-C6; partitions Reg D-6). Not produced: ``text``, ``template_id``, ``fillers``, ``text_sha256``
(no approved surface templates exist, and none are invented), ``eligible_modes`` (needs the defect predicates) and the
quota minima of Gen 3.5 (they need eligibility). Filters F2 to F4 are not run. All-services and all-teams coverage
(INV-Q2, second half) is not enforced. ``t7_entity_id`` is an added field: K6 needs the T7 entity and the WM 3.7
``fillers`` object is template-dependent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Mapping, Optional, Sequence

from ebr.common import canonical, rng
from ebr.gold.compute import GoldQuery
from ebr.world import catalogue as cat
from ebr.world import precedence as prec
from ebr.world import schema as s
from ebr.world.generate import World

__all__ = [
    "QuestionError", "Question", "SUPPORTED_QTYPES", "SPEC_SERVICE_SHARE", "generate_questions", "validate_questions",
    "to_gold_queries", "questions_jsonl_bytes",
]

SUPPORTED_QTYPES = ("T1", "T4", "T7")
BLOCKED_QTYPES = ("T2", "T3", "T5", "T6")
_WALK_ORDER = ("T4", "T1", "T7")  # Gen 3.4: most constrained first (T4, T6, T5, T3, T2, T1, T7), restricted to the supported types
_ID_RE = re.compile(r"^q\d{3}$")
SPEC_SERVICE_SHARE = (1, 4)  # Spec 4.3 step 2: no service in more than 25% of the questions


class QuestionError(ValueError):
    def __init__(self, code: str, where: str, message: str) -> None:
        super().__init__(f"{code} at {where}: {message}")
        self.code = code
        self.where = where
        self.message = message


@dataclass(frozen=True)
class Question:
    base_qid: str
    qtype: str
    candidate_key: str
    answer_kind: Optional[str]
    unit: Optional[str]
    path: tuple
    anchor_fact_ids: tuple
    reserved_fact_ids: tuple
    services: tuple
    teams: tuple
    world_answerable: bool
    t7_entity_id: Optional[str]
    t7_missing_attribute: Optional[str]

    def to_dict(self) -> dict:
        schema = None if self.answer_kind is None else {"kind": self.answer_kind, **({"unit": self.unit} if self.unit is not None else {})}
        return {
            "base_qid": self.base_qid, "qtype": self.qtype, "answer_schema": schema, "path": list(self.path),
            "anchor_fact_ids": list(self.anchor_fact_ids), "reserved_fact_ids": list(self.reserved_fact_ids),
            "services": list(self.services), "teams": list(self.teams), "world_answerable": self.world_answerable,
            "t7_entity_id": self.t7_entity_id, "t7_missing_attribute": self.t7_missing_attribute,
        }


# --------------------------------------------------------------------------- shared helpers


def _current(world: World) -> dict:
    try:
        return prec.resolve_world(list(world.facts))
    except prec.HistoryError as exc:
        raise QuestionError("HISTORY_INVALID", "world", str(exc)) from exc


def _cap(total: int, share: Optional[tuple]) -> Optional[int]:
    if share is None:
        return None
    if (not isinstance(share, tuple) or len(share) != 2 or any(isinstance(v, bool) or not isinstance(v, int) for v in share)
            or share[1] < 1 or not 0 < share[0] <= share[1]):
        raise QuestionError("SHARE_INVALID", "max_service_share", f"expected (num, den) with 0 < num <= den, got {share!r}")
    return share[0] * total // share[1]


def _kind(fact: s.Fact) -> str:
    return "date" if fact.value.t == "date" else "value"


def _involved(world: World, entity_ids: Sequence[str]) -> tuple:
    etypes = {e.entity_id: e.etype for e in world.entities}
    services = sorted({i for i in entity_ids if etypes.get(i) == "service"})
    teams = sorted({i for i in entity_ids if etypes.get(i) == "team"})
    return tuple(services), tuple(teams)


def _t7_pool(world: World, entity: s.Entity) -> list:
    own = {spec.attribute for spec in cat.attributes_for(entity.etype)}
    stated = {f.attribute for f in world.facts if f.subject == entity.entity_id}
    others = {spec.attribute for spec in cat.CATALOGUE if spec.etype != entity.etype}
    return sorted(others - own - stated)


def _candidate_ok(fact: s.Fact, history: Mapping[str, int], qtype: str) -> bool:
    if fact.fact_kind == "derived" or fact.value.t == "entity":
        return False
    return qtype == "T1" or history[fact.chain_id] > 1


# --------------------------------------------------------------------------- generation


def generate_questions(world: World, *, question_seed: int, counts: Mapping[str, int], max_service_share: Optional[tuple] = SPEC_SERVICE_SHARE) -> tuple:
    """The base questions, in ID order. Raises ``QuestionError`` for unsupported types, bad counts or an exhausted quota."""
    if not isinstance(counts, Mapping) or not counts:
        raise QuestionError("COUNTS_INVALID", "counts", "counts must be a non-empty mapping from question type to count")
    for qtype in sorted(counts):
        if qtype in BLOCKED_QTYPES:
            raise QuestionError("UNSUPPORTED_QTYPE", qtype, f"{qtype} is not supported (see the module docstring)")
        if qtype not in SUPPORTED_QTYPES:
            raise QuestionError("QTYPE_UNKNOWN", qtype, f"{qtype!r} is not a question type")
        if isinstance(counts[qtype], bool) or not isinstance(counts[qtype], int) or counts[qtype] < 0:
            raise QuestionError("COUNTS_INVALID", qtype, f"count must be a non-negative integer, got {counts[qtype]!r}")
    total = sum(counts.values())
    if not 1 <= total <= 999:
        raise QuestionError("COUNTS_INVALID", "counts", f"the total must be between 1 and 999, got {total}")
    cap = _cap(total, max_service_share)
    current = _current(world)
    history: dict = {}
    for fact in world.facts:
        history[fact.chain_id] = history.get(fact.chain_id, 0) + 1
    used_facts: dict = {}
    per_service: dict = {}
    accepted: dict = {qtype: [] for qtype in SUPPORTED_QTYPES}

    def admit(services: tuple) -> bool:
        return cap is None or all(per_service.get(svc, 0) + 1 <= cap for svc in services)

    def record(services: tuple) -> None:
        for svc in services:
            per_service[svc] = per_service.get(svc, 0) + 1

    for qtype in _WALK_ORDER:
        wanted = counts.get(qtype, 0)
        if wanted == 0:
            continue
        if qtype == "T7":
            candidates = sorted(e.entity_id for e in world.entities)
        else:
            candidates = sorted(f.fact_id for f in current.values() if _candidate_ok(f, history, qtype))
        rng.stream(question_seed, f"questions/candidates/{qtype}").shuffle(candidates)
        for key in candidates:
            if len(accepted[qtype]) == wanted:
                break
            if qtype == "T7":
                entity = next(e for e in world.entities if e.entity_id == key)
                pool = _t7_pool(world, entity)
                if not pool:
                    continue
                services, teams = _involved(world, [key])
                if not admit(services):
                    continue
                attribute = rng.stream(question_seed, f"questions/t7/{key}").choice(pool)
                record(services)
                accepted[qtype].append(Question("", "T7", f"{key}|{attribute}", None, None, (), (), (), services, teams, False, key, attribute))
                continue
            fact = next(f for f in current.values() if f.fact_id == key)
            services, teams = _involved(world, [fact.subject])
            if key in used_facts or not admit(services):
                continue
            used_facts[key] = None
            record(services)
            accepted[qtype].append(Question("", qtype, key, _kind(fact), fact.unit, (key,), (key,), (key,), services, teams, True, None, None))
        if len(accepted[qtype]) < wanted:
            raise QuestionError("QUOTA_EXHAUSTED", qtype, f"accepted {len(accepted[qtype])} of {wanted} {qtype} questions; change the counts or the world config")
    ordered = [q for qtype in SUPPORTED_QTYPES for q in accepted[qtype]]
    questions = tuple(_with_id(q, index + 1) for index, q in enumerate(ordered))
    validate_questions(questions, world, max_service_share=max_service_share)
    return questions


def _with_id(question: Question, number: int) -> Question:
    return replace(question, base_qid=f"q{number:03d}")


# --------------------------------------------------------------------------- validation


def validate_questions(questions: Sequence[Question], world: World, *, max_service_share: Optional[tuple] = SPEC_SERVICE_SHARE) -> None:
    """Check a question list against the world and the rules above. Raises ``QuestionError``; run before K6."""
    current = _current(world)
    history: dict = {}
    for fact in world.facts:
        history[fact.chain_id] = history.get(fact.chain_id, 0) + 1
    entities = {e.entity_id: e for e in world.entities}
    cap = _cap(len(questions), max_service_share)
    seen_ids: dict = {}
    seen_keys: dict = {}
    on_path: dict = {}
    per_service: dict = {}
    last_rank = 0
    for position, q in enumerate(questions):
        where = getattr(q, "base_qid", f"#{position}")
        if not isinstance(q, Question):
            raise QuestionError("QUESTION_TYPE", where, "expected a Question")
        if not _ID_RE.match(q.base_qid) or q.base_qid != f"q{position + 1:03d}":
            raise QuestionError("ID_ORDER", where, f"expected q{position + 1:03d}: ids must be consecutive from q001")
        if q.base_qid in seen_ids:
            raise QuestionError("ID_DUPLICATE", where, "duplicate base_qid")
        seen_ids[q.base_qid] = None
        if q.qtype not in SUPPORTED_QTYPES:
            raise QuestionError("UNSUPPORTED_QTYPE" if q.qtype in BLOCKED_QTYPES else "QTYPE_UNKNOWN", where, f"{q.qtype!r} is not a supported question type")
        rank = SUPPORTED_QTYPES.index(q.qtype)
        if rank < last_rank:
            raise QuestionError("ID_ORDER", where, "questions must be ordered T1, T4, T7")
        last_rank = rank
        if (q.qtype, q.candidate_key) in seen_keys:
            raise QuestionError("QUESTION_DUPLICATE", where, f"{q.qtype} {q.candidate_key} appears twice")
        seen_keys[(q.qtype, q.candidate_key)] = None
        if q.qtype == "T7":
            _check_t7(q, world, entities)
            members = [q.t7_entity_id]
        else:
            _check_fact_question(q, current, history)
            members = [_fact(world, q.path[0]).subject]
            for fact_id in q.path:
                if fact_id in on_path:
                    raise QuestionError("EXCLUSIVITY", where, f"{fact_id} is also on the path of {on_path[fact_id]} (INV-Q5)")
                on_path[fact_id] = q.base_qid
        if (q.services, q.teams) != _involved(world, members):
            raise QuestionError("SERVICES_TEAMS", where, "services and teams must be the sorted service and team entities of the question")
        for svc in q.services:
            per_service[svc] = per_service.get(svc, 0) + 1
            if cap is not None and per_service[svc] > cap:
                raise QuestionError("SERVICE_CAP", where, f"{svc} appears in more than {cap} of {len(questions)} questions")


def _fact(world: World, fact_id: str) -> s.Fact:
    return next(f for f in world.facts if f.fact_id == fact_id)


def _check_fact_question(q: Question, current: Mapping[str, s.Fact], history: Mapping[str, int]) -> None:
    where = q.base_qid
    if len(q.path) != 1 or q.anchor_fact_ids != q.path or q.reserved_fact_ids != q.path or q.candidate_key != q.path[0]:
        raise QuestionError("PATH_SHAPE", where, f"{q.qtype} has one hop; anchors, reserved facts and the key are that fact")
    fact = next((f for f in current.values() if f.fact_id == q.path[0]), None)
    if fact is None:
        raise QuestionError("PATH_FACT", where, f"{q.path[0]} is not the current fact of any chain")
    if not _candidate_ok(fact, history, q.qtype):
        raise QuestionError("PATH_FACT", where, f"{fact.fact_id} is not a valid {q.qtype} candidate (derived, entity-valued, or without history)")
    if (q.answer_kind, q.unit) != (_kind(fact), fact.unit):
        raise QuestionError("ANSWER_SCHEMA", where, f"expected kind {_kind(fact)!r} and unit {fact.unit!r}")
    if not q.world_answerable or q.t7_entity_id is not None or q.t7_missing_attribute is not None:
        raise QuestionError("FIELDS", where, f"a {q.qtype} question is world-answerable and has no T7 fields")


def _check_t7(q: Question, world: World, entities: Mapping[str, s.Entity]) -> None:
    where = q.base_qid
    if q.path or q.anchor_fact_ids or q.reserved_fact_ids or q.answer_kind is not None or q.unit is not None or q.world_answerable:
        raise QuestionError("FIELDS", where, "a T7 question has no path, anchors, reserved facts or answer schema and is not world-answerable")
    entity = entities.get(q.t7_entity_id)
    if entity is None:
        raise QuestionError("T7_ENTITY", where, f"{q.t7_entity_id!r} is not an entity of the world")
    if q.t7_missing_attribute not in _t7_pool(world, entity):
        raise QuestionError("T7_ATTRIBUTE", where, f"{q.t7_missing_attribute!r} is not an attribute the world leaves undefined for {entity.entity_id}")
    if q.candidate_key != f"{q.t7_entity_id}|{q.t7_missing_attribute}":
        raise QuestionError("T7_KEY", where, "candidate_key must be '<entity>|<attribute>'")


# --------------------------------------------------------------------------- outputs


def to_gold_queries(questions: Sequence[Question]) -> tuple:
    """The K6 ``GoldQuery`` of every question, same order."""
    return tuple(
        GoldQuery(q.base_qid, q.qtype, q.answer_kind, q.path, q.anchor_fact_ids, q.t7_entity_id, q.t7_missing_attribute)
        for q in questions
    )


def questions_jsonl_bytes(questions: Sequence[Question]) -> bytes:
    return canonical.canonical_jsonl_bytes([q.to_dict() for q in questions], "base_qid")
