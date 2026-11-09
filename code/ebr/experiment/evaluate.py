"""Per-run evaluation and aggregation for the first experiment (evaluator side: it may read gold and hidden maps).

Metrics follow Spec section 9 where the deterministic subset allows it:

* correct (9.2): gold ``answer``: the system answered and its value matches the gold value after normalisation; gold ``abstain``:
  the system abstained. There is no LLM judge and no alias list (none is defined), so an entity answer is compared by display name.
* success (9.4): the three-line formula, with ``supported`` as defined next.
* supported (stand-in for 9.3): the answered value is stated by an evidence unit inside one of the CITED chunks. It tests whether
  the citation backs the claim, not whether the claim answers the question (a sibling fact can be supported and wrong, 10.5).
* evidence recall, complete coverage and precision (9.1), against the instance's own gold ``required_evidence``; they are
  undefined where E* is empty (gold abstain), as in the Spec.
* abstention precision, recall and over-abstention (9.4) and the answered share (coverage).
* cost: retrieval calls, tokens read, and the integer proxy ``100 * calls + tokens_read`` (placeholder price, see policies.py).

Rates are exact ``{"num", "den", "value"}`` objects (``value`` is a 4-decimal string by integer arithmetic), so every artifact is
float-free. Latency is not computed here: it is measured by the runner's injected clock and written to a separate file.
"""

from __future__ import annotations

from dataclasses import dataclass
from ebr.systems.policies import COST_PER_CALL
from typing import Mapping, Optional, Sequence

__all__ = ["Case", "ratio", "evaluate_run", "summarise", "GROUPS"]

GROUPS = ("clean_all", "clean_targets", "missing@s11", "missing@s23")


def ratio(num: int, den: int) -> Optional[dict]:
    """``{"num", "den", "value"}`` with the value truncated to 4 decimals, or ``None`` when the denominator is 0."""
    if den == 0:
        return None
    return {"num": num, "den": den, "value": f"{num // den}.{(num % den) * 10000 // den:04d}"}


def _norm(text) -> str:
    return " ".join(str(text).lower().split())


@dataclass(frozen=True)
class Case:
    instance_key: str
    instance_id: str
    base_qid: str
    qtype: str
    condition: str  # clean | missing@s11 | missing@s23
    split: str  # dev | heldout | unassigned
    paired_target: bool  # a clean instance of a question that also has a missing-evidence instance
    gold: object  # K6 GoldRecord
    gold_text: Optional[str]
    snapshot_key: str
    chunk_eus: Mapping  # chunk_id -> tuple of eu_ids contained in it
    eu_text: Mapping  # eu_id -> text of the value the unit asserts
    query: str = ""  # the natural-language question every policy receives
    template_id: str = ""
    text_sha256: str = ""
    asked: tuple = ("", "")  # (entity_id, attribute) the question asks about (hidden; evaluator side)
    eu_fact: Mapping = None  # eu_id -> (entity_id, attribute) the unit is about
    asked_name: str = ""  # display name of the asked entity
    subject_known: bool = False  # the asked entity is the subject of some statement in this snapshot's corpus


def evaluate_run(case: Case, output) -> dict:
    gold = case.gold
    answered = output.response_type == "answer"
    value = output.final_values[0] if output.final_values else None
    slots = [tuple(slot) for slot in gold.required_evidence[0]] if gold.required_evidence else []
    cited, retrieved = output.cited_chunk_ids, output.retrieved_chunk_ids
    cited_eus = sorted({eu for c in cited for eu in case.chunk_eus.get(c, ())})
    retrieved_eus = sorted({eu for c in retrieved for eu in case.chunk_eus.get(c, ())})
    supported = None
    if answered:
        supported = any(_norm(case.eu_text[eu]) == _norm(value) for eu in cited_eus if eu in case.eu_text)
    if gold.gold_response_type == "answer":
        correct = answered and _norm(value) == _norm(case.gold_text)
        success = correct and bool(supported)
    else:
        correct = not answered
        success = not answered
    # Question-relevant support: does a cited unit state the asked attribute of the asked entity? (Claim support above only asks
    # whether the cited text states the value; a sibling statement can support a value and still answer another question.)
    on_target = any((case.eu_fact or {}).get(eu) == tuple(case.asked) for eu in cited_eus)
    relevant = {eu for slot in slots for eu in slot}
    hit_retrieved = sum(1 for slot in slots if set(slot) & set(retrieved_eus))
    hit_cited = sum(1 for slot in slots if set(slot) & set(cited_eus))
    relevant_chunks = sum(1 for c in retrieved if set(case.chunk_eus.get(c, ())) & relevant)
    return {
        "run_id": f"{case.instance_id}:{output.policy}", "instance_id": case.instance_id, "instance_key": case.instance_key,
        "base_qid": case.base_qid, "qtype": case.qtype, "policy": output.policy, "condition": case.condition, "split": case.split,
        "paired_target": case.paired_target, "snapshot_key": case.snapshot_key, "gold_type": gold.gold_response_type,
        "gold_values": list(gold.gold_values), "response_type": output.response_type, "final_values": list(output.final_values),
        "answered": answered, "correct": bool(correct), "success": bool(success), "supported": supported,
        "wrong_answer": bool(answered and not (gold.gold_response_type == "answer" and correct)),
        "retrieved_chunk_ids": list(retrieved), "cited_chunk_ids": list(cited), "retrieved_eu_ids": retrieved_eus, "cited_eu_ids": cited_eus,
        "gold_slots": len(slots), "slots_hit_retrieved": hit_retrieved, "slots_hit_cited": hit_cited,
        "coverage_ev": bool(slots) and hit_retrieved == len(slots), "cited_gold_evidence": bool(slots) and hit_cited == len(slots),
        "retrieved_chunks": len(retrieved), "relevant_chunks": relevant_chunks,
        "top1_hit_gold_evidence": bool(slots) and bool(output.calls) and all(set(slot) & set(case.chunk_eus.get(output.calls[0].hits[0].chunk_id, ())) for slot in slots),
        "resolved_by_more_retrieval": bool(success and gold.gold_response_type == "answer" and output.n_ret > 1),
        "abstained_after_more_retrieval": bool(not answered and gold.gold_response_type == "abstain" and output.n_ret > 1),
        "query": case.query, "template_id": case.template_id, "off_target_answer": bool(answered and not on_target),
        "analysis_attribute_ok": output.analysis.attribute == case.asked[1], "analysis_subject_ok": output.analysis.subject == case.asked_name,
        "subject_known": bool(case.subject_known),
        "n_ret": output.n_ret, "tokens_read": output.tokens_read, "cost_proxy": output.cost_proxy,
        "unique_tokens_read": output.unique_tokens_read, "cost_proxy_dedup": COST_PER_CALL * output.n_ret + output.unique_tokens_read,
    }


def _aggregate(rows: Sequence[dict]) -> dict:
    n = len(rows)
    answered = [r for r in rows if r["answered"]]
    gold_answer = [r for r in rows if r["gold_type"] == "answer"]
    gold_abstain = [r for r in rows if r["gold_type"] == "abstain"]
    with_evidence = [r for r in rows if r["gold_slots"] > 0]
    s = sum
    return {
        "n": n, "gold_answer": len(gold_answer), "gold_abstain": len(gold_abstain),
        "task_success": ratio(s(r["success"] for r in rows), n),
        "answer_coverage": ratio(len(answered), n),
        "selective_accuracy": ratio(s(r["success"] for r in answered), len(answered)),
        "correct_on_gold_answer": ratio(s(r["correct"] for r in gold_answer), len(gold_answer)),
        "wrong_answer_rate": ratio(s(r["wrong_answer"] for r in rows), n),
        "answered_when_gold_abstain": ratio(s(r["answered"] for r in gold_abstain), len(gold_abstain)),
        "unsupported_answer_rate": ratio(s(not r["supported"] for r in answered), len(answered)),
        "off_target_answer_rate": ratio(s(r["off_target_answer"] for r in answered), len(answered)),
        "analysis_attribute_accuracy": ratio(s(r["analysis_attribute_ok"] for r in rows), n),
        "analysis_subject_accuracy_when_known": ratio(s(r["analysis_subject_ok"] for r in rows if r["subject_known"]), len([r for r in rows if r["subject_known"]])),
        "abstention_precision": ratio(s(r["gold_type"] == "abstain" for r in rows if not r["answered"]), n - len(answered)),
        "abstention_recall": ratio(s(not r["answered"] for r in gold_abstain), len(gold_abstain)),
        "over_abstention": ratio(s(not r["answered"] for r in gold_answer), len(gold_answer)),
        "evidence_recall": ratio(s(r["slots_hit_retrieved"] for r in with_evidence), s(r["gold_slots"] for r in with_evidence)),
        "evidence_coverage": ratio(s(r["coverage_ev"] for r in with_evidence), len(with_evidence)),
        "evidence_precision_with_gold_evidence": ratio(s(r["relevant_chunks"] for r in with_evidence), s(r["retrieved_chunks"] for r in with_evidence)),
        "evidence_precision_no_gold_evidence": ratio(s(r["relevant_chunks"] for r in rows if r["gold_slots"] == 0), s(r["retrieved_chunks"] for r in rows if r["gold_slots"] == 0)),
        "answers_citing_all_gold_evidence": ratio(s(r["cited_gold_evidence"] for r in answered if r["gold_slots"] > 0), len([r for r in answered if r["gold_slots"] > 0])),
        "mean_retrieval_calls": ratio(s(r["n_ret"] for r in rows), n),
        "mean_tokens_read": ratio(s(r["tokens_read"] for r in rows), n),
        "mean_cost_proxy": ratio(s(r["cost_proxy"] for r in rows), n),
        "mean_cost_proxy_dedup": ratio(s(r["cost_proxy_dedup"] for r in rows), n),
        "max_cost_proxy": max((r["cost_proxy"] for r in rows), default=0),
        "top1_hit_gold_evidence": ratio(s(r["top1_hit_gold_evidence"] for r in with_evidence), len(with_evidence)),
        "gold_answer_resolved_by_more_retrieval": s(r["resolved_by_more_retrieval"] for r in rows),
        "gold_abstain_after_more_retrieval": s(r["abstained_after_more_retrieval"] for r in rows),
        "retrieval_calls_histogram": {str(c): s(1 for r in rows if r["n_ret"] == c) for c in sorted({r["n_ret"] for r in rows})},
    }


def _members(group: str, row: dict) -> bool:
    if group == "clean_all":
        return row["condition"] == "clean"
    if group == "clean_targets":
        return row["condition"] == "clean" and row["paired_target"]
    return row["condition"] == group


def summarise(rows: Sequence[dict], policies: Sequence[str]) -> dict:
    """Aggregates per policy and group; clean and missing-evidence rows are never pooled. Also by split and by question type."""
    out: dict = {}
    for policy in policies:
        mine = [r for r in rows if r["policy"] == policy]
        out[policy] = {}
        for group in GROUPS:
            members = [r for r in mine if _members(group, r)]
            if not members:
                continue
            entry = _aggregate(members)
            entry["by_split"] = {sp: _aggregate([r for r in members if r["split"] == sp]) for sp in sorted({r["split"] for r in members})}
            entry["by_qtype"] = {qt: _aggregate([r for r in members if r["qtype"] == qt]) for qt in sorted({r["qtype"] for r in members})}
            out[policy][group] = entry
    return out
