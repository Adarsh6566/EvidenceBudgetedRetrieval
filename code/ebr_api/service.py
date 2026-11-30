"""The application service: ingestion, answering with citations and abstention reasons, history and deletion, for MANY workspaces.

Every operation takes a ``WorkspaceContext`` (see ``ebr_api.auth``): the one thing that proves the caller may act in a workspace. A bare workspace id is refused, and the context
can only be made from an authenticated principal, so no request parameter can name a workspace. Each workspace has its own ``WorkspaceRuntime`` (index snapshot, cache, ledger,
reader, analyser, policies); the ``ModelGate`` admits model queries one at a time.

Abstention reasons keep two things apart that the research design insists on never confusing:
  * ``no_evidence`` / ``conflicting_evidence`` / ``unrecognised_question``: the model layer ran cleanly and the retrieved evidence (or the
    question) does not support an answer. These are evidence-based abstentions.
  * ``model_failure``: some model call failed (empty or unparsable output, a provider error, a deadline, or an extraction that failed verification).
    The run cannot show that the answer is absent, so the response says so and lists the failures.
Failure detection is the ledger's (``ebr.llm.ledger.failure_counts``); nothing is inferred from the answer text.
"""

from __future__ import annotations

import datetime
import threading
import time
from typing import Callable, Optional

from ebr.llm import ledger as led
from ebr.llm import prompts
from ebr.llm.types import ProviderError
from ebr_api import ingest
from ebr_api import runtime as RT
from ebr_api.auth import WorkspaceContext
from ebr_api.store import Store

__all__ = ["Service", "ServiceError", "ProviderDisabled", "EmptyCorpus", "NotFound", "POLICIES", "DEFAULT_POLICY", "classify_abstention", "PROVIDER_TIMEOUT_SECONDS",
           "QUERY_DEADLINE_SECONDS", "QUEUE_DEPTH", "QUEUE_WAIT_SECONDS", "PROXY_READ_TIMEOUT_SECONDS"]

POLICIES = ("hybrid-k3-suff", "budgeted")
DEFAULT_POLICY = "hybrid-k3-suff"
CONFLICT_PREFIX = "matching statements disagree"  # the wording of ebr.systems.policies.decide(); a test pins it
PROVIDER_TIMEOUT_SECONDS = 90   # one model call
QUERY_DEADLINE_SECONDS = 240    # one whole question: no new model call starts after this
QUEUE_DEPTH = 10                # questions waiting for the model
QUEUE_WAIT_SECONDS = 90         # how long one may wait
PROXY_READ_TIMEOUT_SECONDS = 430  # Nginx's proxy_read_timeout (deploy/nginx.conf). The worst case of one request is the wait, plus the deadline, plus ONE more call that
                                  # started just before the deadline: 90 + 240 + 90 = 420 s, which leaves 10 s of margin


class ServiceError(Exception):
    status = 500
    code = "error"
    retry_after: Optional[int] = None


class ProviderDisabled(ServiceError):
    status, code = 503, "provider_disabled"


class EmptyCorpus(ServiceError):
    status, code = 409, "empty_corpus"


class NotFound(ServiceError):
    status, code = 404, "not_found"


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def classify_abstention(analysis, decisions: tuple, entries: tuple) -> dict:
    """The category and reason of an abstention. Model failures take precedence: with any failed call the absence of evidence is unproven."""
    failures = led.failure_counts(entries)
    if not led.run_is_clean(entries):
        listed = ", ".join(f"{count} {name}" for name, count in failures.items() if count) or "unclassified calls"
        return {"category": "model_failure", "evidence_based": False,
                "reason": f"The model layer did not complete cleanly ({listed}), so this run cannot show that the answer is absent from the documents."}
    last = decisions[-1]["reason"] if decisions else ""
    if analysis.subject is None or analysis.attribute is None:
        missing = "entity" if analysis.subject is None else "attribute"
        return {"category": "unrecognised_question", "evidence_based": True,
                "reason": f"The question does not name a recognisable {missing}, so evidence for an answer cannot be looked up. ({last})"}
    if last.startswith(CONFLICT_PREFIX):
        return {"category": "conflicting_evidence", "evidence_based": True, "reason": last[0].upper() + last[1:] + "."}
    return {"category": "no_evidence", "evidence_based": True,
            "reason": "The retrieved documents do not state the asked attribute of the asked entity. " + (last[0].upper() + last[1:] + "." if last else "")}


def _need(ctx) -> WorkspaceContext:
    if not isinstance(ctx, WorkspaceContext):
        raise TypeError("a WorkspaceContext (from an authenticated principal) is required; a workspace id is not proof of authorisation")
    return ctx


class Service:
    def __init__(self, store: Store, provider=None, *, clock: Callable[[], int] = time.perf_counter_ns, now: Callable[[], str] = _now,
                 max_chunk_tokens: int = ingest.DEFAULT_CHUNK_TOKENS, gate: Optional[RT.ModelGate] = None, query_deadline: float = QUERY_DEADLINE_SECONDS,
                 runtime_idle_seconds: float = 3600.0, runtime_validate_seconds: float = 10.0) -> None:
        self.store, self.provider, self._clock, self._now, self._max_tokens = store, provider, clock, now, max_chunk_tokens
        self.gate = gate or RT.ModelGate(QUEUE_DEPTH, QUEUE_WAIT_SECONDS)
        self.query_deadline = query_deadline
        self._guarded = RT.DeadlineProvider(provider) if provider is not None else None
        self.registry = RT.RuntimeRegistry(self._build, idle_seconds=runtime_idle_seconds, validator=store.existing_workspaces, validate_seconds=runtime_validate_seconds)
        self._probe, self._probe_at, self._probe_clock, self._probe_lock = None, None, time.monotonic, threading.Lock()

    def _build(self, workspace_id: str) -> RT.WorkspaceRuntime:
        return RT.WorkspaceRuntime(workspace_id, self.store, self._guarded, now=self._now, max_chunk_tokens=self._max_tokens)

    def runtime(self, ctx: WorkspaceContext) -> RT.WorkspaceRuntime:
        return self.registry.get(_need(ctx).workspace_id)

    # ------------------------------------------------------------------ corpus

    def ingest(self, ctx: WorkspaceContext, title: str, text: str, *, source: str = "docs", visible_date: Optional[str] = None) -> dict:
        runtime = self.runtime(ctx)
        document, chunks = ingest.prepare_document(title, text, source=source, visible_date=visible_date, created_at=self._now(), max_tokens=self._max_tokens)  # CPU work outside any lock
        created = self._busy_as_error(lambda: runtime.ingest(document, chunks))
        return {"doc_id": document["doc_id"], "title": document["title"], "source": source, "chunks": len(chunks), "created": created, "corpus_version": runtime.corpus_version}

    def delete_document(self, ctx: WorkspaceContext, doc_id: str, *, purge_history: bool = False) -> dict:
        runtime = self.runtime(ctx)
        if not self._busy_as_error(lambda: runtime.delete_document(doc_id, purge_history)):
            if purge_history:  # the document may already be gone while answers that used it remain: removing those is still what was asked
                self.store.delete_queries_citing(doc_id, workspace_id=ctx.workspace_id)
            raise NotFound(f"no document {doc_id}")
        return {"deleted": doc_id, "purged_history": purge_history, "corpus_version": runtime.corpus_version}

    @staticmethod
    def _busy_as_error(call):
        try:
            return call()
        except RT.WorkspaceBusy as exc:
            error = ServiceError(str(exc))
            error.status, error.code, error.retry_after = exc.status, exc.code, exc.retry_after
            raise error from None

    def documents(self, ctx: WorkspaceContext) -> list:
        return self.store.documents(workspace_id=_need(ctx).workspace_id)

    def corpus_version(self, ctx: WorkspaceContext) -> str:
        return self.runtime(ctx).corpus_version

    # ------------------------------------------------------------------ queries

    def model_summary(self) -> dict:
        if self.provider is None:
            return {}
        config = self.provider.config
        return {"provider": config.provider, "model_id": config.model_id, "params": {k: v for k, v in config.params},
                "prompts": {prompts.ANALYSE_V1.name: prompts.ANALYSE_V1.sha256, prompts.READ_V1.name: prompts.READ_V1.sha256}}

    def query(self, ctx: WorkspaceContext, question: str, policy: str = DEFAULT_POLICY) -> dict:
        _need(ctx)
        if policy not in POLICIES:
            raise ValueError(f"policy must be one of {list(POLICIES)}")
        if not isinstance(question, str) or not question.strip():
            raise ValueError("question must be a non-empty string")
        try:
            ingest.check_text(question, "question", single_line=True)
        except ingest.IngestError as exc:
            raise ValueError(str(exc)) from None
        if self.provider is None:
            raise ProviderDisabled("no language model is configured; set EBR_OLLAMA_ENABLE=1 and EBR_OLLAMA_MODEL to enable the local Ollama provider")
        runtime = self.runtime(ctx)
        if runtime.snapshot is None:
            raise EmptyCorpus("no documents have been ingested; add a document first")
        try:
            ticket = self.gate.acquire(ctx.key)  # refused at once when the queue is full or this user already has a question in line
        except RT.GateError as exc:
            error = ServiceError(str(exc))
            error.status, error.code, error.retry_after = exc.status, exc.code, exc.retry_after
            raise error from None
        entries = ()
        try:
            with runtime.query_lock:
                snapshot = runtime.snapshot  # read at OUR turn: the newest corpus; an ingest during the run does not change what this run uses
                if snapshot is None:
                    raise EmptyCorpus("no documents have been ingested; add a document first")
                started = self._clock()
                try:
                    with RT.query_deadline(self.query_deadline):
                        output = snapshot.policies[policy].run(question)
                finally:
                    entries = runtime.ledger.drain()  # always: a failed run must not leave its entries for the next question
                wall_ms = (self._clock() - started) // 1_000_000
        finally:
            self.gate.release(ticket, ctx.key)
        titles = self.store.titles(workspace_id=ctx.workspace_id)
        record = self._record(question, policy, output, entries, snapshot.index, snapshot.version, titles, wall_ms)
        record["query_id"] = self.store.add_query(self._now(), record, workspace_id=ctx.workspace_id, user_id=ctx.user_id)
        return record

    def _record(self, question, policy, output, entries, index, version, titles, wall_ms) -> dict:
        def chunk_view(chunk_id: str) -> dict:
            chunk = index.chunk(chunk_id)
            return {"chunk_id": chunk_id, "doc_id": chunk["doc_id"], "title": titles.get(chunk["doc_id"], ""), "header": chunk["header"],
                    "source": chunk["source"], "chunk_text": chunk["text"]}

        citations = [{**chunk_view(chunk_id), "quote": sentence, "quote_verified": sentence in index.chunk(chunk_id)["text"]}
                     for sentence, chunk_ids in output.claims for chunk_id in chunk_ids]
        provider_calls = [e for e in entries if e.source == "provider"]
        failures = led.failure_counts(entries)
        answered = output.response_type == "answer"
        abstention = None if answered else {**classify_abstention(output.analysis, output.decisions, entries), "decisions": list(output.decisions)}
        warnings = []
        if answered and not led.run_is_clean(entries):
            warnings.append("Some model output in this run failed verification and was discarded; the answer rests only on statements that passed it.")
        return {
            "question": question, "policy": policy, "response_type": output.response_type, "values": list(output.final_values),
            "answer_text": output.answer_text if answered else None, "citations": citations, "abstention": abstention, "warnings": warnings,
            "analysis": {"subject": output.analysis.subject, "attribute": output.analysis.attribute},
            "retrieval": [{"query": c.query, "k": c.k, "mode": c.mode, "chunk_ids": [h.chunk_id for h in c.hits]} for c in output.calls],
            "evidence_considered": [chunk_view(c) for c in output.retrieved_chunk_ids],
            "usage": {"model_calls": len(entries), "provider_calls": len(provider_calls), "cache_hits": sum(e.cache_hit for e in entries),
                      "input_tokens": sum(e.input_tokens for e in entries), "output_tokens": sum(e.output_tokens for e in entries),
                      "provider_latency_ms": sum(e.latency_ms for e in provider_calls), "wall_ms": wall_ms},
            "failures": {"counts": failures, "calls": [{"role": e.role, "outcome": e.outcome, "detail": e.detail, "finish_reason": e.finish_reason,
                                                       "accepted": e.accepted, "rejected": e.rejected} for e in entries if e.outcome != "ok"]},
            "corpus_version": version, "model": self.model_summary(),
        }

    # ------------------------------------------------------------------ history (30 days, enforced by the store)

    def get_query(self, ctx: WorkspaceContext, query_id: int) -> dict:
        record = self.store.query(query_id, workspace_id=_need(ctx).workspace_id)
        if record is None:
            raise NotFound(f"no query {query_id}")
        return record

    def queries(self, ctx: WorkspaceContext, limit: int = 50, before: Optional[int] = None) -> list:
        return self.store.queries(workspace_id=_need(ctx).workspace_id, limit=limit, before=before)

    def delete_query(self, ctx: WorkspaceContext, query_id: int) -> dict:
        if not self.store.delete_query(query_id, workspace_id=_need(ctx).workspace_id):
            raise NotFound(f"no query {query_id}")
        return {"deleted": query_id}

    def clear_queries(self, ctx: WorkspaceContext) -> dict:
        return {"deleted": self.store.clear_queries(workspace_id=_need(ctx).workspace_id)}

    # ------------------------------------------------------------------ health

    def health(self, ctx: Optional[WorkspaceContext] = None) -> dict:
        """Liveness and configuration. With a context it also reports that workspace's corpus and counts; without one it reveals nothing about any workspace."""
        out = {"status": "ok", "provider_enabled": self.provider is not None, "model": self.model_summary(), "policies": list(POLICIES),
               "default_policy": DEFAULT_POLICY, "store": getattr(self.store, "backend", "unknown"), "queue": self.gate.status()}
        if ctx is not None:
            out.update({"corpus_version": self.corpus_version(ctx), **self.store.counts(workspace_id=_need(ctx).workspace_id)})
        if self.provider is None:
            out["status"] = "degraded"
            out["detail"] = "no language model configured; ingestion works, queries return 503"
            return out
        out.update(self._probe_model())
        return out

    PROBE_SECONDS = 5.0

    def _probe_model(self) -> dict:
        """Asks the model server whether the model is installed, at most once per ``PROBE_SECONDS`` however often /health is called (it is reachable without signing in)."""
        lister = getattr(self.provider, "list_models", None)
        if lister is None:
            return {}
        with self._probe_lock:
            now = self._probe_clock()
            if self._probe is not None and now - self._probe_at < self.PROBE_SECONDS:
                return dict(self._probe)
            found = {}
            try:
                installed = lister()
                name = self.provider.config.model_id
                found["provider_reachable"], found["model_installed"] = True, name in installed or f"{name}:latest" in installed
                if not found["model_installed"]:
                    found["status"], found["detail"] = "degraded", f"model {name!r} is not installed locally"
            except ProviderError as exc:
                found["provider_reachable"], found["status"], found["detail"] = False, "degraded", f"{exc.code}: {exc.message}"
            self._probe, self._probe_at = found, now
            return dict(found)
