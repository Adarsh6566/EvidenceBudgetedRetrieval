"""K10 tests, systems layer: BM25 (questions.bm25_min), the local index, the reader, the query analyser and the five policies.

  T-L1       systems modules import nothing from the world, gold or defect packages and name no hidden path (Spec 8.3 L1);
             the stronger no-oracle tests are in test_k10_isolation.py.
  T-I1       retrieval and policy outputs are deterministic and independent of input order.
  K10-SCOPE  Behaviour of the retrieval stack. The Validation Plan has no row for it (it predates a retrieval engine), so these
             tests carry this scope id instead of borrowing an unrelated plan row.

The stack is a stdlib stand-in (BM25, trigram Dice, RRF, rule-based reader and analyser; no embedding model, no reranker, no language
model). The tests check what it does, not that it is a good retriever. Reference values are recomputed here with independent formulas.
"""

import ast
import glob
import math
import os
import re
from fractions import Fraction

import pytest

from ebr.questions import bm25_min
from ebr.systems import index as IX
from ebr.systems import policies as P

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))


def chunk(chunk_id, text, header="Page", source="docs"):
    return {"chunk_id": chunk_id, "doc_id": "d_000000000000", "source": source, "header": header, "text": text}


FRAMES = {
    "service.region": ["{subject} runs in the {value} region.", "{subject} is deployed to {value}."],
    "service.tier": ["The service tier of {subject} is {value}."],
    "policy.value_days": ["The policy {subject} lasts {value} days."],
}
LEXICON = {"region": ["deployment region", "region", "deployed"], "tier": ["service tier", "tier", "criticality"], "value_days": ["policy duration", "duration", "days"]}


def corpus():
    return [
        chunk("c_000000000001", "# Alpha\n\n- Alpha is deployed to us-east.\n\n- The service tier of Alpha is tier-1."),
        chunk("c_000000000002", "# Beta\n\n- Beta is deployed to eu-west."),
        chunk("c_000000000003", "# Gamma\n\n- The service tier of Gamma is tier-3."),
        chunk("c_000000000004", "# Retention\n\n- The policy Audit lasts 90 days."),
    ]


def systems(chunks=None, schedule=(1, 3, 7), k=3):
    index = IX.Index(chunks if chunks is not None else corpus())
    reader = P.Reader(FRAMES)
    analyzer = P.QueryAnalyzer(LEXICON, P.corpus_subjects(index, reader))
    return index, {"bm25": P.BM25Policy(index, reader, analyzer, k), "hybrid": P.HybridPolicy(index, reader, analyzer, k),
                   "suff": P.SufficiencySingleShot(index, reader, analyzer, k), "budgeted": P.BudgetedPolicy(index, reader, analyzer, schedule)}


# --------------------------------------------------------------------------- BM25


def reference_bm25(documents, query):
    docs = [(i, t.lower().split()) for i, t in documents]
    n = len(docs)
    avg = sum(len(t) for _, t in docs) / n
    out = []
    for chunk_id, toks in docs:
        score = 0.0
        for term in sorted(set(query.lower().split())):
            df = sum(1 for _, t in docs if term in t)
            tf = toks.count(term)
            if df == 0 or tf == 0:
                continue
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            score += idf * tf * 2.2 / (tf + 1.2 * (1 - 0.75 + 0.75 * len(toks) / avg))
        out.append((chunk_id, round(score * 10**12)))
    return sorted(out, key=lambda x: (-x[1], x[0]))


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_bm25_matches_an_independent_formula_and_breaks_ties_by_chunk_id():
    documents = [("c_b", "the cat sat on the mat"), ("c_a", "the dog sat"), ("c_c", "cat cat cat food"), ("c_d", "nothing here at all")]
    for query in ("cat", "the cat mat", "dog food", "unseen words"):
        assert bm25_min.rank(documents, query) == reference_bm25(documents, query)
    zero = bm25_min.rank(documents, "unseen words")
    assert [s for _, s in zero] == [0, 0, 0, 0] and [c for c, _ in zero] == ["c_a", "c_b", "c_c", "c_d"]
    assert bm25_min.rank([], "cat") == []
    assert bm25_min.rank(documents, "CAT") == bm25_min.rank(documents, "cat")
    assert all(isinstance(s, int) for _, s in bm25_min.rank(documents, "cat"))
    assert bm25_min.rank(documents[::-1], "the cat") == bm25_min.rank(documents, "the cat")


# --------------------------------------------------------------------------- index


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_index_accepts_public_chunk_records_only():
    assert len(IX.Index(corpus()).chunks) == 4
    with pytest.raises(ValueError):
        IX.Index([{**chunk("c_1", "x"), "eu_ids": ["eu:F0001:docs:0"]}])
    with pytest.raises(ValueError):
        IX.Index([{"chunk_id": "c_1", "text": "x"}])


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_text_is_normalised_so_punctuation_and_hyphens_never_hide_a_name():
    assert IX.normalise("What is the TIER of tracking-svc?") == "what is the tier of tracking svc"
    assert IX.normalise("  GET /v1/labels,  v2. ") == "get v1 labels v2"
    index = IX.Index([chunk("c_1", "# Tracking\n\n- The service tier of tracking-svc is tier-3."), chunk("c_2", "# Other\n\n- unrelated words here")])
    assert index.search("Which tier does tracking-svc have?", 1, mode="bm25")[0].chunk_id == "c_1"
    assert index.search("tier-3", 1, mode="bm25")[0].chunk_id == "c_1"


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_search_validates_arguments_and_filters_by_source():
    index = IX.Index(corpus() + [chunk("c_000000000005", "Alpha region issue", source="issues")])
    for k in (0, -1, True, 1.5, "3", None):
        with pytest.raises(ValueError):
            index.search("alpha", k)
    with pytest.raises(ValueError):
        index.search("alpha", 3, mode="dense")
    assert {index.chunk(h.chunk_id)["source"] for h in index.search("alpha region", 10, "issues")} == {"issues"}
    assert {index.chunk(h.chunk_id)["source"] for h in index.search("alpha region", 10, None)} == {"docs", "issues"}
    assert index.search("alpha", 10, "meetings") == []
    assert len(index.search("alpha", 2)) == 2 and len(index.search("alpha", 99)) == 5


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_hybrid_search_fuses_bm25_and_trigram_dice_by_exact_rrf():
    index = IX.Index(corpus())
    query = "Alpha service tier"
    hits = index.search(query, 4, mode="hybrid")
    norm = lambda t: re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
    texts = {c["chunk_id"]: norm(c["header"] + " " + c["text"]) for c in index.chunks}
    grams = lambda t: frozenset(("  " + t + "  ")[i : i + 3] for i in range(len(t) + 2))
    dice = {i: Fraction(2 * len(grams(norm(query)) & grams(t)), len(grams(norm(query))) + len(grams(t))) for i, t in texts.items()}
    lexical = [c for c, _ in reference_bm25(list(texts.items()), norm(query))]
    by_dice = sorted(texts, key=lambda c: (-dice[c], c))
    rrf = {c: Fraction(1, 60 + lexical.index(c) + 1) + Fraction(1, 60 + by_dice.index(c) + 1) for c in texts}
    expected = sorted(texts, key=lambda c: (-rrf[c], c))
    assert [h.chunk_id for h in hits] == expected and [h.rank for h in hits] == [1, 2, 3, 4]
    for h in hits:
        assert h.rrf == f"{rrf[h.chunk_id].numerator}/{rrf[h.chunk_id].denominator}"
        assert h.dice == f"{dice[h.chunk_id].numerator}/{dice[h.chunk_id].denominator}"
    assert hits[0].chunk_id == "c_000000000001"
    bm25_only = index.search(query, 4, mode="bm25")
    assert [h.chunk_id for h in bm25_only] == lexical and all(h.rrf == "0/1" for h in bm25_only)


@pytest.mark.vp("T-I1")
def test_T_I1_the_index_is_deterministic_and_independent_of_chunk_order_and_its_hash_follows_the_content():
    a, b = IX.Index(corpus()), IX.Index(list(reversed(corpus())))
    assert a.index_hash == b.index_hash and a.search("beta region", 4) == b.search("beta region", 4)
    changed = corpus()
    changed[1] = chunk("c_000000000002", "# Beta\n\n- Beta is deployed to ap-south.")
    assert IX.Index(changed).index_hash != a.index_hash


# --------------------------------------------------------------------------- reader and analyser


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_reader_extracts_subject_attribute_and_value_from_statement_lines_only():
    reader = P.Reader(FRAMES)
    text = "# Alpha\n\nLast updated: 2026-01-01\n\n- Alpha runs in the us-east region.\n\n- The service tier of Alpha is tier-1.\n\n- Something else entirely."
    found = reader.candidates("c_1", 2, text)
    assert [(c.subject, c.attribute, c.value, c.rank) for c in found] == [("Alpha", "region", "us-east", 2), ("Alpha", "tier", "tier-1", 2)]
    assert reader.candidates("c_1", 1, "Alpha runs in the us-east region.") == []
    other = reader.candidates("c_2", 1, "- Beta is deployed to eu-west.")
    assert (other[0].subject, other[0].attribute, other[0].value) == ("Beta", "region", "eu-west")
    analysis = P.Analysis("Alpha", "region", "Alpha deployment region")
    assert [c.match(analysis) for c in found] == [3, 2] and other[0].match(analysis) == 1
    assert found[0].match(P.Analysis(None, None, None)) == 0


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_analyser_finds_the_longest_name_then_the_longest_cue_phrase():
    index, reader = IX.Index(corpus()), P.Reader(FRAMES)
    assert P.corpus_subjects(index, reader) == ("Alpha", "Audit", "Beta", "Gamma")  # observed in the public corpus
    analyzer = P.QueryAnalyzer({**LEXICON, "tier_plus": ["service tier level"]}, ("Alpha", "Alpha Plus", "Beta"))
    a = analyzer.analyse("What is the SERVICE TIER of alpha plus?")
    assert (a.subject, a.attribute, a.focus) == ("Alpha Plus", "tier", "Alpha Plus service tier")
    longer = analyzer.analyse("Which service tier level does Beta have?")
    assert (longer.subject, longer.attribute) == ("Beta", "tier_plus")
    assert analyzer.analyse("What is the deployment region?") == P.Analysis(None, "region", None)
    assert analyzer.analyse("Is Betamax fast?").subject is None  # a name inside a longer word is not a match
    assert analyzer.analyse("") == P.Analysis(None, None, None)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_without_a_cue_phrase_the_analyser_falls_back_to_the_attribute_whose_cue_words_overlap_most():
    analyzer = P.QueryAnalyzer(LEXICON, ("Alpha",))
    assert analyzer.analyse("What is the criticality tier class for Alpha?").attribute == "tier"  # phrase "tier" is present
    assert analyzer.analyse("Alpha: which criticality does it have?").attribute == "tier"  # only the cue word "criticality" is present
    assert analyzer.analyse("How many regions does Alpha span?").attribute == "region"  # plural stripped: "regions" -> "region"
    assert analyzer.analyse("Alpha policy lasting?").attribute == "value_days"  # "policy" is a word of the cue phrase "policy duration"
    assert analyzer.analyse("Alpha lasting?").attribute is None  # no cue word at all
    assert analyzer.analyse("Alpha deployed duration?").attribute is None  # one cue word each for region and value_days: a tie is not resolved
    both = P.QueryAnalyzer({"a": ["alpha beta"], "b": ["alpha gamma"]}, ())
    assert both.analyse("alpha").attribute is None and both.analyse("alpha beta").attribute == "a"  # a shared word is ambiguous; a phrase decides
    tie = P.QueryAnalyzer({"a": ["x one"], "b": ["y one"]}, ())
    assert tie.analyse("one").attribute is None


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_asked_name_is_removed_before_the_attribute_is_read_so_a_name_cannot_cue_an_attribute():
    analyzer = P.QueryAnalyzer({"retention": ["data retention"], "days": ["days"]}, ("Backup Retention",))
    a = analyzer.analyse("How many days does Backup Retention last?")
    assert (a.subject, a.attribute) == ("Backup Retention", "days")
    assert P.QueryAnalyzer({"retention": ["retention"]}, ("Backup Retention",)).analyse("Tell me about Backup Retention").attribute is None
    # the name is removed once, so a second mention can still cue
    assert P.QueryAnalyzer({"retention": ["retention"]}, ("Backup Retention",)).analyse("Backup Retention and the retention").attribute == "retention"


# --------------------------------------------------------------------------- the sufficiency rule


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_sufficiency_rule_is_a_truth_table_over_the_retrieved_statements():
    analysis = P.Analysis("Alpha", "region", "Alpha deployment region")
    c = lambda subject, attribute, value, rank=1, chunk_id="c1": P.Candidate(chunk_id, rank, f"{subject} {attribute} {value}", subject, attribute, value)
    pool = lambda *cs: {(x.chunk_id, x.sentence): x for x in cs}
    verdict, chosen, reason = P.decide(analysis, pool(c("Alpha", "region", "us-east"), c("Alpha", "tier", "t1"), c("Beta", "region", "eu")))
    assert (verdict, chosen.value) == ("answer", "us-east") and "gives the asked attribute" in reason
    assert P.decide(analysis, pool(c("Alpha", "region", "us-east", chunk_id="c1"), c("Alpha", "region", "us-east", chunk_id="c2")))[0] == "answer"  # agreement
    verdict, chosen, reason = P.decide(analysis, pool(c("Alpha", "region", "us-east"), c("Alpha", "region", "eu-west", chunk_id="c2")))
    assert (verdict, chosen) == ("insufficient", None) and reason == "matching statements disagree: eu-west, us-east"
    assert P.decide(analysis, pool(c("Alpha", "tier", "t1"), c("Beta", "region", "eu")))[0] == "insufficient"
    assert P.decide(analysis, {})[0] == "insufficient"
    assert P.decide(P.Analysis(None, "region", None), pool(c("Alpha", "region", "us-east")))[0] == "unanalysable"
    assert P.decide(P.Analysis("Alpha", None, None), pool(c("Alpha", "region", "us-east")))[0] == "unanalysable"
    assert "subject is not recognised" in P.decide(P.Analysis(None, None, None), {})[2] and "attribute is not recognised" in P.decide(P.Analysis("A", None, None), {})[2]


# --------------------------------------------------------------------------- policies


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_answer_biased_single_shot_policies_answer_with_the_best_candidate_and_abstain_when_it_relates_to_nothing():
    index, s = systems()
    asked = "What is the deployment region of Gamma?"  # the corpus states Gamma's tier, not its region
    for name, policy in (("bm25-k3", s["bm25"]), ("hybrid-k3", s["hybrid"])):
        out = policy.run(asked)
        assert out.policy == name and out.query == asked and out.response_type == "answer" and out.n_ret == 1
        assert out.final_values == ("tier-3",)  # right subject, wrong attribute: a confidently wrong answer
        assert out.decisions[0]["action"] == "answer" and "matches 2 of 3" in out.decisions[0]["reason"] and out.answer_confidence_permille == 666
    nothing = s["hybrid"].run("Tell me a joke about weather.")
    assert nothing.response_type == "abstain" and "neither the asked subject nor the asked attribute" in nothing.decisions[0]["reason"]
    assert nothing.final_values == () and nothing.claims == () and nothing.answer_confidence_permille == 0
    empty_index, es = systems([chunk("c_1", "# Title\n\nno statements here")])
    assert es["bm25"].run("deployment region of Title?").decisions[0]["reason"] == "no statement could be extracted from the retrieved chunks"
    fine = s["hybrid"].run("What is the deployment region of Alpha?")
    assert fine.final_values == ("us-east",) and fine.answer_confidence_permille == 1000


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_fair_single_shot_baseline_abstains_where_the_answer_biased_ones_answer_wrongly():
    index, s = systems()
    asked = "What is the deployment region of Gamma?"
    fair = s["suff"].run(asked)
    assert fair.policy == "hybrid-k3-suff" and fair.response_type == "abstain" and fair.n_ret == 1 and fair.final_values == ()
    assert fair.decisions == ({"after_call": 1, "action": "abstain", "reason": "no retrieved statement gives the asked attribute of the asked subject"},)
    assert s["hybrid"].run(asked).response_type == "answer"  # the same query, the same evidence, a wrong answer
    good = s["suff"].run("What is the deployment region of Alpha?")
    assert good.response_type == "answer" and good.final_values == ("us-east",) and good.answer_confidence_permille == 1000 and good.cited_chunk_ids == ("c_000000000001",)
    unknown = s["suff"].run("What is the deployment region of Delta?")
    assert unknown.response_type == "abstain" and "subject is not recognised" in unknown.decisions[0]["reason"]
    assert P.SufficiencySingleShot(index, P.Reader(FRAMES), P.QueryAnalyzer(LEXICON, ("Alpha",)), 7).name == "hybrid-k7-suff"
    for bad in (0, -1, True, 1.5, "3", None):
        with pytest.raises(ValueError):
            P.SufficiencySingleShot(index, P.Reader(FRAMES), P.QueryAnalyzer(LEXICON, ()), bad)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_a_one_round_budgeted_policy_decides_exactly_like_the_fair_single_shot_baseline():
    for k in (1, 3, 7):
        index, s = systems(sibling_corpus(), (k,), k)
        for query in ("What is the deployment region of Alpha?", "What is the service tier of Beta?", "What is the deployment region of Beta?",
                      "What is the policy duration of Audit?", "What colour is Alpha?", "What is the deployment region of Delta?"):
            one, fair = s["budgeted"].run(query), s["suff"].run(query)
            assert (one.response_type, one.final_values, one.cited_chunk_ids, one.retrieved_chunk_ids, one.n_ret, one.cost_proxy) == \
                (fair.response_type, fair.final_values, fair.cited_chunk_ids, fair.retrieved_chunk_ids, fair.n_ret, fair.cost_proxy)
            assert [d["action"] for d in one.decisions] == [d["action"] for d in fair.decisions]


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_budgeted_policy_stops_early_on_sufficient_evidence_and_records_why():
    index, s = systems()
    out = s["budgeted"].run("What is the deployment region of Beta?")
    assert out.response_type == "answer" and out.final_values == ("eu-west",) and out.n_ret == 1
    assert [d["action"] for d in out.decisions] == ["answer"] and out.calls[0].k == 1 and out.analysis == P.Analysis("Beta", "region", "Beta deployment region")
    assert out.cited_chunk_ids == ("c_000000000002",) and set(out.cited_chunk_ids) <= set(out.retrieved_chunk_ids) and out.answer_confidence_permille == 1000


def sibling_corpus():
    """Two chunks of one page: the tier statement sorts first and ties with the region statement on every query token."""
    return [chunk("c_000000000001", "- The service tier of Alpha is tier-1.", header="Service Alpha"),
            chunk("c_000000000002", "- Alpha is deployed to us-east.", header="Service Alpha"),
            chunk("c_000000000003", "- The service tier of Beta is tier-2.", header="Service Beta")]


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_top1_can_be_insufficient_and_a_second_retrieval_resolves_it():
    index, s = systems(sibling_corpus())
    query = "What is the deployment region of Alpha?"
    first = index.search(query, 1)[0]
    assert first.chunk_id == "c_000000000001"  # the sibling attribute of the right subject ranks first
    out = s["budgeted"].run(query)
    assert [d["action"] for d in out.decisions] == ["retrieve_more", "answer"] and out.n_ret == 2
    assert "no retrieved statement gives the asked attribute" in out.decisions[0]["reason"]
    assert out.final_values == ("us-east",) and out.cited_chunk_ids == ("c_000000000002",) and [c.k for c in out.calls] == [1, 3]
    assert out.cost_proxy == 100 * 2 + out.tokens_read > s["budgeted"].run("What is the service tier of Beta?").cost_proxy
    assert out.unique_tokens_read < out.tokens_read  # the first round's chunk is returned again by the second
    assert s["hybrid"].run(query).final_values == ("us-east",) and s["suff"].run(query).final_values == ("us-east",)  # k = 3 reaches it in one call
    reader, analyzer = P.Reader(FRAMES), P.QueryAnalyzer(LEXICON, ("Alpha", "Beta"))
    assert P.HybridPolicy(index, reader, analyzer, 1).run(query).final_values == ("tier-1",)  # an answer-biased k = 1 answers from the sibling
    k1 = P.SufficiencySingleShot(index, reader, analyzer, 1).run(query)
    assert k1.response_type == "abstain" and k1.n_ret == 1  # the fair k = 1 baseline abstains where budgeted would have retrieved more


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_budgeted_policy_abstains_when_more_retrieval_cannot_help():
    index, s = systems()
    missing = s["budgeted"].run("What is the deployment region of Gamma?")
    assert missing.response_type == "abstain" and missing.final_values == () and missing.n_ret == 3
    assert [d["action"] for d in missing.decisions] == ["retrieve_more", "retrieve_more", "abstain"]
    assert [c.k for c in missing.calls] == [1, 3, 7] and missing.calls[2].query == "Gamma deployment region" and missing.calls[1].query == missing.query
    assert "budget is spent" in missing.decisions[-1]["reason"]
    unknown = s["budgeted"].run("What is the deployment region of Delta?")
    assert unknown.response_type == "abstain" and unknown.n_ret == 1 and unknown.decisions[0]["action"] == "abstain"
    assert "subject is not recognised" in unknown.decisions[0]["reason"]
    no_attribute = s["budgeted"].run("What colour is Alpha?")
    assert no_attribute.n_ret == 1 and "attribute is not recognised" in no_attribute.decisions[0]["reason"]


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_disagreeing_matching_statements_are_never_resolved_so_the_policies_abstain():
    chunks = corpus() + [chunk("c_000000000009", "# Alpha again\n\n- Alpha is deployed to eu-west.")]
    index, s = systems(chunks, (3, 7))
    out = s["budgeted"].run("What is the deployment region of Alpha?")
    assert out.response_type == "abstain" and "disagree: eu-west, us-east" in out.decisions[-1]["reason"]
    assert s["suff"].run("What is the deployment region of Alpha?").response_type == "abstain"
    agree = corpus() + [chunk("c_000000000009", "# Alpha again\n\n- Alpha is deployed to us-east.")]
    index2, s2 = systems(agree, (3,))
    again = s2["budgeted"].run("What is the deployment region of Alpha?")
    assert again.response_type == "answer" and again.final_values == ("us-east",)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_cost_proxy_counts_calls_and_tokens_read_and_every_output_is_traceable():
    index, s = systems()
    for policy in s.values():
        out = policy.run("What is the deployment region of Gamma?")
        tokens = sum(len(index.chunk(h.chunk_id)["text"].split()) for call in out.calls for h in call.hits)
        unique = sum(len(index.chunk(c)["text"].split()) for c in out.retrieved_chunk_ids)
        assert out.tokens_read == tokens and out.unique_tokens_read == unique <= tokens
        assert out.cost_proxy == 100 * out.n_ret + tokens and out.n_ret == len(out.calls)
        assert len(out.decisions) == (len(out.calls) if isinstance(policy, P.BudgetedPolicy) else 1)
        known = {c["chunk_id"] for c in index.chunks}
        assert set(out.retrieved_chunk_ids) <= known and set(out.cited_chunk_ids) <= set(out.retrieved_chunk_ids)
        assert all(call.hits and [h.rank for h in call.hits] == list(range(1, len(call.hits) + 1)) for call in out.calls)
        for text, citations in out.claims:
            assert any(text in index.chunk(c)["text"] for c in citations)


@pytest.mark.vp("T-I1")
def test_T_I1_policy_outputs_are_identical_across_runs_and_chunk_orders():
    query = "What is the deployment region of Beta?"
    first = {n: p.run(query) for n, p in systems()[1].items()}
    assert first == {n: p.run(query) for n, p in systems()[1].items()}
    assert first == {n: p.run(query) for n, p in systems(list(reversed(corpus())))[1].items()}


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_a_policy_takes_a_non_empty_string_and_the_budgeted_schedule_is_validated():
    index, s = systems()
    for bad in (None, 3, b"bytes", ["What is the deployment region of Beta?"], "", "   "):
        for policy in s.values():
            with pytest.raises(TypeError):
                policy.run(bad)
    reader, analyzer = P.Reader(FRAMES), P.QueryAnalyzer(LEXICON, ("Beta",))
    for bad in ((), (0,), (1, -2), (True,), (1.5,), ("3",)):
        with pytest.raises(ValueError):
            P.BudgetedPolicy(index, reader, analyzer, bad)
    assert P.BudgetedPolicy(index, reader, analyzer, (2,)).run("What is the deployment region of Beta?").n_ret == 1


# --------------------------------------------------------------------------- L1


@pytest.mark.vp("T-L1")
def test_T_L1_systems_modules_import_nothing_from_world_gold_or_defects_and_name_no_hidden_path():
    forbidden = ("ebr.world", "ebr.gold", "ebr.defects", "ebr.corpus", "ebr.render", "ebr.experiment", "ebr.inventory", "ebr.split")
    files = sorted(glob.glob(os.path.join(REPO, "code", "ebr", "systems", "*.py")))
    assert len(files) >= 3
    for path in files:
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            for name in names:
                assert not name.startswith(forbidden), (path, name)
    bm25 = open(os.path.join(REPO, "code", "ebr", "questions", "bm25_min.py"), encoding="utf-8").read()
    assert "ebr.world" not in bm25 and "ebr.gold" not in bm25


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_k10_traceability_every_test_maps_to_exactly_one_known_requirement():
    plan_text = open(os.path.join(REPO, "docs", "M1-VALIDATION-PLAN.md"), encoding="utf-8").read()
    in_plan = {"T-L1", "T-I1", "T-I12", "T-I13", "T-U6", "T-L2"}
    own_scope = {"K10-SCOPE"}  # no Validation Plan row exists for the retrieval engine and experiment runner
    for requirement in sorted(in_plan):
        assert f"| {requirement} |" in plan_text, requirement
    covered, count = set(), 0
    for path in sorted(glob.glob(os.path.join(HERE, "test_k10_*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_") and "k10_traceability" not in node.name:
                ids_ = {d.args[0].value for d in node.decorator_list
                        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "vp"}
                assert len(ids_) == 1 and ids_ <= in_plan | own_scope, (path, node.name, ids_)
                assert node.name.startswith("test_" + next(iter(ids_)).replace("-", "_") + "_"), node.name
                covered |= ids_
                count += 1
    assert covered == in_plan | own_scope and count > 0, sorted((in_plan | own_scope) - covered)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_stemming_strips_a_plural_s_only_from_longer_words_that_do_not_end_in_ss():
    assert [P._stem(t) for t in ("regions", "tiers", "days", "class", "access", "is", "us", "bus", "this", "as", "ss", "scopes", "tier")] == \
        ["region", "tier", "day", "class", "access", "is", "us", "bus", "thi", "as", "ss", "scope", "tier"]  # naive: "this" -> "thi", applied to both sides of every comparison
