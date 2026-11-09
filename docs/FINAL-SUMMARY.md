# Final summary: architecture, capabilities, findings, limitations, risks

## What was built

An evidence-budgeted retrieval research stack and, on top of it, a small local application. All models run on the user's machine; nothing is sent to a cloud service.

```
 browser (React, Vite)  --/api proxy-->  FastAPI (127.0.0.1)  -->  research core (ebr)  -->  Ollama (localhost:11434)
   frontend/                              code/ebr_api/              code/ebr/                 code/ebr_live/
                                          SQLite: documents,         retrieval index,          qwen3:8b
                                          chunks, query records      5 policies, grounding
```

| Layer | Where | What it does |
|---|---|---|
| Benchmark generator (K1–K9) | `code/ebr/{common,world,render,corpus,gold,questions,defects,split,inventory}` | Deterministic synthetic world, evidence rendering, gold answers, questions, defect transforms. Evaluator-side only. |
| Retrieval and policies (K10) | `code/ebr/systems` | BM25 plus trigram similarity fused by RRF; five policies: `bm25-k3`, `hybrid-k3`, `hybrid-k3-suff`, `hybrid-k7-suff`, `budgeted` (retrieves 1, then 3, then 7 chunks only when the evidence is insufficient). Deterministic rule-based reader and analyser. |
| Experiments | `code/ebr/experiment`, `demo/run_*.py`, `data/experiments/` | Runner, evaluator (gold used only here), Wilson intervals, paired sign tests; manifests protect the results. |
| LLM layer | `code/ebr/llm` | Provider-neutral reader and analyser (JSON in, JSON out), content-addressed cache, integer-cost ledger, mechanical grounding (exact quotes, whole-token names, closed attribute vocabulary), failure classes (`parse_error`, `provider_error`, `grounding_error`, `empty_response`). Fake and replay providers for offline tests. |
| Local provider | `code/ebr_live/ollama.py` | Ollama on `localhost:11434` only, off by default, thinking off, context 4096, latency recorded. |
| API | `code/ebr_api` | Ingestion, index rebuild, query with citations and abstention reasons, SQLite traceability, host/origin/size guards. |
| UI | `frontend/` | Add and list documents, ask with either policy, answer or abstention with verified citations, retrieval rounds, tokens, latency; stale answers marked. |

The research core never imports the API or the provider; the API and the model see only public data (question text, chunk text, a public attribute vocabulary). Gold answers, evidence sidecars and defect metadata exist only on the evaluator side, and tests enforce that.

## Capabilities (what the application does)

- Ingest documents (title and text), chunk them, rebuild the index, keep a content-addressed corpus version.
- Answer **fact-lookup questions**: "What is the *attribute* of *entity*?" for 17 attributes (region, tier, owner team, rate limit, retention, timeout, lead, on-call rotation, release date, and others), with the exact supporting quote, verified to occur in the source chunk.
- Decide by policy how much to retrieve: `hybrid-k3-suff` (one round of 3 chunks) or `budgeted` (1, then 3, then 7 only if needed).
- Abstain with a reason: `no_evidence`, `conflicting_evidence`, `unrecognised_question`, or `model_failure`. A model failure is **never** reported as evidence-based.
- Record every query with its corpus version, policy, model configuration, prompt hashes, evidence and usage; records survive document deletion.

## Research findings

Established by the earlier stages (deterministic extraction, synthetic benchmark; results in `data/experiments/robustness_v3/`, 5 world seeds, 2 chunk settings, 2 question wordings):

1. **Abstention is what separates the policies.** On missing-evidence instances the answer-biased baselines (`bm25-k3`, `hybrid-k3`) answer about 99–100% of the questions that should be refused (task success 0.00–0.01); the sufficiency-based policies abstain correctly (1.00) with no wrong answers.
2. **`budgeted` matches `hybrid-k7-suff` in quality and is not cheaper in this setup.** On clean questions both reach task success 1.00 (n = 400, standard wording); `budgeted` often stops after one round (1.68 retrieval calls on average), but on missing evidence it spends all three rounds (2.9 calls, cost proxy about 479 against 228 for `hybrid-k7-suff`).
3. **Wording robustness is the weak point.** With held-out question wording the deterministic analyser recognises far fewer attributes and the sufficiency policies over-abstain (task success about 0.81, over-abstention about 0.55 on clean questions), without making wrong answers.

Established in Day 2 (LLM reader and analyser, local `qwen3:8b`, 20 development questions, `llm_local_qwen3_8b_dev20_v1`, see `DAY2-RESULTS.md`):

4. **The LLM did not beat the deterministic baseline on standard wording** (budgeted 18/20 against 20/20; paired sign tests p ≥ 0.5, not significant). JSON parsing succeeded on 586 of 586 calls; the failures were 34 grounding rejections (the model wrote the canonical entity name instead of the name in the sentence), an attribute misread ("policy duration") and over-wide value spans.
5. **No fabricated evidence got through:** every cited quote was verified; the verifier rejected every unsupported claim.

Observed in Day 6 (application demo, `docs/DEMO.md`):

6. The closed attribute vocabulary is sensitive to the model's compliance: in 2 of 16 extractions the model wrote a label that is not an allowed id, and the analyser read "team lead" as the wrong attribute. The system handled both safely (rejection and an honest abstention) but they cost answers.

### Why the central hypothesis remains unproven

The primary claim (H1, H2 in `STAGE0-FOUNDATION.md`) is that the evidence-aware policy's **quality–cost frontier dominates the baselines**, with unsupported answers no higher at matched cost. The evidence so far is only suggestive: the deterministic runs show the quality side (abstention) but not a cost advantage (`budgeted` is costlier on missing evidence and equal to `hybrid-k7-suff` on clean questions); costs are a call-count proxy, not a priced generator; the LLM pilot has 20 instances, one model, one wording, no significant difference, and no LLM answerer or sufficiency judge (by design); outdated, conflicting and irrelevant evidence, confidence-only abstention (H5), multi-source questions (H6) and a second model or retrieval backbone were not tested. The next experiment is the held-out wording evaluation described in `DAY2-RESULTS.md` section 7.

## Limitations

- **Fact lookup only.** No free-form question answering, no multi-hop questions, no summaries. By design there is no LLM answerer.
- **Documents must be written for the extractor:** one fact per sentence, the entity named in that sentence, one of 17 attributes. A statement that says "it" or leaves the entity out is dropped by the verifier. Values are copied as written, so a value can include extra words.
- **The attribute vocabulary is the synthetic benchmark's** and is not extensible without changing the prompts (which are pinned by hash).
- **Synthetic benchmark.** Templated text, small corpora, 16-token or single-page chunks; conclusions about real enterprise documents are not warranted.
- **Retrieval is lexical plus a trigram stand-in**, not a neural embedding or reranker.
- **Local model behaviour:** `qwen3:8b` with thinking off; not perfectly deterministic; labels and attributes occasionally drift (findings 4 and 6). The cache makes a run replayable, not a rerun reproducible.
- **Statistics:** small samples, questions of one world share a corpus (intervals understate uncertainty); cost is a proxy.
- **Latency:** about 1 s per uncached model call after the Day 5 connection fix; a cold start loads the model (tens of seconds). A `budgeted` question with no evidence can read every chunk (several seconds).

## Known risks

- **Single user, no authentication, no HTTPS.** Safe only on a trusted machine; the API binds loopback and refuses foreign `Host` and `Origin` headers, but anything running as the same user can use it.
- **Data at rest is unencrypted** (SQLite in `data/app/`, git-ignored), including ingested documents and question history.
- **Prompt injection through documents** is possible in principle (document text reaches the model). The grounding layer limits the damage (only verbatim, whole-token, in-vocabulary statements can become answers, and the model cannot call tools), but it is not a defence.
- **Index rebuild on every ingestion and one lock for all work:** fine for a demo, not for large corpora or concurrent users.
- **Model answers are cached in memory only;** a restart repeats the calls.
- **A long model call blocks ingestion.**
- **Misleading absence:** a `no_evidence` abstention means "the retrieved chunks do not state it", which depends on retrieval and extraction quality; it is not proof that the fact is absent from the documents.

## Integrity of the research record

K1–K9, the approved specifications, the prompts and the historical experiment outputs were not modified after their approval: the pre-LLM code files match their recorded SHA-256 listing, and `robustness_v3` (128 files) and `llm_local_qwen3_8b_dev20_v1` (13 files) match their manifests. The only corrections to the record are labelled errata: the latency note in `DAY2-RESULTS.md` (a 2 s connection delay found on Day 5) and the demo-curation disclosure in `DEMO.md`.
