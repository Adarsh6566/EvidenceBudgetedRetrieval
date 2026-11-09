"""Builds the five retrieval policies around ONE shared reader and ONE shared analyser.

This mirrors ``ebr.experiment.runner.build_systems`` (same names, same retrieval parameters) but takes the collaborators as arguments,
so the very same policy objects can run with the deterministic collaborators or with the LLM ones. Every policy receives the same
``reader`` and ``analyzer`` instances: the model, prompt, configuration, cache and ledger are shared, and only the retrieval strategy
differs between policies. ``tests/unit/test_llm_parity.py`` checks both the identity of the instances and the equality of parameters with
the experiment runner's builder.
"""

from __future__ import annotations

from ebr.systems import policies as pol
from ebr.systems.index import Index

__all__ = ["build_policies", "POLICY_PARAMETERS"]

POLICY_PARAMETERS = {"bm25-k3": {"k": 3}, "hybrid-k3": {"k": 3}, "hybrid-k3-suff": {"k": 3}, "hybrid-k7-suff": {"k": 7}, "budgeted": {"schedule": (1, 3, 7)}}


def build_policies(index: Index, reader, analyzer) -> dict:
    return {
        "bm25-k3": pol.BM25Policy(index, reader, analyzer, 3),
        "hybrid-k3": pol.HybridPolicy(index, reader, analyzer, 3),
        "hybrid-k3-suff": pol.SufficiencySingleShot(index, reader, analyzer, 3),
        "hybrid-k7-suff": pol.SufficiencySingleShot(index, reader, analyzer, 7),
        "budgeted": pol.BudgetedPolicy(index, reader, analyzer, (1, 3, 7)),
    }
