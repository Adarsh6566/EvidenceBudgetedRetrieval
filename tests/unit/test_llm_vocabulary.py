"""LLM layer refinement: the attribute vocabulary shown to the model is independent of the deterministic cue lexicon.

Scope id ``LLM-OFFLINE`` (see test_llm_core.py).
"""

import ast
import glob
import json
import os
import re

import pytest

import k10_support as K
from ebr.llm import limitations as LIM
from ebr.llm import prompts as PR
from ebr.llm import roles as RO
from ebr.llm import vocabulary as VOC
from ebr.systems.index import normalise

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
LLM_DIR = os.path.join(REPO, "code", "ebr", "llm")
FIXTURES = os.path.join(REPO, "tests", "fixtures")


def words(text):
    return normalise(text)


def contains_phrase(text, phrase):
    return f" {words(phrase)} " in f" {words(text)} "


def renderer_phrases():
    out = set()
    for name in ("toy_question_templates", "heldout_question_templates"):
        with open(os.path.join(FIXTURES, name + ".json"), encoding="utf-8") as handle:
            for variants in json.load(handle)["attribute_phrases"].values():
                out.update(variants)
    return out


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_vocabulary_ids_are_exactly_the_lexicon_ids_and_unchanged():
    lexicon = K.lexicon()
    assert sorted(VOC.ATTRIBUTE_DESCRIPTIONS) == sorted(VOC.ATTRIBUTE_PHRASES) == sorted(lexicon)
    assert [a.attribute_id for a in VOC.default_attributes()] == sorted(lexicon) and len(lexicon) == 17
    for spec in VOC.default_attributes():
        assert isinstance(spec, PR.AttributeSpec)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_no_description_or_phrase_contains_a_deterministic_cue_or_a_renderer_phrase():
    cues = {c for values in K.lexicon().values() for c in values}
    cue_words = {w for c in cues for w in words(c).split()} - {"of", "to", "by", "per", "a", "the"}
    banned_phrases = cues | renderer_phrases()
    for attribute, text in list(VOC.ATTRIBUTE_DESCRIPTIONS.items()) + list(VOC.ATTRIBUTE_PHRASES.items()):
        for phrase in banned_phrases:
            assert not contains_phrase(text, phrase), (attribute, text, phrase)
    # stricter than phrases: the distinctive single words of the cue lexicon do not appear in descriptions either
    generic = {"number", "data", "service", "policy", "request", "requests", "team", "period", "limit", "second", "items", "page", "time", "date", "size"}
    distinctive = {w for w in cue_words if len(w) > 3} - generic
    for attribute, text in VOC.ATTRIBUTE_DESCRIPTIONS.items():
        assert not set(words(text).split()) & distinctive, (attribute, sorted(set(words(text).split()) & distinctive))


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_descriptions_are_concise_single_lines_without_examples_and_phrases_are_short():
    for attribute, text in VOC.ATTRIBUTE_DESCRIPTIONS.items():
        assert text == text.strip() and "\n" not in text and 3 <= len(text.split()) <= 18, (attribute, text)
        assert not re.search(r"\d|e\.g\.|for example|such as|\(|:", text), (attribute, text)
    for attribute, text in VOC.ATTRIBUTE_PHRASES.items():
        assert 1 <= len(text.split()) <= 4, (attribute, text)
    assert len(set(VOC.ATTRIBUTE_DESCRIPTIONS.values())) == len(set(VOC.ATTRIBUTE_PHRASES.values())) == 17


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_llm_package_never_imports_or_names_the_cue_lexicon():
    forbidden_identifier = re.compile(r"lexicon|cue", re.I)
    for path in sorted(glob.glob(os.path.join(LLM_DIR, "*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""] + [a.name for a in node.names]
            elif isinstance(node, ast.Name):
                names = [node.id]
            elif isinstance(node, ast.Attribute):
                names = [node.attr]
            elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                names = [node.name]
            elif isinstance(node, ast.arg):
                names = [node.arg]
            for name in names:
                assert not forbidden_identifier.search(name), (os.path.basename(path), name)
    assert not hasattr(RO, "attributes_from_lexicon")


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_vocabulary_module_depends_only_on_the_prompt_types():
    tree = ast.parse(open(os.path.join(LLM_DIR, "vocabulary.py"), encoding="utf-8").read())
    modules = [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)] + [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    assert sorted(modules) == ["__future__", "ebr.llm.prompts", "typing"]


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_an_llm_prompt_shows_the_independent_descriptions_and_none_of_the_lexicon():
    listing = PR.format_attributes(VOC.default_attributes())
    request = PR.ANALYSE_V1.render({"question": "What is the capacity of Alpha?", "attributes": listing})
    for attribute, description in VOC.ATTRIBUTE_DESCRIPTIONS.items():
        assert f"- {attribute}: {description}" in request.user
    lexicon_lines = {f"- {a}: {'; '.join(cues)}" for a, cues in K.lexicon().items()}
    assert not [line for line in lexicon_lines if line in request.user]
    assert "; " not in listing  # the old derived format joined cues with semicolons
    for cue in {c for values in K.lexicon().values() for c in values if " " in c}:
        assert cue.lower() not in request.user.lower().replace("what is the capacity of alpha?", ""), cue


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_limitation_constants_and_the_markdown_file_agree():
    text = open(os.path.join(LLM_DIR, "LIMITATIONS.md"), encoding="utf-8").read()
    for statement in LIM.EXPERIMENT_LIMITATIONS:
        assert statement in text, statement[:60]
    first = LIM.ANALYSER_ARCHITECTURE_LIMITATION
    assert "corpus-aware" in first and "query-only" in first and "not directly comparable" in first
    assert "same analyser, reader, prompts, model configuration and response cache" in LIM.SHARED_COMPONENTS_REQUIREMENT
    assert "never counted as evidence-based abstentions" in LIM.FAILURE_REPORTING_REQUIREMENT
    assert "query-only" in RO.__doc__.lower() and "limitations.py" in RO.__doc__
