"""Deterministic toy-world generator, stage S1 (K4 stable subset).

``generate_world(config, world_seed)`` builds the entities, facts and ``id_salt`` of a world from an explicit
configuration (Gen section 2 S1; Plan M1) using only the K1 RNG streams, the K2 records and catalogue, and the K3
history checks. Nothing is defaulted: every parameter the specifications leave open (name pools, value bounds,
timeline, history shape) must be given in the configuration, and anything unsupported is rejected.

Supported: the entity types team, person, service, endpoint, api_version and policy and their K2 catalogue
attributes (types, units, enum domains, authority class and canonical source come from the catalogue).

Rejected, not defaulted (outside the K2/K4 stable subset or unresolved): incident, deployment and meeting entities,
NULL-dependent fields, derived facts (OD-5), record-row and index-entry units, statement-level precedence, and any
configuration key this generator does not define.

Streams used (Gen section 3.3): ``world/entity-names/<etype>``, ``world/value/<subject>/<attribute>`` (initial value),
``world/relation/<subject>/<attribute>`` (initial relation target), ``world/history/<subject>/<attribute>`` (whether the
chain has history, the number of links, the change dates and the later values) and ``ids/salt``.

Provisional conventions (the design documents are silent; none is an owner decision) are listed in the docstrings
of the functions that apply them:

* world.json is ``{"entities": [...], "facts": [...]}`` in canonical order, written as canonical JSON with no
  trailing newline; id_salt.hex is 64 lowercase hex characters with no trailing newline.
* ``id_salt`` is the four ``u64`` words of stream ``ids/salt``, each 8 bytes big-endian.
* An entity's ID slug is its name lower-cased with each run of characters outside ``[a-z0-9]`` replaced by one ``-``
  and the ends trimmed (this reproduces the WM examples ``svc:pricing-svc`` and ``ep:get-v1-shipments``).
* Every entity gets exactly one chain for each attribute the configuration lists for its type.
* A chain with history changes value at each link: consecutive values differ.
* Relation targets are drawn uniformly from the target type's entities, with no coupling between relations
  (for example a team's lead need not belong to that team).
"""

from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from typing import Any, Mapping, Optional, Sequence

from ebr.common import canonical, rng
from ebr.world import catalogue as cat
from ebr.world import precedence
from ebr.world import schema as s

__all__ = [
    "WorldConfigError",
    "WorldValidationError",
    "World",
    "WorldConfig",
    "parse_world_config",
    "generate_world",
    "validate_generated_world",
    "world_json_bytes",
    "write_world",
    "slugify",
]

_WORLD_KEYS = (
    "reference_date", "timeline_start", "entity_counts", "name_pools", "name_denylist", "attributes",
    "int_bounds", "str_values", "date_bounds", "history",
)
_HISTORY_KEYS = ("probability_numerator", "probability_denominator", "max_links")
_MAX_FACTS = 9999  # fact_id is F + 4 digits (WM section 3.2)
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class WorldConfigError(ValueError):
    """An invalid or unsupported configuration. ``path`` names the offending key (``world.history.max_links``)."""

    def __init__(self, path: str, code: str, message: str) -> None:
        super().__init__(f"{path}: {code}: {message}")
        self.path = path
        self.code = code
        self.message = message


class WorldValidationError(ValueError):
    """A generated (or supplied) world failed a check. ``stage`` names the check; ``cause`` is the underlying error."""

    def __init__(self, stage: str, message: str, cause: Optional[BaseException] = None) -> None:
        super().__init__(f"{stage}: {message}")
        self.stage = stage
        self.message = message
        self.cause = cause


# --------------------------------------------------------------------------- configuration


def _fail(path: str, code: str, message: str) -> None:
    raise WorldConfigError(path, code, message)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _object(path: str, value: Any, required: Sequence[str]) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        _fail(path, "BAD_TYPE", f"expected an object, got {type(value).__name__}")
    for key in required:
        if key not in value:
            _fail(f"{path}.{key}", "MISSING_KEY", "required key is missing")
    for key in sorted(value):
        if key not in required:
            _fail(f"{path}.{key}", "UNKNOWN_KEY", "this key is not defined by the generator")
    return value


def _iso(path: str, value: Any) -> int:
    """Validates an ISO calendar date and returns its proleptic ordinal."""
    if not isinstance(value, str) or not _ISO_RE.match(value):
        _fail(path, "BAD_VALUE", f"expected an ISO calendar date YYYY-MM-DD, got {value!r}")
    try:
        return date.fromisoformat(value).toordinal()
    except ValueError:
        _fail(path, "BAD_VALUE", f"{value!r} is not a calendar date")
    raise AssertionError("unreachable")


def _etype_keys(path: str, value: Any, allow_empty_lists: bool = True) -> Mapping[str, Any]:
    """An object keyed by exactly the six supported entity types; unsupported types get a clear message."""
    if not isinstance(value, Mapping):
        _fail(path, "BAD_TYPE", f"expected an object, got {type(value).__name__}")
    for key in sorted(value):
        if key in cat.DEFERRED_ETYPES:
            _fail(f"{path}.{key}", "UNSUPPORTED_FEATURE", f"{key} is outside the K2/K4 stable subset (incident, deployment, meeting)")
        if key not in cat.ETYPE_ORDER:
            _fail(f"{path}.{key}", "UNKNOWN_KEY", f"unknown entity type; expected one of {list(cat.ETYPE_ORDER)}")
    for etype in cat.ETYPE_ORDER:
        if etype not in value:
            _fail(f"{path}.{etype}", "MISSING_KEY", "required entity type is missing")
    return value


def slugify(name: str) -> str:
    """Lower-case; each run of characters outside [a-z0-9] becomes one '-'; trim '-' (provisional convention)."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


@dataclass(frozen=True)
class WorldConfig:
    reference_date: str
    timeline_start: str
    entity_counts: dict
    name_pools: dict
    name_denylist: tuple
    attributes: dict  # etype -> tuple of attribute names, catalogue order
    int_bounds: dict  # "etype.attribute" -> (min, max)
    str_values: dict  # "etype.attribute" -> tuple
    date_bounds: dict  # "etype.attribute" -> (min ordinal, max ordinal)
    history_num: int
    history_den: int
    max_links: int
    reference_ordinal: int
    start_ordinal: int


def parse_world_config(config: Any) -> WorldConfig:
    """Validate the configuration and return it in a normalised form. Raises ``WorldConfigError``."""
    if not isinstance(config, Mapping):
        _fail("config", "BAD_TYPE", f"expected an object, got {type(config).__name__}")
    for key in sorted(config):
        if key != "world":
            _fail(f"config.{key}", "UNKNOWN_KEY", "only the 'world' section is supported at this stage")
    if "world" not in config:
        _fail("config.world", "MISSING_KEY", "required section is missing")
    w = _object("config.world", config["world"], _WORLD_KEYS)

    ref = _iso("config.world.reference_date", w["reference_date"])
    start = _iso("config.world.timeline_start", w["timeline_start"])
    if start > ref:
        _fail("config.world.timeline_start", "INCONSISTENT", "must not be after reference_date")
    days = ref - start + 1

    h = _object("config.world.history", w["history"], _HISTORY_KEYS)
    num, den, max_links = h["probability_numerator"], h["probability_denominator"], h["max_links"]
    for key, val in (("probability_numerator", num), ("probability_denominator", den), ("max_links", max_links)):
        if not _is_int(val):
            _fail(f"config.world.history.{key}", "BAD_TYPE", f"expected an integer, got {val!r}")
    if den < 1:
        _fail("config.world.history.probability_denominator", "BAD_VALUE", "requires denominator >= 1")
    if not 0 <= num <= den:
        _fail("config.world.history.probability_numerator", "BAD_VALUE", "requires 0 <= numerator <= denominator")
    if max_links < 2 or max_links > days:
        _fail("config.world.history.max_links", "BAD_VALUE", f"requires 2 <= max_links <= the {days} days of the timeline")

    counts = _etype_keys("config.world.entity_counts", w["entity_counts"])
    for etype in cat.ETYPE_ORDER:
        if not _is_int(counts[etype]) or counts[etype] < 1:
            _fail(f"config.world.entity_counts.{etype}", "BAD_VALUE", f"expected an integer >= 1, got {counts[etype]!r}")

    denylist = w["name_denylist"]
    if not isinstance(denylist, list) or any(not isinstance(x, str) for x in denylist):
        _fail("config.world.name_denylist", "BAD_TYPE", "expected a list of strings")
    denied = {unicodedata.normalize("NFC", x).casefold(): None for x in denylist}

    pools = _etype_keys("config.world.name_pools", w["name_pools"])
    for etype in cat.ETYPE_ORDER:
        path = f"config.world.name_pools.{etype}"
        pool = pools[etype]
        if not isinstance(pool, list):
            _fail(path, "BAD_TYPE", "expected a list of names")
        seen_names: dict[str, None] = {}
        seen_slugs: dict[str, None] = {}
        for index, name in enumerate(pool):
            where = f"{path}[{index}]"
            if not isinstance(name, str) or name == "" or name != name.strip() or name != unicodedata.normalize("NFC", name):
                _fail(where, "BAD_VALUE", f"expected a non-empty NFC name without surrounding whitespace, got {name!r}")
            slug = slugify(name)
            if not _SLUG_RE.match(slug):
                _fail(where, "BAD_VALUE", f"{name!r} has no usable ID slug")
            if name in seen_names or slug in seen_slugs:
                _fail(where, "BAD_VALUE", f"{name!r} duplicates another name or ID slug in this pool")
            if name.casefold() in denied:
                _fail(where, "BAD_VALUE", f"{name!r} is on the real-person denylist (INV-W6)")
            seen_names[name] = None
            seen_slugs[slug] = None
        if len(pool) < counts[etype]:
            _fail(path, "INCONSISTENT", f"{len(pool)} names cannot supply {counts[etype]} {etype} entities")

    attributes_in = _etype_keys("config.world.attributes", w["attributes"])
    attributes: dict[str, tuple] = {}
    int_keys: list[str] = []
    str_keys: list[str] = []
    date_keys: list[str] = []
    for etype in cat.ETYPE_ORDER:
        path = f"config.world.attributes.{etype}"
        listed = attributes_in[etype]
        if not isinstance(listed, list) or any(not isinstance(x, str) for x in listed):
            _fail(path, "BAD_TYPE", "expected a list of attribute names")
        if len(set(listed)) != len(listed):
            _fail(path, "BAD_VALUE", "duplicate attribute")
        chosen = []
        for name in listed:
            spec = cat.attribute_spec(etype, name)
            if spec is None:
                allowed = [a.attribute for a in cat.attributes_for(etype)]
                _fail(f"{path}.{name}", "UNSUPPORTED_FEATURE", f"{name!r} is not a K2 catalogue attribute of {etype}; supported: {allowed}")
            chosen.append(spec)
        chosen.sort(key=lambda a: cat.attributes_for(etype).index(a))
        attributes[etype] = tuple(a.attribute for a in chosen)
        for spec in chosen:
            key = f"{etype}.{spec.attribute}"
            can_change = spec.may_have_history and num > 0
            if spec.value.t == "int":
                int_keys.append(key)
            elif spec.value.t == "str":
                str_keys.append(key)
            elif spec.value.t == "date":
                date_keys.append(key)
            elif spec.value.t == "entity":
                targets = counts[spec.value.target_etype]
                if can_change and targets < 2:
                    _fail(f"config.world.entity_counts.{spec.value.target_etype}", "INCONSISTENT", f"{key} can change and needs at least 2 {spec.value.target_etype} entities")
            # enums come from the catalogue

    def keyed(section: str, required: list[str]) -> Mapping[str, Any]:
        value = w[section]
        if not isinstance(value, Mapping):
            _fail(f"config.world.{section}", "BAD_TYPE", f"expected an object, got {type(value).__name__}")
        for key in required:
            if key not in value:
                _fail(f"config.world.{section}.{key}", "MISSING_KEY", f"required for the configured attribute {key}")
        for key in sorted(value):
            if key not in required:
                _fail(f"config.world.{section}.{key}", "UNKNOWN_KEY", "not a configured attribute of this kind")
        return value

    def changes(key: str) -> bool:
        etype, attribute = key.split(".")
        return cat.attribute_spec(etype, attribute).may_have_history and num > 0

    int_in = keyed("int_bounds", int_keys)
    int_bounds: dict[str, tuple] = {}
    for key in int_keys:
        b = _object(f"config.world.int_bounds.{key}", int_in[key], ("min", "max"))
        lo, hi = b["min"], b["max"]
        if not _is_int(lo) or not _is_int(hi):
            _fail(f"config.world.int_bounds.{key}", "BAD_TYPE", f"min and max must be integers, got {lo!r}, {hi!r}")
        if lo > hi or (changes(key) and lo == hi):
            _fail(f"config.world.int_bounds.{key}", "BAD_VALUE", "requires min <= max, and min < max when the value can change")
        int_bounds[key] = (lo, hi)

    str_in = keyed("str_values", str_keys)
    str_values: dict[str, tuple] = {}
    for key in str_keys:
        vals = str_in[key]
        path = f"config.world.str_values.{key}"
        if not isinstance(vals, list) or not vals:
            _fail(path, "BAD_VALUE", "expected a non-empty list of strings")
        for item in vals:
            if not isinstance(item, str) or item == "" or item != item.strip() or item != unicodedata.normalize("NFC", item):
                _fail(path, "BAD_VALUE", f"expected non-empty NFC strings without surrounding whitespace, got {item!r}")
        if len(set(vals)) != len(vals) or (changes(key) and len(vals) < 2):
            _fail(path, "BAD_VALUE", "values must be unique, and at least 2 when the value can change")
        str_values[key] = tuple(vals)

    date_in = keyed("date_bounds", date_keys)
    date_bounds: dict[str, tuple] = {}
    for key in date_keys:
        b = _object(f"config.world.date_bounds.{key}", date_in[key], ("min", "max"))
        lo = _iso(f"config.world.date_bounds.{key}.min", b["min"])
        hi = _iso(f"config.world.date_bounds.{key}.max", b["max"])
        if lo > hi or (changes(key) and lo == hi):
            _fail(f"config.world.date_bounds.{key}", "BAD_VALUE", "requires min <= max, and min < max when the value can change")
        date_bounds[key] = (lo, hi)

    return WorldConfig(
        reference_date=w["reference_date"], timeline_start=w["timeline_start"], entity_counts=dict(counts),
        name_pools={e: tuple(pools[e]) for e in cat.ETYPE_ORDER}, name_denylist=tuple(denylist),
        attributes=attributes, int_bounds=int_bounds, str_values=str_values, date_bounds=date_bounds,
        history_num=num, history_den=den, max_links=max_links, reference_ordinal=ref, start_ordinal=start,
    )


# --------------------------------------------------------------------------- the world


@dataclass(frozen=True)
class World:
    entities: tuple  # Entity, canonical order (etype order, ordinal)
    facts: tuple  # Fact, canonical order (WM section 5.1), fact_ids F0001...
    id_salt: bytes  # 32 bytes
    config_sha256: str


def _make_salt(world_seed: int) -> bytes:
    stream = rng.stream(world_seed, "ids/salt")
    return b"".join(stream.u64().to_bytes(8, "big") for _ in range(4))


def _make_entities(wc: WorldConfig, world_seed: int) -> list:
    entities = []
    for etype in cat.ETYPE_ORDER:
        names = rng.stream(world_seed, f"world/entity-names/{etype}").sample(list(wc.name_pools[etype]), wc.entity_counts[etype])
        for ordinal, name in enumerate(names):
            entities.append(s.Entity(f"{cat.ID_PREFIX[etype]}:{slugify(name)}", etype, name, ordinal))
    return entities


def _domain_size_error(key: str) -> WorldValidationError:
    return WorldValidationError("generation", f"{key} has no value other than the previous one to change to")


def _draw_initial(spec: cat.AttributeSpec, key: str, wc: WorldConfig, targets: dict, stream: rng.Stream):
    t = spec.value.t
    if t == "enum":
        return stream.choice(list(spec.value.enum))
    if t == "entity":
        return stream.choice(targets[spec.value.target_etype])
    if t == "int":
        lo, hi = wc.int_bounds[key]
        return stream.randint(lo, hi)
    if t == "str":
        return stream.choice(list(wc.str_values[key]))
    lo, hi = wc.date_bounds[key]  # date: drawn as an ordinal, rendered ISO
    return date.fromordinal(stream.randint(lo, hi)).isoformat()


def _draw_other(spec: cat.AttributeSpec, key: str, wc: WorldConfig, targets: dict, stream: rng.Stream, previous):
    """A value different from ``previous`` (a chain with history changes value at every link)."""
    t = spec.value.t
    if t in ("enum", "entity", "str"):
        domain = list(spec.value.enum) if t == "enum" else (targets[spec.value.target_etype] if t == "entity" else list(wc.str_values[key]))
        others = [x for x in domain if x != previous]
        if not others:
            raise _domain_size_error(key)
        return stream.choice(others)
    if t == "int":
        lo, hi = wc.int_bounds[key]
        drawn = stream.randint(lo, hi - 1)
        return drawn + 1 if drawn >= previous else drawn
    lo, hi = wc.date_bounds[key]
    prev_ord = date.fromisoformat(previous).toordinal()
    drawn = stream.randint(lo, hi - 1)
    return date.fromordinal(drawn + 1 if drawn >= prev_ord else drawn).isoformat()


def _distinct_days(stream: rng.Stream, lo: int, hi: int, count: int) -> list:
    """``count`` distinct day ordinals drawn uniformly from [lo, hi], ascending. Draws are repeated until distinct;
    ``count`` is at most ``max_links`` and never exceeds the number of days, so this ends (provisional convention)."""
    chosen: dict[int, None] = {}
    while len(chosen) < count:
        chosen[stream.randint(lo, hi)] = None
    return sorted(chosen)


def _make_facts(wc: WorldConfig, entities: list, world_seed: int) -> list:
    targets = {etype: [e.entity_id for e in entities if e.etype == etype] for etype in cat.ETYPE_ORDER}
    facts = []
    for entity in entities:
        for attribute in wc.attributes[entity.etype]:
            spec = cat.attribute_spec(entity.etype, attribute)
            key = f"{entity.etype}.{attribute}"
            base = f"{entity.entity_id}/{attribute}"
            history = rng.stream(world_seed, f"world/history/{base}")
            initial = rng.stream(world_seed, f"world/relation/{base}" if spec.value.t == "entity" else f"world/value/{base}")
            links = 1
            if spec.may_have_history and history.bernoulli(wc.history_num, wc.history_den):
                links = history.randint(2, wc.max_links)
            starts = _distinct_days(history, wc.start_ordinal, wc.reference_ordinal, links)
            values = [_draw_initial(spec, key, wc, targets, initial)]
            for _ in range(links - 1):
                values.append(_draw_other(spec, key, wc, targets, history, values[-1]))
            for index in range(links):
                if len(facts) >= _MAX_FACTS:
                    raise WorldValidationError("generation", f"more than {_MAX_FACTS} facts: fact_id F + 4 digits cannot number them")
                facts.append(s.Fact.from_dict({
                    "fact_id": f"F{len(facts) + 1:04d}",
                    "subject": entity.entity_id,
                    "attribute": attribute,
                    "value": {"t": spec.value.t, "v": values[index]},
                    "unit": spec.value.unit,
                    "valid_from": date.fromordinal(starts[index]).isoformat(),
                    "valid_to": date.fromordinal(starts[index + 1]).isoformat() if index + 1 < links else None,
                    "supersedes": facts[-1].fact_id if index > 0 else None,
                    "authority_class": spec.authority_class,
                    "chain_id": f"{entity.entity_id}|{attribute}",
                    "fact_kind": "relation" if spec.value.t == "entity" else "attribute",
                    "derived_from": [],
                    "canonical_source": spec.canonical_source,
                }))
    return facts


def validate_generated_world(world: World, config: Any) -> None:
    """Every check run before a world is returned or written. Raises ``WorldValidationError`` naming the stage.

    Stages: ``K2 schema`` (``validate_world``: INV-W1 counts, INV-W2 chains, INV-W3 references, INV-W4 catalogue
    fields), ``K3 history`` (``resolve_world`` at the reference date), ``cardinality`` (one chain per configured
    attribute of each entity, and no other), ``canonical order`` (fact_ids F0001... in WM section 5.1 order),
    ``INV-W6`` (names from the pool, none on the denylist) and ``salt``. INV-W5 (``is_latest_version``) has no field
    in WM and INV-W7 (derived facts) is vacuous because none are generated.
    """
    wc = config if isinstance(config, WorldConfig) else parse_world_config(config)
    try:
        s.validate_world(list(world.entities), list(world.facts), reference_date=wc.reference_date, expected_counts=wc.entity_counts)
    except s.SchemaError as exc:
        raise WorldValidationError("K2 schema", str(exc), exc) from exc
    try:
        precedence.resolve_world(list(world.facts), reference_date=wc.reference_date)
    except precedence.HistoryError as exc:
        raise WorldValidationError("K3 history", str(exc), exc) from exc

    expected_chains: dict[str, None] = {}
    for entity in world.entities:
        for attribute in wc.attributes[entity.etype]:
            expected_chains[f"{entity.entity_id}|{attribute}"] = None
    actual_chains: dict[str, None] = {f.chain_id: None for f in world.facts}
    missing = sorted(c for c in expected_chains if c not in actual_chains)
    extra = sorted(c for c in actual_chains if c not in expected_chains)
    if missing or extra:
        raise WorldValidationError("cardinality", f"missing chains {missing}; unexpected chains {extra}")
    for fact in world.facts:
        if fact.derived_from or fact.fact_kind == "derived":
            raise WorldValidationError("cardinality", f"{fact.fact_id}: derived facts are not generated (OD-5 is unresolved)")

    order = {e.entity_id: (cat.ETYPE_ORDER.index(e.etype), e.ordinal) for e in world.entities}
    keys = [(order[f.subject], cat.attributes_for(_etype(f.subject)).index(cat.attribute_spec(_etype(f.subject), f.attribute)), f.valid_from) for f in world.facts]
    if keys != sorted(keys) or [f.fact_id for f in world.facts] != [f"F{n:04d}" for n in range(1, len(world.facts) + 1)]:
        raise WorldValidationError("canonical order", "facts are not numbered F0001.. in (subject, attribute, valid_from) order")

    denied = {unicodedata.normalize("NFC", x).casefold(): None for x in wc.name_denylist}
    for entity in world.entities:
        if entity.name not in wc.name_pools[entity.etype]:
            raise WorldValidationError("INV-W6", f"{entity.entity_id}: name {entity.name!r} is not from the configured pool")
        if entity.name.casefold() in denied:
            raise WorldValidationError("INV-W6", f"{entity.entity_id}: name {entity.name!r} is on the denylist")
    if not isinstance(world.id_salt, bytes) or len(world.id_salt) != 32:
        raise WorldValidationError("salt", "id_salt must be 32 bytes")


def _etype(entity_id: str) -> str:
    return cat.PREFIX_ETYPE[entity_id.split(":", 1)[0]]


def generate_world(config: Any, world_seed: int) -> World:
    """Generate and validate a world. Raises ``WorldConfigError`` or ``WorldValidationError``; never returns an invalid world."""
    if not _is_int(world_seed):
        raise WorldConfigError("world_seed", "BAD_TYPE", f"expected an integer seed, got {world_seed!r}")
    wc = parse_world_config(config)
    entities = _make_entities(wc, world_seed)
    facts = _make_facts(wc, entities, world_seed)
    world = World(tuple(entities), tuple(facts), _make_salt(world_seed), canonical.sha256_canonical(config))
    validate_generated_world(world, wc)
    return world


def world_json_bytes(world: World) -> bytes:
    """Canonical bytes of ``world.json`` (provisional layout: entities then facts, canonical order, no trailing newline)."""
    return canonical.canonical_bytes({
        "entities": [e.to_dict() for e in world.entities],
        "facts": [f.to_dict() for f in world.facts],
    })


def write_world(world: World, config: Any, directory: str) -> tuple[str, str]:
    """Validate, then write ``world.json`` and ``id_salt.hex`` into ``directory`` (created if needed).

    A pre-existing file with different content is not overwritten (Val T-I19 c): it raises ``WorldValidationError``.
    Returns the two paths. Nothing is written if validation fails.
    """
    validate_generated_world(world, config)
    outputs = {"world.json": world_json_bytes(world), "id_salt.hex": world.id_salt.hex().encode("ascii")}
    for name, data in outputs.items():
        path = os.path.join(directory, name)
        if os.path.exists(path):
            with open(path, "rb") as handle:
                if handle.read() != data:
                    raise WorldValidationError("output", f"{path} already exists with different content")
    os.makedirs(directory, exist_ok=True)
    paths = []
    for name, data in outputs.items():
        path = os.path.join(directory, name)
        with open(path, "wb") as handle:
            handle.write(data)
        paths.append(path)
    return paths[0], paths[1]
