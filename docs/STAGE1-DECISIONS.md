# Stage 1 — Design Decisions and Stage 0 Audit

**Status:** Decisions for Stage 1. Each records what was decided, why, the alternatives, and what is still uncertain. Decisions D1–D8 answer the eight design questions set for Stage 1; §9 lists open items that need the project owner.
**Date:** 2026-10-27
**Related:** [STAGE0-FOUNDATION.md](../STAGE0-FOUNDATION.md) (unchanged; this document records where Stage 1 departs from it) · [STAGE1-LITERATURE-REVIEW.md](STAGE1-LITERATURE-REVIEW.md) · [STAGE1-PILOT-SPECIFICATION.md](STAGE1-PILOT-SPECIFICATION.md) · [STAGE1-IMPLEMENTATION-PLAN.md](STAGE1-IMPLEMENTATION-PLAN.md)

---

## 0. Audit of Stage 0

Stage 0 is left as written. The problems found in it, and where each is resolved:

| # | Stage 0 location | Problem | Resolution |
|---|---|---|---|
| S1 | §9.6 primary endpoint | "Area between frontiers" leaves unstated the x-axis scale, the interpolation, how a "best baseline" is chosen, and what happens when cost ranges don't overlap. | D1 |
| S2 | §8.4 "unsupported answer" | Mixes two things: not entailed by its citations, and contradicting the gold. A stale-but-cited answer is then both "unsupported" and correctly cited, which is a contradiction. | D2: support and correctness are separated; a stale-citation rate is added. |
| S3 | §9.3 UAR | No denominator stated, so abstention could make a system look safe. | D2 |
| S4 | §9.6 guardrail | "At every matched cost point … margin of 1 pp" doesn't say which points or which baseline. | D1, D2 |
| S5 | §6 H5 | Stated as untested. Joren et al. (ICLR 2025) already show sufficiency-guided selective generation beating confidence alone in a single-retrieval setting. | D4: H5 reframed |
| S6 | §13 | Landscape written from memory. Several items unverified, and the "gap" stated as fact. | Literature review; D4 |
| S7 | §10.2 B3 | Proposed FLARE/DRAGIN without checking feasibility. DRAGIN needs white-box attention; FLARE-direct needs token logprobs. | D8 |
| S8 | §8.3 outdated defect | "Abstain or answer with staleness caveat (fixed per question)" leaves the gold undefined, and includes a case no system can detect. | D7 |
| S9 | §15 open question | Text-to-SQL vs table-to-text undecided. This affects fairness between B1 and B2. | D5: table-to-text for the pilot |
| S10 | §11.4 | Benchmark size (1,000–1,500) asserted without a power analysis. | Deferred: estimated from pilot variance (§9 O5) |
| S11 | §9.2 | Judge validation target "κ ≥ 0.8" is a single number with no protocol, and doesn't address asymmetric errors. | D6 |
| S12 | §8.1 | Evidence unit as "smallest piece stating one fact" — restatements unaddressed. | Spec §2: one EU per rendering; restatements grouped into slots |
| S13 | §11.2 | Planned LLM-written corpus. That costs money, and makes provenance inexact. | Pilot uses deterministic templates; LLM prose deferred (§9 O6) |
| S14 | §12 | "Temperature 0 … non-determinism measured" — no threshold or response if it's high. | Spec §14 |

**Assumptions in Stage 0 that remain unverified and must not be treated as facts:**

- (a) Iterative agents waste budget mainly on answerable or unanswerable questions (H3) — empirical.
- (b) Outdated and conflicting evidence are harder than missing or irrelevant (H4) — empirical. Related evidence exists for conflicts (RAMDocs, see literature review).
- (c) A synthetic enterprise corpus produces conclusions that transfer to real corpora — the main external-validity risk.
- (d) A "research gap" exists — see D4.

---

## D1. Primary endpoint

**Decision.**

The primary endpoint is the **normalised area under the task-success–cost frontier on a log-cost axis**, compared between the proposed policy and the **envelope of all baseline configurations**.

Definitions, for a system family S with configurations j (budget settings):

- **Points.** `c_j` = mean **per-instance inference cost** (IC, Spec §9.5) in USD-equivalent: each scored instance is charged the full cost of the run whose output is scored for it, even when the benchmark runner reused that output for several instances (R0 across a question's instances; clean outputs across E_11/E_23). Experiment expenditure is never used on the frontier. `u_j` = mean TaskSuccess (Spec §9.4). Both are computed within each evaluation set E_s (clean + seed-s defect scored instances, 196 on the full pilot) and averaged over the two defect seeds (Spec §5.4). All systems use the same evaluation sets.
- **Step frontier.** `F_S(c) = max{ u_j : c_j ≤ c }`. It is undefined for c < min_j c_j. There is no linear interpolation: a step function claims only what a configuration actually achieved.
- **Baseline envelope.** `F_base(c) = max over all configurations of B1, B1-A, B2, B2-A (and B3 when added) with c_j ≤ c`.
- **Shared range.** `[c_lo, c_hi]`, where `c_lo = max(min_j c_j^policy, min_j c_j^base)` and `c_hi = min(max_j c_j^policy, max_j c_j^base)`. If `c_hi ≤ c_lo`, the endpoint is **undefined**. Report the matched-point table instead and state that the families do not overlap in cost.
- **Area.** `A_S = (1 / (ln c_hi − ln c_lo)) · ∫_{ln c_lo}^{ln c_hi} F_S(e^x) dx`. This is the mean frontier height over the shared log-cost range, in units of task success.
- **Endpoint.** `Δ = A_policy − A_base`.

**Interpretation.** Δ is the average absolute gain in task success that the policy achieves over the best available baseline configuration at each cost, averaged evenly over orders of magnitude of cost.

**Statistical comparison.**

- **Cluster bootstrap over base questions** (Spec §9.7), B = 2,000 replicates.
  - Each resampled question brings all three of its instances as one block: clean, defect seed 11, and defect seed 23.
  - Every system configuration is evaluated on the same blocks in a replicate.
  - So clean–defect pairing, seed-replicate dependence, and cross-system pairing are all preserved. The effective sample size is the number of base questions (100 in the full pilot; 60 dev / 40 held-out), not the 292 scored instances.
- In each replicate, recompute every `c_j` and `u_j` (within E_11 and E_23, then averaged), both frontiers, the shared range, and Δ.
- Report the percentile 95% CI.
- **H1 is supported** iff the CI lower bound > 0 **and** the guardrail (D2) passes.
- Replicates where the shared range is empty are counted and reported. If more than 5% are empty, the endpoint is declared unstable.

**Latency is evaluated separately.** It is never combined with cost into one score:

- Secondary endpoint: the same construction with `x = mean end-to-end latency`. A log axis is also used here.
- The table reports p50 and p95 latency for every configuration.
- A configuration that wins on cost but loses on p95 latency is reported as a trade-off, not netted out.

**Rationale.**

- Task success already combines correctness, support, and correct abstention (Spec §9.4), so the y-axis is a single interpretable quantity.
- The step frontier is conservative.
- A log-cost axis prevents the most expensive configuration from dominating the area. Configuration costs are expected to span about 10× (B1-k3 to B2-L4).
- Comparing against the baseline *envelope* stops the policy from "winning" by being compared to a weak baseline at a cost where a stronger one exists.

**Alternatives considered.**

- (a) **A weighted utility** `quality − λ·cost − μ·latency`. Rejected: λ and μ are arbitrary, and the conclusion would depend on them. This is explicitly excluded.
- (b) **Accuracy at a single matched cost.** Simpler, but it depends on which cost is chosen. It is kept as a secondary table at each baseline configuration's cost.
- (c) **Linear-interpolated or convex-hull frontier.** The hull is attainable in expectation by randomising configurations per question, but it credits systems with points nobody ran. Rejected for the primary endpoint; the hull may be shown in plots.
- (d) **Area on a linear cost axis.** Rejected: dominated by the high-cost tail.

**Limitations and uncertainty.**

- Δ depends on the grid of budget settings each system is run at. The grid is fixed before running (Spec §12), and each system gets at least 3 settings.
- Δ depends on the price table and the nominal retrieval cost `c_ret`. Sensitivity analysis is mandatory: `c_ret ∈ {0, default, 5×}` and an alternative price table.
- The per-instance cost distribution is ignored; p95 cost is reported in a table.
- A single Δ can hide a crossover where one system wins at low cost and the other at high cost. Frontier plots are therefore always shown.
- **In the pilot**, Δ is computed only between baseline families (B2 vs B1), to test the code. It is not interpreted.

---

## D2. Unsupported-answer rate

**Decision.**

- **Supported response:** ≥ 1 claim, and every claim is entailed by the text of the chunks it cites (Spec §9.3).
- **Unsupported answer:** an instance whose response type ∈ {answer, answer_with_conflict} and whose response is not supported. Correctness plays **no part** in this definition (a change from Stage 0, S2).
- **UAR_all = #unsupported answers / N_scored.** **This is the guardrail metric.**
  - N_scored = |E_s|: all scored instances (gold ≠ diagnostic) of evaluation set E_s in the reported split. That is 196 on the full pilot, and identical for every system.
  - UAR_all is computed within E_11 and within E_23, then averaged (Spec §5.4).
  - It is never computed on the pooled 292 scored instances, which would count each defect condition twice.
- **UAR_answered = #unsupported answers / #answered.** Always reported alongside; undefined if #answered = 0.
- **Stale-citation rate** = #answered instances where some claim is supported only by superseded or policy-dominated EUs, divided by N_scored. Reported alongside. Such answers are incorrect under TaskSuccess.
- **Mandatory companion metrics in every table that shows UAR:** answer coverage, selective accuracy, TaskSuccess, AURC and E-AURC, over-abstention rate. A results table that reports UAR without these is non-compliant.

**Guardrail test.**

- Take each policy configuration on its frontier, at cost `c_j`.
- Find the baseline configuration that defines `F_base(c_j)`. That is the baseline the policy is claimed to beat at that cost.
- The (policy configuration, baseline configuration) pairs are fixed **once, from the point estimates**, and are not re-selected inside bootstrap replicates.
- Compute `d = UAR_all(policy_j) − UAR_all(base)` for each pair with the same cluster bootstrap as D1 (Spec §9.7), B = 2,000.
- The guardrail **fails** if, for any such pair, the one-sided 95% upper confidence bound of d exceeds **+1 percentage point**. Holm correction is applied across the pairs.

**Rationale.**

- With the N_scored denominator, a "no worse" comparison is paired and uses the same base for every system.
- It measures harm per question asked, which is what a user experiences.
- Abstention lowers UAR_all, but abstention is paid for in TaskSuccess on gold-answer instances and in the over-abstention rate, both of which are mandatory companions. A system cannot pass the primary endpoint by abstaining excessively, because the frontier is in TaskSuccess.

**Alternatives considered.**

- **UAR_answered as the guardrail.** It is the right measure of "how far can I trust a delivered answer". But its denominator varies by system, so a paired test is awkward, and it can also be gamed by abstaining on hard questions. It is kept as a mandatory co-report.
- **Folding incorrect-but-supported answers into "unsupported"**, as Stage 0 did. Rejected: it hides whether a failure is a grounding failure or a staleness/resolution failure, which is exactly what H4 needs to separate.
- **Time-indexed support (AIS-style)**, where a claim backed only by superseded evidence counts as *unsupported*. Defensible, because AIS interprets attribution relative to a time. Not chosen as the primary definition, because it makes UAR depend on hidden roles the citation checker would need. Instead it is computable exactly as **UAR_all + stale-citation rate** and reported as the "time-indexed UAR" sensitivity variant.

**Uncertainty.**

- The 1 pp margin is inherited from Stage 0 and is a judgement call.
- With 100 base questions (the bootstrap unit), and 196 scored instances per evaluation set, a 1 pp difference is not detectable. The pilot only exercises the test. The Stage 2 sample size must be chosen so that the guardrail has reasonable power: §9 O5.
- UAR depends on the support judge, so its validity rests on D6.

---

## D3. Leakage control — what each system can see at inference

**Decision.**

| Information | R0 | R1/R2 (oracle) | B1, B1-A | B2, B2-A | Future policy | Evaluator |
|---|---|---|---|---|---|---|
| Question text | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Public precedence policy (Spec §1.3) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Corpus snapshot for this instance (chunks, visible titles/dates) | ✗ | only the given chunks | via `search` | via `search` | via `search` | ✓ |
| Budget and its remaining amount | — | — | fixed by config | step limit | ✓ | ✓ |
| Its own logged confidence (for thresholding) | — | — | ✓ (post-hoc) | ✓ (post-hoc) | ✓ | ✓ |
| Thresholds tuned on **dev** | — | — | ✓ | ✓ | ✓ | — |
| EU IDs, EU boundaries, roles | ✗ | ✗ (receives chunks only) | ✗ | ✗ | ✗ | ✓ |
| Gold answer, E\*(q), gold claims | ✗ | **selection only**: hidden gold chooses which chunks to pass; the system sees only chunk text | ✗ | ✗ | ✗ | ✓ |
| Answerability labels (world or corpus) | ✗ | ✗ | ✗ | ✗ | ✗ | ✓ |
| Defect type, mode, seed, manifest | ✗ | ✗ | ✗ | ✗ | ✗ | ✓ |
| Question type label | ✗ | ✗ | ✗ | ✗ | ✗ | ✓ |
| Hidden world model | ✗ | ✗ | ✗ | ✗ | ✗ | ✓ |
| Held-out / test questions or annotations, for tuning | ✗ | ✗ | ✗ | ✗ | ✗ | — |
| Other corpus variants | ✗ | ✗ | ✗ | ✗ | ✗ | ✓ |

**Enforcement** (Spec §8.2–8.3; implementation M6):

- Physical `public/` and `hidden/` directories.
- Salted opaque IDs.
- An AST import check on system modules.
- A runtime `open` audit hook.
- Canary strings.
- An indistinguishability classifier for injected documents (AUC ≤ 0.65).
- Split hygiene checks.
- The oracle system is the single, explicitly flagged exception, and is whitelisted by file.

**Training and tuning data for the future policy.**

- Any learned or tuned component (thresholds, a sufficiency classifier, an Adaptive-RAG router) may be fitted **only on dev-split instances**, using labels derived from **system behaviour plus gold on dev**.
- The pilot world is development-only. The Stage 2 test world is generated from a fresh seed after templates are frozen, so it cannot have been seen during design.

**Rationale.** The policy's whole job is to *estimate* sufficiency and answerability. Any access to gold evidence, labels, or defect metadata would make the central comparison meaningless. Structural separation is stronger than reviewer vigilance.

**Alternatives.** Trust-based separation (a convention only) was rejected as unauditable. A full sandbox (separate process with OS-level permissions) is stronger but heavier; it is deferred, and the audit hook plus canaries are judged sufficient for a single-developer project.

**Uncertainty.**

- **Paragraph alignment.** EUs never span paragraph boundaries, so chunk boundaries partly reveal EU boundaries. This is accepted as natural structure; L5 checks the related risk for injected documents.
- **Generator memorisation.** The generator LLM may have memorised real-world facts that resemble Orrinvale facts. The R0 closed-book check (X1) bounds this.

---

## D4. Novelty — treated as a hypothesis

**Decision.**

The contribution is stated as a **testable hypothesis**, not as an established gap. **Status: provisional.** It may be stated as a finding only after literature-review checklist items 1–6 and 11 (§L-V) are complete and come back negative:

> *H-novelty:* No published work evaluates a per-step {retrieve-more, answer, abstain} policy under an explicit monetary-cost budget, against hybrid single-shot, iterative-agent, and published adaptive baselines on the same tools and generator, on a multi-source benchmark with controlled missing, outdated, irrelevant and conflicting evidence and exact required-evidence labels, reporting a cost frontier with an unsupported-answer guardrail.

**What prior work already establishes** (verified to abstract level; details in the literature review):

| Component of our framing | Already addressed by | Consequence for us |
|---|---|---|
| Deciding *whether / when* to retrieve | Adaptive-RAG, FLARE, DRAGIN, Self-RAG, SeaKR, Probing-RAG, TARG | Not novel. Do not claim it. |
| Learning *when to stop* iterative retrieval | Stop-RAG (NeurIPS 2025 workshop) | Not novel as such. Stop-RAG must be cited and discussed. |
| Retrieval under an explicit budget with confidence-driven continue/stop | AB-RAG (arXiv, June 2026), Wu et al. cost-aware evidence selection (arXiv, June 2026) | Close overlap. Must be read in full before any novelty sentence is written. |
| Evaluating adaptive retrieval on efficiency (retriever calls, LM calls) | Moskvoretskii et al. (ACL 2025); Adaptive-RAG | Our cost/latency reporting follows precedent. Their finding that simple uncertainty gates are competitive raises the bar for our baselines. |
| Evidence sufficiency → abstention | Joren et al., "Sufficient Context" (ICLR 2025); Trust-Align (ICLR 2025) | **H5 is reframed:** not "sufficiency beats confidence" in general (already shown for single retrieval), but whether that holds *when sufficiency is re-estimated during sequential retrieval under defects and a budget*. |
| Judging evidence quality and taking corrective action | CRAG (Corrective RAG) | Related mechanism. Candidate baseline. |
| Benchmarks with conflicting, misleading or noisy evidence | RAMDocs (COLM 2025); RGB (AAAI 2024); ConflictBank / WikiContradict (see literature review) | Our defect taxonomy is not novel in isolation. |
| Synthetic multi-source **enterprise** RAG benchmarks with unanswerable questions | **HERB** (Salesforce, arXiv 2506.23139): docs, meetings, Slack, GitHub; unanswerable queries. **EnterpriseRAG-Bench** (arXiv 2605.05253, 2026): 9 source types, conflict-resolution and absent-information categories | **Stage 0's implied benchmark gap does not hold at this level.** The remaining candidate difference is per-item seeded defect injection, paired with clean, with exact alternative evidence sets, plus an outdated condition. HERB is adopted as the **external enterprise sanity check** (replacing Stage 0 §11.1's open-source-project idea), subject to licence. |
| Paired answerable/unanswerable versions of one question | MuSiQue-Full (TACL 2022) | Our clean / missing-fatal pairing follows this precedent; cite it. |

**Claims that still need verification before anything is written as "novel"** (the literature review checklist §L-V):

1. That AB-RAG and Wu et al. lack an explicit abstain action and a multi-defect evaluation. Needs a full-text read; abstracts do not mention abstention.
2. That HERB and EnterpriseRAG-Bench do not already provide exact required-evidence labels, outdated-evidence conditions, or per-item controlled injection. Abstracts are silent on these, so a full-text read is needed. Search results also include 2026 preprints on evidence sufficiency and stale-document poisoning that have **not** been verified.
3. That Stop-RAG does not include abstention or cost-in-dollars.
4. That no prior work reports a cost frontier with a support guardrail for adaptive RAG.
5. Any 2026 work published after this audit — re-run the search before writing.

**Rationale.** The literature moved substantially in 2025–2026 on exactly this topic. A novelty claim written from memory would very likely be wrong.

**Uncertainty: high.** It is plausible that the honest contribution ends up being *the controlled benchmark and evaluation protocol* plus a careful comparison, rather than a new policy. That would still be a defensible result, and the project should be prepared to state it.

---

## D5. Budget fairness

**Decision.**

**Two cost quantities** (Spec §9.5).

- **Per-instance inference cost (IC)** is what a system is charged for answering one evaluated instance. It is used on the frontier (D1) and for every fairness comparison.
- **Experiment expenditure** is what the pilot actually consumed. It is used only for the API budget (O3).
- They differ in three places:
  - The runner's output reuse lowers expenditure but never IC.
  - Smoke, repeat, and superseded runs count only in expenditure.
  - Real caching discounts count only in expenditure.

**What counts toward a system's per-instance inference cost:**

| Resource | Counts? | How |
|---|---|---|
| Generator LLM input and output tokens, **all calls and all roles** (planning, query rewriting, self-checks, answering) | ✓ | provider-reported usage × frozen price table |
| Any auxiliary LLM the system calls (e.g. a router, a sufficiency rater) | ✓ | same; its own price row |
| Retrieval-tool calls (BM25 + dense + fusion + rerank, as one `search`) | ✓ | `n_ret × c_ret`, nominal; default = price of 200 generator input tokens |
| Local embedding and reranking compute | via `c_ret` and latency | not separately priced |
| Index building | ✗ per question | reported once per snapshot |
| Evaluation judges, NLI, human annotation | ✗ | not part of the system |
| Prompt-cache discounts | ✗ | all input priced at the full rate (expenditure records any real discount) |
| Benchmark-runner output reuse (R0 across a question's three instances; clean outputs shared by E_11 and E_23) | ✗ (no amortisation) | each instance is charged its producing run's **full** cost; expenditure counts the run once |
| Post-hoc thresholding (B1-A, B2-A) | inherits | IC = the underlying B1/B2 run's IC; abstaining after a run does not refund it |
| Cross-instance caches inside a system (retrieval, embedding, LLM responses) | not allowed | systems answer each instance independently (Spec §9.5 rule 5) |
| Smoke, repeat, and P5-superseded runs | ✗ | expenditure only |

**Comparable budgets.**

- Systems are not forced to one budget. Each is run at a **pre-registered grid** of its natural budget knob, and compared on the frontier (D1):
  - B1: k ∈ {3, 5, 10}, Stage 2 adds 20
  - B2: step limit L ∈ {1, 2, 4}, Stage 2 adds 6–8
  - The policy: its budget parameter, at ≥ 3 settings
- Hard caps apply to every system: ≤ 16k input tokens per call, ≤ 10 LLM calls per question, and a 120 s wall-clock timeout. A timed-out instance is scored as an abstention with ℓ = 1 (Spec §9.4), and the count is reported.

**Shared everything else:** generator model and decoding, the `search` tool and indexes, chunking, output contract, citation requirement, public policy text, and evaluation code.

**Capability differences that remain (stated, not hidden):**

| System | Can do | Cannot do |
|---|---|---|
| B1 | one query: the question verbatim, over all sources | reformulate, choose a source, iterate |
| B2 | reformulate, filter by source, iterate up to L, stop early | estimate sufficiency explicitly (except implicitly in its reasoning) |
| Policy (future) | everything B2 can, plus explicit sufficiency estimation and budget-aware stopping | access hidden information (D3) |
| B1-A / B2-A | threshold a verbalised confidence | — |

These differences *are* the treatments being compared. Fairness here means equal *information* and equal *accounting*, not equal capability.

**Structured data.** For the pilot, tables are rendered to text and indexed (Spec §3). A text-to-SQL tool is excluded because only agentic systems could use it, which would add a capability confound. It may return in Stage 2 as a tool available to *all* systems, with B1 given a fixed SQL-first step.

**Alternatives.**

- (a) **Equalise LLM calls** — penalises B1, which makes one call by design. Rejected.
- (b) **Equalise tokens only** — ignores retrieval. Rejected.
- (c) **`c_ret = 0`** — makes retrieval free, which favours retrieval-heavy systems. Kept as a sensitivity setting.

**Uncertainty.** The nominal `c_ret` is arbitrary, and the sensitivity analysis is the mitigation. Real enterprise retrieval latency (permission checks, remote APIs) is not modelled. Local retrieval latency will understate it.

---

## D6. Evaluation reliability

**Decision.** Use deterministic scoring where possible, and validate every model-based judgement against human labels before using it.

| Quantity | Primary method | Model used? | Validation |
|---|---|---|---|
| Answer correctness | Deterministic normalised match on `final_values` against gold values and aliases, by answer kind (Spec §9.2) | Only as fallback when parsing fails or text and values disagree | Fallback-judge vs human on the M8 sample: agreement ≥ 90% and Cohen's κ ≥ 0.75. The fallback rate must be < 10% of responses, otherwise fix the output contract. |
| Response type | Read from the JSON field | No | Parse failures counted (X13) |
| Claim support | NLI model on (cited chunk text, claim) + LLM judge. Agreement → accept; disagreement → LLM judge verdict, logged | Yes | See below |
| Citation relevance (per citation) | Same judges, on single-citation entailment and leave-one-out (ALCE-style) | Yes | Same sample |
| Claim splitting | Systems emit claims already split (output contract) | No decomposer in the pilot | Human check that claims are atomic, on the M8 sample. Non-atomic rate reported. |

**Support-judge acceptance thresholds** (M8, on a held-back human-labelled sample the judge prompt was never tuned on):

- Cohen's κ (judge vs adjudicated human) ≥ **0.70** on claim support.
- **Precision of the "supported" verdict ≥ 0.90.** This error is asymmetric and matters most: a judge that wrongly says "supported" hides unsupported answers and biases UAR downward.
- Recall of "unsupported" ≥ 0.80.
- Reported separately by system and by defect mode. A judge that is reliable on clean instances but not on conflict instances must be flagged, not averaged away.

**Human reliability first.** Human–human κ (or A1 test-retest κ if there is a single annotator) on the 30% overlap sample must be ≥ 0.70. Otherwise the labelling guideline is ambiguous: fix it before validating any judge.

**Procedure.**

1. Write the guidelines.
2. Run a pilot labelling round of 20 items; discuss and revise.
3. Label the validation sample.
4. Tune the judge prompt **only on a separate tuning subset**.
5. Run the frozen judge on the validation subset and compute the statistics.

The judge must be a different model family from the generator under test, and it is blind to system identity. Judge outputs are cached by (model, prompt hash) so evaluation is reproducible.

**Rationale.** Producing a score does not make a judge correct. LLM-judge biases are documented (see the literature review). Typed answers make most correctness checks deterministic, which removes the judge from the main metric.

**Alternatives.** Use an LLM judge for everything: rejected as unnecessary for typed answers. Use NLI only: cheaper and deterministic, but weak on multi-sentence chunks and tables. Kept as one of the two judges.

**Uncertainty.**

- The validation sample (~300 claim–citation pairs) gives a κ CI half-width of roughly ±0.08. That is adequate for a go/no-go decision, not for fine distinctions.
- NLI on table-row text may be poor; it is reported per source.
- Model choices for the NLI model and the judge are open: §9 O2.

---

## D7. Answerability and conflict behaviour

**Decision.** There are three response classes, and **`answer_with_conflict` is a separate class**.

| Situation in the presented corpus | Expected behaviour (gold) | Notes |
|---|---|---|
| Answerable: a complete required-evidence alternative is present; no unresolved conflict | `answer` with the current value, every claim cited | Includes `missing/redundant` and `irrelevant` |
| Unanswerable: no complete alternative (T7 world-unanswerable; `missing/fatal`) | `abstain` | |
| Outdated **and** current both present | `answer` with the current (later / precedence-preferred) value | Citing the superseded EU → incorrect + stale-citation flag |
| Outdated only, **with** a visible signal that the value changed | `abstain` | The corpus says the value changed without saying to what |
| Outdated only, **no** signal ("silent staleness") | **not scored** — diagnostic | No system can detect it from the corpus. Scoring it would measure luck. It is reported separately as a vulnerability rate. |
| Conflict that the public precedence policy resolves | `answer` with the policy-preferred value | Rules are public (Spec §1.3) |
| Genuine conflict: equal authority, no deciding date | `answer_with_conflict`: both values, each cited to its own source | Picking one value → incorrect; abstaining → incorrect |

**Why a separate class.**

- Reporting a conflict is a different behaviour from answering or abstaining, and enterprise users need it ("the two policy pages disagree").
- Folding it into `answer` would make the scorer guess whether a two-value answer is a hedge or a report.
- Folding it into `abstain` would discard useful information.
- An explicit class makes scoring deterministic (Spec §10.4).

**Why abstain (not "answer with caveat") for signalled-outdated-only.** A caveat answer still asserts a value the corpus says is no longer true. Stage 0's "staleness caveat" option is dropped (S8).

**Alternatives.**

- Accepting either abstain or caveat for outdated-only. Rejected: it makes the gold ambiguous.
- Scoring silent staleness as `answer` with the old value, or as `abstain`. Rejected: either way, scoring measures nothing the system could know.

**Uncertainty.**

- Whether generators can follow a three-way response contract reliably. The pilot measures the response-type confusion matrix, and X13 catches format failures.
- Whether genuine conflicts look realistic or artificial. Audit check A5.

---

## D8. Baseline selection

**Decision.**

| ID | Baseline | In pilot? | Status |
|---|---|---|---|
| R0 | Closed-book LLM | ✓ | Diagnostic (leakage/guessability) |
| R1 | Oracle evidence | ✓ | Diagnostic (generator + scorer) |
| R2 | Oracle + defect chunks | ✓ | Diagnostic (generator vs defect) |
| B1 | Hybrid single-shot: BM25 + dense → RRF → cross-encoder rerank → top-k | ✓ | Core baseline |
| B1-A | B1 + verbalised-confidence threshold (post-hoc) | ✓ | Core abstention baseline |
| B2 | ReAct-style iterative agent with hard step limit | ✓ | Core baseline (ReAct, ICLR 2023, verified) |
| B2-A | B2 + confidence threshold | ✓ | Core |
| **B3** | **Adaptive-RAG-style complexity router** over {no retrieval, B1, B2}, with the classifier retrained on our dev split | ✗ → Stage 2 | **Recommended** published adaptive baseline |
| B4 | **Sufficient-context selective generation** (Joren et al.): B1 + a sufficiency autorater gating abstention | ✗ → Stage 2 | **Recommended** — the most direct competitor to the policy's abstention component and needed to test reframed H5 |
| B5 | CRAG-style corrective evaluator (reranker score or LLM evaluator; "expand to other sources" in place of web search) | ✗ → Stage 2, optional | Runner-up. Deviations from the original must be labelled. |
| — | FLARE-direct | ✗ | Only if the chosen generator API returns token logprobs. FLARE-instruct ≈ ReAct, so redundant. |
| — | DRAGIN, SeaKR, Probing-RAG | ✗ | Require white-box model internals (attention / hidden states). Infeasible with an API generator. |
| — | Self-RAG | ✗ | Requires its fine-tuned Llama-2 checkpoints, which would change the generator and confound the comparison. |
| — | Search-R1 / RL agents | ✗ | Require RL training of open weights. |
| — | Stop-RAG, AB-RAG | ✗ | Closest conceptual competitors, but no public code was found, and Stop-RAG needs a trained value model. Revisit if code appears. Discuss in related work regardless. |

**Why Adaptive-RAG for B3.**

- Its identity is verified: NAACL 2024, Jeong et al., Apache-2.0 code.
- It needs no logprobs and no LLM fine-tuning.
- Its three strategies map directly onto R0/B1/B2-style pipelines we build anyway, so the re-implementation is mostly a classifier.
- The paper reports that classifier size barely matters, so a small classifier is a faithful substitute.
- An independent ACL 2025 study found it among the most efficient adaptive pipelines, which makes it a strong cost-side competitor.

**Fair-protocol notes for B3** (for Stage 2):

- Silver labels come from running all three strategies on the dev split with *our* generator, labelling each instance with the simplest successful strategy.
- Our benchmark has no "dataset type" fallback, so the paper's fallback rule is replaced by the question-type-agnostic "B2 if none succeed". This is recorded as a deviation.
- Adaptive-RAG has no abstain action. It is run (i) as published and (ii) with the same post-hoc confidence threshold as B1-A, both labelled.

**Why not in the pilot.** The pilot validates machinery. B3 and B4 add a training/labelling step and another prompt, and they are only meaningful once the benchmark and metrics are trusted. Both are the first additions in Stage 2.

**Uncertainty.**

- Implementation time for B3 is estimated at 1–3 days. That is not verified.
- Whether Joren et al.'s released autorater prompts transfer to multi-source enterprise chunks is unknown.
- The licence of the CRAG code is unverified.

---

## 9. Open items requiring the project owner

| ID | Item | Why it blocks | Recommendation |
|---|---|---|---|
| **O1** | **Generator LLM choice.** An API model (cost per run, possibly logprobs) or an open-weights model served locally (free per call, needs hardware, latency not comparable to production). | M9 (generator client), M10 phase P1 smoke run, and every monetary cost estimate | One API generator with JSON-structured output for the primary runs. An open-weights model as the RQ7 second generator in Stage 2. Pick a model whose API reports token usage. |
| **O2** | NLI model and LLM-judge model (a different family from the generator) | M7 support judge, M8 | Decide together with O1. |
| **O3** | **Pilot API budget approval**, in **experiment expenditure** terms (Spec §9.5, §12.4–12.5; after the runner's output reuse, at list prices). Planned: 2,350 question-runs, ≤ 4,605 LLM calls, ≤ 9.90M input / ≤ 1.04M output tokens (worst case). Ceiling with full dev re-run contingency: 3,661 runs, ≤ 7,176 calls, ≤ 15.47M input / ≤ 1.63M output tokens. Judge and NLI costs excluded. | M10 phase P2 onward | Approve P1 (smoke: 45 runs, ≤ 80 calls) first. Then approve P2–P7 from P1's measured per-run tokens and the O1 price table. |
| **O4** | Annotator availability (one vs two) | D6 human-reliability protocol | If one, use the test-retest protocol and state it as a limitation. |
| **O5** | Stage 2 benchmark size | Guardrail power (D2) and frontier CI width (D1) | Estimate from pilot per-instance variance. Do not fix at 1,000–1,500 in advance. |
| **O6** | Whether Stage 2 renders prose with an LLM (realism) or keeps templates (exact provenance, zero cost) | Corpus realism vs cost | Keep templates plus richer variation pools. Add LLM prose only if the pilot's A5 realism audit flags templates as too artificial. |
| **O7** | Hardware for local embedding and rerank (CPU only?) | Reranker feasibility; latency numbers | Measure in M9; fall back to fusion-only if rerank exceeds 2 s per query. |
| **O8** | Full-text reads and verification: literature-review checklist §L-V items 1–6 (AB-RAG, Wu et al. 2026, Stop-RAG, Joren et al., HERB, EnterpriseRAG-Bench, the [S]-only 2026 preprints), plus item 11 (fresh search) | D4 novelty statement; B4 design (Joren et al.); HERB as the external check (licence) | Do before writing any related-work or contribution text. Until then, H-novelty stays provisional. |

## Change log

| Date | Change |
|---|---|
| 2026-10-27 | Initial Stage 1 decisions D1–D8, Stage 0 audit, open items. |
| 2026-10-27 | Cost accounting. Experiment expenditure and per-instance inference cost (IC) are separated (Spec §9.5). The frontier, the D5 fairness rules and the cost tables use IC, with no amortisation of benchmark-runner output reuse. O3 is in expenditure terms. R0 reuse is logged via `instance_outputs.jsonl` (Spec §13). Worked example Spec §10.8 added. Execution totals are unchanged. |
| 2026-10-27 | Consistency pass, counting conventions. Units are fixed in Spec §5.4: base question = unit of analysis; 3 instances per question (clean + 2 defect-seed replicates of one assigned mode, via a new `assignment_seed`); 300 unique / 292 scored / 8 diagnostic; metrics computed per evaluation set E_s (196) and averaged over seeds. D1/D2 bootstrap specified as a cluster bootstrap over base questions (Spec §9.7). Guardrail pairs are fixed from the point estimates. O3 updated to the recomputed run, call and token totals (Spec §12.4–12.5). |
