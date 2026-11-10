"""The application service: ingestion, index rebuilding and query answering with citations and abstention reasons.

One shared LLM client, cache, ledger, reader and analyser serve every query and every policy, exactly as in the experiments
(``ebr.llm.systems.build_policies``). A lock serialises ingestion and queries (a local model answers one request at a time anyway).

Abstention reasons keep two things apart that the research design insists on never confusing:
  * ``no_evidence`` / ``conflicting_evidence`` / ``unrecognised_question``: the model layer ran cleanly and the retrieved evidence (or the
    question) does not support an answer. These are evidence-based abstentions.
  * ``model_failure``: some model call failed (empty or unparsable output, a provider error, or an extraction that failed verification).
    The run cannot show that the answer is absent, so the response says so and lists the failures.
Failure detection is the ledger's (``ebr.llm.ledger.failure_counts``); nothing is inferred from the answer text.
"""

from __future__ import annotations

import datetime
import threading
import time
from typing import Callable, Optional

from ebr.llm import cache as cache_mod
from ebr.llm import ledger as led
from ebr.llm import prompts, providers, roles, vocabulary
from ebr.llm import systems as llm_systems
from ebr.llm.types import ProviderError
from ebr.systems.index import Index
from ebr_api import ingest
from ebr_api.store import Store

__all__ = ["Service", "ServiceError", "ProviderDisabled", "EmptyCorpus", "NotFound", "POLICIES", "DEFAULT_POLICY", "classify_abstention"]

POLICIES = ("hybrid-k3-suff", "budgeted")
DEFAULT_POLICY = "hybrid-k3-suff"
CONFLICT_PREFIX = "matching statements disagree"  # the wording of ebr.systems.policies.decide(); a test pins it


class ServiceError(Exception):
    status = 500
    code = "error"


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


class Service:
    def __init__(self, store: Store, provider=None, *, clock: Callable[[], int] = time.perf_counter_ns, now: Callable[[], str] = _now,
                 max_chunk_tokens: int = ingest.DEFAULT_CHUNK_TOKENS) -> None:
        self.store, self.provider, self._clock, self._now, self._max_tokens = store, provider, clock, now, max_chunk_tokens
        self._lock = threading.RLock()
        self.index: Optional[Index] = None
        self.corpus_version = "empty"
        self.policies: dict = {}
        if provider is not None:
            self.cache = cache_mod.ResponseCache()
            self.ledger = led.Ledger(led.PriceTable({provider.config.model_id: led.ModelPrice(0, 0)}))  # local inference: price 0
            self.client = providers.CachedClient(provider, self.cache, self.ledger)
            attributes = vocabulary.default_attributes()
            self.reader, self.analyser = roles.LLMReader(self.client, attributes), roles.LLMAnalyzer(self.client, attributes)
        self._rebuild()

    # ------------------------------------------------------------------ corpus

    def _rebuild(self) -> None:
        with self._lock:
            chunks = self.store.public_chunks()
            if not chunks:
                self.index, self.corpus_version, self.policies = None, "empty", {}
                return
            self.index = Index(chunks)
            self.corpus_version = self.index.index_hash
            self.policies = llm_systems.build_policies(self.index, self.reader, self.analyser) if self.provider is not None else {}

    def ingest(self, title: str, text: str, *, source: str = "docs", visible_date: Optional[str] = None) -> dict:
        document, chunks = ingest.prepare_document(title, text, source=source, visible_date=visible_date, created_at=self._now(), max_tokens=self._max_tokens)
        with self._lock:
            created = self.store.add_document(document, chunks)
            if created:
                self._rebuild()
        return {"doc_id": document["doc_id"], "title": document["title"], "source": source, "chunks": len(chunks), "created": created,
                "corpus_version": self.corpus_version}

    def delete_document(self, doc_id: str) -> dict:
        with self._lock:
            if not self.store.delete_document(doc_id):
                raise NotFound(f"no document {doc_id}")
            self._rebuild()
        return {"deleted": doc_id, "corpus_version": self.corpus_version}

    def documents(self) -> list:
        return self.store.documents()

    # ------------------------------------------------------------------ queries

    def model_summary(self) -> dict:
        if self.provider is None:
            return {}
        config = self.provider.config
        return {"provider": config.provider, "model_id": config.model_id, "params": {k: v for k, v in config.params},
                "prompts": {prompts.ANALYSE_V1.name: prompts.ANALYSE_V1.sha256, prompts.READ_V1.name: prompts.READ_V1.sha256}}

    def query(self, question: str, policy: str = DEFAULT_POLICY) -> dict:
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
        with self._lock:
            if self.index is None:
                raise EmptyCorpus("no documents have been ingested; POST /documents first")
            started = self._clock()
            output = self.policies[policy].run(question)
            wall_ms = (self._clock() - started) // 1_000_000
            entries = self.ledger.drain()
            index, version, titles = self.index, self.corpus_version, self.store.titles()
        record = self._record(question, policy, output, entries, index, version, titles, wall_ms)
        record["query_id"] = self.store.add_query(self._now(), record)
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

    def get_query(self, query_id: int) -> dict:
        record = self.store.query(query_id)
        if record is None:
            raise NotFound(f"no query {query_id}")
        return record

    # ------------------------------------------------------------------ health

    def health(self) -> dict:
        out = {"status": "ok", "provider_enabled": self.provider is not None, "model": self.model_summary(), "policies": list(POLICIES),
               "default_policy": DEFAULT_POLICY, "corpus_version": self.corpus_version, "store": getattr(self.store, "backend", "unknown"), **self.store.counts()}
        if self.provider is None:
            out["status"] = "degraded"
            out["detail"] = "no language model configured; ingestion works, queries return 503"
            return out
        lister = getattr(self.provider, "list_models", None)
        if lister is not None:
            try:
                installed = lister()
                name = self.provider.config.model_id
                out["provider_reachable"], out["model_installed"] = True, name in installed or f"{name}:latest" in installed
                if not out["model_installed"]:
                    out["status"], out["detail"] = "degraded", f"model {name!r} is not installed locally"
            except ProviderError as exc:
                out["provider_reachable"], out["status"], out["detail"] = False, "degraded", f"{exc.code}: {exc.message}"
        return out
