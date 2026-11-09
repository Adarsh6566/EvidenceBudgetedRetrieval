"""Typed request / response structures, the model configuration and the provider protocol.

Provider configuration FORMAT is deliberately unresolved (no file format, no credentials, no endpoints): ``ModelConfig`` is only the
identity of a model plus the parameters that change its behaviour, which is exactly what a cache key must cover.

Integers only: temperature is ``temperature_milli`` (0 = temperature 0), so no float enters a request, a cache key or an artifact.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Protocol, Tuple, Union, runtime_checkable

from ebr.common import canonical

__all__ = ["LLMError", "CacheMiss", "ParseError", "ProviderError", "GroundingError", "EmptyResponse", "OUTCOMES", "FAILURE_OUTCOMES", "NORMAL_FINISH_REASONS", "ModelConfig", "LLMRequest", "LLMResponse", "Provider", "SOURCES", "make_request"]

OUTCOMES = ("unchecked", "ok", "parse_error", "provider_error", "grounding_error", "empty_response")
FAILURE_OUTCOMES = ("parse_error", "provider_error", "grounding_error", "empty_response")  # never evidence; never an evidence-based abstention
NORMAL_FINISH_REASONS = ("stop", "end_turn", "stop_sequence")  # a response that ended by itself; anything else (length, max_tokens, refusal, error, unknown) is incomplete
SOURCES = ("provider", "cache", "replay")  # where a response came from: a billed provider call, the client cache, a replay file
Param = Union[str, int]


class LLMError(ValueError):
    """Base class for every error of the LLM layer. ``code`` names the rule."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class CacheMiss(LLMError):
    """A replay or cache-only provider was asked for a response it does not hold."""


class ParseError(LLMError):
    """A model response is not valid, schema-conforming JSON."""


class ProviderError(LLMError):
    """A provider could not produce a response (network failure, rate limit, server error, refusal). Recorded in the ledger as ``provider_error``.

    Only this class (not ``CacheMiss`` and not configuration errors) is treated as a recoverable failure: an incomplete replay or a
    missing price must stop a run, never degrade it quietly.
    """


class GroundingError(LLMError):
    """A well-formed response contained claims that failed mechanical grounding (raised in strict mode only; otherwise recorded as ``grounding_error``)."""


class EmptyResponse(LLMError):
    """The provider answered with no text at all (blank or whitespace). Recorded as ``empty_response``."""


@dataclass(frozen=True)
class ModelConfig:
    """Identity of a model and the parameters that change its output. Part of every cache key."""

    provider: str
    model_id: str
    params: Tuple[Tuple[str, Param], ...] = ()

    def __post_init__(self) -> None:
        for name in ("provider", "model_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise LLMError("CONFIG", f"{name} must be a non-empty string without surrounding whitespace, got {value!r}")
        if not isinstance(self.params, tuple):
            raise LLMError("CONFIG", "params must be a tuple of (name, value) pairs")
        names = []
        for item in self.params:
            if (not isinstance(item, tuple) or len(item) != 2 or not isinstance(item[0], str) or not item[0]
                    or isinstance(item[1], bool) or not isinstance(item[1], (str, int))):
                raise LLMError("CONFIG", f"each parameter is a (name, str-or-int) pair, got {item!r}")
            names.append(item[0])
        if names != sorted(names) or len(set(names)) != len(names):
            raise LLMError("CONFIG", "parameters must be sorted by name and unique")

    def material(self) -> dict:
        return {"provider": self.provider, "model_id": self.model_id, "params": {k: v for k, v in self.params}}


@dataclass(frozen=True)
class LLMRequest:
    """One model call. ``prompt_sha256`` identifies the template, ``user`` is the fully rendered input.

    ``fields`` are the named inputs the template was rendered from. They exist for offline providers and tests; a live provider sends
    only ``system`` and ``user``. They are not part of the cache key (the rendered input already is).
    """

    role: str
    prompt_name: str
    prompt_sha256: str
    system: str
    user: str
    max_tokens: int
    temperature_milli: int
    fields: Tuple[Tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        for name in ("role", "prompt_name", "system", "user"):
            if not isinstance(getattr(self, name), str) or (name != "system" and not getattr(self, name)):
                raise LLMError("REQUEST", f"{name} must be a string (non-empty except system)")
        if not isinstance(self.prompt_sha256, str) or len(self.prompt_sha256) != 64 or any(c not in "0123456789abcdef" for c in self.prompt_sha256):
            raise LLMError("REQUEST", "prompt_sha256 must be a lowercase hex SHA-256")
        for name in ("max_tokens", "temperature_milli"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise LLMError("REQUEST", f"{name} must be a non-negative integer, got {value!r}")
        if self.max_tokens < 1:
            raise LLMError("REQUEST", "max_tokens must be at least 1")

    @property
    def input_sha256(self) -> str:
        return canonical.sha256_text(self.user)

    def field(self, name: str) -> str:
        for key, value in self.fields:
            if key == name:
                return value
        raise LLMError("REQUEST", f"the request has no field {name!r}")


@dataclass(frozen=True)
class LLMResponse:
    """A model answer with provider-style usage. ``source`` says whether it was billed (``provider``) or free (``cache``, ``replay``)."""

    text: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    finish_reason: str
    model_id: str
    source: str = "provider"
    latency_ms: int = 0  # wall-clock time of the provider call, set by live providers only; never part of a cache key or a cache file

    def __post_init__(self) -> None:
        if not isinstance(self.text, str) or not isinstance(self.finish_reason, str) or not isinstance(self.model_id, str):
            raise LLMError("RESPONSE", "text, finish_reason and model_id must be strings")
        for name in ("input_tokens", "output_tokens", "cache_read_tokens", "latency_ms"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise LLMError("RESPONSE", f"{name} must be a non-negative integer, got {value!r}")
        if self.source not in SOURCES:
            raise LLMError("RESPONSE", f"source must be one of {list(SOURCES)}, got {self.source!r}")


@runtime_checkable
class Provider(Protocol):
    """Raw access to one model. Implementations: the offline fakes here, and (later) a live adapter outside ``code/ebr``."""

    config: ModelConfig

    def complete(self, request: LLMRequest) -> LLMResponse:
        ...


def make_request(role: str, prompt_name: str, prompt_sha256: str, system: str, user: str, fields: Mapping[str, str], *,
                 max_tokens: int, temperature_milli: int = 0) -> LLMRequest:
    return LLMRequest(role, prompt_name, prompt_sha256, system, user, max_tokens, temperature_milli, tuple(sorted(fields.items())))
