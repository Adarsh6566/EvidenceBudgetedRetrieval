"""Storage for the API: ingested documents, their public chunks, and every query with its full traceability record.

Two interchangeable backends implement the same interface (``STORE_INTERFACE``):

* ``SqliteStore`` (this module): the default, a single file, one connection per operation. Unchanged behaviour; ``Store`` remains its name.
* ``PostgresStore`` (``ebr_api.postgres_store``): selected only by configuration, imported lazily so the PostgreSQL driver is never needed
  for SQLite use.

``open_store`` chooses the backend. Precedence: an explicit ``path`` argument (always SQLite) > ``EBR_DATABASE_URL`` or ``EBR_DB_HOST``
(PostgreSQL) > ``EBR_API_DB`` (SQLite file) > the default SQLite file. Nothing about an existing SQLite database changes, and no data
is ever migrated or copied between backends here.

The query table keeps the complete response as JSON, including the cited chunk texts, so an answer stays traceable after a document is
deleted or the corpus changes.
"""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
from typing import Mapping, Optional

__all__ = ["Store", "SqliteStore", "open_store", "STORE_INTERFACE", "DEFAULT_DB", "postgres_requested"]

DEFAULT_DB = os.path.join("data", "app", "ebr_api.sqlite3")  # data/ is git-ignored

# The methods the service (and the tests that compare backends) rely on, with the same signatures and results in every backend.
STORE_INTERFACE = ("add_document", "delete_document", "documents", "document", "public_chunks", "titles", "add_query", "query", "counts")

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    doc_id TEXT PRIMARY KEY, source TEXT NOT NULL, title TEXT NOT NULL, visible_date TEXT NOT NULL,
    text TEXT NOT NULL, text_sha256 TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id TEXT PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE, ordinal INTEGER NOT NULL,
    source TEXT NOT NULL, header TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS queries (
    query_id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, question TEXT NOT NULL, policy TEXT NOT NULL,
    corpus_version TEXT NOT NULL, model_config TEXT NOT NULL, response_type TEXT NOT NULL, abstention_category TEXT,
    response_json TEXT NOT NULL);
"""


class SqliteStore:
    backend = "sqlite"

    def __init__(self, path: str) -> None:
        self.path = path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with self._connect() as db:
            db.executescript(SCHEMA)

    @contextlib.contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:  # commit or roll back
                yield db
        finally:
            db.close()

    # ------------------------------------------------------------------ documents

    def add_document(self, doc: dict, chunks: list) -> bool:
        """Stores a document and its chunks. Returns False (and stores nothing) when the document already exists."""
        with self._connect() as db:
            if db.execute("SELECT 1 FROM documents WHERE doc_id = ?", (doc["doc_id"],)).fetchone():
                return False
            db.execute("INSERT INTO documents VALUES (:doc_id, :source, :title, :visible_date, :text, :text_sha256, :created_at)", doc)
            db.executemany("INSERT INTO chunks VALUES (:chunk_id, :doc_id, :ordinal, :source, :header, :text)", chunks)
            return True

    def delete_document(self, doc_id: str) -> bool:
        with self._connect() as db:
            return db.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,)).rowcount > 0

    def documents(self) -> list:
        with self._connect() as db:
            return [dict(r) for r in db.execute(
                "SELECT d.doc_id, d.source, d.title, d.visible_date, d.text_sha256, d.created_at, "
                "(SELECT COUNT(*) FROM chunks c WHERE c.doc_id = d.doc_id) AS chunks FROM documents d ORDER BY d.doc_id")]

    def document(self, doc_id: str) -> Optional[dict]:
        with self._connect() as db:
            row = db.execute("SELECT doc_id, source, title, visible_date, text_sha256, created_at FROM documents WHERE doc_id = ?", (doc_id,)).fetchone()
            return dict(row) if row else None

    def public_chunks(self) -> list:
        """The public chunk records the index takes (exactly ``chunk_id, doc_id, source, header, text``), sorted by id."""
        with self._connect() as db:
            return [dict(r) for r in db.execute("SELECT chunk_id, doc_id, source, header, text FROM chunks ORDER BY chunk_id")]

    def titles(self) -> dict:
        with self._connect() as db:
            return {r["doc_id"]: r["title"] for r in db.execute("SELECT doc_id, title FROM documents")}

    # ------------------------------------------------------------------ queries

    def add_query(self, created_at: str, record: dict) -> int:
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO queries (created_at, question, policy, corpus_version, model_config, response_type, abstention_category, response_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (created_at, record["question"], record["policy"], record["corpus_version"], json.dumps(record["model"], sort_keys=True),
                 record["response_type"], (record.get("abstention") or {}).get("category"), json.dumps(record, sort_keys=True)))
            return cursor.lastrowid

    def query(self, query_id: int) -> Optional[dict]:
        with self._connect() as db:
            row = db.execute("SELECT query_id, created_at, response_json FROM queries WHERE query_id = ?", (query_id,)).fetchone()
            if row is None:
                return None
            return {**json.loads(row["response_json"]), "query_id": row["query_id"], "created_at": row["created_at"]}

    def counts(self) -> dict:
        with self._connect() as db:
            return {"documents": db.execute("SELECT COUNT(*) FROM documents").fetchone()[0], "chunks": db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
                    "queries": db.execute("SELECT COUNT(*) FROM queries").fetchone()[0]}


Store = SqliteStore  # the historical name: existing imports and tests keep working


def postgres_requested(env: Mapping[str, str]) -> bool:
    return bool((env.get("EBR_DATABASE_URL") or "").strip() or (env.get("EBR_DB_HOST") or "").strip())


def open_store(path: Optional[str] = None, env: Optional[Mapping[str, str]] = None):
    """The configured store. See the module docstring for the precedence. Never creates or changes anything in a database that is not selected."""
    env = os.environ if env is None else env
    if path:
        return SqliteStore(path)
    if postgres_requested(env):
        from ebr_api import migrate, postgres_store  # lazy: the PostgreSQL driver is needed only here
        conninfo, schema = postgres_store.conninfo_from_env(env), postgres_store.schema_from_env(env)
        if (env.get("EBR_DB_AUTO_MIGRATE") or "").strip() == "1":
            migrate.apply_postgres(conninfo, schema)  # opt-in; otherwise the store waits for a separate `python -m ebr_api.migrate`
        return postgres_store.PostgresStore(conninfo, schema=schema, wait_seconds=postgres_store.wait_seconds_from_env(env))
    return SqliteStore(env.get("EBR_API_DB") or DEFAULT_DB)
