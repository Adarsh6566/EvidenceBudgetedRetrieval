"""Experiment limitations that every report built on the LLM layer must carry. Mirrored, in prose, in ``LIMITATIONS.md``.

The constants are plain text so a report generator can embed them verbatim; a test keeps this module and the markdown file in step.
"""

from __future__ import annotations

__all__ = ["ANALYSER_ARCHITECTURE_LIMITATION", "SHARED_COMPONENTS_REQUIREMENT", "FAILURE_REPORTING_REQUIREMENT", "EXPERIMENT_LIMITATIONS"]

ANALYSER_ARCHITECTURE_LIMITATION = (
    "Analyser architecture differs between the deterministic and the LLM system families. The deterministic analyser is corpus-aware: it "
    "finds the question's subject by looking it up among the corpus's entity names, so it can abstain after a single call when the "
    "subject is unknown to the corpus. The LLM analyser is query-only: it sees only the question text, copies the subject from it, and the "
    "subject is matched against retrieved candidates afterwards, so an unknown subject is discovered only by spending retrieval budget. "
    "Results of the two families are therefore not directly comparable on abstention behaviour or cost; any comparison must state this "
    "difference. Neither implementation is changed to hide it."
)

SHARED_COMPONENTS_REQUIREMENT = (
    "Within one LLM experiment, all retrieval policies must share exactly the same analyser, reader, prompts, model configuration and "
    "response cache (the same objects, not equal copies)."
)

FAILURE_REPORTING_REQUIREMENT = (
    "Model-layer failures (parse_error, provider_error, grounding_error, empty_response) are reported separately and are never counted as "
    "evidence-based abstentions."
)

EXPERIMENT_LIMITATIONS = (ANALYSER_ARCHITECTURE_LIMITATION, SHARED_COMPONENTS_REQUIREMENT, FAILURE_REPORTING_REQUIREMENT)
