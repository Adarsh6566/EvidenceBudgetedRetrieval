"""PostgreSQL roles and privileges of the hosted deployment: who may do what, written as data and turned into idempotent SQL.

Roles (all NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOREPLICATION, NOBYPASSRLS):

* ``ebr_owner``    NOLOGIN. Owns every table in the schema. Nothing connects as it; the migrator takes it on with ``SET ROLE`` (``EBR_DB_SET_ROLE``).
* ``ebr_migrator`` LOGIN. Member of ``ebr_owner``: applies migrations (the only role that may run DDL). Used only by the one-shot ``migrate`` step.
* ``ebr_runtime``  LOGIN. The backend. Data privileges only (see ``TABLE_PRIVILEGES``), no DDL, no TRUNCATE, no DELETE on users or workspaces.
* ``ebr_admin``    LOGIN. The admin CLI: the runtime's powers plus what account administration needs. No DDL.
* ``ebr_backup``   LOGIN. ``pg_dump`` only: member of ``pg_read_all_data`` (PostgreSQL 14+), nothing else.

The bootstrap superuser of the container (``ebr``) is not one of these: it is kept for break-glass work and restores, and no long-running service uses it.

``TABLE_PRIVILEGES`` and ``COLUMN_UPDATES`` are the single source of truth. ``grant_statements`` turns them into GRANTs and REFUSES (``UndeclaredTable``) to
run if the schema contains a table that is not declared here, so a new table cannot silently end up with default or missing privileges. A test compares the
EFFECTIVE privileges in a real database with this declaration, role by role, table by table. Everything is idempotent, so it is safe to run after every
migration and after every restore (a restored dump carries no owners or grants).

Passwords are never stored here. ``provision_statements`` takes them as arguments (they come from per-role secret files) and only accepts the characters of
``secrets.token_urlsafe`` so they can be written into a statement without quoting problems; callers must not log the statements.
"""

from __future__ import annotations

import re
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

__all__ = ["OWNER", "MIGRATOR", "RUNTIME", "ADMIN", "BACKUP", "LOGIN_ROLES", "ALL_ROLES", "SECRET_FILES", "TABLE_PRIVILEGES", "COLUMN_UPDATES", "DECLARED_TABLES",
           "UndeclaredTable", "provision_statements", "database_statements", "prepare_schema_statements", "grant_statements", "mask", "expected_privileges"]

OWNER, MIGRATOR, RUNTIME, ADMIN, BACKUP = "ebr_owner", "ebr_migrator", "ebr_runtime", "ebr_admin", "ebr_backup"
LOGIN_ROLES = (MIGRATOR, RUNTIME, ADMIN, BACKUP)
ALL_ROLES = (OWNER,) + LOGIN_ROLES
SECRET_FILES = {role: f"secrets/{role}_password.txt" for role in LOGIN_ROLES}
CONNECTION_LIMITS = {MIGRATOR: 3, RUNTIME: 20, ADMIN: 3, BACKUP: 2}
DATA_ROLES = (RUNTIME, ADMIN, BACKUP)  # the roles whose table privileges are managed here (the owner needs none; the migrator is the owner)
PASSWORD_PATTERN = re.compile(r"^[A-Za-z0-9_-]{20,128}$")
SAFE_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")

S, I, U, D = "SELECT", "INSERT", "UPDATE", "DELETE"

# role -> privileges, per table. ``ebr_backup`` is not listed: it reads everything through pg_read_all_data.
TABLE_PRIVILEGES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "users": {RUNTIME: (S, I), ADMIN: (S, I, U, D)},
    "workspaces": {RUNTIME: (S, I), ADMIN: (S, I, D)},
    "sessions": {RUNTIME: (S, I, U, D), ADMIN: (S, D)},
    "invites": {RUNTIME: (S,), ADMIN: (S, I, U, D)},  # D: purging an account removes the invitations that name its address
    "audit_log": {RUNTIME: (I,), ADMIN: (S, I)},  # append-only for every login role
    "documents": {RUNTIME: (S, I, D), ADMIN: (S,)},
    "chunks": {RUNTIME: (S, I, D), ADMIN: (S,)},
    "queries": {RUNTIME: (S, I, D), ADMIN: (S, D)},  # the admin prunes expired history for every workspace (`admin prune`)
    "query_sources": {RUNTIME: (S, I), ADMIN: (S,)},
    "schema_migrations": {RUNTIME: (S,), ADMIN: (S,)},
    "schema_migration_gates": {},  # only the migrator (through the owner role) touches it
}
# Column-level UPDATE grants (the table-level UPDATE above is for the admin only).
COLUMN_UPDATES: Dict[Tuple[str, str], Tuple[str, ...]] = {
    ("users", RUNTIME): ("password_hash", "failed_logins", "locked_until", "last_login_at"),
    ("invites", RUNTIME): ("used_at", "used_by"),
    ("workspaces", ADMIN): ("owner_user_id", "kind"),
}
DECLARED_TABLES = frozenset(TABLE_PRIVILEGES)


class UndeclaredTable(RuntimeError):
    """The schema contains a table whose privileges are not declared in ``TABLE_PRIVILEGES``."""


def _ident(name: str) -> str:
    if not SAFE_IDENTIFIER.match(name or ""):
        raise ValueError("not a plain SQL identifier")
    return '"' + name + '"'


def mask(statement: str) -> str:
    """The statement with any password literal replaced, for printing."""
    return re.sub(r"PASSWORD '[^']*'", "PASSWORD '********'", statement)


def _role_attributes() -> str:
    return "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"


def provision_statements(passwords: Mapping[str, str], *, database: str, reset_passwords: bool = False) -> List[str]:
    """Idempotent, superuser-run statements: the roles, their limits, database access and (for the backup role) ``pg_read_all_data``.
    An EXISTING role keeps its password unless ``reset_passwords`` is true (so re-running never desynchronises a secret file)."""
    missing = [r for r in LOGIN_ROLES if r not in passwords]
    if missing:
        raise ValueError(f"a password is needed for {missing}")
    for role, password in passwords.items():
        if role not in LOGIN_ROLES or not PASSWORD_PATTERN.match(password or ""):
            raise ValueError("passwords must be 20-128 characters of A-Z a-z 0-9 _ - (as made by `db.py secret --role`)")
    db = _ident(database)
    out = [f"DO $do$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{OWNER}') THEN CREATE ROLE {OWNER} NOLOGIN {_role_attributes()}; END IF; END $do$"]
    for role in LOGIN_ROLES:
        create = f"CREATE ROLE {role} LOGIN PASSWORD '{passwords[role]}' {_role_attributes()} CONNECTION LIMIT {CONNECTION_LIMITS[role]}"
        out.append(f"DO $do$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{role}') THEN {create}; END IF; END $do$")
        out.append(f"ALTER ROLE {role} {_role_attributes()} CONNECTION LIMIT {CONNECTION_LIMITS[role]}")
        if reset_passwords:
            out.append(f"ALTER ROLE {role} PASSWORD '{passwords[role]}'")
    out += [f"GRANT {OWNER} TO {MIGRATOR}", "GRANT pg_read_all_data TO " + BACKUP,
            f"ALTER ROLE {RUNTIME} SET statement_timeout = '30s'", f"ALTER ROLE {RUNTIME} SET idle_in_transaction_session_timeout = '15s'"]
    return out + database_statements(database)


def database_statements(database: str) -> List[str]:
    """Only the login roles may connect to the database. Run for a restored database too: a dump carries no privileges."""
    db = _ident(database)
    return [f"REVOKE ALL ON DATABASE {db} FROM PUBLIC"] + [f"GRANT CONNECT ON DATABASE {db} TO {role}" for role in LOGIN_ROLES]


def prepare_schema_statements(schema: str, tables: Iterable[str]) -> List[str]:
    """Idempotent, superuser-run statements for one schema: only the owner may create objects in it, the data roles may look into it, and every
    existing table (and the sequences it owns) is owned by ``ebr_owner`` (a database made by the earlier stores, or restored from a dump, has other owners)."""
    sch = _ident(schema)
    out: List[str] = []
    if schema == "public":
        out.append("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    else:
        out.append(f"ALTER SCHEMA {sch} OWNER TO {OWNER}")
    out.append(f"GRANT USAGE, CREATE ON SCHEMA {sch} TO {OWNER}")
    if schema != "public":
        out.append(f"REVOKE ALL ON SCHEMA {sch} FROM PUBLIC")
    out += [f"GRANT USAGE ON SCHEMA {sch} TO {role}" for role in (RUNTIME, ADMIN, BACKUP)]
    out += [f"ALTER TABLE {sch}.{_ident(table)} OWNER TO {OWNER}" for table in sorted(tables)]
    return out


def grant_statements(schema: str, tables: Iterable[str]) -> List[str]:
    """The GRANTs for the tables present, after resetting every managed role's (and PUBLIC's) privileges on them. Refuses undeclared tables."""
    present = sorted(set(tables))
    unknown = [t for t in present if t not in DECLARED_TABLES]
    if unknown:
        raise UndeclaredTable(f"tables without declared privileges: {unknown}; add them to TABLE_PRIVILEGES in ebr_api/roles.py")
    sch = _ident(schema)
    out: List[str] = []
    for table in present:
        target = f"{sch}.{_ident(table)}"
        out.append(f"REVOKE ALL ON {target} FROM PUBLIC, {RUNTIME}, {ADMIN}, {BACKUP}")
        for role, privileges in sorted(TABLE_PRIVILEGES[table].items()):
            out.append(f"GRANT {', '.join(privileges)} ON {target} TO {role}")
        for (t, role), columns in sorted(COLUMN_UPDATES.items()):
            if t == table:
                out.append(f"GRANT UPDATE ({', '.join(_ident(c) for c in columns)}) ON {target} TO {role}")
    out.append(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA {sch} FROM PUBLIC, {RUNTIME}, {ADMIN}, {BACKUP}")  # identity columns need no sequence privilege
    return out


def expected_privileges(table: str, role: str) -> Tuple[frozenset, frozenset]:
    """``(table-level privileges, UPDATE columns)`` a role should effectively have on a table (the backup role: SELECT through pg_read_all_data)."""
    if role == BACKUP:
        return frozenset({S}), frozenset()
    return frozenset(TABLE_PRIVILEGES[table].get(role, ())), frozenset(COLUMN_UPDATES.get((table, role), ()))
