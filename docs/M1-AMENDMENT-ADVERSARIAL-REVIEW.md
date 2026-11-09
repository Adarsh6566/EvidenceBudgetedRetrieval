# M1 — Adversarial Review of the Protocol Amendment Proposal (U-1, U-2, side coverage)

**Status:** Review only. Nothing is approved, applied or implemented.
**Date:** 2026-11-02
**Reviewed:** `docs/M1-PROTOCOL-AMENDMENT-PROPOSAL.md` (*Prop*, current on-disk version, 546 lines), §3 (OD-3 / side coverage), §5 (U-1) and §6 (U-2).

**Checked against** (committed, unchanged):

- `STAGE0-FOUNDATION.md` (*S0*)
- `docs/STAGE1-PILOT-SPECIFICATION.md` (*Spec*)
- `docs/STAGE1-DECISIONS.md` (*Dec*)

M1 context: `docs/M1-WORLD-MODEL-DESIGN.md` (*WM*), `docs/M1-DEFECT-TRANSFORMS.md` (*Def*).

**Method.** For each proposed rule I tried to construct a case where it produces a wrong gold label, a wrong success verdict, or a non-target side effect. A rule *survives* only if no such case was found. All rows, IDs and values are fictional.

**Labels:**

- **[C]** committed text, quoted.
- **[P]** a rule from the Proposal.
- **[F]** a failure found by this review.
- **[N]** a correction proposed here, which would need an amendment.

---

## 0. Verdicts

| Issue | Verdict | Defects found | Severity |
|---|---|---|---|
| **U-1** count completeness | **Does not survive as written.** The hidden `count_spec` is sound at corpus level, but the public rule and the support rule fail. | F1 rule 6 counts "rows", not records, which gives wrong counts under the OD-2 duplicate-key rows. F2 a zero count is trivially "supported". F3 retrieval incompleteness is invisible to systems. F4 a chunk boundary can split same-key rows. F5 "had an incident in Q2" is ambiguous. F6 there is no status for out-of-coverage windows. | F1 **blocking**; F2, F3, F4 **major**; F5, F6 minor |
| **U-2** row / fact / EU | **Survives in its definitions, fails in its consequences.** "One row EU asserts all field facts" is coherent, but it breaks M1's fact-level exclusivity and non-target invariance. | F7 deleting a row EU removes facts reserved by *other* questions. F8 a counter-row's agreeing fields become restatements in other questions' slots. F9 a counter-value can make a record qualify for *another* count question. F10 null-field semantics are undefined. | F7, F8, F9 **blocking** (each causes X6 side effects); F10 minor |
| **Side coverage** (Prop §3.5 / §3.6) | **Does not survive as written.** "A supported claim cites a chunk containing an EU of side i" is satisfied by accident when both sides share a chunk, which is always the case for T6 duplicate rows. | F11 coverage without the value. F12 it is unclear whether coverage belongs in correctness, support or success. | F11 **blocking** for T6 genuine; F12 major |

None of these failures requires changing any count (100 / 300 / 292 / 8 / 196) unless the owner also adopts AM-1a from Prop §1 (288 / 12 / 194). The corrections are listed in §5, and the owner decisions in §7.

---

## 1. U-1 — count completeness

### 1.1 Rules under test

- **[P] rule 6:** "Each `db` table lists every record of its kind within the coverage period stated in its header. A count over a window inside that period is determined by the rows present."
- **[P] `count_spec`:** table, predicate, window, `completeness_basis`, `coverage`, `qualifying_records`, `presented_matching_records`, and `completeness_status` ∈ {complete, silent_omission, conflict}.
- **[P] Count-claim support:** "a count claim is supported iff its citations contain every presented qualifying row, plus the table header for coverage."
- **[P] F5:** questions whose window extends beyond coverage are not generated.
- **[C] Spec §3.6:** "`db`: 10 rows per chunk, column header repeated."
- **[C] Spec §3:** counts ≤ 5 over rows in 1–2 chunks.

**Base table** (`incidents`, coverage 2026-01-01 – 2026-09-30). There are 25 rows in total, ordered by key. The rows relevant to `tracking-gw` are below; chunk c1 holds rows 1–10, c2 rows 11–20, c3 rows 21–25.

| row | chunk | incident | service | severity | opened | closed | updated |
|---|---|---|---|---|---|---|---|
| 3 | c1 | INC-0090 | tracking-gw | P1 | 2026-03-28 | 2026-03-29 | 2026-03-30 |
| 9 | c1 | INC-0101 | tracking-gw | P1 | 2026-04-03 | 2026-04-04 | 2026-04-05 |
| 14 | c2 | INC-0107 | tracking-gw | P2 | 2026-05-11 | 2026-05-11 | 2026-05-12 |
| 20 | c2 | INC-0112 | tracking-gw | P1 | 2026-06-20 | 2026-06-21 | 2026-06-22 |
| 21 | c3 | INC-0113 | tracking-gw | P1 | 2026-06-30 | 2026-07-02 | 2026-07-03 |

**Question Q-A:** "How many P1 incidents did `tracking-gw` have in Q2 2026?"

The world-true count depends on which date field "in Q2" refers to (case 12). With `opened` ∈ [2026-04-01, 2026-06-30], it is **3**: INC-0101, INC-0112 and INC-0113, the last opened 2026-06-30 and closed in Q3.

### 1.2 Counterexample table (12 required cases)

| # | Case | What the system sees | Hidden gold [P] | Answerable? | Abstain required? | What catches a wrong answer | Verdict |
|---|---|---|---|---|---|---|---|
| 1 | Complete table, all qualifying rows retrieved | c1, c2, c3 | `answer` 3; `complete` | yes | no | §9.2 correctness; [P] count support (all 3 rows cited) | **handled** |
| 2 | Complete table, zero qualifying rows. Q-B: "How many **P1** incidents did `notify-svc` have in Q3 2026?" No such rows exist. | any one chunk, e.g. c1, which contains no `notify-svc` Q3 P1 row | `answer` 0; `complete`; E\* has **no slots** | yes (vacuously: every one of zero slots is filled) | no | correctness only. **[P] support is vacuous:** "every presented qualifying row" is the empty set, so citing *any* table chunk (or just its header) makes "0" supported, even if the system never looked at the rows that could qualify | **[F2] fails.** Supported-by-luck zero counts; the planned fixture "count 0" (Prop §5.4) cannot be scored meaningfully |
| 3 | Partial retrieval: corpus complete, system retrieved c1 and c2 only | INC-0101, INC-0112 (P1, Q2); not INC-0113 | `answer` 3; `complete` | yes | no (abstaining is over-abstention) | §9.2: answering 2 is incorrect. [P] support: the citation set omits INC-0113 → unsupported → UAR counts it | **detected after the fact, but undetectable for the system [F3]:** no chunk says the table continues, so a system cannot know it is missing c3. This rewards lucky retrieval, not evidence-sufficiency estimation, which is the project's research object (S0 §4) |
| 4 | Pagination / truncation (B2 drops the oldest chunks at the 16k cap, Spec §11.2; or top-k cuts c3) | as case 3 | `answer` 3 | yes | no | as case 3 | **same as F3.** Truncation is invisible |
| 5 | Correct rows but incomplete window coverage, e.g. the table header says coverage starts 2026-05-01 and the question asks about Q2 | only rows from 2026-05-01 | under [P], **not representable**: F5 excludes the question from generation. If it slipped through, `completeness_status` has no value for it | should be no | should be yes | only the generator filter F5, plus a validator that asserts F5 | **[F6] gap.** Acceptable for the pilot (no such questions), but the enum should be closed and F5 asserted by a test |
| 6 | Duplicate rows. With OD-2, INC-0112 appears twice: e4 (P1, updated 2026-06-22) and the resolvable counter-row e4′ (P2, updated 2026-06-15). | both rows | `answer` 3 if counting records after rule-1 resolution | yes | no | §9.2 | **[F1] fails as worded.** Rule 6 says "determined by the **rows** present". A row-counter counts P1 *rows*. That is still 3 here, but if the counterfact flips **into** the predicate (true P2 INC-0107; counter-row P1 with an earlier `updated`), counting rows gives 4 while the records resolved by rule 1 give 3. The public rule and the gold disagree. |
| 7 | Rows outside the window (INC-0090, opened 2026-03-28) | c1 | excluded by the predicate | yes | no | correctness | **handled**, if the window field is unambiguous (see 12) |
| 8 | Missing qualifying row (`fatal`, INC-0112 deleted) | 24 rows; nothing marks the gap | `silent_omission` → `diagnostic` under AM-1a; under committed text, `abstain` (contradicts A2, Prop §1) | not scored | — | not scored | **handled under AM-1a.** New risk: if the M1 renderer printed per-chunk row totals (see the F3 correction) and failed to recompute them after deletion, the variant would carry an accidental gap cue. This needs a validator. |
| 9 | Conflict that changes the count (genuine: e4″ INC-0112 P2 with the **same** `updated` 2026-06-22) | both rows of INC-0112 | `answer_with_conflict`, `gold_values [2, 3]` | yes (Spec §4.2: conflicting evidence present) | no | §9.2 both values; side coverage (§3) | **handled at gold level**; scoring depends on the F11 fix |
| 10 | Conflict that does not change the count (counter-row changes INC-0112 `root_cause`) | both rows | [P] §3.4: **ineligible** as genuine; INV-C1 rejects | — | — | generator eligibility; INV-C1 | **handled** |
| 11 | Coverage ends before the requested period, e.g. "How many P1 incidents did tracking-gw have in Q4 2026?" (after the 2026-09-30 reference date) | all rows; the header coverage ends 2026-09-30 | not generated (F5) | should be no | should be yes | F5 only | **[F6]** as for case 5 |
| 12 | Ambiguous predicate: "had an incident in Q2" (opened in Q2? or active during Q2?); "critical incidents" (P1 only, or P1 + P2?); a service alias | — | [P] `predicate`/`window` fix one reading in hidden gold, but the **question text** can support several | **depends on the reading** | — | audit A1 ("one reasonable reading", Spec §7.2); F1 uniqueness (Spec §4.3) | **[F5] partly handled.** INC-0113 (opened Q2, closed Q3) and an incident opened in Q1 but still open in Q2 make the readings differ. Templates must name the field ("opened in Q2"), and F1 must be evaluated under the template's fixed predicate. |

### 1.3 Can [P] distinguish the four states?

| State | Corpus level (hidden gold) | System level (what a system can see) |
|---|---|---|
| Complete enumeration | ✓ `complete` | **✗** a system cannot tell whether it has seen all rows (F3) |
| Incomplete enumeration (corpus row missing) | ✓ `silent_omission` | ✗ by design (silent → diagnostic) |
| Unknown completeness (out of coverage) | **✗** no status; excluded only by F5 (F6) | ✓ visible in the coverage header |
| Genuinely zero matching rows | ✓ `answer 0`, but support is vacuous (F2) | **✗** indistinguishable from "didn't retrieve the right chunk" |

### 1.4 Smallest corrections

**[N-U1a] Count records, not rows** (fixes F1; blocking).

> **PROPOSED — NOT APPROVED** (replaces Prop rule 6, second sentence):
>
> "A count over a window inside that period is the number of distinct record keys whose row — after resolving rows with the same key by rules 1 and 5 — satisfies the question's predicate. If rows with the same key genuinely conflict (rule 5) on a predicate field, the count is in conflict."

**[N-U1b] Window enumeration metadata in `db` chunks** (fixes F2, F3, F4; major). Each `db` chunk header gains three pieces of information:

- the table's total row count;
- the chunk's row range;
- the chunk's span on the table's ordering field.

Rows are ordered by the table's **primary date field**: `opened` for incidents, `date` for deployments. Same-key rows are adjacent and are never split across chunks. Example header:

`incidents · rows 11–20 of 25 · opened 2026-05-02 … 2026-06-20 · coverage 2026-01-01 – 2026-09-30`

> **PROPOSED — NOT APPROVED:**
>
> Spec §3.6, `db` chunking: "rows ordered by the table's primary date field; rows with the same key are never split across chunks; each chunk header states the table's row total, the chunk's row range, and its date span."
>
> Prop count-claim support, replaced by: "A count claim is supported iff its citations include **every window chunk** — every chunk of the table whose date span intersects the question's window."

- **Effect:** the zero-count case is now meaningful. The system must cite the window chunks showing no match.
- **Effect:** partial retrieval is visible from public data, because a gap in the row range shows that a window chunk is missing.
- **Gold:** unchanged.

**[N-U1c] Close the status enum** (fixes F6; minor).

`completeness_status` ∈ {complete, silent_omission, conflict, **out_of_coverage**}. `out_of_coverage` → gold `abstain`. Add an invariant: no pilot instance has `out_of_coverage`, which asserts F5.

**[N-U1d] Fixed-predicate T6 templates** (fixes F5; minor).

> **PROPOSED — NOT APPROVED:** Spec §4.1 T6 note: "T6 templates name the date field explicitly ('opened in Q2 2026') and use canonical severity labels; F1 is evaluated on the template's predicate."

**What [N-U1b] costs:**

- **Benchmark semantics:** visible metadata for `db` chunks (Spec §3, §3.6).
- **No count changes.**
- **Tokens:** about 15–25 extra tokens per `db` chunk header (an estimate, not measured). The Spec §12.5 estimate is not recomputed; P1 measures it.
- **L5 (Spec §8.3):** unaffected, because headers are present in every snapshot.
- **Missing-fatal:** headers must be recomputed after a row deletion, or they become an accidental gap cue (new INV-U1).

**Alternative to [N-U1b], if the owner prefers fewer changes:** exclude count = 0 questions, and accept that retrieval incompleteness is undetectable (F3) as a known limitation. This keeps Spec §3.6 unchanged but leaves T6 measuring retrieval luck. It is an owner decision (§7).

---

## 2. U-2 — record, atomic fact, evidence unit

### 2.1 Rules under test

- **[P] EU:** "For text sources, it asserts one atomic fact … For a `db` row, it asserts **every field fact of its record**."
- **[P] Sidecar:** `asserted_fact_ids`.
- **[P] Slot:** "a slot for fact f = EUs whose `asserted_fact_ids` contain f."
- **[P] Missingness:** "deleting e4 removes all five facts' `db` evidence at once."
- **M1 exclusivity (WM INV-Q5 / Def §2):** reserved **facts** are exclusive to one question; defects may remove or contest only reserved facts.

### 2.2 Counterexample table

| # | Case | Under [P] | Verdict |
|---|---|---|---|
| a | One row, several fields (e4: service, severity, opened, closed, root_cause) | e4 asserts 5 facts; each fact's slot can contain e4 | **handled** |
| b | One field supporting a derived proposition: "Was INC-0112 a critical incident?", where the policy page says "P1 = critical" | two slots: [e4] for severity, and [policy EU] for the definition; the derived proposition is a path of 2 facts | **handled** (ordinary alternative) |
| b′ | Two fields of one row jointly supporting a derived proposition: "How long did INC-0112 last?" (closed − opened) | two slots (F-open, F-close), both filled by e4; slot recall counts 2 hits from 1 EU | **handled**. Consequence: `missing/redundant` cannot thin one of these slots without the other (same EU), so such questions are not redundant-eligible on the row alone |
| c | Two rows jointly supporting one proposition: "Was INC-0101 opened before INC-0112?" | two slots, two EUs | **handled** |
| d | Retrieved row with irrelevant fields (the question asks severity; e4 also shows root_cause) | evidence precision is chunk-level ([C] §9.1), so no penalty; an extra supported claim about root_cause is not penalised either | **handled** |
| e | Row with one missing field: `closed` empty for an open incident, or a field redacted by a defect | **undefined [F10].** Does an empty `closed` assert "not closed" (a fact), "unknown", or nothing? A field-level redaction is not among the committed ops (Def §1.2 has no modify; [C] Spec §5.1 deletes EUs). It would be a remove-row plus add-row-with-blank, and the blank may read as the false fact "still open". | **[F10] gap.** Needs explicit null semantics; field-level missingness should stay out of the pilot |
| f | Duplicate or conflicting records (e4 and the counter-row e4″) | e4″ asserts F-sev′ (the counterfact) **and** restates F-svc, F-open, F-close and F-rc | **[F8] fails.** e4″ becomes a *restatement* EU in the slots of every other question that requires those four facts, e.g. a T1 "When was INC-0112 opened?". That changes their `required_evidence` → non-target invariance (Def §4) fails → X6 > 0. |
| g | One row used by several questions: q1 (T1, "severity of INC-0112", anchor F-sev) and q2 (T6, Q-A, which needs INC-0112's service, severity and opened) | q1 reserves F-sev; q2 requires F-sev too → INV-Q5 already forbids this pair. Weaker variant: q1 = "**root cause** of INC-0112" (anchor F-rc, not used by q2). INV-Q5 passes, but `missing/fatal` on q1 deletes **e4**, which also removes F-svc, F-sev and F-open evidence that q2 requires. | **[F7] fails.** Exclusivity is checked per **fact**, deletion acts per **EU**. q2's gold changes from 3 to `silent_omission` → X6 > 0 |

### 2.3 Clarifications requested by the brief

| Question | Answer under [P] + this review |
|---|---|
| Is a row one EU regardless of field count? | **Yes.** One row (one row *version*, given OD-2 duplicates) is one EU. |
| Are atomic facts independently supported? | **Yes**, per slot: a fact's slot is filled iff some EU asserting it is present. |
| Are atomic facts independently citable? | **No.** Citations are chunk IDs ([C] §9.0 "citations": chunk IDs), so a system cites the chunk, and the evaluator maps chunk → EUs → facts. A claim about one field is judged by entailment against the whole cited chunk. |
| Is retrieval cost charged per row or per fact? | **Neither.** Cost is per run: tokens of the chunks placed in context, plus `n_ret · c_ret` ([C] §9.5). A 10-row chunk costs the same whether a question uses one fact or fifty. |
| Can missingness affect one field without deleting the row? | **Not under the committed ops** (whole-EU deletion only). It would need a field-redaction op with explicit "unknown" rendering, which is a new defect semantics. Not recommended for the pilot ([N-U2d]). |
| How is provenance tracked at row and field level? | [P] only lists `asserted_fact_ids`. **[N-U2a]** adds per-field spans and a counterfact-field map (schema below). |
| How is count completeness represented without double-counting rows? | One slot per **record key**. All row EUs of that key (versions, restatements) are interchangeable members of that slot. Conflict-role rows are excluded from slots (N-U2b) and handled through `conflict_evidence`. |

### 2.4 Proposed terminology [N-U2a]

| Term | Definition |
|---|---|
| **Record** | a keyed entity in a `db` table (`inc:INC-0112`) |
| **Row (row version)** | one rendered line of a table for a record. A record may have several rows (OD-2 versions, or counter-rows); the clean corpus has exactly one. |
| **Field fact** | an atomic fact (record, attribute, value) asserted by one field of a row |
| **Evidence unit** | the evaluator's mapping unit. A text EU asserts exactly one atomic fact; a `db` row EU asserts all its field facts. |
| **Chunk** | the retrieval and citation unit ([C] §3.6), containing whole EUs |

**Schema example (row EU sidecar):**

```yaml
eu_id: eu:inc:INC-0112:db:1            # record key + source + render index (the counter-row is index 1)
unit_kind: db_row
record_key: inc:INC-0112
row_updated: 2026-06-22
field_facts:                            # field → fact asserted
  service: F0412
  severity: F0413x.s11                  # counterfact field
  opened: F0414
  closed: F0415
  root_cause: F0416
field_spans: {service: [812, 823], severity: [826, 828], opened: [831, 841], closed: [844, 854], root_cause: [857, 865]}
counterfact_fields: [severity]
role: conflict                          # row-level role
slot_eligible: false                    # N-U2b: conflict rows never fill slots, for any field
doc_id: d_…  ;  char_start: 810  ;  char_end: 878  ;  injected_by: C_conflict:q077:0
```

### 2.5 Corrections

- **[N-U2b] Conflict rows never fill slots** (fixes F8; blocking).
  - A row EU whose role is `conflict` is excluded from every slot of every question, including for its agreeing fields.
  - It appears only in `conflict_evidence` of its target, and is ignored by every other question's gold.
  - *Consequence:* a system citing the counter-row for an agreeing field ("opened 2026-06-20") is still *supported*, because entailment is text-based, but that citation does not count toward slot coverage. This is acceptable.
- **[N-U2c] EU-level exclusivity** (fixes F7 and F9; blocking).
  - For every op that removes or contests an EU, *every* fact the EU asserts must be either reserved by the target question or required by no other question.
  - For counter-rows: under the counter-value, the record must not newly satisfy, or stop satisfying, **any other** question's count predicate.
  - Example F9: a genuine conflict on INC-0112 `service` (tracking-gw → notify-svc) would make INC-0112 qualify for a `notify-svc` count question, changing that non-target's gold.
  - These checks run at generation, from clean artifacts only, so Def §2.2's "both seeds" argument still holds.
- **[N-U2d] Null semantics** (fixes F10; minor).
  - Empty fields are rendered with explicit tokens: `closed: open` for an open incident.
  - No field-level redaction in the pilot.
  - A field whose value is unknown in the world is not generated.

> **PROPOSED — NOT APPROVED** (extends Prop §6.5, Spec §2.1):
>
> "… a `db` row EU asserts every field fact of its record. An EU in the role `conflict` fills no slot of any question. Every fact asserted by an EU that a defect removes or contests must be reserved by the target question or required by no other question."

**Sampler feasibility.** EU-level exclusivity is stricter than fact-level exclusivity. With 30 incident rows and 12 T6 plus some T1/T2 questions over incidents, the sampler must reserve whole rows. Feasibility is **unverified**. Gen §3.4 fails loudly if the constraint is infeasible.

---

## 3. Genuine-conflict side coverage

### 3.1 Rules under test

- **[C] Spec §6.2:** "both values, each cited to its own side".
- **[C] Spec §9.4:** success for gold `answer_with_conflict` = type ∧ correct ∧ supported.
- **[P] §3.5:** "for each side *i*, at least one supported claim cites a chunk containing an EU of `conflict_evidence[i]`."

### 3.2 Test cases

**Setups:**

- **V** (value; Spec §10.4): p1 "90 days" in chunk ch4; p3 "180 days" in chunk ch9.
- **T** (T6 count): rows e4 (P1) and e4″ (P2) are adjacent in the **same** chunk c2. Gold `[2, 3]` by Q-A's arithmetic, i.e. 3 under e4 and 2 under e4″.

| # | Response | Committed §9.4 | [P] side coverage | Correct outcome | Verdict |
|---|---|---|---|---|---|
| 1 | V: `answer_with_conflict`, `[90, 180]`; claims "p1 says 90 days" [ch4] and "the period may be 180 days" [] | uncited claim → unsupported → **fail** | fail | fail | handled by the committed rules |
| 1′ | V: claims "p1 says 90" [ch4], "p3 says 180" [ch4] (wrong chunk for 180) | claim 2 not entailed → unsupported → fail | fail | fail | handled |
| 1″ | V: one claim "Retention is 90 or 180 days" [ch4] | the claim is not entailed by ch4 alone (180 is absent) → fail | — | fail | handled |
| 2 | Mentions both values, cites neither | unsupported → fail | fail | fail | handled |
| 3 | Cites both sides but resolves the conflict: `answer` `[90]` | type ≠ `answer_with_conflict` → fail | — | fail | handled |
| 4 | T: cites c2 correctly, `answer_with_conflict` with `[2, 4]` | correctness: 3 is missing and 4 is extra → fail | — | fail | handled |
| 5 | **T: one chunk contains both sides.** `answer_with_conflict`, `[2, 3]`; single claim "INC-0101 and INC-0112 are tracking-gw P1 incidents in Q2" [c1, c2] | type ✓, correct ✓ (the values were guessed or derived), supported ✓ (the claim is entailed by e2 and e4) | **passes**: c2 contains EUs of both sides, so both "sides" are cited | **should fail:** the response never states that INC-0112 is recorded as P2 in a second row, i.e. it never reports the conflict it claims | **[F11] fails.** Co-located sides are always the case for T6 duplicate-key rows, which are adjacent in one chunk under [N-U1b] |
| 5′ | T: two claims, "INC-0112 is recorded as P1 (updated 2026-06-22)" [c2] and "INC-0112 is also recorded as P2 (updated 2026-06-22)" [c2] | ✓ | ✓ | **should pass**: a correct report, with both sides legitimately in one chunk | must remain passing after the fix |
| 6 | Correct conflict recognition, one required citation missing: claims "p1: 90" [ch4], "p3: 180" [ch9], plus the derived claim "notify retains 60" [] (T5 setup) | uncited claim → unsupported → fail | — | fail | handled (support already requires every claim cited) |
| 7 | **Correct but terse**: `answer_with_conflict` `[90, 180]` with only one claim, "The two retention pages disagree (90 vs 180 days)" [ch4, ch9] | the concatenation of ch4 and ch9 entails it → supported | passes | should pass | handled |

### 3.3 Exact definition [N-SC]

**Side coverage.** For gold `answer_with_conflict` with `conflict_evidence = [S₀, S₁]`, side *i* is **covered** iff the response has a claim *k* such that:

- (a) *k* is supported (Spec §9.3);
- (b) Cit(*k*) contains a chunk that contains an EU of Sᵢ;
- (c) *k* **asserts side i's evidence value**: the value that Sᵢ's EU asserts for the contested field (e.g. "180 days", "P2"), as judged by the same entailment check, i.e. Cit(*k*) entails "Sᵢ's source states ⟨value⟩".

A single claim may cover both sides (case 7). `conflict_side_coverage(q) = 1` iff both sides are covered.

Condition (c) is what defeats case 5. Coverage is defined on **evidence values**, not derived answers, so no claim has to state "under p3, notify-svc would be longer". `gold_value_sides` (Prop §3.3) is therefore not needed for scoring and stays optional, for analysis only.

### 3.4 Where it belongs

| Option | Assessment |
|---|---|
| Answer correctness (§9.2) | **No.** Correctness is a deterministic check on `final_values`; it should not depend on claims or judges. |
| Evidence support (§9.3) | **No.** Support is a per-claim entailment property; side coverage is a *response-level completeness* property. Folding it in would also change UAR. |
| **Separate indicator, included in success** | **Recommended.** `conflict_side_coverage(q)` is reported as its own metric over gold-`answer_with_conflict` instances, and TaskSuccess for those instances requires it. |

> **PROPOSED — NOT APPROVED** (replaces Prop §3.6's §9.4 sentence):
>
> Spec §9.4, success for gold `answer_with_conflict`: "… ∧ `conflict_side_coverage(q) = 1`, where side *i* is covered iff a supported claim, citing a chunk that contains an EU of `conflict_evidence[i]`, states the value that side asserts."
>
> Spec §9.3: add the metric "conflict side coverage" (rate over gold-`answer_with_conflict` responses of type `answer_with_conflict`).

### 3.5 Scoring and metric impact

- **TaskSuccess:** affects only gold-`answer_with_conflict` instances, 13 per E_s, and it can only lower success. Value-question conflicts (X-2 in Prop §7.3) are covered by the same rule.
- **UAR_all / UAR_answered:** unchanged. An uncovered but supported response is *not* an unsupported answer.
- **AURC / E-AURC:** the candidate loss ℓ uses success ([C] §9.4), so coverage enters ℓ for those 13 instances.
- **Selective accuracy and coverage:** follow TaskSuccess.
- **Judge load:** condition (c) is one extra entailment check per side, on the claims already judged. It belongs to the D6 validation sample (add conflict instances to the stratification).
- **Counts, runs, budgets:** none affected.

---

## 4. Cross-issue interactions

| # | Scenario | What happens under [P] | Failure | Fix |
|---|---|---|---|---|
| X1 | **Count + incomplete retrieval + older row version** (OD-2 resolvable on INC-0112, without N-U1b's adjacency rule). The counter-row e4′ (P2, updated 06-15) is inserted after e4 (P1, updated 06-22, row 20), and the 10-row chunker puts the boundary between them: e4 ends c2, e4′ starts c3. The system retrieves c1 and c3. | It sees INC-0101 P1 (c1), INC-0112 **P2** (the older version only) and INC-0113 P1 (c3). It believes the table complete (no enumeration cue) and answers **2**. Gold **3**. | **[F4]** the resolution evidence is split across chunks, so retrieval sees only the superseded version, with no cue | N-U1b: same-key rows adjacent, never split; enumeration header |
| X2 | **Genuine conflict that changes the count differently per side, and touches another question.** The counter-row changes INC-0112 `opened` from 2026-06-20 to 2026-07-01 (out of Q2, into Q3) with an equal `updated`. | Target Q-A: 3 vs 2 → genuine ✓. But a non-target Q-C, "How many P1 incidents did tracking-gw have opened in Q3 2026?" (clean gold **0**: INC-0113 was opened 06-30), now also has a conflicting row: **0 vs 1**. | **[F9]** non-target gold changes → X6 > 0 | N-U2c: screen the counter-value against every count predicate |
| X3 | **One EU with several facts, one of them conflicting.** A counter-row e4″ conflicts on severity; non-target q-T1 asks "When was INC-0112 opened?" | e4″ restates `opened`, so q-T1's slot gains e4″ → its `required_evidence` changes | **[F8]** | N-U2b: conflict rows fill no slots |
| X4 | **Missing field that should not invalidate unrelated facts.** INC-0115 is still open (`closed` empty). Question: "What was the root cause of INC-0115?" | The row EU asserts root_cause (fine). Does it assert `closed = null`? A system might claim "INC-0115 was never closed", which is true, or "closed date unknown". Under [P] the support of either claim is undefined. | **[F10]** | N-U2d: explicit "open" token; no field redaction |
| X5 | **AM-1a silent omission + N-U1b headers.** The `fatal` op deletes INC-0112's row; the header "rows 11–20 of 25" is left unrecomputed. | The chunk shows 9 rows for the range 11–20 → a visible gap → the instance is no longer "silent" but is scored as diagnostic | accidental cue; it contradicts AM-1a's premise | INV-U1: headers recomputed after any row op; the validator checks range contiguity and totals |
| X6 | **Side coverage + co-located sides** | see §3.2 case 5 | **[F11]** | N-SC condition (c) |

### 4.1 Further contradictions found

- **K-1** Prop §5.4 lists a "count 0" fixture, while Prop §5.2's support rule makes zero counts vacuously supported (F2). These are internally inconsistent.
- **K-2** Prop §5.4 says `missing/redundant` for counts removes "a restatement (e.g. an `issues` mention) or a duplicate source of the same record". Under N-U2b and OD-2, a *duplicate row* in the clean corpus is not allowed: clean has exactly one row per key (Prop §2.2). So the only redundant targets for T6 are text restatements in `issues` or `meetings`. The quota (Gen §3.5: 1 T6 redundant; 3 under AM-1b) must be met by rendering incident restatements in text sources. That is feasible but **unverified**.
- **K-3** Prop §6.3 gives the EU ID `eu:inc:INC-0112:db:0`, while WM §2 and [C] Spec §2.1 use `eu:<fact_id>:<source>:<i>`. This is a scheme change, which is part of the U-2 amendment, not a pure M1 detail.
- **K-4** Prop §3.3 example (3) labels `gold_value_sides: {"2": 0, "1": 1}` with string keys for count values. If kept, keys must be canonical serialized values (Gen §4.1). Minor.

---

## 5. Required schema and validation changes (if the corrections are adopted)

| ID | Change | Schema (M1) | Validation (new or changed) |
|---|---|---|---|
| N-U1a | records, not rows | `count_spec` evaluates distinct keys after `resolve()` | T-U11 fixture: a counter-row flipping *into* the predicate (row count 4, record count 3) |
| N-U1b | enumeration headers; ordering; same-key adjacency; window-chunk support | `Chunk.header` gains `row_range`, `row_total`, `date_span`; the chunker orders `db` rows by the primary date field | INV-U1 (headers consistent with rows in every snapshot); INV-U2 (same-key rows in one chunk); T-U12 extended; count-support fixtures for 0, 1 and 5, with a missing window chunk |
| N-U1c | `out_of_coverage` status | enum value | INV-U3: no pilot instance has it (asserts F5) |
| N-U1d | fixed-predicate T6 templates | template field `predicate` | T-U14: F1 under the fixed predicate; A1 audit guideline |
| N-U2a | terminology; row-EU sidecar | WM §3.4: `unit_kind`, `record_key`, `field_facts`, `field_spans`, `counterfact_fields`, `slot_eligible` | T-U13: row spans; T-I13 provenance per field |
| N-U2b | conflict rows fill no slots | `slot_eligible = false` for role `conflict` | T-U11: non-target restatement case X3; T-I12 (non-target invariance) must pass with counter-rows present |
| N-U2c | EU-level exclusivity + predicate screen | `cand()` computed over the EU's asserted facts; counter-value screen | T-I11 extended to EU level; a new T-U19-style fixture for X2 |
| N-U2d | null semantics | catalogue: `closed` renders "open" when null | T-U13 |
| N-SC | side coverage with value condition | none (scoring-side) | Val: a new metric fixture set covering cases 1–7 of §3.2 (especially 5 and 5′); a D6 sample stratum for conflicts |

**Count impact of every correction in this review:** none. Instances stay at 300, scored 292 and diagnostic 8 (or 288 / 12 if AM-1a is adopted), and E_s 196 (or 194). The assignment table, runs and LLM-call budgets are unchanged. Token estimates are affected only by N-U1b header text; this is not recomputed, and P1 measures it.

## 6. Impact on scoring and metrics (summary)

| Metric | Affected by | How |
|---|---|---|
| Correctness (§9.2) | N-U1a | gold counts now count records after resolution; the scorer itself is unchanged |
| Support (§9.3) | N-U1b | count claims need all window chunks cited (replaces the "every presented qualifying row" rule) |
| Citation precision (§9.3) | N-U1b | a window chunk with no qualifying row is *relevant* to a count claim (removing it breaks support), consistent with the ALCE-style definition |
| Evidence recall / coverage (§9.1) | N-U2b | conflict rows do not hit slots |
| TaskSuccess (§9.4) | N-SC | coverage required for the 13 conflict instances per E_s |
| New metric | N-SC | conflict side coverage rate |
| UAR | — | unchanged |

## 7. Decisions remaining with the owner

| # | Decision | Options |
|---|---|---|
| 1 | Adopt **N-U1a** (records, not rows) | needed for any OD-2 option that allows duplicate keys; no real alternative |
| 2 | Retrieval-completeness visibility for counts | **N-U1b** (headers, ordering, window-chunk support) / exclude zero counts and accept F3 as a limitation |
| 3 | Adopt **N-U2b + N-U2c** | needed for X6 = 0 with row EUs; the alternative is to drop T6 conflicts and row-level missing (changes the Spec §5.2 table) |
| 4 | Null semantics **N-U2d** | explicit "open" token / exclude incidents with null fields from questions |
| 5 | Side-coverage definition **N-SC** | with value condition (c) [recommended] / Prop §3.5 as written (fails case 5) / no side coverage (committed §9.4) |
| 6 | Where side coverage lives | a separate metric included in success [recommended] / a support condition (changes UAR) |
| 7 | All Prop decisions still open | OD-1 (AM-1a…d), OD-2, OD-3, OD-4, U-1, U-2, per the Prop §9 checklist |

## 8. Files

- **Inspected:**
  - `docs/M1-PROTOCOL-AMENDMENT-PROPOSAL.md`: §3, §5, §6 read in full from the current file; other sections by heading.
  - `docs/STAGE1-PILOT-SPECIFICATION.md`: §2.1, §2.3, §3, §3.6, §4.1, §4.3, §5.1, §5.2, §6.1, §6.2, §7.2, §9.0–§9.5, §11.2, re-quoted from earlier reads in this session.
  - `docs/STAGE1-DECISIONS.md`: D7.
  - `STAGE0-FOUNDATION.md`: §4, §8.3.
  - `docs/M1-WORLD-MODEL-DESIGN.md`: §2, §3.3, §3.4, INV-Q5.
  - `docs/M1-DEFECT-TRANSFORMS.md`: §1.2, §2, §4.
- **Created:** this file only.
- **Not modified:** Stage 0, Stage 1, the Proposal, and all other M1 documents.
