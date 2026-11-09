"""Render plan, stage S2 (K5 stable subset): ``Document`` / ``Block`` records and the clean-plan builder.

Subset implemented (M1-WORLD-MODEL-DESIGN section 3.3, Spec section 3 ``docs`` row):

* ``Document``: source ``docs`` and ``doc_class`` svc_page, team_page or policy_page, ``origin`` clean.
* ``Block``: ``kind`` header or eu, ``unit_kind`` text, one fact statement per eu block.

Rejected, not defaulted, each with a message naming the reason: the other sources and document classes; ``filler``
(its content is seeded noise that no document specifies) and ``signal`` blocks (OD-8 unresolved); ``unit_kind``
``ownership_row`` (OD-12 unresolved and the ``ownership`` table columns are not specified), ``record_row`` and
``index_entry``; counterfact and signal statements; ``effective_immediately`` (meetings only); month-precision dates;
injected origin.

Provisional conventions (the documents are silent; none is an owner decision):

* Hosting. Each *current* fact whose catalogue ``canonical_source`` is ``docs`` and whose ``(etype, attribute)`` is in
  ``HOST_TABLE`` is stated once, on the page of its subject. Every other fact is listed in ``not_rendered`` with the reason;
  nothing is dropped silently. Superseded facts are not rendered in the clean snapshot (OD-4 default: no anchor history
  in the clean corpus; anchors are unknown until questions exist). No restatements: one EU per fact.
* ``doc_key`` is ``docs:<svc-page|team-page|policy-page>:<entity slug>`` (WM section 2 gives ``docs:svc-page:pricing-svc``).
* A page's ``visible_date`` is the latest ``valid_from`` among the facts it states, at day precision.
* A page is: a title block, a ``Last updated: <date>`` block, then one block per statement, each its own paragraph.
* Statement order and the frame used for each statement are drawn from stream ``render/doc/<doc_key>``: first a
  Fisher-Yates shuffle of the statements, then one frame choice per statement in the new order.
* Frames and titles come from a pool object supplied by the caller; this module authors no wording.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Mapping, Optional

from ebr.common import rng
from ebr.world import catalogue as cat
from ebr.world.generate import World
from ebr.world.schema import FACT_ID_RE, SchemaError, _is_date, _strict_keys

__all__ = [
    "HOST_TABLE",
    "DOC_CLASS_ORDER",
    "Pool",
    "Block",
    "Document",
    "NotRendered",
    "RenderPlan",
    "parse_pool",
    "render_value",
    "build_clean_plan",
]

# (etype, attribute) -> doc_class. Provisional hosting table (see module docstring).
HOST_TABLE: dict[tuple[str, str], str] = {
    ("service", "tier"): "svc_page",
    ("service", "region"): "svc_page",
    ("team", "oncall_rotation"): "team_page",
    ("policy", "subject_service"): "policy_page",
    ("policy", "value_days"): "policy_page",
    ("policy", "effective_date"): "policy_page",
}
DOC_CLASS_ORDER: tuple[str, ...] = ("svc_page", "team_page", "policy_page")
_DOC_CLASS_ETYPE = {"svc_page": "service", "team_page": "team", "policy_page": "policy"}
_DOC_KEY_SEGMENT = {"svc_page": "svc-page", "team_page": "team-page", "policy_page": "policy-page"}
_UNSUPPORTED_DOC_CLASSES = ("doc_policy", "issue", "meeting", "api_spec", "db_table")
_UNSUPPORTED_SOURCES = ("issues", "meetings", "api_specs", "db")
_PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")
_FORBIDDEN_PHRASE = "effective immediately"  # Spec section 1.3 rule 3; only a flagged meeting block may say it (INV-R4)
_SENTENCE_END = (".", "!", "?")


# --------------------------------------------------------------------------- pool


@dataclass(frozen=True)
class Pool:
    """Wording supplied by the caller: ``titles`` per doc_class and ``frames`` per ``etype.attribute``."""

    titles: dict
    frames: dict  # "etype.attribute" -> tuple of frame strings
    templates: dict  # template_id ("etype.attribute#i") -> frame string


def _line(path: str, value: Any) -> str:
    if (
        not isinstance(value, str) or value == "" or value != value.strip() or "\n" in value or "\r" in value
        or "\t" in value or value != unicodedata.normalize("NFC", value)
    ):
        raise SchemaError("Pool", path, f"expected a non-empty single-line NFC string without surrounding whitespace, got {value!r}")
    if _FORBIDDEN_PHRASE in value.lower():
        raise SchemaError("Pool", path, "wording may not contain 'effective immediately' (INV-R4)")
    return value


def parse_pool(data: Any) -> Pool:
    """Validate the wording pool. Titles take ``{name}``; frames take exactly ``{subject}`` and ``{value}`` and end a sentence."""
    _strict_keys("Pool", data, ("titles", "frames"), (), False)
    titles_in, frames_in = data["titles"], data["frames"]
    _strict_keys("Pool.titles", titles_in, DOC_CLASS_ORDER, (), False)
    titles = {}
    for doc_class in DOC_CLASS_ORDER:
        text = _line(f"titles.{doc_class}", titles_in[doc_class])
        if _PLACEHOLDER_RE.findall(text) != ["name"]:
            raise SchemaError("Pool", f"titles.{doc_class}", "a title takes exactly the placeholder {name}")
        titles[doc_class] = text
    keys = [f"{etype}.{attribute}" for (etype, attribute) in sorted(HOST_TABLE)]
    _strict_keys("Pool.frames", frames_in, keys, (), False)
    frames, templates = {}, {}
    for key in keys:
        listed = frames_in[key]
        if not isinstance(listed, list) or not listed:
            raise SchemaError("Pool", f"frames.{key}", "expected a non-empty list of frames")
        checked = []
        for index, frame in enumerate(listed):
            text = _line(f"frames.{key}[{index}]", frame)
            if sorted(_PLACEHOLDER_RE.findall(text)) != ["subject", "value"]:
                raise SchemaError("Pool", f"frames.{key}[{index}]", "a frame takes exactly the placeholders {subject} and {value}, once each")
            if not text.endswith(_SENTENCE_END):
                raise SchemaError("Pool", f"frames.{key}[{index}]", "a frame is one sentence and must end with '.', '!' or '?'")
            checked.append(text)
            templates[f"{key}#{index}"] = text
        frames[key] = tuple(checked)
    return Pool(titles, frames, templates)


# --------------------------------------------------------------------------- records


def _check_text(rt: str, fld: str, value: Any) -> str:
    if not isinstance(value, str) or value == "" or "\n" in value:
        raise SchemaError(rt, fld, f"expected a non-empty single-line string, got {value!r}")
    return value


@dataclass(frozen=True)
class Block:
    block_key: str
    kind: str
    unit_kind: Optional[str]
    statement_ref: Optional[str]
    template_id: str
    params: dict
    date: Optional[str]
    effective_immediately: bool

    def __post_init__(self) -> None:
        rt = "Block"
        if self.kind in ("filler", "signal"):
            reason = "OD-8 (signal units) is unresolved" if self.kind == "signal" else "filler and noise wording is not specified"
            raise SchemaError(rt, "kind", f"{self.kind!r} blocks are outside the K5 subset: {reason}")
        if self.kind not in ("header", "eu"):
            raise SchemaError(rt, "kind", f"unknown kind {self.kind!r}")
        if not isinstance(self.block_key, str) or not re.match(r"^docs:[a-z-]+:[a-z0-9-]+#b\d{3,}$", self.block_key):
            raise SchemaError(rt, "block_key", f"{self.block_key!r} is not '<doc_key>#b<nnn>'")
        if self.date is not None:
            raise SchemaError(rt, "date", "per-block dates belong to issues and meetings, which are outside the K5 subset")
        if self.effective_immediately is not False:
            raise SchemaError(rt, "effective_immediately", "only meeting blocks may set it, and meetings are outside the K5 subset")
        _check_text(rt, "template_id", self.template_id)
        if not isinstance(self.params, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in self.params.items()):
            raise SchemaError(rt, "params", "expected an object of strings")
        if self.kind == "header":
            if self.unit_kind is not None or self.statement_ref is not None:
                raise SchemaError(rt, "unit_kind", "a header block carries no statement")
            if sorted(self.params) not in (["title"], ["date"]):
                raise SchemaError(rt, "params", "a header block takes {title} or {date}")
            return
        if self.unit_kind in ("ownership_row", "record_row", "index_entry"):
            reason = {
                "ownership_row": "OD-12 is unresolved and the ownership table columns are not specified",
                "record_row": "database rows are outside the K5 subset",
                "index_entry": "index documents depend on D-6",
            }[self.unit_kind]
            raise SchemaError(rt, "unit_kind", f"{self.unit_kind!r} is outside the K5 subset: {reason}")
        if self.unit_kind != "text":
            raise SchemaError(rt, "unit_kind", f"expected 'text', got {self.unit_kind!r}")
        if not isinstance(self.statement_ref, str) or not FACT_ID_RE.match(self.statement_ref):
            raise SchemaError(rt, "statement_ref", "an eu block states a fact: expected a fact_id (counterfact and signal statements are outside the subset)")
        if sorted(self.params) != ["subject", "value"]:
            raise SchemaError(rt, "params", "an eu block takes exactly {subject} and {value}")


@dataclass(frozen=True)
class Document:
    doc_key: str
    source: str
    doc_class: str
    title: str
    visible_date: str
    date_precision: str
    version_label: Optional[str]
    is_latest_version: Optional[bool]
    about: tuple
    blocks: tuple
    origin: str

    def __post_init__(self) -> None:
        rt = "Document"
        if self.source in _UNSUPPORTED_SOURCES:
            raise SchemaError(rt, "source", f"{self.source!r} is outside the K5 subset (only 'docs' is rendered)")
        if self.source != "docs":
            raise SchemaError(rt, "source", f"unknown source {self.source!r}")
        if self.doc_class in _UNSUPPORTED_DOC_CLASSES:
            raise SchemaError(rt, "doc_class", f"{self.doc_class!r} is outside the K5 subset")
        if self.doc_class not in DOC_CLASS_ORDER:
            raise SchemaError(rt, "doc_class", f"unknown class {self.doc_class!r}; supported {list(DOC_CLASS_ORDER)}")
        expected = rf"^docs:{_DOC_KEY_SEGMENT[self.doc_class]}:[a-z0-9-]+$"
        if not isinstance(self.doc_key, str) or not re.match(expected, self.doc_key):
            raise SchemaError(rt, "doc_key", f"{self.doc_key!r} does not match {expected}")
        _check_text(rt, "title", self.title)
        if not _is_date(self.visible_date):
            raise SchemaError(rt, "visible_date", f"expected an ISO day, got {self.visible_date!r}")
        if self.date_precision != "day":
            raise SchemaError(rt, "date_precision", "month precision is outside the K5 subset (policy pages with month dates)")
        if self.version_label is not None or self.is_latest_version is not None:
            raise SchemaError(rt, "version_label", "version fields belong to api_spec documents")
        if self.origin != "clean":
            raise SchemaError(rt, "origin", "injected documents belong to defect transforms")
        if not isinstance(self.about, tuple) or not self.about:
            raise SchemaError(rt, "about", "expected a non-empty tuple of entity_ids")
        if not isinstance(self.blocks, tuple) or len(self.blocks) < 3:
            raise SchemaError(rt, "blocks", "a page has a title block, a date block and at least one statement")
        for index, block in enumerate(self.blocks):
            if not isinstance(block, Block):
                raise SchemaError(rt, "blocks", f"blocks[{index}] is not a Block")
            if block.block_key != f"{self.doc_key}#b{index:03d}":
                raise SchemaError(rt, "blocks", f"blocks[{index}].block_key must be {self.doc_key}#b{index:03d}")
            if (block.kind == "header") != (index < 2):
                raise SchemaError(rt, "blocks", "the first two blocks are headers and all later blocks are statements")
        if self.blocks[0].params != {"title": self.title}:
            raise SchemaError(rt, "title", "the first block must carry the document title")
        if self.blocks[1].params != {"date": self.visible_date}:
            raise SchemaError(rt, "visible_date", "the second block must carry the visible date")
        refs = [b.statement_ref for b in self.blocks[2:]]
        if len(set(refs)) != len(refs):
            raise SchemaError(rt, "blocks", "a fact is stated at most once per page (no restatements in the K5 subset)")


@dataclass(frozen=True)
class NotRendered:
    """A world fact the K5 subset does not state, with the reason (nothing is dropped silently)."""

    fact_id: str
    reason: str


@dataclass(frozen=True)
class RenderPlan:
    documents: tuple
    not_rendered: tuple


# --------------------------------------------------------------------------- building


def render_value(fact: Any, names: Mapping[str, str]) -> str:
    """The text of a fact's value: an entity's display name, otherwise the value itself (ints as decimal)."""
    if fact.value.t == "entity":
        return names[fact.value.v]
    return str(fact.value.v)


def build_clean_plan(world: World, pool: Pool, *, world_seed: int) -> RenderPlan:
    """The clean render plan: docs pages for the hosted current facts, plus an account of every other fact."""
    names = {e.entity_id: e.name for e in world.entities}
    etype_of = {e.entity_id: e.etype for e in world.entities}
    hosted: dict[str, list] = {}
    not_rendered = []
    for fact in world.facts:
        key = (etype_of[fact.subject], fact.attribute)
        if fact.valid_to is not None:
            not_rendered.append(NotRendered(fact.fact_id, "superseded fact: history is not rendered in the clean snapshot (OD-4 default)"))
        elif fact.canonical_source != "docs":
            not_rendered.append(NotRendered(fact.fact_id, f"canonical source {fact.canonical_source!r} is not rendered in the K5 subset"))
        elif key not in HOST_TABLE:
            not_rendered.append(NotRendered(fact.fact_id, "no unambiguous host page for this fact in the K5 subset"))
        else:
            hosted.setdefault(fact.subject, []).append(fact)
    documents = []
    for doc_class in DOC_CLASS_ORDER:
        for entity in world.entities:
            if entity.etype != _DOC_CLASS_ETYPE[doc_class] or entity.entity_id not in hosted:
                continue
            facts = hosted[entity.entity_id]  # world order = catalogue order
            doc_key = f"docs:{_DOC_KEY_SEGMENT[doc_class]}:{entity.entity_id.split(':', 1)[1]}"
            stream = rng.stream(world_seed, f"render/doc/{doc_key}")
            ordered = list(facts)
            stream.shuffle(ordered)
            title = pool.titles[doc_class].format(name=entity.name)
            visible = max(f.valid_from for f in facts)
            blocks = [
                Block(f"{doc_key}#b000", "header", None, None, "header.title", {"title": title}, None, False),
                Block(f"{doc_key}#b001", "header", None, None, "header.updated", {"date": visible}, None, False),
            ]
            for fact in ordered:
                frames = pool.frames[f"{etype_of[fact.subject]}.{fact.attribute}"]
                template_id = f"{etype_of[fact.subject]}.{fact.attribute}#{stream.randbelow(len(frames))}"
                blocks.append(Block(
                    f"{doc_key}#b{len(blocks):03d}", "eu", "text", fact.fact_id, template_id,
                    {"subject": entity.name, "value": render_value(fact, names)}, None, False,
                ))
            documents.append(Document(doc_key, "docs", doc_class, title, visible, "day", None, None,
                                      (entity.entity_id,), tuple(blocks), "clean"))
    return RenderPlan(tuple(documents), tuple(not_rendered))
