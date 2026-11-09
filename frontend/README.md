# Frontend (Day 4 MVP)

A minimal React (Vite) UI for the EvidenceBudgetedRetrieval API: add documents, list them, ask a question with `hybrid-k3-suff` or `budgeted`, and see the answer or the abstention reason, verified citations, retrieval rounds, token use and latency.

It calls the existing backend at `http://127.0.0.1:8731` through a same-origin `/api` proxy configured in `vite.config.js`, so the backend needs no CORS setup. Set `EBR_API_URL` to proxy elsewhere.

## Run (two terminals, from the repository root)

Backend (needs Ollama running with `qwen3:8b`):

```bash
.venv/Scripts/python demo/final_demo.py --serve        # fresh database, verified current server (see ../docs/DEMO.md)
```

Frontend (first time only: `cd frontend && npm install`):

```bash
cd frontend && npm run dev
```

Open http://127.0.0.1:5173/. Production build: `npm run build` (output in `frontend/dist`, git-ignored).

## Notes

No authentication, single user, local only. Without `EBR_OLLAMA_ENABLE=1` the UI still loads and ingests documents but explains that questions are disabled. Session history is not implemented.
