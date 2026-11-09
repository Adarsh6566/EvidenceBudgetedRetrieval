# EvidenceBudgetedRetrieval API (Day 3 MVP)

A thin FastAPI layer over the research core, in `code/ebr_api/`. The core (`code/ebr`) never imports it. It answers **fact-lookup** questions: a question is answered only when a retrieved statement gives the value of one of the 17 public attributes (`ebr/llm/vocabulary.py`) for the entity the question names, and each statement must name its entity. Everything else is an abstention with a reason. Free-form question answering is out of scope (there is deliberately no LLM answerer).

## Run

```bash
.venv/Scripts/python -m pip install -r requirements-api.txt
```

```bash
EBR_OLLAMA_ENABLE=1 EBR_OLLAMA_MODEL=qwen3:8b PYTHONPATH=code .venv/Scripts/python -m ebr_api
```

It listens on `127.0.0.1:8731` only (`EBR_API_PORT` changes the port, `EBR_API_DB` the SQLite file, default `data/app/ebr_api.sqlite3`, git-ignored). Without `EBR_OLLAMA_ENABLE=1` the server still starts: ingestion works and `/query` returns 503. Interactive docs: `http://127.0.0.1:8731/docs`.

## Endpoints

| Endpoint | Purpose |
|---|---|
| `GET /health` | provider enabled and reachable, model installed, corpus version, counts, `api_version` (currently `0.2.0`) and the list of active protections; the UI and `demo/final_demo.py` use the version to refuse old servers |
| `POST /documents` | `{title, text, source?: docs\|issues, visible_date?}`; chunks (200 tokens), stores, rebuilds the index; idempotent |
| `GET /documents`, `DELETE /documents/{doc_id}` | list (no full text) and remove, rebuilding the index |
| `POST /query` | `{question, policy?: hybrid-k3-suff (default) \| budgeted}` |
| `GET /queries/{id}` | the stored traceability record of a past query |

## Query response

`response_type` is `answer` or `abstain`. An answer has `values`, `answer_text` and `citations` (chunk, document title, header, the exact `quote`, `quote_verified`, the chunk text). An abstention has `abstention.category`:

| Category | Meaning |
|---|---|
| `no_evidence` | the model layer ran cleanly and no retrieved statement gives the asked attribute of the asked entity |
| `conflicting_evidence` | matching statements disagree (values listed) |
| `unrecognised_question` | the question names no recognisable entity or attribute |
| `model_failure` | a model call failed (unparsable or empty output, provider error, or extraction that failed verification). Absence of evidence is **not** established; `failures` lists the calls |

Also returned: `analysis`, `retrieval` calls, `evidence_considered`, `usage` (model and provider calls, cache hits, tokens, latency), `failures`, `warnings` (an answer produced despite discarded output), `corpus_version`, and the `model` configuration with prompt hashes. Every query is stored in SQLite with these, including the cited chunk text, so it stays traceable after documents change.

## Demonstration

The scripted, reproducible demonstration is `demo/final_demo.py` (see `docs/DEMO.md`). By hand:

```bash
curl -s -X POST http://127.0.0.1:8731/documents -H "Content-Type: application/json" -d '{"title": "Orion Gateway", "text": "# Orion Gateway\n\nThe deployment region of Orion Gateway is eu-central.\n\nThe service tier of Orion Gateway is tier-2."}'
```

```bash
curl -s -X POST http://127.0.0.1:8731/query -H "Content-Type: application/json" -d '{"question": "What is the deployment region of Orion Gateway?"}'
```

## Security and robustness (Day 5)

- **Loopback only:** the server binds `127.0.0.1`; requests whose `Host` is not a loopback name get 421 (blocks DNS rebinding).
- **Origin allow-list, no CORS:** a request carrying an `Origin` header outside the allow-list (default: the UI at `http://127.0.0.1:5173` and `http://localhost:5173`) gets 403; `EBR_API_ALLOWED_ORIGINS` (comma separated) replaces the list, which a UI on another port needs. Requests with no Origin (curl, scripts) are unaffected. No response is ever readable cross-origin.
- **Limits:** request bodies over 2 MB get 413 before parsing; documents are limited to 200,000 characters, titles to 200, questions to 1,000. Unpaired surrogates and control characters (other than tab, newline and carriage return in text) are rejected with 422; validation errors never echo the rejected input.
- **Errors:** unexpected failures return a generic JSON 500 and log the traceback on the server only. No secrets exist in the application (the local model needs no key); the database and the model answers are stored unencrypted in `data/app/` (git-ignored).
- **Stale answers in the UI:** an answer is stamped with the corpus version it was produced from; if the documents change, the UI marks it out of date and flags citations whose source document was removed.
- **SQLite:** every statement is parameterised; one short-lived connection per operation; foreign keys on. Query records keep their cited text, so they stay traceable after a document is deleted.

## Known limits

Single user, no authentication, loopback only. The index is rebuilt on every ingestion (fine for hundreds of chunks). Model answers are cached in memory only, so a restart repeats the model calls. A cold first query loads the model (tens of seconds). Session grouping of queries is not implemented. The local model is not deterministic, so repeated runs on a fresh process may differ.
