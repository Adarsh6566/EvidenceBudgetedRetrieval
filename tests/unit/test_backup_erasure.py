"""Backups with metadata, the least-privilege backup role, the erasure log's role in a restore, replay, privilege re-application and pruning.

The first half uses a fake container client (no server). The second half (``live``) runs against the DISPOSABLE cluster only (``python deploy/db.py test`` on an
isolated Compose project, or EBR_TEST_POSTGRES_URL pointing at one with EBR_TEST_ALLOW_ROLE_CHANGES=1): real backups, restores, replays and swaps.
"""

import datetime
import json
import os
import uuid

import pytest

import pg_roles_support as P
from ebr_api import erasure_log as EL
from ebr_api import ids as IDS
from ebr_api import migrate as MG
from ebr_api import postgres_store as PGS
from ebr_api import roles as R
from test_backup_restore import B, Fake, PG_URL, lab, live, snapshot, url_for  # noqa: F401  (lab is a fixture)

U1, W1 = "u_" + "1" * 32, "w_" + "1" * 32
U2, W2 = "u_" + "2" * 32, "w_" + "2" * 32
NOW = datetime.datetime(2026, 11, 17, 12, 0, tzinfo=datetime.timezone.utc)
live_roles = pytest.mark.skipif(not (PG_URL and P.ALLOWED), reason=P.SKIP_REASON)
SECRET = "pw-" + "q" * 24


class ReplayFake(Fake):
    """The container client of the base fake, plus the answers a restore with accounts, roles and a real table list needs."""

    def __init__(self, left="0", roles="1", users=True, **kw):
        super().__init__(**kw)
        self.left, self.roles, self.users = left, roles, users

    def __call__(self, args, stdin_path=None, stdin_text=None, stdout_path=None, extra_env=None):
        sql = args[-1] if args and args[0] == "psql" and "-c" in args else ""
        if "to_regclass('users')" in sql:
            self.calls.append(list(args))
            return 0, "users|query_sources" if self.users else "|", ""
        if "FROM pg_roles" in sql:
            self.calls.append(list(args))
            return 0, self.roles, ""
        if "FROM pg_tables" in sql:
            self.calls.append(list(args))
            return 0, "\n".join(sorted(R.DECLARED_TABLES)), ""
        if sql.startswith("SELECT (SELECT count(*) FROM users"):
            self.calls.append(list(args))
            return 0, self.left, ""
        return super().__call__(args, stdin_path=stdin_path, stdin_text=stdin_text, stdout_path=stdout_path, extra_env=extra_env)

    def scripts_run(self):
        return getattr(self, "scripts", [])


def log_in(directory):
    return EL.ErasureLog(os.path.join(directory, EL.LOG_NAME), now=lambda: NOW)


def make_backup(tmp_path, fake=None, **kw):
    directory = str(tmp_path / "b")
    path, size, digest = B.backup(fake or Fake(), "ebr", kw.pop("user", "ebr"), directory, **kw)
    return directory, path


# --------------------------------------------------------------------------- the backup role and the metadata (fake container)


def test_the_backup_role_dumps_over_tcp_and_the_password_is_only_ever_an_environment_value(tmp_path):
    fake = Fake()
    directory, path = make_backup(tmp_path, fake, user="ebr_backup", password=SECRET)
    assert all(SECRET not in part for call in fake.calls for part in call)  # never on a command line
    assert [e for e in fake.envs if e] and all(e == {"PGPASSWORD": SECRET} for e in fake.envs if e)
    dump, listing = fake.calls[0], fake.calls[1]
    assert dump[:1] == ["pg_dump"] and dump[1:5] == ["-h", B.TCP_HOST, "-U", "ebr_backup"] and "--format=custom" in dump
    assert listing == ["pg_restore", "--list"]
    queries = [c for c in fake.calls if c[0] == "psql"]
    assert queries and all(c[1:5] == ["-h", B.TCP_HOST, "-U", "ebr_backup"] for c in queries)  # the metadata queries use the same role and TCP
    bootstrap = Fake()
    make_backup(tmp_path / "other", bootstrap)
    assert "-h" not in bootstrap.calls[0] and all(e is None for e in bootstrap.envs)  # without a password: the trusted socket, as before


def test_the_metadata_records_what_a_restore_and_a_preflight_need(tmp_path):
    log = log_in(str(tmp_path / "b"))
    log.append("intent", U1, W1)
    log.append("done", U1, W1)
    directory, path = make_backup(tmp_path, Fake(), now=NOW)
    meta = B.read_meta(path)
    assert meta["format"] == 1 and meta["database"] == "ebr" and meta["created_utc"] == "2026-11-17T12:00:00Z" and meta["dump_file"] == os.path.basename(path)
    assert meta["dump_sha256"] == B.sha256_of(path) and meta["size_bytes"] == os.path.getsize(path) and meta["migration_versions"] == [1, 2]
    assert meta["fingerprint"] == {"documents": {"count": 1, "md5": "aaa"}, "chunks": {"count": 2, "md5": "bbb"}, "queries": {"count": 3, "md5": "ccc"}}
    assert meta["fingerprint_digest"] == MG.fingerprint_digest(meta["fingerprint"])
    assert meta["erasure_log"] == {"count": 2, "head": log.head()["hash"]}
    assert sorted(os.listdir(directory)) == sorted([os.path.basename(path), os.path.basename(path) + ".sha256", os.path.basename(path) + ".meta.json", EL.LOG_NAME])
    assert os.path.getmtime(path + ".meta.json") <= os.path.getmtime(path) + 5


def test_a_missing_log_is_recorded_as_empty_and_a_damaged_log_stops_the_backup(tmp_path):
    directory, path = make_backup(tmp_path, Fake())
    assert B.read_meta(path)["erasure_log"] == {"count": 0, "head": EL.GENESIS}
    log = log_in(directory)
    log.append("intent", U1, W1)
    lines = open(log.path, "rb").read().split(b"\n")
    open(log.path, "wb").write(lines[0].replace(b"intent", b"done_") + b"\n")  # edited entry
    fake = Fake()
    with pytest.raises(B.BackupError, match="erasure log does not verify"):
        B.backup(fake, "ebr", "ebr", directory, now=NOW + datetime.timedelta(minutes=1))
    assert fake.calls == [] and len([n for n in os.listdir(directory) if n.endswith(".dump")]) == 1  # not even pg_dump ran


def test_a_failed_backup_removes_its_metadata_too(tmp_path):
    with pytest.raises(B.BackupError):
        B.backup(Fake(fail="pg_restore --list"), "ebr", "ebr", str(tmp_path / "b"))
    assert [n for n in os.listdir(tmp_path / "b")] == []


def test_the_command_line_uses_the_backup_role_when_its_secret_exists_and_the_bootstrap_otherwise(tmp_path):
    secret = tmp_path / "ebr_backup_password.txt"
    secret.write_text(SECRET + "\n", encoding="utf-8")
    cfg = {"EBR_DB_USER": "ebr", "EBR_DB_NAME": "ebr"}
    lines = []
    fake = Fake()
    assert B.cli("backup", ["--dir", str(tmp_path / "d1")], fake, cfg, out=lines.append, secret_file=str(secret)) == 0
    assert "ebr_backup" in fake.calls[0] and "ebr_backup role over TCP" in lines[0] and SECRET not in "\n".join(lines)
    fake, lines = Fake(), []
    assert B.cli("backup", ["--dir", str(tmp_path / "d2"), "--bootstrap"], fake, cfg, out=lines.append, secret_file=str(secret)) == 0 and "-h" not in fake.calls[0]
    fake, lines = Fake(), []
    assert B.cli("backup", ["--dir", str(tmp_path / "d3")], fake, cfg, out=lines.append, secret_file=str(tmp_path / "missing.txt")) == 0
    assert fake.calls[0][2] == "ebr" and "bootstrap role" in lines[0]


# --------------------------------------------------------------------------- what a restore requires of the erasure log (fake container)


def restore_in(directory, path, fake, **kw):
    return B.restore(fake, path, "ebr_copy", "ebr", log=lambda _: None, **kw)


def untouched(fake):
    return not any("CREATE DATABASE" in " ".join(c) for c in fake.calls)


def test_a_log_that_is_missing_but_was_recorded_blocks_the_restore_unless_the_risk_is_accepted_in_words(tmp_path):
    directory = str(tmp_path / "b")
    log = log_in(directory)
    log.append("intent", U1, W1)
    log.append("done", U1, W1)
    _, path = make_backup(tmp_path, Fake())
    os.remove(log.path)
    fake = ReplayFake()
    with pytest.raises(B.BackupError, match="erasure log .* is missing"):
        restore_in(directory, path, fake)
    assert untouched(fake)
    for wrong in ("yes", "", "erased-users-may-reappear "):
        with pytest.raises(B.BackupError):
            restore_in(directory, path, ReplayFake(), override_erasure_log=wrong)
    messages = []
    report = B.restore(ReplayFake(), path, "ebr_copy", "ebr", log=messages.append, override_erasure_log=B.OVERRIDE_PHRASE)
    assert report["erasures_replayed"] == 0 and any("WARNING" in m and "may reappear" in m for m in messages)


def test_a_log_that_is_older_than_the_backup_or_from_another_installation_is_refused(tmp_path):
    directory = str(tmp_path / "b")
    log = log_in(directory)
    log.append("intent", U1, W1)
    log.append("done", U1, W1)
    _, path = make_backup(tmp_path, Fake())  # records count 2
    whole = open(log.path, "rb").read()
    open(log.path, "wb").write(whole.split(b"\n")[0] + b"\n")  # an older copy: only the first entry
    fake = ReplayFake()
    with pytest.raises(B.BackupError, match="older than this backup"):
        restore_in(directory, path, fake)
    assert untouched(fake)
    other = log_in(str(tmp_path / "elsewhere"))
    other.append("intent", U2, W2)
    other.append("done", U2, W2)
    with pytest.raises(B.BackupError, match="older than this backup"):
        restore_in(directory, path, ReplayFake(), erasure_log_path=other.path)  # same length, different history
    assert restore_in(directory, path, ReplayFake(), override_erasure_log=B.OVERRIDE_PHRASE)["target"] == "ebr_copy"


def test_a_tampered_log_is_refused_even_with_the_override(tmp_path):
    directory = str(tmp_path / "b")
    log = log_in(directory)
    log.append("intent", U1, W1)
    _, path = make_backup(tmp_path, Fake())
    whole = open(log.path, "rb").read()
    open(log.path, "wb").write(whole.replace(U1.encode(), U2.encode()))
    for override in (None, B.OVERRIDE_PHRASE):
        fake = ReplayFake()
        with pytest.raises(B.BackupError, match="does not verify"):
            restore_in(directory, path, fake, override_erasure_log=override)
        assert untouched(fake)


def test_a_backup_without_metadata_and_without_a_log_restores_as_before(tmp_path):
    _, path = make_backup(tmp_path, Fake())
    os.remove(path + ".meta.json")
    fake = ReplayFake()
    report = restore_in(str(tmp_path / "b"), path, fake)
    assert report["erasures_replayed"] == 0 and fake.scripts_run() and "OWNER TO" in fake.scripts_run()[0]  # privileges are still re-applied


def test_every_logged_account_is_purged_again_in_staging_verified_and_privileges_reapplied_before_the_swap(tmp_path):
    directory = str(tmp_path / "b")
    _, path = make_backup(tmp_path, Fake())  # an old backup: made before the purges below
    log = log_in(directory)
    log.append("intent", U1, W1)
    log.append("done", U1, W1)
    log.append("intent", U2, W2)  # a purge that crashed before its done
    fake = ReplayFake()
    messages = []
    report = B.restore(fake, path, "ebr_copy", "ebr", log=messages.append)
    assert report["erasures_replayed"] == 2 and report["privileges_reapplied"] is True
    purge_script, privilege_script = fake.scripts_run()
    assert purge_script.index("DELETE FROM invites") < purge_script.index("DELETE FROM users") < purge_script.index("DELETE FROM workspaces")
    for who in (U1, U2, W1, W2):
        assert who in purge_script
    assert IDS.LEGACY_WORKSPACE_ID not in purge_script and "DROP" not in purge_script and "TRUNCATE" not in purge_script
    staging = next(c[c.index("-d") + 1] for c in fake.calls if c[0] == "pg_restore" and "--list" not in c)
    assert f'REVOKE ALL ON DATABASE "{staging}" FROM PUBLIC' in privilege_script and "OWNER TO ebr_owner" in privilege_script and 'GRANT SELECT, INSERT, DELETE ON "public"."documents" TO ebr_runtime' in privilege_script
    assert fake.swap is not None and "RENAME TO" in fake.swap  # the swap came after both scripts
    assert any("erasure log replayed: 2" in m for m in messages)


def test_an_account_that_is_still_present_after_the_replay_abandons_the_restore_and_drops_staging(tmp_path):
    directory = str(tmp_path / "b")
    _, path = make_backup(tmp_path, Fake())
    log_in(directory).append("intent", U1, W1)
    fake = ReplayFake(left="3")
    with pytest.raises(B.BackupError, match="still present.*unchanged"):
        restore_in(directory, path, fake)
    assert fake.swap is None and any("DROP DATABASE IF EXISTS" in " ".join(c) for c in fake.calls)


def test_a_dump_from_before_accounts_existed_is_not_touched_by_the_replay(tmp_path):
    directory = str(tmp_path / "b")
    _, path = make_backup(tmp_path, Fake())
    log_in(directory).append("intent", U1, W1)
    fake = ReplayFake(users=False)
    report = restore_in(directory, path, fake)
    assert report["erasures_replayed"] == 0 and not any("DELETE FROM" in s for s in fake.scripts_run())


def test_without_the_deployment_roles_nothing_is_granted_and_an_undeclared_table_stops_the_restore(tmp_path):
    _, path = make_backup(tmp_path, Fake())
    plain = ReplayFake(roles="0")
    assert restore_in(str(tmp_path / "b"), path, plain)["privileges_reapplied"] is False and plain.scripts_run() == []

    class Rogue(ReplayFake):
        def __call__(self, args, **kw):
            if args[0] == "psql" and "FROM pg_tables" in args[-1]:
                return 0, "users\nrogue", ""
            return super().__call__(args, **kw)

    rogue = Rogue()
    with pytest.raises(B.BackupError, match="rogue"):
        restore_in(str(tmp_path / "b"), path, rogue)
    assert rogue.swap is None


# --------------------------------------------------------------------------- pruning


def touch_backup(directory, stamp, verified=True, meta=True):
    name = f"ebr-{stamp}.dump"
    path = os.path.join(directory, name)
    with open(path, "wb") as handle:
        handle.write(b"PGDMP" + stamp.encode())
    with open(path + ".sha256", "w") as handle:
        handle.write(f"{B.sha256_of(path) if verified else '0' * 64} *{name}\n")
    if meta:
        open(path + ".meta.json", "w").write("{}")
    return name


def test_prune_deletes_only_old_backups_with_their_sidecars_and_never_the_erasure_log(tmp_path):
    d = str(tmp_path)
    old, edge, fresh = (touch_backup(d, s) for s in ("20261001T000000Z", "20261017T120000Z", "20261110T000000Z"))
    log_in(d).append("intent", U1, W1)
    open(os.path.join(d, "notes.txt"), "w").write("keep")
    report = B.prune_backups(d, now=NOW, days=30, dry_run=True)
    assert sorted(report["deleted"]) == sorted([old, edge]) and os.path.exists(os.path.join(d, old))  # a dry run deletes nothing
    report = B.prune_backups(d, now=NOW, days=30)
    assert sorted(report["deleted"]) == sorted([old, edge])  # exactly 30 days old counts as expired
    left = sorted(os.listdir(d))
    assert left == sorted([fresh, fresh + ".sha256", fresh + ".meta.json", EL.LOG_NAME, "notes.txt"])


def test_prune_keeps_the_newest_verified_backup_when_nothing_newer_verifies(tmp_path):
    d = str(tmp_path)
    good_old = touch_backup(d, "20260901T000000Z")
    bad_recent = touch_backup(d, "20261110T000000Z", verified=False)  # its checksum does not match
    older_good = touch_backup(d, "20260801T000000Z")
    report = B.prune_backups(d, now=NOW)
    assert report["kept_only_verified"] == good_old and sorted(report["deleted"]) == sorted([older_good])
    assert os.path.exists(os.path.join(d, good_old)) and os.path.exists(os.path.join(d, bad_recent))
    only_bad = str(tmp_path / "x")
    os.makedirs(only_bad)
    touch_backup(only_bad, "20260801T000000Z", verified=False)
    assert B.prune_backups(only_bad, now=NOW)["kept_only_verified"] is None  # nothing verified anywhere: nothing is protected, so the unverifiable file is not special


def test_prune_removes_old_partial_files_and_the_command_validates_its_arguments(tmp_path):
    d = str(tmp_path)
    partial = os.path.join(d, "ebr-20261116T000000Z.dump.partial")
    open(partial, "wb").write(b"x")
    os.utime(partial, (NOW.timestamp() - 3 * 86400, NOW.timestamp() - 3 * 86400))
    fresh_partial = os.path.join(d, "ebr-20261117T110000Z.dump.partial")
    open(fresh_partial, "wb").write(b"x")
    os.utime(fresh_partial, (NOW.timestamp() - 60, NOW.timestamp() - 60))  # a backup running right now
    assert B.prune_backups(d, now=NOW)["partials_removed"] == [os.path.basename(partial)] and os.path.exists(fresh_partial)
    lines = []
    assert B.cli("backups", ["--dir", d, "--prune", "--days", "0"], Fake(), {"EBR_DB_USER": "ebr", "EBR_DB_NAME": "ebr"}, out=lines.append) == 1 and "at least 1" in lines[0]
    assert B.cli("backups", ["--dir", d, "--prune", "--dry-run"], Fake(), {"EBR_DB_USER": "ebr", "EBR_DB_NAME": "ebr"}, out=lines.append) == 0 and "would delete 0" in lines[-1]
    assert B.prune_backups(str(tmp_path / "nowhere"), now=NOW) == {"deleted": [], "kept_only_verified": None, "partials_removed": []}


# --------------------------------------------------------------------------- a real cycle on the DISPOSABLE cluster


def seed_accounts(lab):
    """Two accounts with documents and answers, plus an invitation each, in the lab's source database. Returns their ids."""
    store = PGS.PostgresStore(url_for(lab.src))
    made = {}
    for name, email in (("alice", "alice@example.org"), ("bob", "bob@example.org")):
        account = store.create_user_with_workspace(email=email, password_hash="x", created_at="2026-11-01T00:00:00+00:00")
        from ebr_api import ingest as IN
        doc, chunks = IN.prepare_document(f"{name} notes", f"The deployment region of {name.title()} Gateway is {name}-region.", created_at="2026-11-01T00:00:00+00:00")
        store.add_document(doc, chunks, workspace_id=account["workspace_id"])
        store.add_query("2026-11-01T00:00:00+00:00", {"question": "q", "policy": "p", "corpus_version": "v", "model": {}, "response_type": "answer",
                                                       "citations": [{"doc_id": doc["doc_id"]}]}, workspace_id=account["workspace_id"], user_id=account["user_id"])
        made[name] = {**account, "email": email, "doc": doc["doc_id"]}
    import psycopg
    with psycopg.connect(url_for(lab.src), autocommit=True) as conn:
        for tag, who in (("a1", "alice"), ("b1", "bob")):
            conn.execute("INSERT INTO invites (invite_id, token_hash, email, created_at, expires_at, used_by) VALUES (%s, %s, %s, 'n', 'n', %s)",
                         (tag, tag * 32, f"someone-{tag}@example.org", made[who]["user_id"]))
        conn.execute("INSERT INTO invites (invite_id, token_hash, email, created_at, expires_at) VALUES ('c1', %s, 'alice@example.org', 'n', 'n')", ("c1" * 32,))
    made["store"] = store
    return made


def count(database, sql, *args):
    import psycopg
    with psycopg.connect(url_for(database)) as conn:
        return conn.execute(sql, args).fetchone()[0]


@live
@live_roles
def test_a_real_backup_as_the_backup_role_over_tcp_is_verified_and_carries_its_metadata(lab):
    import psycopg
    P.provision_cluster()
    seed_accounts(lab)
    path, size, digest = B.backup(lab.exec, lab.src, R.BACKUP, lab.dir, password=P.PASSWORDS[R.BACKUP])
    kept = set(os.listdir(lab.dir))
    meta = B.read_meta(path)
    assert meta["dumped_as"] == R.BACKUP and meta["dump_sha256"] == digest == B.sha256_of(path) and meta["migration_versions"] == [1, 2, 3, 4, 5]
    with psycopg.connect(url_for(lab.src)) as conn:
        assert meta["fingerprint_digest"] == MG.fingerprint_digest(MG.compute_fingerprint(conn))
        assert conn.execute("SELECT count(*) FROM pg_stat_activity WHERE usename = %s AND datname = %s", (R.BACKUP, lab.src)).fetchone()[0] == 0  # the session ended
    assert meta["erasure_log"] == {"count": 0, "head": EL.GENESIS}
    with pytest.raises(B.BackupError, match="pg_dump failed"):
        B.backup(lab.exec, lab.src, R.BACKUP, lab.dir, password="wrong-" + "x" * 20, now=NOW)
    with pytest.raises(B.BackupError):
        B.backup(lab.exec, lab.src, R.RUNTIME, lab.dir, password=P.PASSWORDS[R.RUNTIME], now=NOW)  # the runtime role may not read the audit log, so it cannot dump the database
    assert set(os.listdir(lab.dir)) == kept  # neither failed attempt left a file behind


@live
@live_roles
def test_a_restored_database_gets_its_owners_and_privileges_back_and_continues_its_numbering(lab):
    import psycopg
    from psycopg.conninfo import make_conninfo
    P.provision_cluster()
    seed_accounts(lab)
    path, _, _ = B.backup(lab.exec, lab.src, R.BACKUP, lab.dir, password=P.PASSWORDS[R.BACKUP])
    report = B.restore(lab.exec, path, lab.tag + "_copy", lab.user)
    copy = lab.tag + "_copy"
    assert report["privileges_reapplied"] is True and report["erasures_replayed"] == 0
    assert lab.snapshot(copy) == lab.snapshot(lab.src)
    with psycopg.connect(url_for(copy), autocommit=True) as conn:
        assert {r[0] for r in conn.execute("SELECT tableowner FROM pg_tables WHERE schemaname = 'public'").fetchall()} == {R.OWNER}
        assert conn.execute("SELECT datacl::text FROM pg_database WHERE datname = %s", (copy,)).fetchone()[0].count("=") >= 4  # explicit CONNECT grants to the four roles
        assert "{=" not in conn.execute("SELECT datacl::text FROM pg_database WHERE datname = %s", (copy,)).fetchone()[0] and ",=" not in conn.execute(
            "SELECT datacl::text FROM pg_database WHERE datname = %s", (copy,)).fetchone()[0]  # PUBLIC has no entry
        assert conn.execute("SELECT has_table_privilege(%s, 'public.documents', 'TRUNCATE'), has_table_privilege(%s, 'public.users', 'DELETE'), "
                            "has_table_privilege(%s, 'public.documents', 'DELETE')", (R.RUNTIME, R.RUNTIME, R.RUNTIME)).fetchone() == (False, False, True)
    with psycopg.connect(make_conninfo(P.conninfo_for(R.RUNTIME), dbname=copy)) as conn:  # the runtime role works in the restored database
        before = conn.execute("SELECT max(query_id) FROM queries").fetchone()[0]
        new_id = conn.execute("INSERT INTO queries (workspace_id, created_at, question, policy, corpus_version, model_config, response_type, response_json) "
                              "SELECT workspace_id, 'n', 'q', 'p', 'v', '{}', 'a', '{}' FROM workspaces LIMIT 1 RETURNING query_id").fetchone()[0]
        assert new_id > before  # the identity sequence continued where it left off
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("TRUNCATE documents")
    assert MG.status_postgres(url_for(copy))[1] == []  # and the restored database is "up to date"


@live
@live_roles
def test_restoring_an_old_backup_purges_the_erased_accounts_again_and_leaves_the_others_intact(lab):
    P.provision_cluster()
    who = seed_accounts(lab)
    old_path, _, _ = B.backup(lab.exec, lab.src, R.BACKUP, lab.dir, password=P.PASSWORDS[R.BACKUP])  # taken BEFORE the purge
    log = log_in(lab.dir)
    EL.purge_user_with_log(who["store"], log, who["alice"]["user_id"])  # alice is erased from the live database
    assert count(lab.src, "SELECT count(*) FROM users WHERE user_id = %s", who["alice"]["user_id"]) == 0
    report = B.restore(lab.exec, old_path, lab.tag + "_old", lab.user)  # the OLD backup still contains alice; the log must remove her
    target = lab.tag + "_old"
    assert report["erasures_replayed"] == 1
    a, b = who["alice"], who["bob"]
    for sql, args in (("SELECT count(*) FROM users WHERE user_id = %s", (a["user_id"],)), ("SELECT count(*) FROM workspaces WHERE workspace_id = %s", (a["workspace_id"],)),
                      ("SELECT count(*) FROM documents WHERE workspace_id = %s", (a["workspace_id"],)), ("SELECT count(*) FROM chunks WHERE workspace_id = %s", (a["workspace_id"],)),
                      ("SELECT count(*) FROM queries WHERE workspace_id = %s", (a["workspace_id"],)), ("SELECT count(*) FROM query_sources WHERE workspace_id = %s", (a["workspace_id"],)),
                      ("SELECT count(*) FROM invites WHERE used_by = %s OR email = 'alice@example.org'", (a["user_id"],))):
        assert count(target, sql, *args) == 0, sql
    assert count(target, "SELECT count(*) FROM users WHERE user_id = %s", b["user_id"]) == 1
    assert count(target, "SELECT count(*) FROM documents WHERE workspace_id = %s", b["workspace_id"]) == 1 and count(target, "SELECT count(*) FROM queries WHERE workspace_id = %s", b["workspace_id"]) == 1
    assert count(target, "SELECT count(*) FROM invites WHERE invite_id = 'b1'") == 1  # bob's invitation survives; only alice's were removed
    assert count(lab.src, "SELECT count(*) FROM documents") == count(target, "SELECT count(*) FROM documents")


@live
@live_roles
def test_a_pending_intent_in_the_log_is_replayed_on_restore_and_refusals_change_nothing(lab):
    P.provision_cluster()
    who = seed_accounts(lab)
    log = log_in(lab.dir)
    older, _, _ = B.backup(lab.exec, lab.src, R.BACKUP, lab.dir, password=P.PASSWORDS[R.BACKUP], now=NOW)
    log.append("intent", who["bob"]["user_id"], who["bob"]["workspace_id"])  # a purge that started and was never finished
    target = lab.tag + "_p"
    report = B.restore(lab.exec, older, target, lab.user)
    assert report["erasures_replayed"] == 1 and count(target, "SELECT count(*) FROM users WHERE user_id = %s", who["bob"]["user_id"]) == 0
    assert count(target, "SELECT count(*) FROM users WHERE user_id = %s", who["alice"]["user_id"]) == 1
    # a backup made AFTER an entry records it; then a truncated or missing log must be refused, and nothing may change
    newer, _, _ = B.backup(lab.exec, lab.src, R.BACKUP, lab.dir, password=P.PASSWORDS[R.BACKUP], now=NOW + datetime.timedelta(seconds=5))
    names_before = lab.names()
    full = open(log.path, "rb").read()
    open(log.path, "wb").write(b"")  # truncated to nothing
    with pytest.raises(B.BackupError, match="older than this backup"):
        B.restore(lab.exec, newer, lab.tag + "_q", lab.user)
    os.remove(log.path)
    with pytest.raises(B.BackupError, match="missing"):
        B.restore(lab.exec, newer, lab.tag + "_q", lab.user)
    bad = bytearray(full)
    bad[40] ^= 0x01
    open(log.path, "wb").write(bytes(bad))
    with pytest.raises(B.BackupError, match="does not verify"):
        B.restore(lab.exec, newer, lab.tag + "_q", lab.user, override_erasure_log=B.OVERRIDE_PHRASE)
    assert lab.names() == names_before  # no staging and no target was created by any refusal
    open(log.path, "wb").write(full)
    assert B.restore(lab.exec, newer, lab.tag + "_q", lab.user)["erasures_replayed"] == 1


@live
@live_roles
def test_a_replay_that_leaves_something_behind_abandons_the_restore_and_the_target_is_unchanged(lab, monkeypatch):
    P.provision_cluster()
    who = seed_accounts(lab)
    path, _, _ = B.backup(lab.exec, lab.src, R.BACKUP, lab.dir, password=P.PASSWORDS[R.BACKUP])
    log_in(lab.dir).append("intent", who["alice"]["user_id"], who["alice"]["workspace_id"])
    target = lab.tag + "_dst"
    B.restore(lab.exec, path, target, lab.user)  # an earlier, good copy
    before, names = lab.snapshot(target), lab.names()
    real = B.erasure_replay_plan
    monkeypatch.setattr(B, "erasure_replay_plan", lambda execute, user, staging, pairs: (["SELECT 1"], real(execute, user, staging, pairs)[1]))  # a replay that deletes nothing
    with pytest.raises(B.BackupError, match="still present"):
        B.restore(lab.exec, path, target, lab.user, confirm=target)
    assert lab.snapshot(target) == before and lab.names() == names
