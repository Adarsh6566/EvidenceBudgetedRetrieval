"""Versioned, repeatable PostgreSQL migrations with a tracking table.

Files ``migrations/postgres/NNNN_name.sql`` (consecutive from 0001) are applied in order, each in its own transaction together with its
tracking row, so a failed migration leaves nothing half applied. The table ``schema_migrations`` records ``version, name, checksum,
applied_at``. Properties:

* REPEATABLE / SAFE TO RERUN: applied versions are skipped; running twice changes nothing. Every shipped statement is idempotent
  (``IF NOT EXISTS``), so a database created by the earlier store (tables but no tracking table) is adopted, not damaged.
* SERIALISED: a PostgreSQL advisory lock makes concurrent runners (two containers starting together) take turns.
* TAMPER / DRIFT DETECTION: a recorded checksum that differs from the file (an applied migration was edited), or a recorded version this
  code does not know (the database is newer than the code), stops the run with an error and changes nothing. Checksums ignore line-ending
  differences so a Windows checkout and a Linux checkout agree.
* FORWARD ONLY: there are no down migrations; a mistake is fixed by a new migration.
* NOTHING SECRET IS PRINTED: output names versions and files only, never the connection string.

Command line (reads the same ``EBR_DB_*`` / ``EBR_DATABASE_URL`` variables as the store; ``EBR_DB_SCHEMA`` optionally confines everything to one
PostgreSQL schema; ``EBR_DB_WAIT_SECONDS`` (default 60) is how long to wait for the server to accept connections)::

    python -m ebr_api.migrate            # apply pending migrations ("up")
    python -m ebr_api.migrate status     # list applied and pending (--check: exit 1 if anything is pending)

SQLite is NOT migrated by this module: SQLite databases keep creating their tables on start exactly as before and are never altered here.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import os
import re
import sys
import time
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

__all__ = ["Migration", "MigrationError", "MigrationDrift", "SchemaNotReady", "load_migrations", "pending", "run", "PostgresBackend", "apply_postgres",
           "status_postgres", "is_current", "wait_until_current", "main", "MIGRATIONS_DIR", "LOCK_KEY", "TRACKING_DDL"]

MIGRATIONS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "migrations", "postgres")
LOCK_KEY = 7_233_000_001  # arbitrary application constant for pg_advisory_lock
NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
SCHEMA_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
TRACKING_DDL = ("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, checksum TEXT NOT NULL, "
                "applied_at TIMESTAMPTZ NOT NULL DEFAULT now())")


class MigrationError(Exception):
    pass


class MigrationDrift(MigrationError):
    """The database and the migration files disagree about what was applied."""


class SchemaNotReady(MigrationError):
    """The database does not (yet) have every migration this code needs."""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str
    checksum: str

    @property
    def label(self) -> str:
        return f"{self.version:04d}_{self.name}"


def checksum(sql: str) -> str:
    return hashlib.sha256(sql.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")).hexdigest()


def load_migrations(directory: str = MIGRATIONS_DIR) -> List[Migration]:
    found: List[Migration] = []
    for entry in sorted(os.listdir(directory)):
        if entry.startswith(".") or not entry.endswith(".sql"):
            continue
        match = NAME.match(entry)
        if not match:
            raise MigrationError(f"{entry}: migration files are named NNNN_lowercase_name.sql")
        with open(os.path.join(directory, entry), encoding="utf-8", newline="") as handle:
            sql = handle.read()
        if not re.sub(r"--[^\n]*", "", sql).strip():
            raise MigrationError(f"{entry}: the migration has no statements")
        found.append(Migration(int(match.group(1)), match.group(2), sql, checksum(sql)))
    versions = [m.version for m in found]
    if versions != list(range(1, len(found) + 1)):
        raise MigrationError(f"migration versions must be consecutive from 0001, found {versions}")
    return found


def pending(applied: Mapping[int, Tuple[str, str]], migrations: Sequence[Migration]) -> List[Migration]:
    """The migrations still to apply. Raises ``MigrationDrift`` if the database and the files disagree."""
    known = {m.version: m for m in migrations}
    for version, (name, recorded) in sorted(applied.items()):
        if version not in known:
            raise MigrationDrift(f"the database records migration {version:04d}_{name} that this code does not have (the database is newer than the code)")
        if known[version].checksum != recorded:
            raise MigrationDrift(f"migration {known[version].label} was changed after it was applied (checksum mismatch); write a new migration instead")
    return [m for m in migrations if m.version not in applied]


def run(backend, migrations: Sequence[Migration], log: Callable[[str], None] = print) -> List[Migration]:
    """Applies every pending migration through ``backend`` (see ``PostgresBackend`` for the interface) and returns the ones applied."""
    done: List[Migration] = []
    with backend.session() as session:
        session.ensure_tracking_table()
        todo = pending(session.applied(), migrations)
        for migration in todo:
            session.apply(migration)
            done.append(migration)
            log(f"applied {migration.label}")
    if not done:
        log(f"up to date ({len(migrations)} migration{'s' if len(migrations) != 1 else ''})")
    return done


# --------------------------------------------------------------------------- PostgreSQL


def _check_schema(schema: Optional[str]) -> Optional[str]:
    if schema is not None and not SCHEMA_NAME.match(schema):
        raise MigrationError("the schema name must be a plain identifier")
    return schema


class PostgresBackend:
    """One locked session on a PostgreSQL database (optionally confined to a schema)."""

    def __init__(self, conninfo: str, schema: Optional[str] = None) -> None:
        self.conninfo, self.schema = conninfo, _check_schema(schema)

    @contextlib.contextmanager
    def session(self):
        import psycopg
        conn = psycopg.connect(self.conninfo, autocommit=True)
        try:
            conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))  # other runners wait here, BEFORE anything is created:
            try:                                                        # two concurrent CREATE SCHEMA IF NOT EXISTS can collide (found by the real-database test)
                if self.schema is not None:
                    conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{self.schema}"')
                    conn.execute(f'SET search_path TO "{self.schema}"')
                yield _PostgresSession(conn)
            finally:
                with contextlib.suppress(Exception):
                    conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))
        finally:
            conn.close()


class _PostgresSession:
    def __init__(self, conn) -> None:
        self.conn = conn

    def ensure_tracking_table(self) -> None:
        self.conn.execute(TRACKING_DDL)

    def applied(self) -> Dict[int, Tuple[str, str]]:
        rows = self.conn.execute("SELECT version, name, checksum FROM schema_migrations ORDER BY version").fetchall()
        return {row[0]: (row[1], row[2]) for row in rows}

    def apply(self, migration: Migration) -> None:
        with self.conn.transaction():  # the DDL and its tracking row commit together or not at all
            self.conn.execute(migration.sql)
            self.conn.execute("INSERT INTO schema_migrations (version, name, checksum) VALUES (%s, %s, %s)", (migration.version, migration.name, migration.checksum))


def apply_postgres(conninfo: str, schema: Optional[str] = None, migrations: Optional[Sequence[Migration]] = None, log: Callable[[str], None] = lambda _: None) -> List[Migration]:
    return run(PostgresBackend(conninfo, schema), migrations if migrations is not None else load_migrations(), log)


def _read_applied(conn) -> Optional[Dict[int, Tuple[str, str]]]:
    import psycopg
    try:
        rows = conn.execute("SELECT version, name, checksum FROM schema_migrations ORDER BY version").fetchall()
    except psycopg.errors.UndefinedTable:
        return None
    return {row[0]: (row[1], row[2]) for row in rows}


def status_postgres(conninfo: str, schema: Optional[str] = None, migrations: Optional[Sequence[Migration]] = None) -> Tuple[Dict[int, Tuple[str, str]], List[Migration]]:
    """``(applied, pending)`` without changing anything (no lock, no table creation)."""
    import psycopg
    migrations = migrations if migrations is not None else load_migrations()
    with psycopg.connect(conninfo, autocommit=True) as conn:
        if schema is not None:
            _check_schema(schema)
            conn.execute(f'SET search_path TO "{schema}"')
        applied = _read_applied(conn) or {}
    return applied, pending(applied, migrations)


def is_current(conn, migrations: Sequence[Migration]) -> bool:
    """True when the tracking table exists and every migration is recorded with the expected checksum. Raises ``MigrationDrift`` on a mismatch."""
    applied = _read_applied(conn)
    return applied is not None and not pending(applied, migrations)


def wait_until_current(conninfo: str, schema: Optional[str], *, wait_seconds: float = 0.0, migrations: Optional[Sequence[Migration]] = None,
                       sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> None:
    """Returns once the database has every migration; raises ``SchemaNotReady`` after ``wait_seconds`` (0 = check once)."""
    import psycopg
    migrations = migrations if migrations is not None else load_migrations()
    deadline = clock() + wait_seconds
    unreachable = False
    while True:
        try:
            with psycopg.connect(conninfo, autocommit=True) as conn:
                unreachable = False
                if schema is not None:
                    conn.execute(f'SET search_path TO "{_check_schema(schema)}"')
                if is_current(conn, migrations):
                    return
        except psycopg.OperationalError:
            unreachable = True  # the server is not accepting connections (yet)
        if clock() >= deadline:
            if unreachable:
                raise SchemaNotReady("cannot connect to the database (is it running, and are the host, port and credentials right?)")
            raise SchemaNotReady("the database schema is not ready: run `python -m ebr_api.migrate` (or set EBR_DB_AUTO_MIGRATE=1) and retry")
        sleep(1.0)


# --------------------------------------------------------------------------- command line


def main(argv: Optional[Iterable[str]] = None, env: Optional[Mapping[str, str]] = None, *, out=None, sleep: Callable[[float], None] = time.sleep,
         backend_factory=None) -> int:
    import psycopg
    from ebr_api import postgres_store
    out = out or sys.stdout
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(prog="python -m ebr_api.migrate", description="Apply or list PostgreSQL migrations.")
    parser.add_argument("command", nargs="?", choices=("up", "status"), default="up")
    parser.add_argument("--check", action="store_true", help="with status: exit 1 if migrations are pending")
    args = parser.parse_args(list(argv) if argv is not None else None)
    log = lambda text: print(text, file=out, flush=True)  # noqa: E731
    try:
        conninfo = postgres_store.conninfo_from_env(env)
        schema = postgres_store.schema_from_env(env)
        wait = postgres_store.wait_seconds_from_env(env)
        migrations = load_migrations()
        deadline = time.monotonic() + wait
        while True:  # wait for the server itself (a container may still be starting)
            try:
                if args.command == "status":
                    applied, todo = status_postgres(conninfo, schema, migrations)
                    for m in migrations:
                        log(f"{'applied' if m.version in applied else 'pending':8} {m.label}")
                    return 1 if (args.check and todo) else 0
                run((backend_factory or PostgresBackend)(conninfo, schema), migrations, log)
                return 0
            except Exception as exc:  # noqa: BLE001
                if isinstance(exc, psycopg.OperationalError) and time.monotonic() < deadline:  # includes ConnectionTimeout: the server is still starting
                    sleep(1.0)
                    continue
                raise
    except (MigrationError, postgres_store.StoreConfigError) as exc:
        print(f"migration error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001  (connection failures and the like: say what happened, never print the connection string)
        print(f"migration failed: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
