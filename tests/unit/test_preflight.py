"""The migration preflight and verification, end to end: the gate that makes a backup-verified migration impossible to skip.

The first half uses a fake container client. The second half (``live``) uses the DISPOSABLE cluster only: a database at the pre-workspace schema with real rows is
preflighted (real backup, real scratch restore), migrated by the real runner, and verified; and every way a gate can be missing, expired, stale or reused is tried.
"""

import datetime
import json
import os
import uuid

import pytest

import pg_roles_support as P
from ebr_api import ids as IDS
from ebr_api import migrate as MG
from ebr_api import roles as R
from test_backup_restore import B, Fake, PG_URL, load_db_helper, live, url_for
import importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
spec = importlib.util.spec_from_file_location("preflight_tool", os.path.join(ROOT, "deploy", "preflight.py"))
PF = importlib.util.module_from_spec(spec)
spec.loader.exec_module(PF)
NOW = datetime.datetime(2026, 11, 17, 12, 0, tzinfo=datetime.timezone.utc)
CFG = {"EBR_DB_USER": "ebr", "EBR_DB_NAME": "ebr"}
live_roles = pytest.mark.skipif(not (PG_URL and P.ALLOWED), reason=P.SKIP_REASON)


# --------------------------------------------------------------------------- with a fake container client


class PFFake(Fake):
    """Answers the questions the preflight and the verification ask, with settable results."""

    def __init__(self, versions="1,2,3", others="0", restored_differs=False, changes_during=False, restore_fails=False, **kw):
        super().__init__(**kw)
        self.versions, self.others, self.restored_differs, self.changes_during, self.restore_fails = versions, others, restored_differs, changes_during, restore_fails
        self.live_reads = 0
        self.gate_row = ""
        self.stray, self.schema, self.legacy, self.empty = "0", "3|4|2", "1", "0"
        self.dropped = []

    def __call__(self, args, stdin_path=None, stdin_text=None, stdout_path=None, extra_env=None):
        sql = args[-1] if args and args[0] == "psql" and "-c" in args else ""
        database = args[args.index("-d") + 1] if "-d" in args else ""
        if args[0] == "psql" and "DROP DATABASE" in sql:
            self.calls.append(list(args))
            self.dropped.append(sql)
            return 0, "", ""
        if args[0] == "pg_restore" and "--list" not in args and self.restore_fails:
            self.calls.append(list(args))
            return 1, "", "restore exploded"
        if sql.startswith("SELECT to_regclass('schema_migrations')"):
            return self._ok(args, "t")
        if sql.startswith("SELECT coalesce(string_agg(version"):
            return self._ok(args, self.versions)
        if "pg_stat_activity" in sql:
            return self._ok(args, self.others)
        if sql.startswith("SELECT to_regclass('"):
            return self._ok(args, "t")
        if "md5(string_agg" in sql:
            if "preflight" in database and self.restored_differs:
                return self._ok(args, "documents|9|zzz\nchunks|2|bbb\nqueries|3|ccc")
            if "preflight" not in database:
                self.live_reads += 1
                if self.changes_during and self.live_reads >= 2:
                    return self._ok(args, "documents|2|aaa2\nchunks|2|bbb\nqueries|3|ccc")
            return self._ok(args, "documents|1|aaa\nchunks|2|bbb\nqueries|3|ccc")
        if sql.startswith("SELECT fingerprint, backup_file"):
            return self._ok(args, self.gate_row)
        if sql.startswith("SELECT (SELECT count(*) FROM documents WHERE workspace_id <>"):
            return self._ok(args, self.stray)
        if sql.startswith("SELECT (SELECT count(*) FROM information_schema.columns"):
            return self._ok(args, self.schema)
        if sql.startswith("SELECT count(*) FROM workspaces WHERE workspace_id"):
            return self._ok(args, self.legacy)
        if sql.startswith("SELECT (SELECT count(*) FROM documents) + (SELECT count(*) FROM chunks)"):
            return self._ok(args, self.empty)
        return super().__call__(args, stdin_path=stdin_path, stdin_text=stdin_text, stdout_path=stdout_path, extra_env=extra_env)

    def _ok(self, args, out):
        self.calls.append(list(args))
        return 0, out, ""

    def ran(self, word):
        return [c for c in self.calls if word in " ".join(c)]


FINGERPRINT = {"documents": {"count": 1, "md5": "aaa"}, "chunks": {"count": 2, "md5": "bbb"}, "queries": {"count": 3, "md5": "ccc"}}


def run_preflight(tmp_path, fake, **kw):
    lines = []
    result = PF.preflight(fake, CFG, directory=str(tmp_path / "b"), now=NOW, log=lines.append, **kw)
    return result, lines


def test_a_database_with_nothing_gated_pending_writes_no_gate_and_makes_no_backup(tmp_path):
    fake = PFFake(versions="1,2,3,4,5")
    result, lines = run_preflight(tmp_path, fake)
    assert result is None and "nothing to do" in lines[-1]
    assert not fake.ran("pg_dump") and not getattr(fake, "scripts", [])


def test_the_preflight_backs_up_test_restores_and_only_then_writes_a_gate_for_exactly_that_data(tmp_path):
    fake = PFFake()
    result, lines = run_preflight(tmp_path, fake)
    digest = MG.fingerprint_digest(FINGERPRINT)
    assert result["versions"] == [4, 5] and result["digest"] == digest and os.path.exists(result["backup"]) and os.path.exists(result["backup"] + ".meta.json")
    kinds = [c[0] if c[0] in ("pg_dump", "pg_restore") else ("create" if "CREATE DATABASE" in " ".join(c) else ("drop" if "DROP DATABASE" in " ".join(c) else "other")) for c in fake.calls]
    last_restore = max(i for i, k in enumerate(kinds) if k == "pg_restore")
    assert kinds.index("pg_dump") < kinds.index("create") < last_restore < kinds.index("drop")  # backup, scratch restore, scratch dropped
    gate = fake.scripts[-1]
    assert "INSERT INTO schema_migration_gates" in gate and f"'{digest}'" in gate and "'4,5'" in gate and "true" in gate and "make_interval(secs => 900)" in gate
    assert f"'{B.sha256_of(result['backup'])}'" in gate and os.path.basename(result["backup"]) in gate
    assert any("same fingerprint" in l for l in lines) and any("usable once" in l for l in lines)


@pytest.mark.parametrize("kwargs, message", [
    ({"others": "2"}, "2 other client connection"),
    ({"restored_differs": True}, "restored to DIFFERENT contents"),
    ({"changes_during": True}, "data changed while the preflight ran"),
    ({"restore_fails": True}, "does not restore"),
])
def test_every_failed_check_writes_no_gate_and_removes_its_scratch_database(tmp_path, kwargs, message):
    fake = PFFake(**kwargs)
    with pytest.raises(PF.PreflightError, match=message):
        run_preflight(tmp_path, fake)
    assert not any("schema_migration_gates" in s for s in getattr(fake, "scripts", []))
    if "others" not in kwargs:
        assert fake.dropped  # a scratch database was created and dropped
    else:
        assert not fake.ran("pg_dump") and not fake.ran("CREATE DATABASE")  # refused before doing anything


def test_a_gate_is_never_built_from_unvalidated_values():
    good = dict(versions=[4, 5], digest="a" * 64, backup_file="ebr-20261117T120000Z.dump", backup_sha256="b" * 64, verified=True, ttl_seconds=900)
    script = PF.gate_script(**good)
    assert len(script) == 3 and "OWNER TO ebr_owner" in script[1] and "rolname = 'ebr_owner'" in script[1]  # the gate table belongs to the owner role when the roles exist
    for bad in ({"digest": "A" * 64}, {"digest": "a" * 63}, {"backup_sha256": "x" * 64}, {"backup_file": "x'; DROP TABLE users;--.dump"}, {"backup_file": "../x.dump"},
                {"backup_file": ""}, {"versions": ["4"]}):
        with pytest.raises(PF.PreflightError):
            PF.gate_script(**{**good, **bad})


def test_verification_passes_only_when_every_check_passes_and_says_what_to_restore_otherwise(tmp_path):
    digest = MG.fingerprint_digest(FINGERPRINT)
    gate = f"{digest}|ebr-20261117T120000Z.dump|{'c' * 64}|4,5|2026-11-17 12:05:00"
    lines = []
    ok = PFFake(versions="1,2,3,4,5")
    ok.gate_row = gate
    assert PF.verify_migration(ok, CFG, log=lines.append) is True and all(l.startswith("PASS") for l in lines) and len(lines) == 5
    for tweak, text in ((("gate_row", gate.replace(digest, "0" * 64)), "FAIL  data equals"), (("stray", "7"), "7 row(s) are outside"), (("schema", "2|4|2"), "FAIL  constraints"),
                        (("legacy", "0"), "FAIL  the legacy")):
        bad = PFFake(versions="1,2,3,4,5")
        bad.gate_row = gate
        setattr(bad, *tweak)
        lines = []
        assert PF.verify_migration(bad, CFG, log=lines.append) is False and any(text in l for l in lines)
    mismatch = PFFake(versions="1,2,3,4,5")
    mismatch.gate_row = gate.replace(digest, "0" * 64)
    lines = []
    PF.verify_migration(mismatch, CFG, log=lines.append)
    assert any("ebr-20261117T120000Z.dump" in l and "c" * 64 in l and "restore" in l for l in lines)  # names the verified backup
    pending = PFFake(versions="1,2,3")
    lines = []
    assert PF.verify_migration(pending, CFG, log=lines.append) is False and lines == ["FAIL  migrations applied: [1, 2, 3] (expected [1, 2, 3, 4, 5])"]
    nogate = PFFake(versions="1,2,3,4,5")
    assert PF.verify_migration(nogate, CFG, log=lambda _: None) is True  # no gate is fine only for empty tables
    nogate.empty = "5"
    assert PF.verify_migration(nogate, CFG, log=lambda _: None) is False


def test_the_commands_refuse_the_default_project_without_production_and_map_failures_to_exit_codes(tmp_path):
    fake = PFFake()
    errors = []
    assert PF.cli("preflight", [], fake, CFG, env={}, out=lambda _: None, err=errors.append) == 2 and "--production" in errors[0] and fake.calls == []
    errors = []
    assert PF.cli("preflight", [], PFFake(others="1"), CFG, env={"COMPOSE_PROJECT_NAME": "ebrdev", "EBR_BACKUP_DIR": str(tmp_path)}, out=lambda _: None, err=errors.append,
                  secret_file=str(tmp_path / "none")) == 1 and "preflight failed" in errors[0]
    ok = PFFake(versions="1,2,3,4,5")
    ok.empty = "5"  # no gate was used, yet the tables hold rows: verification must fail
    assert PF.cli("verify-migration", [], ok, CFG, out=lambda _: None) == 1
    ok.empty = "0"
    assert PF.cli("verify-migration", [], ok, CFG, out=lambda _: None) == 0
    assert PF.cli("nonsense", [], fake, CFG, err=lambda _: None) == 2


# --------------------------------------------------------------------------- a real database at the pre-workspace schema, on the disposable cluster


@pytest.fixture
def old(tmp_path):
    import psycopg
    db = load_db_helper()
    tag = "ebrt_" + uuid.uuid4().hex[:8]
    name = tag + "_old"
    admin = psycopg.connect(PG_URL, autocommit=True)
    admin.execute(f'CREATE DATABASE "{name}"')
    MG.apply_postgres(url_for(name), None, MG.load_migrations()[:3])  # exactly what the production database will look like before this release
    with psycopg.connect(url_for(name), autocommit=True) as conn:
        for i in range(3):
            conn.execute("INSERT INTO documents (doc_id, source, title, visible_date, text, text_sha256, created_at) VALUES (%s, 'docs', %s, 'undated', 'text', %s, 'n')",
                         (f"d_{i:012x}", f"Title {i}", f"{i:064d}"))
            conn.execute("INSERT INTO chunks (chunk_id, doc_id, ordinal, source, header, text) VALUES (%s, %s, 0, 'docs', 'h', 'x')", (f"c_{i:012x}", f"d_{i:012x}"))
        for i in range(2):
            conn.execute("INSERT INTO queries (created_at, question, policy, corpus_version, model_config, response_type, response_json) VALUES ('n', 'q', 'p', 'v', '{}', 'a', %s)",
                         (json.dumps({"question": "q", "citations": [{"doc_id": f"d_{i:012x}"}]}),))
    box = type("Old", (), {})()
    box.name, box.url, box.exec, box.user, box.dir = name, url_for(name), db.container_exec, db.settings()["EBR_DB_USER"], str(tmp_path / "backups")
    box.cfg = {"EBR_DB_USER": box.user, "EBR_DB_NAME": name}
    box.names = lambda: [r[0] for r in admin.execute("SELECT datname FROM pg_database WHERE datname LIKE %s ORDER BY 1", (tag + "%",)).fetchall()]
    box.tag = tag

    def gates():
        with psycopg.connect(url_for(name), autocommit=True) as conn:  # closed again: an open connection would make the next migration refuse (rightly)
            return conn.execute("SELECT versions, remaining, restore_verified, consumed_at IS NOT NULL FROM schema_migration_gates ORDER BY gate_id").fetchall()

    box.gates = gates
    try:
        yield box
    finally:
        for n in box.names():
            admin.execute(f'DROP DATABASE IF EXISTS "{n}" WITH (FORCE)')
        admin.close()


def counts(url):
    import psycopg
    with psycopg.connect(url) as conn:
        return tuple(conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("documents", "chunks", "queries"))


def preflight_real(old, **kw):
    lines = []
    result = PF.preflight(old.exec, old.cfg, directory=old.dir, log=lines.append, **kw)
    return result, lines


@live
def test_the_whole_sequence_on_real_data_missing_gate_refused_then_preflight_then_migration_then_verification(old):
    before = counts(old.url)
    assert before == (3, 3, 2)
    with pytest.raises(MG.GateRefused, match="no gate found"):  # 1. without the preflight, the runner refuses (the tooling cannot be bypassed)
        MG.apply_postgres(old.url)
    assert sorted(MG.status_postgres(old.url)[0]) == [1, 2, 3] and counts(old.url) == before
    result, lines = preflight_real(old)  # 2. the preflight: backup, scratch restore, fingerprint, gate
    assert result["versions"] == [4, 5] and os.path.exists(result["backup"]) and not any("_preflight_" in n for n in old.names())  # the scratch database is gone
    assert old.gates() == [("4,5", "4,5", True, False)]
    meta = B.read_meta(result["backup"])
    assert meta["migration_versions"] == [1, 2, 3] and meta["fingerprint_digest"] == result["digest"]
    applied = MG.apply_postgres(old.url)  # 3. the migration consumes the gate
    assert [m.version for m in applied] == [4, 5] and old.gates() == [("4,5", "", True, True)]
    assert counts(old.url) == before  # nothing lost, nothing added
    verification = []
    assert PF.verify_migration(old.exec, old.cfg, log=verification.append) is True, verification  # 4. verification
    assert len(verification) == 5 and all(v.startswith("PASS") for v in verification)
    second, lines = preflight_real(old)
    assert second is None  # nothing gated is pending any more: no second gate


@live
def test_an_expired_gate_is_refused_and_the_database_is_untouched(old):
    preflight_real(old, ttl_seconds=-5)
    with pytest.raises(MG.GateRefused, match="expired"):
        MG.apply_postgres(old.url)
    assert sorted(MG.status_postgres(old.url)[0]) == [1, 2, 3] and counts(old.url) == (3, 3, 2) and old.gates() == [("4,5", "4,5", True, False)]


@live
def test_a_gate_goes_stale_when_anything_changes_after_the_preflight(old):
    import psycopg
    preflight_real(old)
    with psycopg.connect(old.url, autocommit=True) as conn:
        conn.execute("INSERT INTO documents (doc_id, source, title, visible_date, text, text_sha256, created_at) VALUES ('d_0000000000ff', 'docs', 'late', 'u', 'x', 'h', 'n')")
    with pytest.raises(MG.GateRefused, match="data changed"):
        MG.apply_postgres(old.url)
    assert sorted(MG.status_postgres(old.url)[0]) == [1, 2, 3] and counts(old.url) == (4, 3, 2)
    preflight_real(old)  # a fresh preflight covers the new state, and the migration then works
    assert [m.version for m in MG.apply_postgres(old.url)] == [4, 5] and counts(old.url) == (4, 3, 2)


@live
def test_the_preflight_refuses_while_a_client_is_connected_and_writes_nothing(old):
    import psycopg
    held = psycopg.connect(old.url)  # e.g. the backend
    try:
        with pytest.raises(PF.PreflightError, match="other client connection"):
            preflight_real(old)
    finally:
        held.close()
    assert not os.path.isdir(old.dir) or [n for n in os.listdir(old.dir) if n.endswith(".dump")] == []  # refused before the backup
    assert old.gates() == []  # and no gate was written


@live
def test_a_gate_cannot_be_reused_after_it_was_consumed_by_the_migration(old):
    preflight_real(old)
    MG.apply_postgres(old.url)
    later = MG.load_migrations() + [MG.Migration(6, "later", "-- gate: backup-verified\nSELECT 1;", MG.checksum("-- gate: backup-verified\nSELECT 1;"))]
    with pytest.raises(MG.GateRefused, match="already used|no gate"):
        MG.apply_postgres(old.url, None, later)


@live
def test_verification_catches_data_that_went_missing_during_the_migration_and_names_the_backup(old):
    import psycopg
    result, _ = preflight_real(old)
    MG.apply_postgres(old.url)
    with psycopg.connect(old.url, autocommit=True) as conn:
        conn.execute("DELETE FROM chunks WHERE chunk_id = 'c_000000000001'")  # something goes wrong
    lines = []
    assert PF.verify_migration(old.exec, old.cfg, log=lines.append) is False
    assert any(l.startswith("FAIL  data equals") for l in lines) and any(os.path.basename(result["backup"]) in l and B.sha256_of(result["backup"]) in l for l in lines)
    unmigrated = []
    other = old.tag + "_second"
    with psycopg.connect(PG_URL, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{other}"')
    MG.apply_postgres(url_for(other), None, MG.load_migrations()[:3])
    assert PF.verify_migration(old.exec, {**old.cfg, "EBR_DB_NAME": other}, log=unmigrated.append) is False and unmigrated[0].startswith("FAIL  migrations applied")


@live
@live_roles
def test_the_preflight_can_back_up_as_the_backup_role_and_the_backup_restores_to_the_same_data(old):
    P.provision_cluster()
    result, lines = preflight_real(old, password=P.PASSWORDS[R.BACKUP], backup_user=R.BACKUP)
    assert B.read_meta(result["backup"])["dumped_as"] == R.BACKUP and result["versions"] == [4, 5]
    assert [m.version for m in MG.apply_postgres(old.url)] == [4, 5]


@live
@live_roles
def test_the_gate_table_belongs_to_the_owner_role_so_the_migrator_acting_as_that_role_can_read_the_gate(old):
    """Found by rehearsing the production sequence on a disposable cluster: the preflight (a superuser) created the gate table owned by itself, and the migration, run as
    ebr_migrator acting as ebr_owner, then failed with 'permission denied for table schema_migration_gates'."""
    import psycopg
    P.provision_cluster()
    preflight_real(old, password=P.PASSWORDS[R.BACKUP], backup_user=R.BACKUP)
    with psycopg.connect(old.url) as conn:
        assert conn.execute("SELECT tableowner FROM pg_tables WHERE tablename = 'schema_migration_gates'").fetchone()[0] == R.OWNER
