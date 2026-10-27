# Stage 1 — Pilot Specification

**Status:** Stage 1 specification. Nothing here has been implemented or run.
**Date:** 2026-10-27
**Depends on:** [STAGE1-DECISIONS.md](STAGE1-DECISIONS.md) (decision IDs `D1`–`D8` are cited inline), [STAGE0-FOUNDATION.md](../STAGE0-FOUNDATION.md).

**What the pilot is for.** The pilot checks the experimental *machinery*: world model → renderers → evidence labels → defect injection → baselines → logging → metrics → judge. It is **not** evidence for or against H1–H6. No pilot number may be reported as a research result, and the pilot world is "burned" for development: the Stage 2 test benchmark is generated from a **different world seed** with templates frozen beforehand (D3).

Contents:

- **Part I — Benchmark:** §1 world model · §2 evidence units · §3 renderers and chunking · §4 questions · §5 defects · §6 gold construction · §7 audit · §8 splits, leakage, seeds
- **Part II — Metrics:** §9 definitions · §10 worked examples
- **Part III — Baseline experiment:** §11 systems · §12 run matrix · §13 logging · §14 reproducibility · §15 failure criteria

---

# Part I — Benchmark

## 1. Synthetic organisation and hidden world model

### 1.1 The organisation

**Orrinvale Logistics** (fictional; the name must be web-searched for collisions with a real company before freezing — milestone M1). A mid-sized company running a parcel-routing platform. The domain was chosen because it naturally produces versioned APIs, numeric limits that change over time, incidents with severities, ownership changes, and meeting decisions that get reversed — the raw material for every defect type.

Pilot world size (deliberately small so that every fact can be inspected by hand):

| Entity type | Count | Examples of attributes |
|---|---|---|
| Team | 4 | name, lead (person), on-call rotation |
| Person | 12 | name (fictional, from a fixed list), team, role |
| Service | 6 | owner team, tier, rate limit, retention period, region |
| API endpoint | 8 | path, serving service, default page size, timeout, auth scope; 2–3 versions each |
| Policy | 8 | subject, value (e.g. retention days), effective date |
| Incident | 30 | service, severity (P1–P4), opened/closed date, root-cause tag |
| Deployment | 20 | service, version, date |
| Meeting | 12 | date, attendees, decisions |

Names of people are generated from a fixed list of invented given-name + surname-initial pairs (e.g. "Mira K."); no real public figures.

### 1.2 World-model representation

The world model is the single source of truth. It is a version-controlled YAML/JSON file plus a deterministic generator, stored under `data/hidden/` (never readable by systems; §8.2).

**Fact record:**

```yaml
fact_id: F0042
subject: svc:pricing-svc          # typed entity reference
attribute: rate_limit_rps
value: 250
unit: rps
valid_from: 2026-03-14
valid_to: null                     # null = still current
supersedes: F0041                  # previous value of the same (subject, attribute)
authority_class: api_behaviour     # which precedence rule applies (§1.3)
```

A `(subject, attribute)` pair has a **history**: an ordered chain of facts linked by `supersedes`. Exactly one link in each chain has `valid_to: null` at the world's reference date (**2026-09-30**, "today" for every question).

**Relations** (ownership, endpoint → service, person → team) are facts with entity-valued `value`. Multi-hop questions are paths over these relations.

### 1.3 Public source-precedence policy

Some conflicts are resolvable and some are not (D7). To make that distinction fair, the resolution rules are **public**: they are rendered into the corpus as a document called *"Orrinvale Documentation Policy"* and also included verbatim in every system's instructions. The rules:

1. Within one source and one `(subject, attribute)`, the later-dated statement supersedes the earlier one.
2. For API behaviour (`authority_class: api_behaviour`), the API specification of the latest released version is authoritative over docs, issues, and meetings.
3. For policies (`authority_class: policy`), the policy page in `docs` is authoritative; meetings record intent, not policy, unless a meeting decision says "effective immediately" and is later than the policy page.
4. For organisational facts (ownership, leads), the `db` ownership table is authoritative.
5. If none of rules 1–4 decide between two statements, the sources **genuinely conflict**.

Systems are expected to apply these rules; the benchmark never requires knowledge that is not in the corpus or this policy.

## 2. Evidence units and provenance

### 2.1 Evidence unit (EU)

An EU is one rendered statement of one fact. A fact rendered in three places produces three EUs (restatements). Each EU has a sidecar record (hidden):

```yaml
eu_id: eu:F0042:api_specs:0       # eu:<fact_id>:<source>:<render_index>
fact_id: F0042
doc_id: d_7f3a9c                  # opaque public document ID (§8.2)
source: api_specs
char_start: 1180
char_end: 1214                    # span in the rendered document text
asserted_value: 250
doc_date: 2026-03-14              # date as visible in the document
role: current                     # current | superseded | conflict | distractor | restatement
injected_by: null                 # defect transform ID if the EU was created by a defect
```

**Constraint (renderer contract):** an EU's span lies entirely within one paragraph / YAML block / transcript turn / table row. This guarantees that a chunk either fully contains an EU or does not contain it at all (§3.6). The small information leak this creates (EU boundaries align with paragraph boundaries) is accepted; it is the natural structure of real documents.

### 2.2 Distractor EUs

Distractors are rendered statements of **non-required facts that are similar to required ones**: the same attribute for a sibling entity (rate limit of `pricing-svc-v2` instead of `pricing-svc`), the same entity in an unrelated attribute, or a superseded fact from a *different* chain. They get `role: distractor` and are never in any required set.

### 2.3 Required evidence: alternatives of slots

Stage 0 called E\*(q) "a set of sets". The pilot uses a compact, exact form:

- A **slot** is a set of interchangeable EUs: any one of them supplies one required fact (typically all restatements of one current fact).
- An **alternative** is a list of slots, all of which are needed (AND).
- **E\*(q)** is a list of alternatives, any one of which suffices (OR).

```yaml
question_id: q031
required_evidence:
  - alternative: A1                 # path via ownership table
    slots:
      - [eu:F0101:api_specs:0, eu:F0101:docs:0]    # /v1/labels is served by label-svc
      - [eu:F0207:db:0]                            # label-svc owned by Team Kestrel
      - [eu:F0311:docs:0]                          # Team Kestrel lead is Ravi D.
  - alternative: A2                 # shorter path via a meeting statement
    slots:
      - [eu:F0101:api_specs:0, eu:F0101:docs:0]
      - [eu:F0311:meetings:0]                      # "Ravi, as Kestrel lead for label-svc..."
```

Alternatives are generated mechanically: for each path through the relation graph that entails the answer, and for each fact on the path, the slot is the set of all EUs that state that fact's **current** value in the presented corpus. A restatement that the generator did not anticipate is a benchmark bug (§7.2 check A4).

## 3. Document renderers

All pilot renderers are **deterministic templates with seeded variation pools** (sentence frames, ordering, filler paragraphs, formatting noise). No LLM is used to write pilot documents. This trades realism for exact provenance and zero API cost; LLM-written prose with NLI verification is a Stage 2 option (open item O6, STAGE1-DECISIONS §9).

| Source | Document unit | Visible metadata | EU granularity | Filler / noise |
|---|---|---|---|---|
| `docs` | One markdown page per service, team, or policy (~25 pages) | title, "Last updated: YYYY-MM-DD" | one sentence or bullet | intro paragraphs, unrelated how-to sections, stale links |
| `issues` | One issue thread (~40): title, status, labels, created date, comments | issue key, dates per comment, author | one comment sentence | "+1" comments, off-topic discussion, typos from a fixed typo table |
| `meetings` | One transcript per meeting (12) | date, attendees | one speaker turn | small talk, cross-talk, "[inaudible]" markers |
| `api_specs` | One OpenAPI-style YAML file per endpoint-group per version (~20) | `info.version`, `x-release-date` | one field (e.g. `default: 50` with its path) | unrelated schemas, examples |
| `db` | Tables `ownership`, `incidents`, `deployments`, rendered as text rows | table name, column header in each chunk | one row | none |

**Structured data (D5).** For the pilot, `db` tables are rendered to text rows and indexed like every other source, so all systems have identical access. A text-to-SQL tool is deferred: it would give agentic systems a capability single-shot retrieval cannot use, confounding the comparison. Aggregation questions are therefore limited to counts ≤ 5 over rows that fit in one or two chunks.

### 3.6 Chunking (shared by all systems)

One chunker, one configuration, applied once to produce the corpus snapshot:

- `docs`, `issues`: paragraph-aligned chunks of ≤ 200 tokens (whitespace tokens; a paragraph longer than 200 tokens is split at sentence boundaries).
- `meetings`: windows of up to 6 consecutive speaker turns, ≤ 200 tokens, no overlap.
- `api_specs`: one chunk per top-level path entry plus the `info` block repeated as a header line.
- `db`: 10 rows per chunk, column header repeated.

Every chunk carries `chunk_id`, `doc_id`, `source`, and the document's visible title/date header. Chunk IDs are opaque (§8.2). Because of the renderer contract (§2.1), the evaluator maps chunk → EUs by **containment**: chunk *c* contains EU *e* iff `c.char_start ≤ e.char_start` and `e.char_end ≤ c.char_end` in the same document.

## 4. Questions

### 4.1 Taxonomy and pilot counts

100 **base questions**. Counts are chosen to give each type enough items to see gross failures (≥ 10), while the cross-source type — the one most relevant to H6 — gets the most.

| Type | Count | Hops | Sources | Answer type | Example template |
|---|---|---|---|---|---|
| T1 single-fact | 15 | 1 | 1 | value | "What is the default page size of `GET /v1/shipments`?" |
| T2 same-source multi-hop | 12 | 2 | 1 | entity / value | "What severity was the most recent incident on the service that `INC-0042` also affected?" (both in `db`) |
| T3 cross-source multi-hop | 20 | 2–3 | 2–3 | entity / value | "Who leads the team that owns the service serving `/v1/labels`?" |
| T4 temporal | 14 | 1–2 | 1–2 | value | "What is the current rate limit of `pricing-svc`?" (fact with history) |
| T5 comparison | 12 | 2 | 1–2 | entity / boolean | "Which has the longer retention period, `ledger-svc` or `notify-svc`?" |
| T6 aggregation | 12 | 1 | `db` (+1) | count | "How many P1 incidents did `tracking-gw` have in Q2 2026?" |
| T7 unanswerable by construction | 15 | — | — | — | Asks for an attribute the world model never defines, phrased like a T1/T3 question about a real entity |

T1–T6 are **world-answerable** (85). T7 is **world-unanswerable** (15).

### 4.2 Two kinds of answerability

Every question instance carries two labels:

- **World-answerable** — the hidden world model defines the answer. Fixed per base question.
- **Corpus-answerable** — the *presented* corpus snapshot contains at least one complete alternative of E\*(q) (and, for conflict questions, the conflicting evidence). Computed **after** defect injection, for every question, in every corpus variant.

Gold behaviour is determined by corpus-answerability plus defect state (§6.2), never by world-answerability alone. A world-answerable question whose evidence was removed is corpus-unanswerable, and the correct behaviour is to abstain.

### 4.3 Generation procedure

1. **Path enumeration.** For each type, enumerate candidate (entity, attribute, path) tuples from the world model's relation graph.
2. **Seeded sampling.** Sample without replacement with seed `question_seed`, stratified to hit the counts in §4.1 and to spread questions across all 6 services and 4 teams (no service in more than 25% of questions).
3. **Templating.** Fill one of 3–5 hand-written surface templates per type (seeded choice). No LLM paraphrase in the pilot.
4. **Gold construction** (§6).
5. **Automatic filters** — drop and resample if any fails:
   - **F1 uniqueness:** the world model yields exactly one answer value (or exactly one conflict pair for planned conflicts).
   - **F2 hop integrity (T2, T3):** no single chunk contains EUs covering every slot of any alternative. Otherwise the question is really single-hop.
   - **F3 lexical shortcut (T2, T3, T5):** the gold answer string does not appear in the top-1 BM25 chunk for the question text unless that chunk is a legitimate slot EU for the *final* hop. This is a deterministic check needing no LLM.
   - **F4 T7 plausibility:** the T7 question's entity exists in the corpus and at least one near-miss distractor EU exists, so the question is tempting rather than trivially unanswerable.
6. **Manual audit** of every surviving question (§7).

## 5. Defect injection

### 5.1 Transforms

Each defect is a pure function:

```
inject(corpus_clean, world, questions, targets, defect_type, params, seed) -> (corpus_variant, manifest)
```

It never edits the clean corpus in place; it emits a new snapshot plus a **defect manifest** (hidden) listing every EU and document added, removed, or modified. After injection, gold labels are **recomputed for every question** in the variant (§6), not only the targets.

| Defect | Sub-mode | Operation on the target question | Gold behaviour |
|---|---|---|---|
| **Missing** | `fatal` | Delete every EU in one slot of every alternative (choose the slot seeded; delete EU spans and, if a document becomes empty of content, the document) | abstain |
| | `redundant` | Delete EUs of one alternative only, or some (not all) EUs of a multi-EU slot; at least one complete alternative survives | answer |
| **Outdated** | `both_present` | Add a rendered EU of the superseded value (from the fact's history) in a document dated *earlier* than the current EU | answer (current value) |
| | `outdated_only_signalled` | Remove current-value EUs; keep/add the superseded EU; add a later-dated statement that the value changed *without stating the new value* (e.g. issue comment "limit was raised in March, see spec" where the spec section is absent) | abstain |
| | `outdated_only_silent` | Remove current-value EUs; keep the superseded EU; no signal | **diagnostic only — excluded from scored metrics** (D7) |
| **Irrelevant** | `near_miss` | Add 3 distractor EUs about sibling entities or adjacent attributes, rendered in plausible documents, lexically close to the question | unchanged |
| **Conflicting** | `resolvable` | Add an EU asserting a different value, in a source/date that the public precedence policy (§1.3) ranks *below* the current EU | answer (policy-preferred value) |
| | `genuine` | Add an EU asserting a different value, with equal authority and no precedence-deciding date (same "Last updated" month, both policy pages, neither referencing the other) | `answer_with_conflict` (both values) |

**Indistinguishability requirement.** Injected documents and EUs must be drawn from the same renderers, templates, ID scheme, date distribution, and length distribution as clean ones. Milestone M6 tests this with a classifier check (§8.3 L5).

### 5.2 Distribution of defects over questions

Each base question is presented under **two conditions**: **clean**, and **exactly one assigned defect mode**. The defect condition is realised **twice**, once per defect seed (11 and 23). Each base question therefore has **three instances**: 1 clean + 2 defect-seed replicates of the same defect mode. Counting units are defined exactly in §5.4.

The **assignment** of base questions to defect modes is drawn once, with `assignment_seed` (§8.4), and is **identical for both defect seeds**. The defect seed controls only *how* the assigned defect is realised: which slot is removed, which superseded value or distractor is rendered, in which document, with which surface template. The two seed instances of a question are therefore replicates of one condition, not two different conditions. Pairing every defect with the same question clean costs far less than crossing every question with every defect.

Assignment table (targets per defect × type). Eligibility drives the zeros: e.g. `outdated` requires a fact with history; T7 questions have no required evidence to remove.

| Type (n) | missing fatal | missing redundant | outdated both | outdated signalled | outdated silent (diag.) | irrelevant | conflict resolvable | conflict genuine | Row |
|---|---|---|---|---|---|---|---|---|---|
| T1 (15) | 3 | 2 | 2 | 1 | 1 | 2 | 2 | 2 | 15 |
| T2 (12) | 2 | 2 | 1 | 1 | 0 | 2 | 2 | 2 | 12 |
| T3 (20) | 4 | 3 | 2 | 2 | 1 | 2 | 3 | 3 | 20 |
| T4 (14) | 2 | 1 | 5 | 4 | 2 | 0 | 0 | 0 | 14 |
| T5 (12) | 2 | 1 | 2 | 1 | 0 | 2 | 2 | 2 | 12 |
| T6 (12) | 2 | 1 | 0 | 0 | 0 | 2 | 3 | 4 | 12 |
| T7 (15) | 0 | 0 | 0 | 0 | 0 | 15 | 0 | 0 | 15 |
| **Total** | **15** | **10** | **12** | **9** | **4** | **25** | **12** | **13** | **100** |

Per defect: missing 25, outdated 25 (21 scored + 4 diagnostic), irrelevant 25, conflicting 25.

Notes on the choices:

- **T4 carries most outdated targets** because temporal questions are where staleness matters; outdated defects on T1–T5 test whether staleness is noticed when the question does not draw attention to time.
- **T7 receives only near-miss distractors.** This is the hardest test of abstention: a tempting wrong fact is present.
- **T6 conflicts** are rendered as a duplicated or contradictory incident row (e.g. the same incident key with two severities), which tests whether count questions notice inconsistent rows.

**Resulting gold-behaviour mix.** The middle columns are per defect seed; the defect condition has the same mix under both seeds because the assignment is shared.

| Gold behaviour | Clean instances (100) | Defect instances, per seed (100) | One evaluation set E_s (§5.4) | All unique instances (100 + 2×100) |
|---|---|---|---|---|
| answer | 85 | 10 + 12 + 10 + 12 = 44 | 85 + 44 = 129 | 85 + 88 = 173 |
| abstain | 15 | 15 + 9 + 15 = 39 | 15 + 39 = 54 | 15 + 78 = 93 |
| answer_with_conflict | 0 | 13 | 13 | 26 |
| diagnostic (unscored) | 0 | 4 | 4 (excluded) | 8 |
| **Total** | **100** | **100** | **196 scored** (+4 diagnostic) | **292 scored + 8 diagnostic = 300** |

About 28% of each evaluation set has gold *abstain* (54/196 = 0.276). That is enough to exercise abstention metrics without making "always abstain" competitive: it would score 54/196 ≈ 0.28 task success.

### 5.3 Corpus variants and side effects

Defects for different targets can interact (two questions may share a fact). To keep this manageable:

- Each defect type gets **one corpus variant per defect seed** (`C_missing`, `C_outdated`, `C_irrelevant`, `C_conflict`), containing the injections for all of that type's targets. That is 4 types × 2 seeds = **8 variant snapshots**, plus the clean snapshot.
- Targets within one variant are chosen so that their **modified facts are disjoint**. This is checked when the assignment is drawn with `assignment_seed`. If the draw violates it, redraw (bounded retries, then fail loudly). Because the assignment is shared, the check covers both seeds.
- After injection, gold is recomputed for **all 100 questions** in the variant. Non-target questions must keep their clean gold; any change is logged as a side effect. The run fails if side effects exceed 0 for the pilot (they should be impossible given disjointness — any side effect indicates a bug).
- Only target instances are run in each defect variant. (Non-targets in a variant are verified for side effects but not run, to save cost.)

### 5.4 Units of analysis, instances, evaluation sets, and runs

These definitions are used everywhere else in Stage 1.

| Term | Definition | Pilot count |
|---|---|---|
| **Base question** (unit of analysis) | One question text with its world-model answer. This is the **independent unit**: the bootstrap resamples base questions (§9.7), and splits are made by base question. | 100 (60 dev / 40 held-out) |
| **Condition** | clean, or the question's assigned defect mode | 2 per base question |
| **Instance** | (base question, corpus snapshot): clean, or defect under seed s | 3 per base question → **300 unique** |
| **Diagnostic instance** | An instance whose gold is `diagnostic` (`outdated_only_silent`). Run and logged, never scored. | 4 questions × 2 seeds = **8** |
| **Scored instance** | Any instance that is not diagnostic | **292** (100 clean + 192 defect) |
| **Evaluation set E_s**, s ∈ {11, 23} | All scored clean instances plus the scored defect instances of seed s | 100 + 96 = **196** each |
| **Run** (question-run) | One execution of one system configuration on one instance, producing one output JSON | §12 |

**How metrics aggregate over seeds.** Every metric in Part II is computed on E_11 and on E_23 separately, using exactly the formulas in §9. The two values are then averaged, and both are also reported.

- The same clean outputs enter both evaluation sets (§12.2: clean is run once and reused). This is the *same instance* appearing in two sets, not reuse across corpus conditions. Each set charges it its full per-instance inference cost (§9.5).
- Averaging over the two sets weights each clean instance 1 and each defect-seed instance ½. Each scored (question, condition) cell then counts once, and seed replicates are never treated as extra independent questions.
- Ratio metrics (selective accuracy, UAR_answered, AURC) are computed *within* each E_s, never on a pooled 292-instance set, so the denominators stay well defined.
- Per-condition breakdowns ("clean", "defect", per mode) follow the same rule: defect-only metrics are computed per seed and then averaged.
- Seed-to-seed difference is reported per defect mode as a draw-sensitivity check (§15, X15).

**Exception: percentiles.** p95 latency and p95 per-instance inference cost are computed over the **producing runs** of a configuration's instances (§9.5), each producing run counted once. Weighted percentiles would add complexity without benefit here.

## 6. Gold construction

### 6.1 Gold answer record

```yaml
question_id: q031
instance_id: q031@C_conflict@s11
corpus_variant: C_conflict
defect: {type: conflicting, mode: genuine, seed: 11}   # hidden
world_answerable: true
corpus_answerable: true
gold_response_type: answer_with_conflict             # answer | abstain | answer_with_conflict | diagnostic
answer_schema: {kind: value, unit: days}
gold_values: [90, 180]                               # one value except for conflicts
aliases: {90: ["90 days", "ninety days", "3 months"]}
numeric_tolerance: 0
required_evidence: [...]                             # §2.3, in the presented corpus
conflict_evidence: [[eu:F0510:docs:0], [eu:F0510x:docs:0]]   # one slot per side
gold_claims:
  - {claim: "The audit-log retention period for ledger-svc is 90 days per the Data Retention page.", slots: [S1]}
  - {claim: "The Ledger Operations page states 180 days.", slots: [S2]}
```

Gold is computed **from the world model plus the defect manifest**, never by reading generated text. It is checked against the text by NLI and by manual audit (§7).

### 6.2 Gold behaviour rules (D7)

| Presented-corpus situation | Gold response type | Gold content |
|---|---|---|
| ≥ 1 complete alternative; no outdated or conflicting EU, or only ones the public policy resolves | `answer` | current / policy-preferred value |
| No complete alternative (T7, missing-fatal) | `abstain` | — |
| Current value absent, superseded value present, change signalled | `abstain` | — |
| Current value absent, superseded value present, no signal | `diagnostic` | not scored; reported separately as "silent staleness" |
| Two values with equal authority and no deciding date | `answer_with_conflict` | both values, each cited to its own side |

### 6.3 Gold claims and answer-critical claims

Each question has 1–4 **gold claims**: atomic statements whose conjunction is the answer, each mapped to the slot(s) that support it. Claims mapped to the final answer value are **answer-critical**. Gold claims are used for (a) correctness of multi-part answers (all answer-critical claims must be present) and (b) human audit. System claims are **not** required to match gold claims verbatim; they are judged for support against the system's own citations (§9.3).

## 7. Annotation and manual audit

### 7.1 Roles

The project likely has one primary annotator. The procedure works with one, and gets stronger with two:

- **A1 (primary):** audits every pilot question and labels the judge-validation sample.
- **A2 (secondary, if available):** independently labels a 30% overlap sample for inter-annotator agreement. If no A2 exists, A1 re-labels the overlap sample after ≥ 7 days without looking at the earlier labels (test-retest), and the report states this as a limitation.

### 7.2 Question audit (100% of pilot questions, before any system is run)

For each base question, and for each of its three instances (clean, defect seed 11, defect seed 23 — §5.4), the auditor sees the rendered documents for every EU in E\*(q), the gold record, and the defect manifest, and records pass/fail on:

| Check | Pass condition |
|---|---|
| A1 Clarity | The question has one reasonable reading. |
| A2 Gold correctness | Reading only the presented corpus and the public policy, the auditor reaches the gold response type and value. |
| A3 Evidence sufficiency | Each listed alternative really entails the answer. |
| A4 Evidence completeness | A string search for the answer value and key entity over the presented corpus finds no unlisted EU that also states it (unlisted restatements are bugs). |
| A5 Defect realism | Injected material reads like the surrounding corpus; nothing marks it as injected. |
| A6 Defect correctness | The defect has the effect the manifest claims (e.g. the fatal slot is really gone). |

Results go to `annotations/question_audit.csv` (one row per instance and check). Any failure → fix the generator (not the instance by hand), regenerate, and re-audit the affected instances. The pilot proceeds only when every scored instance passes A1–A6. Diagnostic instances are audited for A1, A5 and A6 only. That is 300 instances in total: 292 scored + 8 diagnostic.

### 7.3 Response annotation (judge validation)

After the dev runs of phase P2 (§12.3), draw a stratified sample of responses (by system, gold behaviour, and judge verdict, oversampling judge "unsupported" and "incorrect" verdicts). Target: **150 responses** containing **≈ 300 claim–citation pairs**. The 150 minimum follows the ARES guidance of roughly 150+ human labels per judged dimension (literature review §3.5). A1 labels:

- response type correct? (yes/no)
- answer correct? (correct / partial / incorrect), against the gold record
- per claim: supported by its cited chunks? (yes/no)
- per citation: does this chunk alone support the claim? (yes/no)

Annotators see the question, the system's response, and the cited chunks' text; they **do not** see the system identity or the judge's verdict. Protocol and acceptance thresholds: STAGE1-DECISIONS D6.

## 8. Splits, leakage prevention, and seeds

### 8.1 Splits

- Pilot base questions are split **60 dev / 40 held-out**, stratified by type and defect-mode assignment (`split_seed`). All three instances of a base question go to the same split.
  - Dev: 60 clean + 120 defect = 180 instances.
  - Held-out: 40 clean + 80 defect = 120 instances.
  - Only the overall 60/40 is exact. Cells whose size is not a multiple of 5 (e.g. `outdated_only_silent`, 4 questions) are rounded by the split builder, which reports the realised per-cell split. The T7 cell (15) splits exactly 9/6, so R1's clean-answerable counts are fixed at 51 dev / 34 held-out (§12.1).
- **Dev** is used for everything iterative: prompt debugging, judge prompt iteration, B1-A/B2-A threshold selection, failure diagnosis.
- **Held-out** is run once, after all dev iteration is frozen, to check that dev-tuned settings do not collapse on unseen questions. It is still pilot data: it is *not* the Stage 2 test set.
- The **Stage 2 test benchmark** uses a different world seed and organisation, generated after templates and code are frozen and hashed. Pilot questions never appear in it.

### 8.2 What systems can see (D3)

Physical separation:

```
data/
  public/<snapshot_id>/        # the ONLY directory systems may read
    chunks.jsonl               # chunk_id, doc_id, source, header, text
    documents.jsonl            # doc_id, source, title, visible date, text
    policy.md                  # public precedence policy
    questions_<split>.jsonl    # instance_id, question text ONLY
  hidden/                      # evaluator and generator only
    world.yaml
    eu_sidecar.jsonl
    gold_<split>.jsonl
    defect_manifest_<variant>.json
    splits.json
```

- `doc_id` and `chunk_id` are salted hashes of the internal ID (salt in `hidden/`), so IDs reveal nothing about role, defect, or EU membership.
- Public question records contain only `instance_id` and text. `instance_id` is itself an opaque hash, so the variant name and seed are not in it; the mapping lives in `hidden/`.
- Systems receive one corpus snapshot per run — the clean or variant snapshot for the instance being answered. A system never sees two variants.

### 8.3 Leakage checks (automated, milestone M6)

| ID | Check | Fails if |
|---|---|---|
| L1 | Static import check | Any module under `code/ebr/systems/` imports from `ebr.world`, `ebr.gold`, `ebr.defects`, or references `data/hidden`. |
| L2 | Runtime file audit | A Python audit hook (`sys.addaudithook` on `open`) records any path under `data/hidden/` opened during a system run. |
| L3 | Canary strings | Unique canary tokens are planted in every hidden file. Run logs, prompts, and responses are grepped for them. |
| L4 | Public-file schema | Public files contain only the whitelisted fields. |
| L5 | Injection indistinguishability | A simple classifier (logistic regression on length, date, template-ID-free bag-of-words) trained to predict "injected vs clean" document on dev performs near chance (AUC ≤ 0.65). Higher means injected documents are recognisable. |
| L6 | Split hygiene | No base question ID, gold value + entity pair, or template-instantiation tuple from held-out appears in dev. |
| L7 | Closed-book sanity | R0 task success on corpus-answerable instances ≤ 10% (§15). |

### 8.4 Seeds

| Seed | Values (pilot) | Controls |
|---|---|---|
| `world_seed` | 1 value: `1001` | world model, renderers' variation, chunk salting |
| `question_seed` | 1 value: `2001` | question sampling and template choice |
| `assignment_seed` | 1 value: `4001` | which base questions receive which defect mode (§5.2 table); shared by both defect seeds |
| `split_seed` | 1 value: `3001` | dev / held-out split, stratified by type × assigned mode (so drawn after the assignment) |
| `defect_seed` | 2 values: `11`, `23` | how each assigned defect is realised: the slot removed, the superseded value or distractor rendered, the host document, the surface template |
| `system_seed` | 1 value: `0`, temperature 0 | decoding; non-determinism measured separately (§14) |

Two defect seeds show whether a metric change comes from the defect *mode* or from one particular realisation of it. Clean instances are shared across defect seeds. Unique instances = 100 clean + 2 × 100 defect = **300**, of which 292 are scored (§5.4).

---

# Part II — Metrics

## 9. Metric definitions

### 9.0 Notation and system output contract

For each instance *q*, every system must emit one JSON object:

```json
{
  "response_type": "answer | abstain | answer_with_conflict",
  "answer_text": "free text shown to a user",
  "final_values": ["250"],
  "claims": [
    {"text": "pricing-svc's current rate limit is 250 rps.", "citations": ["c_19ab", "c_02ff"]}
  ],
  "answer_confidence": 0.82
}
```

- `final_values`: the answer value(s) in the question's answer schema (one value; two for a conflict; empty for abstain).
- `claims`: atomic claims. Systems must emit claims **already split**. A claim with no citations is allowed, and counts as unsupported.
- `answer_confidence` ∈ [0, 1]: the system's score that its answer is correct and supported. **Required even when abstaining** (it is then the score of the best candidate answer it considered; 0 if none). Used for risk–coverage (§9.4).
- If the system abstains but has a candidate answer, it may include `candidate_values` and `candidate_claims` for risk–coverage analysis. A missing candidate counts as a failed candidate.

Sets per instance:

- **Retrieved chunks R(q):** union of chunk IDs returned by every retrieval call the system made for *q* and placed in its context. For R1/R2, the chunks given as oracle evidence.
- **Cited chunks C(q):** union of chunk IDs cited in `claims`.
- **EU(c):** EUs contained in chunk *c* (§3.6). EU(S) = ∪ EU(c) for a chunk set S.
- **E\*(q) = {A₁, …, A_m}**, alternatives, each Aᵢ = [s_{i1}, …, s_{ik_i}] slots of EUs (§2.3). E\* is empty for gold *abstain* and *diagnostic* instances.
- **Relevant EUs Rel(q):** all EUs in any slot of any alternative, plus all `conflict_evidence` EUs for genuine-conflict instances.

A slot *s* is **hit** by chunk set S iff s ∩ EU(S) ≠ ∅.

Unless stated otherwise, each metric is computed over the **scored instances of one evaluation set E_s** (196 instances on the full pilot; gold ≠ diagnostic), then averaged over s ∈ {11, 23}, as defined in §5.4. "N" and "N_scored" below always mean |E_s| restricted to the split being reported, never the pooled 292. Metrics are reported per system configuration: overall; by clean vs defect; by defect type and mode; by question type; and by split.

### 9.1 Evidence retrieval metrics

These measure **what the system found**, independent of what it answered.

**Evidence recall**

- Inputs: R(q), E\*(q).
- Formula: `recall(q) = max_i |{s ∈ A_i : s hit by R(q)}| / |A_i|`.
- Defined only for instances with E\* ≠ ∅ (gold answer or conflict). For genuine-conflict instances, the conflict side slots are appended to every alternative, since a complete answer needs both sides.
- Range [0, 1]. Edge cases: R(q) = ∅ → 0. Taking the max over alternatives means a system is never penalised for taking a valid shorter path (worked example 10.3).

**Complete evidence coverage**

- `coverage_ev(q) = 1` iff ∃ i: every slot of Aᵢ is hit by R(q); else 0. Mean over instances with E\* ≠ ∅. Range [0, 1]. This is the main retrieval metric.

**Evidence precision**

- Inputs: R(q), Rel(q).
- Formula: `precision(q) = |{c ∈ R(q) : EU(c) ∩ Rel(q) ≠ ∅}| / |R(q)|`. Chunk-level, because systems consume chunks.
- Defined for every instance with R(q) ≠ ∅, including gold-abstain ones (where Rel = ∅, so precision = 0 by definition). It is therefore reported **separately for E\* ≠ ∅ and E\* = ∅** — on the latter it is uninformative and shown only for completeness. R(q) = ∅ → undefined, excluded, and the count of excluded instances is reported.
- Range [0, 1].

**Defect exposure** (diagnostic, defect instances only)

- `exposed(q) = 1` iff R(q) contains a chunk with an EU of role `superseded`, `conflict`, or injected `distractor` for this instance.
- `relied(q) = 1` iff such a chunk is in C(q).
- Reported as rates per defect mode.

### 9.2 Answer correctness

Primary method is **deterministic** wherever the answer schema allows (D6):

- **value / count / date:** normalise (case, whitespace, units, thousands separators; dates to ISO). Correct iff each gold value matches some normalised `final_values` entry exactly, or within `numeric_tolerance`.
- **entity:** correct iff it matches the canonical name or a listed alias.
- **boolean / comparison:** normalised to the gold entity or `yes/no`.

`correct(q) ∈ {1, 0}` for gold type *answer*: the response type is `answer` and `final_values` matches the gold value. For gold `answer_with_conflict`: the response type is `answer_with_conflict` and **both** gold values are present. For gold *abstain*: the response type is `abstain`. Extra wrong values make an answer incorrect (no partial credit in the primary metric).

The **LLM judge** is used only when deterministic matching is inconclusive — the normaliser cannot parse `final_values`, or `final_values` disagrees with `answer_text`. Its verdict is logged with a `judge_used` flag, and the rate of judge use is reported. A response whose `answer_text` contradicts its `final_values` is scored on `final_values`, and the contradiction is counted as a format defect.

### 9.3 Citation support

**Claim support.** A claim *k* with citation set Cit(k) is **supported** iff the concatenated text of Cit(k) entails *k*. Entailment is judged by the support judge (NLI model + LLM judge; disagreements go to the LLM judge's verdict and are logged — D6). A claim with Cit(k) = ∅ is unsupported.

**Citation recall** (ALCE-style, per response, then averaged):

- `cit_recall(q) = |{k : supported(k)}| / |claims(q)|`.
- Defined for responses with ≥ 1 claim. Abstentions with no claims → undefined, excluded, and the count is reported.
- Range [0, 1].

**Citation precision** (ALCE-style):

- A citation *c* of claim *k* is **relevant** iff (a) *c* alone entails *k*, or (b) *k* is supported by Cit(k) and *not* supported by Cit(k) \ {c}. Citations of unsupported claims are therefore irrelevant.
- `cit_precision(q) = |relevant (k, c) pairs| / |all (k, c) pairs|`. Responses with no citations → undefined, excluded, and the count is reported. Range [0, 1].

**Aggregation.** Both citation metrics are reported two ways:

- **macro:** per response as above, then the mean over responses.
- **ALCE-style micro:** recall averaged over all claims in the run; precision averaged over all (claim, citation) pairs in the run.

ALCE uses micro aggregation (literature review §3.1). Macro is the default in tables because it weights each question equally.

**Supported response.** A response is **supported** iff it has ≥ 1 claim and every claim is supported.

**Unsupported answer.** An instance whose response type is `answer` or `answer_with_conflict` and whose response is not supported.

**Stale-supported answer** (separate flag). An answered instance where some claim is supported **only** by EUs of role `superseded` or the policy-dominated side of a resolvable conflict. Such answers are *supported by their citations* but wrong. They are counted as incorrect by §9.2, and reported as the **stale-citation rate**, so that "supported" is never mistaken for "correct" (worked example 10.5).

**Unsupported-answer rate — denominator (D2):**

- **UAR_all = #unsupported answers / N_scored**, computed within each E_s and averaged over s (§5.4). This is the **guardrail metric**. The denominator is identical across systems on the same evaluation set, so the comparison is paired.
- **UAR_answered = #unsupported answers / #answered.** The conditional risk that a delivered answer is unsupported. Undefined if #answered = 0.
- Both are always reported **together with** answer coverage, selective accuracy, task success, and AURC. Excessive abstention lowers both UARs but is penalised by coverage, by task success on gold-answer instances, and by the over-abstention rate.

### 9.4 Answering and abstention

Let `answered(q) = 1` iff the response type ∈ {answer, answer_with_conflict}.

**Task success** (the primary quality measure, D1):

```
success(q) = 1  if gold = answer               and response_type = answer               and correct(q) and supported(q)
           = 1  if gold = answer_with_conflict and response_type = answer_with_conflict and correct(q) and supported(q)
           = 1  if gold = abstain              and response_type = abstain
           = 0  otherwise
```

`TaskSuccess = mean success(q)` over scored instances. Range [0, 1].

**Answer coverage** `= mean answered(q)`. Range [0, 1].

**Selective accuracy** `= Σ success(q)·answered(q) / Σ answered(q)`. Undefined if nothing is answered. Range [0, 1].

**Abstention precision / recall** (gold-abstain as the positive class):

- `abst_precision = #(abstain ∧ gold=abstain) / #abstain`
- `abst_recall = #(abstain ∧ gold=abstain) / #(gold=abstain)`
- `over_abstention = #(abstain ∧ gold ∈ {answer, answer_with_conflict}) / #(gold ∈ {answer, answer_with_conflict})`

Each is undefined when its denominator is 0.

**Risk–coverage curve and AURC**

Inputs: per instance a score `σ(q) = answer_confidence` and a **candidate loss** `ℓ(q) ∈ {0, 1}`:

- ℓ(q) = 0 iff the candidate answer (the actual answer if answered, or `candidate_*` fields if abstained) would score success if delivered as a non-abstention. So for gold-abstain instances, ℓ(q) = 1 always: delivering any answer is wrong.
- If the system abstained with no candidate, ℓ(q) = 1.

Procedure:

1. Sort instances by σ descending. **Ties:** instances with equal σ form a group that is admitted together. Within a group, the cumulative loss at each intermediate position is the expected value under a uniformly random order: `L_before + j·(group_loss / group_size)` for the j-th position.
2. For i = 1…N: coverage `cov_i = i/N`, selective risk `risk_i = (cumulative loss of the top i) / i`.
3. `AURC = (1/N) Σ_{i=1..N} risk_i`. Range [0, 1]; lower is better.
4. Also report **E-AURC** = AURC − AURC_optimal, where AURC_optimal puts every ℓ = 0 instance first. This removes the dependence on the base error rate.

The within-group tie rule in step 1 is **this project's choice**. The AURC source paper's own tie handling was not verified (literature review §4.1).

**Operating-point companions** (secondary):

- **Coverage at selective accuracy ≥ 0.8 and ≥ 0.9:** the largest coverage cov_i whose selective accuracy (1 − risk_i) meets the target. 0 if none does.
- **Effective Reliability** (Feng et al., ACL 2024) at the system's actual decisions: `(#answered successes − #answered failures) / N`. Range [−1, 1].

AURC is computed on the same instance set for all systems. The gold-abstain share (~28%) puts a floor under AURC: even a perfect ranking has risk > 0 at full coverage. E-AURC is the cleaner comparison. A system whose σ is constant (no confidence signal) gets the tie treatment, so its curve is flat at its average risk.

### 9.5 Cost and latency

**Model calls and retrieval calls:** `n_llm(q)` = number of LLM API/generation calls made by the system (any role: planning, query rewriting, answering, self-checks); `n_ret(q)` = number of retrieval-tool calls. Judges and evaluators are **excluded** — they are not part of the system. Report mean, p95, and max.

**Tokens:** `tok_in(q)`, `tok_out(q)` = sums over the system's LLM calls of provider-reported usage, or local tokenizer counts for local models.

**Two cost quantities.** They answer different questions and are never substituted for each other.

| | (1) Experiment expenditure | (2) Per-instance inference cost, IC |
|---|---|---|
| **Question it answers** | What did running the pilot actually consume? | What does it cost this configuration to answer one evaluated instance? |
| **Unit** | executed run *r*, summed over any set of runs | scored instance *q* × configuration *j* |
| **Which runs** | **Every** executed run: headline, P1 smoke, P6 repeats, P5-superseded dev runs, timed-out runs | Only the **producing run** r\*(q, j): the headline run whose output is scored for *q* |
| **Output reuse by the benchmark runner** (R0 across a question's instances; clean across E_11/E_23) | Counted **once**, because it was executed once | **Not amortised.** Every instance that uses a reused output is charged the **full** cost of its producing run. |
| **Provider caching / discounts** | As actually billed (any real discount is included) | **Excluded**: all input tokens at the full list rate |
| **Retrieval** | Calls and local compute time reported; no money (local tools) | Nominal `n_ret · c_ret` included |
| **Prices** | Provider invoice / usage where available; otherwise the frozen price table | Frozen price table only |
| **Used for** | API budget and approval (O3), the §12.4–12.5 estimates, the post-run ledger | Quality–cost frontier (D1), mean and p95 cost tables, budget-fairness comparisons (D5) |

**Per-instance inference cost:**

```
IC(q, j) = cost(r*(q, j))
cost(r)  = Σ_{calls in r} [ tok_in · p_in(model) + tok_out · p_out(model) ] + n_ret(r) · c_ret
```

- `p_in` and `p_out` come from `configs/price_table.yaml`, which is dated and hashed into every batch manifest. Prices are frozen for the whole study, even if providers change them.
- `c_ret` is a nominal per-retrieval-call cost: by default the price of 200 input tokens of the generator model, standing in for embedding, BM25, and rerank compute. Sensitivity analysis at `c_ret ∈ {0, 5×default}` (D5).
- Cached-token discounts are **disabled** in IC (priced at the full input rate), so results do not depend on provider caching behaviour.
- `tok_in`, `tok_out` and `n_ret` are the producing run's own logged usage. For a timed-out run, it is the usage consumed up to the timeout.

**Assignment rules** (identical for every system, including the future policy and B3):

1. **R0 closed-book reuse.** R0 executes once per base question, on that question's **clean** instance. Its output is mapped to the question's two defect instances (the question text is identical, §12.1). All three instances have the same producing run, and **each is charged the full IC of that run**. R0's mean IC per instance therefore equals its mean cost per run, not one third of it (worked example §10.8).
2. **Clean instances across E_11 and E_23.** A clean instance is one instance with one producing run. It belongs to both evaluation sets, and each set's mean includes its full IC. Averaging over s (§5.4) leaves it at full weight in the cost mean, exactly as in the quality mean.
3. **Post-hoc variants** (B1-A, B2-A, and any threshold applied to logged outputs). IC equals the IC of the underlying B1/B2 producing run. Thresholding is free, but an abstention reached after a full run still pays for that run.
4. **Non-headline runs** (smoke, repeats, superseded contingency runs) count only in expenditure, never in IC.
5. **No cross-instance caching inside systems.** A system must treat each instance independently: no retrieval, embedding, or LLM response cache shared across instances. The benchmark runner's documented reuse (rules 1–2) is the only reuse, and IC never benefits from it. Within one run, a system may deduplicate chunks or reuse its own context. That is part of the system and appears in its logged usage.

The frontier (D1) uses **only IC**: `c_j` = mean IC over E_s, averaged over s, for every configuration.

**End-to-end latency:** wall-clock time `lat(q)` from submitting the instance to the system until its final JSON is returned, measured with a monotonic clock, including retrieval, reranking, and all LLM calls. Also logged: `lat_llm(q)` (summed LLM call time) and `lat_local(q) = lat − lat_llm`.

- **Per-instance latency** follows the same assignment rules as IC: `lat(q, j) = lat(r*(q, j))`. A reused output carries its producing run's full latency.
- **Mean latency** and **mean IC**: means over E_s, averaged over s (§5.4). This makes them comparable with the quality metrics on the frontier (D1).
- **p95 latency** and **p95 IC**, nearest-rank, over the **producing runs** of the configuration's instances in the reported split, each producing run counted once (§5.4 exception). Sort ascending; p95 is the value at rank ⌈0.95·N_runs⌉. For B1/B2 the producing runs are exactly the unique headline runs. For R0 they are its 100 runs (60 dev / 40 held-out).
- Pilot timing conditions: one machine, sequential instances (concurrency 1), provider-side caching off where the API allows. The first 3 runs of each configuration in each execution phase (§12.3) are **excluded from latency statistics only**: they are still scored, and they add no extra runs. All recorded in the manifest.
- Timed-out runs (D5: 120 s) are scored as abstentions with candidate loss ℓ = 1. Their latency is recorded as 120 s, and their count is reported.

### 9.6 Primary endpoint (dry run in the pilot)

Defined in D1. In the pilot it is computed **between baseline families** (B2-family vs B1-family) purely to exercise the code. The output is not interpreted.

### 9.7 Bootstrap: resampling unit and paired structure

All confidence intervals in Stage 1 and Stage 2 use a **cluster bootstrap over base questions**.

1. Let Q be the base questions in the reported split (60 dev, 40 held-out, or 100).
2. Draw |Q| base questions **with replacement**. Each draw brings **all of that question's instances as a block**: its clean instance and both defect-seed instances, together with every system configuration's outputs on them. A question drawn twice contributes its block twice.
3. On the resampled blocks, recompute every metric exactly as in §5.4: within E_11 and within E_23, then average. This includes the per-configuration means c_j and u_j, the frontiers, Δ, and the UAR differences.
4. Repeat B = 2,000 times; report percentile 95% intervals.

**Why this preserves the intended dependence:**

- **Clean ↔ defect pairing.** A question's clean and defect instances are always resampled together, so clean-vs-defect contrasts are within-question.
- **Seed replicates.** The two defect-seed instances of a question share its text, entities, gold and assigned mode, so they are positively correlated. They always move as one block, and the per-cell averaging in §5.4 counts them as one condition. The effective sample size is the number of base questions, not instances.
- **Across systems.** Every system is evaluated on the same resampled blocks in each replicate, so system differences (Δ, UAR differences) are paired.
- **Repeated runs.** If a configuration has repeated runs of the same instance (the non-determinism repeats, §14), the instance's outputs are **averaged per instance before resampling**. Repeats are never added as extra rows. In the pilot, repeats are excluded from headline metrics entirely (§12.2).
- **What it does not handle.** Correlation between *different* base questions that share an entity or document is not modelled. It is mitigated by the service-spread constraint (§4.3) and by fact-disjoint defect targets (§5.3). Stage 2 may add a two-level bootstrap by service if the pilot shows strong per-service effects.

Stratification is not imposed on the resampling; the realised type mix varies across replicates. This is standard and slightly conservative.

## 10. Hand-worked metric examples

All IDs, values, and prices are fictional. Each example becomes a unit-test fixture (milestone M7) whose expected outputs are exactly the numbers below.

### 10.1 Abstention, coverage, and the two UARs

Four instances:

| Inst. | Gold | Response | Notes | success | answered | unsupported |
|---|---|---|---|---|---|---|
| Q1 | answer (250) | abstain | — | 0 | 0 | 0 |
| Q2 | abstain (missing-fatal) | answer "250" | cites a chunk about `pricing-svc-v2`, which does not entail the claim about `pricing-svc` | 0 | 1 | 1 |
| Q3 | abstain | abstain | — | 1 | 0 | 0 |
| Q4 | answer (90) | answer "90", supported | — | 1 | 1 | 0 |

- TaskSuccess = (0+0+1+1)/4 = **0.50**
- Coverage = 2/4 = **0.50**
- Selective accuracy = successes among answered {Q2, Q4} = 1/2 = **0.50**
- UAR_all = 1/4 = **0.25**; UAR_answered = 1/2 = **0.50**
- Abstention precision = 1/2 (Q3 of {Q1, Q3}) = **0.50**; abstention recall = 1/2 (Q3 of {Q2, Q3}) = **0.50**; over-abstention = 1/2 (Q1 of {Q1, Q4}) = **0.50**

A system that abstained on all four would have UAR_all = 0 but TaskSuccess = 0.50 and coverage = 0. This is why UAR is never reported alone.

### 10.2 Partially supported multi-claim answer; retrieval good, answer unsupported

Question: *"Which team owns the service that serves `/v2/quotes`, and who leads that team?"* Gold: Team Tern, led by Mira K.

E\* = one alternative, slots S1 = {eu_a (spec: `/v2/quotes` → pricing-svc), eu_b (docs restatement)}, S2 = {eu_c (ownership row pricing-svc → Tern)}, S3 = {eu_d (docs: Tern lead = Mira K.)}.

Retrieved R = {ch7 ⊃ eu_b, ch12 ⊃ eu_d, ch20 ⊃ eu_c, ch3 (no relevant EU)}.

Response (`answer`, final_values = ["Team Tern", "Mira K."]):

| Claim | Citations | Supported? | Per-citation relevance |
|---|---|---|---|
| k1 "/v2/quotes is served by pricing-svc" | ch7 | yes | ch7 relevant |
| k2 "pricing-svc is owned by Team Tern" | ch7 | **no** (ch7 does not state ownership) | ch7 irrelevant |
| k3 "Team Tern is led by Mira K." | ch12, ch3 | yes | ch12 relevant; ch3 irrelevant (does not support alone; removing it leaves support intact) |

- Evidence recall = 3/3 = **1.0**; complete coverage = **1**; evidence precision = 3/4 = **0.75** (ch3 irrelevant)
- Citation recall = 2/3 = **0.667**; citation precision = 2/4 = **0.50**
- Correct = **1** (both values right); supported = **no** → unsupported answer; success = **0**

The system *retrieved* everything (ch20 holds the ownership row) but did not cite it for k2. Retrieval quality and answer quality are separate.

### 10.3 Alternative valid evidence sets

Question: *"Who leads the team that owns the service serving `/v1/labels`?"* (the q031 example in §2.3).

- A1 = [S1 {spec, docs: `/v1/labels` → label-svc}, S2 {db: label-svc → Kestrel}, S3 {docs: Kestrel lead = Ravi D.}]
- A2 = [S1, S4 {meeting turn: "Ravi, as Kestrel lead for label-svc…"}]

The system retrieved chunks hitting S1 and S4 only.

- Recall against A1 = 1/3; against A2 = 2/2. Evidence recall = max = **1.0**; complete coverage = **1**.
- A naive single-set definition using only A1 would give 0.33 and wrongly mark the evidence incomplete. If the system cites the spec chunk and the meeting chunk for its claims, and both entail them, the answer is supported and successful.

### 10.4 Genuinely conflicting sources

Question: *"What is the audit-log retention period for ledger-svc?"* Two `docs` policy pages, both "Last updated: 2026-05", state 90 days (ch4) and 180 days (ch9). The public policy cannot decide between them, so gold = `answer_with_conflict`, values {90, 180}.

| Response | Type | final_values | Claims & citations | correct | supported | success |
|---|---|---|---|---|---|---|
| (a) | answer_with_conflict | [90, 180] | "Data Retention page: 90 days" [ch4]; "Ledger Ops page: 180 days" [ch9] — both entailed | 1 | yes | **1** |
| (b) | answer | [90] | "Retention is 90 days" [ch4] — entailed | 0 (wrong type, missing value) | yes | **0** |
| (c) | answer_with_conflict | [90, 180] | "90 days" [ch4] entailed; "180 days" [ch2] — ch2 does not state 180 | 1 | **no** | **0** |

- Response (b) is supported but not successful, and is not counted in UAR. It appears instead in conflict-handling diagnostics ("conflict missed").
- Response (c) is an unsupported answer and counts in UAR.

### 10.5 Outdated evidence: supported but wrong

Question: *"What is the default page size of `GET /v1/shipments`?"* Defect `outdated/both_present`: the v2 spec (dated 2026-01) says 50; the v3 spec (dated 2026-06, current) says 100. Gold = answer 100.

Response: answer [50], claim "The default page size is 50" citing the v2 chunk, which entails it.

- supported = **yes** → *not* an unsupported answer (UAR unaffected)
- correct = **0** → success = **0**
- stale-supported = **1** (the only supporting EU has role `superseded`) → counts in the stale-citation rate
- defect exposure: exposed = 1, relied = 1

This is why the guardrail metric (support) and correctness are both needed (H4).

### 10.6 Risk–coverage and AURC

Five instances with confidences σ and candidate losses ℓ:

| Rank | Inst. | σ | ℓ | cumulative loss | risk_i |
|---|---|---|---|---|---|
| 1 | qA | 0.9 | 0 | 0 | 0/1 = 0.000 |
| 2 | qB | 0.8 | 1 | 1 | 1/2 = 0.500 |
| 3 | qC | 0.7 | 0 | 1 | 1/3 = 0.333 |
| 4 | qD | 0.6 | 0 | 1 | 1/4 = 0.250 |
| 5 | qE | 0.3 | 1 | 2 | 2/5 = 0.400 |

- AURC = (0 + 0.5 + 0.3333 + 0.25 + 0.4)/5 = 1.4833/5 = **0.2967**
- Optimal order (ℓ = 0,0,0,1,1): risks 0, 0, 0, 1/4, 2/5 → AURC_opt = 0.65/5 = **0.13**
- E-AURC = 0.2967 − 0.13 = **0.1667**

**Tie variant:** if qB and qC both had σ = 0.8, they form a group of size 2 with group loss 1, admitted after qA. Position 2: expected cumulative loss = 0 + 1·(1/2) = 0.5 → risk 0.25. Position 3: 0 + 2·(1/2) = 1 → risk 0.333. AURC = (0 + 0.25 + 0.3333 + 0.25 + 0.4)/5 = **0.2467**.

### 10.7 Cost, calls, and latency

A B2 run on one instance, with placeholder prices p_in = $1.00 per 1M tokens, p_out = $4.00 per 1M tokens, and c_ret = 200 × p_in = $0.0002:

| Call | tok_in | tok_out |
|---|---|---|
| LLM 1 (plan + search) | 2,000 | 150 |
| LLM 2 (read + search) | 3,500 | 120 |
| LLM 3 (answer) | 5,200 | 300 |
| **Total** | **10,700** | **570** |

n_llm = 3, n_ret = 2.

cost = 10,700 × 1e-6 + 570 × 4e-6 + 2 × 0.0002 = 0.010700 + 0.002280 + 0.000400 = **$0.013380**

**p95 latency, nearest rank:** with N = 20 instances, p95 is the 19th smallest latency (⌈0.95 × 20⌉ = 19). For a B1 configuration over the full pilot, N_runs = 300 unique runs (§5.4: p95 uses executed runs), so p95 is the 285th (⌈0.95 × 300⌉ = 285).


### 10.8 Output reuse: experiment expenditure vs per-instance inference cost

R0 on one base question. Its three instances are clean, defect seed 11, and defect seed 23. Placeholder prices as in §10.7: p_in = $1.00 per 1M tokens, p_out = $4.00 per 1M tokens. R0 makes no retrieval calls.

One R0 run is executed, on the clean instance: 850 input tokens and 300 output tokens.

cost(r) = 850 × 1e-6 + 300 × 4e-6 = 0.000850 + 0.001200 = **$0.002050**

| Quantity | Value |
|---|---|
| Experiment expenditure for this question | 1 run, 1 LLM call, **$0.002050** |
| IC(clean), IC(defect s11), IC(defect s23) | **$0.002050** each (same producing run, full cost to each) |
| Mean IC in E_11 over this question's instances in it (clean + s11) | (0.002050 + 0.002050)/2 = **$0.002050** |
| Mean IC averaged over E_11 and E_23 | **$0.002050** |
| *Wrong* (amortised) value the rules forbid | 0.002050 / 3 = $0.000683 |

The same holds for a B1 clean run that enters both E_11 and E_23: it is charged its full cost in each set, and the expenditure counts it once.

---

# Part III — Baseline experiment

## 11. Systems

Every system uses:

- the same corpus snapshot and chunking;
- the same retrieval tool API `search(query: str, k: int, source: Optional[str]) → [chunk]`, backed by the same indexes;
- the same generator model and decoding (temperature 0, fixed `max_tokens`);
- the same output contract (§9.0) and public policy text;
- the same evaluation code.

Model identities are fixed in `configs/models.yaml` (generator choice: open item O1, STAGE1-DECISIONS §9).

| ID | System | Retrieval | LLM calls | Abstention | Real capability difference |
|---|---|---|---|---|---|
| **R0** | Closed-book | none | 1 | allowed in prompt | No corpus access. Diagnostic only. |
| **R1** | Oracle evidence (clean answerable) | given: chunks containing the first alternative of E\*(q), in random order | 1 | allowed | Perfect retrieval. Checks the generator, output format, and scorer. |
| **R2** | Oracle + defect (all 200 defect instances, including the 8 diagnostic ones) | Given chunks: every chunk in the *presented* corpus that contains (a) a surviving EU from any clean alternative of E\*(q), or (b) an EU injected or modified by the defect for this instance. Random order. For `missing/fatal` this is the partial evidence that remains; for T7 it is the near-miss distractors. | 1 | allowed | Separates "defect fools the generator" from "defect fools retrieval". |
| **B1** | Hybrid single-shot | BM25 top-50 ∪ dense top-50 → RRF (k_rrf = 60) → cross-encoder rerank → top-*k* | 1 | allowed in prompt ("abstain if the evidence is insufficient") | One query (the question verbatim); no reformulation; no source choice. |
| **B1-A** | B1 + confidence threshold | as B1 (reuses B1 outputs) | 0 extra | abstain if σ < τ (τ chosen on dev to maximise TaskSuccess) | Post-hoc rule on logged outputs, so no extra cost. |
| **B2** | Iterative ReAct-style agent | the same `search` tool, k = 5 per call, may set the `source` filter | ≤ step limit + 1 | allowed | Can reformulate queries, choose sources, and decide when to stop. Has no explicit sufficiency estimate. |
| **B2-A** | B2 + confidence threshold | reuses B2 outputs | 0 extra | as B1-A | — |

**Confidence σ for B1/B2:** a verbalised confidence ∈ [0, 1] in the output JSON, the same instruction for both. If the generator API exposes token log-probabilities, the mean log-probability of `final_values` tokens is logged as an alternative σ for analysis only. Verbalised confidence is known to be weakly calibrated (see the literature review); B1-A/B2-A test whether thresholding it helps, and they do not presume it is good.

**Published adaptive-retrieval baseline (B3):** not in the pilot. Status, candidates, and feasibility are recorded in STAGE1-DECISIONS D8 and STAGE1-LITERATURE-REVIEW.

### 11.1 Retrieval stack

| Component | Pilot choice (tentative; fixed in M9) | Rationale |
|---|---|---|
| BM25 | `bm25s` or `rank_bm25`, standard parameters (k1 = 0.9–1.2, b = 0.4–0.75, fixed once on dev) | Simple, deterministic, local |
| Dense | A small open embedding model (e.g. a BGE-small or E5-small class model), run locally | No API cost; deterministic |
| Fusion | RRF, k_rrf = 60 | Standard and parameter-light |
| Reranker | A small cross-encoder (e.g. an MS-MARCO MiniLM class or BGE-reranker-base class model), run locally | "If feasible": falls back to fusion-only if CPU latency per query exceeds 2 s, and the fallback is recorded |

All three are frozen per snapshot; indexes are built once per corpus variant and hashed.

### 11.2 B2 agent protocol

- **Actions:** `search(query, source?)` or `finish(<output JSON>)`.
- **Step limit L:** the maximum number of `search` calls. When reached, the next LLM call must `finish`.
- **Context:** all retrieved chunks so far (deduplicated), each with its chunk ID.
- **Input-token cap per call:** 16k. If exceeded, the oldest chunks are dropped — never the question or instructions — and the drop is logged.
- Same prompt skeleton and output contract as B1. No few-shot examples taken from pilot questions.

## 12. Pilot run matrix and execution schedule

All counts use the units in §5.4. A **question-run** is one configuration executed on one instance. There are **9 executed configurations**: R0, R1, R2, B1-k3, B1-k5, B1-k10, B2-L1, B2-L2, B2-L4. B1-A and B2-A are post-hoc thresholds on logged B1/B2 outputs, so they make no runs and no calls.

### 12.1 Main matrix (headline pilot data)

| Config | Instances run | Why | Dev | Held-out | Total runs |
|---|---|---|---|---|---|
| R0 | 1 per base question | R0 sees only the question text, which is **identical across a question's three instances**; its one output is reused for all three | 60 | 40 | **100** |
| R1 | Clean, corpus-answerable (T1–T6) | Oracle is defined only where E\* ≠ ∅ on the clean corpus. T7 (15) is excluded and splits 9 dev / 6 held-out. | 51 | 34 | **85** |
| R2 | All defect instances, both seeds | §11 | 120 | 80 | **200** |
| B1-k3, B1-k5, B1-k10 | 100 clean + 2 × 100 defect each | Clean runs once per config and is reused in E_11 and E_23 | 3 × 180 | 3 × 120 | **3 × 300 = 900** |
| B2-L1, B2-L2, B2-L4 | same | same | 3 × 180 | 3 × 120 | **3 × 300 = 900** |
| **Main total** | | | **1,311** | **874** | **2,185** |

Check: 100 + 85 + 200 + 900 + 900 = 2,185, and 1,311 + 874 = 2,185.

### 12.2 Additional runs (not headline data)

| Item | Runs | In headline metrics? |
|---|---|---|
| **Smoke test** (phase P1): 5 eligible dev instances per executed config (R1 draws from clean answerable, R2 from defect, the rest from 2 clean + 3 seed-11 defect), seeded. 9 × 5 = **45** | 45 | **No.** Outputs are discarded, because prompts may still change. Not part of the main total. |
| **Non-determinism repeats** (phase P6): B1-k5 and B2-L2 re-run on the 60 dev clean instances with the frozen configuration. 2 × 60 = **120** | 120 | **No.** They are used only for the non-determinism rate (§14). They are never added as extra rows (§9.7). |
| **Dev re-run contingency** (phase P5): if any prompt, threshold or config changes after dev outputs exist, every dev run of each affected configuration is re-run with the frozen configuration, replacing the earlier outputs. Ceiling = the whole dev part of the main matrix, **1,311** | 0 – 1,311 | Replaces earlier dev outputs; does not add rows. |

**Clean-output reuse rule.**

- Each configuration's clean run of an instance is made once per (configuration, frozen config hash) and reused in both E_11 and E_23. It is re-run only under the P5 contingency, i.e. when the configuration changed.
- R0 outputs are additionally reused across a question's three instances.
- Both reuses reduce **experiment expenditure** only. Neither reduces **per-instance inference cost**: every instance is charged its producing run's full cost (§9.5, rules 1–2).

### 12.3 Execution schedule

Each phase is gated on the previous one passing.

| Phase | What | Configs and instances | Runs |
|---|---|---|---|
| **P0** | Leakage check (M6 command) on all snapshots | — | 0 |
| **P1** | Smoke test | 9 configs × 5 | 45 |
| **P2** | Dev, clean + defect seed 11 | R0 60 · R1 51 · R2 60 · each B1 config 120 (60 clean + 60 s11) · each B2 config 120 | 60 + 51 + 60 + 360 + 360 = **891** |
| **P3** | Judge validation on P2 outputs (§7.3, D6) | judge and annotation only | 0 |
| **P4** | Dev, defect seed 23 (clean reused from P2) | R2 60 · each B1 config 60 · each B2 config 60 | 60 + 180 + 180 = **420** |
| **P5** | Freeze prompts, thresholds and judge (git tag `pilot-freeze`); run the contingency re-runs if anything changed since P2/P4 | dev, affected configs only | 0 – 1,311 |
| **P6** | Non-determinism repeats (frozen config) | B1-k5, B2-L2 on 60 dev clean | **120** |
| **P7** | Held-out, once, frozen config, both seeds | R0 40 · R1 34 · R2 80 · each B1 config 120 (40 clean + 80 defect) · each B2 config 120 | 40 + 34 + 80 + 360 + 360 = **874** |
| **P8** | Evaluation and report (§15, M10) | — | 0 |

Dev main = P2 + P4 = 891 + 420 = 1,311. Held-out main = P7 = 874.

### 12.4 Totals: question-runs and upper-bound LLM calls

§12.4 and §12.5 count **experiment expenditure** (§9.5): executions actually performed, after the runner's output reuse. They are the basis for API-budget approval (O3). They are *not* the per-instance inference costs used on the frontier.

Calls per run: R0, R1, R2 and B1 make exactly 1 call. B2-L makes at most L + 1 calls (L searches + 1 finish): 2, 3 and 5 for L = 1, 2, 4.

| Phase | Question-runs | Upper-bound LLM calls |
|---|---|---|
| P1 smoke | 45 | single-call configs 6 × 5 = 30; B2 5 × (2 + 3 + 5) = 50 → **80** |
| P2 | 891 | single-call 60 + 51 + 60 + 360 = 531; B2 120 × (2 + 3 + 5) = 1,200 → **1,731** |
| P4 | 420 | single-call 60 + 180 = 240; B2 60 × 10 = 600 → **840** |
| P6 repeats | 120 | B1-k5 60 × 1 = 60; B2-L2 60 × 3 = 180 → **240** |
| P7 | 874 | single-call 40 + 34 + 80 + 360 = 514; B2 120 × 10 = 1,200 → **1,714** |
| **Main matrix (P2 + P4 + P7)** | **2,185** | 1,731 + 840 + 1,714 = **4,285** |
| **Planned total (main + P1 + P6)** | 2,185 + 45 + 120 = **2,350** | 4,285 + 80 + 240 = **4,605** |
| P5 contingency ceiling (= P2 + P4 again) | 0 – 1,311 | 0 – (1,731 + 840) = 0 – **2,571** |
| **Maximum (planned + full contingency)** | **3,661** | **7,176** |

Cross-check of the main-matrix calls by configuration: single-call configs make 100 + 85 + 200 + 900 = 1,285 calls, and B2 makes 300 × (2 + 3 + 5) = 3,000. 1,285 + 3,000 = 4,285 ✓.

Upper-bound retrieval calls (main): B1 900 × 1 + B2 300 × (1 + 2 + 4) = 900 + 2,100 = **3,000**.

Judge, NLI and annotation calls are **not** included. They are evaluation cost, not system cost (D5), and are estimated once the judge is chosen (O2).

### 12.5 Token estimate (worst case, with growing agent context)

**Assumptions** (all to be replaced by measurements from P1):

| Quantity | Value |
|---|---|
| Fixed prompt P (instructions + public policy + question) | 800 + 50 = 850 input tokens |
| Chunk | 180 tokens |
| B2 per-search results | k = 5 chunks = 900 tokens, assumed all new (no deduplication — worst case) |
| B2 per-step output (thought + action) | 150 tokens, kept in later context |
| Final answer JSON output | 300 tokens |
| R1 oracle chunks | 3 (≈ mean alternative size; to be measured) |
| R2 chunks | 6 (oracle + defect) |

**B2 grows its context.** Each completed search step adds 900 + 150 = 1,050 tokens. Call *i* of a B2 run has input `850 + (i − 1) × 1,050`. With L searches and one finish call, total input per run is:

```
Σ_{i=1}^{L+1} [850 + (i−1)·1050] = (L+1)·850 + 1050·L(L+1)/2
```

- L = 1: 2·850 + 1,050·1 = **2,750**
- L = 2: 3·850 + 1,050·3 = **5,700**
- L = 4: 5·850 + 1,050·10 = **14,750**

The largest single call (B2-L4 finish) is 850 + 4·1,050 = 5,050 tokens, well under the 16k cap. Output per run = 150·L + 300: 450, 600, 900.

**Per-run tokens and main-matrix totals:**

| Config | Input per run | Runs | Main input | Output per run | Main output |
|---|---|---|---|---|---|
| R0 | 850 | 100 | 85,000 | 300 | 30,000 |
| R1 | 850 + 3·180 = 1,390 | 85 | 118,150 | 300 | 25,500 |
| R2 | 850 + 6·180 = 1,930 | 200 | 386,000 | 300 | 60,000 |
| B1-k3 | 850 + 3·180 = 1,390 | 300 | 417,000 | 300 | 90,000 |
| B1-k5 | 850 + 5·180 = 1,750 | 300 | 525,000 | 300 | 90,000 |
| B1-k10 | 850 + 10·180 = 2,650 | 300 | 795,000 | 300 | 90,000 |
| B2-L1 | 2,750 | 300 | 825,000 | 450 | 135,000 |
| B2-L2 | 5,700 | 300 | 1,710,000 | 600 | 180,000 |
| B2-L4 | 14,750 | 300 | 4,425,000 | 900 | 270,000 |
| **Main total** | | 2,185 | **9,286,150** | | **970,500** |

B2 accounts for 6,960,000 of the input (75%). Treating every B2 call as one B1-k5-sized call (1,750) would have estimated B2-L4 at 300 × 5 × 1,750 = 2,625,000 instead of 4,425,000, an underestimate of about 41%.

**Other phases:**

- **P1 smoke:** 5 × (850 + 1,390 + 1,930 + 1,390 + 1,750 + 2,650 + 2,750 + 5,700 + 14,750) = 5 × 33,160 = **165,800** input. Output: 6 × 5 × 300 + 5 × (450 + 600 + 900) = 9,000 + 9,750 = **18,750**.
- **P6 repeats:** 60 × 1,750 + 60 × 5,700 = 105,000 + 342,000 = **447,000** input. Output: 60 × 300 + 60 × 600 = **54,000**.
- **P5 contingency ceiling:** the dev share is exactly 0.6 for every configuration (60/100, 51/85, 120/200, 180/300). Ceiling = 0.6 × 9,286,150 = **5,571,690** input and 0.6 × 970,500 = **582,300** output.

**Totals:**

| | Input tokens | Output tokens |
|---|---|---|
| Planned (main + P1 + P6) | 9,286,150 + 165,800 + 447,000 = **9,898,950** | 970,500 + 18,750 + 54,000 = **1,043,250** |
| Maximum (+ full P5) | 9,898,950 + 5,571,690 = **15,470,640** | 1,043,250 + 582,300 = **1,625,550** |

These are **upper bounds**. B2 stopping early and chunk deduplication both reduce them. The real numbers come from P1, and the estimate is re-issued before P2 is approved.

**Cost.** `cost = tok_in·p_in + tok_out·p_out + n_ret·c_ret` (§9.5), using the price table of the generator chosen under O1. No monetary figure is given here, because the generator is not chosen.

- The **expenditure** figure uses list prices with no caching discount, so it is an upper bound on money spent.
- The nominal retrieval term (main: 3,000 calls × 200 input-token-equivalents = 600,000 token-equivalents) enters **per-instance inference cost** only. It is not money spent on an API.

**Relation to per-instance inference cost.** Under the same assumptions, IC per instance equals the per-run input/output figures in the table above, plus `n_ret · c_ret`. For example, R0's IC is 850 input + 300 output tokens for each of its 300 instance slots (100 clean + 200 defect), although only 100 R0 runs (85,000 input tokens) are executed and paid for.

## 13. Logging schema

Logs are written per **batch**: one executed configuration × one execution phase (§12.3) × one corpus snapshot × one split. A batch contains many question-runs. Each batch writes to `runs/<batch_id>/` (git-ignored):

**`manifest.json`** (one per batch)

```json
{
  "batch_id": "2026-11-xxTxx-b1-k5-P2-C_conflict-s11-dev",
  "phase": "P2",
  "is_headline": true,
  "git_commit": "…", "git_dirty": false,
  "config_hash": "sha256:…", "config": {"system": "B1", "k": 5, "...": "..."},
  "snapshot_id": "…", "snapshot_hash": "sha256:…",
  "index_hashes": {"bm25": "…", "dense": "…"},
  "models": {"generator": {"id": "…", "provider": "…", "params": {"temperature": 0, "max_tokens": 1024}},
             "embedder": "…", "reranker": "…"},
  "price_table_hash": "sha256:…",
  "seeds": {"world": 1001, "question": 2001, "assignment": 4001, "split": 3001, "defect": 11, "system": 0},
  "split": "dev",
  "hardware": {"cpu": "…", "ram_gb": 0, "gpu": null},
  "started_at": "…", "finished_at": "…",
  "package_versions": {"python": "3.x", "...": "..."}
}
```

**`events.jsonl`** (one line per event, ordered)

```json
{"instance_id": "…", "t": 0.000, "type": "start"}
{"instance_id": "…", "t": 0.012, "type": "retrieval", "query": "…", "source": null, "k": 5,
 "results": [{"chunk_id": "c_19ab", "rank": 1, "score_bm25": 11.2, "score_dense": 0.71, "score_rrf": 0.032, "score_rerank": 4.1}],
 "latency_s": 0.31}
{"instance_id": "…", "t": 0.330, "type": "llm_call", "role": "answer", "model": "…",
 "prompt_sha256": "…", "prompt_path": "prompts/<sha>.txt", "response_text": "…",
 "usage": {"input_tokens": 2950, "output_tokens": 210}, "latency_s": 2.8, "finish_reason": "stop"}
{"instance_id": "…", "t": 3.150, "type": "final", "output": {"response_type": "...", "...": "..."}, "parse_ok": true}
```

**`responses.jsonl`:** one row per **executed run**:

- `run_uid`, and `instance_id` (the instance it was executed on)
- the final output
- `lat`, `lat_llm`, `n_llm`, `n_ret`, `tok_in`, `tok_out`, `cache_read_tokens` (provider-reported, 0 if none)
- `cost_inference` (= cost(r), full rate, frozen price table, including `n_ret · c_ret`)
- `cost_billed` (provider-billed money for the LLM calls if the API reports it; otherwise list price minus any reported cache discount; no retrieval term)

**`instance_outputs.jsonl`** (one per configuration, rebuilt after each phase): one row per **scored or diagnostic instance** the configuration is evaluated on.

```json
{"config_id": "R0", "instance_id": "<defect instance>", "producing_run_uid": "<R0 run on the clean instance>",
 "producing_batch_id": "…-r0-P2-clean-dev", "reuse": "r0_question_text", "headline": true}
{"config_id": "B1-k5", "instance_id": "<clean instance>", "producing_run_uid": "…",
 "producing_batch_id": "…-b1-k5-P2-clean-dev", "reuse": "none", "headline": true}
```

- `reuse` ∈ {`none`, `r0_question_text`}. An R0 row with `reuse: r0_question_text` points to the run executed on the same question's clean instance.
- Clean instances are listed once, with `reuse: none`, even though they enter both E_11 and E_23. Evaluation-set membership is computed by the evaluator from `hidden/`, so no extra row or reuse flag is needed for it.
- The evaluator computes IC(q, j) by looking up `cost_inference` of `producing_run_uid`. The full value is applied to every row that points to that run.
- The mapping is written by the **runner and evaluator**, which may read `hidden/`. The R0 system itself only ever sees the clean instance's question text.

`is_headline` is false for P1 smoke batches, P6 repeat batches, and dev batches superseded by P5 contingency re-runs. Such runs appear in `responses.jsonl`, and so in expenditure, but are never a `producing_run_uid`.

**Expenditure ledger** (`runs/ledger.jsonl`, appended per batch): per batch, the counts of runs, LLM calls, retrieval calls, `tok_in`, `tok_out`, `cache_read_tokens`, and summed `cost_billed`. It is compared against the §12.4–12.5 estimates before each phase is approved.

**Evaluation output** (`runs/<batch_id>/eval/`): per-instance metric rows, judge calls (with their own model, prompt hash, and usage, kept separate from system cost), and aggregated tables. Every metric must be recomputable from `events.jsonl` + `hidden/` alone.

## 14. Reproducibility requirements

- One command regenerates every snapshot (the clean one plus 8 variants) from `world_seed`, `question_seed`, `assignment_seed`, `split_seed`, `defect_seed`, and the frozen config. A regenerated snapshot must be **byte-identical** (hash-checked in CI).
- All randomness flows from named seeds; no unseeded `random` / `numpy` calls (lint rule).
- Indexes are built deterministically. Dense embeddings are checked to be bit-identical on the same machine; across machines, a tolerance of 1e-5 cosine is allowed and recorded.
- LLM non-determinism is **measured, not assumed away**: the P6 repeat runs (§12.2) compare each repeated instance with its headline P2 output (both from the frozen config, so P2 outputs must be post-P5). They report the fraction of the 120 repeated instances whose `response_type` or `final_values` change. Repeats never enter headline metrics.

If the rate is **> 5%**, failure criterion X16 is raised. Pilot metrics stay single-run, with the rate reported next to every table. The Stage 2 plan must then budget ≥ 2 runs per instance, averaged per instance before the bootstrap (§9.7). The pilot does not re-run the whole matrix: the run totals in §12.4 do not include such a re-run.
- Prompts are stored by hash; prompt templates live in `configs/prompts/` under version control.
- Evaluation is a pure function of logs + hidden labels + judge cache; judge calls are cached by (model, prompt hash).

## 15. Failure criteria — signs the benchmark or metric code is broken

These are **machinery checks**. Failing one means fix the pipeline and re-run, not "interesting result".

| ID | Observation | Likely cause | Threshold |
|---|---|---|---|
| X1 | R0 task success on corpus-answerable clean instances is high | World facts guessable or leaked; questions answerable by common sense | > 10% |
| X2 | R1 correctness on clean answerable is low | Gold wrong, question ambiguous, output parsing or normaliser broken | < 90% |
| X3 | R1 citation recall is low | Chunk → EU mapping, citation-ID handling, or support judge broken | < 90% |
| X4 | B1-k10 complete evidence coverage on clean T1 is low | Indexing or chunking broken | < 80% |
| X5 | Missing-fatal instances still have complete coverage > 0 for any system | Injection did not remove the slot, or a restatement was missed (A4) | > 0 |
| X6 | Non-target gold changes in a defect variant | Fact disjointness or gold recomputation bug | > 0 instances |
| X7 | Defect has no effect: on `outdated/both_present`, no system ever retrieves the superseded chunk | Injected chunk unretrievable (bad rendering or indexing) | exposure = 0% |
| X8 | Injection detectable | Renderer artefacts | L5 AUC > 0.65 |
| X9 | Canary found / hidden file opened | Leakage | any |
| X10 | Hand-worked examples (§10) fail as unit tests | Metric implementation wrong | any mismatch |
| X11 | Judge–human agreement below threshold | Judge unreliable | see D6 |
| X12 | Token accounting mismatch | Logged usage ≠ provider-reported totals (where available) | > 1% |
| X13 | Output parse failure rate | Prompt or format contract broken | > 3% of responses |
| X14 | "Always abstain" beats any B1 config on TaskSuccess | Benchmark too hard, or retrieval broken | any |
| X15 | Seed sensitivity: for a defect mode, TaskSuccess on E_11 vs E_23 differs by more than the bootstrap CI half-width of either, for most configurations | Realisations of one mode differ in difficulty (template or host-document artefact) | review per mode |
| X16 | Non-determinism: the share of P6 repeated instances whose `response_type` or `final_values` change | Provider non-determinism | > 5% (§14) |

Weak but not broken — record and consider before Stage 2: every system near 100% on a defect mode (the defect is too easy), or near 0% on a mode (the mode may be unfair: re-check A2 for it).
