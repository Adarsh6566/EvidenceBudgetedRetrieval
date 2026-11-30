"""Cross-workspace isolation at the store level (and through the service bound to one workspace), on BOTH backends.

Acceptance criteria ISO-1 .. ISO-10 of the Phase 0 specification that the store layer can prove. (ISO-5/ISO-6 for the per-workspace RUNTIME, with its own
caches, ledgers and the model queue, are repeated against the registry in Phase 2; here one service serves both workspaces through its registry.)

PostgreSQL runs only when ``EBR_TEST_POSTGRES_URL`` names a DISPOSABLE server; each test gets its own schema.
"""

import ast
import datetime
import inspect
import os
import re
import sqlite3
import threading
import uuid

import pytest

import api_support as A
from ebr_api.auth import WorkspaceContext
import pg_roles_support as P
from ebr_api import roles as R
from ebr_api import ids as IDS
from ebr_api import ingest as IN
from ebr_api import migrate as MG
from ebr_api import postgres_store as PGS
from ebr_api import service as SV
from ebr_api import store as ST

PG_URL = os.environ.get("EBR_TEST_POSTGRES_URL", "").strip()
BLOCKED = "BLOCKED: no PostgreSQL server available; set EBR_TEST_POSTGRES_URL=postgresql://user:password@host:5432/dbname to run these tests"
NOW = datetime.datetime(2026, 11, 11, 12, 0, tzinfo=datetime.timezone.utc)
STAMP = "2026-11-10T00:00:00+00:00"
HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "code")

ORION_EU = "# Orion Gateway\n\nThe deployment region of Orion Gateway is eu-central.\n\nThe service tier of Orion Gateway is tier-2."
ORION_US = "# Orion Gateway\n\nThe deployment region of Orion Gateway is us-east.\n\nThe service tier of Orion Gateway is tier-9."


class World:
    def __init__(self, store, a, b, admin=None):
        self.store, self.a, self.b = store, a["workspace_id"], b["workspace_id"]
        self.admin = admin or store  # purging accounts is an ADMIN-role operation when the roles are in force
        self.user_a, self.user_b = a["user_id"], b["user_id"]

    def add(self, workspace, title="Orion Gateway", text=ORION_EU):
        doc, chunks = IN.prepare_document(title, text, created_at=STAMP)
        assert self.store.add_document(doc, chunks, workspace_id=workspace) is True
        return doc, chunks

    def record(self, doc_id=None, question="q", **extra):
        citations = [{"doc_id": doc_id, "chunk_text": "cited"}] if doc_id else []
        return {"question": question, "policy": "p", "corpus_version": "v", "model": {}, "response_type": "answer", "citations": citations, **extra}

    def query(self, workspace, user=None, when=STAMP, **kw):
        return self.store.add_query(when, self.record(**kw), workspace_id=workspace, user_id=user)

    def scalar(self, sql, *args):
        marker = "%s" if self.store.backend == "postgresql" else "?"
        with self.store._connect() as db:
            row = db.execute(sql.replace("?", marker), args).fetchone()
            return row[0] if not isinstance(row, dict) else next(iter(row.values()))

    def admin_scalar(self, sql, *args):
        """Like ``scalar`` but as the administrator role (the runtime role may not read every table, e.g. the audit log)."""
        marker = "%s" if self.admin.backend == "postgresql" else "?"
        with self.admin._connect() as db:
            row = db.execute(sql.replace("?", marker), args).fetchone()
            return row[0] if not isinstance(row, dict) else next(iter(row.values()))

    def run(self, sql, *args):
        marker = "%s" if self.store.backend == "postgresql" else "?"
        with self.store._connect() as db:
            db.execute(sql.replace("?", marker), args)


@pytest.fixture(params=["sqlite", pytest.param("postgresql", marks=pytest.mark.skipif(not PG_URL, reason=BLOCKED)),
                        pytest.param("postgresql-roles", marks=pytest.mark.skipif(not P.AVAILABLE, reason=P.SKIP_REASON))])
def world(request, tmp_path):
    """sqlite; postgresql as the superuser; postgresql-roles = the SAME tests with the backend connected as ebr_runtime (and account purges as ebr_admin)."""
    admin = None
    if request.param == "sqlite":
        store = ST.SqliteStore(str(tmp_path / "w.sqlite3"), now=lambda: NOW)
        cleanup = None
    elif request.param == "postgresql":
        import psycopg
        schema = "i_" + uuid.uuid4().hex[:12]
        MG.apply_postgres(PG_URL, schema)
        store = PGS.PostgresStore(PG_URL, schema=schema, now=lambda: NOW)

        def cleanup():
            with psycopg.connect(PG_URL, autocommit=True) as db:
                db.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
    else:
        P.provision_cluster()
        schema = P.new_schema_name("i_")
        P.prepare_schema(schema)
        store = PGS.PostgresStore(P.conninfo_for(R.RUNTIME), schema=schema, now=lambda: NOW)
        admin = PGS.PostgresStore(P.conninfo_for(R.ADMIN), schema=schema, now=lambda: NOW)

        def cleanup():
            P.drop_schema(schema)
    a = store.create_user_with_workspace(email="alice@example.org", password_hash="x", created_at=STAMP)
    b = store.create_user_with_workspace(email="bob@example.org", password_hash="x", created_at=STAMP)
    try:
        yield World(store, a, b, admin)
    finally:
        if cleanup:
            cleanup()


# --------------------------------------------------------------------------- ISO-1  canary corpora: every path returns only the caller's own data


class Bound:
    """One workspace's view of the ONE shared service of the world: what a request for that workspace's principal does."""

    def __init__(self, service, workspace):
        self.service, self.ctx = service, WorkspaceContext(workspace, None)

    def query(self, question, policy="hybrid-k3-suff"):
        return self.service.query(self.ctx, question, policy)

    def get_query(self, query_id):
        return self.service.get_query(self.ctx, query_id)

    @property
    def corpus_version(self):
        return self.service.corpus_version(self.ctx)


def service_for(world, workspace):
    if not hasattr(world, "service"):
        world.service = SV.Service(world.store, A.provider())  # ONE service, many workspaces: the registry keeps them apart
    return Bound(world.service, workspace)


def check_no_leak(store, a, b):
    """The properties ISO-1 asserts; also used (ISO-10) against a deliberately broken store to prove the checks have teeth."""
    for mine, theirs in ((a, b), (b, a)):
        chunk_ids = {c["chunk_id"] for c in store.public_chunks(workspace_id=mine)}
        assert chunk_ids and chunk_ids.isdisjoint({c["chunk_id"] for c in store.public_chunks(workspace_id=theirs)})
        texts = " ".join(c["text"] for c in store.public_chunks(workspace_id=mine))
        assert ("eu-central" in texts) != ("us-east" in texts), "a workspace sees exactly its own canary value"
        assert len(store.documents(workspace_id=mine)) == 1 and len(store.titles(workspace_id=mine)) == 1


def test_iso1_each_workspace_answers_from_and_cites_only_its_own_corpus(world):
    world.add(world.a, text=ORION_EU)
    world.add(world.b, text=ORION_US)
    check_no_leak(world.store, world.a, world.b)
    answers = {}
    for name, workspace in (("a", world.a), ("b", world.b)):
        service = service_for(world, workspace)
        answers[name] = service.query("What is the deployment region of Orion Gateway?")
    assert answers["a"]["values"] == ["eu-central"] and answers["b"]["values"] == ["us-east"]
    for name, forbidden in (("a", ("us-east", "tier-9")), ("b", ("eu-central", "tier-2"))):
        everything = repr(answers[name]["citations"]) + repr(answers[name]["evidence_considered"]) + repr(answers[name]["retrieval"])
        assert not any(word in everything for word in forbidden), name
    assert answers["a"]["corpus_version"] != answers["b"]["corpus_version"]
    assert set(c["chunk_id"] for c in answers["a"]["evidence_considered"]) <= {c["chunk_id"] for c in world.store.public_chunks(workspace_id=world.a)}


# --------------------------------------------------------------------------- ISO-2  identical documents never merge


def test_iso2_the_same_document_in_two_workspaces_is_two_independent_rows(world):
    doc_a, chunks_a = world.add(world.a)
    doc_b, chunks_b = world.add(world.b)
    assert doc_a["doc_id"] == doc_b["doc_id"] and [c["chunk_id"] for c in chunks_a] == [c["chunk_id"] for c in chunks_b]  # same public ids ...
    assert world.store.add_document(doc_a, chunks_a, workspace_id=world.a) is False  # (idempotent within a workspace)
    assert world.store.delete_document(doc_a["doc_id"], workspace_id=world.a) is True  # ... but A's delete
    assert world.store.documents(workspace_id=world.a) == [] and world.store.public_chunks(workspace_id=world.a) == []
    assert [d["doc_id"] for d in world.store.documents(workspace_id=world.b)] == [doc_b["doc_id"]]  # leaves B's copy and chunks untouched
    assert len(world.store.public_chunks(workspace_id=world.b)) == len(chunks_b) and world.store.titles(workspace_id=world.b) == {doc_b["doc_id"]: "Orion Gateway"}


# --------------------------------------------------------------------------- ISO-3  query ids cannot be enumerated across workspaces


def test_iso3_a_foreign_query_id_behaves_exactly_like_a_missing_one(world):
    mine = [world.query(world.a, question=f"a{i}") for i in range(3)]
    theirs = [world.query(world.b, question=f"b{i}") for i in range(3)]
    assert sorted(mine + theirs) == list(range(1, 7))
    service_a, service_b = service_for(world, world.a), service_for(world, world.b)
    for qid in range(1, 12):
        assert (world.store.query(qid, workspace_id=world.a) is not None) == (qid in mine)
        assert (world.store.query(qid, workspace_id=world.b) is not None) == (qid in theirs)
        if qid not in mine:
            with pytest.raises(SV.NotFound) as foreign_or_missing:
                service_a.get_query(qid)
            assert foreign_or_missing.value.status == 404 and str(foreign_or_missing.value) == f"no query {qid}"  # the same text for another user's id and an unused id
    assert service_b.get_query(theirs[0])["question"] == "b0"
    assert {q["query_id"] for q in world.store.queries(workspace_id=world.a)} == set(mine)


# --------------------------------------------------------------------------- ISO-4  foreign deletes change nothing


def test_iso4_deleting_another_workspaces_objects_returns_not_found_and_changes_nothing(world):
    doc, _ = world.add(world.a)
    qid = world.query(world.a, doc_id=doc["doc_id"])
    before = (world.store.documents(workspace_id=world.a), world.store.public_chunks(workspace_id=world.a), world.store.counts(workspace_id=world.a))
    assert world.store.delete_document(doc["doc_id"], workspace_id=world.b) is False
    assert world.store.delete_document(doc["doc_id"], workspace_id=world.b, purge_history=True) is False
    assert world.store.delete_query(qid, workspace_id=world.b) is False
    assert world.store.delete_queries_citing(doc["doc_id"], workspace_id=world.b) == 0
    assert world.store.clear_queries(workspace_id=world.b) == 0 and world.store.prune_queries(workspace_id=world.b) == 0
    assert (world.store.documents(workspace_id=world.a), world.store.public_chunks(workspace_id=world.a), world.store.counts(workspace_id=world.a)) == before
    assert world.store.query(qid, workspace_id=world.a) is not None


# --------------------------------------------------------------------------- ISO-5  one workspace's activity is invisible to another


def test_iso5_activity_in_one_workspace_leaves_the_other_workspaces_view_unchanged(world):
    world.add(world.b, text=ORION_US)
    service_b = service_for(world, world.b)
    view = lambda: (world.store.documents(workspace_id=world.b), world.store.titles(workspace_id=world.b), world.store.public_chunks(workspace_id=world.b),  # noqa: E731
                    world.store.counts(workspace_id=world.b), world.store.queries(workspace_id=world.b), service_b.corpus_version)
    before = view()
    doc, _ = world.add(world.a, text=ORION_EU)
    world.add(world.a, title="Quartz Ledger", text=A.QUARTZ)
    world.query(world.a, doc_id=doc["doc_id"])
    service_a = service_for(world, world.a)
    service_a.query("What is the deployment region of Orion Gateway?")
    world.store.delete_document(doc["doc_id"], workspace_id=world.a)
    world.store.clear_queries(workspace_id=world.a)
    assert view() == before


# --------------------------------------------------------------------------- ISO-6  concurrent writers into two workspaces stay apart


def test_iso6_concurrent_writes_into_two_workspaces_never_cross(world):
    errors = []

    def work(workspace, tag):
        try:
            for i in range(6):
                doc, chunks = IN.prepare_document(f"{tag} {i}", f"The deployment region of Entity{tag}{i} is r-{tag}{i}.", created_at=STAMP)
                world.store.add_document(doc, chunks, workspace_id=workspace)
                world.store.add_query(STAMP, world.record(doc_id=doc["doc_id"], question=f"{tag}{i}"), workspace_id=workspace, user_id=None)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=work, args=pair) for pair in ((world.a, "aa"), (world.b, "bb")) * 2]  # each workspace is written by two threads at once
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    for workspace, tag in ((world.a, "aa"), (world.b, "bb")):
        titles = set(world.store.titles(workspace_id=workspace).values())
        assert titles == {f"{tag} {i}" for i in range(6)}
        assert {q["question"] for q in world.store.queries(workspace_id=workspace, limit=200)} == {f"{tag}{i}" for i in range(6)}


# --------------------------------------------------------------------------- ISO-7  store scoping: unknown, malformed and missing workspaces


def test_iso7_an_unknown_workspace_reads_as_empty_and_cannot_be_written(world):
    ghost = IDS.new_workspace_id()
    world.add(world.a)
    s = world.store
    assert s.documents(workspace_id=ghost) == [] and s.public_chunks(workspace_id=ghost) == [] and s.titles(workspace_id=ghost) == {}
    assert s.counts(workspace_id=ghost) == {"documents": 0, "chunks": 0, "queries": 0} and s.queries(workspace_id=ghost) == [] and s.query(1, workspace_id=ghost) is None
    doc, chunks = IN.prepare_document("T", "A fact is here.", created_at=STAMP)
    with pytest.raises(ST.UnknownWorkspace):
        s.add_document(doc, chunks, workspace_id=ghost)
    with pytest.raises(ST.UnknownWorkspace):
        s.add_query(STAMP, world.record(), workspace_id=ghost, user_id=None)


@pytest.mark.parametrize("bad", ["", "w_short", "W_" + "0" * 32, "w_" + "0" * 32 + "\n", None, 5, "u_" + "0" * 32, "w_" + "0" * 31 + "x"])
def test_iso7_a_malformed_workspace_id_is_refused_before_any_sql_runs(world, bad):
    s = world.store
    for call in (lambda: s.documents(workspace_id=bad), lambda: s.public_chunks(workspace_id=bad), lambda: s.counts(workspace_id=bad), lambda: s.query(1, workspace_id=bad),
                 lambda: s.queries(workspace_id=bad), lambda: s.delete_document("d_000000000000", workspace_id=bad), lambda: s.clear_queries(workspace_id=bad)):
        with pytest.raises(IDS.InvalidIdentifier):
            call()


def test_iso7_leaving_the_workspace_out_is_a_type_error_never_a_global_read(world):
    for name in ST.STORE_INTERFACE + ST.WORKSPACE_METHODS:
        method = getattr(world.store, name)
        with pytest.raises(TypeError):
            if name == "add_document":
                method({}, [])
            elif name == "add_query":
                method("t", {}, user_id=None)
            elif name in ("delete_document", "document", "query", "delete_query", "delete_queries_citing"):
                method("x")
            else:
                method()


# --------------------------------------------------------------------------- ISO-8  the database itself refuses cross-workspace rows


def test_iso8_the_database_refuses_rows_that_cross_workspaces_or_name_none(world):
    doc, chunks = world.add(world.a)
    c = chunks[0]
    chunk_cols = "(workspace_id, chunk_id, doc_id, ordinal, source, header, text)"
    doc_cols = "(workspace_id, doc_id, source, title, visible_date, text, text_sha256, created_at)"
    attempts = [
        (f"INSERT INTO chunks {chunk_cols} VALUES (?, 'c_0000000000ff', ?, 0, 'docs', 'h', 'x')", (world.b, doc["doc_id"])),  # B's chunk under A's document
        (f"INSERT INTO documents {doc_cols} VALUES ('w_short', 'd_0000000000aa', 'docs', 't', 'u', 'x', 'h', 'n')", ()),  # malformed workspace
        (f"INSERT INTO documents {doc_cols} VALUES (?, 'd_0000000000ab', 'docs', 't', 'u', 'x', 'h', 'n')", (IDS.new_workspace_id(),)),  # a workspace that does not exist
        (f"INSERT INTO chunks {chunk_cols} VALUES (?, ?, ?, 0, 'docs', 'h', 'x')", (world.a, c["chunk_id"], doc["doc_id"])),  # duplicate chunk id in the workspace
        ("INSERT INTO query_sources (workspace_id, query_id, doc_id) VALUES (?, 999, 'd_0000000000ac')", (world.a,)),  # a source for a query that does not exist
        ("INSERT INTO query_sources (workspace_id, query_id, doc_id) VALUES (?, 1, 'bad')", (world.a,)),
    ]
    qid = world.query(world.a)
    attempts.append(("INSERT INTO query_sources (workspace_id, query_id, doc_id) VALUES (?, ?, 'd_0000000000ad')", (world.b, qid)))  # B's source row for A's query
    for sql, args in attempts:
        with pytest.raises(Exception) as caught:
            world.run(sql, *args)
        assert "constraint" in str(caught.value).lower() or "violates" in str(caught.value).lower() or "check" in str(caught.value).lower() or "foreign" in str(caught.value).lower(), sql
    assert world.store.counts(workspace_id=world.a)["chunks"] == len(chunks) and world.store.counts(workspace_id=world.b)["chunks"] == 0
    with pytest.raises(Exception):  # and no insert may leave the workspace out
        world.run("INSERT INTO documents (doc_id, source, title, visible_date, text, text_sha256, created_at) VALUES ('d_0000000000ae', 'docs', 't', 'u', 'x', 'h', 'n')")


# --------------------------------------------------------------------------- ISO-9  purging an account leaves nothing behind


def test_iso9_purging_a_user_removes_every_trace_in_every_table_and_nothing_of_the_other(world):
    doc, _ = world.add(world.a)
    world.add(world.b, text=ORION_US)
    qa = world.query(world.a, user=world.user_a, doc_id=doc["doc_id"])
    world.query(world.b, user=world.user_b)
    result = world.admin.purge_user(world.user_a)
    assert result == {"user": 1, "workspace_id": world.a}
    for table in ("documents", "chunks", "queries", "query_sources", "workspaces"):
        assert world.scalar(f"SELECT COUNT(*) FROM {table} WHERE workspace_id = ?", world.a) == 0, table
    assert world.scalar("SELECT COUNT(*) FROM users WHERE user_id = ?", world.user_a) == 0 and world.store.user_by_id(world.user_a) is None
    assert world.store.query(qa, workspace_id=world.a) is None
    assert len(world.store.documents(workspace_id=world.b)) == 1 and world.store.counts(workspace_id=world.b)["queries"] == 1
    assert world.store.user_by_id(world.user_b)["workspace_id"] == world.b
    assert world.admin.purge_user(world.user_a) == {"user": 0, "workspace_id": None}  # repeating it is harmless


def test_purging_the_legacy_workspace_is_an_explicit_admin_action_that_spares_the_users(world):
    world.add(IDS.LEGACY_WORKSPACE_ID, text=ORION_EU)
    removed = world.admin.purge_workspace(IDS.LEGACY_WORKSPACE_ID)
    assert removed["documents"] == 1 and removed["workspace"] == 1 and world.admin.global_counts()["users"] == 2


# --------------------------------------------------------------------------- ISO-10  the checks have teeth: a leaky store fails them


class LeakySqlite(ST.SqliteStore):
    """A store that forgot the workspace filter in ONE method (the mistake the tests exist to catch)."""

    def public_chunks(self, *, workspace_id):
        ids_checked = IDS.check_workspace_id(workspace_id)
        assert ids_checked
        with self._connect() as db:
            return [dict(r) for r in db.execute("SELECT chunk_id, doc_id, source, header, text FROM chunks ORDER BY chunk_id")]


def test_iso10_a_store_that_forgets_one_workspace_filter_is_caught(tmp_path):
    leaky = LeakySqlite(str(tmp_path / "leaky.sqlite3"), now=lambda: NOW)
    a = leaky.create_user_with_workspace(email="a@example.org", password_hash="x", created_at=STAMP)
    b = leaky.create_user_with_workspace(email="b@example.org", password_hash="x", created_at=STAMP)
    for who, text in ((a, ORION_EU), (b, ORION_US)):
        doc, chunks = IN.prepare_document("Orion Gateway", text, created_at=STAMP)
        leaky.add_document(doc, chunks, workspace_id=who["workspace_id"])
    with pytest.raises(AssertionError):
        check_no_leak(leaky, a["workspace_id"], b["workspace_id"])
    honest = ST.SqliteStore(str(tmp_path / "honest.sqlite3"), now=lambda: NOW)
    a2 = honest.create_user_with_workspace(email="a@example.org", password_hash="x", created_at=STAMP)
    b2 = honest.create_user_with_workspace(email="b@example.org", password_hash="x", created_at=STAMP)
    for who, text in ((a2, ORION_EU), (b2, ORION_US)):
        doc, chunks = IN.prepare_document("Orion Gateway", text, created_at=STAMP)
        honest.add_document(doc, chunks, workspace_id=who["workspace_id"])
    check_no_leak(honest, a2["workspace_id"], b2["workspace_id"])  # the same check passes on a correct store


# --------------------------------------------------------------------------- the static lint over the SQL


def sql_strings(path, skip):
    """``(function, string)`` for every string constant inside a method of the module's classes that looks like SQL."""
    tree = ast.parse(open(path, encoding="utf-8").read())
    out = []
    for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
        for fn in (n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name not in skip):
            for node in ast.walk(fn):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.search(r"\b(SELECT|INSERT|UPDATE|DELETE)\b", node.value):
                    out.append((fn.name, node.value))
    return out


@pytest.mark.parametrize("module", ["store.py", "postgres_store.py"])
def test_every_statement_on_the_workspace_tables_names_the_workspace_except_the_pinned_admin_methods(module):
    skip = set(ST.ADMIN_METHODS) | set(ST.AUTH_METHODS) | {"__init__", "_connect", "_require_workspace", "_user"}
    checked = 0
    for function, sql in sql_strings(os.path.join(CODE, "ebr_api", module), skip):
        if re.search(r"\b(documents|chunks|queries|query_sources)\b", sql):
            checked += 1
            assert "workspace_id" in sql, (module, function, sql[:80])
    assert checked >= 15


@pytest.mark.parametrize("cls", [ST.SqliteStore, PGS.PostgresStore])
def test_the_methods_without_a_workspace_argument_are_exactly_the_pinned_admin_and_account_ones(cls):
    unscoped = {n for n, v in vars(cls).items() if callable(v) and not n.startswith("_") and "workspace_id" not in inspect.signature(v).parameters}
    assert unscoped == (set(ST.ADMIN_METHODS) - {"purge_workspace"}) | (set(ST.AUTH_METHODS) - {"audit"})  # audit() only RECORDS a workspace id in a content-free log line
    assert "workspace_id" in inspect.signature(cls.purge_workspace).parameters  # it names the one workspace it removes


def test_the_service_names_the_workspace_in_every_store_call():
    tree = ast.parse(open(os.path.join(CODE, "ebr_api", "service.py"), encoding="utf-8").read())
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Attribute)
             and n.func.value.attr == "store"]
    assert len(calls) >= 8
    for call in calls:
        assert any(k.arg == "workspace_id" for k in call.keywords), (call.func.attr, call.lineno)


# --------------------------------------------------------------------------- query sources, history deletion and retention (spec section A4)


def test_a_stored_query_lists_every_document_it_used_citations_and_evidence_alike(world):
    d1, _ = world.add(world.a)
    d2, _ = world.add(world.a, title="Quartz Ledger", text=A.QUARTZ)
    record = world.record(doc_id=d1["doc_id"], evidence_considered=[{"doc_id": d2["doc_id"], "chunk_text": "x"}, {"doc_id": d1["doc_id"]}, {"junk": 1}])
    qid = world.store.add_query(STAMP, record, workspace_id=world.a, user_id=None)
    assert world.scalar("SELECT COUNT(*) FROM query_sources WHERE workspace_id = ? AND query_id = ?", world.a, qid) == 2
    assert ST.source_doc_ids(world.store.query(qid, workspace_id=world.a)) == sorted([d1["doc_id"], d2["doc_id"]])  # the property: record and rows agree


def test_deleting_a_document_keeps_the_answers_by_default_and_purge_history_removes_them(world):
    doc, _ = world.add(world.a)
    other, _ = world.add(world.a, title="Quartz Ledger", text=A.QUARTZ)
    used, unrelated = world.query(world.a, doc_id=doc["doc_id"]), world.query(world.a, doc_id=other["doc_id"])
    foreign = world.query(world.b, doc_id=doc["doc_id"])  # B has an answer whose snapshot names the same public doc id
    assert world.store.delete_document(doc["doc_id"], workspace_id=world.a) is True
    assert world.store.query(used, workspace_id=world.a) is not None  # the default keeps history (it expires on its own, after 30 days)
    assert world.scalar("SELECT COUNT(*) FROM query_sources WHERE workspace_id = ? AND doc_id = ?", world.a, doc["doc_id"]) == 1  # and still knows what it used
    assert world.store.delete_queries_citing(doc["doc_id"], workspace_id=world.a) == 1  # so the answers can be removed AFTER the document is gone
    assert world.store.query(used, workspace_id=world.a) is None and world.store.query(unrelated, workspace_id=world.a) is not None
    assert world.store.query(foreign, workspace_id=world.b) is not None  # another workspace's answer is never touched
    world.add(world.a)  # re-ingested: same public ids
    third = world.query(world.a, doc_id=doc["doc_id"])
    assert world.store.delete_document(doc["doc_id"], workspace_id=world.a, purge_history=True) is True  # purge in the same transaction
    assert world.store.query(third, workspace_id=world.a) is None and world.store.query(unrelated, workspace_id=world.a) is not None


def test_history_listing_paging_single_delete_and_clear(world):
    qids = [world.query(world.a, question=f"q{i}") for i in range(5)]
    world.query(world.b, question="other")
    listed = world.store.queries(workspace_id=world.a, limit=2)
    assert [q["query_id"] for q in listed] == qids[::-1][:2] and set(listed[0]) == {"query_id", "created_at", "question", "policy", "response_type", "abstention_category"}
    assert [q["query_id"] for q in world.store.queries(workspace_id=world.a, limit=10, before=qids[2])] == [qids[1], qids[0]]
    for bad in (0, 201, True, "5", None):
        with pytest.raises(ValueError):
            world.store.queries(workspace_id=world.a, limit=bad)
    assert world.store.delete_query(qids[0], workspace_id=world.a) is True and world.store.delete_query(qids[0], workspace_id=world.a) is False
    assert world.store.clear_queries(workspace_id=world.a) == 4 and world.store.counts(workspace_id=world.b)["queries"] == 1


def raw_query(world, workspace, when):
    """A stored answer inserted WITHOUT the pruning that add_query does, to look at the read-side rule on its own."""
    world.run("INSERT INTO queries (workspace_id, created_at, question, policy, corpus_version, model_config, response_type, response_json) "
              "VALUES (?, ?, 'q', 'p', 'v', '{}', 'answer', '{\"question\": \"q\"}')", workspace, when)
    return world.scalar("SELECT MAX(query_id) FROM queries WHERE workspace_id = ?", workspace)


def test_thirty_day_retention_hides_expired_history_at_once_and_deletes_it_on_write_and_on_demand(world):
    old = (NOW - datetime.timedelta(days=31)).isoformat(timespec="seconds")
    edge = (NOW - datetime.timedelta(days=30)).isoformat(timespec="seconds")  # exactly 30 days old: expired
    fresh = (NOW - datetime.timedelta(days=29, hours=23)).isoformat(timespec="seconds")
    expired, at_edge, live = (raw_query(world, world.a, w) for w in (old, edge, fresh))
    other_old = raw_query(world, world.b, old)
    assert world.store.query(expired, workspace_id=world.a) is None and world.store.query(at_edge, workspace_id=world.a) is None  # invisible although still stored
    assert world.store.query(live, workspace_id=world.a) is not None
    assert [q["query_id"] for q in world.store.queries(workspace_id=world.a)] == [live] and world.store.counts(workspace_id=world.a)["queries"] == 1
    assert world.scalar("SELECT COUNT(*) FROM queries WHERE workspace_id = ?", world.a) == 3
    world.query(world.a, when=STAMP)  # a new answer deletes THIS workspace's expired records ...
    assert world.scalar("SELECT COUNT(*) FROM queries WHERE workspace_id = ?", world.a) == 2
    assert world.scalar("SELECT COUNT(*) FROM queries WHERE workspace_id = ?", world.b) == 1  # ... and only this workspace's
    assert world.store.prune_queries(workspace_id=world.b) == 1 and world.store.prune_queries(workspace_id=world.b) == 0 and other_old
    raw_query(world, world.b, old)
    assert world.admin.prune_all_queries() == 1


def test_accounts_normalise_the_email_refuse_duplicates_and_expose_their_workspace(world):
    user = world.store.user_by_email("  ALICE@Example.org ")
    assert user["user_id"] == world.user_a and user["workspace_id"] == world.a and user["is_active"] is True and user["password_hash"] == "x"
    assert world.store.user_by_id(world.user_a)["email"] == "alice@example.org" and world.store.user_by_email("nobody@example.org") is None
    with pytest.raises(ST.DuplicateEmail):
        world.store.create_user_with_workspace(email="ALICE@example.org", password_hash="y", created_at=STAMP)
    for bad in ("", "no-at-sign", "a b@example.org", "x" * 300 + "@e.org"):
        with pytest.raises(ValueError):
            world.store.create_user_with_workspace(email=bad, password_hash="y", created_at=STAMP)
    assert world.admin.global_counts()["users"] == 2  # the failed attempts left nothing behind (no orphan workspace)
    assert world.admin.global_counts()["workspaces"] == 3


def test_a_default_free_clock_is_utc_now_and_the_cutoff_format_matches_created_at():
    assert ST.cutoff_text(NOW) == "2026-10-12T12:00:00+00:00"
    assert re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$", ST.cutoff_text(ST.utc_now()))
