# Evidence-Budgeted Enterprise Retrieval

A research project on retrieval systems that decide, under a cost and latency budget, when to retrieve more evidence, when they have enough to answer, and when to abstain.

**Current state:** the design (Stages 0–1) is complete; a deterministic benchmark generator, five retrieval policies and an experiment runner are implemented (`code/ebr`); an LLM reader/analyser layer runs against a **local** model through Ollama (`code/ebr_live`); and an application (FastAPI backend + React UI) demonstrates the system end to end. The branch `phase1/workspace-isolation` extends that application into a **hosted, invite-only, multi-user service** (per-user workspaces, accounts, least-privilege PostgreSQL roles, gated migrations, erasure-aware backups, locked-down container networks, a model gate and an approval-gated Oracle Cloud rollout plan). The hosted deployment has been rehearsed only on disposable Docker stacks and has **not** been run on a real cloud host. The central research hypothesis is **not yet proven**; see [docs/FINAL-SUMMARY.md](docs/FINAL-SUMMARY.md).

## New here? Read in this order

| Order | File | What it gives you |
|---|---|---|
| 0 | **[GUIDED-TOUR.md](GUIDED-TOUR.md)** | **Complete newcomer? Start here.** Plain-language explanation of the whole project, a completion scoreboard, vocabulary, a folder map, a question traced step by step, an 11-step learning path and safe hands-on commands |
| 1 | **[PROJECT-STATUS.md](PROJECT-STATUS.md)** | **Where the project stands and how to continue it**: what exists, what is verified, what is *not* proven, next steps (deployment and research), how to run and test, working agreements, a map of every important file |
| 2 | **[interview.md](interview.md)** | A study guide that explains the whole project — research design, retrieval and LLM layer, security, database, deployment, testing, war stories, hard questions with answers, numbers — in the form of interview preparation. Also the fastest way for a newcomer to learn *why* things are the way they are |
| 3 | [docs/FINAL-SUMMARY.md](docs/FINAL-SUMMARY.md) | Research architecture, findings, limitations, known risks |
| 4 | [docs/OCI-PROVISIONING.md](docs/OCI-PROVISIONING.md) | The executable Oracle Cloud plan: 15 approval-gated stages, 22 approvals, cost model, stop conditions, rollback |

### Where the new material lives (added on this branch)

| File | Contents |
|---|---|
| [GUIDED-TOUR.md](GUIDED-TOUR.md), [PROJECT-STATUS.md](PROJECT-STATUS.md), [interview.md](interview.md) | newcomer tour, hand-over guide and study guide (they complement each other: *what and where* / *where we stand and what next* / *how to defend it*) |
| [docs/OCI-PROVISIONING.md](docs/OCI-PROVISIONING.md) | the final provisioning instructions |
| [docs/OCI-RUNBOOK.md](docs/OCI-RUNBOOK.md) | the longer rationale (Always Free vs Pay As You Go, what is proven where); partly superseded by the file above |
| [docs/PRODUCTION-ROLLOUT.md](docs/PRODUCTION-ROLLOUT.md) | application-side rollout: overlays, network topology, firewall, migration, rollback |
| [docs/FINAL-REPORT-PHASE3.md](docs/FINAL-REPORT-PHASE3.md) | verification record of the hardening phase (reachability matrix, TLS, secrets scan, defects found) |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), [docs/BACKUP-RECOVERY.md](docs/BACKUP-RECOVERY.md), [docs/API.md](docs/API.md) | updated for accounts, roles, backups with erasure replay, the model transport |
| `compose.roles.yaml`, `compose.hosted.yaml`, `compose.model.yaml` | Compose overlays: least-privilege roles + accounts + admin container; TLS and the public name; the model gate |
| `deploy/oci/` | host hardening, host verification, firewall self-test, TLS helper, restore drill, model and queue benchmarks |
| `deploy/model_firewall.sh`, `deploy/check_isolation.sh`, `deploy/offbox_sync.sh`, `deploy/offbox_restore.sh`, `deploy/smoke_accounts.py` | host firewall, reachability matrix, off-box backups with paired erasure logs, authenticated smoke test |
| `code/ebr_api/{auth,runtime,admin,ids,roles,erasure_log,model_transport}.py`, `migrations/postgres/0003–0005` | accounts, per-workspace runtimes and queue, admin CLI, grants, erasure log, allow-listed model access, schema |
| `frontend/src/{auth,workspace,results}.jsx`, `flow.js`, `hooks.js`, `journey.test.jsx` | the authenticated user journey |

## Try it (local, no cloud, no paid API)

Needs Python 3.11+, Node 20+, and [Ollama](https://ollama.com) with `qwen3:8b` already pulled. Full instructions and expected output: **[docs/DEMO.md](docs/DEMO.md)**.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt -r requirements-api.txt
cd frontend && npm install && cd ..
.venv/Scripts/python demo/final_demo.py          # scripted demo on a fresh database (about a minute)
```

Everything in containers (PostgreSQL + migrations + backend + Nginx UI on http://127.0.0.1:8080): `python deploy/db.py secret` then `python deploy/db.py stack-up`; see **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**.

Web UI: `.venv/Scripts/python demo/final_demo.py --serve` in one terminal, `cd frontend && npm run dev` in another, then open http://127.0.0.1:5173/. (Linux and macOS: `.venv/bin/python`.)

## Start here

- **[docs/DEMO.md](docs/DEMO.md)** — reproduce the demonstration step by step.
- **[docs/FINAL-SUMMARY.md](docs/FINAL-SUMMARY.md)** — architecture, capabilities, research findings, limitations, known risks.
- **[docs/API.md](docs/API.md)** — endpoints, response format, security notes.
- **[docs/DAY2-RESULTS.md](docs/DAY2-RESULTS.md)** — the first local-LLM evaluation (pilot), with an erratum.

- **[STAGE0-FOUNDATION.md](STAGE0-FOUNDATION.md)** — research questions, hypotheses, definitions, metrics, baselines, benchmark design, and scope.

## Stage 1 — experimental design

| Document | Contents |
|---|---|
| [docs/STAGE1-DECISIONS.md](docs/STAGE1-DECISIONS.md) | Audit of Stage 0; decisions on the primary endpoint, unsupported-answer rate, leakage, novelty, budget fairness, evaluation reliability, answerability/conflicts, baselines; open items |
| [docs/STAGE1-LITERATURE-REVIEW.md](docs/STAGE1-LITERATURE-REVIEW.md) | Targeted audit of adaptive retrieval, iterative retrieval, citation evaluation, abstention, and benchmark papers, with verified vs unverified facts |
| [docs/STAGE1-PILOT-SPECIFICATION.md](docs/STAGE1-PILOT-SPECIFICATION.md) | 100-question pilot: world model, evidence units, renderers, defects, gold, audit, splits and leakage; executable metric definitions with worked examples; baseline run matrix, logging, failure criteria |
| [docs/STAGE1-IMPLEMENTATION-PLAN.md](docs/STAGE1-IMPLEMENTATION-PLAN.md) | Milestones M1–M10 with files, inputs/outputs, tests, dependencies, acceptance criteria |

## Problem statement

Enterprise AI systems increasingly use Retrieval-Augmented Generation (RAG) and AI agents to answer complex questions across heterogeneous data sources, including technical documentation, issue trackers, meeting transcripts, API specifications, and structured databases. However, retrieving relevant information does not guarantee that a system has found all the evidence required to answer a question correctly. Important evidence may be missing, outdated, contradictory, or distributed across multiple sources. Repeated retrieval and agentic reasoning can improve evidence coverage, but may also increase inference cost, latency, and the risk of generating unsupported claims.

The problem is to design and evaluate an evidence-budgeted retrieval system that dynamically decides when to retrieve additional information, when sufficient evidence has been collected to answer, and when to abstain because the available evidence is inadequate. The system should balance answer correctness and evidence completeness against retrieval overhead, inference cost, and response latency.

The project will compare conventional hybrid retrieval, iterative agentic retrieval, and an evidence-aware retrieval policy using a reproducible benchmark of complex, multi-source questions. Evaluation will measure retrieval completeness, answer correctness, citation support, abstention quality, latency, and cost, including under conditions involving missing, outdated, irrelevant, and conflicting evidence.

The objective is to determine whether an evidence-aware retrieval strategy can achieve a better quality–cost–latency trade-off than existing baseline approaches without increasing unsupported answers.

## At a glance

| | |
|---|---|
| **Systems compared** | Conventional hybrid retrieval · iterative agentic retrieval · evidence-aware retrieval policy |
| **Decisions the policy makes** | Retrieve more · answer · abstain |
| **Sources** | Technical docs, issue trackers, meeting transcripts, API specs, structured databases |
| **Evidence conditions** | Complete · missing · outdated · irrelevant · conflicting |
| **Metrics** | Retrieval completeness, answer correctness, citation support, abstention quality, latency, cost |
| **Success criterion** | Better quality–cost–latency trade-off than baselines, with no increase in unsupported answers |

## Layout

| Path | Contents |
|---|---|
| [docs/](docs/) | Stage design documents |
| [code/ebr/](code/ebr/) | Benchmark generator, retrieval policies, experiment runner, LLM layer (research core; standard library only) |
| [code/ebr_live/](code/ebr_live/) | Local Ollama provider (the only code that talks to a model) |
| [code/ebr_api/](code/ebr_api/) | FastAPI backend: accounts and sessions, per-workspace runtimes, model queue, ingestion, queries, citations, history, admin CLI, PostgreSQL/SQLite stores, migrations |
| [frontend/](frontend/) | React UI (login, invitation and reset, upload, ask, citations, history) |
| [deploy/](deploy/) | database/stack helper (`db.py`), backup/restore/preflight, Nginx and TLS rendering, model gate, host firewall, smoke tests, off-box sync, `oci/` host scripts |
| `compose.yaml` + overlays | the container stack; overlays `compose.roles.yaml`, `compose.hosted.yaml`, `compose.model.yaml`, `compose.dev-db.yaml` |
| [demo/](demo/) | Runnable demos and experiment drivers (`final_demo.py` is the application demo) |
| [tests/](tests/) | Python test suite (`pytest`); frontend tests are in `frontend/src` |
| `data/` | Generated data, experiment results (with manifests) and local databases; ignored by Git |
| [configs/](configs/) | Experiment configurations |

Back up and restore the PostgreSQL database (`python deploy/db.py backup` / `restore`): **[docs/BACKUP-RECOVERY.md](docs/BACKUP-RECOVERY.md)**.
