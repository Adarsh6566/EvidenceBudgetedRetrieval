# Running the whole application in containers

PostgreSQL, a one-shot migration job, the backend (FastAPI, one Uvicorn worker) and the frontend (Nginx serving the built React UI and proxying `/api`) run together with Docker Compose. Only **http://127.0.0.1:8080** is published, and only on the loopback interface. PostgreSQL and the backend have no published ports. The model server (Ollama) is **not** part of the stack.

```
browser ──► 127.0.0.1:8080 ──► frontend (Nginx, unprivileged) ──/api/──► backend (FastAPI, 1 worker) ──► postgres (volume ebr_pgdata)
                                                                              ▲ migrations job (python -m ebr_api.migrate) must finish first
network "private" (internal: no route to the internet) joins all four; "edge" (normal) joins only the frontend, so it can be published
```

## Commands (from the repository root; Docker Desktop with Compose v2)

```bash
python deploy/db.py secret       # once: creates secrets/ebr_db_password.txt (git-ignored; an existing file is never touched or printed)
python deploy/db.py stack-up     # builds both images, starts everything, waits until healthy (about 20 s once built)
python deploy/db.py stack-ps     # services and health
python deploy/db.py stack-down   # removes the containers; the database volume (and so your data) is kept
```

Open http://127.0.0.1:8080/. On Windows the helper finds Docker Desktop even when `docker` is not on PATH (a terminal opened before the install); otherwise open a new terminal.

## What guarantees what

| Concern | How |
|---|---|
| Backend waits for migrations | `migrate` is a Compose service the backend depends on with `service_completed_successfully`; the backend's store also waits (`EBR_DB_WAIT_SECONDS`) until every migration is recorded and refuses to start otherwise |
| Data survives | PostgreSQL data is in the named volume `ebr_pgdata` (`ebr_ebr_pgdata` on disk). Restarting or recreating any container, or `stack-down` then `stack-up`, keeps it. Only `docker compose down -v` deletes it, and nothing here runs that |
| Secrets | the database password is a Docker secret mounted as `/run/secrets/ebr_db_password`; it is in no image layer, environment variable, Compose file or `.env` |
| Private services | no `ports:` on PostgreSQL, migrate or backend; the backend's address is `backend:8731` inside the network only |
| Hardening | non-root user (backend 10001, Nginx 101), read-only root filesystems, all capabilities dropped, `no-new-privileges`, CSP and other security headers from Nginx, requests over 2 MB refused |
| One worker | `python -m ebr_api` runs a single Uvicorn process (the in-memory index and the lock are process-local); never add workers without changing the design |
| Reproducible builds | the backend installs exactly `requirements-api.lock` (`python deploy/db.py lock` regenerates it); the UI installs exactly `package-lock.json` |
| DNS rebinding | Nginx answers only `Host: 127.0.0.1` / `localhost` (any other Host gets no reply: `default_server` returns 444) and forwards the browser's own Host, so the backend's allow-list (`localhost, 127.0.0.1`) checks it again; origins `http://127.0.0.1:8080` / `http://localhost:8080` (`EBR_API_ALLOWED_HOSTS`, `EBR_API_ALLOWED_ORIGINS`) |
| API documentation | `/api/docs`, `/api/redoc` and `/api/openapi.json` are answered 404 by Nginx (still available on a host-run API) |
| Image pinning | the four base images are pinned by digest; PostgreSQL keeps only the five capabilities its entrypoint needs (CHOWN, DAC_OVERRIDE, FOWNER, SETGID, SETUID) and a read-only root filesystem; every service has a process limit |

`EBR_PUBLIC_PORT` (default 8080) changes the published port; set it in `.env` (see `.env.example`).

## Ollama and answering questions

The containerised backend has no model: ingestion, listing and deletion work, `/health` reports `degraded`, and `/query` answers `503 provider_disabled`. The local Ollama provider connects to loopback only (a deliberate, tested rule), and a container cannot reach a server bound to the Windows host's loopback, so **to answer questions run the API on the host** next to native Ollama:

```bash
python deploy/db.py up      # development mode: only PostgreSQL, published on 127.0.0.1:5433 (use either this or stack-up, not both)
```
then, in a second terminal, with the settings printed by `python deploy/db.py env`:
```bash
EBR_OLLAMA_ENABLE=1 EBR_OLLAMA_MODEL=qwen3:8b python -m ebr_api      # SQLite by default; add the EBR_DB_* variables to use the PostgreSQL above
```
**Hosted deployment:** the container reaches a native (or other private-machine) Ollama through `compose.model.yaml`: an internal `model` network holding only the backend and an Nginx *model gate* (`deploy/model-gate.conf`) that forwards `POST /api/chat` and `GET /api/tags` and refuses everything else with 403. The backend's allow-listed transport (`ebr_api/model_transport.py`, `EBR_MODEL_ADDRESS`) takes only a literal private address, sends only those two requests, follows no redirects and ignores proxy variables. The host firewall part is `deploy/model_firewall.sh`. See [PRODUCTION-ROLLOUT.md](PRODUCTION-ROLLOUT.md).

## Backup and recovery

`python deploy/db.py backup` writes a verified `pg_dump` (with checksum and metadata) to `backups/` (git-ignored); `restore` goes through a staging database, honours the erasure log, re-applies privileges and never overwrites without confirmation; `backups --prune` enforces the 30-day retention. See [BACKUP-RECOVERY.md](BACKUP-RECOVERY.md).

## Database roles (hosted, multi-user deployment)

The hosted deployment does not let any long-running service use the database superuser. Five roles (`code/ebr_api/roles.py` is the single source of truth, and a test compares it with the effective privileges in a real database):

| role | used by | may |
|---|---|---|
| `ebr` (bootstrap superuser, unchanged) | nothing long-running; break-glass work and restores | everything |
| `ebr_owner` (no login) | owns every table | - |
| `ebr_migrator` | the one-shot `migrate` step, which takes on `ebr_owner` (`EBR_DB_SET_ROLE`) | DDL (migrations) |
| `ebr_runtime` | the backend | read and write the data tables; **no DDL, no TRUNCATE, no DELETE on users or workspaces**, no change to stored documents, answers or the audit log |
| `ebr_admin` | the admin tooling (on demand) | account administration, purging accounts, pruning; no DDL; the audit log is append-only |
| `ebr_backup` | `pg_dump` | read everything (`pg_read_all_data`), write nothing |

Each service mounts only its own password file (`compose.roles.yaml`; the admin and backup passwords are never mounted into a long-running container). Roles are **cluster-wide** objects, so the commands that create them refuse to run against the default Compose project `ebr` (the one holding the real data) unless you pass `--production`; development and CI use an isolated project (`COMPOSE_PROJECT_NAME=ebrdev`, its own volume) or a throw-away runner.

Rollout on a database that is already running (do not skip the backup; nothing here is done automatically):

```bash
python deploy/db.py backup                                  # a verified backup first
python deploy/db.py secret --roles                          # secrets/ebr_<role>_password.txt for the four login roles
python deploy/db.py provision-roles --dry-run --production  # read what will happen (passwords masked); nothing is executed
python deploy/db.py provision-roles --production            # create the roles, move table ownership to ebr_owner, apply the privileges (one transaction)
python deploy/db.py stack-up --roles                        # recreate migrate and backend with their own roles (compose.roles.yaml)
```

`provision-roles` keeps the password of a role that already exists (so re-running never desynchronises a secret file); `--reset-passwords` sets them from the files. After every migration and every restore the privileges are re-asserted (`EBR_DB_APPLY_GRANTS=1` in the migrate step; the restore does it itself; or run `python deploy/db.py apply-grants`). A table without declared privileges stops that step, so a new table cannot silently end up unprotected.

**A weakness of the official PostgreSQL image to know about:** its `pg_hba.conf` trusts the local socket and `127.0.0.1` *inside the container*. Anything that can run a command in the container (anyone who can `docker exec`) can therefore connect as any role, the superuser included, without a password. The roles protect against a compromised or buggy *application*, not against someone with Docker access to the host; that person already owns the data. The backup tool connects to the container's network address so the password is genuinely checked.

## Accounts (hosted mode)

`EBR_AUTH_MODE` is `required` (invite-only accounts) or `off` (single user, loopback). The container listens beyond loopback, so without accounts it refuses to start unless `EBR_AUTH_OFF_ACKNOWLEDGED=private-network-only` states that the only way in is the loopback-published Nginx: that is what `compose.yaml` (the current single-user deployment) says, and `compose.roles.yaml` (the hosted configuration) switches accounts on. There is **one worker** (more is refused), because the model queue, the per-workspace runtimes and the rate limiters live in the process.

Administration is the command line only (`python -m ebr_api.admin`, run it as the `ebr_admin` role): `create-admin` (first account; `--adopt-legacy` hands it everything that existed before accounts), `invite` / `reset-link` (print a one-time link built from `EBR_PUBLIC_URL`, the token in the URL *fragment* so it never reaches a log), `list-users`, `deactivate` / `reactivate` / `unlock` / `revoke-sessions`, `purge-user --confirm <address>` (deletes the account and its whole workspace; written to the erasure log first), `reconcile`, `prune`, `status`, `audit`. With `compose.roles.yaml` it is an on-demand container that holds only the `ebr_admin` secret and the host's `backups/` folder: `docker compose -f compose.yaml -f compose.roles.yaml run --rm admin invite --email someone@example.org` (the `admin` profile never starts with `up`).

Hosting for real is the sequence in [PRODUCTION-ROLLOUT.md](PRODUCTION-ROLLOUT.md): `compose.hosted.yaml` (TLS on 80/443, the public name as the only accepted Host and Origin, `EBR_PUBLIC_URL` for links), the rendered Nginx (`python deploy/hosted.py render --domain …`) with its rate limits (6 per minute with a burst of 5 on sign-in, invitation, reset and password change; 20 per second with a burst of 40 on everything else under `/api/`, answered `429` with `Retry-After`), real-client-address handling (Nginx forwards the connecting address and *replaces* any `X-Forwarded-For` the client sent; the backend believes that header only from `EBR_TRUSTED_PROXIES`; a proxy in front is named with `--edge-cidr`), and the authenticated smoke test `deploy/smoke_accounts.py` (disposable projects only).

## Migrating a database that already holds data

Migrations `0004` and `0005` move the existing documents, chunks and queries into a reserved **legacy workspace** (`w_` plus 32 zeros) and make workspaces mandatory. They carry the line `-- gate: backup-verified`: **the migration runner itself refuses to apply them to a database that holds data unless a current gate exists**, so the safe sequence cannot be skipped:

```bash
docker compose stop backend frontend                # nothing may be connected
python deploy/db.py preflight --production          # counts what the database holds, backs it up, test-restores the backup, writes a 15-minute single-use gate
python deploy/db.py stack-up --roles                # (or: python deploy/db.py migrate) runs the migrations; they consume the gate
python deploy/db.py verify-migration                # read-only: nothing lost or added, every old row in the legacy workspace, constraints in place
```

The preflight stops at the first failed check and writes no gate: another client connected, a backup that does not restore to the same fingerprint, data that changed while it ran. The runner re-checks everything under an exclusive lock at the moment it migrates: an expired gate, a gate for different data (anything changed since), a used gate, another open connection, or a missing gate each refuse the migration and change nothing. The only exception is established by looking, not assumed: if the three data tables are empty at that moment there is nothing to lose. If `verify-migration` fails, it names the verified backup to restore. The legacy workspace belongs to nobody until the first administrator adopts it; until then its rows are invisible to every account.

`python deploy/db.py migrate` (which runs the migrations from the host against the development port) refuses the default project `ebr` without `--production`, for the same reason.

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main`, every pull request and by hand. It only tests and validates: it has read-only repository permission, no registry or cloud credentials and no deploy step, and the images it builds are discarded.

| Job | What it checks |
|---|---|
| `python` | the full Python suite on Python 3.11 with the exact pinned set the backend image installs |
| `frontend` | `npm ci`, the UI tests, the production build, `npm audit --audit-level=high` (Node 24) |
| `postgres` | both Compose files validate; PostgreSQL starts; migrations apply and a rerun is a no-op; the PostgreSQL integration tests and the backup/restore tests run against disposable databases (`python deploy/db.py test`) |
| `stack` | the production Compose file validates and contains no secret; both production images build; the stack starts and turns healthy; `python deploy/db.py smoke --write` passes |

The smoke checks (`deploy/smoke.py`) also run locally against a running `stack-up`: `python deploy/db.py smoke` is read-only; `--write` is for disposable stacks only: it runs on GitHub Actions (`GITHUB_ACTIONS=true`) or when you set `EBR_SMOKE_ALLOW_WRITE=1` (use a separate `COMPOSE_PROJECT_NAME` and `EBR_PUBLIC_PORT`), and it refuses unless the database is empty. It adds one test document, restarts the backend to prove persistence, and always removes the document again (by title, with retries), reporting a failure if one is left.

**Secrets:** none are stored in GitHub or the repository. Each run generates a fresh database password with `openssl rand`, registers it as masked before writing it to the git-ignored `secrets/ebr_db_password.txt` (mode 0644 inside a 0700 directory: Docker bind-mounts the file with the host's owner, so the containers, which run as other users, need read access, while the 0700 directory keeps other local users out), and never prints it; the smoke checks verify it appears in no log, image or container environment. Third-party actions are pinned to full commit SHAs (refresh them deliberately).

## Production versus development configuration

| | production | development |
|---|---|---|
| Command | `python deploy/db.py stack-up` | `python deploy/db.py up` |
| Compose files | `compose.yaml` only | `compose.yaml` + `compose.dev-db.yaml` |
| Published ports | `127.0.0.1:8080` (Nginx) | `127.0.0.1:5433` (PostgreSQL) only |
| PostgreSQL network | `private` (internal) | `private` + `edge`, because Docker cannot publish from an internal network |
| Runs in containers | PostgreSQL, migrations, backend, Nginx | PostgreSQL only; the API, tests and migrations run on the host |
| Settings file | `.env` for `EBR_DB_NAME`, `EBR_DB_USER`, `EBR_PUBLIC_PORT` | host-side `EBR_DB_*` variables (`python deploy/db.py env`) |

To refresh the base-image digests, pull the tags, read `docker image inspect <tag> --format "{{index .RepoDigests 0}}"` and update the `FROM` / `image:` lines (a test checks that every one is digest-pinned).

## Development mode and tests

Use an isolated Compose project for anything that creates roles or runs the migrations by hand (`COMPOSE_PROJECT_NAME=ebrdev`, which has its own volume); `python deploy/db.py test` then also runs the role and isolation suites (`EBR_TEST_ALLOW_ROLE_CHANGES` is set only for a non-default project). `python deploy/db.py up` starts only PostgreSQL with `compose.dev-db.yaml`, which publishes `127.0.0.1:5433` (Docker cannot publish from a container on an internal network, so in this mode PostgreSQL also joins the `edge` network). Then `python deploy/db.py migrate`, `status` and `test` work from the host; `test` runs the PostgreSQL integration, migration-gate, backup/restore, isolation and role suites. Switching between `up` and `stack-up` recreates the PostgreSQL container, never its volume.

## Troubleshooting

- `docker: not recognized`: open a new terminal, or run the helper (it falls back to `%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin`).
- Port 8080 busy: set `EBR_PUBLIC_PORT` in `.env`.
- The first `stack-up` pulls `postgres:16-alpine` and the Node and Python base images and installs dependencies, so it needs the network once.
- A backend that exits with `SchemaNotReady`: the migration job did not finish; `docker compose logs migrate`.
