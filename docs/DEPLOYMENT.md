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
Letting the container reach a native Ollama would require Ollama to listen beyond loopback and the provider to accept a private address; that is a security decision for a later step, not made here.

## Backup and recovery

`python deploy/db.py backup` writes a verified `pg_dump` to `backups/` (git-ignored); `restore` goes through a staging database and never overwrites without confirmation. See [BACKUP-RECOVERY.md](BACKUP-RECOVERY.md).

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

`python deploy/db.py up` starts only PostgreSQL with `compose.dev-db.yaml`, which publishes `127.0.0.1:5433` (Docker cannot publish from a container on an internal network, so in this mode PostgreSQL also joins the `edge` network). Then `python deploy/db.py migrate`, `status` and `test` work from the host; `test` runs the 18 PostgreSQL integration tests. Switching between `up` and `stack-up` recreates the PostgreSQL container, never its volume.

## Troubleshooting

- `docker: not recognized`: open a new terminal, or run the helper (it falls back to `%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin`).
- Port 8080 busy: set `EBR_PUBLIC_PORT` in `.env`.
- The first `stack-up` pulls `postgres:16-alpine` and the Node and Python base images and installs dependencies, so it needs the network once.
- A backend that exits with `SchemaNotReady`: the migration job did not finish; `docker compose logs migrate`.
