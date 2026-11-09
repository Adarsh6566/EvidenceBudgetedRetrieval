# Day 2 results: first local LLM evaluation

Source: `data/experiments/llm_local_qwen3_8b_dev20_v1/` (13 files, all matching `manifest.json`). Runner: `demo/run_llm_local.py`. This is a **pilot**. Nothing in it was used to tune prompts, thresholds, vocabulary or the model, and nothing here should be.

## 1. Setup and configuration

| Item | Value |
|---|---|
| Model | `qwen3:8b` (Ollama default 4-bit quantisation, 5.2 GB), local, `http://localhost:11434` only |
| Request options | thinking off (`think: false`), context 4096, JSON mode, temperature 0, seed 0 |
| Prompts | `analyse.v1` (`98459882…`), `read.v1` (`a0d6b321…`), unchanged since Day 1 |
| Attribute vocabulary | independent descriptions in `ebr/llm/vocabulary.py` (not derived from the cue lexicon) |
| Components | one provider, client, cache, ledger, reader and analyser shared by all five policies and all snapshots |
| Policies | `bm25-k3`, `hybrid-k3`, `hybrid-k3-suff`, `hybrid-k7-suff`, `budgeted` (unchanged) |
| Population | K10 medium world, standard question wording, 16-token chunks |
| Questions | 20 of the 36 development instances, picked deterministically by round-robin over (type, condition) |
| Mix | T1 clean 6, T1 missing 11, T4 clean 1, T4 missing 2: **7 should be answered, 13 should abstain**. The dev split contains no T7 |
| Comparison | the deterministic reader and analyser rerun on the same 20 instances with the same evaluator |
| Cost | 0 (local). No paid API, no download |

## 2. LLM versus deterministic

Pooled over the 20 instances (LLM versus deterministic). Task success with Wilson 95% intervals for the LLM:

| Policy | Task success (LLM / det.) | Correct of 7 answerable (LLM vs det.) | Wrong answers (LLM / det.) | Unsupported answers (LLM vs det.) | Answered of 13 that should abstain (LLM vs det.) |
|---|---|---|---|---|---|
| bm25-k3 | 6/20 [0.15–0.52] / 7/20 | 5 vs 7 | 14 / 13 | 2 of 19 vs 0 of 20 | 12 vs 13 |
| hybrid-k3 | 5/20 [0.11–0.47] / 6/20 | 4 vs 6 | 15 / 14 | 2 of 19 vs 0 of 20 | 12 vs 13 |
| hybrid-k3-suff | 17/20 [0.64–0.95] / 19/20 | 4 vs 6 | 2 / 0 | 2 of 6 vs 0 of 6 | 0 vs 0 |
| hybrid-k7-suff | 18/20 [0.70–0.97] / 20/20 | 5 vs 7 | 2 / 0 | 2 of 7 vs 0 of 7 | 0 vs 0 |
| budgeted | 18/20 [0.70–0.97] / 20/20 | 5 vs 7 | 2 / 0 | 2 of 7 vs 0 of 7 | 0 vs 0 |

- Paired sign tests (LLM-only wins, deterministic-only wins): 1–2, 1–2, 0–2, 0–2, 0–2; p between 0.50 and 1.00. **No difference is significant.**
- Missing-evidence instances (13): the budgeted policy abstained correctly on all 13 with both systems. Every LLM loss is on the 7 answerable instances (5 of 7 succeeded).
- Analysis: subject recognised on every known subject by both; attribute recognised on 17/20 (LLM) versus 20/20.
- Abstentions: of 13 budgeted abstentions, 8 were clean (evidence-based) and 5 came from runs that also contained a grounding failure. This is an upper bound on failure-induced abstentions, since a rejected claim need not have caused the abstention.
- Retrieval calls: budgeted 2.5 (LLM) versus 2.3 (deterministic); all others identical.

## 3. Grounding and extraction failures

586 model calls: **552 ok, 34 grounding errors, 0 parse errors, 0 empty responses, 0 provider errors**. JSON mode produced valid, schema-conforming output every time.

- **Reader grounding rejections (34, all `subject_not_in_quote`):** the model wrote the canonical entity name ("Team Tern", "Policy Change Freeze") instead of the name as written in the sentence ("Tern", "Change Freeze"). The verifier rejected them, as designed. Accepted claims: 555.
- **Reader quality** (retrieved chunks against their evidence units, on attribute and value): 100 chunks; recall 0.75 (71 of 95 pairs), precision 0.86 (71 of 83); 76 chunks exactly right.
- **Value spans too wide (2 answerable instances):** "weekly on-call rotation" for "weekly" and "260 days" for "260". Both pass grounding (the text is in the quote) but are scored wrong and unsupported.
- **Attribute confusion (3 instances, one question over three conditions):** "policy duration" was read as `retention_days` instead of `value_days`.

These are observations only. No fix was applied.

## 4. Latency and token usage

- **Tokens, every call a run used:** 586 calls, 247,692 input, 19,938 output.
- **Tokens the model really processed:** 65 calls, 27,502 input, 2,531 output (analyse 10 calls; read 55). The shared cache served the other 521 calls.
- **Calls per run:** 4.0 (k=3 policies), 8.0 (k=7), 9.3 (budgeted), versus 0 for the deterministic system.
- **Latency per run, no cache help:** about 10.9 s (k=3), 22.9 s (k=7), 26.0 s (budgeted), against 0.3–1.0 ms deterministic. Whole evaluation: 187 s. The first policy to need a call pays it, so "paid" latency depends on order.
- **First-call model load:** about 43 s (seen in the earlier smoke test; not repeated here).

## 5. Limitations and threats to validity

1. **Size:** 20 instances, 7 answerable. Intervals are wide; clean and missing instances of the same question are not independent.
2. **Floor and ceiling effects:** standard wording is what the deterministic system was built around, so it is near ceiling and there was little room for the LLM to win.
3. **Analyser architectures differ** (corpus-aware deterministic versus query-only LLM), so abstention behaviour and cost are not directly comparable (`ebr/llm/LIMITATIONS.md`).
4. **One model, one configuration, one run:** no repeats, no second model, no second retrieval backbone. Local model output is not deterministic; the run is replayable from `cache.jsonl`, not reproducible by rerunning.
5. **Defects:** only missing evidence is evaluated; outdated, conflicting and irrelevant evidence are blocked upstream.
6. **Synthetic benchmark:** generated, templated text, 16-token chunks (a deviation from the Spec value of 200, so not comparable with the pilot).
7. **Evaluation proxies:** answer correctness is string match after normalisation; "supported" is a stand-in for Spec 9.3; cost is a proxy, not a price.
8. **Selection:** one fixed deterministic sample of the development split, with no T7 questions.
9. **No LLM answerer or sufficiency judge:** by design, `decide()` is deterministic, so this is not a full LLM system.
10. **Vocabulary and prompts were written once, before any measurement;** the observed errors may reflect those choices as much as the model.

## 6. Why the central hypothesis remains unproven

The primary claim is H1 and H2 (`STAGE0-FOUNDATION.md` §6): the evidence-aware policy's quality–cost frontier dominates both baselines over a meaningful cost range, and its unsupported-answer rate is no higher at matched cost.

- **No frontier:** the pilot has one point per policy and no matched-cost comparison. Budgeted equals `hybrid-k7-suff` in success and costs more (9.3 versus 8.0 model calls), so there is no dominance here.
- **Cost is not a generator cost:** cost is a call-count proxy and local inference is free, so a priced comparison is impossible.
- **Unsupported answers:** the sufficiency-gated policies abstain instead of answering wrong on missing evidence (0 of 13 answered), but the answer-biased baselines answer almost everything, and the unsupported rate is computed on very different numbers of answers (2 of 19 versus 2 of 7). It cannot support or refute H2.
- **Too little power:** with 20 instances and no significant paired difference, the data cannot separate the policies from each other or the LLM from the deterministic system.
- **Mechanism hypotheses untested:** H3 (where extra cost goes) is only touched anecdotally. H4 needs outdated and conflicting evidence, H5 needs a confidence-only abstention baseline, and H6 needs multi-source questions. None is available.
- **Robustness (research question 7):** one model, one retrieval backbone.

Earlier deterministic results (budgeted = `hybrid-k7-suff` in quality, beating answer-biased baselines through abstention) are unchanged and remain a deterministic-extraction finding, not an LLM finding.

## 7. Recommended next experiment: held-out wording evaluation

**Purpose:** test the one place an LLM is expected to help. With held-out question wording, the deterministic analyser's attribute recognition falls to 43.5%, while this pilot only used wording the deterministic system was designed for.

**Design (declare before running, then do not change):**
1. Freeze everything: `qwen3:8b`, thinking off, context 4096, prompts `analyse.v1` and `read.v1`, the current vocabulary, the current reader and verifier. No tuning on this pilot or on the new run.
2. Use `heldout_question_templates.json` wording on the same medium-world population and the same 16-token chunks, all five policies, both systems, same evaluator.
3. Run on **all development instances (36) first**, then the held-out split once, as the confirmatory run. Report both separately.
4. Primary comparisons, paired by instance: attribute recognition, task success, unsupported-answer rate and answers on gold-abstain instances, with Wilson intervals and exact sign tests.
5. Report failures by class and token usage separately, with evidence-based and failure-induced abstentions separate, as in this pilot.
6. Reuse `cache.jsonl` for reader calls (identical chunk text gives identical requests); analyser calls are new because the wording changes. Write to a new output folder.
7. Repeat the LLM run once more to measure run-to-run variation, and add a second local model of similar size (for example `qwen3:4b` or `qwen3.5:4b`, already installed) as a robustness check, without choosing the final model from its results.

Expected cost: free (local), roughly 4 to 10 minutes of compute per pass.

## Erratum (added Day 5): latency figures include a connection delay

On Day 5 a performance check found that the local provider connected by the name `localhost`, which on this Windows machine resolves to `::1` first; Ollama listens on IPv4 only, so **every request waited about 2.0 s** for the IPv6 attempt to fail before falling back to `127.0.0.1`. The provider now connects to the loopback addresses directly (same host name in the Host header, same loopback-only rule).

Consequences for this document: every latency in sections 2 and 4 (about 10.9 s, 22.9 s and 26.0 s per run without cache, the 3.9 s reader call, the 43 s first call) includes roughly 2 s per model call that was connection overhead, not inference. Model calls now take about 1 s each on the same hardware (two uncached calls: 2.1 s in total). Token counts, outputs, grounding results, correctness and every comparison between policies are unaffected; only absolute latencies, and the LLM-versus-deterministic latency gap, were overstated. The experiment folder `llm_local_qwen3_8b_dev20_v1/` was not changed (its manifest still verifies); a rerun would report lower latencies.

