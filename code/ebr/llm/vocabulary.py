"""The public attribute vocabulary shown to the model: ids, short plain-language descriptions, and follow-up phrases.

Independence rule: these texts are written on their own. They are NOT derived from the deterministic cue lexicon (which the
deterministic analyser matches against), they do not reuse its cue words, and they avoid the wording the question renderer produces, so a
model can only identify an attribute by understanding the description. Descriptions contain no examples. The attribute IDS are unchanged
(they are the schema shared by every layer of the project).

``phrase`` is used only to build the analyser's follow-up retrieval query (``"<subject> <phrase>"``); it never enters a prompt.

Tests (tests/unit/test_llm_vocabulary.py) enforce: this module imports nothing but ``ebr.llm.prompts``; its ids equal the lexicon's ids;
no description or phrase contains a lexicon cue or a question-phrase variant as a whole word or phrase.
"""

from __future__ import annotations

from typing import Dict, Tuple

from ebr.llm.prompts import AttributeSpec

__all__ = ["ATTRIBUTE_DESCRIPTIONS", "ATTRIBUTE_PHRASES", "default_attributes"]

ATTRIBUTE_DESCRIPTIONS: Dict[str, str] = {
    "lead": "the person who heads and manages a group of staff",
    "oncall_rotation": "the schedule that says who must be available to handle incidents, and when",
    "team": "the staff group an individual is assigned to",
    "role": "the job title a person holds",
    "owner_team": "the group accountable for maintaining a service",
    "tier": "how much the business depends on a service, ranked by importance",
    "rate_limit_rps": "the largest number of requests a service accepts each second",
    "retention_days": "how long stored data is kept before it is removed",
    "region": "the geographic area where a service runs",
    "served_by": "the other service that handles requests on behalf of this one",
    "default_page_size": "how many entries a listing returns when the caller does not ask for a count",
    "timeout_ms": "the longest wait, in milliseconds, before a request is abandoned",
    "auth_scope": "the access level a caller must hold to use a service",
    "release_date": "the calendar day a version became publicly available",
    "subject_service": "the service that a policy is aimed at",
    "value_days": "the count of full calendar-day periods a policy lasts",
    "effective_date": "the calendar day from which a policy is in force",
}

ATTRIBUTE_PHRASES: Dict[str, str] = {
    "lead": "group head",
    "oncall_rotation": "incident responder schedule",
    "team": "staff group",
    "role": "job title",
    "owner_team": "accountable group",
    "tier": "business importance",
    "rate_limit_rps": "request ceiling",
    "retention_days": "data keeping period",
    "region": "geographic area",
    "served_by": "handling service",
    "default_page_size": "listing length",
    "timeout_ms": "abandon wait",
    "auth_scope": "access level",
    "release_date": "public availability day",
    "subject_service": "policy target",
    "value_days": "period length",
    "effective_date": "start day",
}


def default_attributes() -> Tuple[AttributeSpec, ...]:
    """The 17 attribute specs, sorted by id."""
    return tuple(AttributeSpec(a, ATTRIBUTE_DESCRIPTIONS[a], ATTRIBUTE_PHRASES[a]) for a in sorted(ATTRIBUTE_DESCRIPTIONS))
