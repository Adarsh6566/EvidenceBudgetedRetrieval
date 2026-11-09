"""Offline LLM integration foundation (provider-neutral).

This package contains NO network code, NO credentials and NO clock: it defines what a language-model call is, how calls are cached
and accounted for, how answers are parsed and mechanically grounded, and the two collaborators (reader and analyser) that the
retrieval policies already depend on. A live provider will be a separate adapter that implements ``types.Provider``.

Research isolation: nothing in this package imports or touches gold data, evidence sidecars, world generation, defect machinery,
corpus snapshots or any evaluator structure (tests/unit/test_llm_isolation.py enforces it). Its only data inputs are a question
string, public chunk text and the public attribute vocabulary.

Read ``LIMITATIONS.md`` (constants in ``limitations.py``) before comparing results of this layer with the deterministic baseline: the
analyser architectures differ. Model-layer failures are classified (``types.FAILURE_OUTCOMES``) and recorded per call in the ledger.
"""
