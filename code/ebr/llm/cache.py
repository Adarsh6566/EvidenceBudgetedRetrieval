"""Content-addressed response cache.

The key is the SHA-256 of canonical JSON of: provider, model id, model parameters, ``max_tokens``, ``temperature_milli``, the prompt
template hash and the hash of the rendered input. It contains NOTHING about who asked: no policy name, no run or instance ID, no chunk
ID, no rank. Two policies that ask the same model the same thing about the same text therefore get the same stored answer, which is
what makes the comparison fair and a rerun reproducible even when a live model is not deterministic.

A cache serialises to canonical JSONL sorted by key. Every record carries the key material and a hash of the response text, and both
are re-verified on load, so a tampered or inconsistent file is refused.
"""

from __future__ import annotations

from typing import Dict, Optional

from ebr.common import canonical
from ebr.llm.types import LLMError, LLMRequest, LLMResponse, ModelConfig

__all__ = ["cache_key", "key_material", "ResponseCache"]


def key_material(config: ModelConfig, request: LLMRequest) -> dict:
    return {**config.material(), "max_tokens": request.max_tokens, "temperature_milli": request.temperature_milli,
            "prompt_sha256": request.prompt_sha256, "input_sha256": request.input_sha256}


def cache_key(config: ModelConfig, request: LLMRequest) -> str:
    return canonical.sha256_canonical(key_material(config, request))


class ResponseCache:
    """An in-memory map from cache key to a stored response, with a verifiable file form."""

    def __init__(self) -> None:
        self._entries: Dict[str, dict] = {}

    def __len__(self) -> int:
        return len(self._entries)

    def keys(self) -> list:
        return sorted(self._entries)

    def get(self, key: str) -> Optional[LLMResponse]:
        entry = self._entries.get(key)
        if entry is None:
            return None
        r = entry["response"]
        return LLMResponse(r["text"], r["input_tokens"], r["output_tokens"], r["cache_read_tokens"], r["finish_reason"], r["model_id"], "cache")

    def put(self, config: ModelConfig, request: LLMRequest, response: LLMResponse) -> str:
        key = cache_key(config, request)
        stored = {"text": response.text, "input_tokens": response.input_tokens, "output_tokens": response.output_tokens,
                  "cache_read_tokens": response.cache_read_tokens, "finish_reason": response.finish_reason, "model_id": response.model_id}
        existing = self._entries.get(key)
        if existing is not None:
            if existing["response"] != stored:
                raise LLMError("CACHE_CONFLICT", f"key {key[:12]} already holds a different response; refusing to overwrite")
            return key
        self._entries[key] = {"material": key_material(config, request), "response": stored}
        return key

    def to_jsonl_bytes(self) -> bytes:
        records = [{"key": key, "material": e["material"], "response": e["response"],
                    "response_sha256": canonical.sha256_canonical(e["response"])} for key, e in self._entries.items()]
        return canonical.canonical_jsonl_bytes(records, "key")

    @classmethod
    def from_jsonl_bytes(cls, data: bytes) -> "ResponseCache":
        cache = cls()
        previous = None
        for record in canonical.canonical_jsonl_loads(data):
            if (not isinstance(record, dict) or sorted(record) != ["key", "material", "response", "response_sha256"]
                    or not isinstance(record["response"], dict) or sorted(record["response"]) !=
                    ["cache_read_tokens", "finish_reason", "input_tokens", "model_id", "output_tokens", "text"]):
                raise LLMError("CACHE_FILE", "a record does not have the expected fields")
            key = record["key"]
            if canonical.sha256_canonical(record["material"]) != key:
                raise LLMError("CACHE_FILE", f"record {str(key)[:12]}: the key does not match its material")
            if canonical.sha256_canonical(record["response"]) != record["response_sha256"]:
                raise LLMError("CACHE_FILE", f"record {key[:12]}: the response does not match its hash")
            if previous is not None and key <= previous:
                raise LLMError("CACHE_FILE", "records must be sorted by key and unique")
            previous = key
            for name in ("input_tokens", "output_tokens", "cache_read_tokens"):
                value = record["response"][name]
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    raise LLMError("CACHE_FILE", f"record {key[:12]}: {name} must be a non-negative integer")
            cache._entries[key] = {"material": record["material"], "response": record["response"]}
        return cache
