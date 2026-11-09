"""K10 tests, question rendering (ebr.questions.render) and the analyser's behaviour on paraphrased questions.

  T-U6       the template stream key is in the Gen 3.3 catalogue.
  T-I1       rendering is deterministic and independent of input order.
  K10-SCOPE  wording validation, content of the text, paraphrase variants, the held-out wording, the measured analysis accuracy,
             and that rendering leaves IDs and gold alone. (The Validation Plan has no row for question text; see test_k10_systems.py.)

The wording is test wording; production wording needs owner approval. The held-out wording set was written with different surface
forms AFTER the analyser lexicon; the analysis accuracy on it is measured, not assumed.
"""

import copy
import dataclasses

import pytest

import k10_support as K
from ebr.common import canonical, rng
from ebr.gold import compute as G
from ebr.questions import generate as Q
from ebr.questions import render as RN
from ebr.render import plan as PL
from ebr.systems import policies as POL
from ebr.systems.index import Index


def questions(seed=7, counts=None):
    return Q.generate_questions(K.world(), question_seed=seed, counts=counts or {"T1": 40, "T4": 20, "T7": 20})


def wording_data(name="toy_question_templates.json"):
    return copy.deepcopy(K.load(name))


def heldout():
    return RN.parse_templates(K.load("heldout_question_templates.json"))


# --------------------------------------------------------------------------- wording validation


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_both_wording_sets_parse_with_variants_for_every_catalogue_attribute():
    for wording in (K.wording(), heldout()):
        assert len(wording.phrases) == 17 and all(len(v) == 2 for v in wording.phrases.values())
        assert {k: len(v) for k, v in wording.templates.items()} == {"T1": 5, "T4": 5, "T7": 5}
        flat = [p for variants in wording.phrases.values() for p in variants]
        assert len(set(flat)) == len(flat) == 34
    standard, other = K.wording(), heldout()
    assert not {t for v in standard.templates.values() for t in v} & {t for v in other.templates.values() for t in v}
    assert not {p for v in standard.phrases.values() for p in v} & {p for v in other.phrases.values() for p in v}


@pytest.mark.vp("K10-SCOPE")
@pytest.mark.parametrize("edit", [
    lambda d: d.pop("templates"),
    lambda d: d.update(extra=1),
    lambda d: d["attribute_phrases"].pop("region"),
    lambda d: d["attribute_phrases"].update(unknown=["x"]),
    lambda d: d["attribute_phrases"].update(region=[]),
    lambda d: d["attribute_phrases"].update(region=["a", "b", "c", "d"]),
    lambda d: d["attribute_phrases"].update(region="deployment region"),
    lambda d: d["attribute_phrases"].update(region=["same", "same"]),
    lambda d: d["attribute_phrases"].update(region=list(d["attribute_phrases"]["tier"][:1])),
    lambda d: d["attribute_phrases"].update(region=["the " + d["attribute_phrases"]["tier"][0] + " area"]),
    lambda d: d["attribute_phrases"].update(region=[" padded "]),
    lambda d: d["attribute_phrases"].update(region=["two\nlines"]),
    lambda d: d["attribute_phrases"].update(region=[""]),
    lambda d: d["templates"].pop("T4"),
    lambda d: d["templates"].update(T5=["What is {subject} {attribute_phrase}?"] * 3),
    lambda d: d["templates"].update(T1=d["templates"]["T1"][:2]),
    lambda d: d["templates"].update(T1=d["templates"]["T1"] + ["What is the {attribute_phrase} of {subject}, again?"]),
    lambda d: d["templates"].update(T1=[d["templates"]["T1"][0]] * 3),
    lambda d: d["templates"]["T1"].__setitem__(0, "What is the {attribute_phrase}?"),
    lambda d: d["templates"]["T1"].__setitem__(0, "What is {subject} {subject} {attribute_phrase}?"),
    lambda d: d["templates"]["T1"].__setitem__(0, "What is the {attribute_phrase} of {subject}."),
    lambda d: d["templates"]["T1"].__setitem__(0, "What is the {attribute_phrase} of {subject} {value}?"),
    lambda d: d["templates"]["T1"].__setitem__(0, 5),
])
def test_K10_SCOPE_invalid_wording_is_rejected(edit):
    data = wording_data()
    edit(data)
    with pytest.raises(RN.RenderError):
        RN.parse_templates(data)
    with pytest.raises(RN.RenderError):
        RN.parse_templates("not a mapping")


# --------------------------------------------------------------------------- rendering


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_every_text_names_its_subject_and_a_phrase_variant_of_its_attribute_and_t4_asks_for_the_current_value():
    qs, world = questions(), K.world()
    wording = K.wording()
    rendered = {r.base_qid: r for r in RN.render_questions(qs, world, wording, question_seed=7)}
    names = {e.entity_id: e.name for e in world.entities}
    facts = {f.fact_id: f for f in world.facts}
    assert sorted(rendered) == [q.base_qid for q in qs] and len({r.text for r in rendered.values()}) == len(qs) == 80
    variants_used = set()
    for q in qs:
        r = rendered[q.base_qid]
        entity, attribute = (q.t7_entity_id, q.t7_missing_attribute) if q.qtype == "T7" else (facts[q.path[0]].subject, facts[q.path[0]].attribute)
        template_index, variant_index = (int(x) for x in r.template_id.split("#")[1].split("."))
        assert names[entity] in r.text and wording.phrases[attribute][variant_index] in r.text and r.text.endswith("?") and "\n" not in r.text
        assert r.text == wording.templates[q.qtype][template_index].format(subject=names[entity], attribute_phrase=wording.phrases[attribute][variant_index])
        assert r.text_sha256 == canonical.sha256_text(r.text) and r.template_id.startswith(q.qtype + "#")
        assert any(w in r.text.lower() for w in ("current", "right now", "as of today")) == (q.qtype == "T4")
        variants_used.add(variant_index)
    assert variants_used == {0, 1}  # the paraphrase variants of the attribute phrases are really used


@pytest.mark.vp("T-I1")
def test_T_I1_rendering_is_deterministic_independent_of_order_and_seeded():
    qs, world, wording = questions(), K.world(), K.wording()
    first = RN.render_questions(qs, world, wording, question_seed=7)
    assert first == RN.render_questions(list(reversed(qs)), world, wording, question_seed=7)
    assert [r.base_qid for r in first] == sorted(r.base_qid for r in first)
    other = RN.render_questions(qs, world, wording, question_seed=8)
    assert [r.template_id for r in other] != [r.template_id for r in first]
    for qtype in ("T1", "T4", "T7"):
        used = {int(r.template_id.split("#")[1].split(".")[0]) for r, q in zip(first, qs) if q.qtype == qtype}
        assert used == set(range(len(wording.templates[qtype])))  # every template is used
    assert RN.render_questions(qs, world, heldout(), question_seed=7) != first


@pytest.mark.vp("T-U6")
def test_T_U6_the_template_stream_key_is_in_the_catalogue_and_names_the_candidate():
    qs, world, wording = questions(), K.world(), K.wording()
    rng.reset_used_keys()
    RN.render_questions(qs, world, wording, question_seed=7)
    keys = rng.used_keys()
    assert rng.uncatalogued(keys) == [] and len(keys) == 80 and all(k.startswith("questions/template/") for k in keys)
    assert {k.split("/", 2)[2] for k in keys} == {q.candidate_key for q in qs}


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_rendering_leaves_question_ids_paths_and_gold_unchanged():
    qs, world = questions(), K.world()
    before_bytes = Q.questions_jsonl_bytes(qs)
    snapshot_eus = K.population().clean.eus
    gold_before = G.gold_jsonl_bytes(G.compute_all(Q.to_gold_queries(qs), world, snapshot_eus))
    for wording in (K.wording(), heldout()):
        RN.render_questions(qs, world, wording, question_seed=7)
    assert Q.questions_jsonl_bytes(qs) == before_bytes
    assert G.gold_jsonl_bytes(G.compute_all(Q.to_gold_queries(qs), world, snapshot_eus)) == gold_before
    assert [q.base_qid for q in qs] == [f"q{i:03d}" for i in range(1, 81)]
    assert [q.candidate_key for q in qs[:3]] == [q.candidate_key for q in questions()[:3]]  # selection is the K7 selection


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_unsupported_types_and_duplicate_texts_are_refused():
    qs, world, wording = questions(), K.world(), K.wording()
    with pytest.raises(RN.RenderError) as info:
        RN.render_questions([dataclasses.replace(qs[0], qtype="T2")], world, wording, question_seed=1)
    assert info.value.code == "QTYPE_UNSUPPORTED"
    with pytest.raises(RN.RenderError) as info:
        RN.render_questions([qs[0], dataclasses.replace(qs[0], base_qid="q999")], world, wording, question_seed=1)
    assert info.value.code == "TEXT_DUPLICATE"


# --------------------------------------------------------------------------- the analyser on standard and paraphrased wording


def analyser_accuracy(wording):
    """(attribute accuracy, subject accuracy among known subjects, number of questions) of the analyser on one wording set, world 1001."""
    pop = K.population()
    world = pop.world
    qs = pop.questions
    names = {e.entity_id: e.name for e in world.entities}
    facts = {f.fact_id: f for f in world.facts}
    rendered = RN.render_questions(qs, world, wording, question_seed=7)
    index = Index(pop.clean.chunks)
    reader = POL.Reader({k: list(v) for k, v in pop.pool.frames.items()})
    known = set(POL.corpus_subjects(index, reader))
    analyzer = POL.QueryAnalyzer(K.lexicon(), known)
    attribute_ok = subject_ok = subject_total = 0
    for q, r in zip(qs, rendered):
        entity, attribute = (q.t7_entity_id, q.t7_missing_attribute) if q.qtype == "T7" else (facts[q.path[0]].subject, facts[q.path[0]].attribute)
        analysis = analyzer.analyse(r.text)
        attribute_ok += analysis.attribute == attribute
        if names[entity] in known:
            subject_total += 1
            subject_ok += analysis.subject == names[entity]
        else:
            assert analysis.subject is None  # an entity the corpus never states anything about cannot be recognised
    return attribute_ok, subject_ok, subject_total, len(qs)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_analyser_recognises_the_standard_wording_completely():
    attribute_ok, subject_ok, subject_total, n = analyser_accuracy(K.wording())
    assert (attribute_ok, subject_ok, subject_total, n) == (80, subject_total, subject_total, 80) and subject_total > 40


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_analyser_does_not_depend_exclusively_on_the_renderer_wording_but_degrades_on_unseen_paraphrases():
    attribute_ok, subject_ok, subject_total, n = analyser_accuracy(heldout())
    assert subject_ok == subject_total  # names are found in any wording
    assert 0.3 < attribute_ok / n < 0.9  # unseen paraphrases: partly recognised through shared cue words, partly not
    standard = {phrase for variants in K.wording().phrases.values() for phrase in variants}
    cues = {cue for cues in K.lexicon().values() for cue in cues}
    assert not {p for variants in heldout().phrases.values() for p in variants} & cues  # no held-out phrase is verbatim a lexicon cue
    assert len(standard - cues) >= 4  # even the standard wording contains phrases the lexicon does not list verbatim (they work through cue words)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_paraphrased_wording_changes_policy_behaviour_only_through_what_the_analyser_recognises():
    pop = K.population()
    world = pop.world
    reader = POL.Reader({k: list(v) for k, v in pop.pool.frames.items()})
    index = Index(pop.clean.chunks)
    analyzer = POL.QueryAnalyzer(K.lexicon(), POL.corpus_subjects(index, reader))
    fair = POL.SufficiencySingleShot(index, reader, analyzer, 7)
    tier_fact = next(f for f in world.facts if f.attribute == "tier" and f.valid_to is None)
    name = next(e.name for e in world.entities if e.entity_id == tier_fact.subject)
    value = tier_fact.value.v
    for text in (f"What is the service tier of {name}?", f"Which criticality tier does {name} have?", f"{name}: what is its tier right now?"):
        out = fair.run(text)
        assert out.response_type == "answer" and out.final_values == (value,)
    out = fair.run(f"{name}: what is its tier these days?")  # "days" is also a cue word of the policy-duration attribute: a tie, so no analysis
    assert out.response_type == "abstain" and "attribute is not recognised" in out.decisions[0]["reason"]
    out = fair.run(f"What importance class does {name} have?")  # a paraphrase with no cue word
    assert out.response_type == "abstain" and "attribute is not recognised" in out.decisions[0]["reason"]


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_phrase_variants_are_stored_in_lowercase_whatever_case_the_wording_file_uses():
    data = wording_data()
    data["attribute_phrases"]["region"] = ["Deployment Region", "REGION"]
    wording = RN.parse_templates(data)
    assert wording.phrases["region"] == ("deployment region", "region")
    qs = [q for q in questions() if q.qtype == "T1"][:1]
    text = RN.render_questions(qs, K.world(), wording, question_seed=7)[0].text
    assert "Deployment" not in text and "REGION" not in text
