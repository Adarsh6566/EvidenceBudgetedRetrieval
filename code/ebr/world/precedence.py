"""History-chain ordering and current-fact resolution (K3).

Scope. This module orders the facts of one history chain, checks the chain against INV-W2
(M1-WORLD-MODEL-DESIGN section 7; Spec section 1.2), and resolves the fact that is current at the
reference date. It builds on the K2 ``Fact`` record and does not change K2 behaviour.

NOT in this module. The statement-level source-precedence functions ``rank`` / ``resolve`` of WM section 4
(Spec section 1.3 rules 1 to 5, the public policy text) are not implemented here. They work on evidence-unit
statements (source, ``doc_date``, ``date_precision``, ``is_latest_version``, ``effective_immediately``), need
fields outside the K2 subset, and depend on unresolved items (OD-7, OD-2, OD-9). Spec rule 1's tie handling
("equal date: continue", WM section 4) and rule 5's genuine conflict therefore have no code here.

Rules implemented, each with its source:

* A chain's facts share one ``chain_id`` equal to ``<subject>|<attribute>`` (WM section 3.2).
* ``valid_to`` is null for exactly one fact, the current one (Spec section 1.2: "exactly one link in each chain
  has valid_to: null"; WM INV-W2).
* ``supersedes`` links form a single acyclic line (WM INV-W2): one first link, each fact superseded at most once,
  every reference resolving inside the chain, no cycle, no detached link.
* The line is ordered by ``valid_from`` and ``valid_to`` of a link equals ``valid_from`` of its successor
  (WM INV-W2). With the explicit ``valid_to > valid_from`` of WM section 3.2 this makes ``valid_from`` strictly
  increase along the chain, so an equal ``valid_from`` is an error here, never a tie to be broken.
* History (more than one link) exists only for attributes whose catalogue entry allows it (WM section 3.2.1).
* At the reference date: ``valid_from <= reference_date`` for every fact and the current fact is the one with
  ``valid_to`` null (WM section 3.2: "valid_to is null iff current at the reference date").
  An ended fact must not end after the reference date, which is the same reading K2 ``validate_facts`` uses.

Specification ambiguity carried over from K2, deliberately not resolved here: whether ``valid_to`` is an exclusive
or an inclusive end. A fact with ``valid_to`` equal to the reference date is accepted when its successor starts
on that date, exactly as K2 ``validate_facts`` accepts it. No equal-date precedence rule is invented.

Everything is a pure function of its inputs: results do not depend on input order, and issue lists are sorted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Iterable, Optional, Sequence

from ebr.world import catalogue as cat
from ebr.world.schema import Fact

__all__ = [
    "SPEC_REFERENCE_DATE",
    "ISSUE_CODES",
    "HistoryIssue",
    "HistoryError",
    "check_chain",
    "order_chain",
    "resolve_current",
    "resolve_world",
]

# Spec section 1.2: the world's reference date, "today" for every question.
SPEC_REFERENCE_DATE = "2026-09-30"

# Issue codes, in the order issues are reported.
ISSUE_CODES: tuple[str, ...] = (
    "EMPTY_CHAIN",
    "DUPLICATE_FACT_ID",
    "MIXED_CHAIN_ID",
    "CHAIN_ID_INCONSISTENT",
    "SELF_SUPERSEDES",
    "DANGLING_SUPERSEDES",
    "MULTIPLE_SUCCESSORS",
    "NO_FIRST_LINK",
    "MULTIPLE_FIRST_LINKS",
    "CYCLE",
    "DETACHED_LINK",
    "NON_INCREASING_VALID_FROM",
    "OVERLAP",
    "GAP",
    "NO_CURRENT_FACT",
    "MULTIPLE_CURRENT_FACTS",
    "LAST_LINK_NOT_CURRENT",
    "HISTORY_NOT_ALLOWED",
    "FUTURE_START",
    "ENDED_AFTER_REFERENCE",
)

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class HistoryIssue:
    """One violation, located by chain and fact. ``related`` lists the other fact_ids involved."""

    code: str
    chain_id: str
    fact_id: Optional[str]
    related: tuple[str, ...]
    message: str

    def sort_key(self) -> tuple:
        return (ISSUE_CODES.index(self.code), self.chain_id, self.fact_id or "", self.related)


class HistoryError(ValueError):
    """Raised when a chain (or world) has history issues. ``issues`` holds all of them, sorted."""

    def __init__(self, issues: Sequence[HistoryIssue]) -> None:
        self.issues: tuple[HistoryIssue, ...] = tuple(sorted(issues, key=HistoryIssue.sort_key))
        first = self.issues[0]
        self.code = first.code
        self.chain_id = first.chain_id
        self.fact_id = first.fact_id
        extra = f" (+{len(self.issues) - 1} more)" if len(self.issues) > 1 else ""
        super().__init__(f"{first.code} in chain {first.chain_id!r} at {first.fact_id}: {first.message}{extra}")


def _check_reference_date(reference_date: str) -> None:
    valid = isinstance(reference_date, str) and _ISO_DATE_RE.match(reference_date) is not None
    if valid:
        try:
            date.fromisoformat(reference_date)
        except ValueError:
            valid = False
    if not valid:
        raise ValueError(f"reference_date must be an ISO calendar date YYYY-MM-DD, got {reference_date!r}")


def _history_allowed(fact: Fact) -> bool:
    spec = cat.attribute_spec(cat.PREFIX_ETYPE[fact.subject.split(":", 1)[0]], fact.attribute)
    return spec is None or spec.may_have_history


def _analyse(
    facts: Sequence[Fact], reference_date: Optional[str]
) -> tuple[list[HistoryIssue], list[Fact]]:
    """Returns (issues, the facts ordered oldest to newest along ``supersedes``; empty if no line exists)."""
    if reference_date is not None:
        _check_reference_date(reference_date)
    facts = list(facts)
    for item in facts:
        if not isinstance(item, Fact):
            raise TypeError(f"expected Fact records, got {type(item).__name__}")
    if not facts:
        return [HistoryIssue("EMPTY_CHAIN", "", None, (), "a chain has at least one fact")], []

    issues: list[HistoryIssue] = []
    # The chain is labelled by its most common chain_id (ties: the smallest), so mixed input is reported
    # deterministically against the majority.
    chain_counts: dict[str, int] = {}
    for f in facts:
        chain_counts[f.chain_id] = chain_counts.get(f.chain_id, 0) + 1
    chain_id = sorted(chain_counts, key=lambda c: (-chain_counts[c], c))[0]

    def add(code: str, fact_id: Optional[str], related: Iterable[str], message: str) -> None:
        issues.append(HistoryIssue(code, chain_id, fact_id, tuple(sorted(related)), message))

    # identity and chain_id consistency
    for f in facts:
        if f.chain_id != chain_id:
            add("MIXED_CHAIN_ID", f.fact_id, (), f"chain_id {f.chain_id!r} differs from {chain_id!r}")
        if f.chain_id != f"{f.subject}|{f.attribute}":
            add("CHAIN_ID_INCONSISTENT", f.fact_id, (), "chain_id must equal '<subject>|<attribute>'")
    id_counts: dict[str, int] = {}
    for f in facts:
        id_counts[f.fact_id] = id_counts.get(f.fact_id, 0) + 1
    for fact_id in sorted(id_counts):
        if id_counts[fact_id] > 1:
            add("DUPLICATE_FACT_ID", fact_id, (), f"{fact_id} appears {id_counts[fact_id]} times")
    if any(i.code in ("MIXED_CHAIN_ID", "DUPLICATE_FACT_ID") for i in issues):
        return issues, []  # links cannot be analysed across chains or with ambiguous identities

    by_id = {f.fact_id: f for f in facts}
    successors: dict[str, list[str]] = {}
    explained: dict[str, None] = {}
    for f in facts:
        if f.supersedes is None:
            continue
        if f.supersedes == f.fact_id:
            add("SELF_SUPERSEDES", f.fact_id, (), "a fact cannot supersede itself")
            explained[f.fact_id] = None
        elif f.supersedes not in by_id:
            add("DANGLING_SUPERSEDES", f.fact_id, (f.supersedes,), f"supersedes {f.supersedes}, which is not in the chain")
            explained[f.fact_id] = None
        else:
            successors.setdefault(f.supersedes, []).append(f.fact_id)
    for pred in sorted(successors):
        if len(successors[pred]) > 1:
            add("MULTIPLE_SUCCESSORS", pred, successors[pred], f"{pred} is superseded by {len(successors[pred])} facts")
            for succ in successors[pred]:
                explained[succ] = None

    roots = sorted(f.fact_id for f in facts if f.supersedes is None)
    if not roots:
        add("NO_FIRST_LINK", None, (), "no fact has supersedes = null")
    elif len(roots) > 1:
        for root in roots:
            add("MULTIPLE_FIRST_LINKS", root, [r for r in roots if r != root], "more than one first link")

    # walk the line from the single first link, stopping at a branch
    ordered: list[Fact] = []
    if len(roots) == 1:
        ordered = [by_id[roots[0]]]
        while len(successors.get(ordered[-1].fact_id, [])) == 1:
            ordered.append(by_id[successors[ordered[-1].fact_id][0]])
    visited = {f.fact_id: None for f in ordered}
    for f in sorted(facts, key=lambda x: x.fact_id):
        if f.fact_id in visited or f.fact_id in explained:
            continue
        seen: dict[str, None] = {}
        cursor: Optional[str] = f.fact_id
        while cursor is not None and cursor in by_id and cursor not in seen:
            seen[cursor] = None
            cursor = by_id[cursor].supersedes
        if cursor == f.fact_id:
            add("CYCLE", f.fact_id, sorted(seen), "supersedes links form a cycle")
        elif len(roots) == 1:  # with zero or several first links the successors are already accounted for
            add("DETACHED_LINK", f.fact_id, (), "not on the line from the first link")

    # temporal consistency along the line
    for earlier, later in zip(ordered, ordered[1:]):
        if later.valid_from <= earlier.valid_from:
            add("NON_INCREASING_VALID_FROM", later.fact_id, (earlier.fact_id,), "valid_from must increase along supersedes")
        if earlier.valid_to is None:
            add("OVERLAP", earlier.fact_id, (later.fact_id,), f"{earlier.fact_id} has a successor but never ends (valid_to is null)")
        elif earlier.valid_to > later.valid_from:
            add("OVERLAP", earlier.fact_id, (later.fact_id,), f"valid_to {earlier.valid_to} is after the successor's valid_from {later.valid_from}")
        elif earlier.valid_to < later.valid_from:
            add("GAP", earlier.fact_id, (later.fact_id,), f"valid_to {earlier.valid_to} is before the successor's valid_from {later.valid_from}")

    # exactly one current fact
    currents = sorted(f.fact_id for f in facts if f.valid_to is None)
    if not currents:
        add("NO_CURRENT_FACT", None, (), "no fact has valid_to = null")
    elif len(currents) > 1:
        for fact_id in currents:
            add("MULTIPLE_CURRENT_FACTS", fact_id, [c for c in currents if c != fact_id], "more than one fact has valid_to = null")
    elif len(ordered) == len(facts) and ordered[-1].valid_to is not None:
        add("LAST_LINK_NOT_CURRENT", ordered[-1].fact_id, (currents[0],), "the newest link must be the current fact")

    # history only where the catalogue allows it
    if len(facts) > 1 and not _history_allowed(facts[0]):
        second = sorted(facts, key=lambda x: (x.valid_from, x.fact_id))[1]
        add("HISTORY_NOT_ALLOWED", second.fact_id, (), f"{chain_id} may not have history (catalogue)")

    # reference-date rules
    if reference_date is not None:
        for f in sorted(facts, key=lambda x: x.fact_id):
            if f.valid_from > reference_date:
                add("FUTURE_START", f.fact_id, (), f"valid_from {f.valid_from} is after the reference date {reference_date}")
            if f.valid_to is not None and f.valid_to > reference_date:
                add("ENDED_AFTER_REFERENCE", f.fact_id, (), f"valid_to {f.valid_to} is after the reference date {reference_date}")

    complete = len(ordered) == len(facts)
    return issues, (list(ordered) if complete else [])


def check_chain(facts: Sequence[Fact], *, reference_date: Optional[str] = None) -> tuple[HistoryIssue, ...]:
    """All INV-W2 issues of one chain, sorted; empty if the chain is valid.

    ``reference_date=None`` checks the structure only; pass a date to add the reference-date rules.
    """
    issues, _ = _analyse(facts, reference_date)
    return tuple(sorted(issues, key=HistoryIssue.sort_key))


def order_chain(facts: Sequence[Fact]) -> tuple[Fact, ...]:
    """The chain's facts from oldest to newest along ``supersedes``, independent of input order.

    Raises ``HistoryError`` if the chain has any structural issue.
    """
    issues, ordered = _analyse(facts, None)
    if issues:
        raise HistoryError(issues)
    return tuple(ordered)


def resolve_current(facts: Sequence[Fact], *, reference_date: str = SPEC_REFERENCE_DATE) -> Fact:
    """The fact that is current at ``reference_date`` (the Spec section 1.2 date by default).

    Raises ``HistoryError`` (with every issue found) if the chain is not a valid history at that date.
    No tie is ever broken: two current facts are an error, not a choice.
    """
    _check_reference_date(reference_date)  # unlike check_chain, a reference date is required here
    issues, _ = _analyse(facts, reference_date)
    if issues:
        raise HistoryError(issues)
    return next(f for f in facts if f.valid_to is None)


def resolve_world(facts: Sequence[Fact], *, reference_date: str = SPEC_REFERENCE_DATE) -> dict[str, Fact]:
    """The current fact of every chain, keyed by ``chain_id`` in sorted order.

    Facts are grouped by ``chain_id``; every chain is checked and all issues are reported together.
    """
    _check_reference_date(reference_date)
    groups: dict[str, list[Fact]] = {}
    for f in facts:
        if not isinstance(f, Fact):
            raise TypeError(f"expected Fact records, got {type(f).__name__}")
        groups.setdefault(f.chain_id, []).append(f)
    all_issues: list[HistoryIssue] = []
    for chain_id in sorted(groups):
        issues, _ = _analyse(groups[chain_id], reference_date)
        all_issues.extend(issues)
    if all_issues:
        raise HistoryError(all_issues)
    return {chain_id: next(f for f in groups[chain_id] if f.valid_to is None) for chain_id in sorted(groups)}
