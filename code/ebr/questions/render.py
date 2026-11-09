"""Natural-language question rendering (Spec 4.3 step 3, K7 follow-up): ``Question`` -> question text.

Deterministic and template-based, no model. Per Spec 4.3 step 3 there are 3 to 5 hand-written surface templates per question
type and the choice is seeded: ``rng.stream(question_seed, "questions/template/<candidate_key>")`` gives the template (first
draw) and the attribute phrase variant (second draw). A template takes the placeholders ``{subject}`` (the entity's display
name) and ``{attribute_phrase}``. Each attribute has 1 to 3 phrase VARIANTS (paraphrases). Rendering only ADDS text: question
IDs, paths, anchors and gold are untouched (they never depend on it).

Two wording sets exist as fixtures: the standard set and a HELD-OUT set written with different surface forms, used to measure
how far the retrieval systems' question analysis generalises beyond the wording it was designed against. Both are TEST wording;
production wording needs owner approval.

Phrase variants of different attributes are distinct and none is contained in a variant of another attribute, so a rendered
phrase names one attribute for a human reader. The retrieval systems do NOT rely on this list (they use their own lexicon).

Supported types are those K7 generates: T1, T4 (a temporal template says "current", "currently" or "right now") and T7.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ebr.common import canonical, rng
from ebr.world import catalogue as cat
from ebr.world.generate import World

__all__ = ["QuestionTemplates", "RenderedQuestion", "RenderError", "parse_templates", "render_questions"]

_PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")
SUPPORTED = ("T1", "T4", "T7")


class RenderError(ValueError):
    def __init__(self, code: str, where: str, message: str) -> None:
        super().__init__(f"{code} at {where}: {message}")
        self.code = code
        self.where = where
        self.message = message


@dataclass(frozen=True)
class QuestionTemplates:
    phrases: Mapping  # attribute -> tuple of phrase variants (lowercase)
    templates: Mapping  # qtype -> tuple of template strings


@dataclass(frozen=True)
class RenderedQuestion:
    base_qid: str
    text: str
    text_sha256: str
    template_id: str  # "<qtype>#<template index>.<phrase variant index>"

    def to_dict(self) -> dict:
        return {"base_qid": self.base_qid, "text": self.text, "text_sha256": self.text_sha256, "template_id": self.template_id}


def _line(where: str, value: Any) -> str:
    if (not isinstance(value, str) or value == "" or value != value.strip() or "\n" in value or "\t" in value
            or value != unicodedata.normalize("NFC", value)):
        raise RenderError("WORDING", where, f"expected a non-empty single-line NFC string, got {value!r}")
    return value


def parse_templates(data: Any) -> QuestionTemplates:
    """Validate the wording: every catalogue attribute has 1 to 3 distinct, non-nested phrase variants; 3 to 5 templates per supported type."""
    if not isinstance(data, Mapping) or sorted(data) != ["attribute_phrases", "templates"]:
        raise RenderError("WORDING", "templates", "expected exactly the keys attribute_phrases and templates")
    phrases_in, templates_in = data["attribute_phrases"], data["templates"]
    attributes = sorted({spec.attribute for spec in cat.CATALOGUE})
    if not isinstance(phrases_in, Mapping) or sorted(phrases_in) != attributes:
        raise RenderError("WORDING", "attribute_phrases", f"expected phrases for exactly these attributes: {attributes}")
    phrases = {}
    for a in attributes:
        listed = phrases_in[a]
        if not isinstance(listed, list) or not 1 <= len(listed) <= 3:
            raise RenderError("WORDING", f"attribute_phrases.{a}", "expected 1 to 3 phrase variants")
        variants = tuple(_line(f"attribute_phrases.{a}[{i}]", v).lower() for i, v in enumerate(listed))
        if len(set(variants)) != len(variants):
            raise RenderError("WORDING", f"attribute_phrases.{a}", "phrase variants must be distinct")
        phrases[a] = variants
    for a in attributes:
        for b in attributes:
            if a != b and any(x in y for x in phrases[a] for y in phrases[b]):
                raise RenderError("WORDING", f"attribute_phrases.{a}", f"a variant is equal to or inside a variant of {b}")
    if not isinstance(templates_in, Mapping) or sorted(templates_in) != sorted(SUPPORTED):
        raise RenderError("WORDING", "templates", f"expected templates for exactly {list(SUPPORTED)}")
    templates = {}
    for qtype in SUPPORTED:
        listed = templates_in[qtype]
        if not isinstance(listed, list) or not 3 <= len(listed) <= 5 or len(set(listed)) != len(listed):
            raise RenderError("WORDING", f"templates.{qtype}", "expected 3 to 5 distinct templates (Spec 4.3 step 3)")
        for i, text in enumerate(listed):
            _line(f"templates.{qtype}[{i}]", text)
            if sorted(_PLACEHOLDER_RE.findall(text)) != ["attribute_phrase", "subject"] or not text.endswith("?"):
                raise RenderError("WORDING", f"templates.{qtype}[{i}]", "a template is one question with {subject} and {attribute_phrase} once each")
        templates[qtype] = tuple(listed)
    return QuestionTemplates(phrases, templates)


def render_questions(questions: Sequence, world: World, wording: QuestionTemplates, *, question_seed: int) -> tuple:
    """The rendered questions, sorted by base_qid. Raises ``RenderError`` for an unsupported type or a duplicate text."""
    names = {e.entity_id: e.name for e in world.entities}
    attribute_of = {f.fact_id: (f.subject, f.attribute) for f in world.facts}
    out = []
    for q in questions:
        if q.qtype not in SUPPORTED:
            raise RenderError("QTYPE_UNSUPPORTED", q.base_qid, f"{q.qtype} has no templates")
        entity, attribute = (q.t7_entity_id, q.t7_missing_attribute) if q.qtype == "T7" else attribute_of[q.path[0]]
        options, variants = wording.templates[q.qtype], wording.phrases[attribute]
        stream = rng.stream(question_seed, f"questions/template/{q.candidate_key}")
        index = stream.randbelow(len(options))
        variant = stream.randbelow(len(variants))
        text = options[index].format(subject=names[entity], attribute_phrase=variants[variant])
        out.append(RenderedQuestion(q.base_qid, text, canonical.sha256_text(text), f"{q.qtype}#{index}.{variant}"))
    if len({r.text for r in out}) != len(out):
        raise RenderError("TEXT_DUPLICATE", "questions", "two questions render to the same text")
    return tuple(sorted(out, key=lambda r: r.base_qid))
