"""Per-run usage ledger, failure classification and integer money.

Money is integer micro-USD (1 USD = 1,000,000). A price is micro-USD per million tokens; a call costs
``ceil((input_tokens * price_in + output_tokens * price_out) / 1,000,000)``, computed with integers only (no floats, no division
operator). Spec 9.5 distinguishes two quantities and so does the ledger:

* ``cost_inference``: what the call costs at the full list price, charged even when the answer came from a cache or a replay
  (outputs a run reuses are never amortised);
* ``cost_billed``: what was actually paid, zero unless the response came from a provider call.

Every entry has an ``outcome``. Four of them are FAILURES and stay separately observable:

* ``parse_error``: a non-empty response that is not exactly one schema-conforming JSON object;
* ``provider_error``: the provider raised ``ProviderError`` (no response; zero tokens, zero cost recorded);
* ``grounding_error``: a well-formed response with claims that failed mechanical grounding (``accepted`` and ``rejected`` count them);
* ``empty_response``: the provider returned blank text.

``ok`` means a well-formed response whose every claim was grounded (an empty but valid result counts). A failure is never evidence: a policy
that abstains in a run containing any failure entry has NOT made an evidence-based abstention (``abstention_is_evidence_based``).

Latency is measured by live providers (this layer has no clock) and arrives on the response; it is recorded for provider calls only.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, List, Mapping, Tuple

from ebr.llm.types import FAILURE_OUTCOMES, LLMError, LLMRequest, LLMResponse, OUTCOMES

__all__ = ["ModelPrice", "PriceTable", "LedgerEntry", "Ledger", "call_cost_micro_usd", "failure_counts", "run_is_clean",
           "abstention_is_evidence_based", "MICRO"]

MICRO = 1_000_000


@dataclass(frozen=True)
class ModelPrice:
    input_micro_usd_per_mtok: int
    output_micro_usd_per_mtok: int

    def __post_init__(self) -> None:
        for name in ("input_micro_usd_per_mtok", "output_micro_usd_per_mtok"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise LLMError("PRICE", f"{name} must be a non-negative integer, got {value!r}")


class PriceTable:
    """Frozen prices by model id. An unknown model is an error, never a free call."""

    def __init__(self, prices: Mapping[str, ModelPrice]) -> None:
        self._prices = dict(prices)

    def price(self, model_id: str) -> ModelPrice:
        if model_id not in self._prices:
            raise LLMError("PRICE", f"no price for model {model_id!r}; add it to the price table before using the model")
        return self._prices[model_id]


def call_cost_micro_usd(input_tokens: int, output_tokens: int, price: ModelPrice) -> int:
    total = input_tokens * price.input_micro_usd_per_mtok + output_tokens * price.output_micro_usd_per_mtok
    return -(-total // MICRO)


@dataclass(frozen=True)
class LedgerEntry:
    role: str
    model_id: str
    prompt_name: str
    prompt_sha256: str
    input_sha256: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    source: str  # provider | cache | replay
    cache_hit: bool  # True when nothing was billed (cache or replay)
    finish_reason: str
    cost_inference_micro_usd: int
    cost_billed_micro_usd: int
    outcome: str = "unchecked"  # one of types.OUTCOMES; set by the role after parsing and grounding
    accepted: int = 0  # claims that passed grounding
    rejected: int = 0  # claims that failed grounding
    detail: str = ""  # sorted, comma-separated reason codes (grounding reasons, or the error code)
    latency_ms: int = 0  # provider call time; 0 for cache/replay hits and for failures that produced no response


class Ledger:
    """Entries since the last ``drain``. A run reads its own entries by draining after the policy returns."""

    def __init__(self, prices: PriceTable) -> None:
        self._prices = prices
        self._entries: List[LedgerEntry] = []

    def __len__(self) -> int:
        return len(self._entries)

    def record(self, request: LLMRequest, response: LLMResponse) -> int:
        price = self._prices.price(response.model_id)
        full = call_cost_micro_usd(response.input_tokens, response.output_tokens, price)
        entry = LedgerEntry(request.role, response.model_id, request.prompt_name, request.prompt_sha256, request.input_sha256,
                            response.input_tokens, response.output_tokens, response.cache_read_tokens, response.source,
                            response.source != "provider", response.finish_reason, full, full if response.source == "provider" else 0,
                            latency_ms=response.latency_ms if response.source == "provider" else 0)
        self._entries.append(entry)
        return len(self._entries) - 1

    def record_failure(self, request: LLMRequest, model_id: str, code: str) -> int:
        """A provider call that produced no response: zero tokens and cost, outcome ``provider_error``, the error code as detail."""
        self._entries.append(LedgerEntry(request.role, model_id, request.prompt_name, request.prompt_sha256, request.input_sha256, 0, 0, 0,
                                         "provider", False, "error", 0, 0, "provider_error", 0, 0, code))
        return len(self._entries) - 1

    def set_outcome(self, index: int, outcome: str, *, accepted: int = 0, rejected: int = 0, detail: str = "") -> None:
        if not 0 <= index < len(self._entries):
            raise LLMError("LEDGER", f"no entry {index} (the ledger was drained or the index is wrong)")
        if outcome not in OUTCOMES or outcome == "unchecked":
            raise LLMError("LEDGER", f"outcome must be one of {list(OUTCOMES[1:])}, got {outcome!r}")
        for name, value in (("accepted", accepted), ("rejected", rejected)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise LLMError("LEDGER", f"{name} must be a non-negative integer, got {value!r}")
        self._entries[index] = replace(self._entries[index], outcome=outcome, accepted=accepted, rejected=rejected, detail=detail)

    def entries(self) -> Tuple[LedgerEntry, ...]:
        return tuple(self._entries)

    def drain(self) -> Tuple[LedgerEntry, ...]:
        out = tuple(self._entries)
        self._entries = []
        return out

    @staticmethod
    def totals(entries: Tuple[LedgerEntry, ...]) -> Dict[str, int]:
        return {
            "calls": len(entries), "cache_hits": sum(e.cache_hit for e in entries),
            "input_tokens": sum(e.input_tokens for e in entries), "output_tokens": sum(e.output_tokens for e in entries),
            "cache_read_tokens": sum(e.cache_read_tokens for e in entries),
            "cost_inference_micro_usd": sum(e.cost_inference_micro_usd for e in entries),
            "cost_billed_micro_usd": sum(e.cost_billed_micro_usd for e in entries),
            "latency_ms": sum(e.latency_ms for e in entries),
        }


def failure_counts(entries: Tuple[LedgerEntry, ...]) -> Dict[str, int]:
    """How many entries ended in each failure class (always all four keys)."""
    return {outcome: sum(1 for e in entries if e.outcome == outcome) for outcome in FAILURE_OUTCOMES}


def run_is_clean(entries: Tuple[LedgerEntry, ...]) -> bool:
    """True iff the run made at least one call, and every call ended ``ok``. An unclassified (``unchecked``) entry is not clean."""
    return bool(entries) and all(e.outcome == "ok" for e in entries)


def abstention_is_evidence_based(response_type: str, entries: Tuple[LedgerEntry, ...]) -> bool:
    """An abstention counts as evidence-based only if the run behind it was clean. A failure of the model layer that makes a policy abstain
    (an unparsable analysis, a provider outage, a rejected quote) looks like 'no evidence' to the policy; this is how an evaluator tells them apart."""
    return response_type == "abstain" and run_is_clean(entries)
