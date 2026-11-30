"""API: document preparation (ids, chunks, headers, validation) and the SQLite store. No model, no network."""

import re

import pytest

import api_support as A
from ebr.common import ids
from ebr.systems.index import Index
from ebr_api import ingest as IN
from ebr_api.ids import LEGACY_WORKSPACE_ID as W
from ebr_api.store import Store


def test_a_document_gets_core_style_ids_a_core_style_header_and_verbatim_chunk_text():
    doc, chunks = IN.prepare_document("Orion Gateway", A.ORION, visible_date="2026-11-01", created_at="t0")
    assert ids.DOC_ID_RE.match(doc["doc_id"]) and doc["source"] == "docs" and doc["created_at"] == "t0"
    assert all(ids.CHUNK_ID_RE.match(c["chunk_id"]) and c["doc_id"] == doc["doc_id"] for c in chunks)
    assert {c["header"] for c in chunks} == {"Orion Gateway | Last updated: 2026-11-01"}
    assert [c["ordinal"] for c in chunks] == list(range(len(chunks)))
    assert all(c["text"] in A.ORION for c in chunks)  # a verbatim slice, so any quote of a chunk is a substring of the document


def test_ingestion_is_idempotent_and_ids_depend_on_content():
    a, _ = IN.prepare_document("T", "One fact here.")
    b, _ = IN.prepare_document("T", "One fact here.")
    c, _ = IN.prepare_document("T", "Another fact here.")
    d, _ = IN.prepare_document("T2", "One fact here.")
    assert a["doc_id"] == b["doc_id"] and len({a["doc_id"], c["doc_id"], d["doc_id"]}) == 3


def test_a_small_chunk_limit_splits_a_document_and_chunk_ids_are_distinct():
    text = "\n\n".join(f"Statement number {i} says something specific." for i in range(6))
    _, chunks = IN.prepare_document("Many", text, max_tokens=8)
    assert len(chunks) > 1 and len({c["chunk_id"] for c in chunks}) == len(chunks)


@pytest.mark.parametrize("kwargs", [
    {"title": "", "text": "x"}, {"title": "  ", "text": "x"}, {"title": "a\nb", "text": "x"}, {"title": "t" * 201, "text": "x"},
    {"title": "t", "text": ""}, {"title": "t", "text": "   \n\n  "}, {"title": "t", "text": "x" * (IN.MAX_TEXT_CHARS + 1)},
    {"title": "t", "text": "x", "source": "wiki"}, {"title": "t", "text": "x", "visible_date": "a\nb"}, {"title": 5, "text": "x"},
])
def test_invalid_documents_are_rejected(kwargs):
    with pytest.raises(IN.IngestError):
        IN.prepare_document(**kwargs)


def test_the_store_round_trips_documents_and_exposes_exactly_the_public_chunk_fields(tmp_path):
    store = Store(str(tmp_path / "s.sqlite3"))
    doc, chunks = IN.prepare_document("Orion Gateway", A.ORION, created_at="t0")
    assert store.add_document(doc, chunks, workspace_id=W) is True and store.add_document(doc, chunks, workspace_id=W) is False
    assert store.counts(workspace_id=W) == {"documents": 1, "chunks": len(chunks), "queries": 0}
    public = store.public_chunks(workspace_id=W)
    assert all(sorted(c) == ["chunk_id", "doc_id", "header", "source", "text"] for c in public)
    Index(public)  # the research core's index accepts them unchanged
    assert store.documents(workspace_id=W)[0]["chunks"] == len(chunks) and store.titles(workspace_id=W) == {doc["doc_id"]: "Orion Gateway"}
    assert "text" not in store.document(doc["doc_id"], workspace_id=W)  # the listing never returns the full text
    assert store.delete_document(doc["doc_id"], workspace_id=W) is True and store.delete_document(doc["doc_id"], workspace_id=W) is False
    assert store.counts(workspace_id=W) == {"documents": 0, "chunks": 0, "queries": 0}  # chunks go with their document


def test_a_query_record_round_trips_and_survives_document_deletion(tmp_path):
    store = Store(str(tmp_path / "s.sqlite3"))
    record = {"question": "q?", "policy": "budgeted", "corpus_version": "v1", "model": {"model_id": "m"}, "response_type": "abstain",
              "abstention": {"category": "no_evidence"}, "citations": [{"chunk_text": "kept"}]}
    qid = store.add_query("2026-11-10T00:00:00+00:00", record, workspace_id=W, user_id=None)
    back = store.query(qid, workspace_id=W)
    assert back["query_id"] == qid and back["citations"] == [{"chunk_text": "kept"}] and back["corpus_version"] == "v1"
    assert store.query(qid + 1, workspace_id=W) is None and store.counts(workspace_id=W)["queries"] == 1


def test_a_store_persists_across_instances(tmp_path):
    path = str(tmp_path / "persist.sqlite3")
    doc, chunks = IN.prepare_document("T", "A fact is here.")
    Store(path).add_document(doc, chunks, workspace_id=W)
    assert [d["doc_id"] for d in Store(path).documents(workspace_id=W)] == [doc["doc_id"]]
    assert re.match(r"^c_", Store(path).public_chunks(workspace_id=W)[0]["chunk_id"])
