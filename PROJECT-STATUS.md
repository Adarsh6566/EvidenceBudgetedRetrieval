# Project status and hand-over guide

*Written 2026-11-30 (companions: [GUIDED-TOUR.md](GUIDED-TOUR.md) for newcomers, [interview.md](interview.md) for defending it) for anyone joining or resuming this project. Read this first; it tells you what exists, what is proven, what is not, what to do next, and which file holds what. If something here disagrees with the code or a test, the code and tests win: fix this file.*

---

## 1. In one page

**What the project is.** Two things that share one repository:

1. **A research programme** on *evidence-budgeted retrieval*: a retrieval system that decides, under a cost/latency budget, whether to **retrieve more**, **answer**, or **abstain** because the evidence is inadequate. Central question and six hypotheses: [STAGE0-FOUNDATION.md](STAGE0-FOUNDATION.md) §4–§6.
2. **A hosted, invite-only web application** built on that research core (document upload, questions answered with *verified* citations or an honest abstention, per-user private workspaces, query history, administration, backups). It is being prepared for a 5–10 user pilot on Oracle Cloud.

**Where it stands (summary).**

| Area | State |
|---|---|
| Research design (Stages 0–1) | Complete and frozen. |
| Benchmark generator, five retrieval policies, experiment runner (`code/ebr`) | Implemented, deterministic, tested. Historical results are protected by manifests. |
| LLM layer + local Ollama provider | Implemented; one 20-instance pilot run (`qwen3:8b`). Result: **no significant difference** from the deterministic baseline. |
| **Central hypothesis (H1/H2)** | **Not proven.** Evidence so far is suggestive on the quality side (abstention) and does *not* show a cost advantage. See §6 and [docs/FINAL-SUMMARY.md](docs/FINAL-SUMMARY.md). |
| Application: accounts, isolation, roles, admin CLI, model queue, backups with erasure replay | Implemented and tested (Phases 1–2). |
| Application: React UI for the whole authenticated journey | Implemented and tested (Phase 3). |
| Hosted deployment package (Compose overlays, Nginx + TLS, model gate, host firewall, OCI scripts, runbooks) | Written and exercised on **disposable Docker stacks on Docker Desktop**. **Not yet run on a real Oracle host.** |
| Production on Oracle Cloud | **Not started.** Nothing has been created in any cloud account. The approval-gated plan is [docs/OCI-PROVISIONING.md](docs/OCI-PROVISIONING.md). |

**The most important sentence for a newcomer:** the application side is engineered and tested to the point where the remaining risk is on the real host (Oracle kernel, Let's Encrypt, ARM64, model speed), and the research side has a solid instrument but has **not** yet produced the result the project set out to test.

---

## 2. Architecture in one picture

```
 browser (React, Vite)
        │ https (Nginx, TLS, HSTS, rate limits, security headers)
        ▼
 ┌─ frontend (Nginx, unprivileged) ── network "web" (internal) ──┐
 │                                                               ▼
 │                                              backend (FastAPI, one worker)  ── network "private" (internal) ──► PostgreSQL 16
 │                                               │  accounts, sessions, per-workspace runtimes,                      roles: owner / migrator /
 │                                               │  model queue, citations, history                                  runtime / admin / backup
 │                                               │ network "model" (internal)
 │                                               ▼
 │                                         model gate (Nginx: only POST /api/chat, GET /api/tags) ── network "egress" ──► Ollama on the host
 └─ network "edge" (published ports 80/443; no masquerading)                                                              (bound to the Docker bridge only)
 host firewall (deploy/model_firewall.sh): the only thing that stops the edge/egress networks reaching the internet, the host and each other
```

The **research core** (`code/ebr`) never imports the API or the provider; the API and the model see only public data (question text, chunk text, a public attribute vocabulary). Gold answers and defect metadata exist only on the evaluator side, and tests enforce that.

---

## 3. History: what was done, in order

| # | Piece of work | Result | Main files |
|---|---|---|---|
| 0 | **Stage 0** — problem, hypotheses H1–H6, metrics, systems, benchmark design | frozen | `STAGE0-FOUNDATION.md` |
| 1 | **Stage 1** — audit of Stage 0, decisions D1–D8, literature review, 100-question pilot spec, implementation plan M1–M10 | frozen | `docs/STAGE1-*.md`, `docs/M1-*.md` |
| 2 | **K1–K10** — deterministic benchmark generator, retrieval index, five policies, experiment runner | done; `robustness_v3` results (5 world seeds, 2 chunk settings, 2 wordings) | `code/ebr/*` |
| 3 | **Day 2** — LLM reader/analyser with strict JSON + mechanical grounding; local `qwen3:8b` pilot | done; no significant difference vs deterministic | `code/ebr/llm`, `code/ebr_live`, `docs/DAY2-RESULTS.md` |
| 4 | **Day 6** — local single-user application (FastAPI + React + SQLite), then PostgreSQL + Docker + backup/restore + CI | done | `code/ebr_api`, `frontend`, `compose.yaml`, `docs/DEMO.md`, `docs/DEPLOYMENT.md` |
| 5 | **Phase 1** — per-user workspaces, PostgreSQL roles, gated migrations, backup/restore with erasure log, preflight | done, tested on disposable PostgreSQL | `code/ebr_api/{ids,roles,migrate,erasure_log}.py`, migrations 0003–0005, `deploy/{preflight,roles_cli,backup}.py` |
| 6 | **Phase 2** — accounts (invite-only), sessions, CSRF, lockout, per-workspace runtimes, bounded model queue, admin CLI, 30-day history retention | done | `code/ebr_api/{auth,runtime,admin,service,app}.py` |
| 7 | **Phase 3** — full React journey (login, invitation/reset by URL fragment, upload, ask, citations, history, queue/overload handling); allow-listed model transport; Nginx rate limits; hosted TLS; model gate; network split; host firewall; accounts-mode smoke test | done on disposable stacks | `frontend/src`, `code/ebr_api/model_transport.py`, `deploy/*`, `compose.*.yaml`, `docs/PRODUCTION-ROLLOUT.md`, `docs/FINAL-REPORT-PHASE3.md` |
| 8 | **OCI package** — runbook, host scripts, off-box backup with paired erasure-log snapshots, restore drill, model benchmark, queue benchmark, 15 approval-gated stages | written; **not executed** | `docs/OCI-PROVISIONING.md`, `docs/OCI-RUNBOOK.md`, `deploy/oci/*`, `deploy/offbox_*.sh` |

Defects found by *rehearsing* rather than reasoning, each now fixed and covered by a test (worth reading as examples of why rehearsals matter): the migration gate table owned by the superuser (migration failed as `ebr_migrator`); a restart order that let the frontend take the backend's pinned address; one failed IPv6 attempt marking the model gate's upstream "down" for 10 s; a health check whose `Host` header the hosted config rejected (421); firewall rules that also blocked traffic inside one Docker network; a leftover stub model sharing a port on Windows; `--remove` reporting success when `iptables` was missing; remote-model firewall rule allowing the whole egress subnet instead of the gate only.

---

## 4. Verified results (and how to reproduce them)

All figures are from 2026-11-17/18 unless stated, on the final configuration.

| What | Result | How to reproduce |
|---|---|---|
| Python tests, disposable PostgreSQL (`ebrci` project) | **1944 passed, 1 skipped** (POSIX permission bits do not exist on Windows) | `python deploy/db.py up` then `python deploy/db.py test`, or the helper that sets `EBR_TEST_POSTGRES_URL`; see §7 |
| Python tests, clean Linux container, no PostgreSQL | **1787 passed, 159 skipped** (all skips are PostgreSQL-only or Docker-dependent) | `docker run python:3.11-slim-bookworm …` with `requirements-api.lock` + `requirements-dev.txt`, `PYTHONPATH=code:tests/unit python -m pytest tests` |
| Frontend | 34 tests pass; production build succeeds | `cd frontend && npm test && npm run build` |
| **Frontend `npm audit --audit-level=high`** | **FAILS since ~2026-11-18**: new advisory GHSA-fc5q-39xc-vjpf in `picomatch` ≤ 4.0.7 (ReDoS), reached through `vite`/`vitest`. No fixed version exists. Build-time tooling only: the final image holds just the static bundle. | `cd frontend && npm audit`. **Open decision** (§6): accept a documented exception or wait for a fix. CI will fail on this step until then. |
| Authenticated end-to-end smoke test (accounts mode, HTTPS, hosted TLS config, split networks, host firewall applied) | **46/46** with a stand-in model; **38/38** with no model | `deploy/smoke_accounts.py run …` (see its docstring); disposable projects only |
| Network reachability matrix (every allowed and forbidden path, from inside the containers) | **35 pass, 0 fail** | `COMPOSE_PROJECT_NAME=<project> sh deploy/check_isolation.sh` |
| Restore + account-erasure replay drill | passes (erased accounts are absent from the restored copy) | `deploy/oci/restore_drill.sh` |
| Migration rehearsal from a real pre-accounts backup (restore → roles → preflight → migrate → verify → adopt → login) | passes | sequence in `docs/OCI-PROVISIONING.md` stage 11 |
| Research files byte-identical to the approved baseline (`85752fe`) | yes: `code/ebr`, `code/ebr_live`, `configs`, `demo`, ignored `data/` | `git diff --stat 85752fe -- code/ebr code/ebr_live configs demo` prints nothing |

---

## 5. What is NOT proven (read before you claim anything)

1. **The research hypothesis.** No quality–cost frontier exists yet; the LLM pilot has 20 instances (7 answerable), one model, one wording, and no significant paired difference. Cost is a call-count proxy. Hypotheses H3–H6 and defect types other than *missing* are untested. Details: [docs/DAY2-RESULTS.md](docs/DAY2-RESULTS.md) §5–§6.
2. **Anything on a real Oracle host.** Not verified: Let's Encrypt issuance for a DuckDNS name; the host firewall on Oracle's kernel (`nf_tables`); native ARM64 build and tests; Oracle's S3-compatible endpoint with `rclone`; Oracle console labels and quota behaviour; the Always Free / Pay As You Go limits as they are *today* (Oracle changes them). Docker Desktop results prove nothing about the Oracle host.
3. **Model speed and quality on 2 OCPU / 12 GB.** No real model has been run for the deployment. The benchmark tools exist (`deploy/oci/model_bench.py`, `deploy/oci/bench_queue.py`); **no capacity number should be promised before they are run**, and "30 users" is explicitly not claimed (one question runs at a time; 10 may wait; 90 s wait; 240 s per question).
4. **The expired-invitation check on a live system** (needs superuser SQL; covered by unit tests and the disposable run only).
5. **Pay As You Go specifics:** card authorization amount, whether trial credits remain after upgrade, public IPv4 price, whether an upgrade can be undone.

---

## 6. What to do next

### Track A — finish the deployment (approval-gated; nothing starts without the owner's yes)

Follow [docs/OCI-PROVISIONING.md](docs/OCI-PROVISIONING.md) stage by stage (it lists 22 approvals in section F). In order: account + Pay As You Go → limits/capacity inspection → quotas + budget → compartment/VCN/NSG → A1 instance (2 OCPU, 12 GB, 50 GB) → host hardening → ARM64 build and tests → Ollama on the host + model benchmark → firewall self-test and rules on Oracle's kernel → Object Storage bucket/IAM/lifecycle → secrets, restore, preflight, migration, verification, first off-box sync, restore drill → start the stack and run the isolation matrix → DuckDNS + Let's Encrypt → cron jobs → external smoke test, queue benchmark, invitations.

Stop conditions are written into every stage. **Never** test a quota by exceeding it (it would create a billable resource if the quota did not work). A budget alert does **not** stop spending.

### Track B — the research result

The next experiment is already specified: **held-out wording evaluation** ([docs/DAY2-RESULTS.md](docs/DAY2-RESULTS.md) §7): freeze `qwen3:8b`, thinking off, context 4096, prompts `analyse.v1`/`read.v1`, the vocabulary, reader and verifier; use `tests/fixtures/heldout_question_templates.json` wording; all 36 development instances first, the held-out split once; paired comparisons with Wilson intervals and exact sign tests; repeat once for run-to-run variation; add a second local model as a robustness check. After that, the open items in `docs/STAGE1-DECISIONS.md` §9 (priced cost, outdated/conflicting/irrelevant defects, confidence-only abstention baseline for H5, multi-source questions for H6).

### Smaller open items

- Decide what to do about the `picomatch` advisory (§4).
- Merge `compose.roles.yaml` into `compose.yaml` **only after** a successful production rollout (owner's decision; deliberately kept separate until then).
- A pull request from `phase1/workspace-isolation` into `main` has not been opened; `main` on GitHub is at the older commit `3ae1a4a`.
- `docs/OCI-DEPLOYMENT.md` is a pointer to the runbooks; `docs/OCI-RUNBOOK.md` is the longer rationale and is superseded where it differs from `docs/OCI-PROVISIONING.md`.

---

## 7. How to work on it

### Set up
```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt -r requirements-api.txt     # Linux/macOS: .venv/bin/python
cd frontend && npm install && cd ..
```

### Run the tests
```bash
PYTHONPATH=code .venv/Scripts/python -m pytest tests -q            # most of the suite; PostgreSQL tests skip
cd frontend && npm test && npm run build
```
PostgreSQL integration tests need a **disposable** cluster, never the production project: use an isolated Compose project name (for example `COMPOSE_PROJECT_NAME=ebrci`) and `python deploy/db.py up` / `python deploy/db.py test` (see its header). The helper refuses commands that change cluster-wide roles on the default project `ebr` unless you pass `--production`.

### Run the application
- Local single user, no containers: `python demo/final_demo.py --serve` + `cd frontend && npm run dev` (needs Ollama with a model).
- Containers: `python deploy/db.py secret && python deploy/db.py stack-up` (UI on http://127.0.0.1:8080, accounts off, loopback only).
- Accounts mode (what the pilot will run): `compose.yaml` + `compose.roles.yaml` (+ `compose.hosted.yaml`, `compose.model.yaml`), see [docs/PRODUCTION-ROLLOUT.md](docs/PRODUCTION-ROLLOUT.md). **Rehearse in an isolated project** (`-p ebrsmoke`), with renamed image tags, never on the project named `ebr`.

### Where the safe-to-delete disposable material is (and what is not)
`ebrsmoke`, `ebrmig`, `ebrci` are disposable Docker projects (volumes `ebrsmoke_ebr_pgdata`, `ebrmig_ebr_pgdata`, `ebrci_ebr_pgdata`) with working copies under the user's temp directory. They are test fixtures. **`ebr_ebr_pgdata` (project `ebr`) is the real local database: never delete, reset or `compose down -v` it, and never rotate or edit `secrets/ebr_db_password.txt`.**

---

## 8. Working agreements (the invariants — breaking one needs the owner's decision)

1. **The research core is frozen.** `code/ebr`, the prompts (pinned by SHA-256), the approved specifications, `configs/` and every historical experiment output stay byte-identical; new work goes beside them. Experiment folders are protected by `manifest.json`.
2. **Leakage rule.** Gold answers, evidence sidecars and defect metadata never reach a policy or a model; tests enforce it.
3. **`code/ebr` is standard-library only.** Only `ebr_api` and `ebr_live` may import third-party packages, and `ebr_api/model_transport.py` is the *only* API module allowed to open a network connection (a test enforces it).
4. **Security tests are not weakened to make something pass.** Isolation, CSRF, session, lockout, permission and network tests are the product.
5. **Migrations are append-only and gated.** Never edit an applied migration; 0004/0005 refuse to run without a valid preflight gate. A restore never resurrects an erased account (erasure log, hash-chained).
6. **Secrets never enter the repository, logs, environment variables of long-lived processes, or chat.** They are files under `secrets/` (git-ignored) mounted as Docker secrets; `deploy/` scripts never print them.
7. **No unmeasured promises.** Capacity, latency and "it works on the host" claims need a measurement on that host.
8. **Production rehearsals use disposable projects.** Never touch the project `ebr` for experiments.
9. **Git.** Commits are authored by **Adarsh Chakravarthy `<186059875+Adarsh6566@users.noreply.github.com>`** (set it with `git config user.name/user.email` *inside this repository*; the global identity on some machines is a different account). No co-author trailers and no tool attributions in commit messages. Do not push to or force-push `main`; work on branches and open pull requests.
10. **Do not claim production-readiness** until the right-hand column of the table in [docs/OCI-RUNBOOK.md](docs/OCI-RUNBOOK.md) §12 (real-host proofs) is complete.

---

## 9. Map: which file holds what

### The new material in this branch (since the local demo)

| File | What it contains |
|---|---|
| **[PROJECT-STATUS.md](PROJECT-STATUS.md)** | this hand-over guide |
| **[GUIDED-TOUR.md](GUIDED-TOUR.md)** | plain-language tour for a complete newcomer: vocabulary, completion scoreboard, folder map, a question traced step by step, learning path, safe hands-on commands |
| **[interview.md](interview.md)** | a study guide that explains every part of the project (research and engineering) in interview form: pitches, design decisions and the alternatives rejected, numbers, war stories, hard questions with answers |
| [docs/OCI-PROVISIONING.md](docs/OCI-PROVISIONING.md) | **the executable plan**: 15 approval-gated stages for Oracle Cloud, exact commands, cost model, stop conditions, rollback, the 22 approvals |
| [docs/OCI-RUNBOOK.md](docs/OCI-RUNBOOK.md) | the longer rationale behind it (Always Free vs Pay As You Go decision table, proven-where matrix); partly superseded |
| [docs/PRODUCTION-ROLLOUT.md](docs/PRODUCTION-ROLLOUT.md) | application-side rollout: overlays, final network topology, firewall, verification, migration and rollback |
| [docs/FINAL-REPORT-PHASE3.md](docs/FINAL-REPORT-PHASE3.md) | the Phase 3 verification record: topology, reachability results, TLS, secrets scan, defects found |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), [docs/BACKUP-RECOVERY.md](docs/BACKUP-RECOVERY.md), [docs/API.md](docs/API.md) | updated for accounts, roles, backups with erasure replay, model transport |
| `docs/OCI-DEPLOYMENT.md` | pointer to the two OCI documents above |

### Code and configuration

| Path | Contents |
|---|---|
| `code/ebr/` | research core: world, corpus, gold, questions, defects, split, retrieval index (BM25 + trigram, RRF), five policies, experiment runner, LLM layer (prompts, grounding, cache, ledger) |
| `code/ebr_live/ollama.py` | the research Ollama provider (loopback only) |
| `code/ebr_api/` | FastAPI backend: `app.py` (routes, guards), `auth.py` (accounts, sessions), `runtime.py` (per-workspace runtimes, model queue), `service.py` (ingest/query/history), `store.py` + `postgres_store.py` + `sqlite_schema.py` (persistence), `ids.py` (workspace ids), `roles.py` (PostgreSQL grants), `migrate.py` + `migrations/postgres/` (schema), `erasure_log.py`, `admin.py` (CLI), `model_transport.py` (allow-listed model access) |
| `frontend/src/` | `App.jsx` (state machine), `auth.jsx`, `workspace.jsx`, `results.jsx`, `api.js`, `flow.js`, `hooks.js`, tests `*.test.jsx` |
| `compose.yaml` | base stack (accounts off, loopback only). Overlays: `compose.roles.yaml` (least-privilege roles, accounts on, admin container), `compose.hosted.yaml` (TLS, public name), `compose.model.yaml` (model gate), `compose.dev-db.yaml` (dev port) |
| `deploy/db.py` | the helper for secrets, stack, roles, backup/restore, preflight, tests |
| `deploy/nginx.conf`, `hosted.py`, `model-gate.conf` | Nginx (rate limits, headers), TLS rendering, the model gate |
| `deploy/model_firewall.sh`, `check_isolation.sh`, `isolation_check.py` | host firewall rules and the reachability matrix |
| `deploy/preflight.py`, `roles_cli.py`, `backup.py` | migration gate, role provisioning, backup/restore |
| `deploy/offbox_sync.sh`, `offbox_restore.sh` | off-box copy with **paired** erasure-log snapshots |
| `deploy/oci/` | `bootstrap_host.sh`, `verify_host.sh`, `firewall_selftest.sh`, `tls.sh`, `certbot_deploy_hook.sh`, `restore_drill.sh`, `model_bench.py`, `bench_queue.py` |
| `deploy/smoke_accounts.py`, `stub_ollama.py` | authenticated end-to-end smoke test and a stand-in model server |
| `tests/unit/` | the Python suite (about 75 files). Notable: `test_workspace_isolation.py`, `test_auth_*.py`, `test_runtime_queue.py`, `test_network_topology.py`, `test_overlays_config.py`, `test_oci_package.py` |
| `data/` (ignored) | generated corpora, experiment results with manifests, local databases |

### Research documents (frozen)
`STAGE0-FOUNDATION.md`, `docs/STAGE1-DECISIONS.md`, `docs/STAGE1-LITERATURE-REVIEW.md`, `docs/STAGE1-PILOT-SPECIFICATION.md`, `docs/STAGE1-IMPLEMENTATION-PLAN.md`, `docs/M1-*.md`, `docs/DAY2-RESULTS.md`, `docs/FINAL-SUMMARY.md`, `docs/DEMO.md`.

---

## 10. Glossary

- **EU (evidence unit):** the smallest piece of a document that states one fact; the unit of retrieval/evaluation labels.
- **Sufficiency / `decide()`:** the shared rule that answers when exactly one value for the asked (subject, attribute) is present, abstains when none or when statements disagree, and abstains as "unanalysable" when the question names no known subject/attribute.
- **Policy:** `bm25-k3`, `hybrid-k3`, `hybrid-k3-suff`, `hybrid-k7-suff`, `budgeted` (retrieves 1, then 3, then 7 chunks only while evidence is insufficient). The application exposes `hybrid-k3-suff` and `budgeted`.
- **Grounding:** mechanical checks that a model-extracted claim is a verbatim quote of the text, names its subject and value as whole tokens, and uses an attribute from the closed 17-attribute vocabulary.
- **Workspace:** one user's private corpus, index, answer cache, ledger and history; the only authorization scope (`WorkspaceContext`).
- **Gate (migration):** a single-use, 15-minute record, written by `preflight` only after a verified backup and a verified test restore, that the migration runner demands before it moves existing data.
- **Erasure log:** hash-chained, outside the database, records account purges so that a restore can replay them.
- **Model gate:** an Nginx that forwards exactly `POST /api/chat` and `GET /api/tags` to the model server.
- **Disposable project:** an isolated Compose project (own volume, own image tags, own ports) used for rehearsals.
