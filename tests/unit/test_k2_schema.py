"""K2 tests for the world-model schema (Validation Plan T-U1 and T-U2).

  T-U1  Schema validation - for each record type (WM section 3), build a valid record, then mutate one field at
        a time: wrong type, out-of-range, bad ID pattern, dangling reference, ``valid_to <= valid_from``, float
        value, unknown enum. Expected: the valid record constructs; every mutation raises
        ``SchemaError(record_type, field)``.
  T-U2  Schema versioning - load an artifact with a different major ``schema_version``, a missing version, or an
        extra unknown field: rejected; the same major with a newer minor plus an optional field is accepted.

Scope: Entity (team, person, service, endpoint, api_version, policy), Fact (relations and derived facts are
``fact_kind`` values), history chains (INV-W2) and text / ownership_row evidence units. Versions are injected;
no SCHEMA_VERSION exists.
"""

import ast
import copy
import glob
import os

import pytest

from ebr.common import canonical
from ebr.world import schema as s

REFERENCE_DATE = "2026-09-30"
SUPPORTED = "1.2.0"  # injected test version; not a project constant


# --------------------------------------------------------------------------- fixtures


def entity(entity_id, etype, name, ordinal):
    return {"entity_id": entity_id, "etype": etype, "name": name, "ordinal": ordinal}


ENTITIES = [
    entity("team:kestrel", "team", "Team Kestrel", 0),
    entity("team:orion", "team", "Team Orion", 1),
    entity("person:ravi-d", "person", "Ravi D.", 0),
    entity("person:mira-k", "person", "Mira K.", 1),
    entity("svc:pricing-svc", "service", "pricing-svc", 0),
    entity("svc:label-svc", "service", "label-svc", 1),
    entity("ep:get-v1-labels", "endpoint", "GET /v1/labels", 0),
    entity("apiver:labels-v1", "api_version", "labels v1", 0),
    entity("apiver:labels-v2", "api_version", "labels v2", 1),
    entity("policy:audit-retention", "policy", "Audit Log Retention", 0),
]


def fact(fact_id, subject, attribute, value, **over):
    base = {
        "fact_id": fact_id, "subject": subject, "attribute": attribute, "value": value, "unit": None,
        "valid_from": "2025-01-01", "valid_to": None, "supersedes": None, "authority_class": "org",
        "chain_id": f"{subject}|{attribute}", "fact_kind": "attribute", "derived_from": [],
        "canonical_source": "docs",
    }
    base.update(over)
    return base


def ent(v):
    return {"t": "entity", "v": v}


F_OWNER_OLD = fact("F0001", "svc:pricing-svc", "owner_team", ent("team:orion"), valid_to="2026-03-01",
                   fact_kind="relation", canonical_source="db")
F_OWNER_NEW = fact("F0002", "svc:pricing-svc", "owner_team", ent("team:kestrel"), valid_from="2026-03-01",
                   supersedes="F0001", fact_kind="relation", canonical_source="db")
F_RATE = fact("F0003", "svc:pricing-svc", "rate_limit_rps", {"t": "int", "v": 250}, unit="rps",
              authority_class="api_behaviour", canonical_source="api_specs")
F_TIER = fact("F0004", "svc:pricing-svc", "tier", {"t": "enum", "v": "tier-1"})
F_LEAD = fact("F0005", "team:kestrel", "lead", ent("person:ravi-d"), fact_kind="relation", canonical_source="db")
F_PTEAM = fact("F0006", "person:ravi-d", "team", ent("team:kestrel"), fact_kind="relation", canonical_source="db")
F_POLICY = fact("F0007", "policy:audit-retention", "value_days", {"t": "int", "v": 90}, unit="days",
                authority_class="policy")
F_RELEASE = fact("F0008", "apiver:labels-v2", "release_date", {"t": "date", "v": "2026-02-01"},
                 authority_class="api_behaviour", canonical_source="api_specs")
F_DERIVED = fact("F0009", "svc:label-svc", "owner_team", ent("team:kestrel"), fact_kind="derived",
                 derived_from=["F0002"], canonical_source="db")
F_SCOPE = fact("F0010", "ep:get-v1-labels", "auth_scope", {"t": "str", "v": "labels:read"},
               authority_class="api_behaviour", canonical_source="api_specs")

FACTS = [F_OWNER_OLD, F_OWNER_NEW, F_RATE, F_TIER, F_LEAD, F_PTEAM, F_POLICY, F_RELEASE, F_DERIVED, F_SCOPE]


def build_world():
    entities = [s.Entity.from_dict(e) for e in ENTITIES]
    facts = [s.Fact.from_dict(f) for f in FACTS]
    return entities, facts


def eu(**over):
    base = {
        "eu_id": "eu:F0004:docs:0", "fact_id": "F0004", "statement_kind": "fact", "statement_ref": "F0004",
        "doc_id": "d_0123456789ab", "doc_key": "docs:svc-page:pricing-svc",
        "block_key": "docs:svc-page:pricing-svc#b003", "source": "docs", "char_start": 10, "char_end": 40,
        "asserted_value": {"t": "enum", "v": "tier-1"}, "doc_date": "2026-03-14", "role": "current",
        "injected_by": None, "unit_kind": "text", "origin": "clean", "slot_eligible": True,
    }
    base.update(over)
    return base


EU_TEXT = eu()
EU_OWNERSHIP = eu(
    eu_id="eu:F0002:db:0", fact_id="F0002", statement_ref="F0002", source="db", unit_kind="ownership_row",
    doc_key="db:ownership", block_key="db:ownership#b012", asserted_value=ent("team:kestrel"),
)
EU_COUNTERFACT = eu(
    eu_id="eu:F0004x.s11:docs:0", statement_kind="counterfact", statement_ref="F0004x.s11",
    asserted_value={"t": "enum", "v": "tier-2"}, role="conflict", slot_eligible=False, origin="injected",
    injected_by="C_conflict@s11:q031:2",
)
EU_SIGNAL = eu(
    eu_id="eu:F0004sig.s11:issues:0", statement_kind="signal", statement_ref="F0004sig.s11", source="issues",
    asserted_value=None, role="signal", slot_eligible=False, origin="injected", injected_by="C_outdated@s11:q012:0",
)


def mutated(base, **changes):
    out = copy.deepcopy(base)
    out.update(changes)
    return out


def err(record_type, field, build):
    with pytest.raises(s.SchemaError) as info:
        build()
    assert (info.value.record_type, info.value.field) == (record_type, field), str(info.value)
    return info.value


# --------------------------------------------------------------------------- T-U1 valid records


@pytest.mark.vp("T-U1")
def test_T_U1_valid_entities_facts_and_units_construct_and_round_trip_through_canonical_json():
    entities, facts = build_world()
    units = [s.EvidenceUnit.from_dict(u) for u in (EU_TEXT, EU_OWNERSHIP, EU_COUNTERFACT, EU_SIGNAL)]
    for record in entities + facts + units:
        data = record.to_dict()
        again = type(record).from_dict(canonical.canonical_loads(canonical.canonical_dumps(data)))
        assert again == record
    assert [e.to_dict() for e in entities] == ENTITIES
    assert [f.to_dict() for f in facts] == FACTS


@pytest.mark.vp("T-U1")
def test_T_U1_records_are_frozen():
    entities, facts = build_world()
    with pytest.raises(Exception):
        entities[0].name = "other"  # type: ignore[misc]
    with pytest.raises(Exception):
        facts[0].valid_to = None  # type: ignore[misc]


@pytest.mark.vp("T-U1")
def test_T_U1_relation_is_a_fact_with_kind_relation_and_an_entity_value():
    _, facts = build_world()
    by_id = {f.fact_id: f for f in facts}
    for fid in ("F0001", "F0002", "F0005", "F0006"):
        assert by_id[fid].is_relation and by_id[fid].value.t == "entity"
    for fid in ("F0003", "F0004", "F0007", "F0008", "F0010"):
        assert not by_id[fid].is_relation
    assert by_id["F0009"].fact_kind == "derived" and not by_id["F0009"].is_relation  # derived takes precedence
    assert by_id["F0002"].is_current and not by_id["F0001"].is_current


# --------------------------------------------------------------------------- T-U1 Entity mutations


ENTITY_MUTATIONS = [
    ("entity_id", 5),  # wrong type
    ("entity_id", "svc:Pricing-Svc"),  # bad pattern (uppercase)
    ("entity_id", "inc:inc-0042"),  # outside the K2 subset
    ("entity_id", "mtg:weekly"),  # outside the K2 subset
    ("entity_id", "svc:"),  # bad pattern
    ("etype", "gadget"),  # unknown enum
    ("etype", "incident"),  # outside the K2 subset
    ("etype", "team"),  # does not match the svc: prefix
    ("name", ""),
    ("name", " padded "),
    ("name", "Café"),  # not NFC
    ("name", 7),
    ("ordinal", -1),
    ("ordinal", "0"),
    ("ordinal", True),
    ("ordinal", 1.5),
]


@pytest.mark.vp("T-U1")
@pytest.mark.parametrize("field, bad", ENTITY_MUTATIONS)
def test_T_U1_entity_single_field_mutations_raise_schema_error(field, bad):
    err("Entity", field, lambda: s.Entity.from_dict(mutated(ENTITIES[4], **{field: bad})))


@pytest.mark.vp("T-U1")
@pytest.mark.parametrize(
    "entity_id, etype",
    [("team:kestrel", "team"), ("person:ravi-d", "person"), ("svc:pricing-svc", "service"),
     ("ep:get-v1-labels", "endpoint"), ("apiver:labels-v2", "api_version"), ("policy:audit-retention", "policy")],
)
def test_T_U1_entity_id_prefix_and_etype_must_agree_for_all_six_types(entity_id, etype):
    assert s.Entity(entity_id, etype, "name", 0).etype == etype
    other = "team" if etype != "team" else "person"
    err("Entity", "etype", lambda: s.Entity(entity_id, other, "name", 0))


@pytest.mark.vp("T-U1")
def test_T_U1_entity_missing_and_unknown_fields_are_rejected():
    for name in ("entity_id", "etype", "name", "ordinal"):
        data = dict(ENTITIES[0])
        del data[name]
        err("Entity", name, lambda: s.Entity.from_dict(data))
    err("Entity", "colour", lambda: s.Entity.from_dict(mutated(ENTITIES[0], colour="red")))
    err("Entity", "<record>", lambda: s.Entity.from_dict(["not", "an", "object"]))


# --------------------------------------------------------------------------- T-U1 Fact mutations


FACT_MUTATIONS = [
    ("fact_id", "F12"), ("fact_id", "f0001"), ("fact_id", 1),  # pattern, case, wrong type
    ("subject", "svc:Bad"), ("subject", 3), ("subject", "mtg:weekly"), ("subject", "inc:inc-1"),
    ("attribute", "colour"), ("attribute", "closed"), ("attribute", "team"), ("attribute", None),  # `team` belongs to person
    ("value", {"t": "int", "v": 250.5}),  # float value
    ("value", {"t": "int", "v": True}),  # bool is not an int
    ("value", {"t": "int", "v": "250"}),
    ("value", {"t": "str", "v": "250"}),  # wrong type for rate_limit_rps
    ("value", {"t": "int"}),  # missing v
    ("value", {"t": "int", "v": 250, "x": 1}),  # extra key
    ("value", {"t": "blob", "v": 1}),  # unknown value type
    ("value", 250),
    ("unit", None), ("unit", "days"), ("unit", "RPS"),
    ("valid_from", "2026-13-01"), ("valid_from", "2026-1-1"), ("valid_from", "20260101"), ("valid_from", 20260101),
    ("valid_from", "2026-02-30"),
    ("valid_to", "2025-01-01"),  # equal to valid_from
    ("valid_to", "2024-12-31"),  # earlier than valid_from
    ("valid_to", "soon"),
    ("supersedes", "F1"), ("supersedes", "F0003"),  # bad pattern, self
    ("authority_class", "unknown"), ("authority_class", "org"), ("authority_class", "record"),
    ("canonical_source", "docs"), ("canonical_source", "warehouse"),
    ("chain_id", "svc:pricing-svc|tier"),
    ("fact_kind", "relation"), ("fact_kind", "derived"), ("fact_kind", "blob"),
    ("derived_from", "F0001"),  # not a list
]


@pytest.mark.vp("T-U1")
@pytest.mark.parametrize("field, bad", FACT_MUTATIONS)
def test_T_U1_fact_single_field_mutations_raise_schema_error(field, bad):
    err("Fact", field, lambda: s.Fact.from_dict(mutated(F_RATE, **{field: bad})))


@pytest.mark.vp("T-U1")
@pytest.mark.parametrize(
    "base, changes, field",
    [
        (F_OWNER_NEW, {"value": ent("person:ravi-d")}, "value"),  # owner_team must reference a team
        (F_OWNER_NEW, {"value": ent("svc:pricing-svc")}, "value"),
        (F_OWNER_NEW, {"value": ent("inc:inc-0042")}, "value"),  # outside the K2 subset
        (F_OWNER_NEW, {"value": {"t": "str", "v": "team:kestrel"}}, "value"),  # entity attribute needs t = entity
        (F_OWNER_NEW, {"fact_kind": "attribute"}, "fact_kind"),  # relation iff value.t = entity
        (F_TIER, {"value": {"t": "enum", "v": "tier-9"}}, "value"),  # enum domain
        (F_TIER, {"unit": "rps"}, "unit"),  # no unit expected
        (F_RELEASE, {"value": {"t": "date", "v": "2026-02-31"}}, "value"),
        (F_SCOPE, {"value": {"t": "str", "v": " padded"}}, "value"),
        (F_RATE, {"derived_from": ["F0001"]}, "fact_kind"),  # a non-empty derived_from makes the fact derived
        (F_DERIVED, {"derived_from": []}, "fact_kind"),  # kind derived needs a non-empty derived_from
        (F_DERIVED, {"derived_from": ["F0009"]}, "derived_from"),  # self reference
        (F_DERIVED, {"derived_from": ["F0002", "F0002"]}, "derived_from"),  # duplicate
        (F_DERIVED, {"derived_from": ["bad"]}, "derived_from"),
    ],
)
def test_T_U1_fact_typed_value_and_relation_constraints(base, changes, field):
    err("Fact", field, lambda: s.Fact.from_dict(mutated(base, **changes)))


@pytest.mark.vp("T-U1")
def test_T_U1_fact_missing_and_unknown_fields_are_rejected():
    for name in s.Fact._REQUIRED:
        data = dict(F_RATE)
        del data[name]
        err("Fact", name, lambda: s.Fact.from_dict(data))
    err("Fact", "confidence", lambda: s.Fact.from_dict(mutated(F_RATE, confidence=1)))


@pytest.mark.vp("T-U1")
def test_T_U1_floats_never_enter_a_fact():
    for bad in (250.0, 0.5, float("nan")):
        error = err("Fact", "value", lambda b=bad: s.Fact.from_dict(mutated(F_RATE, value={"t": "int", "v": b})))
        assert "float" in error.message  # the failure names the cause
    for _, facts in [build_world()]:
        for f in facts:
            canonical.canonical_dumps(f.to_dict())  # raises CanonicalError if any float slipped in


@pytest.mark.vp("T-U1")
def test_T_U1_attributes_are_checked_against_the_subject_entity_type():
    err("Fact", "attribute", lambda: s.Fact.from_dict(mutated(F_LEAD, attribute="owner_team", chain_id="team:kestrel|owner_team")))
    err("Fact", "attribute", lambda: s.Fact.from_dict(mutated(F_RATE, subject="policy:audit-retention", chain_id="policy:audit-retention|rate_limit_rps")))


# --------------------------------------------------------------------------- T-U1 collections and references


@pytest.mark.vp("T-U1")
def test_T_U1_valid_world_passes_collection_validation_with_expected_counts():
    entities, facts = build_world()
    s.validate_world(entities, facts, reference_date=REFERENCE_DATE,
                     expected_counts={"team": 2, "person": 2, "service": 2, "endpoint": 1, "api_version": 2, "policy": 1})


@pytest.mark.vp("T-U1")
def test_T_U1_entity_collection_rules():
    entities = [s.Entity.from_dict(e) for e in ENTITIES]
    err("Entity", "entity_id", lambda: s.validate_entities(entities + [entities[0]]))
    dup_name = s.Entity("team:phoenix", "team", "Team Kestrel", 2)
    err("Entity", "name", lambda: s.validate_entities(entities + [dup_name]))
    gap = s.Entity("team:phoenix", "team", "Team Phoenix", 5)
    err("Entity", "ordinal", lambda: s.validate_entities(entities + [gap]))
    repeat = s.Entity("team:phoenix", "team", "Team Phoenix", 1)
    err("Entity", "ordinal", lambda: s.validate_entities(entities + [repeat]))
    err("Entity", "etype", lambda: s.validate_entities(entities, expected_counts={"team": 4}))
    # the same name is allowed in different entity types
    s.validate_entities(entities + [s.Entity("policy:kestrel", "policy", "Team Kestrel", 1)])


@pytest.mark.vp("T-U1")
def test_T_U1_canonical_entity_order_is_etype_then_ordinal():
    entities = [s.Entity.from_dict(e) for e in ENTITIES]
    ordered = s.canonical_entity_order(reversed(entities))
    assert [e.entity_id for e in ordered] == [
        "team:kestrel", "team:orion", "person:ravi-d", "person:mira-k", "svc:pricing-svc", "svc:label-svc",
        "ep:get-v1-labels", "apiver:labels-v1", "apiver:labels-v2", "policy:audit-retention",
    ]


@pytest.mark.vp("T-U1")
def test_T_U1_dangling_references_are_rejected():
    entities, facts = build_world()
    ref = lambda extra: s.validate_facts(facts + [s.Fact.from_dict(extra)], entities, reference_date=REFERENCE_DATE)
    err("Fact", "subject", lambda: ref(fact("F0011", "svc:ghost-svc", "tier", {"t": "enum", "v": "tier-2"})))
    err("Fact", "value", lambda: ref(fact("F0011", "svc:label-svc", "owner_team", ent("team:ghost"), fact_kind="relation", canonical_source="db")))
    err("Fact", "derived_from", lambda: ref(fact("F0011", "svc:label-svc", "tier", {"t": "enum", "v": "tier-2"}, fact_kind="derived", derived_from=["F0099"])))
    err("Fact", "fact_id", lambda: ref(dict(F_TIER)))  # duplicate fact_id


@pytest.mark.vp("T-U1")
def test_T_U1_reference_date_rules():
    entities, facts = build_world()
    late = s.Fact.from_dict(fact("F0011", "svc:label-svc", "tier", {"t": "enum", "v": "tier-2"}, valid_from="2026-10-01"))
    err("Fact", "valid_from", lambda: s.validate_facts(facts + [late], entities, reference_date=REFERENCE_DATE))
    future_end = s.Fact.from_dict(fact("F0011", "svc:label-svc", "tier", {"t": "enum", "v": "tier-2"}, valid_to="2026-12-31"))
    err("Fact", "valid_to", lambda: s.validate_facts(facts + [future_end], entities, reference_date=REFERENCE_DATE))
    err("Fact", "reference_date", lambda: s.validate_facts(facts, entities, reference_date="2026-9-30"))


# --------------------------------------------------------------------------- T-U1 history chains (INV-W2)


def chain(*specs, attribute="rate_limit_rps", subject="svc:pricing-svc", start=100):
    """specs: (valid_from, valid_to, supersedes_index_or_None)."""
    out = []
    for i, (vf, vt, sup) in enumerate(specs):
        out.append(s.Fact.from_dict(fact(
            f"F{start + i:04d}", subject, attribute, {"t": "int", "v": 100 + i}, unit="rps",
            authority_class="api_behaviour", canonical_source="api_specs", valid_from=vf, valid_to=vt,
            supersedes=None if sup is None else f"F{start + sup:04d}",
        )))
    return out


GOOD_CHAIN = [("2024-01-01", "2025-01-01", None), ("2025-01-01", "2026-01-01", 0), ("2026-01-01", None, 1)]


@pytest.mark.vp("T-U1")
def test_T_U1_inv_w2_valid_chains_pass_in_any_input_order():
    links = chain(*GOOD_CHAIN)
    s.validate_chain(links)
    s.validate_chain(list(reversed(links)))
    s.validate_chain(chain(("2025-01-01", None, None)))  # a single current fact


@pytest.mark.vp("T-U1")
@pytest.mark.parametrize(
    "specs, field",
    [
        ([("2024-01-01", "2025-01-01", None), ("2025-01-01", "2026-01-01", 0)], "valid_to"),  # no current fact
        ([("2024-01-01", None, None), ("2025-01-01", None, 0)], "valid_to"),  # two current facts
        ([("2024-01-01", "2025-01-01", None), ("2025-02-01", None, 0)], "valid_to"),  # valid_to != successor valid_from
        ([("2024-01-01", "2025-01-01", None), ("2024-06-01", None, 0)], "valid_to"),  # successor starts before predecessor ends
        ([("2024-01-01", "2025-01-01", None), ("2025-01-01", None, None)], "supersedes"),  # two first links
        ([("2024-01-01", "2025-01-01", 1), ("2025-01-01", None, 0)], "supersedes"),  # cycle, no first link
    ],
)
def test_T_U1_inv_w2_broken_chains_raise(specs, field):
    err("Fact", field, lambda: s.validate_chain(chain(*specs)))


@pytest.mark.vp("T-U1")
def test_T_U1_inv_w2_branching_dangling_and_mixed_chains_raise():
    base = chain(*GOOD_CHAIN)
    branch = s.Fact.from_dict(fact(
        "F0199", "svc:pricing-svc", "rate_limit_rps", {"t": "int", "v": 7}, unit="rps",
        authority_class="api_behaviour", canonical_source="api_specs", valid_from="2025-01-01", valid_to="2026-01-01",
        supersedes="F0100",
    ))
    err("Fact", "supersedes", lambda: s.validate_chain(base + [branch]))  # F0100 has two successors
    dangling = chain(("2025-01-01", None, 5))
    err("Fact", "supersedes", lambda: s.validate_chain(dangling))
    other = chain(("2025-01-01", None, None), subject="svc:label-svc", start=300)
    err("Fact", "chain_id", lambda: s.validate_chain(base + other))
    err("Fact", "fact_id", lambda: s.validate_chain(base + [base[0]]))
    err("Fact", "chain_id", lambda: s.validate_chain([]))


@pytest.mark.vp("T-U1")
def test_T_U1_inv_w2_history_only_where_the_catalogue_allows_it():
    two = [
        s.Fact.from_dict(fact("F0200", "svc:pricing-svc", "tier", {"t": "enum", "v": "tier-2"}, valid_to="2025-06-01")),
        s.Fact.from_dict(fact("F0201", "svc:pricing-svc", "tier", {"t": "enum", "v": "tier-1"}, valid_from="2025-06-01", supersedes="F0200")),
    ]
    err("Fact", "supersedes", lambda: s.validate_chain(two))  # tier has no history in the catalogue
    s.validate_chain(chain(*GOOD_CHAIN))  # rate_limit_rps may have history


@pytest.mark.vp("T-U1")
def test_T_U1_chains_are_checked_per_chain_id_in_validate_facts():
    entities, facts = build_world()
    broken = s.Fact.from_dict(fact(
        "F0012", "svc:pricing-svc", "owner_team", ent("team:orion"), fact_kind="relation", canonical_source="db",
        valid_from="2026-04-01",
    ))  # a second current owner_team fact
    err("Fact", "valid_to", lambda: s.validate_facts(facts + [broken], entities, reference_date=REFERENCE_DATE))


# --------------------------------------------------------------------------- T-U1 evidence units


EU_MUTATIONS = [
    ("eu_id", "eu:F0004:docs"), ("eu_id", "eu:F0004:wiki:0"), ("eu_id", 7),
    ("eu_id", "eu:F0005:docs:0"),  # id part differs from statement_ref
    ("eu_id", "eu:F0004:issues:0"),  # source part differs from source
    ("fact_id", "F4"), ("fact_id", 4),
    ("statement_kind", "claim"),
    ("statement_ref", "F0005"),  # a fact statement_ref must equal fact_id
    ("statement_ref", 3),
    ("doc_id", "d_0123"), ("doc_id", "doc_0123456789ab"), ("doc_id", "d_0123456789AB"),
    ("doc_key", ""), ("doc_key", " docs"),
    ("block_key", "docs:other#b003"), ("block_key", "docs:svc-page:pricing-svc#b3"),
    ("source", "wiki"),
    ("char_start", -1), ("char_start", "10"), ("char_start", 10.5), ("char_end", 10), ("char_end", 5),
    ("asserted_value", None),  # only a signal asserts no value
    ("asserted_value", {"t": "enum", "v": 1.5}),
    ("asserted_value", {"t": "int", "v": 2.5}),
    ("doc_date", "2026-03-32"), ("doc_date", "March 2026"),
    ("role", "primary"), ("role", "signal"), ("role", "conflict"),
    ("injected_by", "C_missing@s11:q031:2"),  # origin is clean
    ("origin", "unknown"),
    ("unit_kind", "page"),
    ("unit_kind", "record_row"), ("unit_kind", "index_entry"),  # outside the K2 subset
    ("slot_eligible", False), ("slot_eligible", 1), ("slot_eligible", "true"),
]


@pytest.mark.vp("T-U1")
@pytest.mark.parametrize("field, bad", EU_MUTATIONS)
def test_T_U1_evidence_unit_single_field_mutations_raise_schema_error(field, bad):
    expected = "eu_id" if field == "eu_id" else field
    err("EvidenceUnit", expected, lambda: s.EvidenceUnit.from_dict(mutated(EU_TEXT, **{field: bad})))


@pytest.mark.vp("T-U1")
@pytest.mark.parametrize(
    "base, changes, field",
    [
        # `source` is embedded in eu_id, so changing it alone is reported on eu_id; change both for the unit-kind rule
        (EU_OWNERSHIP, {"source": "docs"}, "eu_id"),
        (EU_OWNERSHIP, {"eu_id": "eu:F0002:docs:0", "source": "docs"}, "source"),  # an ownership_row is a db row
        (EU_TEXT, {"eu_id": "eu:F0004:db:0", "source": "db"}, "source"),  # a text unit is not a db row
        (EU_TEXT, {"origin": "injected"}, "injected_by"),  # injected needs injected_by
        (EU_OWNERSHIP, {"statement_kind": "counterfact", "statement_ref": "F0002x.s11", "eu_id": "eu:F0002x.s11:db:0",
                        "asserted_value": ent("team:orion"), "role": "conflict", "slot_eligible": False,
                        "origin": "injected", "injected_by": "C_conflict@s11:q031:0"}, "statement_kind"),
        (EU_COUNTERFACT, {"role": "current", "slot_eligible": True}, "role"),  # counterfact must be role conflict
        (EU_COUNTERFACT, {"origin": "clean", "injected_by": None}, "origin"),  # created by a defect
        (EU_COUNTERFACT, {"injected_by": "not a key"}, "injected_by"),
        (EU_COUNTERFACT, {"statement_ref": "F0099x.s11"}, "statement_ref"),  # target differs from fact_id
        (EU_COUNTERFACT, {"slot_eligible": True}, "slot_eligible"),
        (EU_SIGNAL, {"asserted_value": {"t": "enum", "v": "tier-1"}}, "asserted_value"),
        (EU_SIGNAL, {"role": "current", "slot_eligible": True}, "role"),
        (EU_TEXT, {"role": "distractor", "slot_eligible": True}, "slot_eligible"),
        (EU_TEXT, {"role": "restatement", "slot_eligible": False}, "slot_eligible"),
    ],
)
def test_T_U1_evidence_unit_kind_role_origin_and_eligibility_rules(base, changes, field):
    err("EvidenceUnit", field, lambda: s.EvidenceUnit.from_dict(mutated(base, **changes)))


@pytest.mark.vp("T-U1")
def test_T_U1_unsupported_structures_fail_with_a_message_that_names_the_k2_boundary():
    for kind in ("record_row", "index_entry"):
        error = err("EvidenceUnit", "unit_kind", lambda k=kind: s.EvidenceUnit.from_dict(mutated(EU_TEXT, unit_kind=k)))
        assert "outside the K2 stable subset" in error.message
    for entity_id in ("inc:inc-0042", "dep:dep-7", "mtg:weekly"):
        error = err("Entity", "entity_id", lambda e=entity_id: s.Entity.from_dict(mutated(ENTITIES[0], entity_id=e)))
        assert "outside the K2 stable subset" in error.message
    for etype in ("incident", "deployment", "meeting"):
        error = err("Entity", "etype", lambda t=etype: s.Entity.from_dict(mutated(ENTITIES[0], etype=t)))
        assert "outside the K2 stable subset" in error.message


@pytest.mark.vp("T-U1")
def test_T_U1_evidence_unit_slot_eligibility_follows_role_for_every_role():
    for role in ("current", "restatement"):
        assert s.EvidenceUnit.from_dict(mutated(EU_TEXT, role=role, slot_eligible=True)).slot_eligible is True
    for role in ("superseded", "distractor"):
        assert s.EvidenceUnit.from_dict(mutated(EU_TEXT, role=role, slot_eligible=False)).slot_eligible is False
        err("EvidenceUnit", "slot_eligible", lambda r=role: s.EvidenceUnit.from_dict(mutated(EU_TEXT, role=r, slot_eligible=True)))


@pytest.mark.vp("T-U1")
def test_T_U1_evidence_unit_missing_and_row_or_index_fields_are_rejected():
    for name in s.EvidenceUnit._REQUIRED:
        data = dict(EU_TEXT)
        del data[name]
        err("EvidenceUnit", name, lambda: s.EvidenceUnit.from_dict(data))
    for excluded in ("field_bindings", "field_spans", "counterfact_fields", "record_key", "partition_id", "listed_keys"):
        err("EvidenceUnit", excluded, lambda e=excluded: s.EvidenceUnit.from_dict(mutated(EU_TEXT, **{e: None})))


@pytest.mark.vp("T-U1")
def test_T_U1_evidence_unit_cross_record_eligibility_against_facts():
    _, facts = build_world()
    good = [s.EvidenceUnit.from_dict(u) for u in (EU_TEXT, EU_OWNERSHIP, EU_COUNTERFACT, EU_SIGNAL)]
    s.validate_evidence_units(good, facts)
    mk = lambda **c: [s.EvidenceUnit.from_dict(mutated(EU_TEXT, **c))]
    err("EvidenceUnit", "fact_id", lambda: s.validate_evidence_units(mk(eu_id="eu:F0099:docs:0", fact_id="F0099", statement_ref="F0099"), facts))
    err("EvidenceUnit", "asserted_value", lambda: s.validate_evidence_units(mk(asserted_value={"t": "enum", "v": "tier-3"}), facts))
    err("EvidenceUnit", "eu_id", lambda: s.validate_evidence_units(good + [good[0]], facts))
    # role against fact validity: F0001 ended on 2026-03-01, F0002 is current
    old = mutated(EU_OWNERSHIP, eu_id="eu:F0001:db:0", fact_id="F0001", statement_ref="F0001", asserted_value=ent("team:orion"))
    err("EvidenceUnit", "role", lambda: s.validate_evidence_units([s.EvidenceUnit.from_dict(old)], facts))  # current role, ended fact
    sup = mutated(old, role="superseded", slot_eligible=False)
    s.validate_evidence_units([s.EvidenceUnit.from_dict(sup)], facts)
    wrongly_superseded = mutated(EU_TEXT, role="superseded", slot_eligible=False)
    err("EvidenceUnit", "role", lambda: s.validate_evidence_units([s.EvidenceUnit.from_dict(wrongly_superseded)], facts))
    # a distractor may sit on either kind of fact (WM 3.4.1 rule 3 precedes rule 4)
    s.validate_evidence_units([s.EvidenceUnit.from_dict(mutated(old, role="distractor", slot_eligible=False))], facts)
    # a counterfact asserts a different value of the same type
    same = mutated(EU_COUNTERFACT, asserted_value={"t": "enum", "v": "tier-1"})
    err("EvidenceUnit", "asserted_value", lambda: s.validate_evidence_units([s.EvidenceUnit.from_dict(same)], facts))
    other_type = mutated(EU_COUNTERFACT, asserted_value={"t": "int", "v": 2})
    err("EvidenceUnit", "asserted_value", lambda: s.validate_evidence_units([s.EvidenceUnit.from_dict(other_type)], facts))
    # an ownership_row asserts a db fact; F0004 (tier) is held in docs
    not_db = mutated(EU_OWNERSHIP, eu_id="eu:F0004:db:0", fact_id="F0004", statement_ref="F0004", asserted_value={"t": "enum", "v": "tier-1"})
    err("EvidenceUnit", "fact_id", lambda: s.validate_evidence_units([s.EvidenceUnit.from_dict(not_db)], facts))


# --------------------------------------------------------------------------- T-U2 versioning


@pytest.mark.vp("T-U2")
@pytest.mark.parametrize("good, parsed", [("1.2.3", (1, 2, 3)), ("0.0.0", (0, 0, 0)), ("10.20.30", (10, 20, 30))])
def test_T_U2_semver_parsing(good, parsed):
    assert s.parse_semver(good) == parsed


@pytest.mark.vp("T-U2")
@pytest.mark.parametrize("bad", [None, "", "1", "1.0", "1.0.0.0", "v1.0.0", "01.0.0", "1.0.0-beta", "1.0.x", 1, 1.0, " 1.0.0"])
def test_T_U2_malformed_versions_are_rejected(bad):
    with pytest.raises(s.SchemaVersionError):
        s.parse_semver(bad)


@pytest.mark.vp("T-U2")
def test_T_U2_missing_or_different_major_version_is_rejected():
    with pytest.raises(s.SchemaVersionError):
        s.check_schema_compatible(None, SUPPORTED)
    for declared in ("0.9.0", "2.0.0", "2.2.0", "3.0.0"):
        with pytest.raises(s.SchemaVersionError):
            s.check_schema_compatible(declared, SUPPORTED)
    with pytest.raises(s.SchemaVersionError):
        s.check_schema_compatible("1.0.0", "not-a-version")
    for records in ([ENTITIES[0]], []):
        with pytest.raises(s.SchemaVersionError):
            s.load_records("Entity", records, declared_version="2.0.0", supported_version=SUPPORTED)
        with pytest.raises(s.SchemaVersionError):
            s.load_records("Entity", records, declared_version=None, supported_version=SUPPORTED)


@pytest.mark.vp("T-U2")
def test_T_U2_same_major_is_accepted_and_only_a_newer_minor_tolerates_unknown_fields():
    assert s.check_schema_compatible("1.2.0", SUPPORTED).tolerates_unknown_fields is False
    assert s.check_schema_compatible("1.2.9", SUPPORTED).tolerates_unknown_fields is False  # patch differences are ignored
    assert s.check_schema_compatible("1.0.0", SUPPORTED).tolerates_unknown_fields is False  # older minor
    assert s.check_schema_compatible("1.3.0", SUPPORTED).tolerates_unknown_fields is True
    assert s.check_schema_compatible("1.10.0", SUPPORTED).tolerates_unknown_fields is True  # numeric, not lexical


@pytest.mark.vp("T-U2")
def test_T_U2_extra_unknown_field_is_rejected_at_the_same_or_an_older_minor_version():
    for declared in ("1.2.0", "1.2.4", "1.0.0"):
        err("Entity", "colour", lambda d=declared: s.load_records(
            "Entity", [mutated(ENTITIES[0], colour="red")], declared_version=d, supported_version=SUPPORTED))


@pytest.mark.vp("T-U2")
def test_T_U2_same_major_newer_minor_with_an_optional_field_is_accepted_and_the_field_is_reported():
    result = s.load_records(
        "Entity", [mutated(ENTITIES[0], colour="red"), mutated(ENTITIES[1], nickname="o")],
        declared_version="1.3.0", supported_version=SUPPORTED,
    )
    assert [e.entity_id for e in result.records] == ["team:kestrel", "team:orion"]
    assert result.ignored_fields == ("colour", "nickname")
    fact_result = s.load_records("Fact", [mutated(F_RATE, provenance="x")], declared_version="1.4.0", supported_version=SUPPORTED)
    assert fact_result.records[0].fact_id == "F0003" and fact_result.ignored_fields == ("provenance",)


@pytest.mark.vp("T-U2")
def test_T_U2_a_newer_minor_does_not_excuse_a_missing_or_invalid_known_field():
    bad = dict(ENTITIES[0])
    del bad["name"]
    err("Entity", "name", lambda: s.load_records("Entity", [bad], declared_version="1.3.0", supported_version=SUPPORTED))
    err("Entity", "ordinal", lambda: s.load_records("Entity", [mutated(ENTITIES[0], ordinal=-1)], declared_version="1.3.0", supported_version=SUPPORTED))


@pytest.mark.vp("T-U2")
def test_T_U2_exact_version_loads_all_three_record_types():
    for record_type, rows in (("Entity", ENTITIES), ("Fact", FACTS), ("EvidenceUnit", [EU_TEXT, EU_OWNERSHIP])):
        result = s.load_records(record_type, rows, declared_version=SUPPORTED, supported_version=SUPPORTED)
        assert len(result.records) == len(rows) and result.ignored_fields == ()


@pytest.mark.vp("T-U2")
def test_T_U2_unknown_record_type_is_rejected_and_no_schema_version_default_exists():
    err("nonsense", "<record_type>", lambda: s.load_records("nonsense", [], declared_version=SUPPORTED, supported_version=SUPPORTED))
    err("RecordRow", "<record_type>", lambda: s.load_records("RecordRow", [], declared_version=SUPPORTED, supported_version=SUPPORTED))
    assert not hasattr(s, "SCHEMA_VERSION")
    with pytest.raises(TypeError):  # versions are required keyword arguments
        s.load_records("Entity", [])  # type: ignore[call-arg]


# --------------------------------------------------------------------------- traceability


@pytest.mark.vp("T-U1")
def test_T_U1_k2_traceability_every_test_maps_to_exactly_one_of_t_u1_t_u2():
    here = os.path.dirname(os.path.abspath(__file__))
    covered = set()
    count = 0
    for path in sorted(glob.glob(os.path.join(here, "test_k2_*.py"))):
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                ids = {
                    d.args[0].value for d in node.decorator_list
                    if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "vp"
                }
                assert len(ids) == 1 and ids <= {"T-U1", "T-U2"}, (path, node.name, ids)
                assert next(iter(ids)).replace("-", "_") in node.name, node.name
                covered |= ids
                count += 1
    assert covered == {"T-U1", "T-U2"} and count > 0
