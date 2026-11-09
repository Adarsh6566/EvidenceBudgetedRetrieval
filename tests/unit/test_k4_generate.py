"""K4 tests: deterministic toy-world generation (ebr.world.generate).

Requirement traceability (one ``vp`` marker per test; IDs from docs/M1-VALIDATION-PLAN.md):

  T-I1   Same-seed reproducibility (S1 only): build twice, byte-identical files.
  T-I3   Stream separation: a changed seed or a changed input changes only what it may change.
  T-I6   World invariants INV-W1 to W7 (world part). INV-W5 has no field in WM and INV-W7 is vacuous because no derived
         facts are generated; both are noted in ``validate_generated_world``. Also Plan M1 test (5): the invariants
         hold for 50 seeds.
  T-I19  Failure behaviour: invalid or unsupported configurations and invalid worlds fail with a structured error and
         write nothing.

The fixture ``tests/fixtures/toy_config.json`` holds TEST numbers (name pools, value bounds, history shape) so the
generator can run; they are not benchmark parameters and are not the pilot configuration.

The reference model below (``Ref``, ``expected_world``) re-derives the world from the contract text with ``hashlib``
only. It does not import ``ebr.common.rng`` or ``ebr.world.generate``.
"""

import ast
import copy
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import date

import pytest

from ebr.common import canonical
from ebr.world import catalogue as cat
from ebr.world import generate as g
from ebr.world import precedence
from ebr.world import schema as s

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
TOY_PATH = os.path.join(REPO, "tests", "fixtures", "toy_config.json")
SEED = 1001


def toy():
    with open(TOY_PATH, encoding="utf-8") as handle:
        return json.load(handle)


def path_keys(path):
    """Split a dotted path, except that in the bounds sections the rest of the path is one 'etype.attribute' key."""
    keys = path.split(".")
    if len(keys) > 3 and keys[0] == "world" and keys[1] in ("int_bounds", "str_values", "date_bounds"):
        keys = keys[:2] + [".".join(keys[2:])]
    return keys


def set_in(config, path, value):
    node = config
    keys = path_keys(path)
    for key in keys[:-1]:
        node = node[key]
    node[keys[-1]] = value
    return config


def drop(config, path):
    node = config
    keys = path_keys(path)
    for key in keys[:-1]:
        node = node[key]
    del node[keys[-1]]
    return config


# --------------------------------------------------------------------------- independent reference model


class Ref:
    """Gen section 3.2 re-derived with hashlib and plain integers."""

    def __init__(self, seed, key):
        self.state = hashlib.sha256(b"ebr-rng-v1\x00" + str(seed).encode() + b"\x00" + key.encode("utf-8")).digest()
        self.block, self.buffer = 0, []

    def u64(self):
        if not self.buffer:
            digest = hashlib.sha256(self.state + self.block.to_bytes(8, "big")).digest()
            self.block += 1
            self.buffer = [int.from_bytes(digest[8 * i : 8 * i + 8], "big") for i in range(4)]
        return self.buffer.pop(0)

    def below(self, n):
        limit = (2**64 // n) * n
        while True:
            word = self.u64()
            if word < limit:
                return word % n

    def randint(self, lo, hi):
        return lo + self.below(hi - lo + 1)

    def shuffle(self, items):
        for i in range(len(items) - 1, 0, -1):
            j = self.below(i + 1)
            items[i], items[j] = items[j], items[i]
        return items


def ref_slug(name):
    out, last_dash = "", True
    for ch in name.lower():
        if ch.isascii() and (ch.isalpha() or ch.isdigit()):
            out, last_dash = out + ch, False
        elif not last_dash:
            out, last_dash = out + "-", True
    return out.strip("-")


def expected_world(config, seed):
    """(entities, facts, salt) as plain tuples, derived from the contract text."""
    w = config["world"]
    prefix = {"team": "team", "person": "person", "service": "svc", "endpoint": "ep", "api_version": "apiver", "policy": "policy"}
    order = ["team", "person", "service", "endpoint", "api_version", "policy"]
    entities = []
    for etype in order:
        names = Ref(seed, f"world/entity-names/{etype}").shuffle(list(w["name_pools"][etype]))[: w["entity_counts"][etype]]
        for ordinal, name in enumerate(names):
            entities.append((f"{prefix[etype]}:{ref_slug(name)}", etype, name, ordinal))
    targets = {etype: [e[0] for e in entities if e[1] == etype] for etype in order}
    ref_o = date.fromisoformat(w["reference_date"]).toordinal()
    start_o = date.fromisoformat(w["timeline_start"]).toordinal()
    num, den, max_links = (w["history"][k] for k in ("probability_numerator", "probability_denominator", "max_links"))
    facts = []
    for entity_id, etype, _, _ in entities:
        for spec in cat.attributes_for(etype):
            if spec.attribute not in w["attributes"][etype]:
                continue
            key = f"{etype}.{spec.attribute}"
            base = f"{entity_id}/{spec.attribute}"
            hist = Ref(seed, f"world/history/{base}")
            init = Ref(seed, f"world/relation/{base}" if spec.value.t == "entity" else f"world/value/{base}")
            links = 1
            if spec.may_have_history and hist.below(den) < num:
                links = 2 + hist.below(max_links - 1)
            chosen = {}
            while len(chosen) < links:
                chosen[hist.randint(start_o, ref_o)] = None
            starts = sorted(chosen)

            def domain():
                if spec.value.t == "enum":
                    return list(spec.value.enum)
                if spec.value.t == "entity":
                    return targets[spec.value.target_etype]
                return list(w["str_values"][key])

            t = spec.value.t
            if t in ("enum", "entity", "str"):
                values = [domain()[init.below(len(domain()))]]
            elif t == "int":
                lo, hi = w["int_bounds"][key]["min"], w["int_bounds"][key]["max"]
                values = [init.randint(lo, hi)]
            else:
                lo = date.fromisoformat(w["date_bounds"][key]["min"]).toordinal()
                hi = date.fromisoformat(w["date_bounds"][key]["max"]).toordinal()
                values = [date.fromordinal(init.randint(lo, hi)).isoformat()]
            for _ in range(links - 1):
                prev = values[-1]
                if t in ("enum", "entity", "str"):
                    others = [x for x in domain() if x != prev]
                    values.append(others[hist.below(len(others))])
                elif t == "int":
                    drawn = hist.randint(lo, hi - 1)
                    values.append(drawn + 1 if drawn >= prev else drawn)
                else:
                    prev_o = date.fromisoformat(prev).toordinal()
                    drawn = hist.randint(lo, hi - 1)
                    values.append(date.fromordinal(drawn + 1 if drawn >= prev_o else drawn).isoformat())
            for index in range(links):
                facts.append((
                    f"F{len(facts) + 1:04d}", entity_id, spec.attribute, t, values[index], spec.value.unit,
                    date.fromordinal(starts[index]).isoformat(),
                    date.fromordinal(starts[index + 1]).isoformat() if index + 1 < links else None,
                    facts[-1][0] if index else None,
                ))
    words = Ref(seed, "ids/salt")
    salt = b"".join(words.u64().to_bytes(8, "big") for _ in range(4))
    return entities, facts, salt


def as_tuples(world):
    entities = [(e.entity_id, e.etype, e.name, e.ordinal) for e in world.entities]
    facts = [
        (f.fact_id, f.subject, f.attribute, f.value.t, f.value.v, f.unit, f.valid_from, f.valid_to, f.supersedes)
        for f in world.facts
    ]
    return entities, facts, world.id_salt


# --------------------------------------------------------------------------- T-I1 reproducibility


@pytest.mark.vp("T-I1")
def test_T_I1_same_seed_and_config_give_identical_canonical_bytes_and_salt():
    runs = [g.generate_world(toy(), SEED) for _ in range(3)]
    assert len({g.world_json_bytes(w) for w in runs}) == 1
    assert len({w.id_salt for w in runs}) == 1
    assert runs[0] == runs[1] == runs[2]


@pytest.mark.vp("T-I1")
def test_T_I1_files_written_to_separate_directories_are_byte_identical(tmp_path):
    cfg = toy()
    paths = []
    for name in ("build_a", "build_b"):
        world = g.generate_world(cfg, SEED)
        paths.append(g.write_world(world, cfg, str(tmp_path / name)))
    for first, second in zip(paths[0], paths[1]):
        a, b = open(first, "rb").read(), open(second, "rb").read()
        assert a == b and hashlib.sha256(a).hexdigest() == hashlib.sha256(b).hexdigest()
    assert sorted(os.listdir(tmp_path / "build_a")) == ["id_salt.hex", "world.json"]
    assert re.fullmatch(r"[0-9a-f]{64}", open(paths[0][1], "rb").read().decode("ascii"))


@pytest.mark.vp("T-I1")
def test_T_I1_output_does_not_depend_on_hash_randomisation_or_the_process():
    script = (
        "import sys, json, hashlib; sys.path.insert(0, sys.argv[1]);"
        "from ebr.world import generate as g;"
        "w = g.generate_world(json.load(open(sys.argv[2], encoding='utf-8')), int(sys.argv[3]));"
        "print(hashlib.sha256(g.world_json_bytes(w)).hexdigest(), w.id_salt.hex())"
    )
    outputs = set()
    for hash_seed in ("0", "1", "12345", "random"):
        env = {**os.environ, "PYTHONHASHSEED": hash_seed, "PYTHONDONTWRITEBYTECODE": "1"}
        run = subprocess.run(
            [sys.executable, "-c", script, os.path.join(REPO, "code"), TOY_PATH, str(SEED)],
            capture_output=True, text=True, env=env, check=True,
        )
        outputs.add(run.stdout.strip())
    world = g.generate_world(toy(), SEED)
    assert outputs == {f"{hashlib.sha256(g.world_json_bytes(world)).hexdigest()} {world.id_salt.hex()}"}


@pytest.mark.vp("T-I1")
def test_T_I1_key_order_of_the_config_does_not_change_the_world():
    def reversed_keys(node):
        if isinstance(node, dict):
            return {k: reversed_keys(node[k]) for k in reversed(list(node))}
        if isinstance(node, list):
            return [reversed_keys(x) for x in node]
        return node

    cfg = toy()
    assert list(reversed_keys(cfg)["world"]) != list(cfg["world"])
    a, b = g.generate_world(cfg, SEED), g.generate_world(reversed_keys(cfg), SEED)
    assert g.world_json_bytes(a) == g.world_json_bytes(b) and a.config_sha256 == b.config_sha256


@pytest.mark.vp("T-I1")
def test_T_I1_world_json_is_canonical_json_with_only_entities_and_facts():
    data = g.world_json_bytes(g.generate_world(toy(), SEED))
    parsed = canonical.canonical_loads(data)
    assert sorted(parsed) == ["entities", "facts"]
    assert canonical.canonical_bytes(parsed) == data and not data.endswith(b"\n")
    assert [e["entity_id"] for e in parsed["entities"]][:2] == ["team:kestrel", "team:tern"]
    assert g.generate_world(toy(), SEED).config_sha256 == canonical.sha256_canonical(toy())


# --------------------------------------------------------------------------- T-I3 stream separation


@pytest.mark.vp("T-I3")
def test_T_I3_different_seeds_give_different_worlds_and_salts():
    worlds = {seed: g.generate_world(toy(), seed) for seed in (1001, 1002, 1003, 1004, 1005)}
    assert len({g.world_json_bytes(w) for w in worlds.values()}) == 5
    assert len({w.id_salt for w in worlds.values()}) == 5
    a, b = worlds[1001], worlds[1002]
    assert [e.name for e in a.entities] != [e.name for e in b.entities]
    assert [f.value.v for f in a.facts] != [f.value.v for f in b.facts]


@pytest.mark.vp("T-I3")
def test_T_I3_renaming_the_people_leaves_every_service_endpoint_version_and_policy_fact_unchanged():
    base = g.generate_world(toy(), SEED)
    cfg = set_in(toy(), "world.name_pools.person", ["Ola N.", "Per H.", "Quin B.", "Rhea T.", "Sven M.", "Tia G."])
    changed = g.generate_world(cfg, SEED)
    keep = {"service", "endpoint", "api_version", "policy"}
    pick = lambda w: [f for f in w.facts if s.Fact and f.subject.split(":")[0] in {"svc", "ep", "apiver", "policy"}]
    assert pick(base) == pick(changed) and pick(base)
    assert [e.entity_id for e in base.entities if e.etype in keep] == [e.entity_id for e in changed.entities if e.etype in keep]
    assert [e.name for e in base.entities if e.etype == "person"] != [e.name for e in changed.entities if e.etype == "person"]


@pytest.mark.vp("T-I3")
def test_T_I3_changing_one_attributes_bounds_changes_only_that_attributes_values():
    base = g.generate_world(toy(), SEED)
    cfg = set_in(toy(), "world.int_bounds.service.rate_limit_rps", {"min": 1000, "max": 2000})
    changed = g.generate_world(cfg, SEED)
    shape = lambda f: (f.fact_id, f.subject, f.attribute, f.valid_from, f.valid_to, f.supersedes)
    assert [shape(f) for f in base.facts] == [shape(f) for f in changed.facts]  # same chains, same dates, same IDs
    other = lambda w: [f for f in w.facts if f.attribute != "rate_limit_rps"]
    assert other(base) == other(changed)
    rates = lambda w: [f.value.v for f in w.facts if f.attribute == "rate_limit_rps"]
    assert rates(base) != rates(changed) and all(1000 <= v <= 2000 for v in rates(changed))


@pytest.mark.vp("T-I3")
def test_T_I3_the_history_probability_changes_chain_lengths_but_not_initial_values():
    cfg = set_in(toy(), "world.history.probability_numerator", 0)
    flat = g.generate_world(cfg, SEED)
    rich = g.generate_world(set_in(toy(), "world.history.probability_numerator", 2), SEED)
    assert len(flat.facts) < len(rich.facts)
    first = lambda w: {f.chain_id: f.value.v for f in w.facts if f.supersedes is None}
    assert first(flat) == first(rich)  # initial values come from the value/relation streams, not the history stream


# --------------------------------------------------------------------------- T-I6 invariants


def world_for(seed, config=None):
    return g.generate_world(config if config is not None else toy(), seed)


@pytest.mark.vp("T-I6")
def test_T_I6_generated_world_passes_k2_and_k3_validation_independently():
    world = world_for(SEED)
    cfg = toy()["world"]
    s.validate_world(list(world.entities), list(world.facts), reference_date=cfg["reference_date"], expected_counts=cfg["entity_counts"])
    current = precedence.resolve_world(list(world.facts), reference_date=cfg["reference_date"])
    assert all(f.valid_to is None for f in current.values())
    g.validate_generated_world(world, toy())


@pytest.mark.vp("T-I6")
def test_T_I6_each_world_invariant_inv_w1_to_w4_and_w6_holds():
    world = world_for(SEED)
    cfg = toy()["world"]
    # INV-W1: counts and ID shape
    for etype, count in cfg["entity_counts"].items():
        assert len([e for e in world.entities if e.etype == etype]) == count
    assert len({e.entity_id for e in world.entities}) == len(world.entities)
    # INV-W2: exactly one current fact per chain; acyclic supersedes ordered by valid_from; ends meet starts
    chains = {}
    for f in world.facts:
        chains.setdefault(f.chain_id, []).append(f)
    for links in chains.values():
        assert sum(1 for f in links if f.valid_to is None) == 1
        links.sort(key=lambda f: f.valid_from)
        for a, b in zip(links, links[1:]):
            assert b.supersedes == a.fact_id and a.valid_to == b.valid_from and a.valid_from < b.valid_from
        assert links[0].supersedes is None and links[-1].valid_to is None
    # INV-W3: references resolve and value types match the catalogue
    ids = {e.entity_id: e for e in world.entities}
    for f in world.facts:
        assert f.subject in ids
        spec = cat.attribute_spec(ids[f.subject].etype, f.attribute)
        assert f.value.t == spec.value.t
        if f.value.t == "entity":
            assert ids[f.value.v].etype == spec.value.target_etype
    # INV-W4: authority class and canonical source equal the catalogue
    for f in world.facts:
        spec = cat.attribute_spec(ids[f.subject].etype, f.attribute)
        assert (f.authority_class, f.canonical_source) == (spec.authority_class, spec.canonical_source)
    # INV-W6: names come from the configured pool and none is on the denylist
    for e in world.entities:
        assert e.name in cfg["name_pools"][e.etype] and e.name not in cfg["name_denylist"]


@pytest.mark.vp("T-I6")
def test_T_I6_invariants_hold_for_50_seeds_and_the_check_is_not_vacuous():
    lengths = []
    for seed in range(2000, 2050):
        world = world_for(seed)
        g.validate_generated_world(world, toy())
        chains = {}
        for f in world.facts:
            chains[f.chain_id] = chains.get(f.chain_id, 0) + 1
        lengths.extend(chains.values())
    assert 1 in lengths and max(lengths) == 3 and 2 in lengths  # single links, two-link and three-link histories all occur


@pytest.mark.vp("T-I6")
def test_T_I6_configured_types_units_bounds_cardinalities_and_history_shape_are_enforced():
    world = world_for(SEED)
    cfg = toy()["world"]
    ids = {e.entity_id: e for e in world.entities}
    chains = {}
    for f in world.facts:
        chains.setdefault(f.chain_id, []).append(f)
    # cardinality: one chain per configured attribute per entity, no others
    expected = {f"{e.entity_id}|{a}" for e in world.entities for a in cfg["attributes"][e.etype]}
    assert set(chains) == expected
    start = date.fromisoformat(cfg["timeline_start"])
    ref = date.fromisoformat(cfg["reference_date"])
    for f in world.facts:
        etype = ids[f.subject].etype
        spec = cat.attribute_spec(etype, f.attribute)
        key = f"{etype}.{f.attribute}"
        assert f.unit == spec.value.unit
        if f.value.t == "int":
            assert cfg["int_bounds"][key]["min"] <= f.value.v <= cfg["int_bounds"][key]["max"]
        elif f.value.t == "str":
            assert f.value.v in cfg["str_values"][key]
        elif f.value.t == "date":
            assert cfg["date_bounds"][key]["min"] <= f.value.v <= cfg["date_bounds"][key]["max"]
        elif f.value.t == "enum":
            assert f.value.v in spec.value.enum
        assert start <= date.fromisoformat(f.valid_from) <= ref
        assert f.fact_kind == ("relation" if f.value.t == "entity" else "attribute") and f.derived_from == ()
    for chain_id, links in chains.items():
        spec = cat.attribute_spec(ids[links[0].subject].etype, links[0].attribute)
        assert len(links) <= cfg["history"]["max_links"]
        assert len(links) == 1 or spec.may_have_history
        links.sort(key=lambda f: f.valid_from)
        assert all(a.value.v != b.value.v for a, b in zip(links, links[1:]))  # every link changes the value


@pytest.mark.vp("T-I6")
def test_T_I6_fact_ids_entity_ordinals_and_order_are_canonical():
    world = world_for(SEED)
    assert [f.fact_id for f in world.facts] == [f"F{n:04d}" for n in range(1, len(world.facts) + 1)]
    etypes = [e.etype for e in world.entities]
    assert etypes == sorted(etypes, key=cat.ETYPE_ORDER.index)
    for etype in cat.ETYPE_ORDER:
        assert [e.ordinal for e in world.entities if e.etype == etype] == list(range(toy()["world"]["entity_counts"][etype]))
    order = {e.entity_id: i for i, e in enumerate(world.entities)}
    keys = [(order[f.subject], cat.attributes_for(next(e.etype for e in world.entities if e.entity_id == f.subject)).index(
        cat.attribute_spec(next(e.etype for e in world.entities if e.entity_id == f.subject), f.attribute)), f.valid_from)
        for f in world.facts]
    assert keys == sorted(keys)


@pytest.mark.vp("T-I6")
def test_T_I6_no_unsupported_or_unresolved_feature_appears_in_a_generated_world():
    world = world_for(SEED)
    assert {e.etype for e in world.entities} <= set(cat.ETYPE_ORDER)
    assert not any(e.etype in cat.DEFERRED_ETYPES or e.entity_id.split(":")[0] in cat.DEFERRED_PREFIXES for e in world.entities)
    assert all(f.fact_kind != "derived" and not f.derived_from for f in world.facts)  # OD-5 unresolved
    assert all(f.authority_class != "record" for f in world.facts)  # OD-9, incidents and deployments excluded
    assert all(f.value.t != "month" for f in world.facts)
    assert "evidence" not in g.world_json_bytes(world).decode("utf-8")  # no evidence units are generated


@pytest.mark.vp("T-I6")
def test_T_I6_the_world_equals_an_independent_reference_derivation_from_the_contract_text():
    """Non-circular: hashlib-based RNG and a second implementation of the generation rules, in this file."""
    for seed in (1001, 1002, 7):
        assert as_tuples(world_for(seed)) == expected_world(toy(), seed)


@pytest.mark.vp("T-I6")
def test_T_I6_the_salt_is_the_four_big_endian_words_of_stream_ids_salt():
    salt = world_for(SEED).id_salt
    words = Ref(SEED, "ids/salt")
    assert salt == b"".join(words.u64().to_bytes(8, "big") for _ in range(4)) and len(salt) == 32


# --------------------------------------------------------------------------- T-I19 failure behaviour


def config_error(config, seed=SEED):
    with pytest.raises(g.WorldConfigError) as info:
        g.generate_world(config, seed)
    return info.value


WORLD_KEYS = ["reference_date", "timeline_start", "entity_counts", "name_pools", "name_denylist", "attributes",
              "int_bounds", "str_values", "date_bounds", "history"]


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("key", WORLD_KEYS)
def test_T_I19_every_missing_world_key_is_rejected_with_its_path(key):
    err = config_error(drop(toy(), f"world.{key}"))
    assert (err.path, err.code) == (f"config.world.{key}", "MISSING_KEY")


@pytest.mark.vp("T-I19")
def test_T_I19_missing_world_section_unknown_sections_and_wrong_types_are_rejected():
    assert (config_error({}).path, config_error({}).code) == ("config.world", "MISSING_KEY")
    assert config_error({"world": toy()["world"], "render": {}}).code == "UNKNOWN_KEY"
    assert config_error({"world": toy()["world"], "render": {}}).path == "config.render"
    assert config_error([]).code == "BAD_TYPE" and config_error("x").code == "BAD_TYPE"
    assert config_error({"world": []}).code == "BAD_TYPE"


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("edit, path", [
    (lambda c: c["world"].update({"derived_facts": True}), "config.world.derived_facts"),
    (lambda c: c["world"].update({"meetings": 12}), "config.world.meetings"),
    (lambda c: c["world"].update({"incidents": 30}), "config.world.incidents"),
    (lambda c: c["world"]["history"].update({"max_chain": 4}), "config.world.history.max_chain"),
    (lambda c: c["world"]["entity_counts"].update({"robot": 1}), "config.world.entity_counts.robot"),
    (lambda c: c["world"]["name_pools"].update({"robot": ["R2"]}), "config.world.name_pools.robot"),
    (lambda c: c["world"]["attributes"].update({"robot": []}), "config.world.attributes.robot"),
    (lambda c: c["world"]["int_bounds"].update({"service.rate_limit_rpm": {"min": 1, "max": 9}}), "config.world.int_bounds.service.rate_limit_rpm"),
    (lambda c: c["world"]["int_bounds"]["service.rate_limit_rps"].update({"step": 5}), "config.world.int_bounds.service.rate_limit_rps.step"),
    (lambda c: c["world"]["date_bounds"]["api_version.release_date"].update({"tz": "UTC"}), "config.world.date_bounds.api_version.release_date.tz"),
    (lambda c: c["world"]["str_values"].update({"endpoint.path": ["/x"]}), "config.world.str_values.endpoint.path"),
])
def test_T_I19_keys_the_generator_does_not_define_are_rejected_not_ignored(edit, path):
    cfg = toy()
    edit(cfg)
    err = config_error(cfg)
    assert (err.code, err.path) == ("UNKNOWN_KEY", path)


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("section", ["entity_counts", "name_pools", "attributes"])
@pytest.mark.parametrize("etype", ["incident", "deployment", "meeting"])
def test_T_I19_incident_deployment_and_meeting_types_are_unsupported(section, etype):
    cfg = toy()
    cfg["world"][section][etype] = 3 if section == "entity_counts" else []
    err = config_error(cfg)
    assert err.code == "UNSUPPORTED_FEATURE" and err.path == f"config.world.{section}.{etype}" and "outside" in err.message


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("etype, attribute", [
    ("service", "closed"), ("team", "colour"), ("person", "attendee"), ("endpoint", "severity"), ("service", "derived"),
    ("policy", "version"), ("person", "lead"),
])
def test_T_I19_attributes_outside_the_k2_catalogue_are_unsupported(etype, attribute):
    cfg = toy()
    cfg["world"]["attributes"][etype].append(attribute)
    err = config_error(cfg)
    assert err.code == "UNSUPPORTED_FEATURE" and err.path == f"config.world.attributes.{etype}.{attribute}"


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("etype", ["team", "person", "service", "endpoint", "api_version", "policy"])
@pytest.mark.parametrize("bad", [0, -1, 2.5, True, "3", None])
def test_T_I19_entity_counts_must_be_integers_of_at_least_one(etype, bad):
    cfg = set_in(toy(), f"world.entity_counts.{etype}", bad)
    err = config_error(cfg)
    assert (err.path, err.code) == (f"config.world.entity_counts.{etype}", "BAD_VALUE")


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("etype, names, code", [
    ("person", ["Mira K."], "INCONSISTENT"),  # fewer names than the 4 people
    ("team", ["Kestrel", "Kestrel", "Tern"], "BAD_VALUE"),  # duplicate
    ("team", ["Ana L.", "ana l", "Tern"], "BAD_VALUE"),  # distinct names, same ID slug
    ("team", ["Kestrel", "", "Tern"], "BAD_VALUE"),  # empty
    ("team", ["Kestrel", " Tern", "Orion"], "BAD_VALUE"),  # surrounding whitespace
    ("team", ["Kestrel", "Café", "Orion"], "BAD_VALUE"),  # not NFC
    ("team", ["Kestrel", "!!!", "Orion"], "BAD_VALUE"),  # no usable slug
    ("team", ["Kestrel", 5, "Orion"], "BAD_VALUE"),  # not a string
    ("person", ["Jordan Q.", "Ravi D.", "Tomas W.", "Ana L.", "Pia R."], "BAD_VALUE"),  # denylisted (INV-W6)
    ("person", ["jordan q.", "Ravi D.", "Tomas W.", "Ana L.", "Pia R."], "BAD_VALUE"),  # denylist is case-insensitive
    ("team", "Kestrel", "BAD_TYPE"),
])
def test_T_I19_invalid_name_pools_are_rejected(etype, names, code):
    err = config_error(set_in(toy(), f"world.name_pools.{etype}", names))
    assert err.code == code and err.path.startswith(f"config.world.name_pools.{etype}")


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("edit, path, code", [
    (lambda c: drop(c, "world.int_bounds.service.rate_limit_rps"), "config.world.int_bounds.service.rate_limit_rps", "MISSING_KEY"),
    (lambda c: c["world"]["int_bounds"].update({"team.lead": {"min": 1, "max": 2}}), "config.world.int_bounds.team.lead", "UNKNOWN_KEY"),
    (lambda c: c["world"]["int_bounds"].update({"service.rate_limit_rps": {"min": 9, "max": 5}}), "config.world.int_bounds.service.rate_limit_rps", "BAD_VALUE"),
    (lambda c: c["world"]["int_bounds"].update({"service.rate_limit_rps": {"min": 5, "max": 5}}), "config.world.int_bounds.service.rate_limit_rps", "BAD_VALUE"),
    (lambda c: c["world"]["int_bounds"].update({"service.rate_limit_rps": {"min": 1.5, "max": 5}}), "config.world.int_bounds.service.rate_limit_rps", "BAD_TYPE"),
    (lambda c: c["world"]["int_bounds"].update({"service.rate_limit_rps": {"min": True, "max": 5}}), "config.world.int_bounds.service.rate_limit_rps", "BAD_TYPE"),
    (lambda c: c["world"]["int_bounds"].update({"service.rate_limit_rps": {"min": 1}}), "config.world.int_bounds.service.rate_limit_rps.max", "MISSING_KEY"),
    (lambda c: drop(c, "world.str_values.endpoint.auth_scope"), "config.world.str_values.endpoint.auth_scope", "MISSING_KEY"),
    (lambda c: c["world"]["str_values"].update({"endpoint.auth_scope": ["a", "a"]}), "config.world.str_values.endpoint.auth_scope", "BAD_VALUE"),
    (lambda c: c["world"]["str_values"].update({"endpoint.auth_scope": ["only-one"]}), "config.world.str_values.endpoint.auth_scope", "BAD_VALUE"),
    (lambda c: c["world"]["str_values"].update({"endpoint.auth_scope": []}), "config.world.str_values.endpoint.auth_scope", "BAD_VALUE"),
    (lambda c: c["world"]["str_values"].update({"endpoint.auth_scope": ["ok", " padded"]}), "config.world.str_values.endpoint.auth_scope", "BAD_VALUE"),
    (lambda c: drop(c, "world.date_bounds.policy.effective_date"), "config.world.date_bounds.policy.effective_date", "MISSING_KEY"),
    (lambda c: c["world"]["date_bounds"].update({"policy.effective_date": {"min": "2026-01-01", "max": "2025-01-01"}}), "config.world.date_bounds.policy.effective_date", "BAD_VALUE"),
    (lambda c: c["world"]["date_bounds"].update({"policy.effective_date": {"min": "2025-02-30", "max": "2026-01-01"}}), "config.world.date_bounds.policy.effective_date.min", "BAD_VALUE"),
])
def test_T_I19_bounds_and_value_domains_must_be_explicit_and_consistent(edit, path, code):
    cfg = toy()
    edit(cfg)
    err = config_error(cfg)
    assert (err.path, err.code) == (path, code)


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("path, value, code", [
    ("world.reference_date", "2026-9-30", "BAD_VALUE"),
    ("world.reference_date", "30/09/2026", "BAD_VALUE"),
    ("world.reference_date", 20260930, "BAD_VALUE"),
    ("world.timeline_start", "2027-01-01", "INCONSISTENT"),
    ("world.timeline_start", "2024-02-30", "BAD_VALUE"),
    ("world.history.probability_denominator", 0, "BAD_VALUE"),
    ("world.history.probability_numerator", 3, "BAD_VALUE"),
    ("world.history.probability_numerator", -1, "BAD_VALUE"),
    ("world.history.probability_numerator", 0.5, "BAD_TYPE"),
    ("world.history.probability_numerator", True, "BAD_TYPE"),
    ("world.history.max_links", 1, "BAD_VALUE"),
    ("world.history.max_links", 100000, "BAD_VALUE"),
    ("world.history.max_links", "3", "BAD_TYPE"),
    ("world.name_denylist", "Jordan Q.", "BAD_TYPE"),
    ("world.name_denylist", [1], "BAD_TYPE"),
])
def test_T_I19_dates_probabilities_and_history_limits_are_validated(path, value, code):
    err = config_error(set_in(toy(), path, value))
    assert (err.path, err.code) == (f"config.{path}", code)


@pytest.mark.vp("T-I19")
def test_T_I19_a_relation_that_can_change_needs_at_least_two_targets():
    cfg = set_in(toy(), "world.entity_counts.team", 1)
    err = config_error(cfg)
    assert err.code == "INCONSISTENT" and err.path == "config.world.entity_counts.team"
    # with no history possible one target is enough, and bounds may then be a single value
    cfg = set_in(set_in(toy(), "world.entity_counts.team", 1), "world.history.probability_numerator", 0)
    set_in(cfg, "world.int_bounds.service.rate_limit_rps", {"min": 7, "max": 7})
    world = g.generate_world(cfg, SEED)
    assert len(world.facts) == len({f.chain_id for f in world.facts}) and {f.value.v for f in world.facts if f.attribute == "rate_limit_rps"} == {7}


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("bad", [1001.0, True, "1001", None, [1001]])
def test_T_I19_the_world_seed_must_be_an_integer(bad):
    err = config_error(toy(), bad)
    assert (err.path, err.code) == ("world_seed", "BAD_TYPE")


@pytest.mark.vp("T-I19")
def test_T_I19_more_facts_than_a_four_digit_fact_id_can_number_is_a_structured_error():
    cfg = toy()
    cfg["world"]["entity_counts"]["person"] = 5000
    cfg["world"]["name_pools"]["person"] = [f"Person {i} A." for i in range(5000)]
    cfg["world"]["history"]["probability_numerator"] = 0
    with pytest.raises(g.WorldValidationError) as info:
        g.generate_world(cfg, SEED)
    assert info.value.stage == "generation" and "9999" in info.value.message


def forged(world, **changes):
    return g.World(**{**{"entities": world.entities, "facts": world.facts, "id_salt": world.id_salt, "config_sha256": world.config_sha256}, **changes})


def validation_error(world, stage):
    with pytest.raises(g.WorldValidationError) as info:
        g.validate_generated_world(world, toy())
    assert info.value.stage == stage, info.value
    return info.value


@pytest.mark.vp("T-I19")
def test_T_I19_invalid_worlds_fail_with_the_stage_that_found_the_problem():
    world = world_for(SEED)
    validation_error(forged(world, entities=world.entities + (world.entities[0],)), "K2 schema")
    validation_error(forged(world, facts=world.facts[:-1] + (world.facts[0],)), "K2 schema")  # duplicate fact_id
    chain_ids = {f.chain_id for f in world.facts}
    drop_chain = next(c for c in sorted(chain_ids) if c.endswith("|tier"))
    err = validation_error(forged(world, facts=tuple(f for f in world.facts if f.chain_id != drop_chain)), "cardinality")
    assert drop_chain in err.message
    validation_error(forged(world, facts=(world.facts[1], world.facts[0]) + world.facts[2:]), "canonical order")
    validation_error(forged(world, id_salt=b"short"), "salt")
    renamed = s.Entity(world.entities[0].entity_id, world.entities[0].etype, "Jordan Q.", 0)
    validation_error(forged(world, entities=(renamed,) + world.entities[1:]), "INV-W6")
    outside_pool = s.Entity(world.entities[0].entity_id, world.entities[0].etype, "Not In The Pool", 0)
    validation_error(forged(world, entities=(outside_pool,) + world.entities[1:]), "INV-W6")


@pytest.mark.vp("T-I19")
def test_T_I19_the_validation_stage_rejects_a_denylisted_name_even_when_it_is_in_the_pool():
    import dataclasses

    world = world_for(SEED)
    wc = dataclasses.replace(g.parse_world_config(toy()), name_denylist=(world.entities[0].name.upper(),))
    with pytest.raises(g.WorldValidationError) as info:
        g.validate_generated_world(world, wc)
    assert info.value.stage == "INV-W6" and "denylist" in info.value.message


@pytest.mark.vp("T-I19")
def test_T_I19_a_k3_history_failure_is_reported_as_such_with_the_underlying_error(monkeypatch):
    def boom(facts, reference_date):
        raise precedence.HistoryError([precedence.HistoryIssue("NO_CURRENT_FACT", "x|y", None, (), "forced")])

    world = world_for(SEED)  # generated before the check is made to fail
    monkeypatch.setattr(g.precedence, "resolve_world", boom)
    err = validation_error(world, "K3 history")
    assert isinstance(err.cause, precedence.HistoryError) and "NO_CURRENT_FACT" in err.message


@pytest.mark.vp("T-I19")
def test_T_I19_a_derived_fact_is_rejected_because_derived_facts_are_not_generated():
    world = world_for(SEED)
    f = world.facts[0]
    derived = s.Fact.from_dict({**f.to_dict(), "fact_kind": "derived", "derived_from": [world.facts[1].fact_id]})
    validation_error(forged(world, facts=(derived,) + world.facts[1:]), "cardinality")


@pytest.mark.vp("T-I19")
def test_T_I19_write_world_validates_first_and_writes_nothing_on_failure(tmp_path):
    world = world_for(SEED)
    bad = forged(world, id_salt=b"short")
    target = tmp_path / "out"
    with pytest.raises(g.WorldValidationError):
        g.write_world(bad, toy(), str(target))
    assert not target.exists()
    with pytest.raises(g.WorldConfigError):
        g.write_world(world, {"world": {}}, str(target))
    assert not target.exists()


@pytest.mark.vp("T-I19")
def test_T_I19_a_pre_existing_output_with_different_content_is_never_overwritten(tmp_path):
    cfg = toy()
    target = str(tmp_path / "out")
    first = g.generate_world(cfg, SEED)
    g.write_world(first, cfg, target)
    g.write_world(first, cfg, target)  # identical content: accepted
    before = open(os.path.join(target, "world.json"), "rb").read()
    with pytest.raises(g.WorldValidationError) as info:
        g.write_world(g.generate_world(cfg, 1002), cfg, target)
    assert info.value.stage == "output"
    assert open(os.path.join(target, "world.json"), "rb").read() == before
    assert open(os.path.join(target, "id_salt.hex"), "rb").read().decode() == first.id_salt.hex()


@pytest.mark.vp("T-I19")
def test_T_I19_slugify_reproduces_the_wm_examples():
    assert g.slugify("pricing-svc") == "pricing-svc"
    assert g.slugify("GET /v1/shipments") == "get-v1-shipments"  # WM example ep:get-v1-shipments
    assert g.slugify("Mira K.") == "mira-k" and g.slugify("  Kestrel!! ") == "kestrel"


# --------------------------------------------------------------------------- traceability


def test_T_I1_k4_traceability_every_test_maps_to_exactly_one_known_requirement():
    plan = open(os.path.join(REPO, "docs", "M1-VALIDATION-PLAN.md"), encoding="utf-8").read()
    known = {"T-I1", "T-I3", "T-I6", "T-I19"}
    for requirement in known:
        assert re.search(rf"^\| {re.escape(requirement)} \|", plan, flags=re.M), requirement
    covered, count = set(), 0
    for path in sorted(glob.glob(os.path.join(HERE, "test_k4_*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_") and node.name != "test_T_I1_k4_traceability_every_test_maps_to_exactly_one_known_requirement":
                ids = {d.args[0].value for d in node.decorator_list
                       if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "vp"}
                assert len(ids) == 1 and ids <= known, (node.name, ids)
                assert node.name.startswith("test_" + next(iter(ids)).replace("-", "_") + "_"), node.name
                covered |= ids
                count += 1
    assert covered == known and count > 0
