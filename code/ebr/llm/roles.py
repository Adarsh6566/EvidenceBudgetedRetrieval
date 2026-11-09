"""``LLMAnalyzer`` and ``LLMReader``: drop-in collaborators for the retrieval policies.

They implement exactly the two methods the policies already call on the deterministic ``QueryAnalyzer`` and ``Reader``
(``ebr.systems.policies``), and return the same types (``Analysis``, ``Candidate``). No policy, ``decide`` or ``SystemOutput`` changes.

* ``LLMAnalyzer.analyse(query)``: QUERY-ONLY. The subject is whatever the model copied from the QUESTION (verified to occur in it) and is
  later matched, exactly, against the subjects of retrieved candidates; the corpus is never scanned. The attribute is one id of the public
  vocabulary. This differs from the deterministic corpus-aware analyser; see ``limitations.py`` and ``LIMITATIONS.md``.
* ``LLMReader.candidates(chunk_id, rank, text)``: the model lists the statements the chunk's public text makes; only statements that pass
  the mechanical grounding checks become ``Candidate``s. ``chunk_id`` and ``rank`` are attached AFTER the call and never reach the model
  or the cache key.

Failure handling is graceful by default and always visible. A failed call yields no analysis / no candidates (so a policy can only abstain
or fall back), and the ledger entry says WHICH failure it was:

* ``empty_response``: blank text;            * ``parse_error``: not exactly one schema-conforming JSON object;
* ``grounding_error``: a claim failed mechanical grounding (the verified claims are still used; ``accepted``/``rejected`` count them);
* ``provider_error``: the provider raised ``ProviderError`` (the client recorded the entry).

None of these is evidence. An abstention in a run with any failure entry is NOT an evidence-based abstention
(``ledger.abstention_is_evidence_based``). ``strict=True`` raises the matching exception (``EmptyResponse``, ``ParseError``,
``GroundingError``, ``ProviderError``) instead of degrading. An empty but valid result (``{"statements": []}``, or an analysis of nulls) is
``ok``: the model looked and found nothing. A repeated identical statement is dropped silently (``ok``, reason noted in ``detail``): it makes no false claim.

Subject matching stays EXACT (``Candidate.match`` is unchanged): a model that changes a name's case or punctuation fails to match, which
shows up as abstention, not as a wrong answer. Fuzzy matching is deliberately not offered.
"""

from __future__ import annotations

from typing import List, Sequence, Tuple

from ebr.llm import grounding
from ebr.llm.prompts import ANALYSE_V1, READ_V1, AttributeSpec, PromptTemplate, format_attributes
from ebr.llm.providers import CachedClient
from ebr.llm.types import NORMAL_FINISH_REASONS, EmptyResponse, GroundingError, ParseError, ProviderError
from ebr.systems.policies import Analysis, Candidate

__all__ = ["LLMAnalyzer", "LLMReader"]

BENIGN_REASONS = ("duplicate",)  # a repeat of an accepted claim: nothing false was asserted


def _reasons(reasons: Sequence[str]) -> str:
    return ",".join(sorted(set(reasons)))


def _classify_text(text: str) -> None:
    if not text.strip():
        raise EmptyResponse("EMPTY", "the provider returned blank text")


class _Role:
    def __init__(self, client: CachedClient, attributes: Sequence[AttributeSpec], strict: bool, template: PromptTemplate, temperature_milli: int,
                 what: str) -> None:
        if not attributes:
            raise ValueError(f"{what} needs a non-empty attribute vocabulary")
        self.client, self.template, self.strict, self.temperature_milli = client, template, strict, temperature_milli
        self.attributes = tuple(attributes)
        self._ids = frozenset(a.attribute_id for a in self.attributes)
        self._listing = format_attributes(self.attributes)

    def _call(self, request):
        """The completion, or ``None`` after a recorded provider failure (strict mode re-raises)."""
        try:
            return self.client.complete(request)
        except ProviderError:
            if self.strict:
                raise
            return None

    def _settle(self, completion, accepted: int, rejections: List[str]) -> None:
        """Record ok / grounding_error on the entry; raise ``GroundingError`` in strict mode."""
        failing = [r for r in rejections if r not in BENIGN_REASONS]
        detail = _reasons(rejections)
        if failing:
            self.client.ledger.set_outcome(completion.ledger_index, "grounding_error", accepted=accepted, rejected=len(rejections), detail=detail)
            if self.strict:
                raise GroundingError("UNGROUNDED", f"{len(failing)} claim(s) failed grounding: {_reasons(failing)}")
        else:
            self.client.ledger.set_outcome(completion.ledger_index, "ok", accepted=accepted, rejected=len(rejections), detail=detail)

    def _parse(self, completion):
        """The response object, or ``None`` after a recorded empty_response / parse_error (strict mode re-raises)."""
        try:
            _classify_text(completion.response.text)
            if completion.response.finish_reason not in NORMAL_FINISH_REASONS:  # cut off or refused: never trusted, even if the text happens to parse
                raise ParseError("INCOMPLETE", f"the response ended with finish reason {completion.response.finish_reason!r}")
            return grounding.parse_object(completion.response.text)
        except EmptyResponse as exc:
            self.client.ledger.set_outcome(completion.ledger_index, "empty_response", detail=exc.code)
            if self.strict:
                raise
        except ParseError as exc:
            self.client.ledger.set_outcome(completion.ledger_index, "parse_error", detail=exc.code)
            if self.strict:
                raise
        return None


class LLMAnalyzer(_Role):
    def __init__(self, client: CachedClient, attributes: Sequence[AttributeSpec], *, strict: bool = False, template: PromptTemplate = ANALYSE_V1,
                 temperature_milli: int = 0) -> None:
        super().__init__(client, attributes, strict, template, temperature_milli, "an analyser")
        self._phrase = {a.attribute_id: a.phrase for a in self.attributes}

    def analyse(self, query: str) -> Analysis:
        if not isinstance(query, str) or not query.strip():
            raise TypeError("an analyser takes the question as a non-empty string")
        request = self.template.render({"question": query, "attributes": self._listing}, temperature_milli=self.temperature_milli)
        completion = self._call(request)
        if completion is None:
            return Analysis(None, None, None)
        obj = self._parse(completion)
        if obj is None:
            return Analysis(None, None, None)
        try:
            subject, attribute, rejections = grounding.validate_analysis(obj, query, self._ids)
        except ParseError as exc:
            self.client.ledger.set_outcome(completion.ledger_index, "parse_error", detail=exc.code)
            if self.strict:
                raise
            return Analysis(None, None, None)
        accepted = int(subject is not None) + int(attribute is not None)
        self._settle(completion, accepted, rejections)
        focus = f"{subject} {self._phrase[attribute]}" if subject and attribute else None
        return Analysis(subject, attribute, focus)


class LLMReader(_Role):
    def __init__(self, client: CachedClient, attributes: Sequence[AttributeSpec], *, strict: bool = False, template: PromptTemplate = READ_V1,
                 temperature_milli: int = 0) -> None:
        super().__init__(client, attributes, strict, template, temperature_milli, "a reader")

    def candidates(self, chunk_id: str, rank: int, text: str) -> list:
        if not text.strip():
            return []
        request = self.template.render({"chunk": text, "attributes": self._listing}, temperature_milli=self.temperature_milli)
        completion = self._call(request)
        if completion is None:
            return []
        obj = self._parse(completion)
        if obj is None:
            return []
        try:
            verified, rejected = grounding.validate_statements(obj, text, self._ids)
        except ParseError as exc:
            self.client.ledger.set_outcome(completion.ledger_index, "parse_error", detail=exc.code)
            if self.strict:
                raise
            return []
        self._settle(completion, len(verified), [reason for _, reason in rejected])
        return [Candidate(chunk_id, rank, s.quote, s.subject, s.attribute, s.value) for s in verified]
