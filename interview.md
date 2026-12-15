# Interview Preparation — Evidence-Budgeted Enterprise Retrieval (EBR)

A study guide for defending this project in any technical interview: research, machine-learning/LLM engineering, backend, security, databases, DevOps/cloud, testing, and "tell me about a time" questions. Everything here is **true to what was built and measured**, with the number and the file it comes from. Where something was **not** done or **not** proven, this guide says so; in an interview the honest answer beats a confident guess, and this project gives you real material for it.

**Up to date with:** branch `phase1/workspace-isolation`, 2026-12-15. Companion files: **[GUIDED-TOUR.md](GUIDED-TOUR.md)** (plain-language introduction and map; read it first if any term here is unfamiliar), [PROJECT-STATUS.md](PROJECT-STATUS.md) (where the project stands), [docs/FINAL-SUMMARY.md](docs/FINAL-SUMMARY.md) (research summary), [docs/OCI-PROVISIONING.md](docs/OCI-PROVISIONING.md) (deployment plan). The tour *teaches* the project; this guide teaches you to *defend* it.

**"How finished is it?" (have this answer ready; details in §21):** design 100 %, research instrument ~95 %, application ~95 %, tests ~95 %, deployment package written 100 % but executed 0 %, research *result* ~20 % (hypothesis unproven). Overall roughly two-thirds of the full vision.

---

## How to use this guide

Read it in three passes. Do not try to memorise it in one sitting.

| Pass | Read | Goal | Done when |
|---|---|---|---|
| **1. The story** | §0 pitches, §1 project map, §2 whiteboard | Tell the whole project in 2 minutes without notes | You can say, in one sentence each, what the research asked, what was built, what was proven and what was not |
| **2. The depth** | §3–§13 | Answer "why?" for every design decision, including the alternative you rejected | For any box on the whiteboard you can explain the decision and its trade-off |
| **3. The pressure** | §14 war stories, §15 hard questions, §16 numbers, §17 don'ts, §19 self-test | Survive follow-ups and traps | You score 80%+ on §19 out loud |

Before each interview re-read §0, §16 and §17 (about 15 minutes).

**The one-sentence frame to carry into every answer:**
*I set out to test whether a retrieval system that decides "retrieve more / answer / abstain" beats fixed retrieval under a cost budget; I built a deterministic, leak-proof measurement instrument and a production-grade application around it, I found that the quality side (abstention) is real and the cost advantage is not demonstrated, and I report the hypothesis as **unproven** rather than bend the result.*

---

## 0. The pitches

### 30 seconds

> Retrieval-augmented systems fail in a way that's hard to see: when the evidence they retrieved is missing, outdated or contradictory, they still answer. I studied a retrieval policy that stops, retrieves more, or abstains based on whether the evidence it holds is *sufficient* — under a cost budget. I built a fully deterministic synthetic benchmark with exact gold evidence, five retrieval policies, and an LLM layer where **every model claim must be a verbatim, whole-token quote or it's rejected by code, not by another model**. The result so far: on missing evidence, answer-biased baselines answer 99–100% of questions they should refuse while the sufficiency-gated policies refuse correctly; but my cost advantage is **not** shown, so the main hypothesis is open. I then turned the research core into a multi-user web application — per-user isolation, least-privilege PostgreSQL roles, gated migrations, erasure-aware backups, a locked-down container network — and prepared an approval-gated Oracle Cloud rollout.

### 2 minutes — add, in this order

1. **Why it's hard.** Retrieval quality and answer quality are not the same thing. A system can retrieve something relevant and still lack the one fact needed; the dangerous failure is the *confident wrong answer*. Abstention is the safety valve, but abstaining too often is useless.
2. **Why synthetic data.** Real enterprise corpora aren't shareable and don't come with *exact required-evidence labels or controllable defects*. A generated fictional organisation gives both: I know precisely which sentences entail the answer, and I can remove, age, contradict or distract them with seeded, deterministic transforms.
3. **The key design move.** Gold answers, evidence labels and defect metadata live on the *evaluator side only*; policies and models see question text and chunk text. A test enforces it. Results are protected by manifests (SHA-256) so the historical record can't silently change.
4. **The LLM layer is built to be distrusted.** JSON mode plus strict schema parsing; every extracted claim must have a quote that is an exact substring of the chunk, a subject and value that occur in that quote as whole tokens, and an attribute from a closed 17-item vocabulary. A model failure is *never* reported as an evidence-based abstention.
5. **What I found.** Abstention separates policies; `budgeted` ties `hybrid-k7-suff` on quality and is *not* cheaper here; a local `qwen3:8b` did not significantly beat the deterministic reader on a 20-instance pilot (18/20 vs 20/20 on the budgeted policy, paired sign tests p ≥ 0.5).
6. **The engineering half.** From a single-user demo to a hosted, invite-only app: workspace isolation as the only authorization scope, scrypt passwords, server-side sessions, CSRF via an Origin allow-list, per-workspace runtimes, a bounded model queue, five PostgreSQL roles with minimal grants, migrations that *refuse* to move data without a verified backup, and a restore that replays account erasures so deleted users never come back.

### 5-minute version (for "walk me through your project")

Add to the above, in this order: the architecture picture (§2), one result with its caveat (§6), one security decision and the attack it blocks (§8), one defect you found by *rehearsal* rather than reasoning (§14, e.g. the migration gate table's owner), and the honest status: *application engineered and rehearsed on disposable stacks; real-host proof (Oracle kernel, Let's Encrypt, ARM64, model speed) still pending and explicitly gated.*

### If they hand you a whiteboard

Draw §2's picture: browser → Nginx (TLS, rate limits) → FastAPI backend (one worker) → PostgreSQL (five roles); backend → model gate → Ollama on the host. Then draw the five Docker networks and say, for each, who can talk to whom and *why the internet route of two of them is closed by a host firewall rather than by Docker alone*.

---

## 1. Project map — what was done, in order

| # | Work | What it produced | Key evidence |
|---|---|---|---|
| 0 | Stage 0 foundation | problem, 7 research questions, hypotheses H1–H6 each with a falsifier, metrics, systems, benchmark design | `STAGE0-FOUNDATION.md` |
| 1 | Stage 1 design | audit of Stage 0; decisions D1–D8 (endpoint, unsupported-answer rate, leakage, novelty, budget fairness, evaluation reliability, answerability, baselines); 100-question pilot spec; milestones M1–M10 | `docs/STAGE1-*.md` |
| 2 | K1–K10 | deterministic generator; BM25 + trigram index with RRF; five policies; runner; evaluator with Wilson intervals and paired sign tests | `code/ebr/*`, `data/experiments/robustness_v3` |
| 3 | Day 2 | LLM reader/analyser, grounding, cache, ledger; local Ollama provider; 20-instance pilot | `docs/DAY2-RESULTS.md` |
| 4 | Day 6 | single-user application, then PostgreSQL + Docker + backup/restore + CI | `docs/DEMO.md`, `docs/DEPLOYMENT.md` |
| 5 | Phase 1 | per-user workspaces, roles, gated migrations, erasure log, preflight | migrations 0003–0005, `deploy/preflight.py` |
| 6 | Phase 2 | invite-only accounts, sessions, lockout, runtimes, model queue, admin CLI | `code/ebr_api/{auth,runtime,admin}.py` |
| 7 | Phase 3 | React journey, allow-listed model transport, Nginx limits, hosted TLS, model gate, network split, host firewall, smoke test | `docs/FINAL-REPORT-PHASE3.md` |
| 8 | OCI package | 15 approval-gated stages, off-box backups with paired erasure logs, restore drill, model + queue benchmarks | `docs/OCI-PROVISIONING.md` |

**Numbers to know cold:** 17 attributes · 5 policies · RRF k=60, top-50 · BM25 k1 1.2, b 0.75 · 586 LLM calls = 552 ok + 34 grounding rejections + 0 parse errors · 18/20 vs 20/20 · 1944 Python tests (PostgreSQL) / 1787 (clean Linux) · smoke 46/46 · isolation matrix 35/35 · 5 PostgreSQL roles · scrypt N=2^15 · sessions 12 h idle / 14 d absolute · lockout after 5 failures · queue depth 10 · wait 90 s · question deadline 240 s · proxy timeout 430 s = 90+240+90+10 spare.

---

## 2. Whiteboard: the whole system

```
                           RESEARCH CORE (code/ebr, stdlib only, frozen)
   world model ─► rendering ─► corpus ─► questions ─► defects ─► splits        (evaluator side: gold, EU labels, defect metadata)
                                   │
                                   ▼ public data only (question text, chunk text, 17-attribute vocabulary)
   index (BM25 + trigram Dice, RRF k=60) ─► policies: bm25-k3 | hybrid-k3 | hybrid-k3-suff | hybrid-k7-suff | budgeted
                                   │ reader + analyser: deterministic  OR  LLM (strict JSON + mechanical grounding)
                                   ▼
   runner/evaluator (gold used ONLY here) ─► Wilson CIs, paired sign tests, manifests (SHA-256)

                           APPLICATION (code/ebr_api + frontend)
   browser ─https─► Nginx ─► FastAPI (one worker) ─► PostgreSQL 16 (roles: owner/migrator/runtime/admin/backup)
                               │ per-workspace runtime: index snapshot, answer cache, ledger
                               │ model queue (10 waiting, 90 s wait, 240 s per question)
                               ▼
                         model gate (Nginx: POST /api/chat, GET /api/tags only) ─► Ollama on the host (bound to the Docker bridge)
```

Networks (all pinned): `web` (frontend↔backend, internal), `private` (postgres, migrate, backend, admin; internal), `model` (backend↔gate; internal), `edge` (frontend, published ports, no masquerading), `egress` (gate only, no masquerading). The backend listens on its `web` address only. The host firewall closes the internet/host/LAN routes of `edge` and `egress`.

---

## 3. The research problem (be able to teach this)

### What problem, in plain words
A RAG system can retrieve *relevant* text and still lack the *one fact* it needs. If it answers anyway, that's an **unsupported answer** — worse than saying "I don't know". The question: can a policy that tracks whether its evidence is **sufficient** decide *when to retrieve more, when to answer, and when to abstain*, giving a better quality–cost trade-off than (a) single-shot hybrid retrieval and (b) iterative "agentic" retrieval, **without** increasing unsupported answers?

### Research questions and hypotheses (Stage 0)
Seven RQs (sufficiency estimation, stopping behaviour, defect sensitivity, abstention quality, conflict handling, source heterogeneity, robustness across models/backbones). Six hypotheses, **each with a falsifier**:

| ID | Claim | Falsified if |
|---|---|---|
| H1 | The evidence-aware policy's quality–cost frontier dominates both baselines' | a baseline's frontier is at or above it over the whole shared cost range |
| H2 | Its unsupported-answer rate is no higher at matched cost | significantly higher at any matched point |
| H3 | Iterative agents waste cost on already-answerable or unanswerable questions | most extra cost converts wrong→right |
| H4 | Outdated and conflicting evidence hurt more than missing or irrelevant | similar increases |
| H5 | Sufficiency-driven abstention beats confidence-only abstention (AURC) | confidence-only matches/beats it |
| H6 | The advantage is largest for multi-source questions | same or larger on single-source |

**H1+H2 are the primary claim; H3–H6 explain why.** *Interview point:* "a hypothesis you can't falsify isn't a hypothesis"; I wrote the falsifier first.

### Primary endpoint and guardrail (Stage 1, D1–D2)
- **D1:** normalised area under the *task-success vs log-cost step frontier*, over the cost range both families share, compared to the **envelope of all baseline configurations**. Step function, *no interpolation* ("claims only what a configuration achieved"); if the cost ranges don't overlap the endpoint is **undefined** and a matched-point table is reported instead.
- **D2 guardrail:** **UAR_all = unsupported answers / all scored instances**. "Unsupported" is defined *without reference to correctness*: an answer whose claims aren't entailed by what it cited. A system that wins on the frontier but fails the guardrail does **not** support the claim.
- Why two numbers: otherwise a policy could "win" by answering recklessly cheaply.

### Defects as experimental factors
`missing`, `outdated`, `irrelevant` (distractors), `conflicting` — applied by deterministic, seeded transforms *on top of* a frozen clean corpus, never by editing it. A defect that removes every complete evidence set flips the gold label to **abstain**. (Only *missing* has been evaluated end to end; the others are specified.)

### Gold and answerability (D7)
Three response classes: `answer`, `abstain`, `answer_with_conflict`. Outdated-only evidence with **no visible signal** ("silent staleness") is **not scored** — no system can detect it from the corpus, so scoring it would measure luck; it's reported separately as a vulnerability rate. *Great interview detail:* showing you refuse to score what is unscorable.

### Leakage control (D3)
A table of who may see what: question text and the public precedence policy for everyone; the corpus only via `search`; gold, EU labels and defect metadata **never** reach a system. R0 (closed-book) must score near zero on a fictional corpus — that doubles as a leakage check.

### Evaluation reliability (D6)
Deterministic scoring wherever possible (normalised value match); model-based judges (claim support via NLI + LLM) only after validation against human labels on a held-back sample (thresholds: agreement ≥ 90%, Cohen's κ ≥ 0.75; fallback-judge rate must stay < 10%, else fix the output contract).

### Baselines (D8) and novelty (D4)
R0 closed-book, R1 oracle evidence, R2 oracle + defect chunks (diagnostics); B1 hybrid single-shot, B1-A with confidence threshold, B2 ReAct-style agent with step limit, B2-A, and a published adaptive method (B3). **Novelty is treated as a hypothesis, not a claim**: deciding *whether/when* to retrieve (Adaptive-RAG, FLARE, DRAGIN, Self-RAG…) and learning *when to stop* (Stop-RAG) are prior art; close overlap with budget-aware work must be read in full before any novelty sentence is written.

---

## 4. The benchmark generator (K1–K9)

**What:** a fictional organisation ("world model": teams, services, APIs with versions, policies, incidents, people, a timeline) → facts with history → rendered into documents (docs, issues, meetings, API specs, tables) → questions → gold → defects → splits. Every rendered fact carries its **evidence-unit (EU) ID**, which is what makes the required-evidence set exact.

**Why deterministic and stdlib-only:** reproducibility is the product. Same seed → same bytes. Content hashes freeze artefacts; `manifest.json` (SHA-256 per file) protects experiment folders (`robustness_v3`: 128 files; `llm_local_qwen3_8b_dev20_v1`: 13 files). *"Can you prove nobody changed the results?"* — Yes: the manifests verify and the pre-LLM code files match their recorded SHA-256 listing; the only edits to the record are labelled errata.

**Question taxonomy (pilot spec):** T1 single-fact (15), T2 same-source multi-hop (12), T3 cross-source multi-hop (20), T4 temporal (14), T5 comparison (12), T6 aggregation (12), T7 unanswerable by construction (15) → 100 base questions; T1–T6 world-answerable (85), T7 not (15). The deployed application handles **fact lookup only** (T1-like).

**Why synthetic — and its risks (say these before they do):** generated text is unrealistically clean (mitigation: styles/noise, human review); the generator LLM might "know" the facts (fictional entities; R0 must be near zero); the same model family writes and answers (use different families, check rankings with a second generator); shortcuts (adversarial filtering of questions B1 k=1 can answer); poor transfer (a small hand-labelled external check set). **What I did not do:** the external validation set; second generator; real enterprise text. State that.

**Deviation to admit:** the K10 experiments use **16-token chunks** (the spec value is 200), so they are *not* comparable with the pilot spec's numbers.

---

## 5. Retrieval and the policies (K10)

### Index
- Text is normalised by the index itself (lower-case, non-alphanumerics → space).
- **BM25** `k1 = 1.2`, `b = 0.75`, integer-scaled scores, ties broken by `chunk_id` (so rankings are bit-reproducible).
- **Trigram similarity** (Dice) as the second leg — a stand-in for a dense retriever, because the stack is **standard-library only**.
- **RRF fusion** `k_rrf = 60`, top-50 of each leg, computed in exact rational arithmetic (`fractions.Fraction`) so there are no floating-point ties. No reranker.
- *Why not embeddings + cross-encoder (the spec names them)?* Stdlib-only was a deliberate trade for exact reproducibility and zero downloads; the cost is that "hybrid" here is lexical+trigram. Listed as a limitation and as the main "robustness of backbone" gap (RQ7).

### The five policies
| Name | Behaviour |
|---|---|
| `bm25-k3`, `hybrid-k3` | single-shot, **answer whenever any candidate statement is found** (answer-biased baselines: no sufficiency check) |
| `hybrid-k3-suff` | one hybrid search of 3, then the **sufficiency rule** (can abstain) — the *fair* single-shot baseline |
| `hybrid-k7-suff` | same with 7 chunks |
| `budgeted` | retrieve **1, then 3, then 7**, stopping the first time evidence is sufficient; on the last round it uses the analyser's focus query; abstains when the budget is spent |

### The sufficiency rule `decide()` (be able to recite it)
Given the analysed question (subject, attribute) and the statements seen so far:
1. subject or attribute not recognised → **unanalysable**: abstain (more retrieval can't help);
2. collect statements matching *both* subject and attribute; if they agree on **exactly one value** → **answer**;
3. none → **insufficient** ("no retrieved statement gives the asked attribute"); several different values → **insufficient** ("matching statements disagree").
`budgeted` = loop of `decide()` over the schedule; the sufficiency baselines are `decide()` after one search.
*Insight:* conflict → abstain is the conservative choice; the application reports it as `conflicting_evidence`.

### Reader and analyser
Deterministic: rule-based extraction of (subject, attribute, value, quote) statements and cue-lexicon question analysis, corpus-aware. LLM versions replace both behind the same interface (§6). Different architectures (corpus-aware vs query-only) mean abstention and cost aren't directly comparable — documented in `ebr/llm/LIMITATIONS.md`.

### Why abstention is what separates the policies
Answer-biased baselines have no "I don't know" path: given missing evidence they still pick the best-looking candidate, so they answer 99–100% of questions that should be refused (task success 0.00–0.01). The `*-suff` policies and `budgeted` refuse correctly (1.00) with no wrong answers. *That's the result that is real.*

---

## 6. The LLM layer, the pilot, and what the results do and don't say

### Design (`code/ebr/llm`, `code/ebr_live`)
- **Provider-neutral interface;** fake and replay providers for offline tests; the real one is `ebr_live/ollama.py` (off by default; thinking off via `think:false`; context 4096; JSON mode; temperature 0; seed 0; latency recorded; local price 0).
- **Prompts are pinned by SHA-256** (`analyse.v1`, `read.v1`) and the hash is part of every cache key and every stored query record. Changing a prompt changes the hash, so results can't silently mix.
- **Two roles only:** an *analyser* (question → subject + attribute from a closed list of 17) and a *reader* (chunk → statements). **There is deliberately no LLM answerer and no LLM sufficiency judge** — `decide()` stays deterministic. So the system can never "make up" an answer; it can only *select* a verified statement.
- **Strict parsing:** exactly one JSON object of the expected shape — prose around it, a markdown fence, extra/missing keys, wrong types, floats or duplicate keys all raise `ParseError` and the response is unusable.
- **Mechanical grounding** (per claim, reasons are an enumerated list): `empty_field`, `attribute_unknown`, `quote_not_in_text` (the quote must be an **exact substring** of the chunk), `subject_not_in_quote`, `value_not_in_quote` (both as **whole tokens**, so `30` is not supported by `2026-09-30`), `duplicate`, `subject_not_in_question`. These are code, not a judge — "a model can be right in shape and still invent; these checks stop an invented fact from becoming evidence."
- **Vocabulary independence:** the 17 attribute descriptions were written *independently* of the deterministic cue lexicon (no shared cue words), so the model can only identify an attribute by understanding the description. A test enforces it. Ids are unchanged (they're the shared schema).
- **Cache:** content-addressed on (model config, request) — identical chunk text → identical request → cache hit, which is why analyser calls dominate fresh work when only wording changes. **Truncated/incomplete answers are billed and ledgered but never stored.** The cache makes a run *replayable* (`cache.jsonl`), not *reproducible by rerunning* (local models aren't perfectly deterministic).
- **Ledger:** one entry per call whatever served it; integer micro-USD costs (no floats); outcome per call: `ok`, `parse_error`, `provider_error`, `grounding_error`, `empty_response`. A **model failure is never reported as an evidence-based abstention** (abstention category `model_failure` vs `no_evidence`).

### The Day 2 pilot (`docs/DAY2-RESULTS.md`)
Setup: `qwen3:8b` (Ollama default 4-bit, 5.2 GB), 20 of 36 dev instances picked deterministically by round-robin over (type, condition): 7 should be answered, 13 should abstain; standard wording; 16-token chunks; deterministic reader/analyser rerun on the same 20 as the comparison. **Nothing in it was used to tune anything.**

| Policy | Task success LLM / det. | Wrong answers LLM / det. |
|---|---|---|
| bm25-k3 | 6/20 / 7/20 | 14 / 13 |
| hybrid-k3 | 5/20 / 6/20 | 15 / 14 |
| hybrid-k3-suff | 17/20 / 19/20 | 2 / 0 |
| hybrid-k7-suff | 18/20 / 20/20 | 2 / 0 |
| budgeted | 18/20 [0.70–0.97] / 20/20 | 2 / 0 |

- Paired sign tests: p between 0.50 and 1.00 — **no significant difference**. All LLM losses are on the 7 answerable instances.
- **586 calls: 552 ok, 34 grounding errors, 0 parse errors, 0 empty, 0 provider errors.** JSON mode never failed. All 34 rejections were `subject_not_in_quote`: the model wrote the *canonical* entity name ("Team Tern") instead of the name as written in the sentence ("Tern"). The verifier rejected them, as designed.
- Reader quality vs evidence units: recall 0.75 (71/95), precision 0.86 (71/83). Two answerable losses were over-wide value spans ("weekly on-call rotation" for "weekly"; "260 days" for "260") that pass grounding (the text is in the quote) but are scored wrong. One question over three conditions lost to an attribute confusion ("policy duration" read as `retention_days`, not `value_days`).
- Tokens: 247,692 in / 19,938 out across all calls, but only 65 calls (27,502 / 2,531) hit the model — **the cache served 521 of 586**.
- **Erratum (found Day 5):** Ollama listens on IPv4 only; on Windows `localhost` resolves to `::1` first, so *every request waited ~2 s* for the IPv6 attempt to fail. All absolute latencies in that document include ~2 s/call of connection overhead; token counts, outputs, grounding and comparisons are unaffected. The fix: connect to loopback addresses directly (still loopback-only, same Host header). The experiment folder was **not** edited (its manifest still verifies) — the correction is a labelled erratum. *Strong story about integrity.*

### Earlier deterministic findings (`robustness_v3`: 5 world seeds × 2 chunk settings × 2 wordings)
1. Abstention separates the policies (see §5).
2. `budgeted` matches `hybrid-k7-suff` in quality (task success 1.00 on clean questions, n=400, standard wording) and is **not cheaper** here: on clean questions it often stops after one round (1.68 retrieval calls on average) but on missing evidence it spends all three rounds (2.9 calls; cost proxy ≈479 vs ≈228 for `hybrid-k7-suff`).
3. **Wording robustness is the weak point.** With held-out question wording the deterministic analyser recognises far fewer attributes (attribute recognition 43.5%) and the sufficiency policies over-abstain (task success ≈0.81, over-abstention ≈0.55 on clean questions) — without making wrong answers.

### Why H1/H2 are still unproven (say this unprompted)
No frontier exists: one point per policy, no matched-cost comparison; cost is a **call-count proxy** and local inference is free, so a priced comparison is impossible; 20 instances with 7 answerable have no power (sign tests not significant); unsupported-answer rates are computed over very different numbers of answers (2 of 19 vs 2 of 7) so H2 can't be supported or refuted; H3–H6, outdated/conflicting/irrelevant defects, confidence-only abstention, multi-source questions and a second model/backbone are untested; the analyser architectures differ. **Next experiment (pre-declared):** held-out wording on all 36 dev instances, then the held-out split once; freeze model, prompts, vocabulary, reader, verifier; paired Wilson/sign tests; repeat once for run-to-run variation; add a second local model as robustness check *without choosing the final model from it*.

### Threats to validity (have the list ready)
Size/power; ceiling effect (standard wording is what the deterministic system was built for); architecture mismatch; one model/one run; only the *missing* defect evaluated; synthetic templated text and 16-token chunks; string-match correctness and a stand-in for "supported"; a fixed deterministic sample with no T7; no LLM answerer; prompts and vocabulary written once before any measurement (errors may reflect those choices as much as the model).

---

## 7. The application (what a question does, end to end)

1. **Ingest** (`POST /documents`): title + text (≤200,000 characters, ≤200-char titles, control characters rejected); chunked (default 200 tokens); stored per workspace; the index is rebuilt and **swapped atomically** (a concurrent query sees the old or the new snapshot, never a half-built one); a **content-addressed corpus version** is recorded.
2. **Ask** (`POST /query`, policy `hybrid-k3-suff` or `budgeted`): analyser → retrieval → reader → `decide()` → either an answer with **verified citations** (each quote is checked to occur in the chunk, and flagged `quote_verified`) or an abstention with a reason: `no_evidence`, `conflicting_evidence`, `unrecognised_question`, `model_failure`.
3. **Record:** every query is stored with its corpus version, policy, model config, prompt hashes, evidence and usage; history survives document deletion (stale answers are marked) and is **kept 30 days**.
4. **Delete:** a document (optionally with its history), one history entry, or all history.
Limits to state honestly: **fact lookup only** (17 attributes, one fact per sentence, entity named in the sentence); documents must be written for the extractor; "no evidence" means *the retrieved chunks do not state it*, not that the fact is absent; prompt injection through documents is possible in principle — grounding limits the damage (only verbatim, whole-token, in-vocabulary statements can become answers; the model has no tools) but it's not a defence.

---

## 8. Security design (multi-user hosting)

### Threat model in one breath
Invited but possibly curious users; the internet; a compromised container; a malicious web page in a user's browser; an operator mistake. **Not** in scope: a compromised host/root, nation-state, side channels.

### Isolation = one authorization scope
- A **workspace** per account; every operation takes a `WorkspaceContext` derived from the **session only** — never from a request field. Request bodies are *closed* (unknown field → 422), so `workspace_id` in a body is rejected.
- Another user's object (query id, document id) is a **plain 404**, indistinguishable from "doesn't exist" — no enumeration oracle.
- The index, cache, ledger and reader are **per workspace**; a lazily created registry (single-flight creation, idle eviction after 1 h, existence validation every 10 s). *Why:* a shared index would make cross-tenant leakage one bug away.
- A test suite asserts isolation across every route and also at the SQL level (workspace columns `NOT NULL`, composite keys, privileges).

### Authentication
- **Invite-only**; admin CLI creates one-time links (token in the **URL fragment**, so it never reaches a server log or a Referer header; 7-day default; single use).
- **scrypt** (N=2^15, r=8, p=1, 16-byte random salt; parameters are stored in the hash string so they can be raised later). Password policy: length bounds (after NFKC normalisation), a common-password list, at least 4 distinct characters, not the e-mail address or its local part, no control characters.
- **Server-side sessions**: a random 256-bit token, **only its hash stored**; 12 h idle, 14 d absolute; touch interval 5 min; logout ends the session; a password change ends all *other* sessions. Cookie `__Host-ebr_session`: HttpOnly, Secure, SameSite=Lax, Path=/, no Domain (the `__Host-` prefix forbids Domain overrides and requires Secure).
- **Login failures are one answer** (`401 invalid_credentials`) for unknown user, wrong password, locked and deactivated accounts; the same hashing work is done in every branch ("timing equalisation") so response time doesn't reveal which. Lockout: 5 failures → 15 min, doubling to 1 h; the unknown-user path writes to a never-created row so the "same work" holds.

### CSRF and browser-origin attacks
Unsafe methods require an **allow-listed `Origin`** (missing or foreign → 403). No CORS is enabled (no response is readable cross-origin). The `Host` header must be in an allow-list too — **DNS rebinding** defence (a foreign Host gets no answer from Nginx at all, `return 444`).

### Default-deny
An app-level dependency requires a session on **every** route except exactly four: `/health`, `/auth/login`, `/auth/accept-invite`, `/auth/accept-reset`. A new route is therefore protected *by default*, and a test pins the exact set of public paths, so making something public by accident fails the suite. Interactive docs are off and 404 at Nginx.

### Rate limiting (two layers)
Nginx per client address: password routes 6/min burst 5; everything else 20/s burst 40; JSON 429 with `Retry-After`. The application has its own per-client limiter and per-user lockout. **Real client IP:** the backend believes `X-Forwarded-For` only from `EBR_TRUSTED_PROXIES` (default none); Nginx *overwrites* it with `$remote_addr`; an edge proxy must be named explicitly (`--edge-cidr`), and ranges wider than /8 (IPv4) or /16 (IPv6) are refused. Tested with a second Nginx acting as the edge proxy: forged `X-Forwarded-For` ignored both directly and through the proxy; limits are per real client.

### Single worker (a constraint, not an oversight)
The model queue, per-workspace runtimes and rate limiters live **in process**; more than one worker is **refused at startup**. Scaling out would need a shared queue/limiter store — said plainly in §15.

### Other
Generic error bodies (no input echo, no stack traces, no versions in `Server`); security headers (CSP `default-src 'none'; script-src 'self' …`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer`, COOP/CORP `same-origin`, HSTS when hosted); body size cap 2,000,000 bytes; secrets only as mounted files, scanned for in env, process args, `/proc/*/environ` and logs of every container (none found); session cookie never appears in logs.

---

## 9. The runtime: queue, deadlines, and why the numbers are what they are

- **`ModelGate`:** one model call runs at a time (the local model is the bottleneck); **10 questions may wait** (`503 model_busy` + `Retry-After` beyond that); each waits **at most 90 s** (`503 model_busy_timeout`); **one running-or-waiting question per user** (`429 query_in_progress`). Refusals are *immediate*, so a busy model never blocks `/health` or ingestion.
- **`DeadlineProvider`:** a whole question gets **240 s**; after the deadline no new model call starts and the result is an honest `model_failure` abstention. One model call is capped at **90 s**.
- **Proxy timeout 430 s** — derived, not guessed: worst case = wait 90 + deadline 240 + one last call 90 = 420 s, plus slack. A test asserts `provider timeout + deadline + queue wait + 10 ≤ proxy timeout`, so changing one limit without the others fails.
- **Thread pool 64, queue depth cap 30:** every waiting question holds a thread; the cap keeps the queue far below the pool so health checks and ingestion always find a free thread.
- **Concurrent uploads** to one workspace → `WorkspaceBusy` (429); the index swap is atomic.
- **After a purge** the server drops that workspace's runtime within the validation interval (the admin CLI is another process, so "within seconds", not instantaneous — say that precisely).
- **Measured, not promised:** `deploy/oci/bench_queue.py` reports p50/p95 for N simultaneous users; "30 users" was **explicitly not claimed** — N simultaneous askers wait about N × one question.

---

## 10. The data layer: roles, migrations, backups, erasure

### PostgreSQL least privilege
Five roles: `ebr_owner` (owns objects; never logs in), and four login roles — `ebr_migrator` (acts as the owner via `SET ROLE` only to run migrations, 3 connections), `ebr_runtime` (the backend: data privileges only, 20 connections), `ebr_admin` (the admin CLI, 3), `ebr_backup` (`pg_read_all_data`, reads everything, writes nothing, 2). Per-table grants live in **one reviewable file** (`ebr_api/roles.py`); the code **refuses undeclared tables** (a new table without a declared privilege set fails). Highlights: runtime can't `DELETE` users/workspaces, has **no DDL, no TRUNCATE**; `audit_log` is **append-only for every login role**; column-level `UPDATE` for runtime on only the password hash/failed-login/lock/last-login columns. *Why:* a compromised or buggy backend can't drop tables, erase accounts, or rewrite the audit trail.

### Migrations
`0001` initial, `0002` chunk index, `0003` auth core (users, workspaces, sessions, invites, audit), `0004` **expand** (adds nullable `workspace_id`, moves every existing row into a reserved **legacy workspace** `w_` + 32 zeros), `0005` **contract** (`NOT NULL`, composite keys, no defaults). Applied by a runner that serialises with an advisory lock, records checksums, and **refuses an edited applied migration and a database newer than the code**. The API never creates tables; at start it *waits for every migration to be recorded* then refuses to start if they aren't.

### The enforced gate (the most "senior" talking point)
Migrations 0004/0005 move user data, so the runner **refuses to run them** unless a *gate* exists. `deploy/db.py preflight` writes the gate only after, in order and stopping at the first failure: (1) no other client is connected; (2) it fingerprints the data (row counts and an md5 of the primary keys of documents, chunks, queries); (3) takes a backup; (4) **restores it into a scratch database and compares the fingerprint**; (5) verifies the data didn't change while it ran. The gate is **valid 15 minutes, single-use, for exactly that fingerprint**; the runner re-checks everything *under an exclusive lock at the moment it migrates* (expired, stale, used, other connection, or missing → refuse). Exception, established by looking not assuming: if the three data tables are empty at that moment there is nothing to lose. After migration `verify-migration` (read-only) proves nothing was lost or added, that every old row sits in the legacy workspace, and that the constraints exist; on failure it names the verified backup to restore. *Why enforce in code:* a runbook can be skipped at 2 a.m.; a runner that refuses can't.

### Backup and restore
`pg_dump --format=custom`, written as `*.partial`, checked with `pg_restore --list`, then renamed with a SHA-256 sidecar and a metadata file; never overwritten. Dumped as `ebr_backup` **over TCP**, because the official PostgreSQL image *trusts* local socket connections — over the network address the password is really checked (a test proves a wrong password is refused). A **restore never writes into the target directly**: it loads a staging database, verifies, replays erasures, re-applies owners and privileges (a dump carries none: `--no-owner --no-privileges`), then renames in one transaction; any failure or Ctrl+C drops staging and leaves the target untouched. Retention: backups kept **30 days** (newest verifying one is always kept).

### Account erasure that survives restores
A purge deletes the account and **everything in its workspace**, and is written to an **erasure log outside the database**: hash-chained, **identifiers only** (no e-mail, no text), as `intent` (forced to disk) → delete → `done`; a crash between the steps is repaired by `reconcile`. Every backup records the log's head (count + hash); **restore refuses a log that doesn't contain that entry**, replays the purges into the restored copy and verifies those accounts are absent. Tamper-evident, not tamper-proof (dropping lines *from the end* isn't visible in the file — hence the recorded head, and off-box **paired snapshots**, §13). The deletion delay is stated honestly: deleted data stays in older backups for up to 30 days.

---

## 11. Deployment architecture

### Containers (all application containers: read-only root, `cap_drop: ALL`, `no-new-privileges`, pid limits, non-root, base images pinned by digest)
`postgres` → `migrate` (one-shot; must succeed before the backend starts) → `backend` (FastAPI, **one worker**) → `frontend` (unprivileged Nginx). Overlays keep concerns separate and let the base file stay a safe single-user stack: `compose.roles.yaml` (least-privilege roles, accounts on, **admin container** on a profile that never starts with `up`, holding only its own secret and the host's `backups/` folder), `compose.hosted.yaml` (TLS, public name, ports 80/443), `compose.model.yaml` (model gate). Secrets are **files** mounted as Docker secrets, never environment values.

### Networks (why five)
`private` (internal): postgres, migrate, backend, admin — **the frontend isn't on it, so it can't reach PostgreSQL**. `web` (internal): frontend ↔ backend only; the backend **listens on its `web` address only** (not `0.0.0.0`), so the model gate, which shares the `model` network with it, finds nothing listening. `model` (internal): backend ↔ gate. `edge`: frontend only, publishes 80/443. `egress`: gate only, the single route to the host. All addresses are pinned so firewall rules can name them — and restart order can't swap them (§14).

### Nginx
Per-client rate limits (above); a `default_server` that drops (444) any Host not in the allow-list; security headers via an include repeated in every location (Nginx drops inherited `add_header` in a location that sets its own — a classic trap); `client_max_body_size 2m`; API docs 404; assets cached immutably, `index.html` never cached; `proxy_read_timeout 430s`; the backend name resolved at request time through Docker DNS so a recreated backend is found. **Hosted rendering** (`deploy/hosted.py`) reuses the application locations *verbatim* between markers (so they can't drift), adds TLS 1.2/1.3, HSTS, HTTP→HTTPS redirect with an ACME path, session tickets off, exact public name as the only Host.

### The model path (how a container reaches Ollama without having a route to anything else)
backend → **allow-listed transport** (`ebr_api/model_transport.py`: a **literal private IP** — loopback, link-local or RFC 1918/ULA; names, `0.0.0.0`, multicast, reserved and public addresses refused at construction; fixed port 11434; **only `POST /api/chat` and `GET /api/tags`**; **no redirects, no proxy env, peer address checked before sending, request ≤1,000,000 and response ≤8,000,000 bytes**; it's the only `ebr_api` module allowed to import network libraries — a test enforces it) → **model gate** (Nginx forwarding exactly those two requests; everything else 403; 1 MB body cap; no spooling to disk; `max_fails=0` upstream) → Ollama on the host, **bound to the Docker bridge address only** and firewalled so only the gate may reach it. Defence in depth: even a compromised backend can't `pull`, `delete`, `create` or `copy` models, because the *gate* refuses (verified: 8 forbidden requests → 403).

### The host firewall — and the important lesson
Docker alone did **not** remove the internet/host/LAN routes of the two non-internal networks on the Docker Desktop kernel (masquerading off was not enough). `deploy/model_firewall.sh` adds two chains (`EBR-MODEL-IN` on `INPUT`, `EBR-MODEL-FWD` hooked into `DOCKER-USER`) that: allow loopback and established traffic; allow the gate address alone to the model port; drop other traffic from the gate's and edge networks to the host; drop **new outbound** connections from those networks (`! -d` their own subnet, so traffic *inside* a network is untouched); drop everything leaving the `model` network. It prints rules by default, applies only with `--apply` as root, exits non-zero if `iptables` is missing, and `--remove` takes it out. **`deploy/oci/firewall_selftest.sh`** proves it on *the host's own kernel* with throw-away networks — with a **control first** (without the rules the containers *can* reach the internet, so a pass means something) — and cleans up on any exit. *Honest caveat:* verified on Docker Desktop's Linux VM; the Oracle-kernel run is a gated stage that has not happened.

---

## 12. How it was tested (and why you can trust the numbers)

| Layer | What | Result |
|---|---|---|
| Unit/component | auth core, store, ids, roles, runtime, queue, transport, guards, admin CLI, erasure log, migrations | in the totals below |
| PostgreSQL integration | real database: isolation at SQL level, role privileges (positive *and* negative), gates, backup/restore, erasure replay, concurrent migrations | needs a disposable cluster; **1944 passed, 1 skipped** |
| Clean Linux container | no PostgreSQL, no Docker | **1787 passed, 159 skipped** (all skips PostgreSQL-only or Docker-dependent) |
| Static container checks | Dockerfiles, Compose, Nginx text, `.dockerignore` allow-list | part of the above |
| **Rendered** topology | `docker compose config --format json` over **all overlays together**: who shares a network, which are internal, what publishes ports, where the backend listens | part of the above (skips without Docker) |
| Frontend | 34 tests (static markup, stubbed `fetch`; no DOM library) + production build | pass |
| Disposable-stack E2E | `deploy/smoke_accounts.py`: invite → accept → login → upload → ask → citations → history → logout; isolation; concurrency; CSRF; sessions; expired/used invitations; Nginx 429; purge | **46/46** (stand-in model), **38/38** (no model) |
| Reachability | `deploy/check_isolation.sh`, from inside each container, allowed *and* forbidden | **35/35** |
| Rehearsals | migration from a real pre-accounts backup; restore + erasure replay; restart in worst order; reboot; certificate swap with a corrupt file; tampered/missing off-box files | all pass after fixes |

Principles worth saying aloud: **negative tests are the product** (the forbidden path must fail, tested by trying it); **a regression test must fail without the fix** (I proved it for the gate-owner defect by temporarily reverting the fix); **never accept a pre-change pass as proof of the post-change configuration** (I re-ran the whole smoke and matrix after every network change); **don't test a guard by exceeding it** when exceeding creates something billable (cloud quotas); **tools get tests too** (the benchmark, the smoke script, the sync script have oracle/useless/tamper tests).

---

## 13. The Oracle Cloud plan (decided, not executed)

- **Decisions:** Pay As You Go account, but only resources eligible for Always Free; home region Hyderabad (`ap-hyderabad-1`, one availability domain); one Ampere A1 instance **2 OCPU / 12 GB / 50 GB boot** (Oracle's current Always Free allowance, which changed from the 4/24 that older guides quote); Ollama on the host; DuckDNS + Let's Encrypt; Object Storage for off-box backups; 5–10 invited users; target ₹0/month.
- **PAYG ≠ free:** Oracle bills usage above the Always Free limits. **A budget alert does not stop spending** — Oracle describes budgets as soft limits that email. Prevention = not creating, and **quotas** (allowlist pattern: `zero compute-core quotas in tenancy` then `set compute-core quota standard-a1-core-count to 2 …`, memory 12, load balancers zero, VCN count 1, reserved public IPs zero, block storage 100 GB, backups zero, object storage 9 GB) — syntax and names verified against Oracle's quota reference — which only cover services that have quota names. **Never test a quota by exceeding it** (if it didn't work you'd have created a billable resource).
- **Capacity can't be pre-checked**: the only real test is pressing Create ("Out of host capacity" creates nothing). No auto-retry scripts.
- **Idle reclamation:** Oracle may reclaim an Always Free instance idle 7 days (CPU p95, network, and for A1 memory all < 20%). A quiet pilot looks idle; Pay As You Go reportedly avoids it (community reports, not documentation); backups are the mitigation either way.
- **Object Storage design (a good design-reasoning story):** no versioning and no retention rule (Oracle: they can't be combined, and retention would block the overwrites a naive design needs); the host's IAM can only **create** and **read** (PutObject needs `OBJECT_CREATE` for a new name and `OBJECT_OVERWRITE` for an existing one — we grant neither overwrite nor delete); **every name is unique**; each backup gets a **paired erasure-log object** named by the backup's stamp plus an hourly snapshot; a restore pairs them, refuses if the pair is missing, and refuses unless the newest snapshot **begins with** the paired one (append-only); retention is one 31-day lifecycle rule. Tested against an S3 server with real files, tampered and missing cases. A Pay As You Go account gets **10 GB** Standard free (the 20 GB figure is for never-upgraded accounts) — a correction I made after reading the page.
- **Stage discipline:** 15 stages, **22 explicit approvals**, each stage with "Expect", "Stop if", "Roll back"; the public NSG opening is *last* (port 80 first for the certificate, then 443), after the host firewall has been proven on the real kernel; a 45-minute `at` job auto-removes new firewall rules during the first apply.
- **Honest unknowns:** card authorization amount; whether trial credits survive the upgrade; public IPv4 price; Let's Encrypt for DuckDNS in practice; the firewall on Oracle's `nf_tables`; native ARM64; Oracle's S3 endpoint with rclone; model speed on 2 OCPUs (a benchmark with the application's own prompts and grounding exists; thresholds are *proposals* and passing is **not** a claim of suitability).

---

## 14. War stories (use the STAR shape: situation, what I did, result, what I changed)

Each one is real, was found by *running* something, and now has a regression test. Pick 3–4 and know them cold.

1. **The migration that failed only in the real sequence.** *Situation:* rehearsing the production path — restore an old backup into a fresh cluster, provision roles, run `preflight`, then migrate. *Problem:* the migration failed with `permission denied for table schema_migration_gates`. `preflight` runs as the bootstrap superuser and created the gate table owned by *itself*; the migrator (acting as `ebr_owner`) couldn't read it. All earlier tests had applied migrations as the superuser, so they never saw it. *Fix:* hand the table to `ebr_owner` when that role exists, plus a PostgreSQL test that **fails without the fix** (I reverted the fix temporarily to prove it). *Lesson:* test the *sequence* with the *real identities*, not each step with the strongest user.
2. **Restart order swapped two containers' addresses.** After `compose restart`, the backend wouldn't start: "address already in use". The frontend came up first, got the lowest free address on `web` — the backend's pinned one. *Fix:* pin **both** addresses; a test asserts every address on `web` is pinned and distinct. *Lesson:* pinning one side of a pair isn't pinning; I only found it because I tested the *worst* start order, twice.
3. **One failed IPv6 attempt took the model gate down for ten seconds.** The model host name resolved to IPv4 and an IPv6 address the gate had no route to; Nginx marked the upstream "temporarily disabled" and answered 502 to everyone. *Fix:* `max_fails=0` on the upstream. *Lesson:* names that resolve to several addresses + failure accounting = a self-inflicted outage.
4. **A 2-second tax on every model call.** On Windows `localhost` resolves to `::1` first; Ollama listens on IPv4 only, so each request waited ~2 s. I found it in a performance check on Day 5, **after** publishing latencies. *What I did:* fixed the provider (connect to loopback addresses directly, same loopback-only rule), and wrote a labelled **erratum** in the results document instead of editing the experiment folder (its manifest still verifies). *Lesson:* correct the record in the open; never rewrite history.
5. **Docker's own setting wasn't enough.** I disabled masquerading on the two non-internal networks and believed the internet route was closed; probing from inside the containers showed `8.8.8.8` still reachable on Docker Desktop. *Fix:* host firewall chains (`DOCKER-USER`), then a self-test that proves it with a control. *Lesson:* test reachability, don't infer it from configuration — and a Docker Desktop result proves nothing about another kernel.
6. **My firewall test found a hole in my firewall.** The self-test showed a neighbour container on the gate's network could reach the model port: the remote-host rule matched the whole subnet instead of the gate address. *Fix:* match the gate only. Earlier version also dropped *intra-network* traffic and would have blocked loopback users; both fixed and re-verified.
7. **The health check that Nginx rejected.** After hosting on a real name the backend answered its own health check with 421 (Host not allowed). *Fix:* the check presents the first allowed host. A unit test had to change too — it ran the check with an empty environment.
8. **Two test stubs on one Windows port.** Windows lets two listeners share a port when address-reuse is on, so a leftover stub silently answered for the new one and a test "passed" for the wrong reason. *Fix:* the stub refuses reuse. *Lesson:* a test that can pass for the wrong reason is worse than one that fails.
9. **A concurrency test that proved nothing.** Identical questions were served from the answer cache, so "two simultaneous questions" never reached the queue. *Fix:* unique question text per concurrent request so every call reaches the model path.
10. **The control that bit me.** While testing off-box tamper cases I appended a junk line to a disposable copy of the erasure log; the next purge **refused** ("entry has an unexpected shape"). The hash chain did its job against my own mistake — I moved the broken file aside and went on.
11. **"Removed" that wasn't.** `model_firewall.sh --remove` printed "removed" when `iptables` wasn't installed in the helper container, leaving 16 rules in place. I only noticed because I counted chains afterwards. *Fix:* the script now exits non-zero if `iptables` is missing. *Lesson:* a cleanup that can silently no-op must be verified, not trusted.
12. **A new vulnerability appeared on its own.** `npm audit --audit-level=high` was clean on 2026-11-17 and failed the next day (`picomatch` ReDoS, no fixed version, via `vite`/`vitest`). It's build-time only (the final image holds only the static bundle) but CI gates on it. *I did not weaken the gate*; I recorded it as an open decision for the owner.
13. **A budget alert isn't a brake.** Reading Oracle's docs I corrected my own earlier plan: budgets only email; quotas are the prevention; I also removed a proposed "negative quota test" because failure would create a billable resource.

---

## 15. Hard questions (answers you can give out loud)

### Research
**Q: Did your method work?** *The part I can defend:* on missing evidence the sufficiency-gated policies abstain correctly where answer-biased baselines answer 99–100% of what should be refused. *The part I can't:* a cost advantage — `budgeted` matches `hybrid-k7-suff` in quality and costs more on missing evidence (≈479 vs ≈228 cost proxy; it spends all three rounds, 2.9 retrieval calls on average). So H1/H2 are **unproven**, and I say so.

**Q: Why should I believe a synthetic benchmark?** You shouldn't generalise from it; its job is *exact labels and controllable defects*. I listed its risks, mitigations I did, and mitigations I did *not* (external validation set, second generator). Conclusions about real enterprise text aren't warranted.

**Q: Your LLM didn't beat the baseline — so what?** The pilot was 20 instances, 7 answerable, standard wording — the wording the deterministic system was built for, i.e. near ceiling. The informative experiment (held-out wording, where deterministic attribute recognition falls to 43.5%) is pre-specified but not run. A null on 20 instances is "no evidence", not "evidence of no effect".

**Q: What's your primary metric and why that shape?** Normalised area between step frontiers on log-cost over the shared range vs the baseline *envelope*; step function (no interpolation), undefined if ranges don't overlap; plus a guardrail on unsupported-answer rate. Because "cheaper and wrong" shouldn't count as a win.

**Q: How do you avoid leakage?** Gold/EU/defect data exist only on the evaluator side; policies see question text and chunk text; a test enforces the import/visibility boundary; the closed-book baseline must score ~0 on a fictional corpus.

**Q: How do you know your results haven't been altered?** `manifest.json` SHA-256 per file for each experiment folder; pre-LLM code matches a recorded hash listing; only labelled errata changed anything.

**Q: Why no embedding model/reranker?** Stdlib-only was a deliberate reproducibility trade (and no downloads). Cost: "hybrid" = BM25 + trigram. It's the main gap for RQ7 (robustness across backbones).

### LLM engineering
**Q: How do you stop hallucinated evidence?** Not with another model: with code. Strict JSON; each claim's quote must be an exact substring; subject and value must appear in it as whole tokens; the attribute must be in a closed vocabulary; failures are classified and counted. And the system has no LLM answerer — it can only *select* a verified statement.

**Q: What failed in practice?** 34/586 calls rejected, all `subject_not_in_quote` (canonical vs written name); over-wide value spans; one attribute confusion. JSON validity was 100%. The vocabulary is sensitive to model compliance — the system degraded *safely* (rejection/abstention), but those cost answers.

**Q: Why thinking off, temperature 0, seed 0?** Reproducibility and latency on a local model; and `think:false` is sent as a top-level parameter. Still not perfectly deterministic, hence the cache for *replay*.

**Q: Prompt injection?** Document text reaches the model. Grounding limits the blast radius (only verbatim, in-vocabulary statements can become answers; no tools), but I don't claim it's a defence.

**Q: Why cache by content?** Identical chunk text → identical request → hit; costs are measured per call whatever served it (ledger), so cost accounting isn't distorted by caching.

### Backend and security
**Q: Walk me through authentication.** Invite-only; one-time link with the token in the URL fragment; scrypt; server-side session with only the token's hash stored; `__Host-` cookie; Origin allow-list on unsafe methods; uniform failure answer + equalised work; lockout; default-deny dependency with four public routes.

**Q: What stops user A reading user B's data?** The workspace comes from the session, never from input; bodies are closed; foreign ids are 404; indices/caches are per workspace; the database has `NOT NULL` workspace columns and composite keys; tests cover every route and the SQL level.

**Q: Why one worker?** The queue, runtimes and limiters live in process; more workers would silently multiply the limits and split caches, so more than one is *refused at startup*. To scale out: a shared queue/limiter (Redis or the database) and sticky or stateless runtimes.

**Q: How do you handle a slow model?** Bounded queue (10), wait (90 s), per-user single question, per-call 90 s, per-question 240 s, immediate refusals with `Retry-After`; the UI shows queue state and overload. `/health` and ingestion never wait.

**Q: DNS rebinding?** A page on another domain re-pointed at 127.0.0.1 would be same-origin. Host allow-list at Nginx (444) *and* the API; Origin allow-list for writes.

### Databases
**Q: Why five roles?** Separation of duties: the runtime can't alter schema or erase accounts; the migrator is the only DDL path; backup reads everything but writes nothing; admin is a CLI role. Privileges in one declared file; undeclared tables fail.

**Q: Why expand/contract migrations?** To move existing rows into a legacy workspace safely: 0004 adds nullable columns and backfills, 0005 enforces. Combined with the gate, a failed run is recoverable.

**Q: Why replay erasures on restore?** Otherwise restoring a backup resurrects deleted users — a privacy failure. The log lives outside the database, is hash-chained, and every backup records its head.

**Q: What's in the audit log?** Security events (invites, logins, failures, purges), no content, no foreign keys so it survives purges; append-only for every login role.

### DevOps / cloud
**Q: Why five networks?** Least reachability: the frontend can't reach the database; the model gate can't reach the backend API; only two networks have any external route and the host firewall closes it. I probe every allowed and forbidden path from inside the containers (35 checks).

**Q: Why not just trust Docker's internal networks?** I tested: on Docker Desktop disabling masquerading did **not** close the route. Reachability is tested, not assumed.

**Q: Why DuckDNS?** A temporary free hostname for HTTPS (cookies are `Secure`/`__Host-`, so a bare IP won't do). It has no SLA; swapping to a real domain changes `EBR_DOMAIN` only.

**Q: Rollback?** Each stage has one; migration failure → restore the named verified backup; certificate deploy hook refuses a bad file and keeps the old one; the Windows stack remains the fallback; boot volumes are explicitly deleted on terminate.

**Q: Is it production-ready?** No — and I won't say so. The application is rehearsed on disposable stacks; the real-host proofs (Oracle kernel firewall, Let's Encrypt, ARM64, S3 endpoint, model speed) are pending and gated.

### Behavioural
**Q: Biggest mistake?** Publishing latencies before checking the IPv6 delay; the fix was to correct in the open (erratum), not edit the data. Also: assuming Docker's setting closed a route; I changed how I verify.
**Q: A time you pushed back / said no?** Refusing to score "silent staleness"; refusing to weaken a CI audit gate; refusing to claim 30-user capacity without a benchmark.
**Q: How do you decide when to stop?** Stage gates with explicit stop conditions written *before* acting.

---

## 16. Numbers cheat sheet

| Topic | Numbers |
|---|---|
| Retrieval | BM25 k1 1.2, b 0.75; RRF k 60; top-50 per leg; schedule 1→3→7 |
| Vocabulary | 17 attributes; 2 prompts (`analyse.v1`, `read.v1`) pinned by SHA-256 |
| Pilot spec | 100 base questions: T1 15, T2 12, T3 20, T4 14, T5 12, T6 12, T7 15 |
| Day 2 | 20 instances (7 answerable/13 abstain); 586 calls = 552 ok + 34 grounding; 18/20 vs 20/20; reader recall 0.75, precision 0.86; 65 real model calls, 521 cache hits |
| robustness_v3 | 5 seeds × 2 chunk settings × 2 wordings; budgeted 1.68 calls (clean), 2.9 (missing); cost proxy 479 vs 228; held-out wording: attribute recognition 43.5%, success ≈0.81, over-abstention ≈0.55 |
| Auth | scrypt N=2^15 r=8 p=1; sessions 12 h idle / 14 d abs; lockout 5 → 15 min → 1 h; invites 7 d; history 30 d; backups 30 d |
| Limits | body 2,000,000 B; text 200,000 chars; chunk 200 tokens; Nginx 6/min (burst 5) auth, 20/s (burst 40) API |
| Queue | depth 10; wait 90 s; per call 90 s; per question 240 s; proxy 430 s; threads 64; queue cap 30 |
| PG roles | owner + migrator (3), runtime (20), admin (3), backup (2) connections |
| Migrations | 0001–0005; gate valid 15 min, single-use |
| Transport | request ≤ 1,000,000 B; response ≤ 8,000,000 B; port 11434; 2 allowed requests |
| Tests | 1944 passed / 1 skipped (PostgreSQL) · 1787 passed / 159 skipped (clean Linux) · 34 frontend · smoke 46/46 and 38/38 · isolation 35/35 |
| OCI | A1 2 OCPU / 12 GB / 50 GB boot; free object storage on PAYG 10 GB; lifecycle 31 d; 15 stages; 22 approvals; LE: 50 certs/registered domain/week, 5 duplicates/week, 5 failed validations/hour |

---

## 17. Don'ts, traps, and the honest answers

- **Don't say** the hypothesis is proven, the app is "production-ready", "30 users", "secure" without scope, or "Docker isolates it" without "and I probed it".
- **Don't say** the LLM "improved" anything — it did not significantly.
- **Don't oversell** the benchmark: synthetic, templated, 16-token chunks, one defect evaluated.
- **Don't claim** novelty: deciding when to retrieve and when to stop are prior art; the contribution is a *testable hypothesis* under a budget with exact evidence labels.
- **Don't hide** the errata (2 s delay; demo-curation disclosure in `DEMO.md`).
- If asked something you don't know: *"I didn't measure that; here is how I would."*
- Traps: confusing *retrieval recall* with *answer correctness*; calling the unsupported-answer rate a correctness metric (it isn't — correctness plays no part); saying "abstention = low confidence" (here it is *sufficiency*, which H5 tests against confidence-only).

---

## 18. System-design variants (be ready to extend it)

- **1,000 users?** Move queue, limiter and sessions to shared stores; multiple workers/replicas behind a load balancer; per-tenant index storage (e.g. object store + warm cache); a model-serving tier with batching/GPU and admission control; keep the model gate pattern; PostgreSQL with pooled connections and read replicas for history.
- **Swap Ollama for a hosted LLM?** Replace the transport behind the same interface; the allow-list becomes an egress proxy to one provider host; add cost ledger prices (the ledger already uses integer micro-USD); data-processing agreements; keep grounding (it's provider-independent).
- **Add embeddings/reranker?** Add a leg to the index and RRF; keep exact arithmetic; re-run the robustness study — that is RQ7.
- **SSO instead of invites?** OIDC at Nginx/app; keep the workspace-from-session rule; map IdP subject → workspace.
- **Multi-region/HA?** Primary/standby PostgreSQL with the same erasure-log discipline; replicate the log with backups; sessions in the DB make failover simple.
- **Better abstention?** Calibrate a sufficiency score and compare against confidence-only on AURC (H5); learn the stopping rule only if the simple prompted/fixed-threshold version shows signal (Stage 0 §10.3).

---

## 19. Self-test (answer out loud; the sections in brackets have the answers)

1. State H1 and its falsifier. [§3] 2. Why is the primary endpoint a step frontier over the *shared* log-cost range? [§3] 3. Define "unsupported answer"; why does correctness play no part? [§3] 4. What is leakage control and what enforces it? [§3, §4] 5. What does `decide()` return and when? [§5] 6. How does `budgeted` differ from `hybrid-k7-suff`? [§5] 7. Why does abstention separate the policies? [§5] 8. Name the grounding rejection reasons. [§6] 9. Why whole-token matching? [§6] 10. What did Day 2 show, in numbers? [§6] 11. Why is H1 unproven (give four reasons)? [§6] 12. Explain the 2-second erratum. [§6, §14] 13. What is a workspace? [§8] 14. How are sessions stored? [§8] 15. What blocks CSRF? DNS rebinding? [§8] 16. Why one worker? [§8, §15] 17. Derive 430 s. [§9] 18. List the five roles and one thing each can't do. [§10] 19. What does the gate check and why under a lock? [§10] 20. How does a restore keep erased users erased? [§10] 21. Why five networks? [§11] 22. What does the model transport refuse? [§11] 23. Why was Docker's internal setting not enough? [§11, §14] 24. What do negative tests prove that positive ones can't? [§12] 25. What is the difference between a quota and a budget? [§13] 26. Why no versioning on the backup bucket? [§13] 27. How are backups paired with erasure logs, and what does a restore refuse? [§13] 28. Which three defects were found by rehearsal and not by reasoning? [§14] 29. What would you do to scale to 1,000 users? [§18] 30. What is *not* proven? [PROJECT-STATUS.md §5]

## 20. Where to point in the code (when they say "show me")

| To show… | Open |
|---|---|
| the sufficiency rule | `code/ebr/systems/policies.py` → `decide`, `BudgetedPolicy.run` |
| hybrid retrieval | `code/ebr/systems/index.py` (RRF, exact fractions) |
| grounding | `code/ebr/llm/grounding.py` (reasons, `whole_token`) |
| prompts and their hashes | `code/ebr/llm/prompts.py` |
| workspace-scoped service | `code/ebr_api/service.py`, `runtime.py` |
| auth and sessions | `code/ebr_api/auth.py` |
| default-deny + guards | `code/ebr_api/app.py`, `guard.py` |
| role grants | `code/ebr_api/roles.py` |
| gated migrations | `code/ebr_api/migrate.py`, `deploy/preflight.py` |
| erasure log | `code/ebr_api/erasure_log.py` |
| model transport | `code/ebr_api/model_transport.py`, `deploy/model-gate.conf` |
| host firewall + self-test | `deploy/model_firewall.sh`, `deploy/oci/firewall_selftest.sh` |
| rendered-topology test | `tests/unit/test_network_topology.py` |
| smoke test | `deploy/smoke_accounts.py` |
| the plan | `docs/OCI-PROVISIONING.md` |

---

## 21. Completion, résumé lines, and technology-choice questions

### "How much of it is done?" — a 30-second honest answer
*"Building is about 90 % done and proving is about half done. The research design and the experiment instrument are complete and frozen; the application and its security are implemented and rehearsed on disposable stacks with about 1,900 passing tests. What is not done: the research hypothesis is unproven — one 20-question pilot showed no significant difference — and nothing has been deployed to a real cloud host, so the Oracle kernel firewall, Let's Encrypt, ARM64 build and model speed are unverified. The deployment plan is written as 15 approval-gated stages."* Table: [GUIDED-TOUR.md](GUIDED-TOUR.md) §2.

### Résumé bullets (every number is verifiable in the repository)
- Built a deterministic benchmark and experiment harness (standard-library Python) to test whether an evidence-sufficiency policy beats fixed top-k retrieval under a cost budget; results protected by SHA-256 manifests; five policies, exact-fraction rank fusion.
- Designed a strict-JSON LLM layer with mechanical grounding (verbatim-quote, whole-token and closed-vocabulary checks), content-addressed caching and an integer micro-USD cost ledger; ran a pilot on a local 8B model and reported a null result honestly.
- Turned the research core into an invite-only multi-user service (FastAPI, React, PostgreSQL, Nginx, Docker Compose): server-side sessions, CSRF origin checks, lockout, per-user workspaces, bounded model queue.
- Hardened it with five least-privilege PostgreSQL roles, gated expand/contract migrations, hash-chained erasure log with erasure-aware backups, five Docker networks, a model gate and a host firewall; verified with a 35-check reachability matrix and a 46-check end-to-end smoke test.
- Wrote and rehearsed a 15-stage approval-gated Oracle Cloud rollout plan with cost model, stop conditions and rollback; 1,944 Python and 34 frontend tests.

### Why this technology? (give the reason *and* the alternative)
| Choice | Reason | Alternative and why not |
|---|---|---|
| Python standard library for the research core | Reproducibility, no dependency drift, easy to audit determinism | NumPy/pandas: faster, but floats and library versions threaten bit-for-bit reproducibility |
| BM25 + trigram + RRF with exact Fractions | Cheap, explainable, no model; ties break deterministically | Dense embeddings: stronger recall but add a model, nondeterminism and a new variable (kept as future work, RQ7) |
| FastAPI | Typed request models, async-friendly, small | Django: heavier; Flask: fewer built-in validations |
| One worker process | The model queue, rate limiter and runtime registry live in memory; one worker keeps them correct | Several workers need shared stores (see §18) |
| PostgreSQL (SQLite for local demo) | Real roles and grants, concurrency, a proper migration path | SQLite cannot give per-role privileges |
| React + Vite | Component state machine for the login → upload → ask journey, easy tests | Server-rendered pages: simpler but harder to test the flow |
| Nginx in front | TLS, rate limits, headers, static files | Letting the app do it: duplicates and weakens separation |
| Ollama on the host, not in a container | Direct access to the CPU/GPU, simple model management | In a container: extra network hop and no benefit on one machine |
| Oracle Always Free A1 | ₹0 target, 2 OCPU/12 GB is enough for a small model | Cloud GPU: faster but not free; owner chose cost control |

### "What would you do differently?"
1. Run the held-out wording experiment *before* building the application, so the product follows the finding instead of preceding it.
2. Add a continuous-integration job for the Linux container suite from day one (Windows-versus-Linux differences such as line endings and POSIX permission bits only surfaced when the Linux run was added; `.gitattributes` now pins LF for Linux-executed files).
3. Write the reachability matrix before the network configuration (it found real defects; a test-first approach would have found them sooner).

### Three questions to ask the interviewer (shows maturity)
- "How do you decide when a negative research result is enough to stop an engineering investment?"
- "How do you verify isolation claims in your own infrastructure — configuration review or probing from inside?"
- "Who owns the decision to promote a pilot to production, and on what evidence?"
