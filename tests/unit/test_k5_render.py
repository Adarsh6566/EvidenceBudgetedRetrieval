"""K5 tests: render plan and text renderer (ebr.render.plan, ebr.render.text).

Requirement traceability, one ``vp`` marker per test (IDs from docs/M1-VALIDATION-PLAN.md and WM section 7):

  T-U13   Renderer contract: each eu block yields one EU whose span lies inside the block; "effective immediately" appears only
          from flagged blocks. Also Plan M3 test 1 (span integrity) and the normalisation / code-point offset rules of Gen 4.2.
  INV-R1  Every eu block yields exactly one EU, whose span lies inside the block.
  INV-R4  "effective immediately" occurs only in blocks flagged effective_immediately (none exist in the K5 subset).
  INV-R5  Restatement completeness: no text outside a fact's registered EU states its value next to its subject.
  T-I19   Failure behaviour: unsupported or invalid structures are rejected with a structured error, never defaulted.

The wording pool ``tests/fixtures/toy_pool.json`` is TEST wording, not benchmark content.
"""

import ast
import copy
import glob
import json
import os
import re

import pytest

from ebr.common import canonical, ids
from ebr.render import plan as P
from ebr.render import text as T
from ebr.world import generate as g
from ebr.world import schema as s

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SEED = 1001


def load(name):
    with open(os.path.join(REPO, "tests", "fixtures", name), encoding="utf-8") as handle:
        return json.load(handle)


def pool_obj():
    return load("toy_pool.json")


def build(seed=SEED, pool=None):
    world = g.generate_world(load("toy_config.json"), seed)
    parsed = P.parse_pool(pool if pool is not None else pool_obj())
    return world, parsed, P.build_clean_plan(world, parsed, world_seed=seed)


def render_all(world, pool, plan):
    facts = {f.fact_id: f for f in world.facts}
    return [T.render_document(d, pool, id_salt=world.id_salt, facts=facts) for d in plan.documents]


def names_of(world):
    return {e.entity_id: e.name for e in world.entities}


# --------------------------------------------------------------------------- renderer contract (T-U13, INV-R1)


@pytest.mark.vp("T-U13")
def test_T_U13_each_eu_block_yields_one_eu_inside_the_block_and_headers_yield_none():
    world, pool, plan = build()
    for rendered in render_all(world, pool, plan):
        spans = {key: (a, b) for key, a, b in rendered.block_spans}
        eu_blocks = [b for b in rendered.document.blocks if b.kind == "eu"]
        assert len(rendered.eus) == len(eu_blocks) >= 1
        assert [u.block_key for u in rendered.eus] == [b.block_key for b in eu_blocks]
        for unit in rendered.eus:
            start, end = spans[unit.block_key]
            assert start <= unit.char_start < unit.char_end <= end
        assert all(b.kind == "header" for b in rendered.document.blocks[:2])
        assert not any(u.block_key in (b.block_key for b in rendered.document.blocks[:2]) for u in rendered.eus)


@pytest.mark.vp("T-U13")
def test_T_U13_the_span_text_is_the_rendered_sentence_and_contains_the_subject_and_the_asserted_value():
    """Plan M3 test 1, span integrity."""
    world, pool, plan = build()
    names = names_of(world)
    for rendered in render_all(world, pool, plan):
        eu_blocks = [b for b in rendered.document.blocks if b.kind == "eu"]
        for block, unit in zip(eu_blocks, rendered.eus):
            covered = rendered.text[unit.char_start : unit.char_end]
            assert covered == pool.templates[block.template_id].format(**block.params)
            fact = next(f for f in world.facts if f.fact_id == unit.fact_id)
            value_text = names[fact.value.v] if fact.value.t == "entity" else str(fact.value.v)
            assert value_text in covered and names[fact.subject] in covered
            assert unit.asserted_value == s.TypedValue(fact.value.t, fact.value.v)


@pytest.mark.vp("T-U13")
def test_T_U13_page_layout_is_title_date_then_one_bullet_paragraph_per_statement():
    world, pool, plan = build()
    for rendered in render_all(world, pool, plan):
        lines = rendered.text.split("\n")
        assert lines[0] == f"# {rendered.document.title}"
        assert lines[1] == "" and lines[2] == f"Last updated: {rendered.document.visible_date}" and lines[3] == ""
        bullets = [ln for ln in lines[4:] if ln]
        assert all(ln.startswith("- ") for ln in bullets) and len(bullets) == len(rendered.eus)
        assert rendered.text.endswith("\n") and not rendered.text.endswith("\n\n")
        for unit in rendered.eus:
            assert rendered.text[unit.char_start - 2 : unit.char_start] == "- "  # the EU is the sentence, not the marker


@pytest.mark.vp("INV-R1")
def test_INV_R1_eu_ids_roles_and_metadata_follow_the_clean_fact_rules():
    world, pool, plan = build()
    facts = {f.fact_id: f for f in world.facts}
    seen = set()
    for rendered in render_all(world, pool, plan):
        for unit in rendered.eus:
            assert unit.eu_id == f"eu:{unit.fact_id}:docs:0" and unit.eu_id not in seen
            seen.add(unit.eu_id)
            assert (unit.statement_kind, unit.statement_ref, unit.source, unit.unit_kind) == ("fact", unit.fact_id, "docs", "text")
            assert (unit.role, unit.origin, unit.injected_by, unit.slot_eligible) == ("current", "clean", None, True)
            assert unit.doc_date == rendered.document.visible_date and unit.doc_id == rendered.doc_id
            assert facts[unit.fact_id].valid_to is None  # only current facts are stated
    assert len(seen) == sum(1 for p in plan.documents for b in p.blocks if b.kind == "eu")


@pytest.mark.vp("INV-R1")
def test_INV_R1_doc_ids_are_the_salted_k1_ids_of_the_doc_keys():
    world, pool, plan = build()
    for rendered in render_all(world, pool, plan):
        assert rendered.doc_id == ids.doc_id(world.id_salt, rendered.document.doc_key)
        assert ids.DOC_ID_RE.match(rendered.doc_id)


@pytest.mark.vp("INV-R1")
def test_INV_R1_validation_catches_a_span_outside_its_block_and_a_missing_or_extra_eu():
    world, pool, plan = build()
    rendered = render_all(world, pool, plan)[0]
    names = names_of(world)
    T.validate_rendered(rendered, world.facts, names)
    unit = rendered.eus[0]
    moved = s.EvidenceUnit.from_dict({**unit.to_dict(), "char_start": 0, "char_end": unit.char_end})
    for broken, code in (
        (T.RenderedDocument(rendered.document, rendered.doc_id, rendered.text, rendered.block_spans, (moved,) + rendered.eus[1:]), "INV-R1"),
        (T.RenderedDocument(rendered.document, rendered.doc_id, rendered.text, rendered.block_spans, rendered.eus[1:]), "INV-R1"),
        (T.RenderedDocument(rendered.document, rendered.doc_id, rendered.text, rendered.block_spans[::-1], rendered.eus), "INV-R1"),
    ):
        with pytest.raises(T.RenderError) as info:
            T.validate_rendered(broken, world.facts, names)
        assert info.value.code == code


@pytest.mark.vp("T-U13")
def test_T_U13_validation_catches_span_text_that_lost_its_value():
    world, pool, plan = build()
    rendered = render_all(world, pool, plan)[0]
    block = next(b for b in rendered.document.blocks if b.kind == "eu")
    doc = plan.documents[0]
    altered_blocks = tuple(
        P.Block(b.block_key, b.kind, b.unit_kind, b.statement_ref, b.template_id,
                {**b.params, "value": "NOT-IN-THE-TEXT"} if b is block else b.params, None, False)
        for b in doc.blocks
    )
    altered = P.Document(doc.doc_key, doc.source, doc.doc_class, doc.title, doc.visible_date, "day", None, None, doc.about, altered_blocks, "clean")
    forged = T.RenderedDocument(altered, rendered.doc_id, rendered.text, rendered.block_spans, rendered.eus)
    with pytest.raises(T.RenderError) as info:
        T.validate_rendered(forged, world.facts, names_of(world))
    assert info.value.code == "SPAN_INTEGRITY"


# --------------------------------------------------------------------------- determinism and ordering


@pytest.mark.vp("T-U13")
def test_T_U13_rendering_is_deterministic_across_repeated_runs_and_ordered():
    world, pool, plan = build()
    first = render_all(world, pool, plan)
    for _ in range(5):
        again = render_all(world, pool, plan)
        assert [(r.text, r.block_spans, r.eus) for r in again] == [(r.text, r.block_spans, r.eus) for r in first]
        assert build()[2] == plan
    # documents are ordered by class (service, team, policy pages) then entity ordinal
    classes = [d.doc_class for d in plan.documents]
    assert classes == sorted(classes, key=P.DOC_CLASS_ORDER.index)
    keys = [d.doc_key for d in plan.documents]
    assert len(set(keys)) == len(keys) and all(k.startswith("docs:") for k in keys)


@pytest.mark.vp("T-U13")
def test_T_U13_statement_order_and_frames_depend_on_the_seed_but_the_set_of_statements_does_not():
    _, _, plan_a = build(1001)
    _, _, plan_b = build(1001)
    assert plan_a == plan_b
    world = g.generate_world(load("toy_config.json"), 1001)
    pool = P.parse_pool(pool_obj())
    other = P.build_clean_plan(world, pool, world_seed=4242)
    refs = lambda p: sorted((d.doc_key, sorted(b.statement_ref for b in d.blocks[2:])) for d in p.documents)
    assert refs(plan_a) == refs(other)
    assert plan_a != other  # a different render seed reorders statements or changes frames


# --------------------------------------------------------------------------- normalisation and offsets


@pytest.mark.vp("T-U13")
def test_T_U13_offsets_are_code_points_for_composed_and_astral_text():
    world, pool, plan = build()
    doc = plan.documents[0]
    block = next(b for b in doc.blocks if b.kind == "eu")
    custom_pool = P.Pool(pool.titles, pool.frames, {**pool.templates, block.template_id: "{subject} é\U0001f600 {value}."})
    rendered = T.render_document(doc, custom_pool, id_salt=world.id_salt, facts={f.fact_id: f for f in world.facts})
    unit = next(u for u in rendered.eus if u.block_key == block.block_key)
    sentence = f"{block.params['subject']} é\U0001f600 {block.params['value']}."
    assert rendered.text[unit.char_start : unit.char_end] == sentence
    assert unit.char_end - unit.char_start == len(sentence)  # code points: the emoji counts as 1, not 2 or 4
    assert len(rendered.text.encode("utf-8")) > len(rendered.text)
    assert rendered.text == canonical.normalise_text(rendered.text)


@pytest.mark.vp("T-U13")
def test_T_U13_spans_of_later_blocks_shift_by_exactly_the_code_point_length_of_earlier_text():
    world, pool, plan = build()
    doc = plan.documents[0]
    first_eu = next(b for b in doc.blocks if b.kind == "eu")
    longer = P.Pool(pool.titles, pool.frames, {**pool.templates, first_eu.template_id: pool.templates[first_eu.template_id][:-1] + " today."})
    facts = {f.fact_id: f for f in world.facts}
    a = T.render_document(doc, pool, id_salt=world.id_salt, facts=facts)
    b = T.render_document(doc, longer, id_salt=world.id_salt, facts=facts)
    delta = len(" today.") - 1
    index = [bl.block_key for bl in doc.blocks].index(first_eu.block_key)
    for (ka, sa, ea), (kb, sb, eb) in zip(a.block_spans, b.block_spans):
        position = [bl.block_key for bl in doc.blocks].index(ka)
        assert (sb - sa, eb - ea) == ((0, 0) if position < index else (delta, delta) if position > index else (0, delta))


@pytest.mark.vp("T-U13")
def test_T_U13_text_whose_nfc_form_has_a_different_length_is_refused_not_mis_measured():
    """NFC length changes would silently shift every later offset; the renderer refuses un-normalised block text."""
    world, pool, plan = build()
    doc = plan.documents[0]
    block = next(b for b in doc.blocks if b.kind == "eu")
    for decomposed in ("Café", "가", "ǟ"):  # NFC is shorter in each case
        assert len(canonical.normalise_text(decomposed).rstrip("\n")) < len(decomposed)
        params = {**block.params, "subject": decomposed}
        blocks = tuple(P.Block(b.block_key, b.kind, b.unit_kind, b.statement_ref, b.template_id, params if b is block else b.params, None, False) for b in doc.blocks)
        altered = P.Document(doc.doc_key, "docs", doc.doc_class, doc.title, doc.visible_date, "day", None, None, doc.about, blocks, "clean")
        with pytest.raises(T.RenderError) as info:
            T.render_document(altered, pool, id_salt=world.id_salt, facts={f.fact_id: f for f in world.facts})
        assert info.value.code == "TEXT_NOT_NORMALISED" and info.value.where == block.block_key
    # the same text, already in NFC, renders and is measured in its NFC code points
    composed = canonical.normalise_text("Café").rstrip("\n")
    blocks = tuple(P.Block(b.block_key, b.kind, b.unit_kind, b.statement_ref, b.template_id, {**b.params, "subject": composed} if b is block else b.params, None, False) for b in doc.blocks)
    altered = P.Document(doc.doc_key, "docs", doc.doc_class, doc.title, doc.visible_date, "day", None, None, doc.about, blocks, "clean")
    rendered = T.render_document(altered, pool, id_salt=world.id_salt, facts={f.fact_id: f for f in world.facts})
    unit = next(u for u in rendered.eus if u.block_key == block.block_key)
    assert rendered.text[unit.char_start : unit.char_end] == pool.templates[block.template_id].format(**{**block.params, "subject": composed})


@pytest.mark.vp("T-U13")
def test_T_U13_multiline_block_text_is_refused():
    world, pool, plan = build()
    doc = plan.documents[0]
    block = next(b for b in doc.blocks if b.kind == "eu")
    blocks = tuple(P.Block(b.block_key, b.kind, b.unit_kind, b.statement_ref, b.template_id, {**b.params, "value": "two\nlines"} if b is block else b.params, None, False) for b in doc.blocks)
    altered = P.Document(doc.doc_key, "docs", doc.doc_class, doc.title, doc.visible_date, "day", None, None, doc.about, blocks, "clean")
    with pytest.raises(T.RenderError) as info:
        T.render_document(altered, pool, id_salt=world.id_salt, facts={f.fact_id: f for f in world.facts})
    assert info.value.code == "TEXT_NOT_NORMALISED"


# --------------------------------------------------------------------------- INV-R4 and INV-R5


@pytest.mark.vp("INV-R4")
def test_INV_R4_the_phrase_never_appears_and_no_block_can_be_flagged():
    world, pool, plan = build()
    for rendered in render_all(world, pool, plan):
        assert "effective immediately" not in rendered.text.lower()
        assert all(b.effective_immediately is False for b in rendered.document.blocks)


@pytest.mark.vp("INV-R4")
def test_INV_R4_wording_that_contains_the_phrase_is_rejected_and_a_flagged_block_is_unsupported():
    for phrase in ("Effective Immediately", "effective immediately"):
        bad = pool_obj()
        bad["frames"]["service.tier"][0] = "{subject} is " + phrase + " {value}."
        with pytest.raises(s.SchemaError) as info:
            P.parse_pool(bad)
        assert (info.value.record_type, info.value.field) == ("Pool", "frames.service.tier[0]") and "INV-R4" in info.value.message
    bad_title = pool_obj()
    bad_title["titles"]["svc_page"] = "{name} effective immediately"
    with pytest.raises(s.SchemaError):
        P.parse_pool(bad_title)
    with pytest.raises(s.SchemaError) as info:
        P.Block("docs:svc-page:x#b002", "eu", "text", "F0001", "t#0", {"subject": "a", "value": "b"}, None, True)
    assert info.value.field == "effective_immediately"


@pytest.mark.vp("INV-R4")
def test_INV_R4_validation_catches_the_phrase_if_it_reaches_a_page_through_a_value():
    world, pool, plan = build()
    doc = plan.documents[0]
    block = next(b for b in doc.blocks if b.kind == "eu")
    blocks = tuple(P.Block(b.block_key, b.kind, b.unit_kind, b.statement_ref, b.template_id,
                           {**b.params, "value": "effective immediately"} if b is block else b.params, None, False) for b in doc.blocks)
    altered = P.Document(doc.doc_key, "docs", doc.doc_class, doc.title, doc.visible_date, "day", None, None, doc.about, blocks, "clean")
    rendered = T.render_document(altered, pool, id_salt=world.id_salt, facts={f.fact_id: f for f in world.facts})
    with pytest.raises(T.RenderError) as info:
        T.validate_rendered(rendered, world.facts, names_of(world))
    assert info.value.code == "INV-R4" and info.value.where == doc.doc_key


@pytest.mark.vp("INV-R5")
def test_INV_R5_generated_pages_have_no_restatement_outside_registered_evidence_units():
    world, pool, plan = build()
    names = names_of(world)
    for seed in range(3000, 3012):
        w, p, pl = build(seed)
        for rendered in render_all(w, p, pl):
            T.validate_rendered(rendered, w.facts, names_of(w))
    for rendered in render_all(world, pool, plan):
        T.validate_rendered(rendered, world.facts, names)


@pytest.mark.vp("INV-R5")
def test_INV_R5_an_accidental_restatement_of_another_current_fact_is_detected():
    world, _, _ = build()
    tier = next(f for f in world.facts if f.attribute == "tier" and f.valid_to is None)
    tier_text = str(tier.value.v)
    leaky = pool_obj()
    leaky["frames"]["service.region"] = ["{subject} runs in the {value} region next to " + tier_text + "."]
    _, pool, plan = build(SEED, leaky)
    page = next(d for d in plan.documents if tier.subject in d.about)
    rendered = T.render_document(page, pool, id_salt=world.id_salt, facts={f.fact_id: f for f in world.facts})
    with pytest.raises(T.RenderError) as info:
        T.validate_rendered(rendered, world.facts, names_of(world))
    assert info.value.code == "INV-R5" and tier.fact_id in info.value.message


@pytest.mark.vp("INV-R5")
def test_INV_R5_matching_is_by_whole_token_so_30_is_not_found_inside_a_date():
    assert T._whole_token("30", "takes effect on 2026-09-30.") is False
    assert T._whole_token("30", "sets the value to 30 days.") is True
    assert T._whole_token("tier-1", "is classified as tier-1.") is True
    assert T._whole_token("tier-1", "is classified as tier-10.") is False
    assert T._whole_token("weekly", "uses a biweekly rotation") is False


# --------------------------------------------------------------------------- rejection (T-I19)


def make_block(**over):
    base = dict(block_key="docs:svc-page:x#b002", kind="eu", unit_kind="text", statement_ref="F0001", template_id="t#0",
                params={"subject": "a", "value": "b"}, date=None, effective_immediately=False)
    base.update(over)
    return P.Block(**base)


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("changes, field, fragment", [
    ({"kind": "filler"}, "kind", "filler"),
    ({"kind": "signal"}, "kind", "OD-8"),
    ({"kind": "banner"}, "kind", "unknown"),
    ({"unit_kind": "ownership_row"}, "unit_kind", "OD-12"),
    ({"unit_kind": "record_row"}, "unit_kind", "outside the K5 subset"),
    ({"unit_kind": "index_entry"}, "unit_kind", "D-6"),
    ({"unit_kind": "page"}, "unit_kind", "expected 'text'"),
    ({"statement_ref": "F0001x.s11"}, "statement_ref", "counterfact"),
    ({"statement_ref": "F0001sig.s11"}, "statement_ref", "signal"),
    ({"statement_ref": None}, "statement_ref", "fact_id"),
    ({"date": "2026-01-01"}, "date", "issues and meetings"),
    ({"effective_immediately": True}, "effective_immediately", "meeting"),
    ({"params": {"subject": "a"}}, "params", "exactly"),
    ({"params": {"subject": "a", "value": 5}}, "params", "strings"),
    ({"block_key": "svc#b002"}, "block_key", "<doc_key>#b<nnn>"),
    ({"template_id": ""}, "template_id", "non-empty"),
])
def test_T_I19_unsupported_or_invalid_blocks_are_rejected_with_the_reason(changes, field, fragment):
    with pytest.raises(s.SchemaError) as info:
        make_block(**changes)
    assert (info.value.record_type, info.value.field) == ("Block", field) and fragment in info.value.message


def header_blocks(key):
    return (
        P.Block(f"{key}#b000", "header", None, None, "header.title", {"title": "T"}, None, False),
        P.Block(f"{key}#b001", "header", None, None, "header.updated", {"date": "2026-01-01"}, None, False),
    )


def make_doc(**over):
    key = over.pop("doc_key", "docs:svc-page:x")
    base = dict(doc_key=key, source="docs", doc_class="svc_page", title="T", visible_date="2026-01-01", date_precision="day",
                version_label=None, is_latest_version=None, about=("svc:x",),
                blocks=header_blocks(key) + (P.Block(f"{key}#b002", "eu", "text", "F0001", "t#0", {"subject": "a", "value": "b"}, None, False),),
                origin="clean")
    base.update(over)
    return P.Document(**base)


@pytest.mark.vp("T-I19")
def test_T_I19_a_valid_minimal_document_builds_and_each_invalid_one_is_rejected():
    assert make_doc().doc_class == "svc_page"
    cases = [
        ({"source": "issues"}, "source", "K5 subset"), ({"source": "meetings"}, "source", "K5 subset"),
        ({"source": "api_specs"}, "source", "K5 subset"), ({"source": "db"}, "source", "K5 subset"), ({"source": "wiki"}, "source", "unknown"),
        ({"doc_class": "doc_policy"}, "doc_class", "outside"), ({"doc_class": "issue"}, "doc_class", "outside"),
        ({"doc_class": "meeting"}, "doc_class", "outside"), ({"doc_class": "api_spec"}, "doc_class", "outside"),
        ({"doc_class": "db_table"}, "doc_class", "outside"), ({"doc_class": "wiki"}, "doc_class", "unknown"),
        ({"doc_key": "docs:team-page:x"}, "doc_key", "does not match"),
        ({"visible_date": "2026-1-1"}, "visible_date", "ISO day"), ({"visible_date": "2026-01"}, "visible_date", "ISO day"),
        ({"date_precision": "month"}, "date_precision", "month precision"),
        ({"version_label": "v3"}, "version_label", "api_spec"), ({"is_latest_version": True}, "version_label", "api_spec"),
        ({"origin": "injected"}, "origin", "defect"),
        ({"about": ()}, "about", "non-empty"), ({"about": ["svc:x"]}, "about", "tuple"),
        ({"title": ""}, "title", "non-empty"), ({"title": "a\nb"}, "title", "single-line"),
    ]
    for changes, field, fragment in cases:
        with pytest.raises(s.SchemaError) as info:
            make_doc(**changes)
        assert (info.value.record_type, info.value.field) == ("Document", field) and fragment in info.value.message, (changes, str(info.value))
    with pytest.raises(s.SchemaError) as info:  # an upper-case key is already refused by its header block
        make_doc(doc_key="docs:svc-page:X")
    assert (info.value.record_type, info.value.field) == ("Block", "block_key")


@pytest.mark.vp("T-I19")
def test_T_I19_document_block_structure_is_enforced():
    key = "docs:svc-page:x"
    eu = lambda n, ref="F0001": P.Block(f"{key}#b{n:03d}", "eu", "text", ref, "t#0", {"subject": "a", "value": "b"}, None, False)
    cases = [
        (header_blocks(key), "needs at least one statement"),  # only headers
        (header_blocks(key)[:1] + (eu(1),), "title block, a date block"),
        ((header_blocks(key)[1], header_blocks(key)[0], eu(2)), "block_key"),  # wrong order/keys
        (header_blocks(key) + (P.Block(f"{key}#b005", "eu", "text", "F0001", "t#0", {"subject": "a", "value": "b"}, None, False),), "block_key"),
        (header_blocks(key) + (eu(2), eu(3)), "stated at most once"),
        ((eu(0), eu(1), eu(2)), "first two blocks are headers"),
    ]
    for blocks, fragment in cases:
        with pytest.raises(s.SchemaError) as info:
            make_doc(blocks=blocks)
        assert info.value.record_type == "Document"
    with pytest.raises(s.SchemaError) as info:
        make_doc(title="Other")
    assert info.value.field == "title"
    with pytest.raises(s.SchemaError) as info:
        make_doc(visible_date="2026-02-02")
    assert info.value.field == "visible_date"


@pytest.mark.vp("T-I19")
@pytest.mark.parametrize("edit, field", [
    (lambda p: p.pop("titles"), "titles"),
    (lambda p: p.update({"extra": 1}), "extra"),
    (lambda p: p["titles"].pop("policy_page"), "policy_page"),
    (lambda p: p["titles"].update({"issue": "{name}"}), "issue"),
    (lambda p: p["titles"].update({"svc_page": "no placeholder"}), "titles.svc_page"),
    (lambda p: p["titles"].update({"svc_page": "{name} {name}"}), "titles.svc_page"),
    (lambda p: p["frames"].pop("service.tier"), "service.tier"),
    (lambda p: p["frames"].update({"incident.severity": ["{subject} {value}."]}), "incident.severity"),
    (lambda p: p["frames"].update({"service.tier": []}), "frames.service.tier"),
    (lambda p: p["frames"].update({"service.tier": "not a list"}), "frames.service.tier"),
    (lambda p: p["frames"].update({"service.tier": ["{subject} only."]}), "frames.service.tier[0]"),
    (lambda p: p["frames"].update({"service.tier": ["{subject} {value} {value}."]}), "frames.service.tier[0]"),
    (lambda p: p["frames"].update({"service.tier": ["{subject} {value} {other}."]}), "frames.service.tier[0]"),
    (lambda p: p["frames"].update({"service.tier": ["{subject} is {value}"]}), "frames.service.tier[0]"),
    (lambda p: p["frames"].update({"service.tier": ["{subject}\nis {value}."]}), "frames.service.tier[0]"),
    (lambda p: p["frames"].update({"service.tier": [" {subject} is {value}."]}), "frames.service.tier[0]"),
    (lambda p: p["frames"].update({"service.tier": ["{subject} is {value}.\t"]}), "frames.service.tier[0]"),
    (lambda p: p["frames"].update({"service.tier": ["Café {subject} {value}."]}), "frames.service.tier[0]"),
    (lambda p: p["frames"].update({"service.tier": [5]}), "frames.service.tier[0]"),
])
def test_T_I19_invalid_wording_pools_are_rejected(edit, field):
    pool = pool_obj()
    edit(pool)
    with pytest.raises(s.SchemaError) as info:
        P.parse_pool(pool)
    assert info.value.field.endswith(field) or field in info.value.field, str(info.value)


@pytest.mark.vp("T-I19")
def test_T_I19_a_missing_template_or_unknown_fact_fails_at_render_time_with_the_block():
    world, pool, plan = build()
    doc = plan.documents[0]
    with pytest.raises(T.RenderError) as info:
        T.render_document(doc, P.Pool(pool.titles, pool.frames, {}), id_salt=world.id_salt, facts={f.fact_id: f for f in world.facts})
    assert info.value.code == "TEMPLATE_UNKNOWN" and info.value.where.startswith(doc.doc_key)
    with pytest.raises(T.RenderError) as info:
        T.render_document(doc, pool, id_salt=world.id_salt, facts={})
    assert info.value.code == "FACT_UNKNOWN"


@pytest.mark.vp("T-I19")
def test_T_I19_every_world_fact_is_either_rendered_or_listed_with_a_reason():
    world, pool, plan = build()
    rendered_ids = {b.statement_ref for d in plan.documents for b in d.blocks[2:]}
    listed = {n.fact_id for n in plan.not_rendered}
    assert rendered_ids | listed == {f.fact_id for f in world.facts} and not (rendered_ids & listed)
    reasons = {n.reason.split(" (")[0].split(":")[0] for n in plan.not_rendered}
    assert any(r.startswith("superseded") for r in reasons) and any("canonical source" in r for r in reasons)
    by_id = {f.fact_id: f for f in world.facts}
    for note in plan.not_rendered:
        fact = by_id[note.fact_id]
        assert note.reason and (fact.valid_to is not None or fact.canonical_source != "docs" or "no unambiguous host page" in note.reason)
    # nothing about ownership rows, signals or incident-like data is ever stated
    assert all(by_id[i].canonical_source == "docs" and by_id[i].valid_to is None for i in rendered_ids)


@pytest.mark.vp("T-I19")
def test_T_I19_only_the_hosted_attributes_are_stated_and_the_host_table_is_the_documented_one():
    assert P.HOST_TABLE == {
        ("service", "tier"): "svc_page", ("service", "region"): "svc_page", ("team", "oncall_rotation"): "team_page",
        ("policy", "subject_service"): "policy_page", ("policy", "value_days"): "policy_page", ("policy", "effective_date"): "policy_page",
    }
    world, pool, plan = build()
    stated = {(next(e.etype for e in world.entities if e.entity_id == next(f.subject for f in world.facts if f.fact_id == b.statement_ref)),
               next(f.attribute for f in world.facts if f.fact_id == b.statement_ref)) for d in plan.documents for b in d.blocks[2:]}
    assert stated <= set(P.HOST_TABLE)


# --------------------------------------------------------------------------- traceability


def test_T_U13_k5_traceability_every_test_maps_to_exactly_one_known_requirement():
    plan_text = open(os.path.join(REPO, "docs", "M1-VALIDATION-PLAN.md"), encoding="utf-8").read()
    wm_text = open(os.path.join(REPO, "docs", "M1-WORLD-MODEL-DESIGN.md"), encoding="utf-8").read()
    known = {"T-U12", "T-U13", "T-I1", "T-I5", "T-I19", "INV-R1", "INV-R2", "INV-R4", "INV-R5", "INV-R6", "INV-R7"}
    for requirement in sorted(known):
        source = wm_text if requirement.startswith("INV-") else plan_text
        assert re.search(rf"^\| {re.escape(requirement)} \|", source, flags=re.M), requirement
    covered, count = set(), 0
    for path in sorted(glob.glob(os.path.join(HERE, "test_k5_*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_") and "k5_traceability" not in node.name:
                ids_ = {d.args[0].value for d in node.decorator_list
                        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "vp"}
                assert len(ids_) == 1 and ids_ <= known, (path, node.name, ids_)
                assert node.name.startswith("test_" + next(iter(ids_)).replace("-", "_") + "_"), node.name
                covered |= ids_
                count += 1
    assert covered == known and count > 0, sorted(known - covered)


@pytest.mark.vp("INV-R1")
def test_INV_R1_each_validation_failure_is_reported_by_its_own_check():
    """Mutation follow-up: the span-order check, the unit-count check and the K2 check must each fire on their own."""
    world, pool, plan = build()
    rendered = render_all(world, pool, plan)[0]
    names = names_of(world)

    def broken(**over):
        fields = dict(document=rendered.document, doc_id=rendered.doc_id, text=rendered.text,
                      block_spans=rendered.block_spans, eus=rendered.eus)
        fields.update(over)
        return T.RenderedDocument(**fields)

    with pytest.raises(T.RenderError) as info:
        T.validate_rendered(broken(block_spans=rendered.block_spans[::-1]), world.facts, names)
    assert info.value.code == "INV-R1" and "follow the block order" in info.value.message
    with pytest.raises(T.RenderError) as info:
        T.validate_rendered(broken(eus=rendered.eus[:-1]), world.facts, names)
    assert info.value.code == "INV-R1" and "eu blocks gave" in info.value.message
    unit = rendered.eus[0]
    wrong = s.EvidenceUnit.from_dict({**unit.to_dict(), "asserted_value": {"t": "int", "v": 12345}})
    with pytest.raises(T.RenderError) as info:
        T.validate_rendered(broken(eus=(wrong,) + rendered.eus[1:]), world.facts, names)
    assert info.value.code == "K2 evidence unit"
