"""PostgreSQL storage with the same interface and results as ``SqliteStore`` (see ``store.STORE_INTERFACE``).

Configuration (read by ``conninfo_from_env``; nothing is hardcoded and no secret is logged or stored in the repository):

* ``EBR_DATABASE_URL``: a full ``postgresql://`` connection string, OR
* ``EBR_DB_HOST`` with ``EBR_DB_PORT`` (default 5432), ``EBR_DB_NAME`` (default ``ebr``), ``EBR_DB_USER`` (default ``ebr``) and the password
  from the FILE named by ``EBR_DB_PASSWORD_FILE`` (preferred: a mounted secret) or, failing that, ``EBR_DB_PASSWORD``.
  Components are assembled with the driver's own quoting, so special characters in a password are safe.
* ``EBR_DB_CONNECT_TIMEOUT`` (seconds, default 5), ``EBR_DB_SCHEMA`` (optional: confine all tables to one PostgreSQL schema),
  ``EBR_DB_WAIT_SECONDS`` (default 60: how long the store waits for the migrations to be complete before giving up),
  ``EBR_DB_AUTO_MIGRATE=1`` (apply pending migrations on start instead of waiting for another process to do it).

The SCHEMA IS OWNED BY THE MIGRATIONS (``ebr_api.migrate``): this store never creates or alters tables. On start it checks that every migration
is recorded (waiting up to ``EBR_DB_WAIT_SECONDS`` for a separate migration step to finish) and refuses to run against an older or drifted schema.
One short-lived connection per operation, like the SQLite store. Ids are ASCII hex with a prefix, so ordering uses the ``C`` collation to match
SQLite's byte order. Differences from SQLite that matter: ``query_id`` is a BIGINT identity column, ``add_document`` is atomic
(``ON CONFLICT DO NOTHING``), and text must not contain NUL characters (the API already refuses them).
"""

from __future__ import annotations

import contextlib
import json
from typing import Mapping, Optional

import psycopg
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

from ebr_api import migrate

__all__ = ["PostgresStore", "conninfo_from_env", "schema_from_env", "wait_seconds_from_env", "StoreConfigError"]

class StoreConfigError(ValueError):
    """The PostgreSQL configuration is incomplete or unusable. The message never contains the password."""


def conninfo_from_env(env: Mapping[str, str]) -> str:
    url = (env.get("EBR_DATABASE_URL") or "").strip()
    timeout = (env.get("EBR_DB_CONNECT_TIMEOUT") or "5").strip()
    if not timeout.isdigit() or not 1 <= int(timeout) <= 120:
        raise StoreConfigError("EBR_DB_CONNECT_TIMEOUT must be a whole number of seconds between 1 and 120")
    if url:
        if not url.startswith(("postgresql://", "postgres://")):
            raise StoreConfigError("EBR_DATABASE_URL must start with postgresql://")
        return make_conninfo(url, connect_timeout=int(timeout))
    host = (env.get("EBR_DB_HOST") or "").strip()
    if not host:
        raise StoreConfigError("set EBR_DATABASE_URL, or EBR_DB_HOST (with EBR_DB_USER, EBR_DB_NAME and a password file)")
    port = (env.get("EBR_DB_PORT") or "5432").strip()
    if not port.isdigit() or not 1 <= int(port) <= 65535:
        raise StoreConfigError("EBR_DB_PORT must be a port number")
    password_file = (env.get("EBR_DB_PASSWORD_FILE") or "").strip()
    if password_file:
        try:
            with open(password_file, encoding="utf-8") as handle:
                password = handle.read().rstrip("\r\n")
        except OSError as exc:
            raise StoreConfigError(f"cannot read EBR_DB_PASSWORD_FILE ({type(exc).__name__})") from None
    else:
        password = env.get("EBR_DB_PASSWORD") or ""
    if not password:
        raise StoreConfigError("no database password: set EBR_DB_PASSWORD_FILE (preferred) or EBR_DB_PASSWORD")
    return make_conninfo(host=host, port=int(port), dbname=(env.get("EBR_DB_NAME") or "ebr").strip(), user=(env.get("EBR_DB_USER") or "ebr").strip(),
                         password=password, connect_timeout=int(timeout))


def schema_from_env(env: Mapping[str, str]) -> Optional[str]:
    schema = (env.get("EBR_DB_SCHEMA") or "").strip()
    if schema and not migrate.SCHEMA_NAME.match(schema):
        raise StoreConfigError("EBR_DB_SCHEMA must be a plain identifier")
    return schema or None


def wait_seconds_from_env(env: Mapping[str, str]) -> float:
    value = (env.get("EBR_DB_WAIT_SECONDS") or "60").strip()
    if not value.isdigit() or int(value) > 3600:
        raise StoreConfigError("EBR_DB_WAIT_SECONDS must be a whole number of seconds up to 3600")
    return float(value)


class PostgresStore:
    backend = "postgresql"

    def __init__(self, conninfo: str, *, schema: Optional[str] = None, wait_seconds: float = 0.0) -> None:
        """``schema`` (optional) confines every table to that PostgreSQL schema. ``wait_seconds`` is how long to wait for the migrations to be
        complete (0 = check once); ``migrate.SchemaNotReady`` is raised if they are not."""
        if schema is not None and not migrate.SCHEMA_NAME.match(schema):
            raise StoreConfigError("schema must be a plain identifier")
        self._conninfo = conninfo
        self._schema = schema
        migrate.wait_until_current(conninfo, schema, wait_seconds=wait_seconds)

    def __repr__(self) -> str:  # never shows the connection string
        return f"PostgresStore(schema={self._schema!r})"

    @contextlib.contextmanager
    def _connect(self):
        with psycopg.connect(self._conninfo, row_factory=dict_row) as db:  # commits on success, rolls back on error, always closes
            if self._schema is not None:
                db.execute(f'SET search_path TO "{self._schema}"')
            yield db

    # ------------------------------------------------------------------ documents

    def add_document(self, doc: dict, chunks: list) -> bool:
        """Stores a document and its chunks atomically. Returns False (and stores nothing) when the document already exists."""
        with self._connect() as db:
            inserted = db.execute(
                "INSERT INTO documents (doc_id, source, title, visible_date, text, text_sha256, created_at) "
                "VALUES (%(doc_id)s, %(source)s, %(title)s, %(visible_date)s, %(text)s, %(text_sha256)s, %(created_at)s) "
                "ON CONFLICT (doc_id) DO NOTHING RETURNING doc_id", doc).fetchone()
            if inserted is None:
                return False
            with db.cursor() as cursor:
                cursor.executemany("INSERT INTO chunks (chunk_id, doc_id, ordinal, source, header, text) "
                                   "VALUES (%(chunk_id)s, %(doc_id)s, %(ordinal)s, %(source)s, %(header)s, %(text)s)", chunks)
            return True

    def delete_document(self, doc_id: str) -> bool:
        with self._connect() as db:
            return db.execute("DELETE FROM documents WHERE doc_id = %s", (doc_id,)).rowcount > 0

    def documents(self) -> list:
        with self._connect() as db:
            return list(db.execute(
                "SELECT d.doc_id, d.source, d.title, d.visible_date, d.text_sha256, d.created_at, "
                "(SELECT COUNT(*) FROM chunks c WHERE c.doc_id = d.doc_id)::int AS chunks FROM documents d ORDER BY d.doc_id COLLATE \"C\"").fetchall())

    def document(self, doc_id: str) -> Optional[dict]:
        with self._connect() as db:
            return db.execute("SELECT doc_id, source, title, visible_date, text_sha256, created_at FROM documents WHERE doc_id = %s", (doc_id,)).fetchone()

    def public_chunks(self) -> list:
        """The public chunk records the index takes (exactly ``chunk_id, doc_id, source, header, text``), sorted by id."""
        with self._connect() as db:
            return list(db.execute("SELECT chunk_id, doc_id, source, header, text FROM chunks ORDER BY chunk_id COLLATE \"C\"").fetchall())

    def titles(self) -> dict:
        with self._connect() as db:
            return {r["doc_id"]: r["title"] for r in db.execute("SELECT doc_id, title FROM documents").fetchall()}

    # ------------------------------------------------------------------ queries

    def add_query(self, created_at: str, record: dict) -> int:
        with self._connect() as db:
            row = db.execute(
                "INSERT INTO queries (created_at, question, policy, corpus_version, model_config, response_type, abstention_category, response_json) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING query_id",
                (created_at, record["question"], record["policy"], record["corpus_version"], json.dumps(record["model"], sort_keys=True),
                 record["response_type"], (record.get("abstention") or {}).get("category"), json.dumps(record, sort_keys=True))).fetchone()
            return int(row["query_id"])

    def query(self, query_id: int) -> Optional[dict]:
        with self._connect() as db:
            row = db.execute("SELECT query_id, created_at, response_json FROM queries WHERE query_id = %s", (query_id,)).fetchone()
            if row is None:
                return None
            return {**json.loads(row["response_json"]), "query_id": int(row["query_id"]), "created_at": row["created_at"]}

    def counts(self) -> dict:
        with self._connect() as db:
            row = db.execute("SELECT (SELECT COUNT(*) FROM documents)::int AS documents, (SELECT COUNT(*) FROM chunks)::int AS chunks, "
                             "(SELECT COUNT(*) FROM queries)::int AS queries").fetchone()
            return {"documents": row["documents"], "chunks": row["chunks"], "queries": row["queries"]}
