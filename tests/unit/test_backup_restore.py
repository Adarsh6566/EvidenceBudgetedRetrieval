"""PostgreSQL backup and restore (deploy/backup.py, deploy/db.py).

* The first group needs no server and no Docker: a fake ``execute`` records every client command, so the SAFETY rules are checked exactly
  (nothing is created before confirmation, a failed or interrupted restore drops only its own staging database and never touches the target,
  nothing is ever dropped by the restore itself, a damaged backup is refused).
* The second group is a real backup-and-restore cycle against DISPOSABLE databases (``ebrt_<random>``) inside the running PostgreSQL container. It runs
  only when ``EBR_TEST_POSTGRES_URL`` is set (``python deploy/db.py test``) and Docker answers; otherwise it is reported as "BLOCKED". The production
  database is never a target of these tests.
"""

import importlib.util
import os
import sys
import uuid
from urllib.parse import urlsplit, urlunsplit

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "deploy"))
import backup as B  # noqa: E402

LEGACY = "w_" + "0" * 32  # the reserved workspace every pre-existing row belongs to


def load_db_helper():
    spec = importlib.util.spec_from_file_location("deploy_db_backup", os.path.join(ROOT, "deploy", "db.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Fake:
    """Records commands; ``plan`` maps a predicate on the argument list to a (code, out, err) answer."""

    def __init__(self, exists=False, connections=0, dump_bytes=b"PGDMP-fake", counts="1|2|3|2|1,2", fail=None, interrupt_on=None):
        self.calls, self.exists, self.connections, self.dump_bytes, self.counts, self.fail, self.interrupt_on = [], exists, connections, dump_bytes, counts, fail, interrupt_on
        self.swap = None

    def __call__(self, args, stdin_path=None, stdin_text=None, stdout_path=None, extra_env=None):
        self.calls.append(list(args))
        self.envs = getattr(self, "envs", []) + [extra_env]
        joined = " ".join(args)
        if self.interrupt_on and self.interrupt_on in joined:
            raise KeyboardInterrupt
        if self.fail and self.fail in joined:
            return 1, "", f"simulated failure in {self.fail}"
        if args[0] == "pg_dump":
            with open(stdout_path, "wb") as handle:
                handle.write(self.dump_bytes)
            return 0, "", ""
        if args[:2] == ["pg_restore", "--list"]:
            return 0, "; Archive\n1; 1259 16385 TABLE public documents ebr\n", ""
        if args[0] == "pg_restore":
            return 0, "", ""
        if args[0] == "psql":
            if stdin_text is not None:
                if "RENAME TO" in stdin_text:
                    self.swap = stdin_text
                else:
                    self.scripts = getattr(self, "scripts", []) + [stdin_text]
                return 0, "", ""
            sql = args[-1]
            if "md5(string_agg" in sql:
                return 0, "documents|1|aaa\nchunks|2|bbb\nqueries|3|ccc", ""
            if sql.startswith("SELECT coalesce(string_agg(version"):
                return 0, "1,2", ""
            if "to_regclass" in sql:
                return 0, "", ""
            if "FROM pg_database" in sql:
                return 0, "1" if self.exists else "0", ""
            if "pg_stat_activity" in sql:
                return 0, str(self.connections), ""
            if sql.startswith("SELECT (SELECT count(*) FROM documents)"):
                return 0, self.counts, ""
            return 0, "", ""
        return 1, "", "unexpected"

    def sql(self):
        return [c[-1] for c in self.calls if c[0] == "psql" and "-c" in c]


@pytest.fixture
def dump(tmp_path):
    path = tmp_path / "ebr-20261110T000000Z.dump"
    path.write_bytes(b"PGDMP-fake")
    return str(path)


# --------------------------------------------------------------------------- backup (no server)


def test_a_backup_is_written_next_to_a_checksum_outside_the_container_and_verified_before_it_is_kept(tmp_path):
    fake = Fake()
    path, size, digest = B.backup(fake, "ebr", "ebr", str(tmp_path / "b"))
    assert os.path.basename(path).startswith("ebr-") and path.endswith(".dump") and os.path.getsize(path) == size == len(b"PGDMP-fake")
    assert open(path + ".sha256").read().split()[0] == digest == B.sha256_of(path)
    assert not [n for n in os.listdir(tmp_path / "b") if n.endswith(".partial")]
    assert fake.calls[0][:1] == ["pg_dump"] and "--format=custom" in fake.calls[0] and fake.calls[1] == ["pg_restore", "--list"]  # dumped, then proven readable


@pytest.mark.parametrize("fake", [Fake(fail="pg_dump"), Fake(dump_bytes=b""), Fake(fail="pg_restore --list")], ids=["pg_dump fails", "empty output", "unreadable"])
def test_a_failed_backup_leaves_no_file_that_looks_like_a_backup(tmp_path, fake):
    with pytest.raises(B.BackupError):
        B.backup(fake, "ebr", "ebr", str(tmp_path / "b"))
    assert os.listdir(tmp_path / "b") == []


def test_an_interrupted_backup_leaves_nothing_and_an_existing_backup_is_never_overwritten(tmp_path):
    with pytest.raises(KeyboardInterrupt):
        B.backup(Fake(interrupt_on="pg_restore --list"), "ebr", "ebr", str(tmp_path / "b"))
    assert os.listdir(tmp_path / "b") == []
    import datetime
    when = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.timezone.utc)
    first, _, _ = B.backup(Fake(), "ebr", "ebr", str(tmp_path / "b"), now=when)
    with pytest.raises(B.BackupError, match="already exists"):
        B.backup(Fake(dump_bytes=b"different"), "ebr", "ebr", str(tmp_path / "b"), now=when)
    assert open(first, "rb").read() == b"PGDMP-fake"


def test_database_names_are_validated_so_nothing_can_be_injected_into_the_sql(dump):
    for bad in ('ebr"; DROP DATABASE ebr; --', "Ebr", "1abc", "a" * 64, "", "ebr db"):
        with pytest.raises(B.BackupError):
            B.restore(Fake(), dump, bad, "ebr")
    with pytest.raises(B.BackupError):
        B.backup(Fake(), "x;y", "ebr", "unused")


# --------------------------------------------------------------------------- restore safety (no server)


def test_restoring_over_an_existing_database_needs_its_name_typed_and_changes_nothing_before_that(dump):
    for confirm in (None, "wrong", "EBR"):
        fake = Fake(exists=True)
        with pytest.raises(B.ConfirmationRequired):
            B.restore(fake, dump, "ebr", "ebr", confirm=confirm)
        assert not any("CREATE DATABASE" in s for s in fake.sql()) and not any(c[0] == "pg_restore" and "--list" not in c for c in fake.calls) and fake.swap is None
    asked = []
    fake = Fake(exists=True)
    B.restore(fake, dump, "ebr", "ebr", ask=lambda prompt: asked.append(prompt) or "ebr")  # typed interactively
    assert asked and "REPLACED" in asked[0] and fake.swap is not None


def test_open_connections_to_the_target_stop_the_restore_before_anything_is_created(dump):
    fake = Fake(exists=True, connections=2)
    with pytest.raises(B.BackupError, match="stop the backend"):
        B.restore(fake, dump, "ebr", "ebr", confirm="ebr")
    assert not any("CREATE DATABASE" in s for s in fake.sql()) and fake.swap is None


def test_the_swap_is_one_transaction_that_renames_the_old_database_aside_and_never_drops_it(dump):
    fake = Fake(exists=True)
    report = B.restore(fake, dump, "ebr", "ebr", confirm="ebr")
    lines = fake.swap.strip().splitlines()
    assert lines[0] == "BEGIN;" and lines[-1] == "COMMIT;" and len(lines) == 4
    assert lines[1].startswith('ALTER DATABASE "ebr" RENAME TO "ebr_before_') and lines[2].startswith('ALTER DATABASE "ebr_restore_') and lines[2].endswith('RENAME TO "ebr";')
    assert report["kept_previous_as"].startswith("ebr_before_") and report["counts"] == {"documents": 1, "chunks": 2, "queries": 3, "migrations": 2, "migration_versions": "1,2"}
    assert not any("DROP DATABASE" in s for s in fake.sql())  # nothing is dropped on success: not the target, not the old copy
    new = Fake(exists=False)
    B.restore(new, dump, "ebr_copy", "ebr", confirm=None)  # a brand-new target needs no confirmation and has nothing to move aside
    assert new.swap.count("ALTER DATABASE") == 1


@pytest.mark.parametrize("failing", ["pg_restore -U", "CREATE DATABASE", "SELECT (SELECT count(*) FROM documents)"], ids=["pg_restore fails", "cannot create staging", "verification fails"])
def test_a_failed_restore_drops_only_its_staging_database_and_leaves_the_target_alone(dump, failing):
    fake = Fake(exists=True, fail=failing)
    with pytest.raises(B.BackupError, match="'ebr' is unchanged"):
        B.restore(fake, dump, "ebr", "ebr", confirm="ebr")
    assert fake.swap is None  # the swap never ran
    drops = [s for s in fake.sql() if "DROP DATABASE" in s]
    assert len(drops) == 1 and "_restore_" in drops[0] and 'DROP DATABASE IF EXISTS "ebr"' not in drops[0]


def test_an_interrupted_restore_cleans_up_its_staging_database_and_never_swaps(dump):
    fake = Fake(exists=True, interrupt_on="pg_restore -U")
    with pytest.raises(KeyboardInterrupt):
        B.restore(fake, dump, "ebr", "ebr", confirm="ebr")
    assert fake.swap is None and sum("DROP DATABASE" in s and "_restore_" in s for s in fake.sql()) == 1


def test_a_modified_backup_is_refused_before_the_server_is_touched(dump):
    with open(dump, "ab") as handle:
        handle.write(b"x")
    open(dump + ".sha256", "w").write("0" * 64 + " *x\n")
    fake = Fake()
    with pytest.raises(B.BackupError, match="damaged or was modified"):
        B.restore(fake, dump, "ebr_copy", "ebr")
    assert fake.calls == []


def test_a_dump_of_some_other_database_is_not_accepted_as_an_application_backup(dump):
    class NoTables(Fake):
        def __call__(self, args, **kw):
            if args[0] == "psql" and "to_regclass" in args[-1]:
                self.calls.append(list(args))
                return 0, "documents,chunks", ""
            return super().__call__(args, **kw)
    fake = NoTables()
    with pytest.raises(B.BackupError, match="lacks the table"):
        B.restore(fake, dump, "ebr_copy", "ebr")
    assert fake.swap is None


def test_the_command_line_requires_an_explicit_target_and_reports_exit_codes(dump, tmp_path, capsys):
    cfg = {"EBR_DB_NAME": "ebr", "EBR_DB_USER": "ebr"}
    with pytest.raises(SystemExit):
        B.cli("restore", [dump], Fake(), cfg)  # no default target: it is never "the production database" by omission
    lines = []
    assert B.cli("restore", [dump, "--target", "ebr"], Fake(exists=True), cfg, out=lines.append, stdin_is_tty=False) == 3 and "--confirm-overwrite ebr" in " ".join(lines)
    assert B.cli("restore", [dump, "--target", "ebr_copy"], Fake(), cfg, out=lines.append) == 0
    assert B.cli("restore", [dump, "--target", "ebr_copy"], Fake(fail="pg_restore -U"), cfg, out=lines.append) == 1
    assert B.cli("backups", ["--dir", str(tmp_path)], Fake(), cfg, out=lines.append) == 0


def test_backups_are_git_ignored_kept_out_of_images_and_the_helper_never_deletes_a_volume():
    ignore = open(os.path.join(ROOT, ".gitignore"), encoding="utf-8").read().split()
    assert "backups/" in ignore
    docker_ignore = [l.strip() for l in open(os.path.join(ROOT, ".dockerignore"), encoding="utf-8") if l.strip() and not l.startswith("#")]
    assert docker_ignore[0] == "*" and "!backups" not in docker_ignore  # allow-list: backups can never enter an image
    for name in ("backup.py", "db.py"):
        body = open(os.path.join(ROOT, "deploy", name), encoding="utf-8").read().split('"""', 2)[2]  # code, not the module docstring
        text = "\n".join(l for l in body.splitlines() if not l.strip().startswith("#"))
        assert "down -v" not in text and '"-v", "--"' not in text and "dropdb" not in text and "volume rm" not in text and "DROP DATABASE IF EXISTS \"{target}\"" not in text
    assert "DROP DATABASE" in open(os.path.join(ROOT, "deploy", "backup.py"), encoding="utf-8").read()  # only the staging cleanup


def test_the_helper_runs_clients_in_the_container_without_a_password_and_through_files(monkeypatch, tmp_path):
    db = load_db_helper()
    seen = {}

    class Done:
        returncode, stdout, stderr = 0, b"", b""

    def fake_run(command, **kw):
        seen.update(command=command, **kw)
        return Done()

    monkeypatch.setattr(db, "docker_exe", lambda: "docker")
    monkeypatch.setattr(db.subprocess, "run", fake_run)
    src = tmp_path / "in.dump"
    src.write_bytes(b"x")
    db.container_exec(["pg_restore", "-U", "ebr"], stdin_path=str(src))
    assert seen["command"][1:7] == ["compose", "-f", "compose.yaml", "exec", "-T", "postgres"] and "PGPASSWORD" not in str(seen["env"].keys())
    assert "ebr_db_password" not in " ".join(seen["command"])


# --------------------------------------------------------------------------- a real cycle on disposable databases

PG_URL = os.environ.get("EBR_TEST_POSTGRES_URL", "").strip()
BLOCKED = "BLOCKED: needs the running PostgreSQL container and EBR_TEST_POSTGRES_URL (python deploy/db.py test)"
live = pytest.mark.skipif(not PG_URL, reason=BLOCKED)


def url_for(database):
    parts = urlsplit(PG_URL)
    return urlunsplit((parts.scheme, parts.netloc, "/" + database, "", ""))


TABLES = {
    "documents": "SELECT doc_id, source, title, visible_date, text, text_sha256, created_at FROM documents ORDER BY doc_id",
    "chunks": "SELECT chunk_id, doc_id, ordinal, source, header, text FROM chunks ORDER BY chunk_id",
    "queries": "SELECT query_id, created_at, question, policy, corpus_version, model_config, response_type, abstention_category, response_json FROM queries ORDER BY query_id",
    "migrations": "SELECT version, name, checksum FROM schema_migrations ORDER BY version",
}


def snapshot(database):
    import psycopg
    with psycopg.connect(url_for(database)) as conn:
        return {name: conn.execute(sql).fetchall() for name, sql in TABLES.items()}


@pytest.fixture
def lab(tmp_path):
    """A disposable, migrated, populated source database plus helpers; every ``ebrt_<tag>_*`` database is dropped afterwards."""
    import psycopg
    from ebr_api import migrate as MG
    db = load_db_helper()
    tag = "ebrt_" + uuid.uuid4().hex[:8]
    admin = psycopg.connect(PG_URL, autocommit=True)
    src = tag + "_src"
    admin.execute(f'CREATE DATABASE "{src}"')
    MG.apply_postgres(url_for(src))
    with psycopg.connect(url_for(src), autocommit=True) as conn:
        for i in range(3):
            long_text = f"Document {i} ünïcødé ✓ " + ("evidence " * 4000)
            conn.execute("INSERT INTO documents (workspace_id,doc_id,source,title,visible_date,text,text_sha256,created_at) VALUES (%s,%s,'docs',%s,'undated',%s,%s,'2026-11-10T00:00:00+00:00')", (LEGACY, f"d_{i:012d}", f"Title {i}", long_text, f"{i:064d}"))
            for j in range(2):
                conn.execute("INSERT INTO chunks (workspace_id,chunk_id,doc_id,ordinal,source,header,text) VALUES (%s,%s,%s,%s,'docs',%s,%s)", (LEGACY, f"c_{i}_{j}", f"d_{i:012d}", j, f"Header {j}", f"Chunk text {i}-{j} ✓"))
        for q in range(2):
            conn.execute("INSERT INTO queries (workspace_id,created_at,question,policy,corpus_version,model_config,response_type,abstention_category,response_json) "
                         "VALUES (%s,'2026-11-10T00:00:00+00:00',%s,'hybrid-k3-suff','abc','{}','answer',NULL,'{\"a\": 1}')", (LEGACY, f"What is {q}?"))
    cfg = db.settings()
    box = type("Lab", (), {})()
    box.tag, box.src, box.user, box.exec, box.dir = tag, src, cfg["EBR_DB_USER"], db.container_exec, str(tmp_path / "backups")
    box.snapshot = snapshot
    box.names = lambda: [r[0] for r in admin.execute("SELECT datname FROM pg_database WHERE datname LIKE %s ORDER BY 1", (tag + "%",)).fetchall()]
    try:
        yield box
    finally:
        for name in box.names():
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.close()


@live
def test_a_full_backup_and_restore_reproduces_documents_chunks_queries_and_migration_history(lab):
    path, size, digest = B.backup(lab.exec, lab.src, lab.user, lab.dir)
    assert size > 0 and os.path.dirname(path) == lab.dir
    report = B.restore(lab.exec, path, lab.tag + "_copy", lab.user)
    assert report["counts"] == {"documents": 3, "chunks": 6, "queries": 2, "migrations": 5, "migration_versions": "1,2,3,4,5"} and report["kept_previous_as"] is None
    original, restored = lab.snapshot(lab.src), lab.snapshot(lab.tag + "_copy")
    assert restored == original  # every row of every table, including the migration checksums
    import psycopg
    with psycopg.connect(url_for(lab.tag + "_copy"), autocommit=True) as conn:
        new_id = conn.execute("INSERT INTO queries (workspace_id,created_at,question,policy,corpus_version,model_config,response_type,response_json) "
                              "VALUES (%s,'x','q','p','c','{}','answer','{}') RETURNING query_id", (LEGACY,)).fetchone()[0]
        assert new_id == 3  # the identity sequence continued where it left off
        conn.execute("DELETE FROM documents WHERE doc_id = 'd_000000000000'")
        assert conn.execute("SELECT count(*) FROM chunks").fetchone()[0] == 4  # foreign key cascade survived
    from ebr_api import migrate as MG
    assert MG.apply_postgres(url_for(lab.tag + "_copy")) == []  # the restored database is "up to date": nothing re-applied


@live
def test_overwriting_needs_confirmation_keeps_the_previous_copy_and_replaces_the_content(lab):
    import psycopg
    path, _, _ = B.backup(lab.exec, lab.src, lab.user, lab.dir)
    target = lab.tag + "_dst"
    B.restore(lab.exec, path, target, lab.user)
    with psycopg.connect(url_for(target), autocommit=True) as conn:
        conn.execute("DELETE FROM documents")
        conn.execute("INSERT INTO documents (workspace_id,doc_id,source,title,visible_date,text,text_sha256,created_at) VALUES (%s,'d_changed','docs','Changed','undated','changed','0','2026-11-10T00:00:00+00:00')", (LEGACY,))
    changed = lab.snapshot(target)
    with pytest.raises(B.ConfirmationRequired):
        B.restore(lab.exec, path, target, lab.user)
    assert lab.snapshot(target) == changed and not any("_restore_" in n for n in lab.names())  # unconfirmed: nothing changed, no staging left
    report = B.restore(lab.exec, path, target, lab.user, confirm=target)
    assert lab.snapshot(target) == lab.snapshot(lab.src)
    assert lab.snapshot(report["kept_previous_as"]) == changed  # the replaced database is intact, under its new name


@live
def test_a_truncated_or_corrupt_backup_cannot_damage_the_existing_database(lab):
    path, _, _ = B.backup(lab.exec, lab.src, lab.user, lab.dir)
    target = lab.tag + "_dst"
    B.restore(lab.exec, path, target, lab.user)
    before = lab.snapshot(target)
    names_before = lab.names()
    blob = open(path, "rb").read()
    for label, damaged in (("cut in half", blob[: len(blob) // 2]), ("cut near the end", blob[:-200]), ("garbage", b"PGDMP" + os.urandom(500))):
        bad = os.path.join(lab.dir, f"{lab.tag}_{label.replace(' ', '_')}.dump")
        open(bad, "wb").write(damaged)
        with pytest.raises(B.BackupError):
            B.restore(lab.exec, bad, target, lab.user, confirm=target)
        assert lab.snapshot(target) == before, label
        assert lab.names() == names_before, label  # no staging database and no safety copy left behind


@live
def test_a_dump_that_passes_the_listing_but_fails_midway_is_abandoned_without_touching_the_target(lab):
    """The listing only reads the table of contents; a file cut inside the data fails later, during the load, after staging already holds some rows."""
    path, _, _ = B.backup(lab.exec, lab.src, lab.user, lab.dir)
    target = lab.tag + "_dst"
    B.restore(lab.exec, path, target, lab.user)
    before, names_before = lab.snapshot(target), lab.names()
    blob = open(path, "rb").read()
    midway = os.path.join(lab.dir, f"{lab.tag}_midway.dump")
    open(midway, "wb").write(blob[: int(len(blob) * 0.8)])
    real = lab.exec
    loaded = []

    def lenient_listing(args, **kw):  # the early readability check is deliberately skipped so the failure happens during the data load
        if args[:2] == ["pg_restore", "--list"]:
            return 0, "TABLE", ""
        result = real(args, **kw)
        if args[0] == "pg_restore":
            loaded.append(result[0])
        return result

    with pytest.raises(B.BackupError, match="unchanged"):
        B.restore(lenient_listing, midway, target, lab.user, confirm=target)
    assert loaded and loaded[0] != 0  # pg_restore really did start and fail
    assert lab.snapshot(target) == before and lab.names() == names_before


@live
def test_an_interrupted_restore_leaves_the_existing_database_and_the_container_clean(lab):
    path, _, _ = B.backup(lab.exec, lab.src, lab.user, lab.dir)
    target = lab.tag + "_dst"
    B.restore(lab.exec, path, target, lab.user)
    before, names_before = lab.snapshot(target), lab.names()
    real = lab.exec

    def interrupted(args, **kw):
        if args[0] == "pg_restore" and "--list" not in args:
            raise KeyboardInterrupt  # the operator presses Ctrl+C while the load starts
        return real(args, **kw)

    with pytest.raises(KeyboardInterrupt):
        B.restore(interrupted, path, target, lab.user, confirm=target)
    assert lab.snapshot(target) == before and lab.names() == names_before


@live
def test_a_tampered_backup_file_is_refused_by_its_checksum(lab):
    path, _, _ = B.backup(lab.exec, lab.src, lab.user, lab.dir)
    blob = bytearray(open(path, "rb").read())
    blob[len(blob) // 2] ^= 0xFF
    open(path, "wb").write(bytes(blob))
    with pytest.raises(B.BackupError, match="damaged or was modified"):
        B.restore(lab.exec, path, lab.tag + "_copy", lab.user)
    assert lab.tag + "_copy" not in lab.names()
