"""Attribute catalogue, K2 stable subset (M1-WORLD-MODEL-DESIGN section 3.1 and 3.2.1).

In scope: the entity types team, person, service, endpoint, api_version and policy, including the ownership
facts ``owner_team``, ``lead`` and ``person.team`` (canonical source ``db``, the ``ownership`` table).

Deliberately NOT in this catalogue (K2 exclusions):

* ``incident`` and ``deployment`` entities and their attributes (database rows; ``closed`` is NULL-dependent;
  ``record`` authority class, OD-9). WM section 2's example ``inc:INC-0042`` also does not match the
  section 3.1 entity-ID pattern ``[a-z0-9-]+``.
* ``meeting`` entities and the ``meeting.date`` / ``meeting.attendee`` facts. The catalogue gives them no
  authority class ("-") while ``Fact.authority_class`` is a non-null enum, and a multi-valued ``attendee``
  conflicts with INV-W2's "exactly one current fact per chain".

The catalogue is data. Its order is the order of the WM section 3.2.1 table and is the canonical attribute
order used for fact-ID assignment (WM section 5.1).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

__all__ = [
    "ETYPE_ORDER",
    "ID_PREFIX",
    "PREFIX_ETYPE",
    "DEFERRED_ETYPES",
    "DEFERRED_PREFIXES",
    "AUTHORITY_CLASSES",
    "CANONICAL_SOURCES",
    "VALUE_TYPES",
    "ValueSpec",
    "AttributeSpec",
    "CATALOGUE",
    "attribute_spec",
    "attributes_for",
    "catalogue_index",
]

# Entity types in canonical order (WM section 3.1), restricted to the K2 subset.
ETYPE_ORDER: tuple[str, ...] = ("team", "person", "service", "endpoint", "api_version", "policy")

# Entity-ID prefix per entity type (WM section 3.1: ^(team|person|svc|ep|apiver|policy|inc|dep|mtg):...).
ID_PREFIX: dict[str, str] = {
    "team": "team",
    "person": "person",
    "service": "svc",
    "endpoint": "ep",
    "api_version": "apiver",
    "policy": "policy",
}
PREFIX_ETYPE: dict[str, str] = {
    "team": "team",
    "person": "person",
    "svc": "service",
    "ep": "endpoint",
    "apiver": "api_version",
    "policy": "policy",
}

# Entity types and ID prefixes that exist in WM but are outside the K2 subset.
DEFERRED_ETYPES: tuple[str, ...] = ("incident", "deployment", "meeting")
DEFERRED_PREFIXES: tuple[str, ...] = ("inc", "dep", "mtg")

AUTHORITY_CLASSES: tuple[str, ...] = ("api_behaviour", "policy", "org", "record")
CANONICAL_SOURCES: tuple[str, ...] = ("docs", "issues", "meetings", "api_specs", "db")
VALUE_TYPES: tuple[str, ...] = ("int", "str", "entity", "date", "month", "enum")


@dataclass(frozen=True)
class ValueSpec:
    """The value type an attribute carries. ``t`` is one of VALUE_TYPES."""

    t: str
    target_etype: Optional[str] = None  # for t == "entity"
    enum: tuple[str, ...] = ()  # for t == "enum"
    unit: Optional[str] = None  # for t == "int" attributes that have a unit


@dataclass(frozen=True)
class AttributeSpec:
    etype: str
    attribute: str
    value: ValueSpec
    authority_class: str
    canonical_source: str
    may_have_history: bool


def _a(etype, attribute, value, authority_class, canonical_source, may_have_history):
    return AttributeSpec(etype, attribute, value, authority_class, canonical_source, may_have_history)


# WM section 3.2.1, in table order, restricted to the K2 subset.
CATALOGUE: tuple[AttributeSpec, ...] = (
    _a("service", "owner_team", ValueSpec("entity", target_etype="team"), "org", "db", True),
    _a("service", "tier", ValueSpec("enum", enum=("tier-1", "tier-2", "tier-3")), "org", "docs", False),
    _a("service", "rate_limit_rps", ValueSpec("int", unit="rps"), "api_behaviour", "api_specs", True),
    _a("service", "retention_days", ValueSpec("int", unit="days"), "policy", "docs", True),
    _a("service", "region", ValueSpec("enum", enum=("eu-west", "us-east", "ap-south")), "org", "docs", False),
    _a("team", "lead", ValueSpec("entity", target_etype="person"), "org", "db", True),
    _a("team", "oncall_rotation", ValueSpec("enum", enum=("weekly", "biweekly")), "org", "docs", False),
    _a("person", "team", ValueSpec("entity", target_etype="team"), "org", "db", False),
    _a("person", "role", ValueSpec("enum", enum=("engineer", "manager", "sre", "pm")), "org", "docs", False),
    _a("endpoint", "served_by", ValueSpec("entity", target_etype="service"), "api_behaviour", "api_specs", False),
    _a("endpoint", "default_page_size", ValueSpec("int", unit="items"), "api_behaviour", "api_specs", True),
    _a("endpoint", "timeout_ms", ValueSpec("int", unit="ms"), "api_behaviour", "api_specs", True),
    _a("endpoint", "auth_scope", ValueSpec("str"), "api_behaviour", "api_specs", True),
    _a("api_version", "release_date", ValueSpec("date"), "api_behaviour", "api_specs", False),
    _a("policy", "subject_service", ValueSpec("entity", target_etype="service"), "policy", "docs", False),
    _a("policy", "value_days", ValueSpec("int", unit="days"), "policy", "docs", True),
    _a("policy", "effective_date", ValueSpec("date"), "policy", "docs", False),
)

_INDEX: dict[tuple[str, str], AttributeSpec] = {(spec.etype, spec.attribute): spec for spec in CATALOGUE}


def catalogue_index() -> dict[tuple[str, str], AttributeSpec]:
    """A copy of the (etype, attribute) -> spec index."""
    return dict(_INDEX)


def attribute_spec(etype: str, attribute: str) -> Optional[AttributeSpec]:
    """The catalogue entry for ``(etype, attribute)``, or ``None`` if the pair is not in the K2 subset."""
    return _INDEX.get((etype, attribute))


def attributes_for(etype: str) -> tuple[AttributeSpec, ...]:
    """Attributes of ``etype`` in canonical (table) order."""
    return tuple(spec for spec in CATALOGUE if spec.etype == etype)
