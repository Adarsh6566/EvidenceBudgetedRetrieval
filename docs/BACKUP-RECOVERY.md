# PostgreSQL backup, restore and recovery

Backups are `pg_dump` files (custom format, compressed) written **on the host**, in `backups/` (git-ignored, never copied into an image; `EBR_BACKUP_DIR` or `--dir` chooses another folder). They are created and restored by `deploy/db.py`; `pg_dump`, `pg_restore` and `psql` run inside the postgres container over its local socket, so no password is typed, passed or stored. The stack (or `python deploy/db.py up`) must be running. Run the helper with the project's Python (`.venv\Scripts\python.exe deploy\db.py ...` on Windows).

## Back up

```bash
python deploy/db.py backup            # backups/ebr-<UTC stamp>.dump + .dump.sha256
python deploy/db.py backups           # list them
```

It is a consistent snapshot taken while the application keeps running (no downtime). The file is written as `*.partial`, proved readable with `pg_restore --list`, given a SHA-256 sidecar and only then renamed; a failed or interrupted backup leaves no finished-looking file, and an existing backup is never overwritten. Copy `backups/` somewhere else too (another disk, cloud storage): a backup next to the data does not protect against losing the machine. The files contain every stored document and question, so treat them like the database itself (they are not encrypted).

## Restore

A restore **never writes into the target directly**. It loads the dump into a new staging database, checks it (checksum, readable, the four application tables present, migration history present), and only then renames the staging database to the target name in one transaction.

```bash
python deploy/db.py restore ebr-20261110T144806Z.dump --target ebr_check      # a NEW database: no confirmation needed, nothing else touched
python deploy/db.py restore ebr-20261110T144806Z.dump --target ebr --confirm-overwrite ebr     # replace the live database
```

- `--target` is mandatory (there is no default), and an existing target is replaced only if you repeat its name (`--confirm-overwrite NAME`, or type it at the prompt in a terminal).
- The replaced database is **not dropped**: it is renamed to `<target>_before_<timestamp>` in the same transaction, so you can go back. Drop it yourself when you are sure: `docker compose exec -T postgres psql -U ebr -d postgres -c 'DROP DATABASE "ebr_before_..."'`.
- The restore refuses if anything is connected to the target. Stop the backend first: `docker compose stop backend frontend`, restore, then `python deploy/db.py stack-up` (the backend waits for the migrations, which are all recorded in the restored history).
- A checksum mismatch, an unreadable or truncated dump, a failure during the load, a verification failure or Ctrl+C all abandon the restore: the staging database is dropped and the target is exactly as it was (the message says so).

## Recovery procedures

- **Lost or damaged data, container still works:** stop the backend, restore the latest good backup over `ebr` as above, start the stack, check the UI. The damaged database remains as `ebr_before_<stamp>` for forensics.
- **Container or volume lost:** `python deploy/db.py secret` (only if the password file is gone; a new password means a new database), `python deploy/db.py stack-up` (creates an empty, migrated database), then `restore <file> --target ebr --confirm-overwrite ebr` with the backend stopped. The password file is not part of the backup: keep a copy of `secrets/ebr_db_password.txt` separately if you ever rebuild the volume with it.
- **Try a backup without risk:** restore it to a scratch name (`--target ebr_check`), inspect it with `psql`, then drop it.
- **A hard-killed restore** (client process killed, power loss) can leave one staging database named `<target>_restore_<14 digits>`. It is harmless and never used; list with `psql ... -c '\l'` and drop it with `DROP DATABASE "<name>"`. The target was not touched.

## What is and is not covered

Covered: the whole `ebr` database (documents, chunks, queries, `schema_migrations`, sequences, indexes). Not covered: the password file, the Docker images (rebuild from source), the SQLite databases of local development (copy those files), and the Ollama models. Restoring an old backup brings back the old data and its migration history; later migrations are applied by the next `stack-up`.
