# M1 Revision 2 — Validation Report

**Status:** Review only. Every recommendation is **PROPOSED — NOT APPROVED**. No document was edited, and no world, corpus, gold or experiment was produced.
**Date:** 2026-11-02
**Reviewed:** `docs/M1-REVISION-2-ARCHITECTURE-PROPOSAL.md` (*R2*), rules RV-1 to RV-22.

**Read alongside:**

- `docs/M1-PROTOCOL-AMENDMENT-PROPOSAL.md` (*Prop*)
- `docs/M1-AMENDMENT-ADVERSARIAL-REVIEW.md` (*Rev*)
- `STAGE0-FOUNDATION.md` (*S0*)
- `docs/STAGE1-PILOT-SPECIFICATION.md` (*Spec*)
- `docs/STAGE1-DECISIONS.md` (*Dec*)
- the M1 design documents (*WM*, *Gen*, *Def*, *Val*, *Tasks*)

**Committed facts used** (quoted from Spec):

- **§1.1 world sizes:** "Service | 6", "Incident | 30 | service, severity (P1–P4), opened/closed date, root-cause tag", "Deployment | 20 | service, version, date".
- **§4.1 type counts:** T1 15, T2 12, T3 20, T4 14, T5 12, T6 12, T7 15.
- **§5.2 T6 row:** fatal 2, redundant 1, irrelevant 2, resolvable 3, genuine 4.
- **§4.3 F1:** "the world model yields exactly one answer value".
- **§7.2 A2:** "Reading only the presented corpus and the public policy, the auditor reaches the gold response type and value."

**Not committed:**

- **The incident date range is not fixed by Stage 1.** The partition grid (6 services × 3 quarters = 18) depends on R2's *proposed* coverage of 2026-01-01 to 2026-09-30.

---

## 1. Executive verdict

| Area | Verdict |
|---|---|
| Completeness index (RV-6, D-1) | **Sound in principle; leakage needs two clarifications.** The keys-only index (design A) best fits the research question: it makes evidence sufficiency *decidable* without revealing answers. Without a rule that a T6 predicate must use a **non-partition field**, it lets "how many incidents …" questions bypass retrieval. |
| OD-1 via index (RV-11) | **Valid.** "Listed key, no row" is detectable, abstention is correct, A2 is satisfied, and it is distinguishable from an empty partition. It holds when the index is absent (→ abstain). Incomplete or contradictory indexes must be prohibited by validation. |
| Sampling feasibility (RV-17, RV-18) | **Cannot be validated without a generated world.** The constraints are numerically plausible against the committed sizes, but they depend on the incident allocation over partitions. A deterministic dry-run is specified (§3.4). **R2's fallback (a), "enlarge the world", is a Stage 1 change** (Spec §1.1 fixes the sizes), contrary to R2's "no protocol change". |
| T5 ties (U-R2-1) | **Already resolvable within committed text.** F1 (exactly one answer value) excludes ties, "both" and "neither" questions. One realisation constraint is needed: a conflict counter-value must not create a tie on either side. **R2's example X-6 (a tie) contradicts F1.** |
| Benchmark difficulty (U-R2-2) | Retrieval stays meaningful and policy-discriminating. The predictability risks are real but bounded. Five non-arbitrary safeguards are proposed (§6). |
| Isolation (RV-14 to RV-16) | **Correct mechanism, overstated claims.** Full recomputation is the actual guarantee; static footprints are accelerators. "Admissible by construction for every seed" holds for single-target effects only. Combined-variant failure handling is unspecified. Smallest valid mechanism in §7.3. |
| Overall | **Not yet ready for owner approval as a whole.** Out of the 22 rules: 12 ready (subject to the conditional owner decisions), 7 needing clarification, 1 needing redesign (RV-16), 1 conflicting with Stage 1 (RV-18), and 1 that cannot be validated without a generated world (RV-17) (§8). |

---

## 2. Completeness-index difficulty

### 2.1 Examples (design A: the index lists keys + status)

**World partition** `incidents/tracking-gw/2026-Q2`:

| Key | Severity |
|---|---|
| INC-0101 | P1 |
| INC-0107 | P2 |
| INC-0112 | P1 |
| INC-0113 | P1 |

**Index entry:** `tracking-gw | 2026-Q2 | complete | INC-0101, INC-0107, INC-0112, INC-0113`.

**Question:** "How many P1 incidents did tracking-gw have opened in 2026-Q2?" (Gold 3.)

| # | Situation | What the index reveals | Retrieval still needed | Reasoning required | Possible answer | Must cite | Abstain? |
|---|---|---|---|---|---|---|---|
| I-1 | Index and all 4 rows present | the partition has 4 records and their keys; **not** their severities | the rows of all 4 keys (1–2 chunks under RV-9) | enumerate the keys → read each severity → filter by P1 → count | 3 | index chunk + chunks holding all 4 rows | no |
| I-2 | Index present; INC-0113's row deleted (`fatal`) | 4 keys | rows; a search for "INC-0113" returns nothing | notice that a listed key has no row → the count is undeterminable | none (a tempting 2) | — | **yes** |
| I-3 | Index present; INC-0112 has two rows (resolvable counter-row P2, earlier `updated`) | 4 keys (the index is unchanged) | rows, including both INC-0112 rows | resolve versions by rule 1 (later `updated` wins) → INC-0112 = P1 | 3 | index + the *resolved* row of each key | no |
| I-4 | Index present; genuine counter-row (INC-0112 P2, same `updated`) | 4 keys | rows | detect the tie on a predicate field → two interpretations, 3 and 2 | `answer_with_conflict` [2, 3] | index + every key's row, incl. both INC-0112 rows; side coverage (RV-20) | no |
| I-5 | Corpus complete, but retrieval returned the index and the rows of INC-0101 and INC-0112 only | 4 keys | the missing two rows: a targeted search by key, or abstain | compare the listed keys with the rows seen → know the evidence is insufficient | correct only after more retrieval; answering 2 is wrong and unsupported | as I-1 | gold is `answer`; a budget-limited system that cannot retrieve more gets a visible reason to abstain, but abstaining scores as over-abstention |

### 2.2 Comparison of the four index designs

| Design | Detects missing row (OD-1)? | Detects truncated retrieval? | Leaks the answer? | Can retrieval be bypassed? | Fit to the research question (deciding when to retrieve, answer or abstain) |
|---|---|---|---|---|---|
| **A** keys + status | ✓ (listed key, no row) | ✓ (listed keys unseen) | an upper bound only (answer ≤ \|keys\|) | only if the predicate is the partition itself ("how many incidents …") → must be forbidden | **best**: sufficiency is decidable from public evidence; targeted follow-up searches reward iterative policies |
| **B** status (+ a count, no keys) | ✓ only if the count is given ("4 records", 3 rows seen); ✗ if status only | ✓ with a count, but the system cannot tell *which* row is missing, so it cannot search for it | the same bound with a count | same as A | weaker: insufficiency is detectable but not repairable by targeted retrieval, and "my search missed it" vs "it is missing" stays undecidable |
| **C** full manifest (keys + fields) | ✓ | — (the manifest *is* the data) | **yes**: the answer is computable from the manifest alone | **yes**: rows are redundant | poor: the count becomes a single-chunk lookup; T6 stops testing multi-unit evidence gathering |
| **D** another mechanism: closed-world rule (Prop rule 6), or row-range headers (Rev N-U1b) | ✗ silent (a rule asserts completeness; headers are recomputed after deletion) | headers: ✓ via range gaps; rule: ✗ | no | no | weak: missing-fatal must become diagnostic (AM-1a, counts change); row-range headers prove contiguity, not completeness |

### 2.3 Leakage findings

1. **Partition-equal predicates bypass retrieval.** "How many incidents did tracking-gw have opened in 2026-Q2?" is answered by counting the listed keys. → **PROPOSED — NOT APPROVED (RV-12 clarification):** "A T6 predicate must constrain at least one non-partition field (`severity`, `root_cause`)."
2. **Bound leakage.** The answer is ≤ \|keys\|. If many questions have answer = \|keys\| (all records qualify) or 0, systems can learn heuristics. → **PROPOSED — NOT APPROVED (dry-run check, §3.4 R-9):** among T6 questions, answer = \|keys\| or answer = 0 in at most one third, and at least half the counted partitions contain ≥ 1 non-qualifying record.
3. **Key names** are opaque (`INC-nnnn`) and carry no severity. ✓
4. **Index coverage for all partitions** (counted or not) appears in the clean corpus, so the index's existence reveals nothing about which partitions are asked about. ✓

**Recommendation (PROPOSED — NOT APPROVED):** design **A**, with leakage clarifications 1 and 2.

**Trade-off:** A slightly eases the counting itself (keys enable targeted lookups), but it is the only design under which *missing* versus *not yet retrieved* is decidable from public evidence. That is the property the research question needs (S0 §4: decide when sufficient evidence has been collected). B is harder, but in a way that measures retrieval luck. C is easier and leaks the answer. D forces AM-1a's count changes.

---

## 3. Sampling feasibility

### 3.1 Constraint table (pilot: committed sizes; partition grid per R2's proposal)

| Item | Requirement | Source | Available / derived | Status |
|---|---|---|---|---|
| T6 questions | 12 | Spec §4.1 | — | committed |
| T6 defect targets | fatal 2, redundant 1, irrelevant 2, resolvable 3, genuine 4 (= 12: every T6 question is a target) | Spec §5.2 | — | committed |
| Partitions needed (S-1: one count question per partition) | ≥ 12 distinct incident partitions; more if any T5 question compares counts (2 partitions each) | R2 S-1 | 6 services × q quarters. q is **not committed**; q = 3 under R2's proposed coverage → **18** | conditional |
| Non-empty counted partitions | ≥ 10 (fatal, redundant, resolvable and genuine need a listed record; irrelevant may use an empty partition) | derived | depends on the incident allocation | unverified |
| Records per counted partition | ≥ 1 (non-empty); answer ≤ 5 (Spec §3); all rows ≤ 20 (RV-9); for genuine/resolvable, a record whose predicate-field flip changes the count | Spec §3; RV-9; RV-20 | 30 incidents in total | unverified |
| Leakage mix (§2.3) | ≥ half the counted partitions contain a non-qualifying record | §2.3 | — | unverified |
| Reserved records (S-2) | every record in a counted partition is reserved | R2 S-2 | reserved r_c ≥ 10; free 30 − r_c | unverified |
| T6 `near_miss` distractors | 2 targets × 3 admissible distractors; they must be non-required, so text mentions of records in **uncounted** partitions | Def §3.4 | needs free records or text statements | unverified |
| Record-based T1–T3 questions | any T1–T3 question on an incident field must use a free record (S-2) | S-2 | 30 − r_c | unverified; avoidable by keeping T1–T3 on text facts |
| Deployments as T6 | non-partition fields: only `version` (Spec §1.1: "service, version, date") | Spec §1.1 | 20 records | **effectively unusable** for T6 under the non-partition-predicate rule (version filters are unnatural) |
| Partition-key conflict exclusion (S-3) | contested fields ∈ {severity, root_cause, closed} | R2 S-3 | — | always satisfiable when the predicate is on severity |
| EU-level exclusivity (S-4) | every fact of a deleted or contested row is reserved by its target | Rev N-U2c | implied by S-2 for counted partitions | ✓ given S-2 |
| Gold stability | full recomputation per variant | Spec §5.3, X6 | — | checked at generation |

**Conflicting assignments identified:**

- (i) A T5 count comparison competes with T6 for partitions under S-1.
- (ii) A T2 question about incidents (Spec §4.1's own T2 example: "What severity was the most recent incident on the service that `INC-0042` also affected?") consumes free records and may touch counted partitions. Under S-2 it must avoid them.
- (iii) T6 `near_miss` needs free records or text.

**Remaining feasible targets** cannot be computed without an incident allocation.

**Numerical plausibility only:**

- 12 of 18 partitions counted, with an average of about 2 records each → r_c ≈ 24.
- That leaves about 6 free incidents for distractors and record-based questions, which is tight.
- Because the world is synthetic, the **allocation** of the 30 incidents to partitions is a generator configuration choice. It can be designed for feasibility **without** changing the committed size of 30.

### 3.2 Essential versus conservative constraints

| Constraint | Classification | Reason |
|---|---|---|
| Full gold recomputation (non-target invariance) | **essential** | it *is* the X6 criterion (Spec §5.3) |
| S-4 EU-level exclusivity | **essential** | deletion and contest act on whole row EUs (Rev F7) |
| S-3 no partition-key conflicts | **essential under the index design** | a counter-row on `opened` or `service` contradicts the index's partition listing, and that semantics is undefined |
| Non-partition predicate (§2.3) | **essential** | prevents retrieval bypass |
| S-1 one count question per partition | **essential in practice**, conservative in principle | two count questions on one partition are compatible only if neither defect touches its records (only `near_miss` qualifies), and every T6 question is a target |
| S-2 reserve all records of counted partitions | **conservative** | admissibility filtering per realisation would suffice; S-2 simplifies it and shrinks the search |
| Partition ≤ 20 rows (RV-9) | **conservative** | keeps the rows within the spirit of Spec §3's "1–2 chunks" |

### 3.3 Fallback order (corrected; PROPOSED — NOT APPROVED)

R2's order is (a) enlarge the world, then (c) relax S-1, then (b) amend the table. Problem: (a) changes Spec §1.1's committed world sizes, so it is **not** "a config change, no protocol change".

**Corrected order:**

| Step | Action | Changes Stage 1? | Effect on 100 / 300 / 292 / 196 |
|---|---|---|---|
| F-0 | Re-allocate the 30 incidents across partitions (generator configuration) | no | none |
| F-1 | Relax S-2 to per-realisation admissibility (dynamic check kept) | no | none |
| F-2 | Relax S-1 for pairs where at most one question has a record-touching mode | no | none |
| F-3 | Amend Spec §1.1 sizes (e.g. more incidents) | yes: a non-semantic parameter change | none |
| F-4 | Amend the Spec §5.2 table (move T6 targets) | yes: AC | questions and instances stay 100 / 300; the gold mix, E_s composition and per-cell counts change and must be recomputed then |

### 3.4 Deterministic dry-run algorithm (PROPOSED — NOT APPROVED)

The dry-run establishes feasibility on the *structural* world (W plus the render plan) **without rendering text or writing any snapshot or gold file**. It is the same code path as Gen S1, S2 and S4–S7, in a mode that writes only a report.

```
input: config (Spec §1.1 sizes; partition grid; allocation policy), world_seed, question_seed,
       assignment_seed, defect_seeds {11, 23}, Spec §5.2 table, constraints C = {S-1..S-4, non-partition
       predicate, leakage mix, ≤5 answer, ≤20 rows, F1, F5}
1  W  ← world_structure(world_seed)                         # entities, facts, records, partitions
2  RP ← render_plan_structure(W)                            # which EUs exist, where (no text)
3  for type in [T4, T6, T5, T3, T2, T1, T7]:               # most-constrained first (Gen §3.4)
       cand[type] ← enumerate structural candidates; compute deps(q) for each
4  Q ← sampler walk (question_seed) enforcing C; record rejections by constraint
5  for q in Q, mode in modes(q.type):
       A(q,mode) ← { realisations d from clean RP : static footprint ∩ deps(q') = ∅ ∀q'≠q
                                                    ∧ structural gold G(q', RP⊕d) unchanged ∀q'≠q
                                                    ∧ G(q, RP⊕d) = expected(mode) }
6  assignment ← backtracking over cells (fixed order, assignment_seed, ≤100 attempts)
                 with eligibility A(q,mode) ≠ ∅
7  for s in {11, 23}: for each defect type: choose d ∈ A for each target (defect stream);
       apply all; recompute G for all 100 on the combined structure; check isolation fields
8  output: report
```

**Rejection conditions:**

| ID | Condition |
|---|---|
| R-1 | a type's question count is not met |
| R-2 | an assignment cell is not filled after 100 attempts |
| R-3 | A(q, mode) = ∅ for every candidate of a needed cell |
| R-4 | a combined variant fails the isolation check for either seed |
| R-5 | a T6 answer > 5, or a partition with > 20 rows |
| R-6 | the non-partition-predicate rule is violated |
| R-7 | fewer than 3 admissible distractors for a `near_miss` target |
| R-8 | an F1 tie, or "both/neither" (§5) |
| R-9 | the leakage-mix thresholds (§2.3) are violated |

**Diagnostics:**

- Per cell: counts of candidates, eligible questions and admissible realisations.
- Per constraint: the number of candidates it removed (the "binding constraint" ranking).
- For a failure: a deletion-minimal infeasible constraint subset, computed by removing constraints one at a time in fixed order and re-running steps 3–7.
- The allocation histogram of records per partition.
- The output is hashed, so the report is reproducible.

**What it does not produce:** no corpus text, no public files, no hidden gold release. It is a feasibility certificate, or a failure report.

---

## 4. OD-1 validation (RV-11)

| Check | Result |
|---|---|
| The index lists a key whose row is missing | ✓ by construction: the `fatal` op removes every EU of slot R_k (row and text restatements) and leaves the index entry, which is a different slot |
| The system can detect the missing evidence | ✓ from public evidence: the listed key has no row, and a targeted search for the key returns nothing |
| The correct response is abstention | ✓: k's predicate field is unknown → the count is undeterminable → `incomplete_enumeration` → `abstain` (R2 §3.4) |
| A2 satisfied | ✓: an auditor reading the corpus and rule 6 sees a listed key without a row and cannot determine the count |
| Distinguishable from an empty result | ✓: an empty partition is "complete \| (none)"; missing is "complete \| …, INC-0113, …" with no INC-0113 row |
| Index unavailable (deleted by an alternative `fatal`) | ✓: no entry → `unknown_completeness` → abstain. Admissible only when no other question uses π (S-1) |
| Index present but not retrieved (corpus complete) | gold `answer`. A system answering without citing the index is **unsupported** under RV-10 (success 0), even if the number is right. This is intended: an uncertified count is unsupported. |
| Index incomplete (omits a true member) | must **never** be generated. Validator INV-IX1: in every snapshot, index members = W partition members (fatal on a row leaves the index unchanged; fatal on the index removes the entry entirely) |
| Index contradictory (two entries for one partition) | must **never** be generated. Validator INV-IX2: exactly one entry per partition per snapshot, or zero after an index `fatal` |
| Non-qualifying listed record deleted (e.g. INC-0107, P2) | ✓ also abstain: its severity is unknown, so the count is undeterminable. This is consistent with the rule. |

**Verdict:** RV-11 is valid, conditional on RV-6, RV-10 and the two new validators.

**Counts:** 292 scored / 8 diagnostic / E_s 196 are preserved. The 2 T6 `fatal` targets per seed stay scored `abstain`, so abstain stays 54 per E_s.

---

## 5. T5 comparison ties (U-R2-1)

**Committed:** Spec §4.1, T5: "entity / boolean", e.g. "Which has the longer retention period, `ledger-svc` or `notify-svc`?". **F1:** "exactly one answer value".

| # | Case | Example values | Answer | Under F1 |
|---|---|---|---|---|
| T-a | Both exceed a threshold: "Which of ledger-svc and notify-svc retains logs for more than 90 days?" | 120, 180 | {both} | **rejected** (not exactly one entity) |
| T-b | Neither exceeds the threshold | 30, 60 | {neither} | **rejected** |
| T-c | One exceeds | 120, 60 | ledger-svc | ✓ |
| T-c′ | Equal values (tie): "Which is longer?" | 60, 60 | none | **rejected** |
| T-d | Genuine conflict with different outcomes: ledger 90 \| 45, notify 60 | — | [ledger-svc, notify-svc] (OD-3) | ✓ |
| T-e | Genuine conflict with the same outcome: ledger 90 \| 120, notify 60 | — | ledger-svc on both sides | ineligible (RV-20, Prop §3.4) |
| T-f | Conflict that creates a tie on one side: ledger 90 \| **60**, notify 60 | — | side B undefined | **must be excluded** (new realisation constraint) |
| T-g | R2 X-6: count comparison, both counts 0 | 0, 0 | tie | **rejected by F1**. R2's X-6 example is invalid. |

**Solutions compared:**

| Solution | Change | Gold labels | Answer types | Conflict scoring |
|---|---|---|---|---|
| **Exclude ties / both / neither** (F1, already committed) | none to Stage 1; one realisation constraint (no tie on either side of a conflict) | unchanged | unchanged | unchanged |
| Add an explicit tie answer | Spec §4.1 T5 answer type + §9.2 normaliser | new value "tie" | extended | conflicts may then have a "tie" side; side-coverage values unchanged |
| Represent the interpretations as conflict outcomes | only for conflicts; does not solve non-conflict ties | — | — | — |

**Recommendation (PROPOSED — NOT APPROVED):** exclude, using committed F1 (CL), plus:

> "A conflict counter-value must yield a defined, non-tie answer on each side; for threshold comparisons, each side must have exactly one qualifying entity."

**Impact:**

- **Counts:** none.
- **Eligibility:** T5 `genuine` loses counter-values that produce ties (dry-run R-8).
- **R2 X-6** must be withdrawn.

---

## 6. Benchmark difficulty and predictability (U-R2-2)

| Question | Assessment |
|---|---|
| Is retrieval still meaningful? | **Yes.** A T6 answer needs the index entry plus 1–2 row chunks: at least 2 retrieval targets with different lexical profiles (an index line versus table rows). B1 (single query) will often miss one; B2 can follow keys. This is the policy difference the study measures. |
| Is distractor evidence realistic? | **Yes, if** sibling index entries (same service, other quarter; same quarter, other service) and sibling rows remain in the corpus. They are natural near misses. Risk: S-2 and exclusivity leave few *free* records for `near_miss` targets (§3.1). |
| Do count questions test filtering and reasoning? | **Yes, only if** the predicate uses a non-partition field (§2.3) **and** partitions contain non-qualifying records. Otherwise counting the keys is enough. |
| Can systems exploit predictable layouts? | Partly. Every T6 has the same evidence shape (one index entry plus contiguous rows), and prompts tuned on dev could hard-code it. That is acceptable in itself (enterprise data *is* structured), but uniform answers relative to \|keys\| would be exploitable (§2.3, item 2). |
| Does the benchmark still distinguish retrieval policies? | **Yes.** The index rewards policies that check sufficiency and retrieve more; it does not reward guessing. |

**Safeguards (PROPOSED — NOT APPROVED; none adds arbitrary difficulty):**

1. **Non-partition predicate rule** (essential).
2. **Answer-distribution mix** (§2.3, item 2), checked in the dry-run (R-9).
3. **Index entries for every partition in coverage**, including uncounted and empty ones. They are present in all snapshots.
4. **Predicate-field variety:** T6 questions use at least two different non-partition fields across the 12 questions, e.g. `severity`, and `root_cause` where available.
5. **No defect-only artifacts:** the index format and ordering are identical in clean and in variants. The only visible difference a defect makes is the intended one (L5, Spec §8.3).

---

## 7. Cross-question isolation audit

### 7.1 Challenges

| Challenge | Finding |
|---|---|
| Is E a pure function of (W, P, q)? | **Yes for a given question**, as designed. **But** *which* realisations exist depends on the whole question set (eligibility, exclusivity, admissibility), so replacing one question can change other questions' defects. That is a global dependency; it is reproducible (seeded) but non-local. R2 does not mention it. |
| Can one defect affect several questions? | **Yes**: R2 I-1, I-2, I-6 show it. It is prevented only by the checks, not by the architecture. R2's executive summary sentence "a presentation-only defect must not silently change … unrelated gold" is a **requirement**, not a property. |
| Does gold change when another question's evidence is transformed? | Possible through shared host documents only if an op changes EUs that the other question uses. Span shifts and chunk-ID changes are excluded from the isolation fields (R2 §5.4). ✓ |
| Is the same row reserved inconsistently? | **Yes, a risk.** WM INV-Q5 reserves *facts*; R2 S-2 reserves *records*; S-4 reserves *EUs*. A T1 anchor fact on a record in an **uncounted** partition reserves only the fact. A `near_miss` text mention of that record (restating its fields) then adds a slot member to that T1 question. That is caught only by the dynamic check. **Fix:** make the reservation unit the **deletable or contestable unit**: the EU for rows and the fact for text EUs (one rule, not three). |
| Combined defects not caught by individual footprints? | **Yes.** Example: two `near_miss` distractors in one variant, A→B and B→C, jointly complete a new path for a third question. Neither does alone. R2's combined check catches this, but R2 does not say what happens next. The R2 claim "every seed's realisation is admissible by construction" holds only for single-target effects. |
| Must all questions be recomputed after every transformation? | **Per variant: yes.** That is Spec §5.1's own requirement. Per candidate (to compute A(q, mode)): yes, structurally. This is a pure computation, about 100 × candidate count gold evaluations, with no model calls. |

### 7.2 Combined-failure handling (gap in R2)

**PROPOSED — NOT APPROVED.** If the combined check fails for variant (type, s):

1. Identify the minimal conflicting target pair by pairwise re-application.
2. For the target with the larger `base_qid`, draw the next realisation from A in its defect-stream order (attempt index k+1, recorded in the manifest).
3. Re-check; stop after 10 attempts.
4. Otherwise fail loudly with the pair report.

This introduces a documented order dependence: Def §1.4's "independent of other targets" then holds except for recorded retries.

### 7.3 Smallest valid isolation mechanism (PROPOSED — NOT APPROVED)

1. **Dynamic check, the guarantee:** structural gold recomputation for all 100 questions:
   - (a) per candidate realisation, to define A(q, mode) before assignment;
   - (b) per combined variant, per seed.

   Compare the isolation fields (R2 §5.4).
2. **One reservation unit:** the deletable or contestable unit (row EU or index EU for `db`; fact for text).
3. **Combined-failure procedure** (§7.2).
4. **Static footprints and the dependency graph:** optional accelerators and audit explanations. They are not needed for correctness.

---

## 8. Decision matrix

**Classes:**

- **READY** — sound and ready for owner approval (still an amendment where marked SA)
- **CLARIFY** — needs clarification
- **REDESIGN** — needs redesign
- **CONFLICT** — conflicts with committed Stage 1 as written (requires an amendment that R2 does not fully state)
- **WORLD** — cannot be validated without a generated (dry-run) world

### 8.1 Rules RV-1 to RV-22

| Rule | Class | Note |
|---|---|---|
| RV-1 three layers | CLARIFY | restate "no defect changes unrelated gold" as a checked requirement; note the global dependence of realisations on the question set (§7.1) |
| RV-2 terminology | READY (SA) | |
| RV-3 W schema | READY (SC) | |
| RV-4 P schema | READY (SC) | |
| RV-5 EU ID scheme | READY (SA) | amends Spec §2.1's ID form; R2 already classifies it SA |
| RV-6 index | CLARIFY (SA) | design A; non-partition predicate; leakage mix; INV-IX1 and INV-IX2 |
| RV-7 identity and version resolution | READY (SA) | conditional on D-3 (OD-2 row date) |
| RV-8 `count_spec` | READY (SC) | |
| RV-9 ordering, adjacency, ≤ 20 rows | CLARIFY (SA) | it re-reads Spec §3's "≤ 5 over rows in one or two chunks" as applying to all partition rows; state the amended wording |
| RV-10 count-claim support | READY (SA) | |
| RV-11 OD-1 via index | READY (SA) | conditional on RV-6 and RV-10; validated in §4 |
| RV-12 fixed predicates + F5 | CLARIFY (CL) | add the non-partition-predicate rule |
| RV-13 conflict rows fill no slot | READY (SA) | |
| RV-14 dependency graph | CLARIFY (SC) | demote to an accelerator or audit aid (§7.3) |
| RV-15 footprints | CLARIFY (SC) | same |
| RV-16 isolation rule | REDESIGN | add the combined-failure procedure; fix the over-claim; single reservation unit |
| RV-17 sampling constraints S-1 to S-4 | WORLD | essential vs conservative per §3.2 |
| RV-18 fallback order | CONFLICT | step (a) changes Spec §1.1; replace with F-0 to F-4 (§3.3) |
| RV-19 recognition = response type | READY (CL) | |
| RV-20 side coverage + answer-changing eligibility | CLARIFY (SA) | the "subject key appears in the claim" check is brittle (a claim may say "the second INC-0112 row" or "the duplicate row"); use the EU field-binding match plus entailment as primary, with the string match only as a pre-filter; add the no-tie constraint (§5) |
| RV-21 success includes side coverage | READY (SA) | |
| RV-22 null states | READY (CL for "open") | |

**Tally:**

| Class | Rules | Count |
|---|---|---|
| READY | RV-2, 3, 4, 5, 7, 8, 10, 11, 13, 19, 21, 22 | **12** |
| CLARIFY | RV-1, 6, 9, 12, 14, 15, 20 | **7** |
| REDESIGN | RV-16 | **1** |
| CONFLICT | RV-18 | **1** |
| WORLD | RV-17 | **1** |

12 + 7 + 1 + 1 + 1 = 22. Readiness also depends on the conditional owner decisions below.

### 8.2 Decisions D-1 to D-8, U-R2-1, U-R2-2, OD-3, OD-4

| Item | Class | Recommendation (PROPOSED — NOT APPROVED) |
|---|---|---|
| D-1 index | CLARIFY | adopt design A with the §2.3 rules |
| D-2 OD-1 resolution | READY | RV-11 (keeps the counts) |
| D-3 OD-2 row date | READY | `updated` + the rule-1 sentence (Prop §2.5); required by RV-7 |
| D-4 conflict rows fill no slot | READY | adopt RV-13 |
| D-5 sampling constraints and fallback | CONFLICT → use F-0 to F-4 | §3.3 |
| D-6 side coverage | CLARIFY | binding-match primary (§8.1, RV-20) |
| D-7 null states | READY | open / missing / not applicable only |
| D-8 partition granularity and ≤ 20 rows | WORLD | confirm after the dry-run |
| U-R2-1 ties | READY | exclude via F1 + a no-tie realisation constraint; withdraw R2 X-6 |
| U-R2-2 difficulty | CLARIFY | adopt safeguards 1–5 (§6) |
| OD-3 derived conflict gold | READY | Prop §3 (i), plus the no-tie constraint |
| OD-4 temporal scope | READY | current-state-only (Prop §4) |

---

## 9. Unresolved owner decisions

1. **D-1 / RV-6:** adopt index design A, with the non-partition predicate and the leakage mix.
2. **D-2 / RV-11:** the OD-1 resolution via the index (counts preserved), versus AM-1a (288 / 12 / 194).
3. **D-3:** the OD-2 row date.
4. **D-4, D-6, D-7:** as in §8.2.
5. **D-5:** approve fallback order F-0 to F-4. F-3 and F-4 are Stage 1 amendments.
6. **D-8:** partition granularity. Also decide the **incident date range**, which Stage 1 does not fix, because the partition grid depends on it.
7. **U-R2-1:** the tie policy (exclude via F1).
8. **U-R2-2:** the safeguard set.
9. **OD-3, OD-4:** carried.
10. **Whether to allow the dry-run implementation** (§3.4) as the first M1 code task. It needs K1–K4 plus structural parts of K5–K9.

## 10. Exact next actions (in order; none started)

1. **The owner rules** on items 1–9 of §9.
2. Produce **one consolidated amendment document**: the exact Stage 1 text for every SA, CL and AC change approved in step 1, taken from Prop, Rev, R2 and this report. Then an owner sign-off.
3. **Apply the approved Stage 1 amendments in a single commit** (only when instructed). Bring the M1 design documents in line in the same change set.
4. **Resolve the git divergence** (local `main` and `origin/main` share no ancestor; the trees are equal) before any commit. This needs owner instruction, because it involves history.
5. **Implement K1** (foundations), then the structural world generator **K4**, then the **dry-run** (§3.4) in report-only mode.
6. **Run the dry-run** for the pilot seeds. If it fails, apply fallbacks F-0, then F-1, then F-2, and escalate F-3/F-4 to the owner.
7. Only after a passing dry-run: continue the K5–K12 rendering, gold and validation tasks.

## 11. Files and repository state

- **Inspected:**
  - `git status --short --branch`, `git diff --stat`, and SHA-256 hashes of all documents;
  - `docs/STAGE1-PILOT-SPECIFICATION.md`, §1.1 lines re-read for the world sizes;
  - `docs/M1-WORLD-MODEL-DESIGN.md`, the deployment attribute rows.
- **Content relied on from this session's earlier reads:**
  - `docs/M1-REVISION-2-ARCHITECTURE-PROPOSAL.md` (authored in this session; content as written);
  - `docs/M1-PROTOCOL-AMENDMENT-PROPOSAL.md`, `docs/M1-AMENDMENT-ADVERSARIAL-REVIEW.md`;
  - Spec §1.2, §1.3, §2.1, §2.3, §3, §3.6, §4.1–§4.3, §5.1–§5.4, §6.1, §6.2, §7.2, §9.2–§9.5;
  - Dec D7; S0 §4, §8.3; WM, Def, Gen.
- **Created:** `docs/M1-REVISION-2-VALIDATION-REPORT.md` only.
- **Not modified:** every other document. The hashes at the start of this task match the end, apart from this new file.
- **Repository:**
  - Branch `main`, ahead 3 and behind 3 of `origin/main`, with no common ancestor.
  - Uncommitted modifications preserved: `docs/M1-DEFECT-TRANSFORMS.md`, `docs/M1-TASKS-AND-TRACEABILITY.md`.
  - Untracked files preserved: `M1-OWNER-DECISION-EXAMPLES.md`, `M1-PROTOCOL-AMENDMENT-PROPOSAL.md`, `M1-AMENDMENT-ADVERSARIAL-REVIEW.md`, `M1-REVISION-2-ARCHITECTURE-PROPOSAL.md`, and this report.
  - No reset, clean, stash, rebase, commit or push.
