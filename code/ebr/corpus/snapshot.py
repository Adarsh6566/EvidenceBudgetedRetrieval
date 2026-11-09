"""Clean corpus snapshot assembly (K5 stable subset): documents, chunks, evidence-unit sidecar and snapshot identity.

``build_clean_snapshot`` runs the plan (ebr.render.plan), the renderer (ebr.render.text) and the chunker (ebr.corpus.chunker),
validates the result, and returns the canonical bytes of the public and hidden files with the Reg C-2 identity:

    snapshot_content = canonical JSON of {"snapshot_key", "files": [{"path", "sha256"} for chunks.jsonl, documents.jsonl]}
    snapshot_hash    = SHA-256 of the UTF-8 bytes of snapshot_content
    snapshot_id      = first 16 hex characters of snapshot_hash

Public files carry only the Spec section 8.2 / WM section 3.5 whitelist. ``documents.jsonl``: ``doc_id, source, title,
visible_date, text`` (the Spec lists "visible date"; the key name ``visible_date`` follows WM section 3.3 and is
provisional). ``chunks.jsonl``: ``chunk_id, doc_id, source, header, text``. Hidden: ``eu_sidecar_<key>.jsonl`` (K2 evidence
units) and ``chunk_map_<key>.jsonl`` (``chunk_id, doc_key, ordinal, char_start, char_end, eu_ids``).

Not produced here: ``policy.md`` and the question files (Spec section 8.2), the directory manifests and the hidden
snapshot manifest (Gen section 5.2), and any variant snapshot (K9). The chunk header is
``<title> | Last updated: <date>`` (provisional wording of the Spec's "visible title/date header").
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass


from ebr.common import canonical, ids
from ebr.corpus.chunker import MAX_TOKENS, chunk_text, contain_units
from ebr.render import plan as plan_mod
from ebr.render import text as text_mod
from ebr.world.generate import World

__all__ = [
    "SNAPSHOT_KEY_CLEAN",
    "PUBLIC_DOCUMENT_FIELDS",
    "PUBLIC_CHUNK_FIELDS",
    "SnapshotError",
    "Snapshot",
    "snapshot_identity",
    "build_clean_snapshot",
    "check_public_files",
    "write_snapshot",
]

SNAPSHOT_KEY_CLEAN = "clean"
PUBLIC_DOCUMENT_FIELDS = ("doc_id", "source", "title", "visible_date", "text")
PUBLIC_CHUNK_FIELDS = ("chunk_id", "doc_id", "source", "header", "text")
_ROLE_NAMES = ("current", "superseded", "conflict", "distractor", "restatement", "signal")
_LEAK_PATTERNS = (re.compile(r"F\d{4}"), re.compile(r"eu:"))


class SnapshotError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Snapshot:
    snapshot_key: str
    documents: tuple  # RenderedDocument
    eus: tuple  # EvidenceUnit, document order
    chunks: tuple  # dict records with public and hidden fields
    not_rendered: tuple  # NotRendered
    files: dict  # file name -> canonical bytes (documents.jsonl, chunks.jsonl, eu_sidecar_<key>.jsonl, chunk_map_<key>.jsonl)
    snapshot_content: str
    snapshot_hash: str
    snapshot_id: str


def snapshot_identity(snapshot_key: str, documents_bytes: bytes, chunks_bytes: bytes) -> tuple[str, str, str]:
    """(snapshot_content, snapshot_hash, snapshot_id) exactly as Reg C-2 / Gen section 5.4 define them."""
    if not isinstance(snapshot_key, str) or snapshot_key == "":
        raise SnapshotError("SNAPSHOT_KEY", "snapshot_key must be a non-empty string")
    content = canonical.canonical_dumps({
        "snapshot_key": snapshot_key,
        "files": [
            {"path": "chunks.jsonl", "sha256": canonical.sha256_hex(chunks_bytes)},
            {"path": "documents.jsonl", "sha256": canonical.sha256_hex(documents_bytes)},
        ],
    })
    digest = canonical.sha256_text(content)
    return content, digest, digest[:16]


def check_public_files(documents_bytes: bytes, chunks_bytes: bytes) -> None:
    """INV-R6: only whitelisted fields; public IDs have the opaque shapes; no internal ID shape appears in any value."""
    for name, data, fields, id_field, id_re in (
        ("documents.jsonl", documents_bytes, PUBLIC_DOCUMENT_FIELDS, "doc_id", ids.DOC_ID_RE),
        ("chunks.jsonl", chunks_bytes, PUBLIC_CHUNK_FIELDS, "chunk_id", ids.CHUNK_ID_RE),
    ):
        for record in canonical.canonical_jsonl_loads(data):
            if sorted(record) != sorted(fields):
                raise SnapshotError("INV-R6", f"{name}: fields {sorted(record)} differ from the whitelist {sorted(fields)}")
            if not id_re.match(record[id_field]) or (name == "chunks.jsonl" and not ids.DOC_ID_RE.match(record["doc_id"])):
                raise SnapshotError("INV-R6", f"{name}: {record[id_field]!r} is not an opaque public ID")
            for key, value in record.items():
                if any(p.search(value) for p in _LEAK_PATTERNS):
                    raise SnapshotError("INV-R6", f"{name}: field {key} of {record[id_field]} shows an internal fact or EU identifier")
                if key.endswith("_id") and value in _ROLE_NAMES:
                    raise SnapshotError("INV-R6", f"{name}: {key} is a role name")


def build_clean_snapshot(world: World, pool: plan_mod.Pool, *, world_seed: int, max_tokens: int = MAX_TOKENS) -> Snapshot:
    """Plan, render, chunk, validate and serialise the clean snapshot. Raises on any violated check.

    ``max_tokens`` is the Spec section 3.6 chunk limit (200); it is a parameter only so that multi-chunk pages can be tested.
    """
    plan = plan_mod.build_clean_plan(world, pool, world_seed=world_seed)
    facts = {f.fact_id: f for f in world.facts}
    names = {e.entity_id: e.name for e in world.entities}
    rendered_docs, eus, doc_records, chunk_records, map_records = [], [], [], [], []
    for document in plan.documents:
        rendered = text_mod.render_document(document, pool, id_salt=world.id_salt, facts=facts)
        text_mod.validate_rendered(rendered, world.facts, names)
        rendered_docs.append(rendered)
        eus.extend(rendered.eus)
        doc_records.append({
            "doc_id": rendered.doc_id, "source": document.source, "title": document.title,
            "visible_date": document.visible_date, "text": rendered.text,
        })
        spans = chunk_text(rendered.text, source=document.source, max_tokens=max_tokens)
        owners = contain_units(spans, [(u.char_start, u.char_end) for u in rendered.eus])  # INV-R2
        header = f"{document.title} | Last updated: {document.visible_date}"
        for ordinal, span in enumerate(spans):
            chunk_text_value = rendered.text[span.start : span.end]
            chunk_id = ids.chunk_id(world.id_salt, rendered.doc_id, ordinal, canonical.sha256_text(chunk_text_value))
            chunk_records.append({
                "chunk_id": chunk_id, "doc_id": rendered.doc_id, "source": document.source,
                "header": header, "text": chunk_text_value,
            })
            map_records.append({
                "chunk_id": chunk_id, "doc_key": document.doc_key, "ordinal": ordinal, "char_start": span.start,
                "char_end": span.end,
                "eu_ids": sorted(u.eu_id for u, owner in zip(rendered.eus, owners) if owner == ordinal),
            })
    documents_bytes = canonical.canonical_jsonl_bytes(doc_records, "doc_id")
    chunks_bytes = canonical.canonical_jsonl_bytes(chunk_records, "chunk_id")
    check_public_files(documents_bytes, chunks_bytes)
    content, digest, snapshot_id = snapshot_identity(SNAPSHOT_KEY_CLEAN, documents_bytes, chunks_bytes)
    files = {
        "documents.jsonl": documents_bytes,
        "chunks.jsonl": chunks_bytes,
        f"eu_sidecar_{SNAPSHOT_KEY_CLEAN}.jsonl": canonical.canonical_jsonl_bytes([u.to_dict() for u in eus], "eu_id"),
        f"chunk_map_{SNAPSHOT_KEY_CLEAN}.jsonl": canonical.canonical_jsonl_bytes(map_records, "chunk_id"),
    }
    return Snapshot(SNAPSHOT_KEY_CLEAN, tuple(rendered_docs), tuple(eus), tuple(chunk_records), plan.not_rendered,
                    files, content, digest, snapshot_id)


def write_snapshot(snapshot: Snapshot, *, public_root: str, hidden_root: str) -> dict:
    """Write the public files under ``<public_root>/<snapshot_id>/`` and the hidden files under ``hidden_root``.

    A pre-existing file with different content is never overwritten (Val T-I19 c). Returns the written paths by file name.
    """
    targets = {}
    for name in snapshot.files:
        base = os.path.join(public_root, snapshot.snapshot_id) if name in ("documents.jsonl", "chunks.jsonl") else hidden_root
        targets[name] = os.path.join(base, name)
    for name, path in targets.items():
        if os.path.exists(path):
            with open(path, "rb") as handle:
                if handle.read() != snapshot.files[name]:
                    raise SnapshotError("OUTPUT_EXISTS", f"{path} already exists with different content")
    for name, path in targets.items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(snapshot.files[name])
    return targets
