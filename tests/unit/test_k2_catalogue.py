"""K2 tests for the attribute catalogue (Validation Plan T-U1, catalogue coverage).

  T-U1  Schema validation - every record type has a validator; this file covers the catalogue that the
        validators rely on: its coverage of the six K2 entity types, the ownership facts, the value types
        and units, and the exclusion of the out-of-scope rows.

The expected table below is typed by hand from M1-WORLD-MODEL-DESIGN section 3.2.1 and is independent of the module.
"""

import pytest

from ebr.world import catalogue as cat
from ebr.world import schema

# (etype, attribute, value type, detail, authority_class, canonical_source, may have history)
# detail: target etype for entity, tuple of values for enum, unit for int, None otherwise.
EXPECTED = [
    ("service", "owner_team", "entity", "team", "org", "db", True),
    ("service", "tier", "enum", ("tier-1", "tier-2", "tier-3"), "org", "docs", False),
    ("service", "rate_limit_rps", "int", "rps", "api_behaviour", "api_specs", True),
    ("service", "retention_days", "int", "days", "policy", "docs", True),
    ("service", "region", "enum", ("eu-west", "us-east", "ap-south"), "org", "docs", False),
    ("team", "lead", "entity", "person", "org", "db", True),
    ("team", "oncall_rotation", "enum", ("weekly", "biweekly"), "org", "docs", False),
    ("person", "team", "entity", "team", "org", "db", False),
    ("person", "role", "enum", ("engineer", "manager", "sre", "pm"), "org", "docs", False),
    ("endpoint", "served_by", "entity", "service", "api_behaviour", "api_specs", False),
    ("endpoint", "default_page_size", "int", "items", "api_behaviour", "api_specs", True),
    ("endpoint", "timeout_ms", "int", "ms", "api_behaviour", "api_specs", True),
    ("endpoint", "auth_scope", "str", None, "api_behaviour", "api_specs", True),
    ("api_version", "release_date", "date", None, "api_behaviour", "api_specs", False),
    ("policy", "subject_service", "entity", "service", "policy", "docs", False),
    ("policy", "value_days", "int", "days", "policy", "docs", True),
    ("policy", "effective_date", "date", None, "policy", "docs", False),
]


def _detail(spec):
    if spec.value.t == "entity":
        return spec.value.target_etype
    if spec.value.t == "enum":
        return spec.value.enum
    if spec.value.t == "int":
        return spec.value.unit
    return None


@pytest.mark.vp("T-U1")
def test_T_U1_catalogue_equals_the_wm_3_2_1_table_for_the_six_etypes_in_order():
    actual = [
        (s.etype, s.attribute, s.value.t, _detail(s), s.authority_class, s.canonical_source, s.may_have_history)
        for s in cat.CATALOGUE
    ]
    assert actual == EXPECTED
    assert len(cat.CATALOGUE) == 17


@pytest.mark.vp("T-U1")
def test_T_U1_every_k2_entity_type_has_attributes_and_only_k2_types_appear():
    assert cat.ETYPE_ORDER == ("team", "person", "service", "endpoint", "api_version", "policy")
    for etype in cat.ETYPE_ORDER:
        assert cat.attributes_for(etype), etype
    assert {s.etype for s in cat.CATALOGUE} == set(cat.ETYPE_ORDER)
    for etype in cat.DEFERRED_ETYPES:
        assert cat.attributes_for(etype) == ()


@pytest.mark.vp("T-U1")
def test_T_U1_excluded_rows_are_absent_incident_deployment_and_meeting():
    assert cat.DEFERRED_ETYPES == ("incident", "deployment", "meeting")
    attributes = {(s.etype, s.attribute) for s in cat.CATALOGUE}
    for pair in [
        ("incident", "service"), ("incident", "severity"), ("incident", "opened"), ("incident", "closed"),
        ("incident", "root_cause"), ("deployment", "service"), ("deployment", "version"), ("deployment", "date"),
        ("meeting", "date"), ("meeting", "attendee"),
    ]:
        assert pair not in attributes
    # no in-scope attribute uses the OD-9 'record' authority class, which belongs to incident/deployment rows
    assert all(s.authority_class != "record" for s in cat.CATALOGUE)


@pytest.mark.vp("T-U1")
def test_T_U1_ownership_facts_are_present_with_db_as_canonical_source():
    ownership = {(s.etype, s.attribute): s for s in cat.CATALOGUE if s.canonical_source == "db"}
    assert set(ownership) == {("service", "owner_team"), ("team", "lead"), ("person", "team")}
    assert all(s.value.t == "entity" and s.authority_class == "org" for s in ownership.values())
    assert ownership[("service", "owner_team")].value.target_etype == "team"
    assert ownership[("team", "lead")].value.target_etype == "person"
    assert ownership[("person", "team")].value.target_etype == "team"


@pytest.mark.vp("T-U1")
def test_T_U1_value_types_units_and_domains_are_well_formed():
    for s in cat.CATALOGUE:
        assert s.value.t in cat.VALUE_TYPES
        assert s.authority_class in cat.AUTHORITY_CLASSES and s.canonical_source in cat.CANONICAL_SOURCES
        if s.value.t == "int":
            assert s.value.unit in {"rps", "days", "items", "ms"}
        else:
            assert s.value.unit is None
        if s.value.t == "entity":
            assert s.value.target_etype in cat.ETYPE_ORDER
        else:
            assert s.value.target_etype is None
        if s.value.t == "enum":
            assert len(s.value.enum) >= 2 and len(set(s.value.enum)) == len(s.value.enum)
        else:
            assert s.value.enum == ()


@pytest.mark.vp("T-U1")
def test_T_U1_entity_id_prefixes_are_a_bijection_consistent_with_the_entity_pattern():
    assert sorted(cat.ID_PREFIX) == sorted(cat.ETYPE_ORDER)
    assert len(set(cat.ID_PREFIX.values())) == len(cat.ID_PREFIX)
    for etype, prefix in cat.ID_PREFIX.items():
        assert cat.PREFIX_ETYPE[prefix] == etype
        assert schema.ENTITY_ID_RE.match(f"{prefix}:x-1")
    for prefix in cat.DEFERRED_PREFIXES:
        assert prefix not in cat.PREFIX_ETYPE and not schema.ENTITY_ID_RE.match(f"{prefix}:x-1")


@pytest.mark.vp("T-U1")
def test_T_U1_lookup_returns_none_outside_the_subset_and_keeps_table_order():
    assert cat.attribute_spec("incident", "severity") is None
    assert cat.attribute_spec("service", "colour") is None
    assert cat.attribute_spec("team", "rate_limit_rps") is None  # an attribute of another etype
    assert [s.attribute for s in cat.attributes_for("service")] == [
        "owner_team", "tier", "rate_limit_rps", "retention_days", "region",
    ]
    assert cat.attribute_spec("service", "tier").value.enum == ("tier-1", "tier-2", "tier-3")
    assert len(cat.catalogue_index()) == len(cat.CATALOGUE)


@pytest.mark.vp("T-U1")
def test_T_U1_catalogue_does_not_define_a_schema_version():
    assert not hasattr(cat, "SCHEMA_VERSION") and not hasattr(schema, "SCHEMA_VERSION")
