"""Storage for the API: ingested documents, their public chunks, and every query with its full traceability record, all scoped to a WORKSPACE.

Two interchangeable backends implement the same interface (``STORE_INTERFACE`` plus ``WORKSPACE_METHODS``):

* ``SqliteStore`` (this module): the default for local development, a single file, one connection per operation.
* ``PostgresStore`` (``ebr_api.postgres_store``): selected only by configuration, imported lazily so the PostgreSQL driver is never needed
  for SQLite use.

WORKSPACE SCOPING. Every method that touches documents, chunks or queries takes a REQUIRED keyword-only ``workspace_id`` (no default: leaving it out is a
``TypeError``), validates it against ``ebr_api.ids``, and puts it in the WHERE clause or the inserted row. Public ids (``d_...``, ``c_...``) are unique only
within a workspace; a query id is global but is always read together with its workspace, so another workspace's id behaves exactly like a missing one.
Three methods are administrative and take no workspace: ``purge_workspace``, ``prune_all_queries`` and ``global_counts`` (a test pins the list, and a
static check requires every other statement that touches these tables to mention ``workspace_id``).

QUERY HISTORY RETENTION is 30 days (``QUERY_RETENTION_DAYS``). It is enforced on READ (an older record is invisible at once, whether or not it has been deleted
yet) and by deletion (``add_query`` removes the workspace's expired records; ``prune_queries`` / ``prune_all_queries`` do it on demand). Each stored query lists
the documents it used in ``query_sources`` (derived from the record itself, citations plus evidence considered), which has no link to ``documents``: deleting a
document keeps that knowledge, so the answers that used it can still be found and removed (``delete_queries_citing``).

``open_store`` chooses the backend. Precedence: an explicit ``path`` argument (always SQLite) > ``EBR_DATABASE_URL`` or ``EBR_DB_HOST``
(PostgreSQL) > ``EBR_API_DB`` (SQLite file) > the default SQLite file. No data is ever migrated or copied between backends here.
"""

from __future__ import annotations

import contextlib
import datetime
import json
import os
import sqlite3
from typing import Callable, Mapping, Optional

from ebr_api import ids, sqlite_schema

__all__ = ["Store", "SqliteStore", "open_store", "STORE_INTERFACE", "WORKSPACE_METHODS", "ADMIN_METHODS", "AUTH_METHODS", "DEFAULT_DB", "postgres_requested",
           "QUERY_RETENTION_DAYS", "UnknownWorkspace", "DuplicateEmail", "InvalidInvite", "source_doc_ids", "normalise_email"]

DEFAULT_DB = os.path.join("data", "app", "ebr_api.sqlite3")  # data/ is git-ignored
QUERY_RETENTION_DAYS = 30
source_doc_ids = sqlite_schema.source_doc_ids

# The nine methods the service (and the tests that compare backends) rely on, with the same signatures and results in every backend.
STORE_INTERFACE = ("add_document", "delete_document", "documents", "document", "public_chunks", "titles", "add_query", "query", "counts")
# Added with workspaces: query history management, scoped to one workspace.
WORKSPACE_METHODS = ("queries", "delete_query", "clear_queries", "delete_queries_citing", "prune_queries")
# The only methods without a workspace argument: they act across workspaces and are reachable from the admin tooling only.
ADMIN_METHODS = ("purge_workspace", "prune_all_queries", "global_counts")
# Accounts, sessions, invitations, lockout and the audit log. They never touch documents, chunks or queries directly (a purge reaches them only through the
# database's cascade).
AUTH_METHODS = ("create_user_with_workspace", "user_by_id", "user_by_email", "purge_user", "create_session", "session_principal", "delete_session", "delete_user_sessions",
                "purge_expired_sessions", "existing_workspaces", "create_invite", "invite_email", "accept_invite", "accept_reset", "list_invites", "revoke_invite", "record_login_failure", "set_lock",
                "record_login_success", "set_password", "set_user_active", "list_users", "audit", "list_audit")


class UnknownWorkspace(LookupError):
    """The workspace does not exist. (Raised before anything is written.)"""


class DuplicateEmail(ValueError):
    """An account with this e-mail address already exists."""


class InvalidInvite(ValueError):
    """The invitation or reset link is unknown, expired, already used or of the wrong kind. Deliberately one error: the caller must not learn which."""


def normalise_email(email: str) -> str:
    if not isinstance(email, str) or not 3 <= len(email.strip()) <= 254 or "@" not in email or any(c.isspace() for c in email.strip()):
        raise ValueError("email must be a plain address of 3 to 254 characters")
    return email.strip().lower()


def utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def cutoff_text(now: datetime.datetime) -> str:
    """Records created at or before this instant have expired. Same format as ``created_at`` (ISO, UTC, whole seconds), so text comparison orders correctly."""
    return (now - datetime.timedelta(days=QUERY_RETENTION_DAYS)).astimezone(datetime.timezone.utc).isoformat(timespec="seconds")


def check_limit(limit: int) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
        raise ValueError("limit must be an integer between 1 and 200")
    return limit


class SqliteStore:
    backend = "sqlite"

    def __init__(self, path: str, *, now: Callable[[], datetime.datetime] = utc_now) -> None:
        self.path = path
        self._now = now
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.upgrade_copy = sqlite_schema.ensure_schema(path)  # None unless an older file was upgraded (then: the path of the safety copy)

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

    @staticmethod
    def _require_workspace(db, workspace_id: str) -> str:
        ids.check_workspace_id(workspace_id)
        if db.execute("SELECT 1 FROM workspaces WHERE workspace_id = ?", (workspace_id,)).fetchone() is None:
            raise UnknownWorkspace("no such workspace")
        return workspace_id

    # ------------------------------------------------------------------ documents

    def add_document(self, doc: dict, chunks: list, *, workspace_id: str) -> bool:
        """Stores a document and its chunks in the workspace. Returns False (and stores nothing) when the workspace already has the document."""
        with self._connect() as db:
            self._require_workspace(db, workspace_id)
            inserted = db.execute("INSERT INTO documents (workspace_id, doc_id, source, title, visible_date, text, text_sha256, created_at) "
                                  "VALUES (:workspace_id, :doc_id, :source, :title, :visible_date, :text, :text_sha256, :created_at) "
                                  "ON CONFLICT (workspace_id, doc_id) DO NOTHING", {**doc, "workspace_id": workspace_id}).rowcount  # atomic: two writers cannot both pass a check
            if not inserted:
                return False
            db.executemany("INSERT INTO chunks (workspace_id, chunk_id, doc_id, ordinal, source, header, text) "
                           "VALUES (:workspace_id, :chunk_id, :doc_id, :ordinal, :source, :header, :text)", [{**c, "workspace_id": workspace_id} for c in chunks])
            return True

    def delete_document(self, doc_id: str, *, workspace_id: str, purge_history: bool = False) -> bool:
        """Deletes the document and its chunks. With ``purge_history`` the stored answers that used it are deleted in the same transaction."""
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            if purge_history:
                db.execute("DELETE FROM queries WHERE workspace_id = ? AND query_id IN (SELECT query_id FROM query_sources WHERE workspace_id = ? AND doc_id = ?)",
                           (workspace_id, workspace_id, doc_id))
            return db.execute("DELETE FROM documents WHERE workspace_id = ? AND doc_id = ?", (workspace_id, doc_id)).rowcount > 0

    def documents(self, *, workspace_id: str) -> list:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return [dict(r) for r in db.execute(
                "SELECT d.doc_id, d.source, d.title, d.visible_date, d.text_sha256, d.created_at, "
                "(SELECT COUNT(*) FROM chunks c WHERE c.workspace_id = d.workspace_id AND c.doc_id = d.doc_id) AS chunks "
                "FROM documents d WHERE d.workspace_id = ? ORDER BY d.doc_id", (workspace_id,))]

    def document(self, doc_id: str, *, workspace_id: str) -> Optional[dict]:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            row = db.execute("SELECT doc_id, source, title, visible_date, text_sha256, created_at FROM documents WHERE workspace_id = ? AND doc_id = ?",
                             (workspace_id, doc_id)).fetchone()
            return dict(row) if row else None

    def public_chunks(self, *, workspace_id: str) -> list:
        """The public chunk records the index takes (exactly ``chunk_id, doc_id, source, header, text``), sorted by id."""
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return [dict(r) for r in db.execute("SELECT chunk_id, doc_id, source, header, text FROM chunks WHERE workspace_id = ? ORDER BY chunk_id", (workspace_id,))]

    def titles(self, *, workspace_id: str) -> dict:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return {r["doc_id"]: r["title"] for r in db.execute("SELECT doc_id, title FROM documents WHERE workspace_id = ?", (workspace_id,))}

    # ------------------------------------------------------------------ queries

    def add_query(self, created_at: str, record: dict, *, workspace_id: str, user_id: Optional[str]) -> int:
        if user_id is not None:
            ids.check_user_id(user_id)
        with self._connect() as db:
            self._require_workspace(db, workspace_id)
            db.execute("DELETE FROM queries WHERE workspace_id = ? AND created_at <= ?", (workspace_id, cutoff_text(self._now())))  # expired records go as new ones arrive
            cursor = db.execute(
                "INSERT INTO queries (workspace_id, user_id, created_at, question, policy, corpus_version, model_config, response_type, abstention_category, response_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (workspace_id, user_id, created_at, record["question"], record["policy"], record["corpus_version"], json.dumps(record["model"], sort_keys=True),
                 record["response_type"], (record.get("abstention") or {}).get("category"), json.dumps(record, sort_keys=True)))
            db.executemany("INSERT OR IGNORE INTO query_sources (workspace_id, query_id, doc_id) VALUES (?, ?, ?)",
                           [(workspace_id, cursor.lastrowid, doc_id) for doc_id in source_doc_ids(record)])
            return cursor.lastrowid

    def query(self, query_id: int, *, workspace_id: str) -> Optional[dict]:
        """The stored record, or None if it does not exist IN THIS WORKSPACE or is older than the retention period."""
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            row = db.execute("SELECT query_id, created_at, response_json FROM queries WHERE workspace_id = ? AND query_id = ? AND created_at > ?",
                             (workspace_id, query_id, cutoff_text(self._now()))).fetchone()
            if row is None:
                return None
            return {**json.loads(row["response_json"]), "query_id": row["query_id"], "created_at": row["created_at"]}

    def queries(self, *, workspace_id: str, limit: int = 50, before: Optional[int] = None) -> list:
        """The workspace's live query history, newest first: ``query_id, created_at, question, policy, response_type, abstention_category``."""
        ids.check_workspace_id(workspace_id)
        check_limit(limit)
        with self._connect() as db:
            rows = db.execute(
                "SELECT query_id, created_at, question, policy, response_type, abstention_category FROM queries "
                "WHERE workspace_id = ? AND created_at > ? AND (? IS NULL OR query_id < ?) ORDER BY query_id DESC LIMIT ?",
                (workspace_id, cutoff_text(self._now()), before, before, limit))
            return [dict(r) for r in rows]

    def delete_query(self, query_id: int, *, workspace_id: str) -> bool:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return db.execute("DELETE FROM queries WHERE workspace_id = ? AND query_id = ?", (workspace_id, query_id)).rowcount > 0

    def clear_queries(self, *, workspace_id: str) -> int:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return db.execute("DELETE FROM queries WHERE workspace_id = ?", (workspace_id,)).rowcount

    def delete_queries_citing(self, doc_id: str, *, workspace_id: str) -> int:
        """Deletes the workspace's stored answers that used the document (by ``query_sources``), whether or not the document still exists."""
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return db.execute("DELETE FROM queries WHERE workspace_id = ? AND query_id IN (SELECT query_id FROM query_sources WHERE workspace_id = ? AND doc_id = ?)",
                              (workspace_id, workspace_id, doc_id)).rowcount

    def prune_queries(self, *, workspace_id: str) -> int:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return db.execute("DELETE FROM queries WHERE workspace_id = ? AND created_at <= ?", (workspace_id, cutoff_text(self._now()))).rowcount

    def counts(self, *, workspace_id: str) -> dict:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return {"documents": db.execute("SELECT COUNT(*) FROM documents WHERE workspace_id = ?", (workspace_id,)).fetchone()[0],
                    "chunks": db.execute("SELECT COUNT(*) FROM chunks WHERE workspace_id = ?", (workspace_id,)).fetchone()[0],
                    "queries": db.execute("SELECT COUNT(*) FROM queries WHERE workspace_id = ? AND created_at > ?", (workspace_id, cutoff_text(self._now()))).fetchone()[0]}

    # ------------------------------------------------------------------ accounts

    def create_user_with_workspace(self, *, email: str, password_hash: str, created_at: str, display_name: str = "", role: str = "member", adopt_legacy: bool = False) -> dict:
        """Creates the account and its private personal workspace in one transaction. Returns ``{user_id, workspace_id}``.
        ``adopt_legacy`` makes the reserved legacy workspace (everything that existed before workspaces) the new account's workspace instead; it works once."""
        email = normalise_email(email)
        user_id, workspace_id = ids.new_user_id(), (ids.LEGACY_WORKSPACE_ID if adopt_legacy else ids.new_workspace_id())
        with self._connect() as db:
            try:
                db.execute("INSERT INTO users (user_id, email, display_name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                           (user_id, email, display_name, role, password_hash, created_at))
            except sqlite3.IntegrityError as exc:
                if "users.email" in str(exc):
                    raise DuplicateEmail("an account with this e-mail address already exists") from None
                raise
            if adopt_legacy:
                if db.execute("UPDATE workspaces SET owner_user_id = ?, kind = 'personal' WHERE workspace_id = ? AND kind = 'legacy' AND owner_user_id IS NULL", (user_id, workspace_id)).rowcount != 1:
                    raise ValueError("the legacy workspace does not exist or already has an owner")
            else:
                db.execute("INSERT INTO workspaces (workspace_id, owner_user_id, kind, created_at) VALUES (?, ?, 'personal', ?)", (workspace_id, user_id, created_at))
        return {"user_id": user_id, "workspace_id": workspace_id}

    _USER_COLUMNS = ("SELECT u.user_id, u.email, u.display_name, u.role, u.password_hash, u.is_active, u.failed_logins, u.locked_until, u.last_login_at, "
                     "u.created_at, w.workspace_id FROM users u JOIN workspaces w ON w.owner_user_id = u.user_id ")

    @staticmethod
    def _user(row) -> Optional[dict]:
        return None if row is None else {**dict(row), "is_active": bool(row["is_active"])}

    def user_by_id(self, user_id: str) -> Optional[dict]:
        ids.check_user_id(user_id)
        with self._connect() as db:
            return self._user(db.execute(self._USER_COLUMNS + "WHERE u.user_id = ?", (user_id,)).fetchone())

    def user_by_email(self, email: str) -> Optional[dict]:
        email = normalise_email(email)
        with self._connect() as db:
            return self._user(db.execute(self._USER_COLUMNS + "WHERE u.email = ?", (email,)).fetchone())

    def purge_user(self, user_id: str) -> dict:
        """Deletes the account, the invitations that name its e-mail address or that it used, and (by cascade) its personal workspace, everything in it and its sessions."""
        ids.check_user_id(user_id)
        with self._connect() as db:
            row = db.execute("SELECT workspace_id FROM workspaces WHERE owner_user_id = ?", (user_id,)).fetchone()
            if row is None and db.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,)).fetchone() is None:
                return {"user": 0, "workspace_id": None}
            workspace_id = row["workspace_id"] if row else None
            email = db.execute("SELECT email FROM users WHERE user_id = ?", (user_id,)).fetchone()
            db.execute("DELETE FROM invites WHERE used_by = ? OR (? IS NOT NULL AND email = ?)", (user_id, email[0] if email else None, email[0] if email else None))
            removed = {"user": db.execute("DELETE FROM users WHERE user_id = ?", (user_id,)).rowcount, "workspace_id": workspace_id}
            return removed

    # ------------------------------------------------------------------ sessions, invitations, lockout, audit

    def create_session(self, *, token_hash: str, user_id: str, created_at: str, expires_at: str) -> None:
        ids.check_user_id(user_id)
        with self._connect() as db:
            db.execute("INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at, expires_at) VALUES (?, ?, ?, ?, ?)", (token_hash, user_id, created_at, created_at, expires_at))

    def session_principal(self, token_hash: str, *, now: str, idle_cutoff: str, touch_before: str) -> Optional[dict]:
        """The account behind a live session, or None: unknown, past its absolute expiry, idle too long, or the account is deactivated. Refreshes ``last_seen_at`` when stale."""
        with self._connect() as db:
            row = db.execute("SELECT s.user_id, s.last_seen_at, s.expires_at, u.email, u.display_name, u.role, w.workspace_id FROM sessions s "
                             "JOIN users u ON u.user_id = s.user_id JOIN workspaces w ON w.owner_user_id = u.user_id "
                             "WHERE s.token_hash = ? AND s.expires_at > ? AND s.last_seen_at > ? AND u.is_active = 1", (token_hash, now, idle_cutoff)).fetchone()
            if row is None:
                return None
            if row["last_seen_at"] < touch_before:
                db.execute("UPDATE sessions SET last_seen_at = ? WHERE token_hash = ?", (now, token_hash))
            return dict(row)

    def delete_session(self, token_hash: str) -> bool:
        with self._connect() as db:
            return db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,)).rowcount > 0

    def delete_user_sessions(self, user_id: str, *, except_hash: Optional[str] = None) -> int:
        ids.check_user_id(user_id)
        with self._connect() as db:
            return db.execute("DELETE FROM sessions WHERE user_id = ? AND (? IS NULL OR token_hash <> ?)", (user_id, except_hash, except_hash)).rowcount

    def purge_expired_sessions(self, *, now: str, idle_cutoff: str) -> int:
        with self._connect() as db:
            return db.execute("DELETE FROM sessions WHERE expires_at <= ? OR last_seen_at <= ?", (now, idle_cutoff)).rowcount

    def existing_workspaces(self, workspace_ids) -> set:
        """Which of these workspace ids still exist (the running server uses it to drop the runtime of a workspace an administrator has purged)."""
        found = set()
        wanted = [ids.check_workspace_id(w) for w in workspace_ids]
        with self._connect() as db:
            for start in range(0, len(wanted), 400):
                batch = wanted[start:start + 400]
                found.update(r[0] for r in db.execute(f"SELECT workspace_id FROM workspaces WHERE workspace_id IN ({','.join('?' * len(batch))})", batch))
        return found

    def create_invite(self, *, invite_id: str, token_hash: str, purpose: str, email: str, role: str, created_by: Optional[str], created_at: str, expires_at: str) -> None:
        email = normalise_email(email)
        with self._connect() as db:
            exists = db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone() is not None
            if purpose == "invite" and exists:
                raise DuplicateEmail("an account with this e-mail address already exists")
            if purpose == "reset" and not exists:
                raise ValueError("no account has this e-mail address")
            db.execute("INSERT INTO invites (invite_id, token_hash, purpose, email, role, created_by, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (invite_id, token_hash, purpose, email, role, created_by, created_at, expires_at))

    def invite_email(self, token_hash: str, now: str) -> Optional[str]:
        """The address a valid, unused, unexpired INVITATION is for (read-only; nothing is consumed), or None."""
        with self._connect() as db:
            row = db.execute("SELECT email FROM invites WHERE token_hash = ? AND purpose = 'invite' AND used_at IS NULL AND expires_at > ?", (token_hash, now)).fetchone()
            return row["email"] if row else None

    def accept_invite(self, *, token_hash: str, now: str, password_hash: str, display_name: str = "") -> dict:
        """In ONE transaction: consume a valid, unused, unexpired invitation and create the account and its workspace from it. A failure of any part consumes nothing."""
        with self._connect() as db:
            invite = db.execute("SELECT invite_id, email, role FROM invites WHERE token_hash = ? AND purpose = 'invite' AND used_at IS NULL AND expires_at > ?", (token_hash, now)).fetchone()
            if invite is None or db.execute("UPDATE invites SET used_at = ? WHERE invite_id = ? AND used_at IS NULL", (now, invite["invite_id"])).rowcount != 1:
                raise InvalidInvite("this invitation is not valid")
            user_id, workspace_id = ids.new_user_id(), ids.new_workspace_id()
            try:
                db.execute("INSERT INTO users (user_id, email, display_name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                           (user_id, invite["email"], display_name, invite["role"], password_hash, now))
            except sqlite3.IntegrityError:
                raise DuplicateEmail("an account with this e-mail address already exists") from None
            db.execute("INSERT INTO workspaces (workspace_id, owner_user_id, kind, created_at) VALUES (?, ?, 'personal', ?)", (workspace_id, user_id, now))
            db.execute("UPDATE invites SET used_by = ? WHERE invite_id = ?", (user_id, invite["invite_id"]))
            return {"user_id": user_id, "workspace_id": workspace_id, "email": invite["email"], "role": invite["role"]}

    def accept_reset(self, *, token_hash: str, now: str, password_hash: str) -> dict:
        """In ONE transaction: consume a reset invitation, set the new password, clear the lockout and end every session of the account."""
        with self._connect() as db:
            invite = db.execute("SELECT invite_id, email FROM invites WHERE token_hash = ? AND purpose = 'reset' AND used_at IS NULL AND expires_at > ?", (token_hash, now)).fetchone()
            if invite is None or db.execute("UPDATE invites SET used_at = ? WHERE invite_id = ? AND used_at IS NULL", (now, invite["invite_id"])).rowcount != 1:
                raise InvalidInvite("this link is not valid")
            user = db.execute("SELECT user_id FROM users WHERE email = ?", (invite["email"],)).fetchone()
            if user is None:
                raise InvalidInvite("this link is not valid")
            db.execute("UPDATE users SET password_hash = ?, failed_logins = 0, locked_until = NULL WHERE user_id = ?", (password_hash, user["user_id"]))
            db.execute("DELETE FROM sessions WHERE user_id = ?", (user["user_id"],))
            db.execute("UPDATE invites SET used_by = ? WHERE invite_id = ?", (user["user_id"], invite["invite_id"]))
            return {"user_id": user["user_id"], "email": invite["email"]}

    def list_invites(self) -> list:
        with self._connect() as db:
            return [dict(r) for r in db.execute("SELECT invite_id, purpose, email, role, created_by, created_at, expires_at, used_at FROM invites ORDER BY created_at DESC, invite_id")]

    def revoke_invite(self, invite_id: str) -> bool:
        with self._connect() as db:
            return db.execute("DELETE FROM invites WHERE invite_id = ? AND used_at IS NULL", (invite_id,)).rowcount > 0

    def record_login_failure(self, user_id: str) -> int:
        """Counts one more consecutive failure and returns the new count."""
        ids.check_user_id(user_id)
        with self._connect() as db:
            db.execute("UPDATE users SET failed_logins = failed_logins + 1 WHERE user_id = ?", (user_id,))
            row = db.execute("SELECT failed_logins FROM users WHERE user_id = ?", (user_id,)).fetchone()
            return int(row[0]) if row else 0

    def set_lock(self, user_id: str, locked_until: Optional[str], reset_failures: bool = False) -> None:
        ids.check_user_id(user_id)
        with self._connect() as db:
            db.execute("UPDATE users SET locked_until = ?, failed_logins = CASE WHEN ? THEN 0 ELSE failed_logins END WHERE user_id = ?", (locked_until, 1 if reset_failures else 0, user_id))

    def record_login_success(self, user_id: str, now: str) -> None:
        ids.check_user_id(user_id)
        with self._connect() as db:
            db.execute("UPDATE users SET failed_logins = 0, locked_until = NULL, last_login_at = ? WHERE user_id = ?", (now, user_id))

    def set_password(self, user_id: str, password_hash: str) -> None:
        ids.check_user_id(user_id)
        with self._connect() as db:
            db.execute("UPDATE users SET password_hash = ?, failed_logins = 0, locked_until = NULL WHERE user_id = ?", (password_hash, user_id))

    def set_user_active(self, user_id: str, active: bool) -> bool:
        """Deactivating also ends every session of the account (the data stays)."""
        ids.check_user_id(user_id)
        with self._connect() as db:
            changed = db.execute("UPDATE users SET is_active = ? WHERE user_id = ?", (1 if active else 0, user_id)).rowcount > 0
            if changed and not active:
                db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            return changed

    def list_users(self) -> list:
        with self._connect() as db:
            return [{**dict(r), "is_active": bool(r["is_active"])} for r in db.execute(
                "SELECT u.user_id, u.email, u.display_name, u.role, u.is_active, u.failed_logins, u.locked_until, u.last_login_at, u.created_at, w.workspace_id "
                "FROM users u JOIN workspaces w ON w.owner_user_id = u.user_id ORDER BY u.created_at, u.email")]

    def audit(self, *, ts: str, event: str, user_id: Optional[str] = None, workspace_id: Optional[str] = None, ip: Optional[str] = None, detail: str = "") -> None:
        """Appends a security event. Identifiers and short codes only: never a password, token, document or question."""
        with self._connect() as db:
            db.execute("INSERT INTO audit_log (ts, event, user_id, workspace_id, ip, detail) VALUES (?, ?, ?, ?, ?, ?)", (ts, event[:64], user_id, workspace_id, ip, detail[:200]))

    def list_audit(self, limit: int = 50) -> list:
        check_limit(limit)
        with self._connect() as db:
            return [dict(r) for r in db.execute("SELECT audit_id, ts, event, user_id, workspace_id, ip, detail FROM audit_log ORDER BY audit_id DESC LIMIT ?", (limit,))]

    # ------------------------------------------------------------------ administration (no workspace argument; admin tooling only)

    def purge_workspace(self, workspace_id: str) -> dict:
        """Deletes the workspace and, by cascade, every document, chunk, query and source in it. Returns what was removed."""
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            removed = {"documents": db.execute("SELECT COUNT(*) FROM documents WHERE workspace_id = ?", (workspace_id,)).fetchone()[0],
                       "chunks": db.execute("SELECT COUNT(*) FROM chunks WHERE workspace_id = ?", (workspace_id,)).fetchone()[0],
                       "queries": db.execute("SELECT COUNT(*) FROM queries WHERE workspace_id = ?", (workspace_id,)).fetchone()[0]}
            removed["workspace"] = db.execute("DELETE FROM workspaces WHERE workspace_id = ?", (workspace_id,)).rowcount
            return removed

    def prune_all_queries(self) -> int:
        with self._connect() as db:
            return db.execute("DELETE FROM queries WHERE created_at <= ?", (cutoff_text(self._now()),)).rowcount

    def global_counts(self) -> dict:
        with self._connect() as db:
            return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("users", "workspaces", "documents", "chunks", "queries")}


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
