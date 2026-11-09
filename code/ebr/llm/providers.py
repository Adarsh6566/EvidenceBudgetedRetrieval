"""Offline providers and the cached client. No network, no credentials, no clock.

* ``FakeProvider``: deterministic. Each role has a handler that maps a request to the response TEXT; usage is a whitespace-token count
  of what was sent and returned, so it is reproducible.
* ``reference_handlers``: handlers that reproduce the existing deterministic ``Reader`` and ``QueryAnalyzer`` as model outputs (JSON in
  the exact format the real prompts ask for). A fake built from them is how the LLM code path is proven equivalent to the baseline.
* ``ReplayProvider``: serves only responses already in a cache and fails with ``CacheMiss`` otherwise, so a replayed run can never
  silently reach a live model.
* ``CachedClient``: what the roles talk to. It consults a content-addressed cache first, otherwise asks the provider, stores billed
  answers, and writes one ledger entry per call. Only responses that finished normally (``types.NORMAL_FINISH_REASONS``) are stored: a
  truncated or otherwise incomplete response is still ledgered (with its real finish reason, tokens and cost) but a later identical call asks again. A ``ProviderError`` is recorded as a ``provider_error`` entry and re-raised; every other
  error (a replay ``CacheMiss``, a missing price, a model mismatch) propagates without a ledger entry and stops the run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping, Optional

from ebr.common import canonical
from ebr.llm.cache import ResponseCache, cache_key
from ebr.llm.ledger import Ledger
from ebr.llm.types import CacheMiss, LLMError, LLMRequest, LLMResponse, ModelConfig, NORMAL_FINISH_REASONS, Provider, ProviderError

__all__ = ["FakeProvider", "ReplayProvider", "CachedClient", "Completion", "reference_handlers", "estimate_tokens"]


def estimate_tokens(text: str) -> int:
    """Whitespace tokens: the fake provider's deterministic stand-in for a tokenizer."""
    return len(text.split())


class FakeProvider:
    """Deterministic provider driven by per-role handlers. ``calls`` counts the requests it actually served."""

    def __init__(self, config: ModelConfig, handlers: Mapping[str, Callable[[LLMRequest], str]]) -> None:
        self.config = config
        self._handlers = dict(handlers)
        self.calls = 0
        self.requests: list = []

    def complete(self, request: LLMRequest) -> LLMResponse:
        handler = self._handlers.get(request.role)
        if handler is None:
            raise LLMError("NO_HANDLER", f"the fake provider has no handler for role {request.role!r}")
        text = handler(request)
        if not isinstance(text, str):
            raise LLMError("NO_HANDLER", f"the handler for role {request.role!r} must return text, got {type(text).__name__}")
        self.calls += 1
        self.requests.append(request)
        return LLMResponse(text, estimate_tokens(request.system) + estimate_tokens(request.user), estimate_tokens(text), 0, "stop",
                           self.config.model_id, "provider")


class ReplayProvider:
    """Serves cached responses only. A miss raises ``CacheMiss`` naming the role, the prompt and the key; it never tries anything else."""

    def __init__(self, config: ModelConfig, cache: ResponseCache) -> None:
        self.config = config
        self._cache = cache
        self.served = 0

    def complete(self, request: LLMRequest) -> LLMResponse:
        key = cache_key(self.config, request)
        hit = self._cache.get(key)
        if hit is None:
            raise CacheMiss("CACHE_MISS", f"replay has no response for role {request.role!r}, prompt {request.prompt_name!r}, "
                                          f"key {key[:16]}...; this provider is cache-only and will not call a model")
        self.served += 1
        return LLMResponse(hit.text, hit.input_tokens, hit.output_tokens, hit.cache_read_tokens, hit.finish_reason, hit.model_id, "replay")


@dataclass(frozen=True)
class Completion:
    response: LLMResponse
    ledger_index: int


class CachedClient:
    """Cache first, then the provider. One ledger entry per call, whatever served it. The key never mentions a policy or a run."""

    def __init__(self, provider: Provider, cache: ResponseCache, ledger: Ledger) -> None:
        self.provider = provider
        self.cache = cache
        self.ledger = ledger

    def complete(self, request: LLMRequest) -> Completion:
        key = cache_key(self.provider.config, request)
        response: Optional[LLMResponse] = self.cache.get(key)
        if response is None:
            try:
                response = self.provider.complete(request)
            except ProviderError as exc:
                self.ledger.record_failure(request, self.provider.config.model_id, exc.code)  # visible in the ledger; the role decides whether to degrade
                raise
            if response.model_id != self.provider.config.model_id:
                raise LLMError("MODEL_MISMATCH", f"the provider answered as {response.model_id!r}, configured {self.provider.config.model_id!r}")
            if response.finish_reason in NORMAL_FINISH_REASONS:  # a truncated or incomplete answer is billed and ledgered but never stored
                self.cache.put(self.provider.config, request, response)
        return Completion(response, self.ledger.record(request, response))


def reference_handlers(reader, analyzer) -> dict:
    """Handlers that make a ``FakeProvider`` behave exactly like the deterministic reader and analyser.

    ``reader`` has ``candidates(chunk_id, rank, text)`` and ``analyzer`` has ``analyse(query)`` (the classes in ``ebr.systems.policies``).
    The responses are the JSON the real prompts request; only the grounding checks stand between them and the policies.
    """

    def analyse(request: LLMRequest) -> str:
        analysis = analyzer.analyse(request.field("question"))
        return canonical.canonical_dumps({"attribute": analysis.attribute, "subject": analysis.subject})

    def read(request: LLMRequest) -> str:
        statements = [{"attribute": c.attribute, "quote": c.sentence, "subject": c.subject, "value": c.value}
                      for c in reader.candidates("chunk", 0, request.field("chunk"))]
        return canonical.canonical_dumps({"statements": statements})

    return {"analyse": analyse, "read": read}
