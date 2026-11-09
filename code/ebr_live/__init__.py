"""Live (non-deterministic, I/O-capable) providers for the ``ebr.llm`` layer.

This package lives OUTSIDE ``code/ebr`` on purpose: ``ebr`` is deterministic and has no network, clock or environment access (its tests
enforce that), and it must never import this package. Providers here implement ``ebr.llm.types.Provider`` and nothing else is shared.

Currently: ``ollama`` (local models on http://localhost:11434 only). Everything is disabled unless explicitly enabled.
"""
