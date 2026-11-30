"""Migration preflight and post-migration verification (standard library only; the work is done by psql / pg_dump / pg_restore inside the postgres container).

    python deploy/db.py preflight [--production] [--bootstrap]
        For a database that has gated migrations pending (0004, 0005 move existing rows into workspaces) it proves, in this order and stopping at the first failure:
          1. no other client is connected (the backend is stopped);
          2. what the database holds right now (row counts and a fingerprint of the primary keys of documents, chunks and queries);
          3. a backup (as ebr_backup when its secret exists), verified readable, with checksum and metadata;
          4. that the backup RESTORES, into a scratch database, to exactly the same fingerprint (the scratch database is dropped);
          5. that the data did not change while all this ran.
        Only then does it write a gate (``schema_migration_gates``): valid for 15 minutes, for exactly this fingerprint, usable once. The migration runner REFUSES to
        apply a gated migration without a matching gate (ebr_api/migrate.py), so skipping this command is not possible, not merely discouraged.
        It changes the database it runs against (it adds the gate), so like the role commands it refuses the default project ``ebr`` without --production.

    python deploy/db.py verify-migration
        Read-only. Confirms every migration is applied, that the data is exactly what the gate fingerprinted (so nothing was lost or added), that every pre-existing
        row sits in the legacy workspace, and that the schema has the constraints the contract migration promises. On failure it names the verified backup to restore.
        Run it right after the migration and before the backend is started again.
"""

import datetime
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "code"))
import backup as B  # noqa: E402
import roles_cli as RC  # noqa: E402
from ebr_api import ids as IDS  # noqa: E402
from ebr_api import migrate as MG  # noqa: E402
from ebr_api import roles as ROLES  # noqa: E402

SAFE_FILE = re.compile(r"^[A-Za-z0-9_.-]{1,200}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


class PreflightError(Exception):
    """A check failed; nothing was changed except (at most) a backup file and a scratch database that was dropped. The message says what and what to do."""


def pending_gated(applied_versions):
    return [m for m in MG.load_migrations() if m.version not in applied_versions and m.gated]


def applied_versions(execute, user, database):
    if _sql(execute, user, database, "SELECT to_regclass('schema_migrations') IS NOT NULL") != "t":
        return []
    return [int(v) for v in _sql(execute, user, database, "SELECT coalesce(string_agg(version::text, ',' ORDER BY version), '') FROM schema_migrations").split(",") if v]


def _sql(execute, user, database, statement):
    try:
        return B._query(execute, user, database, statement)
    except B.BackupError as exc:
        raise PreflightError(str(exc)) from None


def gate_script(versions, digest, backup_file, backup_sha256, verified, ttl_seconds):
    """The SQL that records a gate. Every value is validated here (hex digests, a plain file name, integers), so nothing needs quoting."""
    if not HEX64.match(digest) or not HEX64.match(backup_sha256) or not SAFE_FILE.match(backup_file) or not all(isinstance(v, int) for v in versions):
        raise PreflightError("refusing to write a gate from unvalidated values")
    joined = ",".join(str(v) for v in sorted(versions))
    # The table is created here by the bootstrap superuser. When the least-privilege roles exist it must belong to the owner role, or the migrator (which acts as
    # that role) cannot read the gate and the migration fails with "permission denied" (found by rehearsing the production sequence on a disposable cluster).
    give_to_owner = ("DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ebr_owner') THEN "
                     "ALTER TABLE schema_migration_gates OWNER TO ebr_owner; END IF; END $$")
    return [MG.GATES_DDL, give_to_owner, "INSERT INTO schema_migration_gates (versions, remaining, fingerprint, backup_file, backup_sha256, restore_verified, expires_at) "
            f"VALUES ('{joined}', '{joined}', '{digest}', '{backup_file}', '{backup_sha256}', {'true' if verified else 'false'}, now() + make_interval(secs => {int(ttl_seconds)}))"]


def restore_check(execute, user, dump, scratch, expected_digest, log):
    """Loads the dump into a scratch database and returns True if its fingerprint equals ``expected_digest``. The scratch database is always dropped."""
    try:
        B._sql(execute, user, "postgres", f'CREATE DATABASE "{scratch}"')
        code, _, err = execute(["pg_restore", "-U", user, "-d", scratch, "--exit-on-error", "--no-owner", "--no-privileges"], stdin_path=dump)
        if code != 0:
            raise PreflightError(f"the backup does not restore: {err.strip()[:300] or 'exit code ' + str(code)}")
        restored = B.read_fingerprint(execute, user, scratch)
        log(f"  scratch restore: {restored['documents']['count']} documents, {restored['chunks']['count']} chunks, {restored['queries']['count']} queries")
        return MG.fingerprint_digest(restored) == expected_digest
    except B.BackupError as exc:
        raise PreflightError(str(exc)) from None
    finally:
        try:
            execute(["psql", "-U", user, "-d", "postgres", "-X", "-c", f'DROP DATABASE IF EXISTS "{scratch}" WITH (FORCE)'])
        except BaseException:  # noqa: BLE001  (best effort; the name says what it is)
            pass


def preflight(execute, cfg, *, directory=None, password=None, backup_user=None, now=None, ttl_seconds=MG.GATE_TTL_SECONDS, log=print):
    """Runs the checks and writes the gate. Returns ``{"versions": [...], "digest": ..., "backup": path, "gate_expires_seconds": ttl}`` or ``None`` when no gated migration is pending."""
    user, database = cfg["EBR_DB_USER"], cfg["EBR_DB_NAME"]
    now = now or datetime.datetime.now(datetime.timezone.utc)
    done = applied_versions(execute, user, database)
    todo = pending_gated(done)
    log(f"database '{database}': migrations applied {done or 'none'}; gated migrations pending: {[m.label for m in todo] or 'none'}")
    if not todo:
        log("nothing to do: no gated migration is pending, so no gate is written")
        return None
    others = int(_sql(execute, user, database, "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid() AND backend_type = 'client backend'"))
    if others:
        raise PreflightError(f"{others} other client connection(s) are open on '{database}': stop the backend first (docker compose stop backend). Nothing was changed.")
    missing = [t for t, _ in MG.FINGERPRINT_TABLES if _sql(execute, user, database, f"SELECT to_regclass('{t}') IS NOT NULL") != "t"]
    if missing:
        raise PreflightError(f"the database lacks the table(s) {missing}: it is not an EvidenceBudgetedRetrieval database")
    before = B.read_fingerprint(execute, user, database)
    digest = MG.fingerprint_digest(before)
    log(f"  contents: {before['documents']['count']} documents, {before['chunks']['count']} chunks, {before['queries']['count']} queries; fingerprint {digest[:16]}...")
    directory = directory or B.backup_dir()
    path, size, sha = B.backup(execute, database, backup_user or user, directory, now=now, password=password)
    log(f"  backup: {os.path.basename(path)} ({B.human(size)}), sha256 {sha[:16]}..., verified readable; metadata saved")
    scratch = f"{database[:30]}_preflight_{now.strftime('%Y%m%d%H%M%S')}"
    if not restore_check(execute, user, path, scratch, digest, log):
        raise PreflightError("the backup restored to DIFFERENT contents than the database holds; it cannot be relied on. No gate was written.")
    log("  the backup restores to exactly the same fingerprint (scratch database dropped)")
    after = B.read_fingerprint(execute, user, database)
    if MG.fingerprint_digest(after) != digest:
        raise PreflightError("the data changed while the preflight ran (something is still writing). No gate was written; stop every writer and run it again.")
    script = gate_script([m.version for m in todo], digest, os.path.basename(path), sha, True, ttl_seconds)
    B._script(execute, user, database, script)
    log(f"gate written for migrations {[m.version for m in todo]}: valid for {ttl_seconds // 60} minutes, usable once, for exactly this data.")
    log("next: python deploy/db.py migrate   (then: python deploy/db.py verify-migration)")
    return {"versions": [m.version for m in todo], "digest": digest, "backup": path, "gate_expires_seconds": ttl_seconds}


def verify_migration(execute, cfg, *, log=print):
    """Read-only. Returns True if everything checks out; prints each check. The caller maps the result to an exit code."""
    user, database = cfg["EBR_DB_USER"], cfg["EBR_DB_NAME"]
    ok = True

    def check(passed, text):
        nonlocal ok
        ok = ok and passed
        log(("PASS  " if passed else "FAIL  ") + text)

    wanted = [m.version for m in MG.load_migrations()]
    done = applied_versions(execute, user, database)
    check(done == wanted, f"migrations applied: {done} (expected {wanted})")
    if done != wanted:
        return False
    gate = _sql(execute, user, database, "SELECT fingerprint, backup_file, backup_sha256, versions, to_char(consumed_at, 'YYYY-MM-DD HH24:MI:SS') FROM schema_migration_gates "
                                         "WHERE consumed_at IS NOT NULL ORDER BY gate_id DESC LIMIT 1")
    live = MG.fingerprint_digest(B.read_fingerprint(execute, user, database))
    if gate:
        digest, backup_file, backup_sha, versions, when = gate.split("|")
        check(digest == live, f"data equals what the preflight fingerprinted (gate for migrations {versions}, used {when} UTC)")
        if digest != live:
            log(f"      restore the verified backup {backup_file} (sha256 {backup_sha}) with: python deploy/db.py restore {backup_file} --target <name>")
    else:
        empty = _sql(execute, user, database, "SELECT (SELECT count(*) FROM documents) + (SELECT count(*) FROM chunks) + (SELECT count(*) FROM queries)") == "0"
        check(empty, "no gate was used: acceptable only because the data tables are empty (nothing could be lost)")
    legacy = IDS.LEGACY_WORKSPACE_ID
    stray = _sql(execute, user, database, f"SELECT (SELECT count(*) FROM documents WHERE workspace_id <> '{legacy}') + (SELECT count(*) FROM chunks WHERE workspace_id <> '{legacy}') "
                                         f"+ (SELECT count(*) FROM queries WHERE workspace_id <> '{legacy}')")
    check(stray == "0", "every pre-existing row is in the legacy workspace" if stray == "0" else f"{stray} row(s) are outside the legacy workspace (expected only straight after migrating)")
    schema = _sql(execute, user, database,
                  "SELECT (SELECT count(*) FROM information_schema.columns WHERE table_schema = 'public' AND column_name = 'workspace_id' AND table_name IN ('documents','chunks','queries') "
                  "AND is_nullable = 'NO' AND column_default IS NULL), "
                  "(SELECT count(*) FROM pg_constraint WHERE conname IN ('documents_pkey','chunks_pkey','chunks_document_fkey','queries_workspace_query_key')), "
                  "(SELECT count(*) FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid WHERE t.relname = 'query_sources' AND c.contype = 'f')")
    columns, constraints, source_keys = (int(x) for x in schema.split("|"))
    check(columns == 3 and constraints == 4 and source_keys >= 2, f"constraints in place: workspace_id NOT NULL without default on 3 tables ({columns}/3), keys ({constraints}/4), query_sources links ({source_keys})")
    check(_sql(execute, user, database, f"SELECT count(*) FROM workspaces WHERE workspace_id = '{legacy}' AND kind = 'legacy'") == "1", "the legacy workspace exists")
    return ok


def cli(command, args, execute, cfg, *, env=None, out=print, err=lambda t: print(t, file=sys.stderr), secret_file=None):
    env = os.environ if env is None else env
    if command == "preflight":
        if RC.refuse_production(args, env):
            err("refusing to run the preflight against the default Compose project 'ebr' (the real data) without --production; it writes a gate into the database. "
                "For development use an isolated project, e.g. COMPOSE_PROJECT_NAME=ebrdev (its own volume)")
            return 2
        role_secret = os.path.join(ROOT, ROLES.SECRET_FILES[ROLES.BACKUP]) if secret_file is None else secret_file
        password = backup_user = None
        if "--bootstrap" not in args and os.path.exists(role_secret):
            with open(role_secret, encoding="utf-8") as handle:
                password, backup_user = handle.read().strip(), ROLES.BACKUP
        try:
            result = preflight(execute, cfg, directory=B.backup_dir(env), password=password, backup_user=backup_user, log=out)
        except (PreflightError, B.BackupError) as exc:
            err(f"preflight failed: {exc}")
            return 1
        return 0
    if command == "verify-migration":
        try:
            return 0 if verify_migration(execute, cfg, log=out) else 1
        except PreflightError as exc:
            err(f"verify-migration failed: {exc}")
            return 1
    err(f"unknown command {command}")
    return 2
