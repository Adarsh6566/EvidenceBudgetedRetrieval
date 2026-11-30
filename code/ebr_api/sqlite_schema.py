"""The SQLite schema of the multi-user layer, and the one-way upgrade of a database made by an earlier version (local development only).

``user_version`` records the schema:  0 with no tables = a new file;  0 with the three original tables = the unversioned layout of the first stores
(adopted as version 2, the PostgreSQL migrations 0001-0002);  5 = this layout (the PostgreSQL migrations 0001-0005). There is no step between 2 and 5:
SQLite cannot add constraints or change primary keys in place, so the upgrade rebuilds the tables inside ONE ``BEGIN IMMEDIATE`` transaction and
verifies row counts and foreign keys before it commits. Before anything is touched a consistent copy of the file is written next to it
(``<file>.pre-v5-<UTC time>``, made with SQLite's own backup API); if that copy cannot be made or fails its integrity check, the upgrade does not run.

A new database is created directly at the latest layout, and a test asserts that a fresh file and an upgraded file have identical schemas.
Everything that existed before workspaces belongs to the reserved LEGACY workspace; in local, single-user mode the application keeps using it.
"""

from __future__ import annotations

import datetime
import json
import os
import sqlite3
from typing import Iterable, List, Optional

from ebr_api import ids

__all__ = ["LATEST_VERSION", "ADOPTED_VERSION", "FRESH_STATEMENTS", "ensure_schema", "SchemaTooNew", "UpgradeError", "source_doc_ids"]

LATEST_VERSION = 5
ADOPTED_VERSION = 2
LEGACY = ids.LEGACY_WORKSPACE_ID


class SchemaTooNew(RuntimeError):
    """The database file was written by a newer version of this program."""


class UpgradeError(RuntimeError):
    """The upgrade could not run safely. The database is unchanged; the message says why."""


def source_doc_ids(record: dict) -> List[str]:
    """The documents a stored query record used: every ``doc_id`` in ``citations`` and ``evidence_considered`` (valid ids only, sorted, unique)."""
    found = set()
    if isinstance(record, dict):
        for key in ("citations", "evidence_considered"):
            entries = record.get(key)
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, dict) and ids.DOC_ID_RE.match(entry.get("doc_id") if isinstance(entry.get("doc_id"), str) else ""):
                        found.add(entry["doc_id"])
    return sorted(found)


def _ws(column: str = "workspace_id") -> str:
    return f"CHECK ({ids.sqlite_check(column, 'w')})"


FRESH_STATEMENTS = (
    f"""CREATE TABLE users (
    user_id TEXT PRIMARY KEY CHECK ({ids.sqlite_check('user_id', 'u')}),
    email TEXT NOT NULL CHECK (email = lower(email) AND length(email) BETWEEN 3 AND 254),
    display_name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'admin')),
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    failed_logins INTEGER NOT NULL DEFAULT 0 CHECK (failed_logins >= 0),
    locked_until TEXT, last_login_at TEXT, created_at TEXT NOT NULL)""",
    "CREATE UNIQUE INDEX users_email_key ON users (email)",
    f"""CREATE TABLE workspaces (
    workspace_id TEXT PRIMARY KEY {_ws()},
    owner_user_id TEXT UNIQUE REFERENCES users (user_id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('personal', 'legacy')),
    created_at TEXT NOT NULL,
    CHECK (kind = 'legacy' OR owner_user_id IS NOT NULL),
    CHECK (kind <> 'legacy' OR workspace_id = '{LEGACY}'))""",
    """CREATE TABLE sessions (
    token_hash TEXT PRIMARY KEY CHECK (length(token_hash) = 64 AND token_hash NOT GLOB '*[^0-9a-f]*'),
    user_id TEXT NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    created_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, expires_at TEXT NOT NULL)""",
    "CREATE INDEX sessions_user_idx ON sessions (user_id)",
    """CREATE TABLE invites (
    invite_id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE CHECK (length(token_hash) = 64 AND token_hash NOT GLOB '*[^0-9a-f]*'),
    purpose TEXT NOT NULL DEFAULT 'invite' CHECK (purpose IN ('invite', 'reset')),
    email TEXT NOT NULL CHECK (email = lower(email)),
    role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'admin')),
    created_by TEXT REFERENCES users (user_id) ON DELETE SET NULL,
    created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
    used_at TEXT, used_by TEXT REFERENCES users (user_id) ON DELETE SET NULL)""",
    """CREATE TABLE audit_log (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL, event TEXT NOT NULL, user_id TEXT, workspace_id TEXT, ip TEXT, detail TEXT NOT NULL DEFAULT '')""",
    f"""CREATE TABLE documents (
    workspace_id TEXT NOT NULL {_ws()} REFERENCES workspaces (workspace_id) ON DELETE CASCADE,
    doc_id TEXT NOT NULL, source TEXT NOT NULL, title TEXT NOT NULL, visible_date TEXT NOT NULL,
    text TEXT NOT NULL, text_sha256 TEXT NOT NULL, created_at TEXT NOT NULL,
    PRIMARY KEY (workspace_id, doc_id))""",
    f"""CREATE TABLE chunks (
    workspace_id TEXT NOT NULL {_ws()} REFERENCES workspaces (workspace_id) ON DELETE CASCADE,
    chunk_id TEXT NOT NULL, doc_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
    source TEXT NOT NULL, header TEXT NOT NULL, text TEXT NOT NULL,
    PRIMARY KEY (workspace_id, chunk_id),
    FOREIGN KEY (workspace_id, doc_id) REFERENCES documents (workspace_id, doc_id) ON DELETE CASCADE)""",
    "CREATE INDEX chunks_workspace_doc_idx ON chunks (workspace_id, doc_id)",
    f"""CREATE TABLE queries (
    query_id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_id TEXT NOT NULL {_ws()} REFERENCES workspaces (workspace_id) ON DELETE CASCADE,
    user_id TEXT REFERENCES users (user_id) ON DELETE SET NULL,
    created_at TEXT NOT NULL, question TEXT NOT NULL, policy TEXT NOT NULL, corpus_version TEXT NOT NULL, model_config TEXT NOT NULL,
    response_type TEXT NOT NULL, abstention_category TEXT, response_json TEXT NOT NULL,
    UNIQUE (workspace_id, query_id))""",
    "CREATE INDEX queries_workspace_created_idx ON queries (workspace_id, created_at)",
    # No foreign key to documents: doc_id is a recorded reference, so deleting a document keeps the knowledge of which answers used it.
    f"""CREATE TABLE query_sources (
    workspace_id TEXT NOT NULL {_ws()} REFERENCES workspaces (workspace_id) ON DELETE CASCADE,
    query_id INTEGER NOT NULL,
    doc_id TEXT NOT NULL CHECK (length(doc_id) = 14 AND substr(doc_id, 1, 2) = 'd_' AND substr(doc_id, 3) NOT GLOB '*[^0-9a-f]*'),
    PRIMARY KEY (workspace_id, query_id, doc_id),
    FOREIGN KEY (workspace_id, query_id) REFERENCES queries (workspace_id, query_id) ON DELETE CASCADE)""",
    "CREATE INDEX query_sources_doc_idx ON query_sources (workspace_id, doc_id)",
)
LEGACY_ROW = ("INSERT INTO workspaces (workspace_id, owner_user_id, kind, created_at) VALUES (?, NULL, 'legacy', '1970-01-01T00:00:00+00:00')", (LEGACY,))


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def _user_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _utc_stamp() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def backup_before_upgrade(path: str) -> str:
    """A verified copy of ``path`` made with the SQLite backup API. Returns its path; raises ``UpgradeError`` if it cannot be made or does not verify."""
    destination = f"{path}.pre-v{LATEST_VERSION}-{_utc_stamp()}"
    n = 1
    while os.path.exists(destination):
        n += 1
        destination = f"{path}.pre-v{LATEST_VERSION}-{_utc_stamp()}-{n}"
    source = copy = None
    try:
        source = sqlite3.connect(path)
        copy = sqlite3.connect(destination)
        source.backup(copy)
        if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise UpgradeError("the pre-upgrade copy failed its integrity check")
        for table in ("documents", "chunks", "queries"):
            if source.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] != copy.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]:
                raise UpgradeError("the pre-upgrade copy has different row counts")
    except (sqlite3.Error, OSError) as exc:
        raise UpgradeError(f"cannot make the safety copy before upgrading ({type(exc).__name__}); the database was not changed") from None
    finally:
        for handle in (copy, source):
            if handle is not None:
                handle.close()
    return destination


def _create_fresh(conn: sqlite3.Connection) -> None:
    for statement in FRESH_STATEMENTS:
        conn.execute(statement)
    conn.execute(*LEGACY_ROW)


def _rows(conn: sqlite3.Connection, sql: str) -> Iterable[tuple]:
    return conn.execute(sql).fetchall()


def _upgrade_adopted_to_latest(conn: sqlite3.Connection) -> None:
    """Runs inside the caller's BEGIN IMMEDIATE with foreign keys off. Renames the three original tables, creates the new layout, copies, verifies."""
    old_seq_row = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'queries'").fetchone() if _table_exists(conn, "sqlite_sequence") else None
    old_seq = int(old_seq_row[0]) if old_seq_row else 0
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("documents", "chunks", "queries")}
    for table in ("chunks", "queries", "documents"):
        conn.execute(f"ALTER TABLE {table} RENAME TO {table}_old")
    _create_fresh(conn)
    conn.execute("INSERT INTO documents (workspace_id, doc_id, source, title, visible_date, text, text_sha256, created_at) "
                 "SELECT ?, doc_id, source, title, visible_date, text, text_sha256, created_at FROM documents_old", (LEGACY,))
    conn.execute("INSERT INTO chunks (workspace_id, chunk_id, doc_id, ordinal, source, header, text) "
                 "SELECT ?, chunk_id, doc_id, ordinal, source, header, text FROM chunks_old", (LEGACY,))
    conn.execute("INSERT INTO queries (query_id, workspace_id, user_id, created_at, question, policy, corpus_version, model_config, response_type, abstention_category, response_json) "
                 "SELECT query_id, ?, NULL, created_at, question, policy, corpus_version, model_config, response_type, abstention_category, response_json FROM queries_old", (LEGACY,))
    for query_id, response_json in conn.execute("SELECT query_id, response_json FROM queries").fetchall():
        try:
            record = json.loads(response_json)
        except (TypeError, ValueError):
            continue
        for doc_id in source_doc_ids(record):
            conn.execute("INSERT OR IGNORE INTO query_sources (workspace_id, query_id, doc_id) VALUES (?, ?, ?)", (LEGACY, query_id, doc_id))
    top = conn.execute("SELECT COALESCE(MAX(query_id), 0) FROM queries").fetchone()[0]
    conn.execute("DELETE FROM sqlite_sequence WHERE name = 'queries'")  # keep ids from being reused after the rebuild
    conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('queries', ?)", (max(old_seq, int(top)),))
    for table in ("chunks", "queries", "documents"):
        conn.execute(f"DROP TABLE {table}_old")
    for table, expected in counts.items():
        if conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] != expected:
            raise UpgradeError(f"row count of {table} changed during the upgrade")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise UpgradeError("the upgraded data violates a foreign key")
    conn.execute(f"PRAGMA user_version = {LATEST_VERSION}")


def ensure_schema(path: str) -> Optional[str]:
    """Brings the database at ``path`` (a file, or ``:memory:``) to the latest layout. Returns the path of the safety copy if an upgrade ran, else None."""
    conn = sqlite3.connect(path, isolation_level=None, timeout=30)
    try:
        version = _user_version(conn)
        if version == LATEST_VERSION:
            return None
        if version > LATEST_VERSION:
            raise SchemaTooNew(f"this database has schema version {version}; this program understands up to {LATEST_VERSION}")
        has_tables = _table_exists(conn, "documents")
        if version == 0 and not has_tables:
            conn.execute("BEGIN IMMEDIATE")
            try:
                if _user_version(conn) == 0 and not _table_exists(conn, "documents"):  # another process may have created it while we waited for the lock
                    _create_fresh(conn)
                    conn.execute(f"PRAGMA user_version = {LATEST_VERSION}")
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            return None
        if version not in (0, ADOPTED_VERSION):
            raise UpgradeError(f"unexpected schema version {version}")
        copy = backup_before_upgrade(path) if path != ":memory:" else None
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN IMMEDIATE")
        try:
            if _user_version(conn) == LATEST_VERSION:  # upgraded by another process while we waited
                conn.execute("COMMIT")
                return None
            _upgrade_adopted_to_latest(conn)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.execute("PRAGMA foreign_keys = ON")
        return copy
    finally:
        conn.close()
