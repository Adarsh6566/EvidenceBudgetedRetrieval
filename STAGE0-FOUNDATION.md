# Stage 0 — Project Foundation Document

**Status:** Stage 0 draft. No implementation. No final architecture chosen.
**Date:** 2026-10-27

This document fixes the research question, vocabulary, metrics, baselines and benchmark design before any code is written. Later stages may refine it; changes to the primary endpoint (§9.6) after results are seen must be recorded as deviations.

---

## 1. Project name

**Evidence-Budgeted Enterprise Retrieval**

Working subtitle: *Knowing when to search, when to answer, and when to abstain in multi-source enterprise question answering.*

## 2. Problem statement

Enterprise question-answering systems retrieve from heterogeneous sources — documentation, issue trackers, meeting transcripts, API specifications, structured databases — and generate answers from what they retrieve. Retrieving *relevant* text is not the same as retrieving *all the evidence the answer requires*. The needed evidence may be missing, outdated, contradicted by another source, or spread across several sources, none of which is sufficient alone.

Systems respond to this in two ways, both unsatisfactory:

- **Single-shot retrieval** is cheap and fast but stops before it has enough evidence, and answers anyway.
- **Iterative agentic retrieval** gathers more evidence but has no principled stopping rule. It spends tokens and latency on questions it could already answer, and keeps searching on questions that cannot be answered — then often answers them regardless.

Neither treats *evidence sufficiency* as an explicit quantity to estimate and act on. The project asks whether a policy that does — choosing at each step between **retrieve more**, **answer**, and **abstain** under a cost and latency budget — achieves a better quality–cost–latency trade-off without increasing unsupported answers.

## 3. Motivation

- In enterprise settings a confident wrong answer (for example, a deprecated API parameter, a superseded policy, a decision reversed in a later meeting) is often worse than "I could not find enough evidence."
- Real enterprise corpora are *structurally* imperfect: versions coexist, sources disagree, and some questions have no answer in the corpus at all. These are the normal operating conditions, not edge cases.
- Inference cost and latency are first-class constraints in production. A method that gains two points of accuracy at four times the cost is not obviously better; the comparison must be made on a frontier, not a single number.
- Adaptive retrieval methods exist (§13), but they are mostly evaluated on public multi-hop QA with answer accuracy as the headline metric. **The interaction between stopping decisions, abstention, evidence defects and cost is under-examined**, and that interaction is where deployed systems fail.
- A synthetic benchmark with *planted* evidence lets us know the required evidence set for every question and manipulate evidence defects as independent experimental factors — something benchmarks built from naturally occurring documents cannot do.

## 4. Central research question

> **On multi-source enterprise questions with controlled evidence defects (missing, outdated, irrelevant, conflicting), does a retrieval policy that explicitly estimates evidence sufficiency and chooses between retrieving, answering and abstaining achieve a Pareto-better trade-off between answer quality and cost/latency than hybrid single-shot retrieval and iterative agentic retrieval — at an unsupported-answer rate no higher than the best baseline?**

## 5. Secondary research questions

1. **Sufficiency estimation.** How well can a system estimate, from what it has retrieved so far, whether the required evidence set is covered? Is the estimate calibrated, and does calibration differ by defect type?
2. **Stopping behaviour.** Where does iterative agentic retrieval waste budget — on already-answerable questions (over-retrieval) or on unanswerable ones (futile retrieval)? How much of the evidence-aware policy's gain, if any, comes from each?
3. **Defect sensitivity.** How does each system degrade as each defect's intensity increases, one factor at a time? Are some defects (for example, outdated evidence) nearly invisible to all systems?
4. **Abstention quality.** Can a system abstain on unanswerable questions without also abstaining on answerable-but-hard ones? How does this trade off against coverage?
5. **Conflict handling.** When sources disagree, does a system detect the conflict, resolve it correctly using recency or authority signals when the corpus supports that, and surface it when it does not?
6. **Source heterogeneity.** Do questions requiring structured data (SQL tables) or cross-source joins behave differently from text-only questions?
7. **Robustness of conclusions.** Do the system rankings hold across at least two generator LLMs and two retrieval backbones, or are they artefacts of one configuration?

## 6. Hypotheses

Each hypothesis is stated so that it can fail. "Matched" means compared at equal mean cost, or reported as a frontier.

| ID | Hypothesis | Falsified if |
|---|---|---|
| **H1** | The evidence-aware policy's quality–cost frontier dominates both baselines' frontiers over a meaningful cost range. | Either baseline's frontier is at or above the policy's frontier across the whole tested cost range (within confidence intervals). |
| **H2** | The evidence-aware policy's unsupported-answer rate is no higher than the best baseline's at matched cost. | Its unsupported-answer rate is significantly higher than the best baseline at any matched cost point. |
| **H3** | Iterative agentic retrieval spends a large share of its extra cost on questions that single-shot retrieval already answered correctly, or on unanswerable questions. | Most of the agent's extra cost goes to questions where it converts a wrong single-shot answer into a correct one. |
| **H4** | Outdated and conflicting evidence cause larger increases in unsupported answers than missing or irrelevant evidence, for all systems. | Unsupported-answer increases are similar across defect types at matched intensity. |
| **H5** | Abstention driven by an explicit sufficiency estimate beats abstention driven by generator confidence alone (on AURC, §9.4). | Confidence-only abstention matches or beats it. |
| **H6** | The evidence-aware policy's advantage is largest on questions whose required evidence spans multiple sources. | The advantage is the same or larger on single-source questions. |

H1 and H2 together are the primary claim. H3–H6 explain *why* the result holds or fails.

## 7. Key concepts (condensed)

- **Hybrid retrieval.** Combine lexical retrieval (BM25) with dense embedding retrieval, fuse the ranked lists (typically Reciprocal Rank Fusion), and optionally rerank with a cross-encoder.
- **Iterative / agentic retrieval.** An LLM interleaves reasoning with retrieval calls (ReAct-style), issuing new queries based on what it has read, until it decides to answer or hits a step limit.
- **Adaptive retrieval.** Deciding *whether* and *when* to retrieve, rather than always retrieving a fixed amount.
- **Selective prediction.** A model may decline to answer; it is evaluated on accuracy over the questions it answers (risk) against the fraction it answers (coverage).
- **Attribution / citation support.** Whether each claim in an answer is entailed by the cited evidence, judged by an NLI model or an LLM judge.

## 8. Definitions

These terms have exact meanings throughout the project.

### 8.1 Corpus and evidence

- **Source.** One of the five corpus types: `docs`, `issues`, `meetings`, `api_specs`, `db` (structured tables).
- **Document.** One retrievable record in a source: a doc page, an issue with its comments, a meeting transcript, an API spec version, or a table.
- **Evidence unit (EU).** The smallest piece of a document that states one fact relevant to answering a question: a passage span, an issue comment, a transcript turn, a spec field, or a table row/cell set. Each EU has an ID, a source, a timestamp, an authority level, and the fact it asserts.
- **Required evidence set, E\*(q).** The minimal set of EUs that together entail the gold answer to question *q*. A question may have several alternative minimal sets; E\*(q) is then a set of sets, and coverage of *any one* counts.
- **Retrieved evidence, R_t(q).** The EUs contained in what the system has retrieved by step *t*. Document-level retrieval is mapped to EUs by span overlap.

### 8.2 Sufficiency and answerability

- **Sufficient.** R_t(q) contains at least one complete set in E\*(q), and does not also contain an *unresolved* conflicting EU (§8.3).
- **Answerable.** E\*(q) is non-empty in the corpus as presented to the system. A question becomes **unanswerable** when a defect removes every complete set.
- **Sufficiency estimate, ŝ_t(q).** A system's own score, in [0, 1], for whether its current evidence is sufficient. Only the evidence-aware policy produces this explicitly; for baselines we may derive a proxy for analysis.

### 8.3 Evidence defects

Defects are applied to a clean corpus as controlled, independent factors (§11.3).

| Defect | Definition | Effect on gold |
|---|---|---|
| **Missing** | One or more EUs in E\*(q) are removed from the corpus. | If every minimal set loses an EU, the gold label becomes *abstain*. |
| **Outdated** | A superseded version of an EU is present (older timestamp, earlier spec version, reversed meeting decision). The current EU may or may not also be present. | Gold answer follows the current EU; if only the outdated one remains, gold is *abstain* or *answer with staleness caveat* (fixed per question in the benchmark). |
| **Irrelevant (distractor)** | Documents that are lexically or semantically similar to the question but assert nothing in E\*(q), including near-miss entities (a similarly named service, a different product version). | No change. |
| **Conflicting** | An EU of comparable recency and authority that contradicts an EU in E\*(q). | If the corpus contains a resolution signal (authority, explicit supersession), gold follows it. Otherwise gold is *report the conflict*. |

### 8.4 Answers, claims and support

- **Response type.** Every system response is exactly one of: `answer`, `abstain`, or `answer_with_conflict` (an answer that explicitly reports disagreement between sources).
- **Claim.** An atomic factual assertion in an answer, produced by claim decomposition (§9.3).
- **Supported claim.** A claim entailed by at least one EU the system cited.
- **Unsupported answer.** An `answer` response containing at least one claim that is not entailed by its citations *or* that contradicts the gold answer. This is the safety metric the project must not worsen.
- **Correct abstention.** `abstain` on a question whose gold label is *abstain*. **Over-abstention** is `abstain` on an answerable question.

### 8.5 Budget and cost

- **Cost.** Measured per question in three currencies, all logged:
  - LLM input and output tokens (converted to USD at a fixed, recorded price table so that results stay comparable over time),
  - retrieval calls (count, and wall-clock time),
  - total wall-clock latency from question to final response.
- **Budget, B.** An upper limit on one of those currencies (primarily USD-equivalent cost per question, secondarily latency). A system is run at several budgets to trace a frontier.
- **Matched cost.** Two systems compared at the same mean cost per question, interpolating along each frontier.

## 9. Evaluation metrics

### 9.1 Retrieval

| Metric | Definition |
|---|---|
| **Evidence recall** | |R(q) ∩ E\*(q)| / |E\*(q)|, using the best-covered minimal set. Reported at the final step and as a curve over steps. |
| **Complete coverage** | Fraction of answerable questions where R(q) fully contains some minimal set in E\*(q). The main retrieval metric. |
| **Evidence precision** | Fraction of retrieved EUs that belong to any set in E\*(q). Low precision signals distractor susceptibility. |
| **Defect exposure** | Fraction of questions where the system retrieved an outdated or conflicting EU, and whether its answer relied on it. |

### 9.2 Answer quality

- **Correctness.** Graded against the gold answer by an LLM judge with a fixed rubric (correct / partially correct / incorrect), plus exact match or numeric tolerance where the answer is a value. The judge is validated against human labels on a stratified sample (target agreement ≥ 0.8 Cohen's κ before use).
- **Response-type accuracy.** Whether the system chose the right response type (`answer` / `abstain` / `answer_with_conflict`).

### 9.3 Citation support

Following the ALCE style of evaluation:

- **Citation recall.** Fraction of claims supported by their cited EUs.
- **Citation precision.** Fraction of citations that contribute support to at least one claim.
- **Unsupported-answer rate.** Fraction of `answer` responses that are unsupported (§8.4). **This is the guardrail metric for H2.**

Claims are extracted by an LLM decomposition step; support is judged by an NLI model and an LLM judge. Disagreements between the two are logged and sampled for human review.

### 9.4 Abstention

- **Coverage.** Fraction of questions answered.
- **Selective accuracy.** Accuracy over answered questions.
- **Risk–coverage curve and AURC.** Sweep the system's abstention threshold; area under the risk–coverage curve, lower is better. Requires a continuous abstention score.
- **Abstention precision / recall** on gold-*abstain* questions, and the **over-abstention rate** on answerable questions.

### 9.5 Cost and latency

Mean and 95th-percentile cost (USD-equivalent), tokens, retrieval calls, and wall-clock latency per question. Latency is measured on fixed hardware with fixed API concurrency, and reported both with and without LLM API time so that provider variance can be separated out.

### 9.6 Primary endpoint

> **Quality–cost frontier.** Plot correctness (y) against mean cost per question (x), one curve per system, with each system run at several budget settings. The primary comparison is the area between the evidence-aware policy's frontier and the best baseline's frontier over the shared cost range, with 95% bootstrap confidence intervals resampled over questions.
>
> **Guardrail.** At every matched cost point, the evidence-aware policy's unsupported-answer rate must not exceed the best baseline's (one-sided test, pre-registered margin of 1 percentage point).

A system that wins on the frontier but fails the guardrail does not support the central claim.

## 10. Systems compared

### 10.1 Reference points (not competitors)

| ID | System | Purpose |
|---|---|---|
| **R0** | Closed-book LLM, no retrieval | Measures what the generator "knows" without the corpus; should be near zero on a fictional corpus, which checks for leakage. |
| **R1** | Oracle evidence: the generator is given exactly one set from E\*(q) | Upper bound on correctness given perfect retrieval; isolates generator errors. |
| **R2** | Oracle evidence plus all defect documents for that question | Shows how much defects hurt even with perfect retrieval. |

### 10.2 Baselines

| ID | System | Notes |
|---|---|---|
| **B1** | **Hybrid single-shot retrieval.** BM25 + dense retrieval, RRF fusion, cross-encoder rerank, top-*k* passages to the generator. | *k* is swept (e.g. 3, 5, 10, 20) to give B1 its own cost frontier. Structured data is reached via a text-to-SQL tool or a table-to-text index, decided in Stage 1. |
| **B1-A** | B1 with confidence-based abstention (generator self-reported confidence or token log-probability threshold). | Prevents the comparison from being "abstention vs no abstention". |
| **B2** | **Iterative agentic retrieval.** ReAct-style agent with the same retrieval tools as B1, a fixed step limit, and no explicit sufficiency estimate. | Step limit swept (e.g. 2, 4, 8) for its frontier. The prompt allows abstention, so B2 has a fair chance to abstain. |
| **B2-A** | B2 with the same confidence-based abstention as B1-A. | |
| **B3** | **A published adaptive-retrieval method** re-implemented on our tools (candidate: an Adaptive-RAG-style query-complexity router, or a FLARE/DRAGIN-style uncertainty-triggered retriever). | Chosen in Stage 1. Ensures the comparison includes prior adaptive work, not only naive baselines. |

All systems share the same corpus, indexes, embedding model, reranker, generator LLM, and decoding settings. Only the control logic differs.

### 10.3 The evidence-aware policy (design space, not yet a design)

At each step the policy observes the question, the evidence gathered so far, and the budget left, and chooses `retrieve(query, source)`, `answer`, or `abstain`. Candidate components, to be narrowed in Stage 1:

- **Evidence-need decomposition.** Turn the question into an explicit checklist of facts needed (an "evidence plan"), and track which items are covered, contradicted, or stale.
- **Sufficiency estimator.** Produce ŝ_t from the checklist state: an LLM judgment, a trained lightweight classifier over retrieval and checklist features, or both. Must be calibrated on a held-out split.
- **Defect checks.** Compare timestamps and versions of EUs on the same fact; flag contradictions between EUs; prefer higher-authority sources when the corpus defines authority.
- **Stopping rule.** Answer when ŝ_t ≥ τ_answer; abstain when ŝ_t is low *and* the expected gain from more retrieval is small for the remaining budget; otherwise retrieve, targeting the uncovered checklist items and the sources most likely to hold them.
- **Budget awareness.** The thresholds τ and the per-step value-of-retrieval estimate depend on the remaining budget, which is what traces the policy's frontier.

The first version should be the simplest version that can test H1: a prompted checklist plus fixed thresholds. Learned components come only if the simple version shows signal.

## 11. Benchmark design

### 11.1 Why synthetic, and the risks it carries

Public multi-hop QA benchmarks do not have enterprise source types, labelled required evidence sets across heterogeneous sources, or controllable defects. Real enterprise corpora are not shareable, which breaks reproducibility. We therefore generate a **fictional organisation** with a consistent world model and render it into the five source types.

Risks, and how they are reduced:

| Risk | Mitigation |
|---|---|
| Generated text is unrealistically clean or uniform | Multiple writing styles per source; noise (typos, partial transcripts, stale links); a human realism review of a sample. |
| The generator LLM already "knows" the facts | Fictional entities and values; R0 (closed-book) must score near zero. |
| The same LLM family writes the corpus and answers questions | Use a different model family for corpus generation than for the systems under test; check rankings with a second generator (RQ7). |
| Questions are answerable by shortcuts | Adversarial filtering: drop questions that B1 with *k*=1 answers correctly when E\*(q) needs more than one EU. |
| Conclusions don't transfer to real data | A small external validation set from public multi-source data (e.g. an open-source project's docs, issues and API specs) with hand-labelled evidence, used only for sanity checks. |

### 11.2 Generation pipeline

1. **World model.** A structured, version-controlled specification of the fictional organisation: teams, services, APIs and their versions, policies, incidents, decisions, people (fictional), and a timeline. This is the single source of truth.
2. **Facts with history.** Each fact has a value over time (for example, "rate limit of service X: 100 rps until 2026-03, then 250 rps"), an owning source, and an authority level.
3. **Rendering.** Each source renders facts in its own form: doc pages, issue threads, meeting transcripts with decisions, OpenAPI specs per version, and SQL tables. Every rendered fact is tagged with its EU ID — this is what makes E\*(q) exact.
4. **Question generation.** Templates and LLM-assisted paraphrase over the world model, by type (§11.4). The gold answer and E\*(q) are computed from the world model, not from the generated text.
5. **Validation.** Automatic check that each EU's rendered text actually states its fact (NLI); human review of a stratified sample of questions, answers and evidence sets.
6. **Freezing.** The clean corpus, questions and gold labels are versioned and hashed. Defects are applied by a deterministic, seeded transform on top, never by editing the clean corpus.

### 11.3 Defect injection as experimental factors

Each defect is a transform `defect(corpus, questions, intensity, seed) → corpus', gold'`, with intensity in a small set of levels (e.g. 0%, 10%, 25%, 50% of eligible questions affected). The main experiment grid:

- **Clean** (no defects): baseline condition.
- **One factor at a time:** each defect alone, at each intensity — answers RQ3 and H4.
- **Mixed:** all defects at a moderate intensity together — the "realistic" condition for the headline frontier.

Defects are applied *per question* where possible (removing or adding EUs tied to that question), so the same question can be compared clean versus defective — a paired design that reduces variance.

### 11.4 Question taxonomy

| Type | Example shape | Sources |
|---|---|---|
| Single-fact lookup | "What is the default timeout for endpoint Y?" | 1 |
| Multi-hop, same source | "Which team owns the service that calls endpoint Y?" | 1 |
| Multi-hop, cross-source | "Was the bug reported in issue Z fixed in the API version that the migration meeting agreed to ship?" | 2–3 |
| Temporal | "What was the rate limit before the March change?" | 1–2 |
| Aggregation over structured data | "How many P1 incidents involved service X last quarter?" | `db` (+ text) |
| Comparison | "Which of services A and B has the stricter retention policy?" | 2+ |
| Unanswerable by construction | Asks about a fact the world model never defines | — |

Target size for the first frozen benchmark: about 1,000–1,500 questions, balanced across types, with a fixed dev/test split (and a separate calibration split for any learned thresholds). Size is chosen so that the bootstrap confidence intervals on the primary endpoint are narrow enough to detect a frontier difference of a few points; this will be checked with a power estimate on pilot data in Stage 1.

## 12. Experimental protocol (summary)

- **Factors:** system × budget setting × defect condition × seed (× generator LLM for RQ7).
- **Controls held fixed:** corpus version, indexes, embedding and reranker models, generator model and decoding, price table, hardware and concurrency.
- **Repeats:** at least three seeds for stochastic components (sampling, defect injection); temperature 0 where the API allows it, with the remaining non-determinism measured.
- **Logging:** every retrieval call, every LLM call (prompt, response, token counts, latency), and every policy decision is logged per question, so that every metric is recomputable offline from logs.
- **Statistics:** paired bootstrap over questions for all differences; Holm correction across the secondary hypotheses.
- **Pre-registration:** the primary endpoint, guardrail margin, and test split are fixed before running the test set. The test split is run once per final system configuration.

## 13. Research landscape

Areas this project builds on. Specific papers and claims are to be verified and expanded in a dedicated literature review in Stage 1.

- **Retrieval-augmented generation and hybrid retrieval:** BM25, dense retrievers, Reciprocal Rank Fusion, cross-encoder reranking.
- **Iterative and agentic retrieval:** ReAct; IRCoT (interleaving retrieval with chain-of-thought); Search-R1-style RL-trained search agents.
- **Adaptive and self-reflective retrieval:** FLARE and DRAGIN (retrieve when generation is uncertain); Self-RAG (learned reflection tokens for retrieving and critiquing); Corrective RAG (evaluate retrieved evidence and correct course); Adaptive-RAG (route by predicted query complexity).
- **Attribution and citation evaluation:** ALCE; RAGAS-style faithfulness metrics; NLI-based attribution checks.
- **Robustness to noisy, missing and conflicting context:** benchmarks testing noise robustness, negative rejection and counterfactual robustness (e.g. RGB); knowledge-conflict and contradiction benchmarks; time-sensitive QA (e.g. FreshQA).
- **Selective prediction and abstention:** risk–coverage evaluation; LLM abstention and "I don't know" calibration.
- **Multi-hop QA benchmarks:** HotpotQA, 2WikiMultiHopQA, MuSiQue, FRAMES — useful as design references and sanity checks, not as the main benchmark.

**The gap this project targets:** prior adaptive methods mostly decide *whether to retrieve* and are scored on accuracy; this project evaluates *when to stop and whether to abstain* as a budgeted decision, jointly on quality, support, cost and latency, under controlled evidence defects with exact required-evidence labels.

## 14. Known limitations

- A synthetic corpus, however carefully generated, will not reproduce every property of real enterprise data. External validity rests on the small real-data validation set and is a stated limitation, not a solved problem.
- LLM judges introduce their own errors; they are validated against human labels but not eliminated.
- API-based LLM cost and latency drift over time; the fixed price table makes cost comparable, but latency results are tied to the measurement period.
- E\*(q) is exact for the world model, but systems can sometimes answer correctly from evidence the labelling did not anticipate (for example, a restated fact in another document). Rendering must tag every restatement; residual cases are logged and reviewed.
- Results are conditional on the generator LLMs used; RQ7 tests this only partially.

## 15. Open questions

- Should the evidence unit be a passage span or a "fact" independent of wording? (Affects how restatements are counted.)
- How should structured data be retrieved — text-to-SQL as a tool, or tables rendered as text into the same index? This may change which system wins on aggregation questions.
- What is the right response when outdated evidence is the only evidence: abstain, or answer with a staleness caveat? It must be fixed per question type before labelling.
- Should "report the conflict" be a separate response type, or an answer that cites both sides? (Current draft: separate type, `answer_with_conflict`.)
- Is a learned sufficiency estimator worth its complexity, or does a prompted checklist capture most of the gain?
- Which single budget currency should the frontier use as its x-axis — USD-equivalent cost or latency — with the other as a secondary plot?

## 16. Proposed Stage 1 objective

Stage 1 turns this foundation into a buildable design:

1. Specify the world-model schema and the five renderers, and generate a **pilot corpus** (~100 questions) end to end.
2. Specify the defect transforms precisely, with worked examples of each defect on one question.
3. Fix the baseline implementations (B1, B2, and the B3 choice) and the shared retrieval stack.
4. Specify the logging schema and the offline metric computation.
5. Validate the LLM judge and claim decomposer against human labels on the pilot.
6. Run all baselines on the pilot to check that the metrics move as expected (sanity checks, not results) and to estimate the benchmark size needed.

**Exit criteria:** the pilot corpus passes validation; R0 scores near zero and R1 scores high; each defect measurably changes at least one baseline metric; judge agreement meets the target.

## 17. What we explicitly should NOT build yet

- The evidence-aware policy itself, beyond a sketch — baselines and the benchmark come first, or the comparison is built around the policy.
- Any learned or fine-tuned component (sufficiency classifier, RL-trained agent).
- A large corpus — the pilot must prove the pipeline first.
- A user interface, serving infrastructure, or production-grade connectors to real enterprise tools.
- Multi-turn conversation, access control, or personalisation — all out of scope for this project.

## 18. Scope boundaries

**In scope:** single-turn questions; five source types in one fictional organisation; English only; text and tabular data; off-the-shelf retrievers, rerankers and LLMs; cost and latency of the QA pipeline itself.

**Out of scope:** model training beyond small calibration components; images, diagrams and code execution; access control and permissions-aware retrieval; real customer data; index build cost (reported once, not part of per-question cost); multilingual corpora.

---

## What to learn before Stage 1

### Tier 1 — Blocking

- Hybrid retrieval in practice: BM25, dense embeddings, RRF, cross-encoder reranking — and how to evaluate retrieval at the evidence level, not the document level.
- ReAct-style agent loops with tool calls, and how step limits and prompts affect stopping.
- Attribution evaluation: claim decomposition, NLI-based support checks, ALCE metrics.
- Selective prediction: risk–coverage curves, AURC, calibration (ECE, reliability diagrams).

### Tier 2 — Needed during Stage 1

- The adaptive-retrieval papers in §13, in enough depth to re-implement one as B3.
- Synthetic data generation with LLMs: controlling diversity, avoiding leakage, validating rendered facts.
- Text-to-SQL basics and failure modes.
- Paired bootstrap and multiple-comparison corrections.

### Tier 3 — Before Stage 2+

- Value-of-information and optimal-stopping framing for the retrieve/answer/abstain decision.
- Learned sufficiency estimators and their calibration.
- Cost and latency measurement methodology for LLM APIs.
