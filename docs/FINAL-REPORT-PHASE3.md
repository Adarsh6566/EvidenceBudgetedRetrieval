# Phase 3 hardening: verification record

Everything here was run against disposable Docker Compose projects (`ebrsmoke`, `ebrmig`, `ebrci`) and the repository's test suites. The production stack (`ebr`), its volume `ebr_ebr_pgdata` (still at migration 2), its credentials (`secrets/ebr_db_password.txt`, dated 2026-11-10) and its containers (created 2026-11-10, no restarts) were not touched. The research tree (`code/ebr`, `code/ebr_live`, `configs`, `demo`, and the ignored `data/`) is byte-identical to baseline `85752fe` (no diff, no file modified after 2026-11-10).

## Final Docker network topology

| Network | Internal | Members | Notes |
|---|---|---|---|
| `web` 172.30.252.0/29 | yes | frontend (.3), backend (.2) | both addresses pinned; the backend listens on .2 only |
| `private` | yes | postgres, migrate, backend, admin | the database's only network |
| `model` 172.30.250.0/28 | yes | backend, model-gate (.10) | nothing listens on the backend's address here |
| `edge` | no, masquerading off | frontend | published ports 80/443 |
| `egress` 172.30.251.0/29 | no, masquerading off | model-gate (.2) | the one route to the model host |

Host firewall (`deploy/model_firewall.sh`) is **mandatory**: Docker's own settings did not remove the internet/host/LAN routes of `edge` and `egress` on the test machine.

## Reachability results (final configuration, firewall applied; `deploy/check_isolation.sh`, 35 PASS / 0 FAIL)

| From | To | Result |
|---|---|---|
| frontend | backend :8731 (by address and name) | open (the proxy path) |
| frontend | postgres :5432 (by name and address), model-gate, gate egress address, 8.8.8.8, 1.1.1.1, host model port | **closed** |
| backend | postgres :5432, frontend :8080, gate :11434 | open |
| backend | gate egress address, internet, host model port | **closed** |
| model-gate | model host :port | open (only while the stub runs) |
| model-gate | backend (web address, model address, name), postgres, frontend (web and edge addresses), internet, other host ports | **closed** |
| admin | postgres | open; gate, frontend, internet **closed** |
| backend via gate | `GET /gate-health`, `GET /api/tags`, `POST /api/chat` | 200 |
| backend via gate | `POST /api/pull`, `DELETE /api/delete`, `POST /api/create`, `POST /api/copy`, `GET /api/version`, `GET /api/chat`, `POST /api/tags`, `POST /api/generate` | **403** |

Gate limits: a 20 MB answer is refused by the transport (`RESPONSE_TOO_LARGE`), a 1.5 MB request body by the gate (413), a 1.1 MB request by the transport before it is sent; large answers are not spooled to disk.

## Other verification

- **Authenticated smoke over HTTPS (hosted TLS config, split networks, firewall applied): 46 of 46**, including two-user concurrency (one user twice at once: one answered, one `429 query_in_progress`; two users at once each answered from their own documents).
- **Real client address**: connecting through a second Nginx acting as the edge proxy (trusted by `--edge-cidr <its address>/32`), the audit log records each client's own address; a forged `X-Forwarded-For` is ignored both directly (untrusted source) and through the proxy; Nginx's per-client limit cut off the flooding client (401 x6, then 429) while a second client was unaffected.
- **TLS**: TLSv1.2 and TLSv1.3 accepted (1.0/1.1 could not be probed from the test client, which no longer implements them; the server's `ssl_protocols` lists only 1.2 and 1.3), HSTS present, HTTP redirects to HTTPS, ACME path served over HTTP, unknown host names and bare IPs get no answer, session tickets off. Certificate swap with `nginx -t && nginx -s reload` served the new serial; a corrupt file made `nginx -t` fail and the old certificate kept serving.
- **Secrets**: all five secret values searched in `docker inspect` (env, command, entrypoint), host-visible process arguments, `/proc/*/environ` and the logs of every container: no occurrence; the session cookie value does not appear in any log.
- **Admin container**: only the `ebr_admin` secret, uid 10001, read-only root, `/backups` bind-mounted from the host; `erasures.log` (18 entries, hash-chained) persisted across fresh containers; `status` read it back.
- **Backup/restore/erasure replay**: backup as `ebr_backup`; an account created before the backup and purged after it is absent from the restored copy ("erasure log replayed").
- **Restarts**: `compose restart`; stop everything and start in the worst order (frontend first, backend last), twice; PostgreSQL restarted under a running backend; sessions, documents and history survived.
- **Migration rehearsal on a fresh cluster** (restore of the real pre-accounts backup, roles, preflight, migrate, verify, adopt as first administrator, login): passed after fixing the defect below.

## Defects found and fixed in this round

1. Gate table ownership: `preflight` created `schema_migration_gates` owned by the superuser, so the migration run as `ebr_migrator` failed with "permission denied". Fixed; regression test fails without the fix.
2. Restart order: after a restart the frontend could take the backend's pinned address and the backend would not start. Both addresses on `web` are now pinned; test added.
3. Model gate: one failed IPv6 attempt could mark the upstream down for ten seconds (502 for everyone). Fixed with `max_fails=0`.
4. Container health check used a Host header the hosted configuration rejects (421); it now presents the first allowed host.
5. Firewall: rules also stopped traffic inside one Docker network, and could cut off the host's own users from the model port; both corrected and re-verified.
6. Smoke tooling: a leftover stub on Windows could share a port with a new one (address reuse); the stub now refuses to.
