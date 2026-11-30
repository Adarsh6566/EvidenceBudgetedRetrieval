"""PostgreSQL migrations: file discovery, the runner's logic (tracking, ordering, idempotence, drift, rollback), the PostgreSQL backend's statements,
the store's wait-for-migrations behaviour, the command line, and the local database helper.

The runner logic is exercised against a small SQLite-backed test double that implements the same backend interface, so it runs everywhere.
Tests marked with the BLOCKED reason need a real PostgreSQL (``EBR_TEST_POSTGRES_URL``) and run unchanged against the Dockerized database.
"""

import hashlib
import importlib.util
import io
import os
import re
import sqlite3
import threading
import uuid

import pytest

from ebr_api import ids as IDS
from ebr_api import migrate as MG
from ebr_api import postgres_store as PGS

PG_URL = os.environ.get("EBR_TEST_POSTGRES_URL", "").strip()
BLOCKED = "BLOCKED: no PostgreSQL server available; set EBR_TEST_POSTGRES_URL=postgresql://user:password@host:5432/dbname to run these tests"
needs_pg = pytest.mark.skipif(not PG_URL, reason=BLOCKED)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


def mig(version, name, sql):
    return MG.Migration(version, name, sql, MG.checksum(sql))


class SqliteBackend:
    """Test double with the PostgresBackend interface (session / ensure_tracking_table / applied / apply), one transaction per migration."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()

    def session(self):
        outer = self

        class Ctx:
            def __enter__(self_inner):
                outer.lock.acquire()  # stands in for the advisory lock
                self_inner.db = sqlite3.connect(outer.path, isolation_level=None)
                return _Session(self_inner.db)

            def __exit__(self_inner, *exc):
                self_inner.db.close()
                outer.lock.release()
                return False
        return Ctx()


class _Session:
    def __init__(self, db):
        self.db = db

    def ensure_tracking_table(self):
        self.db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, checksum TEXT NOT NULL, applied_at TEXT DEFAULT CURRENT_TIMESTAMP)")

    def applied(self):
        return {v: (n, c) for v, n, c in self.db.execute("SELECT version, name, checksum FROM schema_migrations ORDER BY version")}

    def apply(self, migration):
        self.db.execute("BEGIN")
        try:
            for statement in [s.strip() for s in migration.sql.split(";") if s.strip()]:
                self.db.execute(statement)
            self.db.execute("INSERT INTO schema_migrations (version, name, checksum) VALUES (?, ?, ?)", (migration.version, migration.name, migration.checksum))
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise


def tables(path):
    db = sqlite3.connect(path)
    try:
        return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        db.close()


def tracked(path):
    db = sqlite3.connect(path)
    try:
        return [r[:2] for r in db.execute("SELECT version, name FROM schema_migrations ORDER BY version")]
    finally:
        db.close()


A_SQL = "CREATE TABLE alpha (id INTEGER PRIMARY KEY);"
B_SQL = "CREATE TABLE beta (id INTEGER PRIMARY KEY, a INTEGER);\nCREATE INDEX beta_a ON beta (a);"
C_SQL = "CREATE TABLE gamma (id INTEGER PRIMARY KEY);"


# --------------------------------------------------------------------------- the shipped migration files


def test_the_shipped_migrations_are_consecutive_named_and_loadable():
    loaded = MG.load_migrations()
    assert [m.label for m in loaded] == ["0001_initial", "0002_chunks_doc_id_index", "0003_auth_core", "0004_workspace_scope_expand", "0005_workspace_scope_contract"]
    assert all(re.fullmatch(r"[0-9a-f]{64}", m.checksum) and m.sql.strip() for m in loaded)


def test_every_early_statement_is_idempotent_so_an_existing_database_is_adopted_not_damaged():
    for m in MG.load_migrations()[:2]:  # 0001-0002 adopt databases made by the first stores; later migrations run exactly once (tracked and checksummed)
        code = re.sub(r"--[^\n]*", "", m.sql)
        creates = re.findall(r"CREATE\s+(?:UNIQUE\s+)?(?:TABLE|INDEX)\s+(IF NOT EXISTS)?", code, re.I)
        assert creates and all(creates), m.label
        assert not re.search(r"(?:^|;)\s*(DROP|TRUNCATE|DELETE|UPDATE|ALTER)\b", code, re.I | re.M), m.label  # no destructive statement ships in a migration here


def test_the_auth_migration_is_additive_and_the_two_that_rewrite_data_tables_are_gated():
    third, fourth, fifth = MG.load_migrations()[2:]
    code = re.sub(r"--[^\n]*", "", third.sql)
    assert not third.gated and not re.search(r"(?:^|;)\s*(DROP|TRUNCATE|DELETE|UPDATE|ALTER|INSERT)\b", code, re.I | re.M)  # new tables only; no existing table is touched
    assert sorted(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", third.sql)) == ["audit_log", "invites", "sessions", "users", "workspaces"]
    assert fourth.gated and fifth.gated and fourth.sql.lstrip().startswith("-- gate: backup-verified") and fifth.sql.lstrip().startswith("-- gate: backup-verified")
    assert not any(m.gated for m in MG.load_migrations()[:3])
    assert "REFERENCES documents" not in re.sub(r"--[^\n]*", "", fourth.sql).split("CREATE TABLE IF NOT EXISTS query_sources")[1].split(");")[0]  # deletion-safe: no link to documents


def test_the_checksum_ignores_line_endings_so_windows_and_linux_checkouts_agree():
    lf, crlf = "CREATE TABLE t (a INT);\n-- x\n", "CREATE TABLE t (a INT);\r\n-- x\r\n"
    assert MG.checksum(lf) == MG.checksum(crlf) == hashlib.sha256(lf.encode()).hexdigest()
    assert MG.checksum(lf) != MG.checksum(lf + " ")


def test_the_first_migration_creates_exactly_the_tables_the_store_uses():
    sql = MG.load_migrations()[0].sql
    assert sorted(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", sql)) == ["chunks", "documents", "queries"]
    assert "GENERATED ALWAYS AS IDENTITY" in sql and "ON DELETE CASCADE" in sql


@pytest.mark.parametrize("files, message", [
    ({"0002_b.sql": "SELECT 1;"}, "consecutive"), ({"0001_a.sql": "SELECT 1;", "0003_c.sql": "SELECT 1;"}, "consecutive"),
    ({"1_a.sql": "SELECT 1;"}, "named"), ({"0001_A.sql": "SELECT 1;"}, "named"), ({"0001_a.sql": "-- only a comment\n"}, "no statements"),
    ({"0001_a.sql": "SELECT 1;", "0001_b.sql": "SELECT 1;"}, "consecutive"),
])
def test_malformed_migration_directories_are_rejected(tmp_path, files, message):
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    with pytest.raises(MG.MigrationError, match=message):
        MG.load_migrations(str(tmp_path))


def test_non_sql_files_and_hidden_files_in_the_directory_are_ignored(tmp_path):
    (tmp_path / "0001_a.sql").write_text("SELECT 1;", encoding="utf-8")
    (tmp_path / "README.md").write_text("notes", encoding="utf-8")
    (tmp_path / ".keep").write_text("", encoding="utf-8")
    assert [m.label for m in MG.load_migrations(str(tmp_path))] == ["0001_a"]


# --------------------------------------------------------------------------- the runner


def test_a_fresh_database_gets_every_migration_in_order_with_tracking_rows(tmp_path):
    path = str(tmp_path / "m.db")
    log = []
    done = MG.run(SqliteBackend(path), [mig(1, "a", A_SQL), mig(2, "b", B_SQL)], log.append)
    assert [m.label for m in done] == ["0001_a", "0002_b"] and log == ["applied 0001_a", "applied 0002_b"]
    assert {"alpha", "beta", "schema_migrations"} <= tables(path) and tracked(path) == [(1, "a"), (2, "b")]


def test_running_again_changes_nothing(tmp_path):
    path = str(tmp_path / "m.db")
    migrations = [mig(1, "a", A_SQL), mig(2, "b", B_SQL)]
    MG.run(SqliteBackend(path), migrations, lambda _: None)
    before = open(path, "rb").read()
    log = []
    assert MG.run(SqliteBackend(path), migrations, log.append) == [] and log == ["up to date (2 migrations)"]
    assert open(path, "rb").read() == before and tracked(path) == [(1, "a"), (2, "b")]


def test_only_the_new_migration_is_applied_when_one_is_added_later(tmp_path):
    path = str(tmp_path / "m.db")
    MG.run(SqliteBackend(path), [mig(1, "a", A_SQL)], lambda _: None)
    done = MG.run(SqliteBackend(path), [mig(1, "a", A_SQL), mig(2, "b", B_SQL), mig(3, "c", C_SQL)], lambda _: None)
    assert [m.version for m in done] == [2, 3] and tracked(path) == [(1, "a"), (2, "b"), (3, "c")]


def test_an_edited_applied_migration_is_refused_and_nothing_changes(tmp_path):
    path = str(tmp_path / "m.db")
    MG.run(SqliteBackend(path), [mig(1, "a", A_SQL)], lambda _: None)
    before = open(path, "rb").read()
    with pytest.raises(MG.MigrationDrift, match="changed after it was applied"):
        MG.run(SqliteBackend(path), [mig(1, "a", A_SQL + "\nCREATE TABLE sneaky (x INT);"), mig(2, "b", B_SQL)], lambda _: None)
    assert open(path, "rb").read() == before and "beta" not in tables(path)


def test_a_database_newer_than_the_code_is_refused(tmp_path):
    path = str(tmp_path / "m.db")
    MG.run(SqliteBackend(path), [mig(1, "a", A_SQL), mig(2, "b", B_SQL)], lambda _: None)
    with pytest.raises(MG.MigrationDrift, match="newer than the code"):
        MG.run(SqliteBackend(path), [mig(1, "a", A_SQL)], lambda _: None)


def test_a_failing_migration_rolls_back_alone_and_the_run_can_resume_after_a_fix(tmp_path):
    path = str(tmp_path / "m.db")
    broken = mig(2, "b", "CREATE TABLE beta (id INTEGER);\nCREATE TABLE beta (id INTEGER);")  # the second statement fails
    with pytest.raises(sqlite3.OperationalError):
        MG.run(SqliteBackend(path), [mig(1, "a", A_SQL), broken, mig(3, "c", C_SQL)], lambda _: None)
    assert tracked(path) == [(1, "a")] and "beta" not in tables(path) and "gamma" not in tables(path)  # 1 stays, 2 left nothing, 3 never ran
    done = MG.run(SqliteBackend(path), [mig(1, "a", A_SQL), mig(2, "b", B_SQL), mig(3, "c", C_SQL)], lambda _: None)
    assert [m.version for m in done] == [2, 3] and tracked(path) == [(1, "a"), (2, "b"), (3, "c")]


def test_two_runners_at_once_apply_each_migration_exactly_once(tmp_path):
    path = str(tmp_path / "m.db")
    migrations = [mig(1, "a", A_SQL), mig(2, "b", B_SQL)]
    backend = SqliteBackend(path)  # one shared lock, like the advisory lock
    results, errors = [], []

    def worker():
        try:
            results.append(len(MG.run(backend, migrations, lambda _: None)))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and sorted(results) == [0, 0, 0, 2] and tracked(path) == [(1, "a"), (2, "b")]


def test_pending_computes_the_remaining_migrations():
    ms = [mig(1, "a", A_SQL), mig(2, "b", B_SQL)]
    assert [m.version for m in MG.pending({}, ms)] == [1, 2]
    assert [m.version for m in MG.pending({1: ("a", ms[0].checksum)}, ms)] == [2]
    assert MG.pending({1: ("a", ms[0].checksum), 2: ("b", ms[1].checksum)}, ms) == []


# --------------------------------------------------------------------------- the PostgreSQL backend's statements (fake driver)


class FakeCursor:
    def __init__(self, rows=None):
        self.rows = rows or []

    def fetchall(self):
        return list(self.rows)

    def fetchone(self):
        return self.rows[0] if self.rows else None


class FakeConn:
    def __init__(self, log, applied=None, fail_on=None):
        self.log, self.applied, self.fail_on = log, applied or [], fail_on

    def execute(self, sql, params=None):
        self.log.append(("execute", re.sub(r"\s+", " ", sql).strip(), params))
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError("boom")
        if "FROM schema_migrations" in sql:
            return FakeCursor(self.applied)
        return FakeCursor()

    def transaction(self):
        log = self.log

        class Tx:
            def __enter__(self_inner):
                log.append(("begin", None, None))

            def __exit__(self_inner, exc_type, *rest):
                log.append(("rollback" if exc_type else "commit", None, None))
                return False
        return Tx()

    def close(self):
        self.log.append(("close", None, None))


def patch_connect(monkeypatch, conn):
    monkeypatch.setattr(MG.psycopg if hasattr(MG, "psycopg") else __import__("psycopg"), "connect", lambda *a, **k: conn)


def test_the_postgres_backend_locks_creates_the_tracking_table_and_applies_each_migration_in_a_transaction(monkeypatch):
    log = []
    patch_connect(monkeypatch, FakeConn(log))
    done = MG.apply_postgres("host=h", None, [mig(1, "a", A_SQL), mig(2, "b", B_SQL)])
    steps = [(kind, sql) for kind, sql, _ in log]
    lock = next(i for i, s in enumerate(steps) if s[1] and "pg_advisory_lock" in s[1])
    tracking = next(i for i, s in enumerate(steps) if s[1] and "CREATE TABLE IF NOT EXISTS schema_migrations" in s[1])
    first_ddl = next(i for i, s in enumerate(steps) if s[1] and s[1].startswith("CREATE TABLE alpha"))
    assert lock < tracking < first_ddl and [m.version for m in done] == [1, 2]
    kinds = [k for k, _ in steps]
    assert kinds.count("begin") == kinds.count("commit") == 2 and "rollback" not in kinds
    inserts = [e for e in log if e[1] and "INSERT INTO schema_migrations" in e[1]]
    assert [e[2][:2] for e in inserts] == [(1, "a"), (2, "b")] and all("VALUES (%s, %s, %s)" in e[1] for e in inserts)  # parameterised
    assert any(s[1] and "pg_advisory_unlock" in s[1] for s in steps) and steps[-1][0] == "close"  # always unlocked and closed


def test_a_failing_postgres_migration_rolls_back_unlocks_and_closes(monkeypatch):
    log = []
    patch_connect(monkeypatch, FakeConn(log, fail_on="CREATE TABLE beta"))
    with pytest.raises(RuntimeError):
        MG.apply_postgres("host=h", None, [mig(1, "a", A_SQL), mig(2, "b", B_SQL)])
    kinds = [k for k, _, _ in log]
    assert kinds.count("commit") == 1 and kinds.count("rollback") == 1  # 1 committed, 2 rolled back
    assert any(e[1] and "pg_advisory_unlock" in e[1] for e in log) and kinds[-1] == "close"
    assert not any(e[1] and "INSERT INTO schema_migrations" in e[1] and e[2][0] == 2 for e in log)  # no tracking row for the failed migration


def test_the_postgres_backend_skips_what_is_recorded_and_refuses_drift(monkeypatch):
    ms = [mig(1, "a", A_SQL), mig(2, "b", B_SQL)]
    log = []
    patch_connect(monkeypatch, FakeConn(log, applied=[(1, "a", ms[0].checksum)]))
    assert [m.version for m in MG.apply_postgres("host=h", None, ms)] == [2]
    log2 = []
    patch_connect(monkeypatch, FakeConn(log2, applied=[(1, "a", "0" * 64)]))
    with pytest.raises(MG.MigrationDrift):
        MG.apply_postgres("host=h", None, ms)
    assert not any(e[1] and e[1].startswith("CREATE TABLE alpha") for e in log2) and [k for k, _, _ in log2][-1] == "close"


def test_a_schema_is_created_and_selected_only_after_the_lock_is_held(monkeypatch):
    log = []
    patch_connect(monkeypatch, FakeConn(log))
    MG.apply_postgres("host=h", "t_schema_1", [mig(1, "a", A_SQL)])
    statements = [e[1] for e in log if e[1]]
    # the lock comes first: two runners creating the same schema at once collide (found against a real PostgreSQL)
    assert "pg_advisory_lock" in statements[0] and "pg_namespace" in statements[1] and statements[2] == 'CREATE SCHEMA "t_schema_1"' and statements[3] == 'SET search_path TO "t_schema_1"'
    for bad in ("x;drop", "a b", "1x"):
        with pytest.raises(MG.MigrationError):
            MG.apply_postgres("host=h", bad, [mig(1, "a", A_SQL)])


# --------------------------------------------------------------------------- the store waits for the migrations


class ReadyConn(FakeConn):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_the_store_starts_only_when_every_migration_is_recorded(monkeypatch):
    ms = MG.load_migrations()
    ready = [(m.version, m.name, m.checksum) for m in ms]
    monkeypatch.setattr(PGS.psycopg, "connect", lambda *a, **k: ReadyConn([], applied=ready))
    assert PGS.PostgresStore("host=h").backend == "postgresql"
    monkeypatch.setattr(PGS.psycopg, "connect", lambda *a, **k: ReadyConn([], applied=ready[:1]))
    with pytest.raises(MG.SchemaNotReady):
        PGS.PostgresStore("host=h")  # one migration missing, no waiting requested
    monkeypatch.setattr(PGS.psycopg, "connect", lambda *a, **k: ReadyConn([], applied=[]))
    with pytest.raises(MG.SchemaNotReady):
        PGS.PostgresStore("host=h")


def test_the_store_waits_for_a_migration_that_finishes_in_time_and_gives_up_otherwise(monkeypatch):
    ms = MG.load_migrations()
    ready = [(m.version, m.name, m.checksum) for m in ms]
    state = {"calls": 0}

    def connect(*a, **k):
        state["calls"] += 1
        return ReadyConn([], applied=ready if state["calls"] >= 4 else [])
    monkeypatch.setattr(PGS.psycopg, "connect", connect)
    sleeps, now = [], [0.0]

    def sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds
    MG.wait_until_current("host=h", None, wait_seconds=30, sleep=sleep, clock=lambda: now[0])
    assert state["calls"] == 4 and sleeps == [1.0, 1.0, 1.0]
    state["calls"] = -10**9  # never ready
    now[0] = 0.0
    with pytest.raises(MG.SchemaNotReady):
        MG.wait_until_current("host=h", None, wait_seconds=3, sleep=sleep, clock=lambda: now[0])


def test_an_unreachable_server_is_reported_as_such_not_as_a_missing_migration(monkeypatch):
    import psycopg

    def refuse(*a, **k):
        raise psycopg.OperationalError("connection refused")
    monkeypatch.setattr(PGS.psycopg, "connect", refuse)
    with pytest.raises(MG.SchemaNotReady, match="cannot connect to the database"):
        PGS.PostgresStore("host=h password=topsecretvalue")
    ticks = iter([0.0, 0.5, 1.5, 2.5, 3.5, 4.5])
    sleeps = []
    with pytest.raises(MG.SchemaNotReady, match="cannot connect"):
        MG.wait_until_current("host=h", None, wait_seconds=3, sleep=sleeps.append, clock=lambda: next(ticks))
    assert len(sleeps) >= 2  # it kept retrying until the budget ran out


def test_the_store_refuses_a_drifted_schema_immediately(monkeypatch):
    ms = MG.load_migrations()
    monkeypatch.setattr(PGS.psycopg, "connect", lambda *a, **k: ReadyConn([], applied=[(1, ms[0].name, "f" * 64), (2, ms[1].name, ms[1].checksum)]))
    with pytest.raises(MG.MigrationDrift):
        PGS.PostgresStore("host=h", wait_seconds=60)  # no waiting: waiting cannot fix drift


def test_open_store_applies_migrations_only_when_asked_and_otherwise_waits(monkeypatch):
    from ebr_api import store as ST
    calls = []
    monkeypatch.setattr(MG, "apply_postgres", lambda conninfo, schema, *a, **k: calls.append(("migrate", schema)))
    monkeypatch.setattr(PGS, "PostgresStore", lambda conninfo, **kw: calls.append(("store", kw)) or "store")
    base = {"EBR_DATABASE_URL": "postgresql://u:p@h/d", "EBR_DB_SCHEMA": "s1", "EBR_DB_WAIT_SECONDS": "7"}
    assert ST.open_store(None, base) == "store"
    assert calls == [("store", {"schema": "s1", "wait_seconds": 7.0})]  # waits, does not migrate
    calls.clear()
    assert ST.open_store(None, {**base, "EBR_DB_AUTO_MIGRATE": "1"}) == "store"
    assert calls == [("migrate", "s1"), ("store", {"schema": "s1", "wait_seconds": 7.0})]
    for bad in ({"EBR_DB_SCHEMA": "x;y"}, {"EBR_DB_WAIT_SECONDS": "-1"}, {"EBR_DB_WAIT_SECONDS": "9999"}):
        with pytest.raises(PGS.StoreConfigError):
            ST.open_store(None, {**base, **bad})


# --------------------------------------------------------------------------- command line


def run_cli(argv, env, monkeypatch, factory=None, apply_status=None):
    out = io.StringIO()
    code = MG.main(argv, env, out=out, sleep=lambda s: None, backend_factory=factory)
    return code, out.getvalue()


ENV = {"EBR_DB_HOST": "db.internal", "EBR_DB_PASSWORD": "topsecretvalue", "EBR_DB_WAIT_SECONDS": "0"}


def test_the_command_line_applies_migrations_through_the_backend_and_reports_them(monkeypatch, tmp_path):
    path = str(tmp_path / "cli.db")
    monkeypatch.setattr(MG, "load_migrations", lambda: [mig(1, "a", A_SQL), mig(2, "b", B_SQL)])  # the shipped files are PostgreSQL-only
    code, out = run_cli(["up"], ENV, monkeypatch, factory=lambda conninfo, schema: SqliteBackend(path))
    assert code == 0 and out.splitlines() == ["applied 0001_a", "applied 0002_b"]
    code, out = run_cli([], ENV, monkeypatch, factory=lambda conninfo, schema: SqliteBackend(path))
    assert code == 0 and "up to date (2 migrations)" in out


def test_the_command_line_never_prints_the_password_or_connection_string(monkeypatch, capsys):
    class Boom:
        def __init__(self, conninfo, schema):
            raise RuntimeError(f"cannot connect with {conninfo}")
    code, out = run_cli(["up"], ENV, monkeypatch, factory=Boom)
    captured = capsys.readouterr()
    assert code == 1 and "topsecretvalue" not in out + captured.err + captured.out and "RuntimeError" in captured.err
    code, out = run_cli(["up"], {"EBR_DB_HOST": "h"}, monkeypatch)
    assert code == 1 and "topsecretvalue" not in capsys.readouterr().err


def test_a_migration_error_is_a_clean_exit_code_one(monkeypatch, capsys):
    class Drift:
        def __init__(self, conninfo, schema):
            pass

        def session(self):
            raise MG.MigrationDrift("migration 0001_initial was changed after it was applied (checksum mismatch)")
    code, _ = run_cli(["up"], ENV, monkeypatch, factory=Drift)
    assert code == 1 and "changed after it was applied" in capsys.readouterr().err


# --------------------------------------------------------------------------- the local database helper and compose file


def load_db_helper():
    spec = importlib.util.spec_from_file_location("deploy_db", os.path.join(ROOT, "deploy", "db.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_helper_creates_the_secret_once_never_overwrites_it_and_never_prints_it(tmp_path, capsys):
    helper = load_db_helper()
    path = str(tmp_path / "secrets" / "pw.txt")
    assert helper.make_secret(path) is True
    first = open(path, encoding="utf-8").read()
    assert len(first) >= 40 and "\n" not in first
    assert helper.make_secret(path) is False and open(path, encoding="utf-8").read() == first  # untouched
    assert first not in capsys.readouterr().out
    if os.name != "nt":
        assert oct(os.stat(path).st_mode & 0o777) in ("0o644", "0o666")  # readable by the container users (Linux bind-mount); 0o666 is how Windows reports it


def test_the_helper_builds_the_test_url_with_proper_quoting_and_default_local_settings(tmp_path):
    helper = load_db_helper()
    pw = tmp_path / "pw.txt"
    pw.write_text("p@ss/word:1\n", encoding="utf-8")
    cfg = helper.settings({"EBR_DB_PASSWORD_FILE": str(pw)})
    assert (cfg["EBR_DB_HOST"], cfg["EBR_DB_PORT"], cfg["EBR_DB_NAME"], cfg["EBR_DB_USER"]) == ("127.0.0.1", "5433", "ebr", "ebr")
    assert helper.test_url(cfg) == "postgresql://ebr:p%40ss%2Fword%3A1@127.0.0.1:5433/ebr"


def test_the_helper_explains_when_docker_is_missing(monkeypatch, capsys):
    helper = load_db_helper()
    monkeypatch.setattr(helper, "docker_exe", lambda: None)  # never let a test reach a real Docker: the helper also looks in the Docker Desktop folder
    called = []
    monkeypatch.setattr(helper.subprocess, "call", lambda *a, **k: called.append(a) or 0)
    assert helper.docker_compose("up") == 2 and "Docker is not installed" in capsys.readouterr().err and called == []


def test_the_compose_file_has_a_persistent_volume_a_healthcheck_a_secret_and_no_public_ports_or_inline_credentials():
    text = open(os.path.join(ROOT, "compose.yaml"), encoding="utf-8").read()
    code = "\n".join(line for line in text.splitlines() if not line.strip().startswith("#"))
    assert "POSTGRES_PASSWORD_FILE: /run/secrets/ebr_db_password" in code and "file: ./secrets/ebr_db_password.txt" in code
    assert re.search(r"(?m)^\s*(EBR_DB_PASSWORD|POSTGRES_PASSWORD|EBR_DATABASE_URL):", code) is None  # only the *_FILE variables, never a value
    assert "ebr_pgdata:/var/lib/postgresql/data" in code and re.search(r"^volumes:\n  ebr_pgdata:", code, re.M)
    assert "healthcheck:" in code and "pg_isready" in code and "retries:" in code
    assert code.count("ports:") == 1  # exactly one service publishes anything (the frontend; see test_container_config.py): never PostgreSQL
    dev = open(os.path.join(ROOT, "compose.dev-db.yaml"), encoding="utf-8").read()
    dev_code = "\n".join(line for line in dev.splitlines() if not line.strip().startswith("#"))
    dev_ports = re.findall(r'-\s*"([^"]+)"', dev_code)
    assert dev_ports and all(p.startswith("127.0.0.1:") for p in dev_ports) and "services:\n  postgres:" in dev_code  # the dev-only override: loopback only
    assert "ollama" not in code.lower()  # the model server is never part of the stack


def test_secrets_and_local_environment_files_are_git_ignored_and_the_example_holds_no_secret():
    ignore = open(os.path.join(ROOT, ".gitignore"), encoding="utf-8").read().splitlines()
    assert "secrets/" in ignore and ".env" in ignore
    example = open(os.path.join(ROOT, ".env.example"), encoding="utf-8").read()
    assert "EBR_DB_PASSWORD_FILE=secrets/ebr_db_password.txt" in example
    assert not re.search(r"^EBR_(DATABASE_URL|DB_PASSWORD)=", example, re.M)


# --------------------------------------------------------------------------- against a real PostgreSQL (BLOCKED here: no server)


@pytest.fixture
def pg_schema():
    import psycopg
    schema = "m_" + uuid.uuid4().hex[:12]
    yield schema
    with psycopg.connect(PG_URL, autocommit=True) as db:
        db.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


@needs_pg
def test_real_postgres_migrations_apply_rerun_and_report_status(pg_schema):
    first = MG.apply_postgres(PG_URL, pg_schema)
    assert [m.label for m in first] == [m.label for m in MG.load_migrations()] and len(first) == 5
    assert MG.apply_postgres(PG_URL, pg_schema) == []  # safe to rerun
    applied, todo = MG.status_postgres(PG_URL, pg_schema)
    assert sorted(applied) == [1, 2, 3, 4, 5] and todo == []
    import psycopg
    with psycopg.connect(PG_URL, autocommit=True) as db:
        db.execute(f'SET search_path TO "{pg_schema}"')
        assert db.execute("SELECT to_regclass('chunks_workspace_doc_idx') IS NOT NULL").fetchone()[0] is True
        assert [r[0] for r in db.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()] == [1, 2, 3, 4, 5]


@needs_pg
def test_real_postgres_adopts_a_database_created_by_the_earlier_store_without_losing_data(pg_schema):
    import psycopg
    first = MG.load_migrations()[0]
    with psycopg.connect(PG_URL, autocommit=True) as db:  # simulate the phase-1 store: tables, no tracking table
        db.execute(f'CREATE SCHEMA "{pg_schema}"')
        db.execute(f'SET search_path TO "{pg_schema}"')
        db.execute(first.sql)
        db.execute("INSERT INTO documents VALUES ('d_000000000001', 'docs', 't', 'undated', 'x', 'h', 'now')")
    MG.apply_postgres(PG_URL, pg_schema, MG.load_migrations()[:3])  # 0004-0005 rewrite data tables and need a gate (tests/unit/test_migration_gates.py)
    with psycopg.connect(PG_URL, autocommit=True) as db:
        db.execute(f'SET search_path TO "{pg_schema}"')
        assert db.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1  # the row is still there
        assert db.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 3


@needs_pg
def test_real_postgres_refuses_drift_and_leaves_the_database_unchanged(pg_schema):
    MG.apply_postgres(PG_URL, pg_schema)
    tampered = [MG.Migration(m.version, m.name, m.sql + "\n-- edited", MG.checksum(m.sql + "\n-- edited")) for m in MG.load_migrations()]
    with pytest.raises(MG.MigrationDrift):
        MG.apply_postgres(PG_URL, pg_schema, tampered)
    with pytest.raises(MG.MigrationDrift):
        PGS.PostgresStore(PG_URL, schema=pg_schema) if False else MG.wait_until_current(PG_URL, pg_schema, migrations=tampered)


@needs_pg
def test_real_postgres_concurrent_runners_apply_each_migration_once(pg_schema):
    results, errors = [], []

    def worker():
        try:
            results.append(len(MG.apply_postgres(PG_URL, pg_schema)))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and sorted(results) == [0, 0, 0, 5]


@needs_pg
def test_real_postgres_a_failing_migration_leaves_no_trace_of_itself(pg_schema):
    good = MG.load_migrations()[:2]
    broken = good + [mig(3, "broken", "CREATE TABLE half_done (id INT);\nCREATE TABLE half_done (id INT);")]
    with pytest.raises(Exception):
        MG.apply_postgres(PG_URL, pg_schema, broken)
    applied, _ = MG.status_postgres(PG_URL, pg_schema, good)
    assert sorted(applied) == [1, 2]  # the earlier migrations stand; 3 left no tracking row
    import psycopg
    with psycopg.connect(PG_URL, autocommit=True) as db:
        db.execute(f'SET search_path TO "{pg_schema}"')
        assert db.execute("SELECT to_regclass('half_done') IS NULL").fetchone()[0] is True  # and no half-created table


@needs_pg
def test_real_postgres_the_store_waits_for_a_migration_started_late(pg_schema):
    timer = threading.Timer(2.0, lambda: MG.apply_postgres(PG_URL, pg_schema))
    timer.start()
    try:
        store = PGS.PostgresStore(PG_URL, schema=pg_schema, wait_seconds=30)
        assert store.counts(workspace_id=IDS.LEGACY_WORKSPACE_ID) == {"documents": 0, "chunks": 0, "queries": 0}
    finally:
        timer.join()
