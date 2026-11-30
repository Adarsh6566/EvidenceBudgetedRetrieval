# PostgreSQL backup, restore and recovery

Backups are `pg_dump` files (custom format, compressed) written **on the host**, in `backups/` (git-ignored, mode 0700, never copied into an image; `EBR_BACKUP_DIR` or `--dir` chooses another folder). They are created and restored by `deploy/db.py`; `pg_dump`, `pg_restore` and `psql` run inside the postgres container. The stack (or `python deploy/db.py up`) must be running. Run the helper with the project's Python (`.venv\Scripts\python.exe deploy\db.py ...` on Windows).

Next to every backup `ebr-<UTC stamp>.dump` there are two small files, and the backup counts as finished only when all three exist (the dump is renamed into place last):

| file | content |
|---|---|
| `….dump.sha256` | the SHA-256 of the dump |
| `….dump.meta.json` | database, time, who dumped it, applied migration versions, a fingerprint of the data tables (row counts and an MD5 of the primary keys), and the head of the erasure log at that moment |
| `erasures.log` (one per backup directory) | the record of erased accounts, see below |

## Back up

```bash
python deploy/db.py backup            # backups/ebr-<UTC stamp>.dump + .sha256 + .meta.json
python deploy/db.py backups           # list them
python deploy/db.py backups --prune [--days 30] [--dry-run]      # delete expired backups (see Retention)
```

It is a consistent snapshot taken while the application keeps running (no downtime). The file is written as `*.partial`, proved readable with `pg_restore --list`, given its checksum and metadata and only then renamed; a failed or interrupted backup leaves no finished-looking file, and an existing backup is never overwritten. Copy `backups/` somewhere else too (`deploy/offbox_sync.sh`; the destination and rules are in [PRODUCTION-ROLLOUT.md](PRODUCTION-ROLLOUT.md), "Off-box backup"), **including `erasures.log`** (another disk, cloud storage): a backup next to the data does not protect against losing the machine, and a backup restored without its erasure log can bring erased accounts back. The files contain every stored document and question (and password hashes), so treat them like the database itself (they are not encrypted).

**Who dumps.** When `secrets/ebr_backup_password.txt` exists (`python deploy/db.py secret --roles`, see [DEPLOYMENT.md](DEPLOYMENT.md)) the dump is made by the least-privilege role `ebr_backup`: it can read everything and write nothing. It connects to the container's *network* address, not to `127.0.0.1` or the socket, because the official PostgreSQL image **trusts** local connections without a password; over the network address the password is really checked (a test proves that a wrong password is refused). The password reaches the container as the value of the environment variable `PGPASSWORD` (only the variable's *name* is on the command line, so it is not visible in a process list). Without that secret file, or with `--bootstrap`, the dump is made by the bootstrap superuser over the trusted socket, as before.

## Retention and the deletion delay

- **Backups are kept for 30 days.** `backups --prune` deletes backups older than `--days` (default 30) together with their checksum and metadata, judging by the UTC stamp in the file name. It never deletes `erasures.log` or any file that is not a backup. The newest backup that still verifies (its checksum matches) is kept even if it is older, so a prune can never leave you with nothing restorable (it says so). Run it daily from the host, e.g. cron: `0 3 * * * cd /srv/ebr && python deploy/db.py backups --prune`.
- **Query history is kept for 30 days** in the database itself (older answers are invisible at once and deleted as new ones are written, or by the store's prune).
- **The deletion delay.** When a user's data is deleted (a document, an answer, or the whole account) it disappears from the live database immediately, but **it remains inside every backup file made earlier, for up to 30 days** (31 counting the daily prune), and it cannot be removed from a backup file selectively. This is the price of backups. Two rules limit the consequences: a restore never resurrects an erased *account* (see below), and backups are deleted after 30 days. If you need a stricter promise, shorten `--days`.
- Documents or answers a user deleted *after* a backup are **not** replayed on restore: restoring a backup is a return to that point in time, and those deletions come back. Only account purges are logged and replayed.

## The erasure log

`backups/erasures.log` records account purges, outside the database, so that a restore can purge them again. One JSON line per event, hash-chained (each line carries the hash of the previous one), holding **identifiers only** (no e-mail, no text). A purge is written as: (1) an `intent` line, forced to disk, (2) the deletion in the database, (3) a `done` line. A crash between the steps leaves an intent without a done; the next restore (or `erasure_log.reconcile`, which the admin tooling runs) repeats the idempotent purge. A torn last line (a crash while writing) was never durable, so the purge never started; it is discarded by the next append.

It is tamper-evident, not tamper-proof: an edited, reordered or mid-file-deleted line breaks the chain and is detected. Dropping lines from the *end* (or substituting an older copy) cannot be seen in the file, so every backup records the log's head, and a restore requires the log to contain it.

## Restore

A restore **never writes into the target directly**. It loads the dump into a new staging database and only then renames the staging database to the target name in one transaction.

```bash
python deploy/db.py restore ebr-20261110T144806Z.dump --target ebr_check      # a NEW database: no confirmation needed, nothing else touched
python deploy/db.py restore ebr-20261110T144806Z.dump --target ebr --confirm-overwrite ebr     # replace the live database
```

In order, and abandoning everything (staging dropped, target unchanged) at the first failure:

1. the checksum matches and the dump is readable; the metadata is read;
2. **the erasure log is checked**: it must exist (if the backup recorded entries), verify (chain intact) and contain the head the backup recorded, i.e. be at least as new as the backup. A missing, damaged, older or foreign log refuses the restore before anything is created. A damaged (tampered) log is refused even with the override below;
3. the dump is loaded into the staging database;
4. **every logged account is purged again** there (invitations naming the address, the account, its workspace and, by cascade, all its documents, chunks, answers and sessions), including purges that crashed before their `done`; then the staging database is **verified**: not a row of any erased account may remain, or the restore is abandoned;
5. owners and privileges are re-applied (a dump carries none): table ownership to `ebr_owner`, the grants of `ebr_api/roles.py`, and who may connect to the database. This step is skipped, with a message, in a cluster where the roles were never created, and refuses a table that has no declared privileges;
6. the application tables and migration history are checked, then the swap.

- `--target` is mandatory, and an existing target is replaced only if you repeat its name (`--confirm-overwrite NAME`, or type it at the prompt in a terminal).
- The replaced database is **not dropped**: it is renamed to `<target>_before_<timestamp>` in the same transaction. Drop it yourself when you are sure: `docker compose exec -T postgres psql -U ebr -d postgres -c 'DROP DATABASE "ebr_before_..."'`.
- The restore refuses if anything is connected to the target. Stop the backend first: `docker compose stop backend frontend`, restore, then `python deploy/db.py stack-up` (the backend waits for the migrations, which are all recorded in the restored history).
- `--erasure-log FILE` names the log if it is not next to the backup. `--no-erasure-log erased-users-may-reappear` accepts the risk when the log is missing or older than the backup (for example after losing the machine and keeping only an old copy of the log). Typing that phrase is a deliberate act: the restore prints a warning and accounts erased after the backup **may come back**; purge them again by hand.
- A checksum mismatch, an unreadable or truncated dump, a failure during the load, a failed replay, a verification failure or Ctrl+C all abandon the restore: the staging database is dropped and the target is exactly as it was.

## Recovery procedures

- **Lost or damaged data, container still works:** stop the backend, restore the latest good backup over `ebr` as above, start the stack, check the UI. The damaged database remains as `ebr_before_<stamp>` for forensics.
- **Container or volume lost:** `python deploy/db.py secret` (only if the password file is gone; a new password means a new database), `python deploy/db.py stack-up`, then (with roles in use) `provision-roles` and `stack-up --roles`, then `restore <file> --target ebr --confirm-overwrite ebr` with the backend stopped, **with `erasures.log` next to the dump**. The password files are not part of the backup: keep copies of `secrets/` separately.
- **Machine lost, only an old copy of the backups and log survives:** restore will refuse if the log is older than the newest backup you kept; use the backup that matches the log you have, or accept the risk with the phrase above and re-purge the accounts you know were erased.
- **Try a backup without risk:** restore it to a scratch name (`--target ebr_check`), inspect it with `psql`, then drop it.
- **A hard-killed restore** (client process killed, power loss) can leave one staging database named `<target>_restore_<14 digits>`. It is harmless and never used; list with `psql ... -c '\l'` and drop it with `DROP DATABASE "<name>"`. The target was not touched.

## What is and is not covered

Covered: the whole `ebr` database (accounts, workspaces, documents, chunks, queries and their sources, `schema_migrations`, sequences, indexes). Not covered: the password files, the Docker images (rebuild from source), the SQLite databases of local development (a SQLite file is upgraded in place with a verified copy `<file>.pre-v5-<time>` next to it; copy those yourself), and the Ollama models. Restoring an old backup brings back the old data and its migration history; later migrations are applied by the next `stack-up`. The erasure log is **not** inside any backup file (that is the point), so it must be copied with them.

Before a migration that rewrites existing data, a backup is not optional: see "Migrating a database that already holds data" in [DEPLOYMENT.md](DEPLOYMENT.md); the migration runner refuses to proceed without the verified backup that `python deploy/db.py preflight` makes.
