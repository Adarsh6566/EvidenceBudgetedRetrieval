"""SQLite (local development): a new file gets the latest layout; a file made by an earlier version is upgraded once, safely, with a verified copy kept next to it."""

import glob
import json
import re
import sqlite3
import threading

import pytest

import api_support as A
import legacy_sqlite_schema as OLD
from ebr_api import ids as IDS
from ebr_api import ingest as IN
from ebr_api import sqlite_schema as SS
from ebr_api import store as ST

W = IDS.LEGACY_WORKSPACE_ID


def schema_of(path):
    with sqlite3.connect(path) as db:
        rows = db.execute("SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name").fetchall()
    return [(t, n, tn, re.sub(r"\s+", " ", sql or "").strip()) for t, n, tn, sql in rows]


def version_of(path):
    with sqlite3.connect(path) as db:
        return db.execute("PRAGMA user_version").fetchone()[0]


def copies(path):
    return sorted(glob.glob(path + ".pre-v5-*"))


def make_old_file(path, queries=None, extra_deleted_query=False):
    """A database exactly as the first stores wrote it, with two documents and three queries (the highest one deleted afterwards)."""
    db = sqlite3.connect(path)
    db.executescript(OLD.OLD_SCHEMA)
    docs = []
    for title, text in (("Orion Gateway", A.ORION), ("Quartz Ledger", A.QUARTZ)):
        doc, chunks = IN.prepare_document(title, text, created_at="2026-11-01T00:00:00+00:00")
        docs.append(doc)
        db.execute("INSERT INTO documents VALUES (:doc_id, :source, :title, :visible_date, :text, :text_sha256, :created_at)", doc)
        db.executemany("INSERT INTO chunks VALUES (:chunk_id, :doc_id, :ordinal, :source, :header, :text)", chunks)
    records = queries or [
        json.dumps({"question": "q1", "policy": "p", "corpus_version": "v", "model": {}, "response_type": "answer",
                    "citations": [{"doc_id": docs[0]["doc_id"]}], "evidence_considered": [{"doc_id": docs[1]["doc_id"]}, {"doc_id": "not-an-id"}]}),
        "this is not json",
        json.dumps({"question": "q3", "policy": "p", "corpus_version": "v", "model": {}, "response_type": "abstain", "citations": "oops"}),
    ]
    for record in records:
        db.execute("INSERT INTO queries (created_at, question, policy, corpus_version, model_config, response_type, abstention_category, response_json) "
                   "VALUES ('2026-11-01T00:00:00+00:00', 'q', 'p', 'v', '{}', 'answer', NULL, ?)", (record,))
    if extra_deleted_query:
        db.execute("DELETE FROM queries WHERE query_id = ?", (len(records),))  # the AUTOINCREMENT counter stays above the surviving ids
    db.commit()
    db.close()
    return docs


def test_a_new_file_is_created_directly_at_the_latest_layout_with_the_legacy_workspace(tmp_path):
    path = str(tmp_path / "fresh.sqlite3")
    store = ST.SqliteStore(path)
    assert store.upgrade_copy is None and version_of(path) == SS.LATEST_VERSION and copies(path) == []
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT workspace_id, kind, owner_user_id FROM workspaces").fetchall() == [(W, "legacy", None)]
    assert store.global_counts() == {"users": 0, "workspaces": 1, "documents": 0, "chunks": 0, "queries": 0}


def test_an_older_file_is_upgraded_once_with_everything_in_the_legacy_workspace(tmp_path):
    path = str(tmp_path / "old.sqlite3")
    docs = make_old_file(path, extra_deleted_query=True)
    store = ST.SqliteStore(path)
    assert version_of(path) == SS.LATEST_VERSION and store.upgrade_copy is not None
    assert store.counts(workspace_id=W) == {"documents": 2, "chunks": sum(1 for _ in store.public_chunks(workspace_id=W)), "queries": 2}
    assert [d["doc_id"] for d in store.documents(workspace_id=W)] == sorted(d["doc_id"] for d in docs)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM queries WHERE workspace_id = ?", (W,)).fetchone()[0] == 2
        assert db.execute("SELECT query_id, doc_id FROM query_sources ORDER BY doc_id").fetchall() == sorted([(1, d["doc_id"]) for d in docs], key=lambda r: r[1])  # citations + evidence only
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    new_id = store.add_query("2026-11-11T00:00:00+00:00", {"question": "q", "policy": "p", "corpus_version": "v", "model": {}, "response_type": "answer"},
                             workspace_id=W, user_id=None)
    assert new_id == 4  # the id of the deleted third query is never reused
    assert ST.SqliteStore(path).upgrade_copy is None and len(copies(path)) == 1  # a second open does not upgrade again or copy again


def test_the_safety_copy_is_a_readable_database_in_the_old_layout_with_the_same_rows(tmp_path):
    path = str(tmp_path / "old.sqlite3")
    make_old_file(path)
    copy = ST.SqliteStore(path).upgrade_copy
    assert copy == copies(path)[0] and re.search(r"\.pre-v5-\d{8}T\d{6}Z(-\d+)?$", copy)
    with sqlite3.connect(copy) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and db.execute("PRAGMA user_version").fetchone()[0] == 0
        assert [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("documents", "chunks", "queries")][0::2] == [2, 3]
        assert [r[1] for r in db.execute("PRAGMA table_info(documents)")][0] == "doc_id"  # the old layout, untouched


def test_a_fresh_file_and_an_upgraded_file_have_identical_schemas(tmp_path):
    fresh, old = str(tmp_path / "fresh.sqlite3"), str(tmp_path / "old.sqlite3")
    ST.SqliteStore(fresh)
    make_old_file(old)
    ST.SqliteStore(old)
    assert schema_of(fresh) == schema_of(old) and len(schema_of(fresh)) == 14


def test_if_the_safety_copy_cannot_be_made_nothing_is_upgraded(tmp_path, monkeypatch):
    path = str(tmp_path / "old.sqlite3")
    make_old_file(path)
    before = open(path, "rb").read()

    def refuse(_path):
        raise SS.UpgradeError("cannot make the safety copy before upgrading (OSError); the database was not changed")

    monkeypatch.setattr(SS, "backup_before_upgrade", refuse)
    with pytest.raises(SS.UpgradeError, match="safety copy"):
        ST.SqliteStore(path)
    assert open(path, "rb").read() == before and version_of(path) == 0


def test_a_failure_in_the_middle_of_the_upgrade_rolls_everything_back(tmp_path, monkeypatch):
    path = str(tmp_path / "old.sqlite3")
    make_old_file(path)
    before = schema_of(path)

    def explode(conn):
        conn.execute("ALTER TABLE documents RENAME TO documents_old")  # the first destructive step ...
        raise RuntimeError("disk full")  # ... then a failure

    monkeypatch.setattr(SS, "_upgrade_adopted_to_latest", explode)
    with pytest.raises(RuntimeError, match="disk full"):
        ST.SqliteStore(path)
    assert schema_of(path) == before and version_of(path) == 0
    monkeypatch.undo()
    assert ST.SqliteStore(path).counts(workspace_id=W)["documents"] == 2  # and a later attempt succeeds


def test_a_count_mismatch_after_copying_aborts_the_upgrade(tmp_path, monkeypatch):
    path = str(tmp_path / "old.sqlite3")
    make_old_file(path)
    real = SS._create_fresh

    def create_then_lose_rows(conn):
        real(conn)
        conn.execute("CREATE TRIGGER lose AFTER INSERT ON chunks BEGIN DELETE FROM chunks WHERE chunk_id = NEW.chunk_id; END")

    monkeypatch.setattr(SS, "_create_fresh", create_then_lose_rows)
    with pytest.raises(SS.UpgradeError, match="row count"):
        ST.SqliteStore(path)
    assert version_of(path) == 0
    with sqlite3.connect(path) as db:
        assert [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")] == ["chunks", "documents", "queries", "sqlite_sequence"]


def test_a_file_from_a_newer_program_and_an_unknown_version_are_refused_unchanged(tmp_path):
    for version, error in ((SS.LATEST_VERSION + 1, SS.SchemaTooNew), (3, SS.UpgradeError)):
        path = str(tmp_path / f"v{version}.sqlite3")
        make_old_file(path)
        with sqlite3.connect(path) as db:
            db.execute(f"PRAGMA user_version = {version}")
        before = open(path, "rb").read()
        with pytest.raises(error):
            ST.SqliteStore(path)
        assert open(path, "rb").read() == before and copies(path) == []


def test_two_programs_opening_the_same_old_file_at_once_upgrade_it_exactly_once(tmp_path):
    path = str(tmp_path / "old.sqlite3")
    make_old_file(path)
    results, errors = [], []

    def open_it():
        try:
            results.append(ST.SqliteStore(path).upgrade_copy)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=open_it) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and version_of(path) == SS.LATEST_VERSION
    assert ST.SqliteStore(path).counts(workspace_id=W)["documents"] == 2


def test_source_doc_ids_takes_citations_and_evidence_with_valid_ids_only():
    record = {"citations": [{"doc_id": "d_00000000000a"}, {"doc_id": "d_00000000000a"}, {"doc_id": 5}, "x"],
              "evidence_considered": [{"doc_id": "d_000000000001"}, {"doc_id": "d_00000000000A"}, {"nope": 1}]}
    assert SS.source_doc_ids(record) == ["d_000000000001", "d_00000000000a"]
    assert SS.source_doc_ids({}) == [] and SS.source_doc_ids("text") == [] and SS.source_doc_ids({"citations": {"doc_id": "d_000000000001"}}) == []
