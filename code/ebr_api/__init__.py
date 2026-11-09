"""HTTP API over the EvidenceBudgetedRetrieval research core (FastAPI), kept entirely outside ``code/ebr``.

The research core (``ebr``) never imports this package. The API reads only public data: documents a user ingested, their public chunks,
a question and the model's answers. There is no gold, no evidence sidecar and no evaluator structure anywhere in this package
(tests/unit/test_api_isolation.py enforces it). Dependencies (FastAPI, Uvicorn) are listed in ``requirements-api.txt``, separately.

Scope of the MVP (see docs/API.md): fact lookup. A question is answered only when a retrieved statement gives the value of one of the 17
public attributes (``ebr.llm.vocabulary``) for the entity the question names; otherwise the API abstains and says why.
"""
