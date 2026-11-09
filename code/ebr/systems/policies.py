"""Answering policies over the local index, with one common interface: ``run(query: str) -> SystemOutput``.

Every policy receives ONLY the natural-language question as a string. Policies are built from the same three public things:
the index over the snapshot's public chunks, the reader (corpus wording frames) and the query analyser (an attribute cue
lexicon and the entity names observed in the same public corpus). Nothing else reaches them: no gold, no evidence sidecar, no
chunk-to-evidence map, no per-question annotation (tests/unit/test_k10_isolation.py enforces this).

Five deterministic policies, no model call:

* ``bm25-k3`` / ``hybrid-k3``: ONE search (BM25, or BM25 + trigram Dice fused by RRF), k = 3. They answer with the best extracted
  candidate and abstain only when nothing was extracted or the best candidate shares neither the asked subject nor the asked
  attribute. These are the original answer-biased baselines.
* ``hybrid-k3-suff`` / ``hybrid-k7-suff``: the FAIR single-shot baselines. One hybrid search (k = 3, or k = 7 = the budgeted
  policy's largest round), then exactly the sufficiency rule the budgeted policy uses: answer if the retrieved statements give
  the asked attribute of the asked subject and agree, otherwise abstain. Same query, same reader, same analyser, same
  evidence interface; they differ from ``budgeted`` only in having a single retrieval call.
* ``budgeted``: rounds of growing size (default k = 1, 3, 7). After each round it applies the sufficiency rule to everything
  retrieved so far. Sufficient: answer. Insufficient with budget left: retrieve more (the last round re-queries with the
  analysed "subject attribute-phrase"). Insufficient with no budget, or when the question cannot be analysed (more retrieval
  cannot help): abstain. Disagreeing statements are never resolved (no conflict policy exists).

The analyser finds the asked SUBJECT as the longest entity name that occurs in the question (names are those observed in the
corpus), removes it, and finds the asked ATTRIBUTE from a cue lexicon: first the longest cue phrase present, then, if none is, the
attribute whose cue words overlap the question most (plural 's' stripped), provided that attribute is unique. An ambiguous or
unrecognised attribute or subject yields no analysis and the sufficiency rule cannot be met.

STAND-INS, to be read as such. There is no language model. The "reader" parses statement sentences with the corpus renderer's own
wording frames, and the analyser handles only the vocabulary of its lexicon. Results from these policies are deterministic-extraction
results, not LLM results.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Mapping, Optional, Sequence

from ebr.systems.index import Hit, Index, normalise

__all__ = ["Analysis", "QueryAnalyzer", "Candidate", "Reader", "RetrievalCall", "SystemOutput", "BM25Policy", "HybridPolicy",
           "SufficiencySingleShot", "BudgetedPolicy", "corpus_subjects", "decide", "COST_PER_CALL"]

COST_PER_CALL = 100  # placeholder for the retrieval-call price c_ret, which the Spec leaves to the frozen price table


@dataclass(frozen=True)
class Analysis:
    subject: Optional[str]
    attribute: Optional[str]
    focus: Optional[str]  # "<subject> <attribute phrase>" when both are known


@dataclass(frozen=True)
class Candidate:
    chunk_id: str
    rank: int
    sentence: str
    subject: str
    attribute: str
    value: str

    def match(self, analysis: Analysis) -> int:
        return 2 * (self.subject == analysis.subject) + (self.attribute == analysis.attribute)


class Reader:
    """Extracts statements from chunk text with the corpus wording frames: ``{"etype.attribute": [frame, ...]}``."""

    def __init__(self, frames: Mapping[str, Sequence[str]]) -> None:
        self._patterns = []
        for key in sorted(frames):
            for frame in frames[key]:
                parts = re.split(r"(\{subject\}|\{value\})", frame)
                regex = "".join(
                    "(?P<subject>.+?)" if p == "{subject}" else "(?P<value>.+?)" if p == "{value}" else re.escape(p) for p in parts
                )
                self._patterns.append((key.split(".", 1)[1], re.compile("^" + regex + "$")))

    def candidates(self, chunk_id: str, rank: int, text: str) -> list:
        found = []
        for line in text.split("\n"):
            if not line.startswith("- "):
                continue
            sentence = line[2:]
            for attribute, pattern in self._patterns:
                match = pattern.match(sentence)
                if match:
                    found.append(Candidate(chunk_id, rank, sentence, match.group("subject"), attribute, match.group("value")))
                    break
        return found


def corpus_subjects(index: Index, reader: Reader) -> tuple:
    """Entity names that occur as the subject of a statement anywhere in the public corpus (sorted, distinct)."""
    return tuple(sorted({c.subject for chunk in index.chunks for c in reader.candidates(chunk["chunk_id"], 0, chunk["text"])}))


def _stem(token: str) -> str:
    return token[:-1] if len(token) > 3 and token.endswith("s") and not token.endswith("ss") else token


class QueryAnalyzer:
    """Finds the asked subject and attribute in a question string (see the module docstring for the procedure)."""

    def __init__(self, lexicon: Mapping[str, Sequence[str]], subjects: Iterable[str]) -> None:
        self._cues = {attribute: tuple(normalise(c) for c in cues) for attribute, cues in lexicon.items()}
        self._cue_tokens = {a: frozenset(_stem(t) for c in cues for t in c.split()) for a, cues in self._cues.items()}
        self._primary = {attribute: normalise(cues[0]) for attribute, cues in lexicon.items()}
        self._subjects = sorted({s: normalise(s) for s in subjects}.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        self.lexicon = {attribute: tuple(cues) for attribute, cues in lexicon.items()}

    def analyse(self, query: str) -> Analysis:
        text = " " + normalise(query) + " "
        subject = None
        for name, norm in self._subjects:
            if norm and f" {norm} " in text:
                subject = name
                text = text.replace(f" {norm} ", " ", 1)
                break
        attribute = self._attribute(text)
        focus = f"{subject} {self._primary[attribute]}" if subject and attribute else None
        return Analysis(subject, attribute, focus)

    def _attribute(self, text: str) -> Optional[str]:
        phrase = sorted(((len(cue.split()), attribute) for attribute, cues in self._cues.items() for cue in cues if f" {cue} " in text), reverse=True)
        if phrase:
            longest = phrase[0][0]
            attributes = sorted({attribute for length, attribute in phrase if length == longest})
            return attributes[0] if len(attributes) == 1 else None
        tokens = {_stem(t) for t in text.split()}
        scores = sorted(((len(tokens & cue_tokens), attribute) for attribute, cue_tokens in self._cue_tokens.items()), reverse=True)
        if scores and scores[0][0] >= 1 and (len(scores) == 1 or scores[1][0] < scores[0][0]):
            return scores[0][1]
        return None


@dataclass(frozen=True)
class RetrievalCall:
    query: str
    k: int
    mode: str
    source: Optional[str]
    hits: tuple  # Hit


@dataclass(frozen=True)
class SystemOutput:
    """The common answer interface (Spec 9.0 output plus the trace the evaluator needs)."""

    policy: str
    query: str
    analysis: Analysis
    response_type: str  # answer | abstain
    final_values: tuple
    answer_text: str
    claims: tuple  # ((text, (chunk_id, ...)), ...)
    answer_confidence_permille: int  # Spec 9.0 asks for a float in [0, 1]; integers keep the artifacts float-free
    calls: tuple  # RetrievalCall
    decisions: tuple  # ({"after_call": i, "action": ..., "reason": ...}, ...)
    n_ret: int
    tokens_read: int
    cost_proxy: int
    unique_tokens_read: int  # tokens over DISTINCT chunks (a chunk re-returned by a later round is counted once)

    @property
    def cited_chunk_ids(self) -> tuple:
        return tuple(sorted({c for _, cites in self.claims for c in cites}))

    @property
    def retrieved_chunk_ids(self) -> tuple:
        return tuple(sorted({h.chunk_id for call in self.calls for h in call.hits}))


def _check_query(query) -> None:
    if not isinstance(query, str) or not query.strip():
        raise TypeError("a policy takes the question as a non-empty string and nothing else")


def _finish(policy: str, index: Index, query: str, analysis: Analysis, calls: list, decisions: list, chosen: Optional[Candidate], confidence: int) -> SystemOutput:
    tokens = sum(len(index.chunk(h.chunk_id)["text"].split()) for call in calls for h in call.hits)
    cost = COST_PER_CALL * len(calls) + tokens
    unique = sum(len(index.chunk(c)["text"].split()) for c in sorted({h.chunk_id for call in calls for h in call.hits}))
    if chosen is None:
        return SystemOutput(policy, query, analysis, "abstain", (), "The retrieved evidence does not answer the question.", (), 0,
                            tuple(calls), tuple(decisions), len(calls), tokens, cost, unique)
    return SystemOutput(policy, query, analysis, "answer", (chosen.value,), chosen.sentence, ((chosen.sentence, (chosen.chunk_id,)),), confidence,
                        tuple(calls), tuple(decisions), len(calls), tokens, cost, unique)


def _search(index: Index, query: str, k: int, mode: str) -> RetrievalCall:
    return RetrievalCall(query, k, mode, None, tuple(index.search(query, k, None, mode=mode)))


def _candidates(index: Index, reader: Reader, call: RetrievalCall) -> list:
    out = []
    for hit in call.hits:
        out.extend(reader.candidates(hit.chunk_id, hit.rank, index.chunk(hit.chunk_id)["text"]))
    return out


def _best(candidates: Sequence[Candidate], analysis: Analysis) -> Optional[Candidate]:
    if not candidates:
        return None
    return sorted(candidates, key=lambda c: (-c.match(analysis), c.rank, c.chunk_id, c.sentence))[0]


def decide(analysis: Analysis, seen: Mapping) -> tuple:
    """The sufficiency rule shared by ``budgeted`` and the sufficiency baselines.

    Returns ``("answer", candidate, reason)``, ``("unanalysable", None, reason)`` (the question names no recognised subject or
    attribute, so more retrieval cannot help) or ``("insufficient", None, reason)``.
    """
    if analysis.subject is None or analysis.attribute is None:
        missing = "subject" if analysis.subject is None else "attribute"
        return "unanalysable", None, f"the asked {missing} is not recognised, so further retrieval cannot establish sufficiency"
    full = [seen[key] for key in sorted(seen) if seen[key].match(analysis) == 3]
    values = sorted({c.value for c in full})
    if len(values) == 1:
        return "answer", _best(full, analysis), "a retrieved statement gives the asked attribute of the asked subject"
    if not values:
        return "insufficient", None, "no retrieved statement gives the asked attribute of the asked subject"
    return "insufficient", None, "matching statements disagree: " + ", ".join(values)


class _SingleShot:
    name = ""
    mode = ""

    def __init__(self, index: Index, reader: Reader, analyzer: QueryAnalyzer, k: int = 3) -> None:
        self.index, self.reader, self.analyzer, self.k = index, reader, analyzer, k

    def run(self, query: str) -> SystemOutput:
        _check_query(query)
        analysis = self.analyzer.analyse(query)
        call = _search(self.index, query, self.k, self.mode)
        best = _best(_candidates(self.index, self.reader, call), analysis)
        if best is None:
            decisions = [{"after_call": 1, "action": "abstain", "reason": "no statement could be extracted from the retrieved chunks"}]
        elif best.match(analysis) == 0:
            decisions = [{"after_call": 1, "action": "abstain", "reason": "the best statement shares neither the asked subject nor the asked attribute"}]
            best = None
        else:
            decisions = [{"after_call": 1, "action": "answer", "reason": f"best statement matches {best.match(analysis)} of 3 (subject 2, attribute 1)"}]
        return _finish(self.name, self.index, query, analysis, [call], decisions, best, best.match(analysis) * 1000 // 3 if best else 0)


class BM25Policy(_SingleShot):
    name = "bm25-k3"
    mode = "bm25"


class HybridPolicy(_SingleShot):
    name = "hybrid-k3"
    mode = "hybrid"


class SufficiencySingleShot:
    """One hybrid search, then the shared sufficiency rule: the fair, abstention-capable single-shot baseline."""

    def __init__(self, index: Index, reader: Reader, analyzer: QueryAnalyzer, k: int = 3) -> None:
        if isinstance(k, bool) or not isinstance(k, int) or k < 1:
            raise ValueError("k must be a positive integer")
        self.index, self.reader, self.analyzer, self.k = index, reader, analyzer, k
        self.name = f"hybrid-k{k}-suff"

    def run(self, query: str) -> SystemOutput:
        _check_query(query)
        analysis = self.analyzer.analyse(query)
        call = _search(self.index, query, self.k, "hybrid")
        seen = {(c.chunk_id, c.sentence): c for c in _candidates(self.index, self.reader, call)}
        verdict, chosen, reason = decide(analysis, seen)
        action = "answer" if verdict == "answer" else "abstain"
        return _finish(self.name, self.index, query, analysis, [call], [{"after_call": 1, "action": action, "reason": reason}], chosen,
                       1000 if chosen else 0)


class BudgetedPolicy:
    """Retrieve in rounds, stopping as soon as the retrieved statements satisfy the sufficiency criterion."""

    name = "budgeted"

    def __init__(self, index: Index, reader: Reader, analyzer: QueryAnalyzer, schedule: Sequence = (1, 3, 7)) -> None:
        if not schedule or any(isinstance(k, bool) or not isinstance(k, int) or k < 1 for k in schedule):
            raise ValueError("the schedule is a non-empty sequence of positive integers")
        self.index, self.reader, self.analyzer, self.schedule = index, reader, analyzer, tuple(schedule)

    def run(self, query: str) -> SystemOutput:
        _check_query(query)
        analysis = self.analyzer.analyse(query)
        calls, decisions = [], []
        seen: dict = {}
        for position, k in enumerate(self.schedule, start=1):
            text = analysis.focus if position == len(self.schedule) and position > 1 and analysis.focus else query
            call = _search(self.index, text, k, "hybrid")
            calls.append(call)
            for candidate in _candidates(self.index, self.reader, call):
                seen[(candidate.chunk_id, candidate.sentence)] = candidate
            verdict, chosen, reason = decide(analysis, seen)
            if verdict == "answer":
                decisions.append({"after_call": position, "action": "answer", "reason": reason})
                return _finish(self.name, self.index, query, analysis, calls, decisions, chosen, 1000)
            if verdict == "unanalysable":
                decisions.append({"after_call": position, "action": "abstain", "reason": reason})
                return _finish(self.name, self.index, query, analysis, calls, decisions, None, 0)
            if position < len(self.schedule):
                decisions.append({"after_call": position, "action": "retrieve_more", "reason": reason})
            else:
                decisions.append({"after_call": position, "action": "abstain", "reason": reason + "; the retrieval budget is spent"})
        return _finish(self.name, self.index, query, analysis, calls, decisions, None, 0)
