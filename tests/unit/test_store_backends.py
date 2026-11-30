"""Both stores (SQLite and PostgreSQL) implement the same behaviour; store selection from the environment; backward compatibility.

PostgreSQL tests need a real server and run only when ``EBR_TEST_POSTGRES_URL`` names one (each test gets its own schema and drops it).
Without it they are reported as skipped with the reason "BLOCKED: ..." (run ``pytest -rs`` to see them); the same tests run unchanged on SQLite.
Everything else here (interface parity, selection, configuration, parameterised SQL, lazy driver import) needs no server.
"""

import datetime
import inspect
import json
import os
import sqlite3
import subprocess
import sys
import uuid

import pytest
from fastapi.testclient import TestClient

import api_support as A
import legacy_sqlite_schema as OLD
from ebr_api import ids as IDS
from ebr_api import ingest as IN
from ebr_api import migrate as MG
from ebr_api import postgres_store as PGS
from ebr_api import store as ST
from ebr_api.app import create_app

PG_URL = os.environ.get("EBR_TEST_POSTGRES_URL", "").strip()
BLOCKED = "BLOCKED: no PostgreSQL server available; set EBR_TEST_POSTGRES_URL=postgresql://user:password@host:5432/dbname to run these tests"
HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "code")


NOW = datetime.datetime(2026, 11, 11, 12, 0, tzinfo=datetime.timezone.utc)  # fixed, so the 30-day retention never makes these tests age
W = IDS.LEGACY_WORKSPACE_ID


@pytest.fixture(params=["sqlite", pytest.param("postgresql", marks=pytest.mark.skipif(not PG_URL, reason=BLOCKED))])
def store(request, tmp_path):
    if request.param == "sqlite":
        yield ST.SqliteStore(str(tmp_path / "s.sqlite3"), now=lambda: NOW)
        return
    import psycopg
    schema = "t_" + uuid.uuid4().hex[:12]
    MG.apply_postgres(PG_URL, schema)  # the schema is owned by the migrations, not by the store
    pg = PGS.PostgresStore(PG_URL, schema=schema, now=lambda: NOW)
    try:
        yield pg
    finally:
        with psycopg.connect(PG_URL, autocommit=True) as db:
            db.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def prepared(title="Orion Gateway", text=A.ORION, **kw):
    return IN.prepare_document(title, text, created_at="2026-11-10T00:00:00+00:00", **kw)


# --------------------------------------------------------------------------- behaviour shared by both backends


def test_a_new_store_is_empty(store):
    assert store.counts(workspace_id=W) == {"documents": 0, "chunks": 0, "queries": 0}
    assert store.documents(workspace_id=W) == [] and store.public_chunks(workspace_id=W) == [] and store.titles(workspace_id=W) == {}
    assert store.query(1, workspace_id=W) is None and store.document("d_000000000000", workspace_id=W) is None


def test_a_document_round_trips_and_adding_it_again_changes_nothing(store):
    doc, chunks = prepared()
    assert store.add_document(doc, chunks, workspace_id=W) is True
    assert store.add_document(doc, chunks, workspace_id=W) is False
    assert store.counts(workspace_id=W) == {"documents": 1, "chunks": len(chunks), "queries": 0}
    (listed,) = store.documents(workspace_id=W)
    assert listed == {"doc_id": doc["doc_id"], "source": "docs", "title": "Orion Gateway", "visible_date": "undated", "text_sha256": doc["text_sha256"],
                      "created_at": "2026-11-10T00:00:00+00:00", "chunks": len(chunks)}
    assert store.document(doc["doc_id"], workspace_id=W) == {k: listed[k] for k in ("doc_id", "source", "title", "visible_date", "text_sha256", "created_at")}
    assert "text" not in store.document(doc["doc_id"], workspace_id=W) and isinstance(listed["chunks"], int)
    assert store.titles(workspace_id=W) == {doc["doc_id"]: "Orion Gateway"}


def test_public_chunks_are_exactly_the_five_public_fields_sorted_by_id_and_verbatim(store):
    text = "\n\n".join(f"Statement number {i} says something specific about Item{i}." for i in range(8))
    first, chunks_a = prepared("Many", text, max_tokens=8)
    second, chunks_b = prepared("Orion Gateway")
    for doc, chunks in ((first, chunks_a), (second, chunks_b)):
        store.add_document(doc, chunks, workspace_id=W)
    public = store.public_chunks(workspace_id=W)
    assert len(public) == len(chunks_a) + len(chunks_b) and len(chunks_a) > 1
    assert all(sorted(c) == ["chunk_id", "doc_id", "header", "source", "text"] for c in public)
    assert [c["chunk_id"] for c in public] == sorted(c["chunk_id"] for c in public)
    by_id = {c["chunk_id"]: c for c in chunks_a + chunks_b}
    assert all(c["text"] == by_id[c["chunk_id"]]["text"] and c["header"] == by_id[c["chunk_id"]]["header"] for c in public)


def test_documents_are_listed_in_id_order(store):
    docs = [prepared(f"Doc {i}", f"The deployment region of Entity{i} is r-{i}.") for i in range(6)]
    for doc, chunks in docs:
        store.add_document(doc, chunks, workspace_id=W)
    listed = [d["doc_id"] for d in store.documents(workspace_id=W)]
    assert listed == sorted(listed) == sorted(doc["doc_id"] for doc, _ in docs)


def test_deleting_a_document_removes_its_chunks_and_nothing_else(store):
    (a, ca), (b, cb) = prepared("Orion Gateway"), prepared("Quartz Ledger", A.QUARTZ)
    store.add_document(a, ca, workspace_id=W)
    store.add_document(b, cb, workspace_id=W)
    assert store.delete_document(a["doc_id"], workspace_id=W) is True and store.delete_document(a["doc_id"], workspace_id=W) is False
    assert store.counts(workspace_id=W) == {"documents": 1, "chunks": len(cb), "queries": 0}
    assert {c["doc_id"] for c in store.public_chunks(workspace_id=W)} == {b["doc_id"]} and store.titles(workspace_id=W) == {b["doc_id"]: "Quartz Ledger"}
    assert store.delete_document("x'); DROP TABLE documents;--", workspace_id=W) is False and store.counts(workspace_id=W)["documents"] == 1


def test_unicode_quotes_and_long_text_are_stored_exactly(store):
    title = "Café Gateway's “plan” ✓ — 日本語"
    text = "The deployment region of Café Gateway is eu-1.\n\n" + ("Ünïcode ✓ line with 'quotes' and \"doubles\". " * 40)
    doc, chunks = prepared(title, text)
    store.add_document(doc, chunks, workspace_id=W)
    assert store.titles(workspace_id=W)[doc["doc_id"]] == title
    assert "".join(c["text"] for c in store.public_chunks(workspace_id=W)).replace("\n", "") != "" and all(c["text"] in text for c in store.public_chunks(workspace_id=W))


def record_of(**kw):
    return {"question": "q", "policy": "p", "corpus_version": "v", "model": {}, "response_type": "answer", **kw}


def test_queries_get_increasing_ids_and_round_trip_with_their_stored_json(store):
    record = {"question": "What is the region of Café?", "policy": "budgeted", "corpus_version": "v1", "model": {"model_id": "m", "params": {"think": "off"}},
              "response_type": "abstain", "abstention": {"category": "no_evidence", "evidence_based": True}, "citations": [{"chunk_text": "kept ✓"}],
              "usage": {"model_calls": 3}, "values": []}
    first = store.add_query("2026-11-10T01:00:00+00:00", record, workspace_id=W, user_id=None)
    second = store.add_query("2026-11-10T02:00:00+00:00", {**record, "response_type": "answer", "abstention": None, "values": ["x"]}, workspace_id=W, user_id=None)
    assert (first, second) == (1, 2) and isinstance(first, int)
    got = store.query(first, workspace_id=W)
    assert got == {**record, "query_id": first, "created_at": "2026-11-10T01:00:00+00:00"}
    assert store.query(second, workspace_id=W)["values"] == ["x"] and store.query(second, workspace_id=W)["abstention"] is None
    assert store.query(3, workspace_id=W) is None and store.counts(workspace_id=W)["queries"] == 2


def test_query_records_survive_deleting_every_document(store):
    doc, chunks = prepared()
    store.add_document(doc, chunks, workspace_id=W)
    qid = store.add_query("2026-11-10T00:00:00+00:00", record_of(citations=[{"chunk_text": "cited text", "doc_id": doc["doc_id"]}]), workspace_id=W, user_id=None)
    store.delete_document(doc["doc_id"], workspace_id=W)
    assert store.query(qid, workspace_id=W)["citations"][0]["chunk_text"] == "cited text" and store.counts(workspace_id=W) == {"documents": 0, "chunks": 0, "queries": 1}


def test_the_large_query_id_range_the_api_allows_is_safe(store):
    assert store.query(2**63 - 1, workspace_id=W) is None


def test_a_failed_add_document_rolls_back_completely(store):
    doc, chunks = prepared()
    broken = [dict(chunks[0]), dict(chunks[0])]  # the same chunk id twice violates the primary key
    with pytest.raises(Exception):
        store.add_document(doc, broken, workspace_id=W)
    assert store.counts(workspace_id=W) == {"documents": 0, "chunks": 0, "queries": 0}
    assert store.add_document(doc, chunks, workspace_id=W) is True  # the id is still free


def test_the_whole_api_flow_behaves_the_same_on_this_store(store):
    client = TestClient(create_app(A.provider(), store=store, use_environment=False, allowed_hosts=("testserver",)))
    assert client.get("/health").json()["store"] == store.backend
    A.ingest(client, "Orion Gateway", A.ORION)
    A.ingest(client, "Quartz Ledger", A.QUARTZ)
    answer = client.post("/query", json={"question": "What is the deployment region of Orion Gateway?"}).json()
    assert answer["values"] == ["eu-central"] and answer["citations"][0]["quote_verified"] is True
    stored = client.get(f"/queries/{answer['query_id']}").json()
    assert stored["query_id"] == answer["query_id"] and stored["citations"] == answer["citations"] and stored["corpus_version"] == answer["corpus_version"]
    abstain = client.post("/query", json={"question": "What is the tier of Quartz Ledger?", "policy": "budgeted"}).json()
    assert abstain["abstention"]["category"] == "no_evidence" and abstain["query_id"] == answer["query_id"] + 1
    doc_ids = [d["doc_id"] for d in client.get("/documents").json()["documents"]]
    for doc_id in doc_ids:
        assert client.delete(f"/documents/{doc_id}").status_code == 200
    assert client.get(f"/queries/{answer['query_id']}").json()["citations"] == answer["citations"]
    assert client.post("/query", json={"question": "What is the deployment region of Orion Gateway?"}).status_code == 409


def test_a_second_store_object_on_the_same_database_sees_the_same_data(store, tmp_path):
    doc, chunks = prepared()
    store.add_document(doc, chunks, workspace_id=W)
    if store.backend == "sqlite":
        again = ST.SqliteStore(store.path)
    else:
        again = PGS.PostgresStore(PG_URL, schema=store._schema)
    assert again.documents(workspace_id=W) == store.documents(workspace_id=W) and again.public_chunks(workspace_id=W) == store.public_chunks(workspace_id=W)


# --------------------------------------------------------------------------- the two stores have one interface (no server needed)


def test_both_stores_expose_the_same_methods_with_the_same_signatures():
    everything = ST.STORE_INTERFACE + ST.WORKSPACE_METHODS + ST.ADMIN_METHODS + ST.AUTH_METHODS
    for name in everything:
        sqlite_sig = inspect.signature(getattr(ST.SqliteStore, name))
        pg_sig = inspect.signature(getattr(PGS.PostgresStore, name))
        assert list(sqlite_sig.parameters) == list(pg_sig.parameters), name
        assert [(n, p.kind, p.default) for n, p in sqlite_sig.parameters.items()] == [(n, p.kind, p.default) for n, p in pg_sig.parameters.items()], name
    public = lambda cls: {n for n, v in vars(cls).items() if callable(v) and not n.startswith("_")}  # noqa: E731
    assert public(PGS.PostgresStore) == set(everything) and public(ST.SqliteStore) == set(everything)
    assert ST.SqliteStore.backend == "sqlite" and PGS.PostgresStore.backend == "postgresql"


def test_every_workspace_method_requires_the_workspace_as_a_keyword_without_a_default():
    for cls in (ST.SqliteStore, PGS.PostgresStore):
        for name in ST.STORE_INTERFACE + ST.WORKSPACE_METHODS:
            parameter = inspect.signature(getattr(cls, name)).parameters["workspace_id"]
            assert parameter.kind is inspect.Parameter.KEYWORD_ONLY and parameter.default is inspect.Parameter.empty, (cls.__name__, name)
        for name in ST.ADMIN_METHODS:
            assert "workspace_id" not in inspect.signature(getattr(cls, name)).parameters or name == "purge_workspace"


def test_the_service_uses_only_the_documented_store_interface():
    source = open(os.path.join(CODE, "ebr_api", "service.py"), encoding="utf-8").read()
    import re
    used = set(re.findall(r"self\.store\.(\w+)\(", source))
    assert used and used <= set(ST.STORE_INTERFACE) | set(ST.WORKSPACE_METHODS)


# --------------------------------------------------------------------------- backward compatibility (SQLite)


def test_the_historical_store_name_and_defaults_still_work(tmp_path):
    assert ST.Store is ST.SqliteStore and ST.DEFAULT_DB == os.path.join("data", "app", "ebr_api.sqlite3")


# --------------------------------------------------------------------------- selection from the environment


def test_sqlite_is_the_default_and_an_explicit_path_always_wins(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    store = ST.open_store(None, {})
    assert isinstance(store, ST.SqliteStore) and os.path.exists(os.path.join("data", "app", "ebr_api.sqlite3"))
    env_db = str(tmp_path / "from_env.sqlite3")
    assert ST.open_store(None, {"EBR_API_DB": env_db}).path == env_db
    explicit = str(tmp_path / "explicit.sqlite3")
    both = {"EBR_API_DB": env_db, "EBR_DATABASE_URL": "postgresql://u:p@h/d", "EBR_DB_HOST": "h"}
    assert ST.open_store(explicit, both).path == explicit  # an explicit path never touches PostgreSQL


def test_postgres_is_selected_only_by_its_own_variables_and_receives_the_assembled_connection_info(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(PGS, "PostgresStore", lambda conninfo, **kw: seen.append(conninfo) or "pg-store")
    assert ST.open_store(None, {"EBR_DATABASE_URL": "postgresql://ebr:pw@db.internal:5432/ebrdb"}) == "pg-store"
    assert "host=db.internal" in seen[0] and "dbname=ebrdb" in seen[0] and "connect_timeout=5" in seen[0]
    secret = tmp_path / "pw.txt"
    secret.write_text("s3cret p@ss'word\n", encoding="utf-8")
    assert ST.open_store(None, {"EBR_DB_HOST": "postgres", "EBR_DB_PASSWORD_FILE": str(secret)}) == "pg-store"
    import psycopg.conninfo as ci
    parts = ci.conninfo_to_dict(seen[1])
    assert parts == {"host": "postgres", "port": "5432", "dbname": "ebr", "user": "ebr", "password": "s3cret p@ss'word", "connect_timeout": "5"}  # the quote and @ survive
    assert ST.postgres_requested({"EBR_DB_HOST": " "}) is False and ST.postgres_requested({}) is False and ST.postgres_requested({"EBR_API_DB": "x"}) is False


def test_configuration_errors_are_clear_and_never_contain_the_password(tmp_path):
    secret = tmp_path / "pw.txt"
    secret.write_text("topsecretvalue", encoding="utf-8")
    bad = [{"EBR_DATABASE_URL": "mysql://u:topsecretvalue@h/d"}, {"EBR_DB_HOST": "h"}, {"EBR_DB_HOST": "h", "EBR_DB_PASSWORD_FILE": str(tmp_path / "missing.txt")},
           {"EBR_DB_HOST": "h", "EBR_DB_PASSWORD": "topsecretvalue", "EBR_DB_PORT": "99999"}, {"EBR_DB_HOST": "h", "EBR_DB_PASSWORD": "topsecretvalue", "EBR_DB_PORT": "x"},
           {"EBR_DB_HOST": "h", "EBR_DB_PASSWORD": "topsecretvalue", "EBR_DB_CONNECT_TIMEOUT": "0"}, {"EBR_DATABASE_URL": "postgresql://u:topsecretvalue@h/d", "EBR_DB_CONNECT_TIMEOUT": "abc"}]
    for env in bad:
        with pytest.raises(PGS.StoreConfigError) as info:
            PGS.conninfo_from_env(env)
        assert "topsecretvalue" not in str(info.value), env


def test_the_password_file_wins_over_the_variable_and_a_trailing_newline_is_removed(tmp_path):
    secret = tmp_path / "pw.txt"
    secret.write_text("from-file\r\n", encoding="utf-8")
    import psycopg.conninfo as ci
    parts = ci.conninfo_to_dict(PGS.conninfo_from_env({"EBR_DB_HOST": "h", "EBR_DB_PASSWORD_FILE": str(secret), "EBR_DB_PASSWORD": "from-env"}))
    assert parts["password"] == "from-file"


def test_the_postgres_driver_is_never_imported_for_sqlite_use(tmp_path):
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from ebr_api.store import open_store; s = open_store(sys.argv[2], {}); s.counts(workspace_id='w_' + '0' * 32); "
            "assert 'psycopg' not in sys.modules and 'ebr_api.postgres_store' not in sys.modules, sorted(m for m in sys.modules if 'psycopg' in m or 'postgres' in m); print('ok')")
    result = subprocess.run([sys.executable, "-I", "-c", code, CODE, str(tmp_path / "lazy.sqlite3")], capture_output=True, text=True)
    assert result.returncode == 0 and result.stdout.strip() == "ok", result.stderr


def test_create_app_reads_the_store_choice_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    app = create_app(A.provider(), env={"EBR_API_DB": str(tmp_path / "chosen.sqlite3")}, use_environment=False, allowed_hosts=("testserver",))
    assert app.state.service.store.path == str(tmp_path / "chosen.sqlite3")
    assert TestClient(app).get("/health").json()["store"] == "sqlite"


# --------------------------------------------------------------------------- PostgreSQL statements, checked without a server


class FakeCursor:
    def __init__(self, rows=None, rowcount=0):
        self.rows, self.rowcount = rows or [], rowcount

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return list(self.rows)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def executemany(self, sql, params):
        self.owner.log.append(("executemany", sql, list(params)))


class FakeConnection:
    def __init__(self, log, script):
        self.log, self.script = log, script

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.log.append(("close", None, None))
        return False

    def execute(self, sql, params=None):
        self.log.append(("execute", sql, params))
        for needle, cursor in self.script:
            if needle in sql:
                return cursor
        return FakeCursor()

    def cursor(self):
        cursor = FakeCursor()
        cursor.owner = self
        return cursor


def ready_rows():
    return FakeCursor([(m.version, m.name, m.checksum) for m in MG.load_migrations()])


def fake_pg(monkeypatch, script=()):
    log = []
    full = [("FROM schema_migrations", ready_rows())] + list(script)  # the store's readiness check sees a fully migrated database
    monkeypatch.setattr(PGS.psycopg, "connect", lambda *a, **k: FakeConnection(log, list(full)))
    return log


def test_postgres_statements_are_parameterised_and_values_never_appear_in_sql_text(monkeypatch):
    log = fake_pg(monkeypatch, [("FROM workspaces", FakeCursor([(1,)])), ("ON CONFLICT", FakeCursor([{"doc_id": "x"}])), ("RETURNING query_id", FakeCursor([{"query_id": 7}])),
                                ("DELETE", FakeCursor(rowcount=1))])
    store = PGS.PostgresStore("host=h")
    doc, chunks = prepared("Evil'; DROP TABLE documents;--", "The deployment region of Evil Node is e-1.")
    assert store.add_document(doc, chunks, workspace_id=W) is True
    assert store.add_query("t", {"question": "q'; --", "policy": "p", "corpus_version": "v", "model": {}, "response_type": "answer"}, workspace_id=W, user_id=None) == 7
    assert store.delete_document("x'; DROP TABLE chunks;--", workspace_id=W) is True
    sql_text = "\n".join(entry[1] for entry in log if entry[1])
    for hostile in ("DROP TABLE documents;--", "q'; --", "DROP TABLE chunks;--"):
        assert hostile not in sql_text
    insert = next(e for e in log if e[0] == "execute" and "INSERT INTO documents" in e[1])
    assert "ON CONFLICT (workspace_id, doc_id) DO NOTHING RETURNING doc_id" in insert[1] and insert[2]["workspace_id"] == W and insert[2]["title"] == "Evil'; DROP TABLE documents;--"
    assert any(e[0] == "executemany" and "INSERT INTO chunks" in e[1] for e in log)
    assert all(e[0] != "execute" or "%s" in e[1] or "%(" in e[1] or e[2] is None for e in log)


def test_a_conflicting_postgres_insert_stores_no_chunks_and_returns_false(monkeypatch):
    log = fake_pg(monkeypatch, [("FROM workspaces", FakeCursor([(1,)])), ("ON CONFLICT", FakeCursor([]))])
    store = PGS.PostgresStore("host=h")
    doc, chunks = prepared()
    assert store.add_document(doc, chunks, workspace_id=W) is False
    assert not any(e[0] == "executemany" for e in log)


def test_the_first_migration_still_matches_the_first_sqlite_layout():
    import re
    def columns(sql):
        out = {}
        for table, body in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\);", sql, re.S):
            out[table] = [part.strip().split()[0] for part in re.split(r",\s*(?![^()]*\))", body) if part.strip()]
        return out
    initial = MG.load_migrations()[0].sql
    assert columns(initial) == columns(OLD.OLD_SCHEMA)
    assert "GENERATED ALWAYS AS IDENTITY" in initial and "AUTOINCREMENT" not in initial


@pytest.mark.skipif(not PG_URL, reason=BLOCKED)
def test_the_final_postgres_schema_and_the_final_sqlite_schema_have_the_same_tables_and_columns(tmp_path):
    import psycopg
    schema = "p_" + uuid.uuid4().hex[:12]
    MG.apply_postgres(PG_URL, schema)
    try:
        with psycopg.connect(PG_URL, autocommit=True) as db:
            rows = db.execute("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = %s", (schema,)).fetchall()
        pg = {}
        for table, column in rows:
            pg.setdefault(table, set()).add(column)
        pg.pop("schema_migrations", None)
        pg.pop("schema_migration_gates", None)
    finally:
        with psycopg.connect(PG_URL, autocommit=True) as db:
            db.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
    store = ST.SqliteStore(str(tmp_path / "fresh.sqlite3"))
    with sqlite3.connect(store.path) as db:
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        lite = {n: {r[1] for r in db.execute(f"PRAGMA table_info({n})")} for n in names}
    assert pg == lite


def test_the_postgres_store_refuses_odd_schema_names_and_hides_the_connection_string(monkeypatch):
    fake_pg(monkeypatch)
    for bad in ("a b", "x;drop", "1abc", 'q"uote', ""):
        with pytest.raises(PGS.StoreConfigError):
            PGS.PostgresStore("host=h password=topsecretvalue", schema=bad)
    store = PGS.PostgresStore("host=h password=topsecretvalue", schema="ok_schema_1")
    assert "topsecretvalue" not in repr(store) and "topsecretvalue" not in str(vars(store).get("_schema"))
