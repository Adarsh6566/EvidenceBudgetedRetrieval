# Production rollout: the hosted, invite-only deployment

Status: **prepared, not executed.** Nothing in this document has been run against the production stack (`ebr`), its volume, its credentials or the Oracle host. Every command below was exercised only on a disposable Compose project (`ebrsmoke`, see "What was verified"). Run it yourself, in order, and stop at the first surprise.

## The pieces

| File | Purpose |
|---|---|
| `compose.yaml` | PostgreSQL, migrations, backend, Nginx. The single-user deployment (accounts off, loopback only). |
| `compose.roles.yaml` | **Required for hosting.** Least-privilege database roles, accounts mode on, the `admin` CLI container (profile `admin`). Kept separate until the rollout below; merging it into `compose.yaml` afterwards is a decision for you (see "Decisions"). |
| `compose.hosted.yaml` | Public TLS: ports 80/443, the rendered Nginx configuration, certificates, the public host/origin/URL. Needs `EBR_DOMAIN`. |
| `compose.model.yaml` | Model connectivity through the allow-listed gate (internal `model` network, `egress` network for the gate only). Needs `EBR_OLLAMA_MODEL`. |
| `deploy/hosted.py` | Renders `deploy/rendered/nginx.hosted.conf` from `deploy/nginx.conf` and checks that everything the overlay mounts exists. |
| `deploy/model_firewall.sh` | Host firewall rules for the model server and for container egress. Prints by default; applies only with `--apply` as root. |
| `deploy/offbox_sync.sh` | Copies backups and the erasure log off the machine. Prepared; needs your destination. |
| `deploy/smoke_accounts.py`, `deploy/stub_ollama.py` | The authenticated end-to-end smoke test (HTTP or HTTPS, concurrency included) and a stand-in model server. **Disposable projects only**: the smoke test creates and purges users. |
| `deploy/check_isolation.sh`, `deploy/isolation_check.py` | The reachability matrix: every allowed and every forbidden network path, probed from inside the containers. Read-only; safe on production. |

The full command is always `docker compose -f compose.yaml -f compose.roles.yaml -f compose.hosted.yaml -f compose.model.yaml …` (written `$F` below). Leave `compose.model.yaml` out to run without a model (questions then answer `503`).

```bash
export EBR_DOMAIN=ebr.example.org          # the public name; no scheme, no port
export EBR_OLLAMA_MODEL=qwen3:8b           # exactly the name `ollama list` shows on the model host
F="-f compose.yaml -f compose.roles.yaml -f compose.hosted.yaml -f compose.model.yaml"
```

## Network topology (final)

```
 internet --80/443--> frontend (Nginx) --[web, internal]--> backend --[private, internal]--> postgres <-- migrate, admin
                         |  edge (published ports; no masquerading)         |
                         |                                                  +--[model, internal]--> model-gate --[egress, no masquerading]--> model host (Ollama)
```

| Network | Members | Route out |
|---|---|---|
| `web` (172.30.252.0/29, internal) | frontend, backend | none |
| `private` (internal) | postgres, migrate, backend, admin | none |
| `model` (172.30.250.0/28, internal) | backend, model-gate | none |
| `edge` | frontend | masquerading off + host firewall |
| `egress` (172.30.251.0/29) | model-gate | masquerading off + host firewall |

The backend listens on its `web` address only (`EBR_API_HOST`), so the gate, which shares the `model` network with it, finds nothing listening. The frontend is not on `private`, so it cannot reach PostgreSQL. **Docker alone does not close the internet/host/LAN routes of `edge` and `egress`** (on Docker Desktop, disabling masquerading did not stop them); `deploy/model_firewall.sh` does, and is therefore **mandatory**, not optional hardening. Change `EBR_WEB_SUBNET` / `EBR_WEB_BACKEND_IP` (and the `model`/`egress` subnets in `compose.model.yaml`) only if they collide with an existing network.

## What you decide first (nothing below works without these)

1. **The public name** and a DNS `A` record pointing at the host. Hosting on a bare IP is not supported: the session cookie is `Secure`/`__Host-`, and the certificate needs a name.
2. **Where the model runs.** Default: Ollama on the Docker host. Set `OLLAMA_HOST=<docker0 gateway, normally 172.17.0.1>:11434` for it (or `0.0.0.0` *together with* the firewall rules below). Another private machine: `EBR_MODEL_HOST_IP=<its literal address>`. Ollama is never in a container and never on a public interface.
3. **Whether a proxy or load balancer sits in front of Nginx.** Normally none: leave `--edge-cidr` out and Nginx uses the connecting address. If one does, pass exactly its addresses: `python deploy/hosted.py render --domain "$EBR_DOMAIN" --edge-cidr 203.0.113.0/24`. Ranges shorter than /8 (IPv4) or /16 (IPv6) are refused.
4. **Off-box storage** for backups and `erasures.log` (next section).

## Off-box backup and erasure-log storage

The design, the bucket settings, the permissions and the lifecycle rule are in [OCI-RUNBOOK.md](OCI-RUNBOOK.md), section 8. In short: a destination on another machine and failure domain (an Object Storage bucket, plus a monthly copy outside the Oracle account kept no longer than 30 days); the host may only **add** objects (no overwrite, no delete); dumps and their `.sha256`/`.meta.json` are copied with `--immutable` after their checksums are verified; **`erasures.log` is uploaded as a new snapshot on every sync** (`erasures/erasures-<stamp>-<lines>.log`, newest wins on restore); every copy is read back before the script reports success; retention is one lifecycle rule (31 days), never a delete from the host. Secrets (`secrets/*.txt`) are **not** in the bucket: keep them in your password manager. The dumps are not encrypted by this tool (Object Storage encrypts at rest; add an `rclone crypt` remote if you want more, and then protect that key as carefully as the data).

Scripts: `deploy/offbox_sync.sh`, `deploy/offbox_restore.sh`, `deploy/oci/restore_drill.sh`.

## Rollout, in order

Everything runs on the host in the repository root, as the user that owns the checkout. **Stop here if any step does not print what it says.**

### 0. Before touching anything

```bash
git status --short                      # clean checkout of the reviewed commit
python deploy/db.py stack-ps            # the current stack is healthy
docker tag ebr-backend:local ebr-backend:pre-hosted && docker tag ebr-frontend:local ebr-frontend:pre-hosted    # keep the running images for rollback
python deploy/db.py backup              # a manual safety copy of the CURRENT database (superuser)
sh deploy/offbox_sync.sh                # ...and off the machine
```

### 1. Certificate

With a DuckDNS (or any) name pointing at the host: `sh deploy/oci/tls.sh placeholder` (a self-signed stand-in so Nginx can start), then, once the stack is up and port 80 is reachable, `sudo -E sh deploy/oci/tls.sh dry-run` (Let's Encrypt staging) and `EBR_ACME_EMAIL=... sudo -E sh deploy/oci/tls.sh issue`. Issuance and renewal use the **webroot** that Nginx serves (`tls/acme`), so no port has to be freed and renewals need no downtime; certbot's deploy hook (`deploy/oci/certbot_deploy_hook.sh`) installs the new pair and reloads Nginx **only if `nginx -t` passes** (tested here: a valid new pair is served after the hook; a corrupt one is refused and the old certificate keeps serving). Then `python3 deploy/hosted.py render --domain "$EBR_DOMAIN"` and `python3 deploy/hosted.py check --domain "$EBR_DOMAIN"`. Details: [OCI-RUNBOOK.md](OCI-RUNBOOK.md), section 7.

### 2. Roles and the verified migration backup (the application is down from here)

```bash
docker compose down                                         # NOT `down -v`: the volume stays. Needed because the networks changed; the stack is rebuilt in step 3
python deploy/db.py secret --roles                          # secrets/ebr_{migrator,runtime,admin,backup}_password.txt (never overwritten, never printed)
python deploy/db.py provision-roles --production
python deploy/db.py preflight --production                  # fingerprint, backup, TEST RESTORE, 15-minute single-use gate; stops at the first failure
```

### 3. Build, migrate, verify — still without the backend

```bash
docker compose $F build
docker compose $F up -d migrate                             # applies 0004/0005; consumes the gate; exits 0
python deploy/db.py verify-migration                        # nothing lost or added, every old row in the legacy workspace
```

If `verify-migration` fails: **do not start the backend**; go to "Rollback" with the backup it names.

### 4. Start, first administrator, first users

```bash
docker compose $F up -d --wait
docker compose $F run --rm admin create-admin --email you@example.org --display-name "You" --adopt-legacy    # prompts twice for a password; hands the pre-accounts data to you
docker compose $F run --rm admin invite --email colleague@example.org        # prints one link, once; send it over a private channel
```

`backups/` must be writable by uid 10001 for the admin container (`chown 10001:10001 backups`, or set `EBR_ADMIN_UID/GID`).

### 5. Firewall (host) — mandatory

Cloud security list / NSG: allow `22` from the administrators' addresses only, `80` and `443` from anywhere, nothing else inbound. On the host (Linux, root):

```bash
sh deploy/model_firewall.sh                                 # read the rules first
sudo sh deploy/model_firewall.sh --apply      # the edge subnet is pinned (172.30.253.0/28, EBR_EDGE_SUBNET) and is the script's default
```

Set `EBR_MODEL_HOST_IP` as well when the model runs on another machine. Persist the rules with your distribution's mechanism (`netfilter-persistent`); `Docker` recreates its own chains at start but leaves `DOCKER-USER` alone. The rules were verified on the Linux kernel inside Docker Desktop's VM (remote-model-host variant: gate to one address and port only; frontend and gate had no route to the internet, to each other or to the host; published ports and the answers to them kept working). They were **not** run on Oracle Linux/Ubuntu: apply them, then run `sh deploy/check_isolation.sh` (below). `--remove` takes them out.

### 6. Verify the live site (no data is created or removed)

```bash
curl -sI  http://$EBR_DOMAIN/ | head -3                      # 301 to https
curl -sI  https://$EBR_DOMAIN/ | grep -iE "strict-transport|content-security|x-frame"
curl -s   https://$EBR_DOMAIN/api/health                     # {"status":"ok"...,"store":"postgresql"}; also "protections"
curl -s -o /dev/null -w "%{http_code}\n" https://$EBR_DOMAIN/api/documents    # 401
curl -s -o /dev/null -w "%{http_code}\n" https://$EBR_DOMAIN/api/docs         # 404
curl -s -o /dev/null -w "%{http_code}\n" --resolve other.example:443:$(dig +short $EBR_DOMAIN | head -1) https://other.example/ -k   # 000: unknown names get no answer
echo | openssl s_client -connect $EBR_DOMAIN:443 -servername $EBR_DOMAIN 2>/dev/null | grep -E "Protocol|Verify return"
docker compose $F ps                                         # every service healthy
COMPOSE_PROJECT_NAME=ebr EBR_MODEL_HOST=<model host ip> EBR_MODEL_PORT=11434 sh deploy/check_isolation.sh     # every row must PASS; exit status 0
```

Then sign in as the administrator in a browser, upload a document, ask a question, read the citations, open and delete a history entry, sign out. **Do not run `deploy/smoke_accounts.py` here**: it invites, creates and purges accounts.

### 7. Schedule

```cron
0 3 * * *   cd /srv/ebr && python deploy/db.py backup && python deploy/db.py backups --prune && sh deploy/offbox_sync.sh
15 * * * *  cd /srv/ebr && sh deploy/offbox_sync.sh
30 3 * * *  cd /srv/ebr && docker compose -f compose.yaml -f compose.roles.yaml run --rm -T admin prune
```

Test the restore path once on the real host before relying on it: `python deploy/db.py restore backups/<file> --target ebr_check`, inspect, `DROP DATABASE ebr_check`.

## Rollback and recovery

| Situation | Action |
|---|---|
| Certificate or Nginx problem, data fine | `docker compose $F up -d frontend` after fixing `tls/` / re-rendering; or serve loopback only again by starting without `compose.hosted.yaml`. No data is involved. |
| `preflight` refuses | Nothing was changed except a backup file and a dropped scratch database. Fix what it names and run it again; start the old stack with `docker compose up -d` (compose.yaml alone). |
| Migration or `verify-migration` fails | `docker compose stop backend frontend`; `python deploy/db.py restore backups/<the backup verify-migration names> --target ebr --confirm-overwrite ebr` (honours the erasure log; the failed database is kept as `ebr_before_<stamp>`); then start the **old** stack: `docker tag ebr-backend:pre-hosted ebr-backend:local; docker tag ebr-frontend:pre-hosted ebr-frontend:local; docker compose up -d --no-build` with the previous checkout. |
| After a successful migration, the application misbehaves | Prefer a forward fix: the old code cannot run on the migrated schema (workspaces are mandatory), so *going back means restoring the pre-migration backup and losing everything written since*. If you must: same as the row above, and say so to the users. |
| Roles | They are harmless to leave in place after a rollback; `compose.yaml` alone keeps using the bootstrap role. |
| Machine or volume lost | BACKUP-RECOVERY.md, "Recovery procedures": new host, `secrets/` from your secret store, `stack-up`, restore **with `erasures.log`** from the off-box copy. |
| Account erased by mistake | Erasure is final in the live database; the dump from before it still holds the data for up to 30 days, and a restore *replays* the purge. There is no un-purge: invite the person again. |

## What was verified, and where

On a disposable project (`ebrsmoke`: fresh secrets, renamed images, own volume, ports 18080/18443; the production stack and `ebr_ebr_pgdata` ran untouched throughout), with **all four overlays, the final network topology, the rendered TLS configuration and the firewall rules applied together**:

- `deploy/smoke_accounts.py run` over HTTPS: **46 of 46** (invitation to logout, two-user isolation, concurrency, CSRF, sessions, expired and reused invitations, 429, purge).
- `deploy/check_isolation.sh`: every allowed and forbidden path (see docs/FINAL-REPORT-PHASE3.md for the matrix).
- Trusted client address: a client behind a real second Nginx acting as the edge proxy is seen with its own address; a forged `X-Forwarded-For` is ignored both directly and through the proxy; rate limits are per real client.
- TLS: 1.2 and 1.3 only, HSTS, HTTP redirects, ACME path open, unknown names/IPs get no answer, certificate swap and bad-file refusal.
- Secrets: five secret files scanned for in `docker inspect`, process arguments, `/proc/*/environ` and logs of every container: none found.
- Gate: only `POST /api/chat` and `GET /api/tags`; 20 MB answer refused by the transport, 1.5 MB request refused (413), no spooling to disk.
- Backup as `ebr_backup`, purge after the backup, restore with erasure replay: the purged account is absent from the restored copy.
- Restart of every container, backend stopped and started, PostgreSQL restarted under a running backend.

**Not** verified here (needs the real host): Let's Encrypt issuance and renewal against the real CA, the firewall rules on Oracle's kernel and images, a real Ollama behind the gate (a stub was used), Oracle networking, off-box storage, arm64 at runtime (dependencies and base images were checked for arm64; nothing was run on arm64).

## Decisions waiting for you

1. Public name, and TLS by Let's Encrypt on the host as written above (the alternative, terminating TLS at a cloud load balancer, needs `--edge-cidr` and a different certificate story).
2. Off-box destination (object storage with versioning recommended).
3. Whether `compose.roles.yaml` becomes part of `compose.yaml` after a successful rollout (recommended: yes, so there is one production file and the single-user mode becomes the overlay), and when.
4. Where the model server lives (host vs another private machine), and the model name.
