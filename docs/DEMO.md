# Reproducing the demonstration

Everything runs on this machine: the API on `127.0.0.1`, the model through Ollama on localhost. No paid API, no cloud, nothing is downloaded when you run it.

## 1. One-time setup (Windows, Git Bash or PowerShell; Linux and macOS use `.venv/bin/python`)

Prerequisites: Python 3.11+, Node 20+ (tested on 24), [Ollama](https://ollama.com) with the model already pulled (`ollama pull qwen3:8b`; about 5 GB). The model needs about 6 GB of GPU memory; on this project's reference machine (8 GB GPU) it runs fully on the GPU.

```bash
python -m venv .venv
```
```bash
.venv/Scripts/python -m pip install -r requirements-dev.txt -r requirements-api.txt
```
```bash
cd frontend && npm install && cd ..
```

Check Ollama is serving and the model is installed (no inference):

```bash
PYTHONPATH=code EBR_OLLAMA_ENABLE=1 EBR_OLLAMA_MODEL=qwen3:8b .venv/Scripts/python -m ebr_live.ollama_cli check
```

It must print `"configured_model_installed": true`.

## 2. The scripted demonstration (about one minute)

```bash
.venv/Scripts/python demo/final_demo.py
```

The script starts the API itself on port 8731 with a **new, empty SQLite database** (`data/app/final_demo_<UTC time>/demo.sqlite3`), proves it is talking to the current hardened server (API version `0.2.0`, a foreign `Host` is refused with 421, a foreign `Origin` with 403, the database is empty, the model is installed), ingests six documents, asks seven questions, prints the evidence for each, writes a transcript, and stops the API. If port 8731 is taken it says so and exits (use `--port N`); it never talks to an old server.

Expected result (the local model is near-deterministic with temperature 0 and a fixed seed, but not guaranteed identical):

| Step | Policy | Question | Expected |
|---|---|---|---|
| 1 | hybrid-k3-suff | Deployment region of Payment Gateway | **Answer** `eu-west-1`, citation verified (Payments Platform Service Catalog), 1 retrieval round of 3 chunks |
| 2 | budgeted | Service tier of Payment Gateway | **Answer** `tier-1`, verified citation, **1 round of 1 chunk** (budgeted stops early) |
| 3 | hybrid-k3-suff | Release date of Billing Reports | **Answer** `2026-02-14`, citation from a different document |
| 4 | hybrid-k3-suff | Request timeout of Payment Gateway | **Abstain, `no_evidence`** (evidence-based): the entity exists, the fact does not; another service's timeout is a distractor |
| 5 | budgeted | the same question | **Abstain, `no_evidence`** after **three rounds** (1, 3, 7 chunks) until the retrieval budget is spent |
| 6 | hybrid-k3-suff | Weather in Berlin today | **Abstain, `unrecognised_question`** |
| 7 | hybrid-k3-suff | Team lead of Platform Reliability | **Known limitation**: the analyser reads "team lead" as the wrong attribute, so the system abstains (safely) although the answer exists |

Each step prints the policy, the result, the exact quote and whether it was verified in the source, the retrieval rounds, the chunks read, model calls (to the model and cached), tokens, model time and any failures. The exit code is 0 unless a step FAILS (wrong value, unverified citation, a model failure, or a wrong abstention category). `transcript.md` and `transcript.json` are saved next to the database.

### How the documents and steps were chosen (disclosure)

The six documents are short and written in the sentence style the extractor supports: one fact per paragraph, the entity named in the sentence (see Limitations in `FINAL-SUMMARY.md`). The script went through four runs (the second was an accidental repeat of the first because an edit did not apply), and all four are kept in `data/app/final_demo_*`:

1. First run: 1 of 6 steps passed. Cause: while reading the documents the local model twice wrote an attribute label that is not one of the 17 allowed ids ("service tier" for `tier`, "authorization_scope" for `auth_scope`) out of 16 statements. The verifier correctly rejected both, and the rule that any model-layer failure makes a run a `model_failure` (never an evidence-based abstention) correctly demoted every run that had read those chunks. The content of all 16 extractions was right.
2. Those two statements were replaced in the demo documents by two others (a page size and a release date). The verifier, the prompts and the classification were not changed.
3. A question about a team lead was then found to expose an analyser mistake (attribute misread). It was moved to step 7 as a labelled known limitation and replaced in step 3 by a question that works.

So the demonstration is a curated, honest showcase, not an evaluation: it shows what the system does well and one way it fails, and the two label errors show how sensitive the closed vocabulary is to the model's compliance. The measured evaluation is the pilot in `DAY2-RESULTS.md`.

## 3. The web UI

Two terminals, from the repository root.

Terminal 1, the API on a fresh database (the same checks as above run first; it stays up until Ctrl+C):

```bash
.venv/Scripts/python demo/final_demo.py --serve
```

Terminal 2, the UI:

```bash
cd frontend && npm run dev
```

Open http://127.0.0.1:5173/. Walk-through:

1. The header shows `Ready · qwen3:8b · 0 docs`, and the Ask button says "Add a document first".
2. Add a document: title `Orion Gateway`, text `The deployment region of Orion Gateway is eu-central.` (blank line) `The service tier of Orion Gateway is tier-2.` It appears under "Ingested".
3. Ask `What is the deployment region of Orion Gateway?` with `hybrid-k3-suff`: the answer `eu-central`, a citation with a green "quote verified in source" badge, the source chunk with the quote highlighted, retrieval rounds, model calls, tokens and latency. The first question after startup can take several seconds while Ollama loads the model.
4. Ask `What is the service tier of Quartz Ledger?` (an entity that is not in the documents): an evidence-based abstention.
5. Ask with `budgeted` and compare the retrieval rounds.
6. Click Remove on the document: the page marks the earlier answer **Out of date** (dashed, dimmed, answer struck through) and its citation as "source document removed". The stored record is unchanged.

If the page shows a red banner "old, unhardened version", an old server is on port 8731. Stop it (`Get-Process python` in PowerShell, or Task Manager) and run step 3 again.

## 4. Running the API by hand

```bash
EBR_OLLAMA_ENABLE=1 EBR_OLLAMA_MODEL=qwen3:8b EBR_API_DB=data/app/my_demo.sqlite3 PYTHONPATH=code .venv/Scripts/python -m ebr_api
```

Then use the endpoints in `docs/API.md`. If the UI runs on another port, set `EBR_API_ALLOWED_ORIGINS` and `EBR_UI_PORT` / `EBR_API_URL` (see `frontend/README.md`).

## 5. Verifying the project

```bash
PYTHONPATH="code;tests/unit" .venv/Scripts/python -m pytest tests -q
```
(On Linux or macOS use `:` instead of `;`.) Then `cd frontend && npm test && npm run build`. The historical experiment artifacts are protected by manifests: `data/experiments/robustness_v3/manifest.json` and `data/experiments/llm_local_qwen3_8b_dev20_v1/manifest.json` list the SHA-256 of every file; they must match.
