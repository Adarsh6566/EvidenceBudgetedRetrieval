"""World-model records, K2 stable subset (M1-WORLD-MODEL-DESIGN sections 3.1, 3.2, 3.4 and 6).

Records (frozen dataclasses; an invalid record raises ``SchemaError(record_type, field)`` at construction):

* ``Entity``        team, person, service, endpoint, api_version, policy
* ``Fact``          typed value, unit, validity interval, supersedes, chain_id, fact_kind, derived_from.
                    A relation is a Fact with ``fact_kind == "relation"`` and ``value.t == "entity"``; a history
                    chain is the set of Facts sharing a ``chain_id`` (``validate_chain``, INV-W2). WM defines no
                    separate Relation or History record.
* ``EvidenceUnit``  ``unit_kind`` ``text`` and ``ownership_row`` only.

Strict exclusions (K2 boundary): ``record_row`` / ``index_entry`` EUs, ``field_bindings`` / ``field_spans`` /
``counterfact_fields`` / partition fields, incident, deployment and meeting entities and facts, render plans,
documents, blocks, chunks, questions, gold, manifests, defect transforms, and the WM section 3.4.1
role-assignment function. No ``SCHEMA_VERSION`` constant exists: ``schema_version`` is unresolved
(Reg C-3 items 4 and 5), so the compatibility rule (WM section 6) takes injected versions.

Reference-date handling: a single record cannot know the world's reference date (``configs/world/pilot``
holds it), so ``valid_from <= reference_date`` and "``valid_to`` is null iff current at the reference date"
are checked by ``validate_facts``. This module also reads ``valid_to`` as the exclusive end of the interval
(WM INV-W2: ``valid_to`` of a link equals ``valid_from`` of its successor), so an ended fact must have
``valid_to <= reference_date``. This reading is an implementation convention.

Implementation conventions in this module (the WM text is silent or ambiguous; none changes approved semantics):

* "relation iff ``value.t = entity``" and "derived iff ``derived_from`` is non-empty" collide for an entity-valued
  derived fact; ``derived`` takes precedence.
* An ``ownership_row`` unit is a ``db`` row asserting a current ``fact`` (Reg D-3: ownership rows are current-only);
  a ``text`` unit never has source ``db``.
* ``role`` 'signal' / 'conflict' belong exactly to ``statement_kind`` 'signal' / 'counterfact' (WM 3.4.1 rules 1 and 2);
  an EU with origin 'clean' is a ``fact``; ``injected_by`` is set exactly when origin is 'injected' and reads
  ``<variant>:<base_qid>:<op_index>`` (variant such as ``C_conflict@s11``).
* ``block_key`` is ``<doc_key>#b<nnn>`` with at least three digits (WM section 2).
* Integer values are checked for type and unit only; per-attribute bounds come from the world config (K4).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable, Mapping, Optional, Sequence

from ebr.common.ids import DOC_ID_RE
from ebr.world import catalogue as cat

__all__ = [
    "SchemaError",
    "SchemaVersionError",
    "TypedValue",
    "Entity",
    "Fact",
    "EvidenceUnit",
    "RECORD_TYPES",
    "Compatibility",
    "LoadResult",
    "parse_semver",
    "check_schema_compatible",
    "load_records",
    "validate_entities",
    "validate_facts",
    "validate_chain",
    "validate_world",
    "validate_evidence_units",
    "canonical_entity_order",
]


class SchemaError(ValueError):
    """An invalid record or collection. ``record_type`` and ``field`` locate the first violation."""

    def __init__(self, record_type: str, field: str, message: str) -> None:
        super().__init__(f"{record_type}.{field}: {message}")
        self.record_type = record_type
        self.field = field
        self.message = message


class SchemaVersionError(ValueError):
    """A schema_version that is missing, malformed or incompatible (WM section 6)."""


# --------------------------------------------------------------------------- small validators

ENTITY_ID_RE = re.compile(r"^(team|person|svc|ep|apiver|policy):[a-z0-9-]+$")
_ANY_PREFIX_RE = re.compile(r"^([a-z]+):")
FACT_ID_RE = re.compile(r"^F\d{4}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_COUNTERFACT_RE = re.compile(r"^F\d{4}x\.s\d+$")
_SIGNAL_RE = re.compile(r"^F\d{4}sig\.s\d+$")
_EU_ID_RE = re.compile(r"^eu:(F\d{4}(?:x\.s\d+|sig\.s\d+)?):(docs|issues|meetings|api_specs|db):(\d+)$")
_INJECTED_BY_RE = re.compile(r"^[A-Za-z0-9_]+(?:@s\d+)?:q\d{3}:\d+$")
_SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")

STATEMENT_KINDS = ("fact", "counterfact", "signal")
ROLES = ("current", "superseded", "conflict", "distractor", "restatement", "signal")
SLOT_ROLES = ("current", "restatement")
ORIGINS = ("clean", "injected")
FACT_KINDS = ("attribute", "relation", "derived")
EU_UNIT_KINDS = ("text", "ownership_row")
EU_OUT_OF_SCOPE_UNIT_KINDS = ("record_row", "index_entry")
TEXT_SOURCES = ("docs", "issues", "meetings", "api_specs")


def _is_date(value: Any) -> bool:
    if not isinstance(value, str) or not _DATE_RE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_month(value: Any) -> bool:
    return isinstance(value, str) and _MONTH_RE.match(value) is not None


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _text(rt: str, fld: str, value: Any) -> str:
    """A non-empty NFC string without surrounding whitespace (WM section 5.2)."""
    if not isinstance(value, str):
        raise SchemaError(rt, fld, f"expected a string, got {type(value).__name__}")
    if value == "" or value != value.strip():
        raise SchemaError(rt, fld, "must be non-empty with no surrounding whitespace")
    if value != unicodedata.normalize("NFC", value):
        raise SchemaError(rt, fld, "must be NFC-normalised")
    return value


def _enum(rt: str, fld: str, value: Any, allowed: Sequence[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise SchemaError(rt, fld, f"unknown value {value!r}; expected one of {list(allowed)}")
    return value


def _date_field(rt: str, fld: str, value: Any) -> str:
    if not _is_date(value):
        raise SchemaError(rt, fld, f"expected an ISO calendar date YYYY-MM-DD, got {value!r}")
    return value


def _entity_id(rt: str, fld: str, value: Any) -> str:
    if not isinstance(value, str):
        raise SchemaError(rt, fld, f"expected an entity_id string, got {type(value).__name__}")
    prefix = _ANY_PREFIX_RE.match(value)
    if prefix and prefix.group(1) in cat.DEFERRED_PREFIXES:
        raise SchemaError(rt, fld, f"entity {value!r} is outside the K2 stable subset (incident, deployment, meeting)")
    if not ENTITY_ID_RE.match(value):
        raise SchemaError(rt, fld, f"{value!r} does not match {ENTITY_ID_RE.pattern}")
    return value


def _etype_of(entity_id: str) -> str:
    return cat.PREFIX_ETYPE[entity_id.split(":", 1)[0]]


def _strict_keys(
    rt: str, data: Any, required: Sequence[str], optional: Sequence[str], allow_unknown: bool
) -> tuple[str, ...]:
    """Check the key set of a record dict. Returns the tolerated unknown fields (sorted)."""
    if not isinstance(data, Mapping):
        raise SchemaError(rt, "<record>", f"expected an object, got {type(data).__name__}")
    for name in required:
        if name not in data:
            raise SchemaError(rt, name, "required field is missing")
    known = tuple(required) + tuple(optional)
    unknown = sorted(key for key in data if key not in known)
    if unknown and not allow_unknown:
        raise SchemaError(rt, str(unknown[0]), "unknown field")
    return tuple(unknown)


# --------------------------------------------------------------------------- typed values


@dataclass(frozen=True)
class TypedValue:
    """``{"t": enum{int, str, entity, date, month, enum}, "v": ...}`` (WM section 3.2)."""

    t: str
    v: Any

    @staticmethod
    def parse(rt: str, fld: str, data: Any) -> "TypedValue":
        if isinstance(data, TypedValue):
            data = {"t": data.t, "v": data.v}
        if not isinstance(data, Mapping) or sorted(data) != ["t", "v"]:
            raise SchemaError(rt, fld, 'a typed value is an object with exactly the keys "t" and "v"')
        t, v = data["t"], data["v"]
        if t not in cat.VALUE_TYPES:
            raise SchemaError(rt, fld, f"unknown value type {t!r}; expected one of {list(cat.VALUE_TYPES)}")
        if t == "int":
            if isinstance(v, float):
                raise SchemaError(rt, fld, "floats are not allowed; expected an integer")
            if not _is_int(v):
                raise SchemaError(rt, fld, f"expected an integer, got {type(v).__name__}")
        elif t in ("str", "enum"):
            _text(rt, fld, v)
        elif t == "entity":
            _entity_id(rt, fld, v)
        elif t == "date":
            _date_field(rt, fld, v)
        elif t == "month":
            if not _is_month(v):
                raise SchemaError(rt, fld, f"expected YYYY-MM, got {v!r}")
        return TypedValue(t, v)

    def to_dict(self) -> dict[str, Any]:
        return {"t": self.t, "v": self.v}


# --------------------------------------------------------------------------- Entity


@dataclass(frozen=True)
class Entity:
    """WM section 3.1, K2 subset."""

    entity_id: str
    etype: str
    name: str
    ordinal: int

    def __post_init__(self) -> None:
        rt = "Entity"
        _entity_id(rt, "entity_id", self.entity_id)
        if isinstance(self.etype, str) and self.etype in cat.DEFERRED_ETYPES:
            raise SchemaError(rt, "etype", f"{self.etype!r} is outside the K2 stable subset")
        _enum(rt, "etype", self.etype, cat.ETYPE_ORDER)
        if _etype_of(self.entity_id) != self.etype:
            raise SchemaError(rt, "etype", f"does not match the entity_id prefix of {self.entity_id!r}")
        _text(rt, "name", self.name)
        if not _is_int(self.ordinal) or self.ordinal < 0:
            raise SchemaError(rt, "ordinal", f"expected a non-negative integer, got {self.ordinal!r}")

    _FIELDS = ("entity_id", "etype", "name", "ordinal")

    @classmethod
    def _parse(cls, data: Any, allow_unknown: bool) -> tuple["Entity", tuple[str, ...]]:
        ignored = _strict_keys("Entity", data, cls._FIELDS, (), allow_unknown)
        return cls(**{name: data[name] for name in cls._FIELDS}), ignored

    @classmethod
    def from_dict(cls, data: Any, *, allow_unknown: bool = False) -> "Entity":
        return cls._parse(data, allow_unknown)[0]

    def to_dict(self) -> dict[str, Any]:
        return {"entity_id": self.entity_id, "etype": self.etype, "name": self.name, "ordinal": self.ordinal}


# --------------------------------------------------------------------------- Fact


@dataclass(frozen=True)
class Fact:
    """WM section 3.2, K2 subset. Relations and derived facts are ``fact_kind`` values of this record."""

    fact_id: str
    subject: str
    attribute: str
    value: TypedValue
    unit: Optional[str]
    valid_from: str
    valid_to: Optional[str]
    supersedes: Optional[str]
    authority_class: str
    chain_id: str
    fact_kind: str
    derived_from: tuple[str, ...]
    canonical_source: str

    def __post_init__(self) -> None:
        rt = "Fact"
        if not isinstance(self.fact_id, str) or not FACT_ID_RE.match(self.fact_id):
            raise SchemaError(rt, "fact_id", f"{self.fact_id!r} does not match {FACT_ID_RE.pattern}")
        _entity_id(rt, "subject", self.subject)
        etype = _etype_of(self.subject)
        spec = cat.attribute_spec(etype, self.attribute) if isinstance(self.attribute, str) else None
        if spec is None:
            allowed = [s.attribute for s in cat.attributes_for(etype)]
            raise SchemaError(rt, "attribute", f"{self.attribute!r} is not a K2 catalogue attribute of {etype}; allowed {allowed}")
        # value
        if not isinstance(self.value, TypedValue):
            raise SchemaError(rt, "value", "expected a TypedValue")
        TypedValue.parse(rt, "value", self.value)
        if self.value.t != spec.value.t:
            raise SchemaError(rt, "value", f"{etype}.{spec.attribute} takes a {spec.value.t} value, got {self.value.t}")
        if spec.value.t == "entity" and _etype_of(self.value.v) != spec.value.target_etype:
            raise SchemaError(rt, "value", f"must reference a {spec.value.target_etype} entity")
        if spec.value.t == "enum" and self.value.v not in spec.value.enum:
            raise SchemaError(rt, "value", f"{self.value.v!r} is not one of {list(spec.value.enum)}")
        # unit
        if spec.value.unit is None:
            if self.unit is not None:
                raise SchemaError(rt, "unit", f"{etype}.{spec.attribute} has no unit")
        elif self.unit != spec.value.unit:
            raise SchemaError(rt, "unit", f"{etype}.{spec.attribute} requires unit {spec.value.unit!r}, got {self.unit!r}")
        # validity interval
        _date_field(rt, "valid_from", self.valid_from)
        if self.valid_to is not None:
            _date_field(rt, "valid_to", self.valid_to)
            if self.valid_to <= self.valid_from:
                raise SchemaError(rt, "valid_to", "must be later than valid_from")
        # supersedes
        if self.supersedes is not None:
            if not isinstance(self.supersedes, str) or not FACT_ID_RE.match(self.supersedes):
                raise SchemaError(rt, "supersedes", f"{self.supersedes!r} does not match {FACT_ID_RE.pattern}")
            if self.supersedes == self.fact_id:
                raise SchemaError(rt, "supersedes", "a fact cannot supersede itself")
        # catalogue-determined fields (INV-W4)
        _enum(rt, "authority_class", self.authority_class, cat.AUTHORITY_CLASSES)
        if self.authority_class != spec.authority_class:
            raise SchemaError(rt, "authority_class", f"{etype}.{spec.attribute} is {spec.authority_class!r}, got {self.authority_class!r}")
        _enum(rt, "canonical_source", self.canonical_source, cat.CANONICAL_SOURCES)
        if self.canonical_source != spec.canonical_source:
            raise SchemaError(rt, "canonical_source", f"{etype}.{spec.attribute} is held in {spec.canonical_source!r}, got {self.canonical_source!r}")
        if self.chain_id != f"{self.subject}|{self.attribute}":
            raise SchemaError(rt, "chain_id", "must equal '<subject>|<attribute>'")
        # derived_from and fact_kind
        if not isinstance(self.derived_from, tuple):
            raise SchemaError(rt, "derived_from", "expected a tuple of fact_ids")
        seen: dict[str, None] = {}
        for item in self.derived_from:
            if not isinstance(item, str) or not FACT_ID_RE.match(item):
                raise SchemaError(rt, "derived_from", f"{item!r} does not match {FACT_ID_RE.pattern}")
            if item == self.fact_id or item in seen:
                raise SchemaError(rt, "derived_from", f"{item!r} is a self-reference or duplicate")
            seen[item] = None
        _enum(rt, "fact_kind", self.fact_kind, FACT_KINDS)
        # "relation iff value.t = entity" and "derived iff derived_from is non-empty" can both hold only if a
        # derived fact is not entity-valued; where they collide, derived takes precedence (module docstring).
        if self.derived_from:
            expected = "derived"
        elif self.value.t == "entity":
            expected = "relation"
        else:
            expected = "attribute"
        if self.fact_kind != expected:
            raise SchemaError(rt, "fact_kind", f"expected {expected!r} for this value and derived_from, got {self.fact_kind!r}")

    _REQUIRED = (
        "fact_id", "subject", "attribute", "value", "unit", "valid_from", "valid_to", "supersedes",
        "authority_class", "chain_id", "fact_kind", "derived_from", "canonical_source",
    )

    @property
    def is_relation(self) -> bool:
        return self.fact_kind == "relation" and self.value.t == "entity"

    @property
    def is_current(self) -> bool:
        return self.valid_to is None

    @classmethod
    def _parse(cls, data: Any, allow_unknown: bool) -> tuple["Fact", tuple[str, ...]]:
        ignored = _strict_keys("Fact", data, cls._REQUIRED, (), allow_unknown)
        kwargs = {name: data[name] for name in cls._REQUIRED}
        kwargs["value"] = TypedValue.parse("Fact", "value", data["value"])
        derived = data["derived_from"]
        if not isinstance(derived, (list, tuple)):
            raise SchemaError("Fact", "derived_from", "expected a list of fact_ids")
        kwargs["derived_from"] = tuple(derived)
        return cls(**kwargs), ignored

    @classmethod
    def from_dict(cls, data: Any, *, allow_unknown: bool = False) -> "Fact":
        return cls._parse(data, allow_unknown)[0]

    def to_dict(self) -> dict[str, Any]:
        return {
            "fact_id": self.fact_id, "subject": self.subject, "attribute": self.attribute,
            "value": self.value.to_dict(), "unit": self.unit, "valid_from": self.valid_from,
            "valid_to": self.valid_to, "supersedes": self.supersedes, "authority_class": self.authority_class,
            "chain_id": self.chain_id, "fact_kind": self.fact_kind, "derived_from": list(self.derived_from),
            "canonical_source": self.canonical_source,
        }


# --------------------------------------------------------------------------- EvidenceUnit (text and ownership_row)


@dataclass(frozen=True)
class EvidenceUnit:
    """WM section 3.4 for ``unit_kind`` in {text, ownership_row}. Row and index fields do not exist here."""

    eu_id: str
    fact_id: str
    statement_kind: str
    statement_ref: str
    doc_id: str
    doc_key: str
    block_key: str
    source: str
    char_start: int
    char_end: int
    asserted_value: Optional[TypedValue]
    doc_date: str
    role: str
    injected_by: Optional[str]
    unit_kind: str
    origin: str
    slot_eligible: bool

    def __post_init__(self) -> None:
        rt = "EvidenceUnit"
        if isinstance(self.unit_kind, str) and self.unit_kind in EU_OUT_OF_SCOPE_UNIT_KINDS:
            raise SchemaError(rt, "unit_kind", f"{self.unit_kind!r} is outside the K2 stable subset")
        _enum(rt, "unit_kind", self.unit_kind, EU_UNIT_KINDS)
        if not isinstance(self.fact_id, str) or not FACT_ID_RE.match(self.fact_id):
            raise SchemaError(rt, "fact_id", f"{self.fact_id!r} does not match {FACT_ID_RE.pattern}")
        _enum(rt, "statement_kind", self.statement_kind, STATEMENT_KINDS)
        if not isinstance(self.statement_ref, str):
            raise SchemaError(rt, "statement_ref", "expected a string")
        if self.statement_kind == "fact":
            ref_ok = self.statement_ref == self.fact_id
        elif self.statement_kind == "counterfact":
            ref_ok = bool(_COUNTERFACT_RE.match(self.statement_ref)) and self.statement_ref.startswith(self.fact_id + "x.s")
        else:
            ref_ok = bool(_SIGNAL_RE.match(self.statement_ref)) and self.statement_ref.startswith(self.fact_id + "sig.s")
        if not ref_ok:
            raise SchemaError(rt, "statement_ref", f"{self.statement_ref!r} is not valid for a {self.statement_kind} of {self.fact_id}")
        # eu_id: eu:<statement_ref>:<source>:<render_index> (Spec section 2.1)
        match = _EU_ID_RE.match(self.eu_id) if isinstance(self.eu_id, str) else None
        if match is None:
            raise SchemaError(rt, "eu_id", f"{self.eu_id!r} does not match eu:<fact|counterfact|signal id>:<source>:<render_index>")
        if match.group(1) != self.statement_ref:
            raise SchemaError(rt, "eu_id", "its id part must equal statement_ref")
        _enum(rt, "source", self.source, cat.CANONICAL_SOURCES)
        if match.group(2) != self.source:
            raise SchemaError(rt, "eu_id", "its source part must equal source")
        if not isinstance(self.doc_id, str) or not DOC_ID_RE.match(self.doc_id):
            raise SchemaError(rt, "doc_id", f"{self.doc_id!r} is not a public doc_id (d_ + 12 hex)")
        _text(rt, "doc_key", self.doc_key)
        _text(rt, "block_key", self.block_key)
        if not re.match(rf"^{re.escape(self.doc_key)}#b\d{{3,}}$", self.block_key):
            raise SchemaError(rt, "block_key", "must be '<doc_key>#b<nnn>'")
        if self.unit_kind == "ownership_row" and self.source != "db":
            raise SchemaError(rt, "source", "an ownership_row unit is a db row")
        if self.unit_kind == "text" and self.source not in TEXT_SOURCES:
            raise SchemaError(rt, "source", f"a text unit comes from one of {list(TEXT_SOURCES)}")
        if self.unit_kind == "ownership_row" and self.statement_kind != "fact":
            raise SchemaError(rt, "statement_kind", "an ownership_row unit asserts a current fact (Reg D-3: ownership rows are current-only)")
        for name in ("char_start", "char_end"):
            if not _is_int(getattr(self, name)):
                raise SchemaError(rt, name, f"expected an integer, got {getattr(self, name)!r}")
        if self.char_start < 0:
            raise SchemaError(rt, "char_start", "must be >= 0")
        if self.char_end <= self.char_start:
            raise SchemaError(rt, "char_end", "must be greater than char_start")
        # asserted_value
        if self.statement_kind == "signal":
            if self.asserted_value is not None:
                raise SchemaError(rt, "asserted_value", "a signal asserts no value (must be null)")
        else:
            if not isinstance(self.asserted_value, TypedValue):
                raise SchemaError(rt, "asserted_value", "expected a typed value")
            TypedValue.parse(rt, "asserted_value", self.asserted_value)
        if not (_is_date(self.doc_date) or _is_month(self.doc_date)):
            raise SchemaError(rt, "doc_date", f"expected YYYY-MM-DD or YYYY-MM, got {self.doc_date!r}")
        _enum(rt, "role", self.role, ROLES)
        _enum(rt, "origin", self.origin, ORIGINS)
        # statement kind, role and origin (WM section 3.4.1 rules 1 and 2; origin per Reg D-4)
        if (self.statement_kind == "signal") != (self.role == "signal"):
            raise SchemaError(rt, "role", "role 'signal' belongs exactly to statement_kind 'signal'")
        if (self.statement_kind == "counterfact") != (self.role == "conflict"):
            raise SchemaError(rt, "role", "role 'conflict' belongs exactly to statement_kind 'counterfact'")
        if self.origin == "clean" and self.statement_kind != "fact":
            raise SchemaError(rt, "origin", "counterfact and signal statements are created by defects (origin 'injected')")
        if (self.origin == "injected") != (self.injected_by is not None):
            raise SchemaError(rt, "injected_by", "must be set exactly when origin is 'injected'")
        if self.injected_by is not None and (
            not isinstance(self.injected_by, str) or not _INJECTED_BY_RE.match(self.injected_by)
        ):
            raise SchemaError(rt, "injected_by", f"{self.injected_by!r} is not '<variant>:<base_qid>:<op_index>'")
        # slot_eligible (WM section 3.4: for text and ownership_row units)
        if not isinstance(self.slot_eligible, bool):
            raise SchemaError(rt, "slot_eligible", f"expected a boolean, got {type(self.slot_eligible).__name__}")
        if self.slot_eligible != (self.role in SLOT_ROLES):
            raise SchemaError(rt, "slot_eligible", "must be true iff role is 'current' or 'restatement'")

    _REQUIRED = (
        "eu_id", "fact_id", "statement_kind", "statement_ref", "doc_id", "doc_key", "block_key", "source",
        "char_start", "char_end", "asserted_value", "doc_date", "role", "injected_by", "unit_kind", "origin",
        "slot_eligible",
    )

    @classmethod
    def _parse(cls, data: Any, allow_unknown: bool) -> tuple["EvidenceUnit", tuple[str, ...]]:
        ignored = _strict_keys("EvidenceUnit", data, cls._REQUIRED, (), allow_unknown)
        kwargs = {name: data[name] for name in cls._REQUIRED}
        if kwargs["asserted_value"] is not None:
            kwargs["asserted_value"] = TypedValue.parse("EvidenceUnit", "asserted_value", kwargs["asserted_value"])
        return cls(**kwargs), ignored

    @classmethod
    def from_dict(cls, data: Any, *, allow_unknown: bool = False) -> "EvidenceUnit":
        return cls._parse(data, allow_unknown)[0]

    def to_dict(self) -> dict[str, Any]:
        out = {name: getattr(self, name) for name in self._REQUIRED}
        out["asserted_value"] = None if self.asserted_value is None else self.asserted_value.to_dict()
        return out


RECORD_TYPES: dict[str, type] = {"Entity": Entity, "Fact": Fact, "EvidenceUnit": EvidenceUnit}


# --------------------------------------------------------------------------- versioning (WM section 6)


def parse_semver(version: Any) -> tuple[int, int, int]:
    if not isinstance(version, str):
        raise SchemaVersionError(f"schema_version must be a string, got {type(version).__name__}")
    match = _SEMVER_RE.match(version)
    if match is None:
        raise SchemaVersionError(f"schema_version {version!r} is not MAJOR.MINOR.PATCH")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


@dataclass(frozen=True)
class Compatibility:
    """``tolerates_unknown_fields`` is true only when the artifact's minor version is newer than the reader's."""

    tolerates_unknown_fields: bool


def check_schema_compatible(declared: Optional[str], supported: str) -> Compatibility:
    """WM section 6: a different or missing major is rejected; the same major is accepted.

    A newer minor may carry optional fields the reader does not know, so unknown fields are tolerated (and
    ignored) only in that case. An equal or older minor must match the reader's field set exactly.
    """
    if declared is None:
        raise SchemaVersionError("the artifact declares no schema_version")
    d_major, d_minor, _ = parse_semver(declared)
    s_major, s_minor, _ = parse_semver(supported)
    if d_major != s_major:
        raise SchemaVersionError(f"incompatible major version: artifact {declared}, reader {supported}")
    return Compatibility(tolerates_unknown_fields=d_minor > s_minor)


@dataclass(frozen=True)
class LoadResult:
    records: tuple
    ignored_fields: tuple[str, ...]


def load_records(
    record_type: str,
    records: Iterable[Any],
    *,
    declared_version: Optional[str],
    supported_version: str,
) -> LoadResult:
    """Parse record dicts under the compatibility rule. Both versions are injected: no default exists."""
    if record_type not in RECORD_TYPES:
        raise SchemaError(str(record_type), "<record_type>", f"unknown record type; expected one of {sorted(RECORD_TYPES)}")
    allow_unknown = check_schema_compatible(declared_version, supported_version).tolerates_unknown_fields
    cls = RECORD_TYPES[record_type]
    parsed = []
    ignored: dict[str, None] = {}
    for data in records:
        record, extra = cls._parse(data, allow_unknown)
        parsed.append(record)
        for name in extra:
            ignored[name] = None
    return LoadResult(tuple(parsed), tuple(sorted(ignored)))


# --------------------------------------------------------------------------- collections


def canonical_entity_order(entities: Iterable[Entity]) -> list[Entity]:
    """Entities by (etype order of WM section 3.1, ordinal) (WM section 5.1)."""
    return sorted(entities, key=lambda e: (cat.ETYPE_ORDER.index(e.etype), e.ordinal))


def validate_entities(entities: Sequence[Entity], *, expected_counts: Optional[Mapping[str, int]] = None) -> None:
    """Unique IDs, unique names within an etype, contiguous 0-based ordinals; optional counts (INV-W1)."""
    ids: dict[str, None] = {}
    names: dict[tuple[str, str], None] = {}
    by_type: dict[str, list[int]] = {}
    for entity in entities:
        if not isinstance(entity, Entity):
            raise SchemaError("Entity", "<record>", "expected an Entity")
        if entity.entity_id in ids:
            raise SchemaError("Entity", "entity_id", f"duplicate {entity.entity_id!r}")
        ids[entity.entity_id] = None
        if (entity.etype, entity.name) in names:
            raise SchemaError("Entity", "name", f"duplicate name {entity.name!r} within {entity.etype}")
        names[(entity.etype, entity.name)] = None
        by_type.setdefault(entity.etype, []).append(entity.ordinal)
    for etype in sorted(by_type):
        if sorted(by_type[etype]) != list(range(len(by_type[etype]))):
            raise SchemaError("Entity", "ordinal", f"ordinals of {etype} must be 0..{len(by_type[etype]) - 1} without gaps or repeats")
    if expected_counts is not None:
        for etype in sorted(expected_counts):
            if len(by_type.get(etype, [])) != expected_counts[etype]:
                raise SchemaError("Entity", "etype", f"{etype}: expected {expected_counts[etype]} entities, found {len(by_type.get(etype, []))}")


def validate_chain(facts: Sequence[Fact]) -> None:
    """INV-W2 for one history chain: one current fact, one acyclic ``supersedes`` line ordered by ``valid_from``,
    each link's ``valid_to`` equal to its successor's ``valid_from``, and history only where the catalogue allows."""
    if not facts:
        raise SchemaError("Fact", "chain_id", "a chain has at least one fact")
    chain_id = facts[0].chain_id
    by_id: dict[str, Fact] = {}
    for fact in facts:
        if fact.chain_id != chain_id:
            raise SchemaError("Fact", "chain_id", "all links of a chain share one chain_id")
        if fact.fact_id in by_id:
            raise SchemaError("Fact", "fact_id", f"duplicate {fact.fact_id!r} in chain {chain_id}")
        by_id[fact.fact_id] = fact
    spec = cat.attribute_spec(_etype_of(facts[0].subject), facts[0].attribute)
    if len(facts) > 1 and spec is not None and not spec.may_have_history:
        raise SchemaError("Fact", "supersedes", f"{chain_id} may not have history (catalogue)")
    currents = [f for f in facts if f.valid_to is None]
    if len(currents) != 1:
        raise SchemaError("Fact", "valid_to", f"{chain_id} must have exactly one current fact, found {len(currents)}")
    successor: dict[str, str] = {}
    roots = []
    for fact in facts:
        if fact.supersedes is None:
            roots.append(fact)
            continue
        if fact.supersedes not in by_id:
            raise SchemaError("Fact", "supersedes", f"{fact.fact_id} supersedes {fact.supersedes}, which is not in chain {chain_id}")
        if fact.supersedes in successor:
            raise SchemaError("Fact", "supersedes", f"{fact.supersedes} has two successors")
        successor[fact.supersedes] = fact.fact_id
    if len(roots) != 1:
        raise SchemaError("Fact", "supersedes", f"{chain_id} must have exactly one first link, found {len(roots)}")
    ordered = [roots[0]]
    while ordered[-1].fact_id in successor:
        nxt = by_id[successor[ordered[-1].fact_id]]
        if len(ordered) > len(facts):
            raise SchemaError("Fact", "supersedes", f"{chain_id} has a cycle")
        ordered.append(nxt)
    if len(ordered) != len(facts):
        raise SchemaError("Fact", "supersedes", f"{chain_id}: the supersedes links do not form a single chain (cycle or detached link)")
    for earlier, later in zip(ordered, ordered[1:]):
        if later.valid_from <= earlier.valid_from:
            raise SchemaError("Fact", "valid_from", f"{chain_id}: valid_from must increase along supersedes")
        if earlier.valid_to != later.valid_from:
            raise SchemaError("Fact", "valid_to", f"{chain_id}: valid_to of {earlier.fact_id} must equal valid_from of {later.fact_id}")
    if ordered[-1].valid_to is not None:
        raise SchemaError("Fact", "valid_to", f"{chain_id}: the last link must be the current fact")


def validate_facts(facts: Sequence[Fact], entities: Sequence[Entity], *, reference_date: str) -> None:
    """Cross-record checks for facts: references, relation targets, reference-date rules, derived_from, chains."""
    _date_field("Fact", "reference_date", reference_date)
    entity_by_id = {e.entity_id: e for e in entities}
    fact_by_id: dict[str, Fact] = {}
    for fact in facts:
        if not isinstance(fact, Fact):
            raise SchemaError("Fact", "<record>", "expected a Fact")
        if fact.fact_id in fact_by_id:
            raise SchemaError("Fact", "fact_id", f"duplicate {fact.fact_id!r}")
        fact_by_id[fact.fact_id] = fact
    for fact in facts:
        if fact.subject not in entity_by_id:
            raise SchemaError("Fact", "subject", f"{fact.fact_id}: {fact.subject!r} does not resolve to an entity")
        if fact.value.t == "entity":
            target = entity_by_id.get(fact.value.v)
            if target is None:
                raise SchemaError("Fact", "value", f"{fact.fact_id}: {fact.value.v!r} does not resolve to an entity")
        if fact.valid_from > reference_date:
            raise SchemaError("Fact", "valid_from", f"{fact.fact_id}: later than the reference date {reference_date}")
        if fact.valid_to is not None and fact.valid_to > reference_date:
            raise SchemaError("Fact", "valid_to", f"{fact.fact_id}: an ended fact must end on or before the reference date")
        for source in fact.derived_from:
            if source not in fact_by_id:
                raise SchemaError("Fact", "derived_from", f"{fact.fact_id}: {source!r} does not resolve to a fact")
    chains: dict[str, list[Fact]] = {}
    for fact in facts:
        chains.setdefault(fact.chain_id, []).append(fact)
    for chain_id in sorted(chains):
        validate_chain(chains[chain_id])


def validate_world(
    entities: Sequence[Entity],
    facts: Sequence[Fact],
    *,
    reference_date: str,
    expected_counts: Optional[Mapping[str, int]] = None,
) -> None:
    validate_entities(entities, expected_counts=expected_counts)
    validate_facts(facts, entities, reference_date=reference_date)


def validate_evidence_units(units: Sequence[EvidenceUnit], facts: Sequence[Fact]) -> None:
    """Cross-record eligibility checks: references, asserted values and role against fact validity."""
    fact_by_id = {f.fact_id: f for f in facts}
    seen: dict[str, None] = {}
    for unit in units:
        if not isinstance(unit, EvidenceUnit):
            raise SchemaError("EvidenceUnit", "<record>", "expected an EvidenceUnit")
        if unit.eu_id in seen:
            raise SchemaError("EvidenceUnit", "eu_id", f"duplicate {unit.eu_id!r}")
        seen[unit.eu_id] = None
        fact = fact_by_id.get(unit.fact_id)
        if fact is None:
            raise SchemaError("EvidenceUnit", "fact_id", f"{unit.eu_id}: {unit.fact_id!r} does not resolve to a fact")
        if unit.unit_kind == "ownership_row" and fact.canonical_source != "db":
            raise SchemaError("EvidenceUnit", "fact_id", f"{unit.eu_id}: an ownership_row asserts a db (ownership table) fact")
        if unit.statement_kind == "fact" and unit.asserted_value != fact.value:
            raise SchemaError("EvidenceUnit", "asserted_value", f"{unit.eu_id}: must equal the value of {fact.fact_id}")
        if unit.statement_kind == "counterfact":
            if unit.asserted_value.t != fact.value.t or unit.asserted_value.v == fact.value.v:
                raise SchemaError("EvidenceUnit", "asserted_value", f"{unit.eu_id}: a counterfact asserts a different value of the same type")
        if unit.role in SLOT_ROLES and not fact.is_current:
            raise SchemaError("EvidenceUnit", "role", f"{unit.eu_id}: role {unit.role!r} requires a current fact")
        if unit.role == "superseded" and fact.is_current:
            raise SchemaError("EvidenceUnit", "role", f"{unit.eu_id}: role 'superseded' requires a fact that is no longer current")
