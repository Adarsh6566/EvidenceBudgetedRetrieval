"""The FastAPI application. ``create_app`` takes an optional provider and settings so tests can inject a fake and a temporary database.

Endpoints: GET /health, POST /documents, GET /documents, DELETE /documents/{doc_id}, POST /query, GET /queries/{query_id}.
Session history is deferred (every query is stored and retrievable by id; grouping queries into sessions is not implemented).
"""

from __future__ import annotations

import os
from typing import Literal, Mapping, Optional

import logging

from fastapi import FastAPI, HTTPException, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ebr.llm.types import LLMError
from ebr_api import guard, ingest
from ebr_api.service import DEFAULT_POLICY, Service, ServiceError
from ebr_api.store import DEFAULT_DB, open_store
from ebr_live import ollama

__all__ = ["create_app", "build_provider", "DEFAULT_DB", "API_VERSION", "PROTECTIONS"]

API_VERSION = "0.2.0"  # 0.1.0 was the pre-hardening API; clients and the demo script refuse older servers
PROTECTIONS = ("host_allow_list", "origin_allow_list", "body_size_limit", "input_validation")



class DocumentRequest(BaseModel):
    title: str = Field(min_length=1, max_length=ingest.MAX_TITLE_CHARS)
    text: str = Field(min_length=1, max_length=ingest.MAX_TEXT_CHARS)
    source: Literal["docs", "issues"] = "docs"
    visible_date: Optional[str] = Field(default=None, max_length=40)


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    policy: Literal["hybrid-k3-suff", "budgeted"] = DEFAULT_POLICY


def build_provider(env: Mapping[str, str] = os.environ):
    """The local Ollama provider when ``EBR_OLLAMA_ENABLE=1`` (model from ``EBR_OLLAMA_MODEL``), else None. Thinking off, context 4096."""
    if env.get(ollama.ENABLE_VARIABLE) != "1":
        return None
    return ollama.OllamaProvider.from_environment(env, num_ctx=4096, think="off", timeout_seconds=300)


def _csv(value: Optional[str], default: tuple) -> tuple:
    items = tuple(part.strip() for part in (value or "").split(",") if part.strip())
    return items or default


def create_app(provider=None, *, db_path: Optional[str] = None, env: Mapping[str, str] = os.environ, use_environment: bool = True,
               allowed_hosts: Optional[tuple] = None, allowed_origins: Optional[tuple] = None, max_body_bytes: int = guard.DEFAULT_MAX_BODY,
               store=None) -> FastAPI:
    """``allowed_hosts`` / ``allowed_origins`` default to loopback names and the UI's dev server; ``EBR_API_ALLOWED_HOSTS`` / ``EBR_API_ALLOWED_ORIGINS`` (comma separated) override them.
    ``store`` injects a ready store (tests); otherwise ``open_store`` chooses SQLite or PostgreSQL from the environment."""
    if provider is None and use_environment:
        provider = build_provider(env)
    service = Service(store if store is not None else open_store(db_path, env), provider)  # explicit db_path > EBR_DATABASE_URL / EBR_DB_HOST (PostgreSQL) > EBR_API_DB > default SQLite file
    app = FastAPI(title="EvidenceBudgetedRetrieval API", version=API_VERSION,
                  description="Fact lookup over ingested documents with citations and evidence-based abstention (local Ollama model).")
    app.state.service = service
    app.add_middleware(guard.Guard, hosts=allowed_hosts or _csv(env.get("EBR_API_ALLOWED_HOSTS"), guard.DEFAULT_HOSTS),
                       origins=allowed_origins or _csv(env.get("EBR_API_ALLOWED_ORIGINS"), guard.DEFAULT_ORIGINS), max_body_bytes=max_body_bytes)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        # The default handler echoes the rejected input back; that can contain characters JSON cannot carry (unpaired surrogates) and is never useful.
        return JSONResponse(status_code=422, content={"detail": [{"loc": [str(p) for p in e["loc"]], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]})

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        logging.getLogger("ebr_api").exception("unhandled error on %s %s", request.method, request.url.path)  # the traceback stays on the server
        return JSONResponse(status_code=500, content={"detail": {"code": "internal_error", "message": "The server hit an unexpected error."}})

    def guarded(call):
        try:
            return call()
        except ServiceError as exc:
            raise HTTPException(status_code=exc.status, detail={"code": exc.code, "message": str(exc)}) from exc
        except LLMError as exc:  # before ValueError: LLMError is a ValueError
            raise HTTPException(status_code=502, detail={"code": "model_layer_error", "message": f"{exc.code}: {exc.message}"}) from exc
        except (ingest.IngestError, ValueError) as exc:
            raise HTTPException(status_code=422, detail={"code": "invalid_request", "message": str(exc)}) from exc

    @app.get("/health")
    def health():
        return {**service.health(), "api_version": API_VERSION, "protections": list(PROTECTIONS)}

    @app.post("/documents", status_code=201)
    def add_document(request: DocumentRequest):
        return guarded(lambda: service.ingest(request.title, request.text, source=request.source, visible_date=request.visible_date))

    @app.get("/documents")
    def list_documents():
        return {"documents": service.documents(), "corpus_version": service.corpus_version}

    @app.delete("/documents/{doc_id}")
    def delete_document(doc_id: str):
        return guarded(lambda: service.delete_document(doc_id))

    @app.post("/query")
    def query(request: QueryRequest):
        return guarded(lambda: service.query(request.question, request.policy))

    @app.get("/queries/{query_id}")
    def get_query(query_id: int = Path(ge=1, le=2**63 - 1)):
        return guarded(lambda: service.get_query(query_id))

    return app
