"""PostgreSQL backup and restore (standard library only; the work is done by pg_dump / pg_restore / psql INSIDE the postgres container).

``execute(args, stdin_path=None, stdin_text=None, stdout_path=None)`` runs one client program in the container and returns ``(returncode, stdout, stderr)``
(text; ``stdout`` is empty when it was sent to ``stdout_path``). deploy/db.py supplies the real one; the tests supply fakes.

Backup  : ``pg_dump --format=custom`` streamed to a file on the HOST (default ``backups/``, git-ignored, created mode 0700; never inside the container or the volume).
          Written as ``<name>.partial``, checked with ``pg_restore --list``, given a SHA-256 sidecar and only then renamed, so a failed or interrupted
          backup leaves no file that looks finished.
Role    : the dump is made by the least-privilege role ``ebr_backup`` over the container's network address with its password (see ebr_api/roles.py); the password reaches the container as the
          environment variable PGPASSWORD whose VALUE never appears on a command line. Without that role's secret file the bootstrap superuser is used, as before.
Meta    : next to every dump: ``<name>.sha256`` (the checksum) and ``<name>.meta.json`` (database, time, migration versions, a fingerprint of the data tables, and the head
          of the erasure log at that moment). A dump counts as finished only when all three exist and the dump has been renamed into place last.
Erasure : ``backups/erasures.log`` (ebr_api/erasure_log.py) records account purges. A restore refuses to run against a log that is missing, damaged or OLDER than the
          backup, then purges every logged account again inside the staging database, verifies nothing of them is left, re-applies owners and privileges, and only then swaps.
Prune   : backups older than 30 days are deleted with their checksum and metadata, except that the newest verified backup is never removed if nothing newer verifies.
Restore : never writes into the target directly. The dump is first loaded into a NEW staging database and checked; only then is the staging database
          renamed to the target name, in one transaction. If the target already exists it is renamed aside to ``<target>_before_<stamp>`` in the same
          transaction (nothing is dropped) and the caller must have confirmed by typing the target's name. Any failure or interruption before the rename
          drops the staging database and leaves the target exactly as it was.
"""

import datetime
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "code"))
from ebr_api import erasure_log as EL  # noqa: E402  (standard library only)
from ebr_api import ids as IDS  # noqa: E402
from ebr_api import migrate as MG  # noqa: E402  (the driver is imported lazily inside its functions)
from ebr_api import roles as ROLES  # noqa: E402
DEFAULT_DIR = os.path.join(ROOT, "backups")
DB_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
BACKUP_FILE = re.compile(r"^([a-z_][a-z0-9_]*)-(\d{8}T\d{6}Z)\.dump$")
REQUIRED_TABLES = ("documents", "chunks", "queries", "schema_migrations")
RETENTION_DAYS = 30
META_FORMAT = 1
OVERRIDE_PHRASE = "erased-users-may-reappear"


class BackupError(Exception):
    """Something went wrong; the message says what, and (for a restore) that the target database is unchanged."""


class ConfirmationRequired(BackupError):
    pass


def check_name(name, what="database name"):
    if not isinstance(name, str) or not DB_NAME.match(name):
        raise BackupError(f"{what} {name!r} must be lowercase letters, digits and underscores (at most 63 characters, not starting with a digit)")
    return name


def backup_dir(env=None):
    env = os.environ if env is None else env
    chosen = (env.get("EBR_BACKUP_DIR") or "").strip()
    return os.path.abspath(chosen) if chosen else DEFAULT_DIR


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def check_dump_readable(execute, path):
    """``pg_restore --list`` reads the whole table of contents; a truncated or corrupt file fails here."""
    code, out, err = execute(["pg_restore", "--list"], stdin_path=path)
    if code != 0 or "TABLE" not in out:
        raise BackupError(f"{os.path.basename(path)} is not a readable PostgreSQL custom-format dump ({(err or out).strip()[:200] or 'no table of contents'})")
    return out


# --------------------------------------------------------------------------- queries through the container


def _run(execute, args, password=None, **kw):
    """Runs ``args`` in the container. A password is passed only as the VALUE of the environment variable PGPASSWORD (the name alone is on the command line)."""
    if password is not None:
        kw["extra_env"] = {"PGPASSWORD": password}
    return execute(args, **kw)


TCP_HOST = "postgres"  # the service's own name: it resolves to the container's NETWORK address


def _connect_args(user, database, password):
    """With a password the client connects to the container's network address, where PostgreSQL checks it. NOT 127.0.0.1: the official image trusts loopback and the
    local socket (pg_hba ``trust``), so a loopback connection would accept ANY password and the backup role's limits would mean nothing (found by the real-cluster test)."""
    return (["-h", TCP_HOST] if password is not None else []) + ["-U", user, "-d", database]


def _query(execute, user, database, statement, password=None):
    code, out, err = _run(execute, ["psql", *_connect_args(user, database, password), "-X", "-tA", "-v", "ON_ERROR_STOP=1", "-c", statement], password)
    if code != 0:
        raise BackupError(f"psql failed: {err.strip()[:300] or 'exit code ' + str(code)}")
    return out.strip()


def fingerprint_sql():
    parts = [f"SELECT '{table}', count(*), coalesce(md5(string_agg({key}::text, ',' ORDER BY {key}::text COLLATE \"C\")), '') FROM {table}" for table, key in MG.FINGERPRINT_TABLES]
    return " UNION ALL ".join(parts)


def read_fingerprint(execute, user, database, password=None):
    """``{table: {count, md5}}`` of the data tables, the same measure the migration gate uses."""
    out = _query(execute, user, database, fingerprint_sql(), password)
    found = {}
    try:
        for line in out.splitlines():
            name, count, digest = line.split("|")
            found[name] = {"count": int(count), "md5": digest}
    except ValueError:
        raise BackupError("could not read the data fingerprint of the database (unexpected answer from psql)") from None
    if sorted(found) != sorted(t for t, _ in MG.FINGERPRINT_TABLES):
        raise BackupError("could not read the data fingerprint of the database")
    return found


def meta_path(path):
    return path + ".meta.json"


def read_meta(path):
    """The parsed metadata next to a dump, or None if there is none (a backup made before metadata existed). A damaged file raises."""
    side = meta_path(path)
    if not os.path.exists(side):
        return None
    try:
        with open(side, encoding="utf-8") as handle:
            meta = json.load(handle)
    except (OSError, ValueError):
        raise BackupError(f"{os.path.basename(side)} is damaged") from None
    if not isinstance(meta, dict) or meta.get("format") != META_FORMAT:
        raise BackupError(f"{os.path.basename(side)} has an unexpected format")
    return meta


# --------------------------------------------------------------------------- backup


def backup(execute, database, user, directory, now=None, *, password=None, erasure_log_path=None):
    """Writes ``<directory>/<database>-<UTC stamp>.dump`` (+ ``.sha256`` and ``.meta.json``) and returns ``(path, size_bytes, sha256)``.

    With ``password`` the dump runs over TCP as ``user`` (the ``ebr_backup`` role); otherwise through the container's trusted local socket (the bootstrap role).
    The erasure log (default ``<directory>/erasures.log``) must verify: a damaged log stops the backup, because its head is recorded in the metadata."""
    check_name(database)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    os.makedirs(directory, mode=0o700, exist_ok=True)  # dumps hold every stored document: other local users get no access to a directory we create
    final = os.path.join(directory, f"{database}-{now.strftime('%Y%m%dT%H%M%SZ')}.dump")
    partial = final + ".partial"
    if os.path.exists(final):
        raise BackupError(f"{os.path.basename(final)} already exists; wait a second and run the backup again (an existing backup is never overwritten)")
    log = EL.ErasureLog(erasure_log_path or os.path.join(directory, EL.LOG_NAME))
    try:
        head = log.head()
    except EL.ErasureLogError as exc:
        raise BackupError(f"the erasure log does not verify ({exc}); fix or investigate it before taking a backup") from None
    try:
        code, _, err = _run(execute, ["pg_dump", *_connect_args(user, database, password), "--format=custom", "--no-owner", "--no-privileges"], password, stdout_path=partial)
        if code != 0:
            raise BackupError(f"pg_dump failed: {err.strip()[:300] or 'exit code ' + str(code)}")
        if not os.path.exists(partial) or os.path.getsize(partial) == 0:
            raise BackupError("pg_dump produced an empty file")
        check_dump_readable(execute, partial)
        digest = sha256_of(partial)
        fingerprint = read_fingerprint(execute, user, database, password)
        listed = _query(execute, user, database, "SELECT coalesce(string_agg(version::text, ',' ORDER BY version), '') FROM schema_migrations", password)
        if not re.fullmatch(r"(\d+(,\d+)*)?", listed):
            raise BackupError("could not read the migration history of the database (unexpected answer from psql)")
        versions = [int(v) for v in listed.split(",") if v]
        meta = {"format": META_FORMAT, "database": database, "created_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "dump_file": os.path.basename(final), "dump_sha256": digest,
                "size_bytes": os.path.getsize(partial), "dumped_as": user, "migration_versions": versions, "fingerprint": fingerprint,
                "fingerprint_digest": MG.fingerprint_digest(fingerprint), "erasure_log": {"count": head["count"], "head": head["hash"]}}
        with open(final + ".sha256", "w", encoding="utf-8", newline="\n") as handle:
            handle.write(f"{digest} *{os.path.basename(final)}\n")
        with open(meta_path(final), "w", encoding="utf-8", newline="\n") as handle:
            json.dump(meta, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(partial, final)  # only now does the backup exist under its real name
    except BaseException:
        _remove(partial)
        _remove(final + ".sha256")
        _remove(meta_path(final))
        raise
    return final, os.path.getsize(final), digest


def list_backups(directory):
    """``[(file name, size, modified UTC iso)]`` newest first, for finished backups only."""
    if not os.path.isdir(directory):
        return []
    rows = []
    for name in os.listdir(directory):
        if BACKUP_FILE.match(name):
            stat = os.stat(os.path.join(directory, name))
            rows.append((name, stat.st_size, datetime.datetime.fromtimestamp(stat.st_mtime, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")))
    return sorted(rows, reverse=True)


def backup_time(name):
    match = BACKUP_FILE.match(name)
    return datetime.datetime.strptime(match.group(2), "%Y%m%dT%H%M%SZ").replace(tzinfo=datetime.timezone.utc) if match else None


def _verifies(path):
    try:
        return verify_sidecar(path) is True
    except BackupError:
        return False


def prune_backups(directory, *, now=None, days=RETENTION_DAYS, dry_run=False):
    """Deletes backups (with their checksum and metadata) older than ``days``, judged by the UTC stamp in the file name. Never touches ``erasures.log`` or any other file.

    The newest VERIFIED backup is kept even when it is expired if no newer backup verifies, so a prune can never leave you with nothing restorable.
    Returns ``{"deleted": [...], "kept_only_verified": name or None, "partials_removed": [...]}``."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    cutoff = now - datetime.timedelta(days=days)
    report = {"deleted": [], "kept_only_verified": None, "partials_removed": []}
    if not os.path.isdir(directory):
        return report
    found = sorted((backup_time(n), n) for n in os.listdir(directory) if BACKUP_FILE.match(n))
    expired = [(t, n) for t, n in found if t <= cutoff]
    current = [(t, n) for t, n in found if t > cutoff]
    if expired and not any(_verifies(os.path.join(directory, n)) for _, n in current):
        keep = next(((t, n) for t, n in reversed(expired) if _verifies(os.path.join(directory, n))), None)
        if keep:
            expired.remove(keep)
            report["kept_only_verified"] = keep[1]
    for _, name in expired:
        report["deleted"].append(name)
        if not dry_run:
            for suffix in ("", ".sha256", ".meta.json"):
                _remove(os.path.join(directory, name + suffix))
    for name in os.listdir(directory):  # leftovers of a backup that was killed mid-way
        full = os.path.join(directory, name)
        if name.endswith(".dump.partial") and now.timestamp() - os.path.getmtime(full) > 86400:
            report["partials_removed"].append(name)
            if not dry_run:
                _remove(full)
    return report


def verify_sidecar(path):
    """True if the SHA-256 sidecar matches, None if there is no sidecar; a mismatch raises."""
    side = path + ".sha256"
    if not os.path.exists(side):
        return None
    with open(side, encoding="utf-8") as handle:
        recorded = handle.read().split()[0].lower()
    if recorded != sha256_of(path):
        raise BackupError(f"{os.path.basename(path)} does not match its .sha256 file: the backup is damaged or was modified. Nothing was restored.")
    return True


# --------------------------------------------------------------------------- restore


def _sql(execute, user, database, statement):
    code, out, err = execute(["psql", "-U", user, "-d", database, "-X", "-tA", "-v", "ON_ERROR_STOP=1", "-c", statement])
    if code != 0:
        raise BackupError(f"psql failed: {err.strip()[:300] or 'exit code ' + str(code)}")
    return out.strip()


def _script(execute, user, database, statements):
    """Runs the statements as ONE transaction on the database (psql -1, stdin): all of them or none."""
    code, _, err = execute(["psql", "-U", user, "-d", database, "-X", "-q", "-v", "ON_ERROR_STOP=1", "-1"], stdin_text=";\n".join(statements) + ";\n")
    if code != 0:
        raise BackupError(f"a restore step failed and was rolled back: {err.strip()[:300] or 'exit code ' + str(code)}")


def table_counts(execute, user, database):
    """Row counts of the application tables and the applied migration versions: what a restore must reproduce."""
    missing = _sql(execute, user, database, "SELECT string_agg(t, ',') FROM unnest(ARRAY['documents','chunks','queries','schema_migrations']) AS t WHERE to_regclass(t) IS NULL")
    if missing:
        raise BackupError(f"the restored database lacks the table(s) {missing}: this is not an EvidenceBudgetedRetrieval backup")
    row = _sql(execute, user, database, "SELECT (SELECT count(*) FROM documents), (SELECT count(*) FROM chunks), (SELECT count(*) FROM queries), "
                                         "(SELECT count(*) FROM schema_migrations), (SELECT coalesce(string_agg(version::text, ',' ORDER BY version), '') FROM schema_migrations)").split("|")
    counts = {"documents": int(row[0]), "chunks": int(row[1]), "queries": int(row[2]), "migrations": int(row[3]), "migration_versions": row[4]}
    if counts["migrations"] == 0:
        raise BackupError("the restored database has no migration history; refusing to use it")
    return counts


def erasure_replay_plan(execute, user, staging, pairs):
    """``(statements to purge the logged accounts again, SQL that counts what is left of them)`` for the tables this dump actually has."""
    probe = _sql(execute, user, staging, "SELECT coalesce(to_regclass('users')::text, '') || '|' || coalesce(to_regclass('query_sources')::text, '')")
    has_users, has_sources = (probe.split("|") + ["", ""])[:2]
    if not pairs or not has_users:
        return [], None  # nothing logged, or a dump older than accounts: no account data can be in it
    users = ", ".join("'" + IDS.check_user_id(u) + "'" for u, _ in pairs)
    spaces = ", ".join("'" + IDS.check_workspace_id(w) + "'" for _, w in pairs if w != IDS.LEGACY_WORKSPACE_ID)
    purge = ["DELETE FROM invites WHERE used_by IN (" + users + ") OR email IN (SELECT email FROM users WHERE user_id IN (" + users + "))", "DELETE FROM users WHERE user_id IN (" + users + ")"]
    left = ["(SELECT count(*) FROM users WHERE user_id IN (" + users + "))", "(SELECT count(*) FROM sessions WHERE user_id IN (" + users + "))",
            "(SELECT count(*) FROM invites WHERE used_by IN (" + users + "))"]
    if spaces:
        purge.append("DELETE FROM workspaces WHERE workspace_id IN (" + spaces + ")")
        left.append("(SELECT count(*) FROM workspaces WHERE workspace_id IN (" + spaces + "))")
        if has_sources:  # the data tables carry a workspace only after migration 0004
            left += [f"(SELECT count(*) FROM {t} WHERE workspace_id IN ({spaces}))" for t in ("documents", "chunks", "queries", "query_sources")]
    return purge, "SELECT " + " + ".join(left)


def check_erasure_log(path, meta, override):
    """The log a restore must honour. Returns ``(ErasureLog or None, notes)``; raises ``BackupError`` when the log is missing, damaged or older than the backup."""
    log = EL.ErasureLog(path)
    recorded = (meta or {}).get("erasure_log") or {"count": 0, "head": EL.GENESIS}
    notes = []
    if not log.exists():
        if recorded["count"] > 0:
            if override != OVERRIDE_PHRASE:
                raise BackupError(f"the erasure log ({path}) is missing, but this backup recorded {recorded['count']} entries. Restoring without it could bring erased accounts back. "
                                  f"Find the log (copy it with the backups), or accept the risk by repeating the command with --no-erasure-log {OVERRIDE_PHRASE}")
            notes.append("WARNING: restoring without the erasure log, as instructed; accounts erased after this backup may reappear")
        return None, notes
    try:
        log.read()
    except EL.ErasureLogError as exc:
        raise BackupError(f"the erasure log does not verify ({exc}); it may have been tampered with, so nothing was restored") from None
    if not log.contains(recorded["count"], recorded["head"]):
        if override != OVERRIDE_PHRASE:
            raise BackupError("the erasure log is older than this backup (or belongs to another installation): it does not contain the entry the backup recorded, so it cannot be "
                              f"trusted to list every erased account. Use the log kept with the backups, or accept the risk with --no-erasure-log {OVERRIDE_PHRASE}")
        notes.append("WARNING: the erasure log is older than the backup; restoring as instructed")
    return log, notes


def reapply_privileges(execute, user, staging, log):
    """Owners and privileges are not in a dump (it is taken with --no-owner --no-privileges): put them back inside the staging database. Skipped when the roles do not exist."""
    exists = _sql(execute, user, staging, f"SELECT count(*) FROM pg_roles WHERE rolname = '{ROLES.OWNER}'")
    if exists != "1":
        log("the deployment roles do not exist in this cluster: owners and privileges were not re-applied")
        return False
    tables = [t for t in _sql(execute, user, staging, "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1").splitlines() if t]
    try:
        statements = ROLES.database_statements(staging) + ROLES.prepare_schema_statements("public", tables) + ROLES.grant_statements("public", tables)
    except ROLES.UndeclaredTable as exc:
        raise BackupError(str(exc)) from None
    _script(execute, user, staging, statements)
    log(f"owners and privileges re-applied to {len(tables)} tables")
    return True


def restore(execute, path, target, user, confirm=None, ask=None, now=None, log=print, *, erasure_log_path=None, override_erasure_log=None):
    """Restores ``path`` as database ``target`` through a staging database. Returns a report dict. The target is untouched on any failure.

    ``confirm`` is the name typed by the caller (``--confirm-overwrite``); ``ask(prompt)`` may collect it interactively. A target that already exists
    is replaced only if the confirmation equals its name exactly. Before anything is restored the erasure log (default: ``erasures.log`` next to the backup)
    must be present, valid and at least as new as the backup (``override_erasure_log`` = the phrase ``erased-users-may-reappear`` accepts the risk).
    In the staging database every logged account is purged again, the result is verified, and owners and privileges are re-applied, before the swap.
    """
    check_name(target, "target database name")
    if not os.path.isfile(path):
        raise BackupError(f"no such backup file: {path}")
    now = now or datetime.datetime.now(datetime.timezone.utc)
    stamp = now.strftime("%Y%m%d%H%M%S")
    staging = f"{target[:40]}_restore_{stamp}"
    aside = f"{target[:40]}_before_{stamp}"
    checked = verify_sidecar(path)
    log(("checksum matches the .sha256 file" if checked else "no .sha256 file next to the backup; checking that the dump is readable instead"))
    check_dump_readable(execute, path)
    meta = read_meta(path)
    log(("metadata: backup of '%s' made %s" % (meta["database"], meta["created_utc"])) if meta else "no .meta.json next to the backup (made before metadata existed)")
    erasure_log, notes = check_erasure_log(erasure_log_path or os.path.join(os.path.dirname(os.path.abspath(path)), EL.LOG_NAME), meta, override_erasure_log)
    for note in notes:
        log(note)

    exists = _sql(execute, user, "postgres", f"SELECT count(*) FROM pg_database WHERE datname = '{target}'") == "1"
    if exists:
        typed = confirm
        if typed is None and ask is not None:
            typed = ask(f"Database '{target}' exists and will be REPLACED (the old one is kept as '{aside}'). Type its name to continue: ")
        if typed != target:
            raise ConfirmationRequired(f"database '{target}' already exists; nothing was changed. To replace it, repeat the command with --confirm-overwrite {target}")
        others = int(_sql(execute, user, "postgres", f"SELECT count(*) FROM pg_stat_activity WHERE datname = '{target}'"))
        if others:
            raise BackupError(f"{others} connection(s) are open to '{target}'; stop the backend first (docker compose stop backend). Nothing was changed.")

    log(f"restoring into the staging database {staging} (the target is not touched until this is verified)")
    try:
        _sql(execute, user, "postgres", f'CREATE DATABASE "{staging}"')
        code, _, err = execute(["pg_restore", "-U", user, "-d", staging, "--exit-on-error", "--no-owner", "--no-privileges"], stdin_path=path)
        if code != 0:
            raise BackupError(f"pg_restore failed: {err.strip()[:300] or 'exit code ' + str(code)}")
        replayed = 0
        if erasure_log is not None:
            pairs = EL.targets(erasure_log)
            purge, left_sql = erasure_replay_plan(execute, user, staging, pairs)
            if purge:
                _script(execute, user, staging, purge)
                remaining = int(_sql(execute, user, staging, left_sql))
                if remaining:
                    raise BackupError(f"{remaining} row(s) of erased accounts are still present after the purge was replayed")
                replayed = len(pairs)
                log(f"erasure log replayed: {replayed} erased account(s) purged again and verified absent")
        privileges = reapply_privileges(execute, user, staging, log)
        counts = table_counts(execute, user, staging)
        swap = "BEGIN;\n" + (f'ALTER DATABASE "{target}" RENAME TO "{aside}";\n' if exists else "") + f'ALTER DATABASE "{staging}" RENAME TO "{target}";\nCOMMIT;\n'
        code, _, err = execute(["psql", "-U", user, "-d", "postgres", "-X", "-v", "ON_ERROR_STOP=1"], stdin_text=swap)
        if code != 0:
            raise BackupError(f"could not put the restored database in place: {err.strip()[:300]}")
    except BaseException as error:
        try:
            execute(["psql", "-U", user, "-d", "postgres", "-X", "-c", f'DROP DATABASE IF EXISTS "{staging}" WITH (FORCE)'])
        except BaseException:
            pass  # best effort; a leftover staging database is harmless and is named so it can be recognised
        if isinstance(error, BackupError):
            raise BackupError(f"{error}. The restore was abandoned and '{target}' is unchanged.") from error
        raise
    return {"target": target, "kept_previous_as": aside if exists else None, "counts": counts, "erasures_replayed": replayed, "privileges_reapplied": privileges}


# --------------------------------------------------------------------------- command line


def human(size):
    return f"{size / 1024:.1f} KiB" if size < 1 << 20 else f"{size / (1 << 20):.1f} MiB"


def cli(command, args, execute, cfg, env=None, out=print, stdin_is_tty=None, secret_file=None):
    """``backup``, ``backups`` and ``restore`` for deploy/db.py. Returns the process exit code."""
    import argparse
    directory_default = backup_dir(env)
    try:
        if command == "backup":
            parser = argparse.ArgumentParser(prog="db.py backup")
            parser.add_argument("--db", default=cfg["EBR_DB_NAME"], help="database to back up (default: the application database)")
            parser.add_argument("--dir", default=directory_default, help="where to write it (default: backups/, or EBR_BACKUP_DIR)")
            parser.add_argument("--bootstrap", action="store_true", help="dump as the bootstrap superuser instead of the ebr_backup role")
            ns = parser.parse_args(args)
            role_secret = os.path.join(ROOT, ROLES.SECRET_FILES[ROLES.BACKUP]) if secret_file is None else secret_file
            if not ns.bootstrap and os.path.exists(role_secret):
                with open(role_secret, encoding="utf-8") as handle:
                    password = handle.read().strip()
                user, who = ROLES.BACKUP, "the ebr_backup role over TCP"
            else:
                password, user, who = None, cfg["EBR_DB_USER"], "the bootstrap role (no ebr_backup secret file; run `db.py secret --roles` and `provision-roles` for least privilege)"
            path, size, digest = backup(execute, ns.db, user, os.path.abspath(ns.dir), password=password)
            out(f"backup written: {path}\n  size {human(size)}  sha256 {digest}  dumped as {who}\n  verified readable with pg_restore --list; checksum and metadata saved next to it")
            return 0
        if command == "backups":
            parser = argparse.ArgumentParser(prog="db.py backups")
            parser.add_argument("--dir", default=directory_default)
            parser.add_argument("--prune", action="store_true", help=f"delete backups older than --days (default {RETENTION_DAYS}) with their checksum and metadata")
            parser.add_argument("--days", type=int, default=RETENTION_DAYS)
            parser.add_argument("--dry-run", action="store_true", help="with --prune: only list what would be deleted")
            ns = parser.parse_args(args)
            if ns.prune:
                if ns.days < 1:
                    raise BackupError("--days must be at least 1")
                report = prune_backups(os.path.abspath(ns.dir), days=ns.days, dry_run=ns.dry_run)
                out(("would delete " if ns.dry_run else "deleted ") + f"{len(report['deleted'])} backup(s) older than {ns.days} days" + "".join(f"\n  {n}" for n in report["deleted"]))
                if report["kept_only_verified"]:
                    out(f"kept {report['kept_only_verified']} although it is older than {ns.days} days: it is the newest backup that verifies")
                return 0
            rows = list_backups(os.path.abspath(ns.dir))
            out(f"{os.path.abspath(ns.dir)}: {len(rows)} backup(s)")
            for name, size, when in rows:
                out(f"  {name}  {human(size)}  {when}")
            return 0
        if command == "restore":
            parser = argparse.ArgumentParser(prog="db.py restore")
            parser.add_argument("file", help="a .dump file (a bare name is looked up in the backup directory)")
            parser.add_argument("--target", required=True, help="database to create; replacing an existing one needs --confirm-overwrite")
            parser.add_argument("--confirm-overwrite", default=None, metavar="NAME", help="the target's name, repeated, to allow replacing it")
            parser.add_argument("--erasure-log", default=None, metavar="FILE", help="the erasure log (default: erasures.log next to the backup)")
            parser.add_argument("--no-erasure-log", default=None, metavar="PHRASE", help=f"accept restoring without a usable erasure log by typing: {OVERRIDE_PHRASE}")
            ns = parser.parse_args(args)
            path = ns.file if os.path.isabs(ns.file) or os.path.exists(ns.file) else os.path.join(directory_default, ns.file)
            tty = sys.stdin.isatty() if stdin_is_tty is None else stdin_is_tty
            report = restore(execute, os.path.abspath(path), ns.target, cfg["EBR_DB_USER"], confirm=ns.confirm_overwrite, ask=(input if tty else None), log=out,
                             erasure_log_path=ns.erasure_log, override_erasure_log=ns.no_erasure_log)
            c = report["counts"]
            out(f"restored as database '{report['target']}': {c['documents']} documents, {c['chunks']} chunks, {c['queries']} queries, migrations applied: {c['migration_versions']}")
            if report["kept_previous_as"]:
                out(f"the previous database was kept as '{report['kept_previous_as']}' (drop it yourself when you no longer need it; nothing deletes it)")
            return 0
    except ConfirmationRequired as error:
        out(f"not confirmed: {error}")
        return 3
    except BackupError as error:
        out(f"error: {error}")
        return 1
    except KeyboardInterrupt:
        out("interrupted; any staging database was removed and the target was not changed")
        return 130
    raise ValueError(command)
