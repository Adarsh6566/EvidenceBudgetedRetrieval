"""The FastAPI application. ``create_app`` takes an optional provider and settings so tests can inject a fake and a temporary database.

Two authentication modes (``EBR_AUTH_MODE``):

* ``required``: every route needs a valid session cookie except the public ones (``PUBLIC_PATHS``: login, invitation and reset acceptance, and a minimal ``/health``).
  The check is one dependency on the WHOLE application, so a route added later is protected unless it is deliberately listed as public (a test enumerates the routes).
  Unsafe methods must carry an allow-listed ``Origin`` header (the guard), cookies are HttpOnly + SameSite=Lax (+ Secure, prefixed ``__Host-``), and the interactive API docs are off.
* ``off``: single-user local mode. Every request is the fixed local principal. ``__main__`` refuses it unless the server listens on loopback.

Endpoints: GET /health, GET /status, POST /auth/login|logout|accept-invite|accept-reset|password, GET /auth/me, POST /documents, GET /documents, DELETE /documents/{doc_id}
(?purge_history=true also deletes the stored answers that used it), POST /query, GET /queries, GET /queries/{id}, DELETE /queries/{id}, DELETE /queries.
The workspace an operation acts on comes ONLY from the principal; request bodies are closed (unknown fields, a ``workspace_id`` included, are rejected).
"""

from __future__ import annotations

import os
import contextlib
import logging
from typing import Literal, Mapping, Optional

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from ebr.llm.types import LLMError
from ebr_api import auth as AU
from ebr_api import guard, ingest
from ebr_api import runtime as RT
from ebr_api.service import (DEFAULT_POLICY, PROVIDER_TIMEOUT_SECONDS, PROXY_READ_TIMEOUT_SECONDS, QUERY_DEADLINE_SECONDS, QUEUE_DEPTH, QUEUE_WAIT_SECONDS, Service, ServiceError)
from ebr_api.model_transport import AllowListedTransport, ModelAddressError
from ebr_api.store import DEFAULT_DB, open_store
from ebr_live import ollama

__all__ = ["create_app", "build_provider", "service_settings", "DEFAULT_DB", "API_VERSION", "PROTECTIONS", "PUBLIC_PATHS", "StartupConfigError"]

API_VERSION = "0.3.0"  # 0.2.0 was the single-user API; 0.3.0 adds accounts, workspaces and history. Clients and the demo script refuse older servers
PROTECTIONS = ("host_allow_list", "origin_allow_list", "body_size_limit", "input_validation", "authentication", "workspace_isolation", "bounded_model_queue")
PUBLIC_PATHS = frozenset({"/health", "/auth/login", "/auth/accept-invite", "/auth/accept-reset"})
COOKIE = "ebr_session"
THREAD_POOL = 64        # worker threads for the synchronous routes (the server's default is 40)
MAX_QUEUE_DEPTH = 30    # every waiting question holds one of them; this keeps the queue far below the pool, so health checks and ingestion always find a free thread


class StartupConfigError(ValueError):
    """The configuration is inconsistent; the server must not start."""


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DocumentRequest(Closed):
    title: str = Field(min_length=1, max_length=ingest.MAX_TITLE_CHARS)
    text: str = Field(min_length=1, max_length=ingest.MAX_TEXT_CHARS)
    source: Literal["docs", "issues"] = "docs"
    visible_date: Optional[str] = Field(default=None, max_length=40)


class QueryRequest(Closed):
    question: str = Field(min_length=1, max_length=1000)
    policy: Literal["hybrid-k3-suff", "budgeted"] = DEFAULT_POLICY


class LoginRequest(Closed):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=1000)


class AcceptInviteRequest(Closed):
    token: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=1000)
    display_name: str = Field(default="", max_length=100)


class AcceptResetRequest(Closed):
    token: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=1000)


class PasswordRequest(Closed):
    current_password: str = Field(min_length=1, max_length=1000)
    new_password: str = Field(min_length=1, max_length=1000)


def _csv(value: Optional[str], default: tuple) -> tuple:
    items = tuple(part.strip() for part in (value or "").split(",") if part.strip())
    return items or default


def _number(env: Mapping[str, str], name: str, default: float, low: float, high: float) -> float:
    raw = (env.get(name) or "").strip()
    try:
        value = float(raw) if raw else float(default)
    except ValueError:
        raise StartupConfigError(f"{name} must be a number") from None
    if not low <= value <= high:
        raise StartupConfigError(f"{name} must be between {low} and {high}")
    return value


def service_settings(env: Mapping[str, str] = os.environ) -> dict:
    """The model-queue settings, validated together: the worst case of one request (queue wait + query deadline + one last model call) must fit inside the proxy's read timeout."""
    settings = {"depth": int(_number(env, "EBR_QUEUE_DEPTH", QUEUE_DEPTH, 0, MAX_QUEUE_DEPTH)), "wait": _number(env, "EBR_QUEUE_WAIT_SECONDS", QUEUE_WAIT_SECONDS, 1, 120),
                "deadline": _number(env, "EBR_QUERY_DEADLINE_SECONDS", QUERY_DEADLINE_SECONDS, 10, 300),
                "provider_timeout": _number(env, "EBR_PROVIDER_TIMEOUT_SECONDS", PROVIDER_TIMEOUT_SECONDS, 5, 300)}
    proxy = _number(env, "EBR_PROXY_READ_TIMEOUT_SECONDS", PROXY_READ_TIMEOUT_SECONDS, 30, 3600)
    if settings["provider_timeout"] > settings["deadline"]:
        raise StartupConfigError("one model call may not be allowed longer than the whole question")
    worst = settings["wait"] + settings["deadline"] + settings["provider_timeout"]
    if worst + 10 > proxy:
        raise StartupConfigError(f"the worst case of one question ({worst:.0f} s: queue wait + deadline + one last model call) must stay 10 s under the proxy's read timeout ({proxy:.0f} s)")
    return settings


def build_provider(env: Mapping[str, str] = os.environ):
    """The local Ollama provider when ``EBR_OLLAMA_ENABLE=1`` (model from ``EBR_OLLAMA_MODEL``), else None. Thinking off, context 4096, 90 s per call."""
    if env.get(ollama.ENABLE_VARIABLE) != "1":
        return None
    extra = {}
    address = (env.get("EBR_MODEL_ADDRESS") or "").strip()
    if address:  # the hosted deployment: the model server is outside the container, reachable at exactly this private address and nothing else
        try:
            extra["transport"] = AllowListedTransport(address)
        except ModelAddressError as exc:
            raise StartupConfigError(str(exc)) from None
    return ollama.OllamaProvider.from_environment(env, num_ctx=4096, think="off", timeout_seconds=service_settings(env)["provider_timeout"], **extra)


def create_app(provider=None, *, db_path: Optional[str] = None, env: Mapping[str, str] = os.environ, use_environment: bool = True,
               allowed_hosts: Optional[tuple] = None, allowed_origins: Optional[tuple] = None, max_body_bytes: int = guard.DEFAULT_MAX_BODY,
               store=None, auth_mode: Optional[str] = None, auth_service: Optional[AU.AuthService] = None, cookie_secure: Optional[bool] = None,
               gate: Optional[RT.ModelGate] = None, query_deadline: Optional[float] = None) -> FastAPI:
    """``allowed_hosts`` / ``allowed_origins`` default to loopback names and the UI's dev server; ``EBR_API_ALLOWED_HOSTS`` / ``EBR_API_ALLOWED_ORIGINS`` (comma separated) override them.
    ``store`` injects a ready store (tests); otherwise ``open_store`` chooses SQLite or PostgreSQL from the environment. ``auth_mode`` (default: ``EBR_AUTH_MODE``, else ``off``)
    is ``required`` or ``off``; ``cookie_secure`` (default: ``EBR_COOKIE_SECURE`` != 0) makes the session cookie Secure and ``__Host-`` prefixed."""
    mode = auth_mode or (env.get("EBR_AUTH_MODE") or "off").strip()
    if mode not in ("required", "off"):
        raise StartupConfigError("EBR_AUTH_MODE must be 'required' or 'off'")
    required = mode == "required"
    secure = cookie_secure if cookie_secure is not None else (env.get("EBR_COOKIE_SECURE") or "1").strip() != "0"
    cookie_name = ("__Host-" + COOKIE) if secure else COOKIE
    settings = service_settings(env)
    if provider is None and use_environment:
        provider = build_provider(env)
    the_store = store if store is not None else open_store(db_path, env)  # explicit db_path > EBR_DATABASE_URL / EBR_DB_HOST (PostgreSQL) > EBR_API_DB (SQLite file) > default SQLite file
    service = Service(the_store, provider, gate=gate or RT.ModelGate(settings["depth"], settings["wait"]), query_deadline=query_deadline or settings["deadline"])
    authn = auth_service or AU.AuthService(the_store)
    trusted = _csv(env.get("EBR_TRUSTED_PROXIES"), AU.DEFAULT_TRUSTED)  # empty unless the deployment names its proxy network
    @contextlib.asynccontextmanager
    async def lifespan(_app):
        import anyio.to_thread
        anyio.to_thread.current_default_thread_limiter().total_tokens = THREAD_POOL
        yield

    app = FastAPI(title="EvidenceBudgetedRetrieval API", version=API_VERSION, lifespan=lifespan, docs_url=None if required else "/docs", redoc_url=None if required else "/redoc",
                  openapi_url=None if required else "/openapi.json",
                  description="Fact lookup over ingested documents with citations and evidence-based abstention (local Ollama model).")
    app.state.service, app.state.auth, app.state.auth_mode, app.state.cookie_name = service, authn, mode, cookie_name
    app.add_middleware(guard.Guard, hosts=allowed_hosts or _csv(env.get("EBR_API_ALLOWED_HOSTS"), guard.DEFAULT_HOSTS),
                       origins=allowed_origins or _csv(env.get("EBR_API_ALLOWED_ORIGINS"), guard.DEFAULT_ORIGINS), max_body_bytes=max_body_bytes, require_origin_on_unsafe=required)

    # ---------------------------------------------------------------- errors

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        # The default handler echoes the rejected input back; that can contain characters JSON cannot carry (unpaired surrogates) and is never useful.
        return JSONResponse(status_code=422, content={"detail": [{"loc": [str(p) for p in e["loc"]], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]})

    @app.exception_handler(AU.AuthError)
    async def refused(request: Request, exc: AU.AuthError):
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        return JSONResponse(status_code=exc.status, content={"detail": {"code": exc.code, "message": str(exc)}}, headers=headers)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        logging.getLogger("ebr_api").exception("unhandled error on %s %s", request.method, request.url.path)  # the traceback stays on the server
        return JSONResponse(status_code=500, content={"detail": {"code": "internal_error", "message": "The server hit an unexpected error."}})

    def guarded(call):
        try:
            return call()
        except ServiceError as exc:
            headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
            raise HTTPException(status_code=exc.status, detail={"code": exc.code, "message": str(exc)}, headers=headers) from exc
        except LLMError as exc:  # before ValueError: LLMError is a ValueError
            raise HTTPException(status_code=502, detail={"code": "model_layer_error", "message": f"{exc.code}: {exc.message}"}) from exc
        except (ingest.IngestError, ValueError) as exc:
            raise HTTPException(status_code=422, detail={"code": "invalid_request", "message": str(exc)}) from exc

    # ---------------------------------------------------------------- authentication: ONE dependency for the whole application

    def authenticate(request: Request) -> None:
        if not required:
            request.state.principal = AU.LOCAL_PRINCIPAL
            return
        route = request.scope.get("route")
        if getattr(route, "path", None) in PUBLIC_PATHS:
            request.state.principal = None
            return
        principal = authn.authenticate(request.cookies.get(cookie_name))
        if principal is None:
            raise HTTPException(status_code=401, detail={"code": "not_authenticated", "message": "Sign in first."})
        request.state.principal = principal

    app.router.dependencies.append(Depends(authenticate))

    def principal_of(request: Request) -> AU.Principal:
        principal = getattr(request.state, "principal", None)
        if principal is None:  # cannot happen for a protected route; a defensive refusal rather than a guess
            raise HTTPException(status_code=401, detail={"code": "not_authenticated", "message": "Sign in first."})
        return principal

    def ip_of(request: Request) -> str:
        return AU.client_ip(request.client.host if request.client else None, request.headers.get("x-forwarded-for"), trusted)

    def user_view(principal: AU.Principal) -> dict:
        return {"email": principal.email, "display_name": principal.display_name, "role": principal.role, "local": principal.local}

    def with_session(body: dict, token: str, status: int = 200) -> JSONResponse:
        response = JSONResponse(status_code=status, content=body)
        response.set_cookie(cookie_name, token, max_age=authn.absolute_seconds, httponly=True, secure=secure, samesite="lax", path="/")
        return response

    def need_accounts() -> None:
        if not required:
            raise HTTPException(status_code=404, detail={"code": "auth_disabled", "message": "This server runs in single-user local mode: there are no accounts."})

    # ---------------------------------------------------------------- health and status

    @app.get("/health")
    def health(request: Request):
        base = {"api_version": API_VERSION, "protections": list(PROTECTIONS)}
        if not required:  # local mode: the whole picture, as before
            return {**service.health(principal_of(request).context()), **base}
        report = service.health()
        return {"status": report["status"], "store": report["store"], **base}  # public: nothing about any workspace, model or queue (the store kind is what the container health check needs)

    @app.get("/status")
    def status(request: Request):
        principal = principal_of(request)
        return {**service.health(principal.context()), "user": user_view(principal), "auth_mode": mode, "api_version": API_VERSION}

    # ---------------------------------------------------------------- accounts

    @app.post("/auth/login")
    def login(body: LoginRequest, request: Request):
        need_accounts()
        token, principal = authn.login(body.email, body.password, ip_of(request))
        authn.purge_expired_sessions()
        return with_session({"user": user_view(principal)}, token)

    @app.post("/auth/accept-invite", status_code=201)
    def accept_invite(body: AcceptInviteRequest, request: Request):
        need_accounts()
        token, principal = authn.accept_invite(body.token, body.password, body.display_name, ip_of(request))
        return with_session({"user": user_view(principal)}, token, 201)

    @app.post("/auth/accept-reset")
    def accept_reset(body: AcceptResetRequest, request: Request):
        need_accounts()
        authn.accept_reset(body.token, body.password, ip_of(request))
        return {"reset": True}

    @app.post("/auth/logout")
    def logout(request: Request):
        need_accounts()
        authn.logout(principal_of(request))
        response = JSONResponse(content={"signed_out": True})
        response.delete_cookie(cookie_name, path="/", secure=secure, httponly=True, samesite="lax")
        return response

    @app.get("/auth/me")
    def me(request: Request):
        return {"user": user_view(principal_of(request)), "auth_mode": mode}

    @app.post("/auth/password")
    def change_password(body: PasswordRequest, request: Request):
        need_accounts()
        authn.change_password(principal_of(request), body.current_password, body.new_password, ip_of(request))
        return {"changed": True}

    # ---------------------------------------------------------------- documents

    @app.post("/documents", status_code=201)
    def add_document(body: DocumentRequest, request: Request):
        ctx = principal_of(request).context()
        return guarded(lambda: service.ingest(ctx, body.title, body.text, source=body.source, visible_date=body.visible_date))

    @app.get("/documents")
    def list_documents(request: Request):
        ctx = principal_of(request).context()
        return {"documents": service.documents(ctx), "corpus_version": service.corpus_version(ctx)}

    @app.delete("/documents/{doc_id}")
    def delete_document(request: Request, doc_id: str, purge_history: bool = Query(default=False)):
        ctx = principal_of(request).context()
        return guarded(lambda: service.delete_document(ctx, doc_id, purge_history=purge_history))

    # ---------------------------------------------------------------- questions and history

    @app.post("/query")
    def query(body: QueryRequest, request: Request):
        ctx = principal_of(request).context()
        return guarded(lambda: service.query(ctx, body.question, body.policy))

    @app.get("/queries")
    def list_queries(request: Request, limit: int = Query(default=50, ge=1, le=200), before: Optional[int] = Query(default=None, ge=1, le=2**63 - 1)):
        ctx = principal_of(request).context()
        return {"queries": guarded(lambda: service.queries(ctx, limit, before)), "retention_days": 30}

    @app.get("/queries/{query_id}")
    def get_query(request: Request, query_id: int = Path(ge=1, le=2**63 - 1)):
        ctx = principal_of(request).context()
        return guarded(lambda: service.get_query(ctx, query_id))

    @app.delete("/queries/{query_id}")
    def delete_query(request: Request, query_id: int = Path(ge=1, le=2**63 - 1)):
        ctx = principal_of(request).context()
        return guarded(lambda: service.delete_query(ctx, query_id))

    @app.delete("/queries")
    def clear_queries(request: Request):
        ctx = principal_of(request).context()
        return guarded(lambda: service.clear_queries(ctx))

    return app
