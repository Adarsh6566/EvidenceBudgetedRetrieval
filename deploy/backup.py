"""PostgreSQL backup and restore (standard library only; the work is done by pg_dump / pg_restore / psql INSIDE the postgres container).

``execute(args, stdin_path=None, stdin_text=None, stdout_path=None)`` runs one client program in the container and returns ``(returncode, stdout, stderr)``
(text; ``stdout`` is empty when it was sent to ``stdout_path``). deploy/db.py supplies the real one; the tests supply fakes.

Backup  : ``pg_dump --format=custom`` streamed to a file on the HOST (default ``backups/``, git-ignored, created mode 0700; never inside the container or the volume).
          Written as ``<name>.partial``, checked with ``pg_restore --list``, given a SHA-256 sidecar and only then renamed, so a failed or interrupted
          backup leaves no file that looks finished.
Restore : never writes into the target directly. The dump is first loaded into a NEW staging database and checked; only then is the staging database
          renamed to the target name, in one transaction. If the target already exists it is renamed aside to ``<target>_before_<stamp>`` in the same
          transaction (nothing is dropped) and the caller must have confirmed by typing the target's name. Any failure or interruption before the rename
          drops the staging database and leaves the target exactly as it was.
"""

import datetime
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DIR = os.path.join(ROOT, "backups")
DB_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
BACKUP_FILE = re.compile(r"^([a-z_][a-z0-9_]*)-(\d{8}T\d{6}Z)\.dump$")
REQUIRED_TABLES = ("documents", "chunks", "queries", "schema_migrations")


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


# --------------------------------------------------------------------------- backup


def backup(execute, database, user, directory, now=None):
    """Writes ``<directory>/<database>-<UTC stamp>.dump`` (+ ``.sha256``) and returns ``(path, size_bytes, sha256)``."""
    check_name(database)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    os.makedirs(directory, mode=0o700, exist_ok=True)  # dumps hold every stored document: other local users get no access to a directory we create
    final = os.path.join(directory, f"{database}-{now.strftime('%Y%m%dT%H%M%SZ')}.dump")
    partial = final + ".partial"
    if os.path.exists(final):
        raise BackupError(f"{os.path.basename(final)} already exists; wait a second and run the backup again (an existing backup is never overwritten)")
    try:
        code, _, err = execute(["pg_dump", "-U", user, "-d", database, "--format=custom", "--no-owner", "--no-privileges"], stdout_path=partial)
        if code != 0:
            raise BackupError(f"pg_dump failed: {err.strip()[:300] or 'exit code ' + str(code)}")
        if not os.path.exists(partial) or os.path.getsize(partial) == 0:
            raise BackupError("pg_dump produced an empty file")
        check_dump_readable(execute, partial)
        digest = sha256_of(partial)
        with open(final + ".sha256", "w", encoding="utf-8", newline="\n") as handle:
            handle.write(f"{digest} *{os.path.basename(final)}\n")
        os.replace(partial, final)  # only now does the backup exist under its real name
    except BaseException:
        _remove(partial)
        _remove(final + ".sha256")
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


def restore(execute, path, target, user, confirm=None, ask=None, now=None, log=print):
    """Restores ``path`` as database ``target`` through a staging database. Returns a report dict. The target is untouched on any failure.

    ``confirm`` is the name typed by the caller (``--confirm-overwrite``); ``ask(prompt)`` may collect it interactively. A target that already exists
    is replaced only if the confirmation equals its name exactly.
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
    return {"target": target, "kept_previous_as": aside if exists else None, "counts": counts}


# --------------------------------------------------------------------------- command line


def human(size):
    return f"{size / 1024:.1f} KiB" if size < 1 << 20 else f"{size / (1 << 20):.1f} MiB"


def cli(command, args, execute, cfg, env=None, out=print, stdin_is_tty=None):
    """``backup``, ``backups`` and ``restore`` for deploy/db.py. Returns the process exit code."""
    import argparse
    directory_default = backup_dir(env)
    try:
        if command == "backup":
            parser = argparse.ArgumentParser(prog="db.py backup")
            parser.add_argument("--db", default=cfg["EBR_DB_NAME"], help="database to back up (default: the application database)")
            parser.add_argument("--dir", default=directory_default, help="where to write it (default: backups/, or EBR_BACKUP_DIR)")
            ns = parser.parse_args(args)
            path, size, digest = backup(execute, ns.db, cfg["EBR_DB_USER"], os.path.abspath(ns.dir))
            out(f"backup written: {path}\n  size {human(size)}  sha256 {digest}\n  verified readable with pg_restore --list; checksum saved next to it")
            return 0
        if command == "backups":
            parser = argparse.ArgumentParser(prog="db.py backups")
            parser.add_argument("--dir", default=directory_default)
            ns = parser.parse_args(args)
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
            ns = parser.parse_args(args)
            path = ns.file if os.path.isabs(ns.file) or os.path.exists(ns.file) else os.path.join(directory_default, ns.file)
            tty = sys.stdin.isatty() if stdin_is_tty is None else stdin_is_tty
            report = restore(execute, os.path.abspath(path), ns.target, cfg["EBR_DB_USER"], confirm=ns.confirm_overwrite, ask=(input if tty else None), log=out)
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
