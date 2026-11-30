"""PostgreSQL storage with the same interface and results as ``SqliteStore`` (see ``store.STORE_INTERFACE``), every method scoped to a workspace.

Configuration (read by ``conninfo_from_env``; nothing is hardcoded and no secret is logged or stored in the repository):

* ``EBR_DATABASE_URL``: a full ``postgresql://`` connection string, OR
* ``EBR_DB_HOST`` with ``EBR_DB_PORT`` (default 5432), ``EBR_DB_NAME`` (default ``ebr``), ``EBR_DB_USER`` (default ``ebr``) and the password
  from the FILE named by ``EBR_DB_PASSWORD_FILE`` (preferred: a mounted secret) or, failing that, ``EBR_DB_PASSWORD``.
  Components are assembled with the driver's own quoting, so special characters in a password are safe.
* ``EBR_DB_SET_ROLE`` (optional, a role name): every session starts with ``SET ROLE`` to it. The one-shot migration step connects as ``ebr_migrator`` and
  takes on ``ebr_owner`` this way, so the objects it creates belong to the owner role (see ``ebr_api.roles``).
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
import re
from typing import Mapping, Optional

import psycopg
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

import datetime
from typing import Callable

from ebr_api import ids, migrate
from ebr_api.store import DuplicateEmail, InvalidInvite, UnknownWorkspace, check_limit, cutoff_text, normalise_email, source_doc_ids, utc_now

__all__ = ["PostgresStore", "conninfo_from_env", "schema_from_env", "wait_seconds_from_env", "StoreConfigError"]

class StoreConfigError(ValueError):
    """The PostgreSQL configuration is incomplete or unusable. The message never contains the password."""


def conninfo_from_env(env: Mapping[str, str]) -> str:
    url = (env.get("EBR_DATABASE_URL") or "").strip()
    timeout = (env.get("EBR_DB_CONNECT_TIMEOUT") or "5").strip()
    if not timeout.isdigit() or not 1 <= int(timeout) <= 120:
        raise StoreConfigError("EBR_DB_CONNECT_TIMEOUT must be a whole number of seconds between 1 and 120")
    extra = {}
    set_role = (env.get("EBR_DB_SET_ROLE") or "").strip()
    if set_role:
        if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", set_role):
            raise StoreConfigError("EBR_DB_SET_ROLE must be a plain lower-case role name")
        extra["options"] = f"-c role={set_role}"
    if url:
        if not url.startswith(("postgresql://", "postgres://")):
            raise StoreConfigError("EBR_DATABASE_URL must start with postgresql://")
        return make_conninfo(url, connect_timeout=int(timeout), **extra)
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
                         password=password, connect_timeout=int(timeout), **extra)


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

    def __init__(self, conninfo: str, *, schema: Optional[str] = None, wait_seconds: float = 0.0, now: Callable[[], datetime.datetime] = utc_now) -> None:
        """``schema`` (optional) confines every table to that PostgreSQL schema. ``wait_seconds`` is how long to wait for the migrations to be
        complete (0 = check once); ``migrate.SchemaNotReady`` is raised if they are not."""
        if schema is not None and not migrate.SCHEMA_NAME.match(schema):
            raise StoreConfigError("schema must be a plain identifier")
        self._conninfo = conninfo
        self._now = now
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

    @staticmethod
    def _require_workspace(db, workspace_id: str) -> str:
        ids.check_workspace_id(workspace_id)
        if db.execute("SELECT 1 FROM workspaces WHERE workspace_id = %s", (workspace_id,)).fetchone() is None:
            raise UnknownWorkspace("no such workspace")
        return workspace_id

    def add_document(self, doc: dict, chunks: list, *, workspace_id: str) -> bool:
        """Stores a document and its chunks in the workspace atomically. Returns False (and stores nothing) when the workspace already has the document."""
        with self._connect() as db:
            self._require_workspace(db, workspace_id)
            inserted = db.execute(
                "INSERT INTO documents (workspace_id, doc_id, source, title, visible_date, text, text_sha256, created_at) "
                "VALUES (%(workspace_id)s, %(doc_id)s, %(source)s, %(title)s, %(visible_date)s, %(text)s, %(text_sha256)s, %(created_at)s) "
                "ON CONFLICT (workspace_id, doc_id) DO NOTHING RETURNING doc_id", {**doc, "workspace_id": workspace_id}).fetchone()
            if inserted is None:
                return False
            with db.cursor() as cursor:
                cursor.executemany("INSERT INTO chunks (workspace_id, chunk_id, doc_id, ordinal, source, header, text) "
                                   "VALUES (%(workspace_id)s, %(chunk_id)s, %(doc_id)s, %(ordinal)s, %(source)s, %(header)s, %(text)s)",
                                   [{**c, "workspace_id": workspace_id} for c in chunks])
            return True

    def delete_document(self, doc_id: str, *, workspace_id: str, purge_history: bool = False) -> bool:
        """Deletes the document and its chunks. With ``purge_history`` the stored answers that used it are deleted in the same transaction."""
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            if purge_history:
                db.execute("DELETE FROM queries WHERE workspace_id = %s AND query_id IN (SELECT query_id FROM query_sources WHERE workspace_id = %s AND doc_id = %s)",
                           (workspace_id, workspace_id, doc_id))
            return db.execute("DELETE FROM documents WHERE workspace_id = %s AND doc_id = %s", (workspace_id, doc_id)).rowcount > 0

    def documents(self, *, workspace_id: str) -> list:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return list(db.execute(
                "SELECT d.doc_id, d.source, d.title, d.visible_date, d.text_sha256, d.created_at, "
                "(SELECT COUNT(*) FROM chunks c WHERE c.workspace_id = d.workspace_id AND c.doc_id = d.doc_id)::int AS chunks "
                "FROM documents d WHERE d.workspace_id = %s ORDER BY d.doc_id COLLATE \"C\"", (workspace_id,)).fetchall())

    def document(self, doc_id: str, *, workspace_id: str) -> Optional[dict]:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return db.execute("SELECT doc_id, source, title, visible_date, text_sha256, created_at FROM documents WHERE workspace_id = %s AND doc_id = %s",
                              (workspace_id, doc_id)).fetchone()

    def public_chunks(self, *, workspace_id: str) -> list:
        """The public chunk records the index takes (exactly ``chunk_id, doc_id, source, header, text``), sorted by id."""
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return list(db.execute("SELECT chunk_id, doc_id, source, header, text FROM chunks WHERE workspace_id = %s ORDER BY chunk_id COLLATE \"C\"",
                                   (workspace_id,)).fetchall())

    def titles(self, *, workspace_id: str) -> dict:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return {r["doc_id"]: r["title"] for r in db.execute("SELECT doc_id, title FROM documents WHERE workspace_id = %s", (workspace_id,)).fetchall()}

    # ------------------------------------------------------------------ queries

    def add_query(self, created_at: str, record: dict, *, workspace_id: str, user_id: Optional[str]) -> int:
        if user_id is not None:
            ids.check_user_id(user_id)
        with self._connect() as db:
            self._require_workspace(db, workspace_id)
            db.execute("DELETE FROM queries WHERE workspace_id = %s AND created_at COLLATE \"C\" <= %s", (workspace_id, cutoff_text(self._now())))  # expired records go as new ones arrive
            row = db.execute(
                "INSERT INTO queries (workspace_id, user_id, created_at, question, policy, corpus_version, model_config, response_type, abstention_category, response_json) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING query_id",
                (workspace_id, user_id, created_at, record["question"], record["policy"], record["corpus_version"], json.dumps(record["model"], sort_keys=True),
                 record["response_type"], (record.get("abstention") or {}).get("category"), json.dumps(record, sort_keys=True))).fetchone()
            query_id = int(row["query_id"])
            with db.cursor() as cursor:
                cursor.executemany("INSERT INTO query_sources (workspace_id, query_id, doc_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                                   [(workspace_id, query_id, doc_id) for doc_id in source_doc_ids(record)])
            return query_id

    def query(self, query_id: int, *, workspace_id: str) -> Optional[dict]:
        """The stored record, or None if it does not exist IN THIS WORKSPACE or is older than the retention period."""
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            row = db.execute("SELECT query_id, created_at, response_json FROM queries WHERE workspace_id = %s AND query_id = %s AND created_at COLLATE \"C\" > %s",
                             (workspace_id, query_id, cutoff_text(self._now()))).fetchone()
            if row is None:
                return None
            return {**json.loads(row["response_json"]), "query_id": int(row["query_id"]), "created_at": row["created_at"]}

    def queries(self, *, workspace_id: str, limit: int = 50, before: Optional[int] = None) -> list:
        """The workspace's live query history, newest first: ``query_id, created_at, question, policy, response_type, abstention_category``."""
        ids.check_workspace_id(workspace_id)
        check_limit(limit)
        with self._connect() as db:
            rows = db.execute(
                "SELECT query_id, created_at, question, policy, response_type, abstention_category FROM queries "
                "WHERE workspace_id = %s AND created_at COLLATE \"C\" > %s AND (%s::bigint IS NULL OR query_id < %s::bigint) ORDER BY query_id DESC LIMIT %s",
                (workspace_id, cutoff_text(self._now()), before, before, limit)).fetchall()
            return [{**r, "query_id": int(r["query_id"])} for r in rows]

    def delete_query(self, query_id: int, *, workspace_id: str) -> bool:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return db.execute("DELETE FROM queries WHERE workspace_id = %s AND query_id = %s", (workspace_id, query_id)).rowcount > 0

    def clear_queries(self, *, workspace_id: str) -> int:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return db.execute("DELETE FROM queries WHERE workspace_id = %s", (workspace_id,)).rowcount

    def delete_queries_citing(self, doc_id: str, *, workspace_id: str) -> int:
        """Deletes the workspace's stored answers that used the document (by ``query_sources``), whether or not the document still exists."""
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return db.execute("DELETE FROM queries WHERE workspace_id = %s AND query_id IN (SELECT query_id FROM query_sources WHERE workspace_id = %s AND doc_id = %s)",
                              (workspace_id, workspace_id, doc_id)).rowcount

    def prune_queries(self, *, workspace_id: str) -> int:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            return db.execute("DELETE FROM queries WHERE workspace_id = %s AND created_at COLLATE \"C\" <= %s", (workspace_id, cutoff_text(self._now()))).rowcount

    def counts(self, *, workspace_id: str) -> dict:
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            row = db.execute("SELECT (SELECT COUNT(*) FROM documents WHERE workspace_id = %(w)s)::int AS documents, "
                             "(SELECT COUNT(*) FROM chunks WHERE workspace_id = %(w)s)::int AS chunks, "
                             "(SELECT COUNT(*) FROM queries WHERE workspace_id = %(w)s AND created_at COLLATE \"C\" > %(cut)s)::int AS queries",
                             {"w": workspace_id, "cut": cutoff_text(self._now())}).fetchone()
            return {"documents": row["documents"], "chunks": row["chunks"], "queries": row["queries"]}

    # ------------------------------------------------------------------ accounts

    def create_user_with_workspace(self, *, email: str, password_hash: str, created_at: str, display_name: str = "", role: str = "member", adopt_legacy: bool = False) -> dict:
        """Creates the account and its private personal workspace in one transaction. Returns ``{user_id, workspace_id}``.
        ``adopt_legacy`` makes the reserved legacy workspace (everything that existed before workspaces) the new account's workspace instead; it works once."""
        email = normalise_email(email)
        user_id, workspace_id = ids.new_user_id(), (ids.LEGACY_WORKSPACE_ID if adopt_legacy else ids.new_workspace_id())
        with self._connect() as db:
            inserted = db.execute("INSERT INTO users (user_id, email, display_name, role, password_hash, created_at) VALUES (%s, %s, %s, %s, %s, %s) "
                                  "ON CONFLICT (email) DO NOTHING RETURNING user_id", (user_id, email, display_name, role, password_hash, created_at)).fetchone()
            if inserted is None:
                raise DuplicateEmail("an account with this e-mail address already exists")
            if adopt_legacy:
                if db.execute("UPDATE workspaces SET owner_user_id = %s, kind = 'personal' WHERE workspace_id = %s AND kind = 'legacy' AND owner_user_id IS NULL", (user_id, workspace_id)).rowcount != 1:
                    raise ValueError("the legacy workspace does not exist or already has an owner")
            else:
                db.execute("INSERT INTO workspaces (workspace_id, owner_user_id, kind, created_at) VALUES (%s, %s, 'personal', %s)", (workspace_id, user_id, created_at))
        return {"user_id": user_id, "workspace_id": workspace_id}

    _USER_COLUMNS = ("SELECT u.user_id, u.email, u.display_name, u.role, u.password_hash, u.is_active, u.failed_logins, u.locked_until, u.last_login_at, "
                     "u.created_at, w.workspace_id FROM users u JOIN workspaces w ON w.owner_user_id = u.user_id ")

    def user_by_id(self, user_id: str) -> Optional[dict]:
        ids.check_user_id(user_id)
        with self._connect() as db:
            return db.execute(self._USER_COLUMNS + "WHERE u.user_id = %s", (user_id,)).fetchone()

    def user_by_email(self, email: str) -> Optional[dict]:
        email = normalise_email(email)
        with self._connect() as db:
            return db.execute(self._USER_COLUMNS + "WHERE u.email = %s", (email,)).fetchone()

    def purge_user(self, user_id: str) -> dict:
        """Deletes the account, the invitations that name its e-mail address or that it used, and (by cascade) its personal workspace, everything in it and its sessions."""
        ids.check_user_id(user_id)
        with self._connect() as db:
            row = db.execute("SELECT workspace_id FROM workspaces WHERE owner_user_id = %s", (user_id,)).fetchone()
            workspace_id = row["workspace_id"] if row else None
            email = db.execute("SELECT email FROM users WHERE user_id = %s", (user_id,)).fetchone()
            db.execute("DELETE FROM invites WHERE used_by = %s OR (%s::text IS NOT NULL AND email = %s)", (user_id, email["email"] if email else None, email["email"] if email else None))
            return {"user": db.execute("DELETE FROM users WHERE user_id = %s", (user_id,)).rowcount, "workspace_id": workspace_id}

    # ------------------------------------------------------------------ sessions, invitations, lockout, audit

    def create_session(self, *, token_hash: str, user_id: str, created_at: str, expires_at: str) -> None:
        ids.check_user_id(user_id)
        with self._connect() as db:
            db.execute("INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at, expires_at) VALUES (%s, %s, %s, %s, %s)", (token_hash, user_id, created_at, created_at, expires_at))

    def session_principal(self, token_hash: str, *, now: str, idle_cutoff: str, touch_before: str) -> Optional[dict]:
        """The account behind a live session, or None: unknown, past its absolute expiry, idle too long, or the account is deactivated. Refreshes ``last_seen_at`` when stale."""
        with self._connect() as db:
            row = db.execute("SELECT s.user_id, s.last_seen_at, s.expires_at, u.email, u.display_name, u.role, w.workspace_id FROM sessions s "
                             "JOIN users u ON u.user_id = s.user_id JOIN workspaces w ON w.owner_user_id = u.user_id "
                             "WHERE s.token_hash = %s AND s.expires_at > %s AND s.last_seen_at > %s AND u.is_active = TRUE", (token_hash, now, idle_cutoff)).fetchone()
            if row is None:
                return None
            if row["last_seen_at"] < touch_before:
                db.execute("UPDATE sessions SET last_seen_at = %s WHERE token_hash = %s", (now, token_hash))
            return dict(row)

    def delete_session(self, token_hash: str) -> bool:
        with self._connect() as db:
            return db.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash,)).rowcount > 0

    def delete_user_sessions(self, user_id: str, *, except_hash: Optional[str] = None) -> int:
        ids.check_user_id(user_id)
        with self._connect() as db:
            return db.execute("DELETE FROM sessions WHERE user_id = %s AND (%s::text IS NULL OR token_hash <> %s)", (user_id, except_hash, except_hash)).rowcount

    def purge_expired_sessions(self, *, now: str, idle_cutoff: str) -> int:
        with self._connect() as db:
            return db.execute("DELETE FROM sessions WHERE expires_at <= %s OR last_seen_at <= %s", (now, idle_cutoff)).rowcount

    def existing_workspaces(self, workspace_ids) -> set:
        """Which of these workspace ids still exist (the running server uses it to drop the runtime of a workspace an administrator has purged)."""
        wanted = [ids.check_workspace_id(w) for w in workspace_ids]
        if not wanted:
            return set()
        with self._connect() as db:
            return {r["workspace_id"] for r in db.execute("SELECT workspace_id FROM workspaces WHERE workspace_id = ANY(%s)", (wanted,)).fetchall()}

    def create_invite(self, *, invite_id: str, token_hash: str, purpose: str, email: str, role: str, created_by: Optional[str], created_at: str, expires_at: str) -> None:
        email = normalise_email(email)
        with self._connect() as db:
            exists = db.execute("SELECT 1 FROM users WHERE email = %s", (email,)).fetchone() is not None
            if purpose == "invite" and exists:
                raise DuplicateEmail("an account with this e-mail address already exists")
            if purpose == "reset" and not exists:
                raise ValueError("no account has this e-mail address")
            db.execute("INSERT INTO invites (invite_id, token_hash, purpose, email, role, created_by, created_at, expires_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                       (invite_id, token_hash, purpose, email, role, created_by, created_at, expires_at))

    def invite_email(self, token_hash: str, now: str) -> Optional[str]:
        """The address a valid, unused, unexpired INVITATION is for (read-only; nothing is consumed), or None."""
        with self._connect() as db:
            row = db.execute("SELECT email FROM invites WHERE token_hash = %s AND purpose = 'invite' AND used_at IS NULL AND expires_at > %s", (token_hash, now)).fetchone()
            return row["email"] if row else None

    def accept_invite(self, *, token_hash: str, now: str, password_hash: str, display_name: str = "") -> dict:
        """In ONE transaction: consume a valid, unused, unexpired invitation and create the account and its workspace from it. A failure of any part consumes nothing."""
        with self._connect() as db:
            invite = db.execute("SELECT invite_id, email, role FROM invites WHERE token_hash = %s AND purpose = 'invite' AND used_at IS NULL AND expires_at > %s", (token_hash, now)).fetchone()
            if invite is None or db.execute("UPDATE invites SET used_at = %s WHERE invite_id = %s AND used_at IS NULL", (now, invite["invite_id"])).rowcount != 1:
                raise InvalidInvite("this invitation is not valid")
            user_id, workspace_id = ids.new_user_id(), ids.new_workspace_id()
            try:
                db.execute("INSERT INTO users (user_id, email, display_name, role, password_hash, created_at) VALUES (%s, %s, %s, %s, %s, %s)",
                           (user_id, invite["email"], display_name, invite["role"], password_hash, now))
            except psycopg.errors.UniqueViolation:
                raise DuplicateEmail("an account with this e-mail address already exists") from None
            db.execute("INSERT INTO workspaces (workspace_id, owner_user_id, kind, created_at) VALUES (%s, %s, 'personal', %s)", (workspace_id, user_id, now))
            db.execute("UPDATE invites SET used_by = %s WHERE invite_id = %s", (user_id, invite["invite_id"]))
            return {"user_id": user_id, "workspace_id": workspace_id, "email": invite["email"], "role": invite["role"]}

    def accept_reset(self, *, token_hash: str, now: str, password_hash: str) -> dict:
        """In ONE transaction: consume a reset invitation, set the new password, clear the lockout and end every session of the account."""
        with self._connect() as db:
            invite = db.execute("SELECT invite_id, email FROM invites WHERE token_hash = %s AND purpose = 'reset' AND used_at IS NULL AND expires_at > %s", (token_hash, now)).fetchone()
            if invite is None or db.execute("UPDATE invites SET used_at = %s WHERE invite_id = %s AND used_at IS NULL", (now, invite["invite_id"])).rowcount != 1:
                raise InvalidInvite("this link is not valid")
            user = db.execute("SELECT user_id FROM users WHERE email = %s", (invite["email"],)).fetchone()
            if user is None:
                raise InvalidInvite("this link is not valid")
            db.execute("UPDATE users SET password_hash = %s, failed_logins = 0, locked_until = NULL WHERE user_id = %s", (password_hash, user["user_id"]))
            db.execute("DELETE FROM sessions WHERE user_id = %s", (user["user_id"],))
            db.execute("UPDATE invites SET used_by = %s WHERE invite_id = %s", (user["user_id"], invite["invite_id"]))
            return {"user_id": user["user_id"], "email": invite["email"]}

    def list_invites(self) -> list:
        with self._connect() as db:
            return [dict(r) for r in db.execute("SELECT invite_id, purpose, email, role, created_by, created_at, expires_at, used_at FROM invites ORDER BY created_at DESC, invite_id").fetchall()]

    def revoke_invite(self, invite_id: str) -> bool:
        with self._connect() as db:
            return db.execute("DELETE FROM invites WHERE invite_id = %s AND used_at IS NULL", (invite_id,)).rowcount > 0

    def record_login_failure(self, user_id: str) -> int:
        """Counts one more consecutive failure and returns the new count."""
        ids.check_user_id(user_id)
        with self._connect() as db:
            db.execute("UPDATE users SET failed_logins = failed_logins + 1 WHERE user_id = %s", (user_id,))
            row = db.execute("SELECT failed_logins FROM users WHERE user_id = %s", (user_id,)).fetchone()
            return int(row["failed_logins"]) if row else 0

    def set_lock(self, user_id: str, locked_until: Optional[str], reset_failures: bool = False) -> None:
        ids.check_user_id(user_id)
        with self._connect() as db:
            db.execute("UPDATE users SET locked_until = %s, failed_logins = CASE WHEN %s THEN 0 ELSE failed_logins END WHERE user_id = %s", (locked_until, bool(reset_failures), user_id))

    def record_login_success(self, user_id: str, now: str) -> None:
        ids.check_user_id(user_id)
        with self._connect() as db:
            db.execute("UPDATE users SET failed_logins = 0, locked_until = NULL, last_login_at = %s WHERE user_id = %s", (now, user_id))

    def set_password(self, user_id: str, password_hash: str) -> None:
        ids.check_user_id(user_id)
        with self._connect() as db:
            db.execute("UPDATE users SET password_hash = %s, failed_logins = 0, locked_until = NULL WHERE user_id = %s", (password_hash, user_id))

    def set_user_active(self, user_id: str, active: bool) -> bool:
        """Deactivating also ends every session of the account (the data stays)."""
        ids.check_user_id(user_id)
        with self._connect() as db:
            changed = db.execute("UPDATE users SET is_active = %s WHERE user_id = %s", (bool(active), user_id)).rowcount > 0
            if changed and not active:
                db.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))
            return changed

    def list_users(self) -> list:
        with self._connect() as db:
            return [dict(r) for r in db.execute(
                "SELECT u.user_id, u.email, u.display_name, u.role, u.is_active, u.failed_logins, u.locked_until, u.last_login_at, u.created_at, w.workspace_id "
                "FROM users u JOIN workspaces w ON w.owner_user_id = u.user_id ORDER BY u.created_at, u.email").fetchall()]

    def audit(self, *, ts: str, event: str, user_id: Optional[str] = None, workspace_id: Optional[str] = None, ip: Optional[str] = None, detail: str = "") -> None:
        """Appends a security event. Identifiers and short codes only: never a password, token, document or question."""
        with self._connect() as db:
            db.execute("INSERT INTO audit_log (ts, event, user_id, workspace_id, ip, detail) VALUES (%s, %s, %s, %s, %s, %s)", (ts, event[:64], user_id, workspace_id, ip, detail[:200]))

    def list_audit(self, limit: int = 50) -> list:
        check_limit(limit)
        with self._connect() as db:
            return [dict(r) for r in db.execute("SELECT audit_id, ts, event, user_id, workspace_id, ip, detail FROM audit_log ORDER BY audit_id DESC LIMIT %s", (limit,)).fetchall()]

    # ------------------------------------------------------------------ administration (no workspace argument; admin tooling only)

    def purge_workspace(self, workspace_id: str) -> dict:
        """Deletes the workspace and, by cascade, every document, chunk, query and source in it. Returns what was removed."""
        ids.check_workspace_id(workspace_id)
        with self._connect() as db:
            row = db.execute("SELECT (SELECT COUNT(*) FROM documents WHERE workspace_id = %(w)s)::int AS documents, "
                             "(SELECT COUNT(*) FROM chunks WHERE workspace_id = %(w)s)::int AS chunks, "
                             "(SELECT COUNT(*) FROM queries WHERE workspace_id = %(w)s)::int AS queries", {"w": workspace_id}).fetchone()
            removed = {"documents": row["documents"], "chunks": row["chunks"], "queries": row["queries"]}
            removed["workspace"] = db.execute("DELETE FROM workspaces WHERE workspace_id = %s", (workspace_id,)).rowcount
            return removed

    def prune_all_queries(self) -> int:
        with self._connect() as db:
            return db.execute("DELETE FROM queries WHERE created_at COLLATE \"C\" <= %s", (cutoff_text(self._now()),)).rowcount

    def global_counts(self) -> dict:
        with self._connect() as db:
            row = db.execute("SELECT (SELECT COUNT(*) FROM users)::int AS users, (SELECT COUNT(*) FROM workspaces)::int AS workspaces, "
                             "(SELECT COUNT(*) FROM documents)::int AS documents, (SELECT COUNT(*) FROM chunks)::int AS chunks, "
                             "(SELECT COUNT(*) FROM queries)::int AS queries").fetchone()
            return dict(row)
