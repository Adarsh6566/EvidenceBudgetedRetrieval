"""The enforced migration preflight: gated migrations (0004, 0005) refuse to run on data without a current, verified-backup gate.

The decision function is pure and tested everywhere. The real behaviour (locks, fingerprints, sessions, single use) needs PostgreSQL and runs when
``EBR_TEST_POSTGRES_URL`` names a DISPOSABLE server; each test works in its own schema.
"""

import datetime
import json
import os
import uuid

import pytest

from ebr_api import ids as IDS
from ebr_api import migrate as MG

PG_URL = os.environ.get("EBR_TEST_POSTGRES_URL", "").strip()
BLOCKED = "BLOCKED: no PostgreSQL server available; set EBR_TEST_POSTGRES_URL=postgresql://user:password@host:5432/dbname to run these tests"
needs_pg = pytest.mark.skipif(not PG_URL, reason=BLOCKED)
NOW = datetime.datetime(2026, 11, 12, 12, 0, tzinfo=datetime.timezone.utc)


def gate(**kw):
    base = {"remaining": [4, 5], "fingerprint": "f" * 64, "restore_verified": True, "expires_at": NOW + datetime.timedelta(minutes=10), "consumed_at": None}
    return {**base, **kw}


# --------------------------------------------------------------------------- pure decision


def test_a_valid_gate_allows_the_versions_it_covers():
    for version in (4, 5):
        MG.check_gate(gate(), version, "f" * 64, NOW)


@pytest.mark.parametrize("bad, reason", [
    (None, "no gate found"),
    (gate(consumed_at=NOW), "already used"),
    (gate(remaining=[5]), "already used"),
    (gate(expires_at=NOW - datetime.timedelta(seconds=1)), "expired"),
    (gate(expires_at=NOW), "expired"),
    (gate(restore_verified=False), "unverified backup restore"),
    (gate(fingerprint="0" * 64), "data changed"),
])
def test_every_way_a_gate_can_be_unusable_is_refused_with_its_reason(bad, reason):
    with pytest.raises(MG.GateRefused, match=reason):
        MG.check_gate(bad, 4, "f" * 64, NOW)


def test_the_fingerprint_digest_depends_on_counts_and_key_lists_only_and_is_stable():
    a = {"documents": {"count": 1, "md5": "x"}, "chunks": {"count": 2, "md5": "y"}, "queries": {"count": 0, "md5": ""}}
    same = {"queries": {"count": 0, "md5": ""}, "chunks": {"count": 2, "md5": "y"}, "documents": {"count": 1, "md5": "x"}}
    assert MG.fingerprint_digest(a) == MG.fingerprint_digest(same) and len(MG.fingerprint_digest(a)) == 64
    for table, field, value in (("documents", "count", 2), ("chunks", "md5", "z"), ("queries", "count", 1)):
        changed = json.loads(json.dumps(a))
        changed[table][field] = value
        assert MG.fingerprint_digest(changed) != MG.fingerprint_digest(a)


def test_the_gate_header_marks_a_migration_gated_only_when_it_is_a_comment_line():
    def gated(sql):
        return MG.Migration(9, "x", sql, MG.checksum(sql)).gated
    assert gated("-- gate: backup-verified\nSELECT 1;") and gated("-- 0009 title\n--  gate:  backup-verified  \nSELECT 1;")
    assert not gated("SELECT 1;") and not gated("SELECT '-- gate: backup-verified';") and not gated("-- gate: something-else\nSELECT 1;")
    editing = "-- gate: backup-verified\nSELECT 1;"
    assert MG.checksum(editing) != MG.checksum(editing.replace("-- gate: backup-verified\n", ""))  # removing the gate changes the checksum (drift is detected)


# --------------------------------------------------------------------------- real PostgreSQL


@pytest.fixture
def pg():
    import psycopg
    schema = "g_" + uuid.uuid4().hex[:12]
    MG.apply_postgres(PG_URL, schema, MG.load_migrations()[:3])  # the state of a database before this change, plus the additive auth tables
    yield schema
    with psycopg.connect(PG_URL, autocommit=True) as db:
        db.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def connect(schema):
    import psycopg
    conn = psycopg.connect(PG_URL, autocommit=True)
    conn.execute(f'SET search_path TO "{schema}"')
    return conn


QUERY_WITH_SOURCES = json.dumps({"question": "q", "citations": [{"doc_id": "d_000000000001"}, {"doc_id": "d_00000000000a", "quote": "x"}],
                                 "evidence_considered": [{"doc_id": "d_000000000001"}, {"doc_id": "d_000000000002"}, {"doc_id": "not-an-id"}, "string", 5]})


def seed(schema, queries=(QUERY_WITH_SOURCES, "not json at all", json.dumps({"citations": "oops", "evidence_considered": {"doc_id": "d_000000000001"}}), json.dumps([1, 2]))):
    with connect(schema) as db:
        for i in (1, 2):
            db.execute("INSERT INTO documents VALUES (%s, 'docs', %s, 'undated', 'text', 'h', '2026-11-01T00:00:00+00:00')", (f"d_00000000000{i}", f"t{i}"))
            db.execute("INSERT INTO chunks VALUES (%s, %s, 0, 'docs', 'h', 'x')", (f"c_00000000000{i}", f"d_00000000000{i}"))
        for text in queries:
            db.execute("INSERT INTO queries (created_at, question, policy, corpus_version, model_config, response_type, response_json) VALUES ('2026-11-01T00:00:00+00:00', 'q', 'p', 'v', '{}', 'answer', %s)", (text,))


def snapshot(schema):
    with connect(schema) as db:
        return MG.fingerprint_digest(MG.compute_fingerprint(db))


def gate_for(schema, versions=(4, 5), digest=None, **kw):
    with connect(schema) as db:
        MG.write_gate(db, versions, digest or MG.fingerprint_digest(MG.compute_fingerprint(db)), kw.pop("backup_file", "b.dump"), "a" * 64,
                      kw.pop("verified", True), **kw)


def applied(schema):
    return sorted(MG.status_postgres(PG_URL, schema)[0])


@needs_pg
def test_without_a_gate_a_database_with_data_is_refused_and_left_untouched(pg):
    seed(pg)
    before = snapshot(pg)
    with pytest.raises(MG.GateRefused, match="no gate found"):
        MG.apply_postgres(PG_URL, pg)
    assert applied(pg) == [1, 2, 3] and snapshot(pg) == before
    with connect(pg) as db:
        assert db.execute("SELECT count(*) FROM information_schema.columns WHERE table_schema = %s AND table_name = 'documents' AND column_name = 'workspace_id'",
                          (pg,)).fetchone()[0] == 0  # not even the first (expand) migration ran


@needs_pg
@pytest.mark.parametrize("how", ["wrong_fingerprint", "expired", "unverified", "stale_data", "wrong_versions"])
def test_a_gate_that_does_not_match_the_data_as_it_is_now_is_refused(pg, how):
    seed(pg)
    if how == "wrong_fingerprint":
        gate_for(pg, digest="0" * 64)
    elif how == "expired":
        gate_for(pg, ttl_seconds=-5)
    elif how == "unverified":
        gate_for(pg, verified=False)
    elif how == "wrong_versions":
        gate_for(pg, versions=(5,))
    else:
        gate_for(pg)
        with connect(pg) as db:  # the data changes AFTER the preflight
            db.execute("INSERT INTO documents VALUES ('d_000000000003', 'docs', 't3', 'undated', 'text', 'h', 'now')")
    with pytest.raises(MG.GateRefused):
        MG.apply_postgres(PG_URL, pg)
    assert applied(pg) == [1, 2, 3]


@needs_pg
def test_another_open_connection_blocks_a_gated_migration_even_with_a_valid_gate(pg):
    seed(pg)
    gate_for(pg)
    other = connect(pg)  # e.g. the backend still running
    try:
        with pytest.raises(MG.GateRefused, match="other client connection"):
            MG.apply_postgres(PG_URL, pg)
    finally:
        other.close()
    assert applied(pg) == [1, 2, 3]
    MG.apply_postgres(PG_URL, pg)  # once it is gone, the same gate works
    assert applied(pg) == [1, 2, 3, 4, 5]


@needs_pg
def test_a_good_gate_applies_both_gated_migrations_once_and_preserves_the_data(pg):
    seed(pg)
    before = snapshot(pg)
    gate_for(pg)
    assert [m.version for m in MG.apply_postgres(PG_URL, pg)] == [4, 5]
    assert snapshot(pg) == before  # the fingerprint is blind to the added columns, so verification can compare it
    with connect(pg) as db:
        assert db.execute("SELECT consumed_at IS NOT NULL, remaining FROM schema_migration_gates").fetchone() == (True, "")
        assert db.execute("SELECT count(*) FROM documents WHERE workspace_id = %s", (IDS.LEGACY_WORKSPACE_ID,)).fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM chunks WHERE workspace_id = %s", (IDS.LEGACY_WORKSPACE_ID,)).fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM queries WHERE workspace_id = %s", (IDS.LEGACY_WORKSPACE_ID,)).fetchone()[0] == 4
    assert MG.apply_postgres(PG_URL, pg) == []


@needs_pg
def test_a_consumed_gate_cannot_be_reused_for_a_later_gated_migration(pg):
    seed(pg)
    gate_for(pg)
    MG.apply_postgres(PG_URL, pg)
    extra = MG.load_migrations() + [MG.Migration(6, "later", "-- gate: backup-verified\nSELECT 1;", MG.checksum("-- gate: backup-verified\nSELECT 1;"))]
    with pytest.raises(MG.GateRefused, match="already used|no gate"):
        MG.apply_postgres(PG_URL, pg, extra)


@needs_pg
def test_a_gate_covers_exactly_the_versions_it_names_and_survives_between_them(pg):
    seed(pg)
    gate_for(pg, versions=(4,))
    migrations = MG.load_migrations()
    assert [m.version for m in MG.apply_postgres(PG_URL, pg, migrations[:4])] == [4]
    with pytest.raises(MG.GateRefused):
        MG.apply_postgres(PG_URL, pg, migrations)  # 5 is not covered by that gate
    assert applied(pg) == [1, 2, 3, 4]


@needs_pg
def test_an_empty_database_needs_no_gate_because_emptiness_is_established_under_the_lock(pg):
    assert [m.version for m in MG.apply_postgres(PG_URL, pg)] == [4, 5]


@needs_pg
def test_legacy_data_lands_in_the_legacy_workspace_with_sources_backfilled_and_the_database_enforces_the_rest(pg):
    import psycopg
    seed(pg)
    gate_for(pg)
    MG.apply_postgres(PG_URL, pg)
    with connect(pg) as db:
        sources = db.execute("SELECT query_id, doc_id FROM query_sources ORDER BY query_id, doc_id").fetchall()
        assert sources == [(1, "d_000000000001"), (1, "d_000000000002"), (1, "d_00000000000a")]  # citations + evidence, valid ids only; bad JSON shapes skipped
        assert db.execute("SELECT kind, owner_user_id FROM workspaces").fetchall() == [("legacy", None)]
        other = IDS.new_workspace_id()
        db.execute("INSERT INTO users (user_id, email, password_hash, created_at) VALUES (%s, 'a@example.org', 'x', 'now')", (IDS.new_user_id(),))
        owner = db.execute("SELECT user_id FROM users").fetchone()[0]
        db.execute("INSERT INTO workspaces VALUES (%s, %s, 'personal', 'now')", (other, owner))
        # the same public ids may exist in two workspaces ...
        db.execute("INSERT INTO documents (doc_id, source, title, visible_date, text, text_sha256, created_at, workspace_id) VALUES ('d_000000000001', 'docs', 't', 'u', 'x', 'h', 'n', %s)", (other,))
        db.execute("INSERT INTO chunks (chunk_id, doc_id, ordinal, source, header, text, workspace_id) VALUES ('c_000000000001', 'd_000000000001', 0, 'docs', 'h', 'x', %s)", (other,))
        # ... but a chunk can never point at another workspace's document, and ids must be well formed
        for sql, args in (
            ("INSERT INTO chunks (chunk_id, doc_id, ordinal, source, header, text, workspace_id) VALUES ('c_0000000000ff', 'd_000000000002', 0, 'docs', 'h', 'x', %s)", (other,)),
            ("INSERT INTO documents (doc_id, source, title, visible_date, text, text_sha256, created_at, workspace_id) VALUES ('d_0000000000aa', 'docs', 't', 'u', 'x', 'h', 'n', 'w_short')", ()),
            ("INSERT INTO documents (doc_id, source, title, visible_date, text, text_sha256, created_at) VALUES ('d_0000000000bb', 'docs', 't', 'u', 'x', 'h', 'n')", ()),
            ("INSERT INTO workspaces VALUES ('w_" + "0" * 32 + "x', NULL, 'legacy', 'n')", ()),
            ("INSERT INTO workspaces VALUES (%s, NULL, 'personal', 'n')", (IDS.new_workspace_id(),)),
        ):
            with pytest.raises(psycopg.errors.Error):
                db.execute(sql, args)
        # deleting a document does NOT remove the record of which answers used it
        db.execute("DELETE FROM documents WHERE workspace_id = %s AND doc_id = 'd_000000000001'", (IDS.LEGACY_WORKSPACE_ID,))
        assert db.execute("SELECT count(*) FROM query_sources WHERE doc_id = 'd_000000000001'").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM chunks WHERE workspace_id = %s", (IDS.LEGACY_WORKSPACE_ID,)).fetchone()[0] == 1  # its chunk went with it
        # deleting a query removes its source rows; deleting a user removes the workspace and everything in it
        db.execute("DELETE FROM queries WHERE query_id = 1")
        assert db.execute("SELECT count(*) FROM query_sources").fetchone()[0] == 0
        db.execute("DELETE FROM users WHERE user_id = %s", (owner,))
        assert db.execute("SELECT count(*) FROM workspaces WHERE workspace_id = %s", (other,)).fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM documents WHERE workspace_id = %s", (other,)).fetchone()[0] == 0
