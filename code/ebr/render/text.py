"""Text renderer, stages S3 (K5 stable subset): ``docs`` pages to normalised text, character spans and evidence units.

``render_document`` turns a ``Document`` (render plan) into its text, the span of every block and one K2
``EvidenceUnit`` per eu block. All text goes through K1 ``normalise_text``; spans are code-point offsets into the final
normalised document (Gen section 4.2), computed after the page is assembled.

Layout (provisional, see ebr.render.plan): blocks are separate paragraphs joined by one blank line, the page ends in one
newline. A title block is ``# <title>``, a date block is ``Last updated: <YYYY-MM-DD>``, a statement block is
``- <sentence>``. The EU span is the sentence, without the ``- `` marker, and lies inside its block span.

EU conventions: ``eu_id`` is ``eu:<fact_id>:docs:<render_index>``. For a clean fact statement the Spec section 2.1 form
(``eu:<fact_id>:...``) and the WM section 2 form (``eu:<fact_or_cf_or_sig_id>:...``) coincide, so no choice between
them is made here. ``render_index`` counts a fact's EUs within one source; each fact is stated once, so it is 0. The role is
``current`` (WM section 3.4.1 rule 5: the only surviving EU of a current fact); no other role arises in the clean subset.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping, Sequence

from ebr.common import ids
from ebr.common.canonical import normalise_text
from ebr.render.plan import Block, Document, Pool
from ebr.world import schema as s

__all__ = ["RenderError", "RenderedDocument", "render_document", "validate_rendered"]

_PHRASE = "effective immediately"


class RenderError(ValueError):
    """A rendering or rendered-document check failed. ``code`` names the rule, ``where`` the document or block."""

    def __init__(self, code: str, where: str, message: str) -> None:
        super().__init__(f"{code} at {where}: {message}")
        self.code = code
        self.where = where
        self.message = message


@dataclass(frozen=True)
class RenderedDocument:
    document: Document
    doc_id: str
    text: str
    block_spans: tuple  # ((block_key, char_start, char_end), ...) in block order
    eus: tuple  # EvidenceUnit, in block order


def _block_text(block: Block, pool: Pool) -> tuple[str, int]:
    """(block text, offset of the EU span inside it). Offset is 0 for a header."""
    if block.kind == "header":
        if "title" in block.params:
            return "# " + block.params["title"], 0
        return "Last updated: " + block.params["date"], 0
    frame = pool.templates.get(block.template_id)
    if frame is None:
        raise RenderError("TEMPLATE_UNKNOWN", block.block_key, f"{block.template_id!r} is not in the pool")
    return "- " + frame.format(subject=block.params["subject"], value=block.params["value"]), 2


def render_document(doc: Document, pool: Pool, *, id_salt: bytes, facts: Mapping[str, s.Fact]) -> RenderedDocument:
    """Render one page. Raises ``RenderError`` for a block whose text is not already normalised or names an unknown fact."""
    pieces = []
    for block in doc.blocks:
        text, offset = _block_text(block, pool)
        if normalise_text(text) != text + "\n" or "\n" in text:
            raise RenderError("TEXT_NOT_NORMALISED", block.block_key, f"block text {text!r} is not normalised single-line NFC text")
        pieces.append((block, text, offset))
    text = "\n\n".join(piece for _, piece, _ in pieces) + "\n"
    if normalise_text(text) != text:  # normalisation is not compositional; assembled text must already be a fixed point
        raise RenderError("TEXT_NOT_NORMALISED", doc.doc_key, "assembled page text changes under normalisation")
    spans, eus, position = [], [], 0
    doc_id = ids.doc_id(id_salt, doc.doc_key)
    render_index: dict[str, int] = {}
    for block, piece, offset in pieces:
        start, end = position, position + len(piece)
        spans.append((block.block_key, start, end))
        position = end + 2
        if block.kind != "eu":
            continue
        fact = facts.get(block.statement_ref)
        if fact is None:
            raise RenderError("FACT_UNKNOWN", block.block_key, f"{block.statement_ref!r} is not a known fact")
        index = render_index.get(fact.fact_id, 0)
        render_index[fact.fact_id] = index + 1
        eus.append(s.EvidenceUnit(
            eu_id=f"eu:{fact.fact_id}:docs:{index}", fact_id=fact.fact_id, statement_kind="fact", statement_ref=fact.fact_id,
            doc_id=doc_id, doc_key=doc.doc_key, block_key=block.block_key, source="docs",
            char_start=start + offset, char_end=end, asserted_value=s.TypedValue(fact.value.t, fact.value.v),
            doc_date=doc.visible_date, role="current", injected_by=None, unit_kind="text", origin="clean", slot_eligible=True,
        ))
    return RenderedDocument(doc, doc_id, text, tuple(spans), tuple(eus))


def _whole_token(needle: str, haystack: str) -> bool:
    """``needle`` occurs in ``haystack`` not glued to letters, digits, '_' or '-' (so 30 is not found in 2026-09-30)."""
    return re.search(rf"(?<![0-9A-Za-z_-]){re.escape(needle)}(?![0-9A-Za-z_-])", haystack) is not None


def validate_rendered(rendered: RenderedDocument, facts: Sequence[s.Fact], names: Mapping[str, str]) -> None:
    """INV-R1, span integrity, INV-R4, INV-R5 and the K2 evidence-unit checks for one rendered page.

    ``facts`` is every fact of the world and ``names`` maps entity_id to display name. Raises ``RenderError``.
    """
    doc, text = rendered.document, rendered.text
    where = doc.doc_key
    # layout and INV-R1: one EU per eu block, its span inside the block, spans in order and inside the text
    spans = {key: (start, end) for key, start, end in rendered.block_spans}
    if [key for key, _, _ in rendered.block_spans] != [b.block_key for b in doc.blocks]:
        raise RenderError("INV-R1", where, "block spans do not follow the block order")
    previous_end = -2
    for key, start, end in rendered.block_spans:
        if not (0 <= start < end <= len(text)) or start < previous_end + 2:
            raise RenderError("INV-R1", key, f"block span ({start}, {end}) is invalid")
        previous_end = end
    eu_blocks = [b for b in doc.blocks if b.kind == "eu"]
    if len(rendered.eus) != len(eu_blocks):
        raise RenderError("INV-R1", where, f"{len(eu_blocks)} eu blocks gave {len(rendered.eus)} evidence units")
    for block, unit in zip(eu_blocks, rendered.eus):
        start, end = spans[block.block_key]
        if unit.block_key != block.block_key or unit.statement_ref != block.statement_ref:
            raise RenderError("INV-R1", block.block_key, "evidence unit does not belong to this block")
        if not (start <= unit.char_start < unit.char_end <= end):
            raise RenderError("INV-R1", block.block_key, f"EU span ({unit.char_start}, {unit.char_end}) is outside the block ({start}, {end})")
        # span integrity (Plan M3 test 1): the sentence, its subject and its value are inside the span
        covered = text[unit.char_start : unit.char_end]
        if block.params["value"] not in covered or block.params["subject"] not in covered:
            raise RenderError("SPAN_INTEGRITY", block.block_key, f"span text {covered!r} lacks the subject or the value")
        if "{" in covered or "}" in covered:
            raise RenderError("SPAN_INTEGRITY", block.block_key, "an unfilled placeholder remains")
    # INV-R4: no flagged block exists in the subset, so the phrase may not occur anywhere
    if _PHRASE in text.lower():
        raise RenderError("INV-R4", where, "'effective immediately' occurs but no block is flagged effective_immediately")
    # INV-R5: no text outside a fact's registered EU states its value next to its subject within one block
    about = set(doc.about)
    registered = {(u.block_key, u.statement_ref) for u in rendered.eus}
    for fact in facts:
        if fact.subject not in about or fact.valid_to is not None:
            continue
        value_text = names[fact.value.v] if fact.value.t == "entity" else str(fact.value.v)
        for block in doc.blocks:
            if (block.block_key, fact.fact_id) in registered:
                continue
            start, end = spans[block.block_key]
            block_text = text[start:end]
            if _whole_token(names[fact.subject], block_text) and _whole_token(value_text, block_text):
                raise RenderError("INV-R5", block.block_key, f"restates {fact.fact_id} outside its registered evidence unit")
    # K2 cross-record checks (references, asserted value, role against fact validity)
    try:
        s.validate_evidence_units(list(rendered.eus), list(facts))
    except s.SchemaError as exc:
        raise RenderError("K2 evidence unit", where, str(exc)) from exc
