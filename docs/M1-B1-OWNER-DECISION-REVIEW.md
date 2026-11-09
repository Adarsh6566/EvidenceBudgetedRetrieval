# M1 — Bundle B1 Owner-Decision Review (D-1 Completeness Index + U-1 Count Completeness + D-8 Safeguards)

**Type:** Review file, with **revision 2: clarification pass for BL-1 to BL-4** (§12) and **revision 3: INV-CNT1 enforcement and the T6 `redundant` hosting precondition** (§13). **Revision 5 (2026-11-03): the owner approved B1 and authorised the register update; the decision record is §14.** Revisions 1–4 were written with no approval recorded and no checkbox ticked. In revision 5 only this file and `docs/M1-OWNER-DECISION-REGISTER.md` were modified.
**Date:** 2026-11-02

**Decision state at review time:**

- **B3 (OD-4 + D-3) is APPROVED with scope A** (2026-11-02). A-11 is undecided.
- **B2 (U-2 + D-4, with the §16 scope I-1 + I-3 first clause) is APPROVED** (2026-11-02), on the clarified wording of `docs/M1-B2-OWNER-DECISION-REVIEW.md` §9.
- **D-1, D-1a, U-1 and D-8 (bundle B1) were PROPOSED — NOT APPROVED at review time (revisions 1–4); they were APPROVED on 2026-11-03 (§14).** Every other decision stays open (D-2, D-5, D-6, D-7, OD-3, NULL, DRY, §17 application).

No B1 brief existed before this review: no file in `docs/` matched "B1".

**Labels used for proposed fixes:**

- **[S1-AM]** correction to *proposed* Stage 1 amendment text (§17 A-items; none is applied);
- **[M1]** register or M1-design wording only;
- **[OWNER]** an explicit owner choice between stated options.

**Sources inspected** (read in this session; quotations are verbatim):

| Short name | File and sections |
|---|---|
| Reg | `docs/M1-OWNER-DECISION-REGISTER.md`: §D-1, §D-1a, §D-2 item 4, §D-3 item 5, §D-4 item 5, §D-6, §D-7 item 4 (C6), §D-8, §OD-3 §3a, §U-1, §U-2, §15, §16, §17, §19, §20, "Owner decisions recorded" |
| S0 | `STAGE0-FOUNDATION.md`: "Required evidence set, E\*(q)" definition; Missing defect row |
| Spec | `docs/STAGE1-PILOT-SPECIFICATION.md`: §1.1, §1.3, §2.1, §2.3, §3 (`db` row and D5 paragraph), §3.6, §4.1, §4.3, §5.1, §5.2, §5.3, §6.2, §7.2, §8.2, §8.3, §9.1, §9.3 |
| R2 | `docs/M1-REVISION-2-ARCHITECTURE-PROPOSAL.md`: slot R_k definition (line 223); "Interaction with the missing transforms" (lines 428–432); I-6 row (line 356) |
| VR | `docs/M1-REVISION-2-VALIDATION-REPORT.md`: §3 feasibility table, "Conflicting assignments identified" |
| B2R | `docs/M1-B2-OWNER-DECISION-REVIEW.md`: §4, §9 (structure and the approved clarifications) |
| WM, Def | `docs/M1-WORLD-MODEL-DESIGN.md` (EU ID scheme, line 56), `docs/M1-DEFECT-TRANSFORMS.md` (§1 T6 anchor note, OD-1 paragraph): searched for `_index`, `count_spec`, "completeness index" — **no matches**, confirming Reg K-10 (the M1 designs have no index yet) |

---

## 1. Purpose of B1 and its dependencies

**What B1 decides.**

- **D-1** — whether the `db` tables gain a public, citable completeness artifact (`<table>_index`), and its form (option A: keys + status per partition). D-1a fixes what deleting one index entry means.
- **U-1** — what a count *is* over the presented corpus: enumeration from the index, per-key version resolution, the count's E\*, and the support rule for count claims.
- **D-8** — the safeguards S1–S5 that keep the index from becoming a shortcut or a defect detector.

The three are mutually defining (Reg §19.1: rule 6 / A-3 references both D-1 and U-1; "index acceptance requires S1, S2, S3 and S5"), so they are approved or rejected together.

**Why the pilot needs it.** Reg §D-1 item 1: "No committed text establishes that a `db` table is complete." Without that, the 2 T6 `missing/fatal` targets fail Spec §7.2 A2 ("Reading only the presented corpus and the public policy, the auditor reaches the gold response type and value"), because deleting a counted row leaves a smaller count that looks complete (Reg §D-2 item 1).

**Upstream dependencies (approved; not reopened here):**

| From | What B1 must use exactly |
|---|---|
| B3 (scope A) | `updated` on `incidents` and `deployments` rows only; later `updated` wins (rule 1); equal `updated` with different values = genuine conflict (rule 5); resolvable counter-row `updated′` ∈ [L, `updated_true` − 1 day]; `near_miss` adds text EUs only (Reg §D-3 item 5). |
| B2 | Record row EU asserts every business-field fact; `updated` is metadata, never a predicate field; index EU "(conditional on D-1)" is one entry asserting membership and completeness; conflict EUs are in no E\* slot but stay in `conflict_evidence`; slot membership is a property of an EU, never of a chunk; partition-key fields are never contested (§16 I-3 first clause, fields per D-6); I-1 dynamic recomputation is the guarantee. |

**Parameter, not dependency:** D-6 (partition granularity, date fields, coverage). B1 can be approved with D-6 unresolved **only if** B1's own text does not embed a D-6 value (see I-1).

**Downstream:** D-2 (index-based OD-1 resolution) and B4 (OD-3 count-conflict gold; D-7) wait for B1.

---

## 2. Review of D-1 (completeness index) and D-1a (deletion semantics)

### 2.1 Claims checked

| # | Claim in Reg | Checked against | Result |
|---|---|---|---|
| 1 | Committed `db` text gives no completeness statement | Spec §3 `db` row ("table name, column header in each chunk \| one row \| none") | ✓ confirmed |
| 2 | Option A detects missing rows | Reg §D-2 item 4: "listed key, no row" is textually distinct from `(none)` | ✓, given BL-1 is fixed (what counts as "the record's evidence" must be one rule) |
| 3 | Option A does not reveal predicate values | Reg §D-1 item 5: keys only, opaque `INC-nnnn`, entries for every partition | ✓ under S1 and S3; the answer bound "answer ≤ \|keys\|" remains public, which is what S2 guards |
| 4 | Option C leaks the answer; option D forces AM-1a | Reg §D-1 item 3; VR option table (line 75) | ✓ consistent with Reg §D-2 counts table |
| 5 | Index entries never change in defect variants except a declared entry deletion | Reg §D-1a; INV-IX1/IX2; B3 `near_miss` rule | ✓ — counter-rows reuse the key (B2), `near_miss` adds no row (B3), missing deletes rows only |
| 6 | Deleting one entry gives `unknown_completeness` → abstain, without side effects | Reg §D-1a row 1 | ✓ semantics; **admissibility wording relies on unapproved S-1** (I-3) |
| 7 | Deleting the whole index is never generated | Reg §D-1a row 2; Spec §5.3 | ✓ correctly inadmissible under approved I-1 |
| 8 | Partition rows "fit in one or two chunks (≤ 20 rows)" | Spec §3.6 "`db`: 10 rows per chunk" | **✗ arithmetic does not hold** (BL-4) |
| 9 | Partition identity format | Reg §D-1 item 5 `incidents/svc:tracking-gw/2026-Q2` vs Reg §OD-3 §3a `incidents/tracking-gw/2026-Q2` | **inconsistent** (N-3) |
| 10 | D-1 can be approved with D-6 as a parameter | Reg §19.1; A-1 text "(service × quarter of the primary date)" | **✗ A-1 embeds D-6's candidate value** (I-1) |

### 2.2 D-1 findings

- **F-D1-1 (→ BL-4, blocker).** A-2's chunk arithmetic and same-key rule. See §5.
- **F-D1-2 (→ I-1, important).** A-1 hard-codes "(service × quarter of the primary date)". That is the D-6 *candidate*, not a parameter. "Primary date" is also undefined for `deployments`: B2R §9 withdrew the inference that it is `date`, and left it to D-6.
- **F-D1-3 (→ I-5, important).** The index document's chunking is unspecified. Spec §3.6 says "`db`: 10 rows per chunk, column header repeated" for *tables*; `<table>_index` is a new `db` document. Spec §3.6 also says "Every chunk carries … the document's visible title/date header". Whether the coverage statement is part of that repeated header is not stated. If it is not, a chunk holding entry π does not show the coverage that makes an *absent* entry interpretable.
- **F-D1-4 (→ I-3, important).** D-1a's admissibility text says "if admissible: S-1 means no other count question uses π". S-1 (one count question per partition) is the I-3 second clause that B2 explicitly **excluded**. The approved guarantee is I-1 recomputation, which already rejects any realisation that changes a non-target. Separately, Spec §5.1 `fatal` says "choose the slot seeded". With E\* = {I_π, R_k…}, the seeded choice set for T6 `fatal` must be stated: Reg §D-2 recommends a row deletion, while D-1a calls entry deletion "an alternative realisation".
- **F-D1-5 (N-4).** Only one status value is ever generated (`complete`). A-3's "An index entry marked `complete`" implies other statuses might exist. A missing entry, not a non-complete status, signals unknown completeness (D-1a). This is harmless if stated.
- **F-D1-6 (N-5).** A deployments index is required by A-1 and S3, but no count question uses `deployments` (Reg §D-6 item 3: its only non-partition field `version` "fails S1 naturally"). D-6's candidate fixes incident `opened` dates only. The deployments coverage, and the dates that fall in it, are unspecified. Either D-6 states them or A-1 drops the deployments index. [OWNER]

---

## 3. Review of U-1 (count completeness)

### 3.1 Claims checked

| # | Claim | Checked against | Result |
|---|---|---|---|
| 1 | Count = distinct keys after resolution | Reg §U-1 "Count" row; A-3 "counting distinct record keys"; B2 U-2 "Several rows of one key fill **one** slot" | ✓ consistent |
| 2 | E\* = I_π per partition + R_k per listed key, R_k = rows **plus text restatements** | Reg §U-1 item 4; A-5 "(the rows and text restatements asserting its predicate fields)"; R2 line 223 | ✓ consistent with Spec §2.3 ("the slot is the set of all EUs that state that fact's **current** value") |
| 3 | Complete enumeration needs "a presented row for every listed key" | Reg §U-1 "Complete enumeration" / "Incomplete enumeration"; A-3 "the current row … of every listed record … or a listed record has no row"; A-7 "a chunk holding a slot-eligible row" | **✗ contradicts claim 2** (BL-1) |
| 4 | Genuine conflict on a predicate field → `answer_with_conflict` [n₀, n₁] | Reg §U-1 "Conflict" row; Reg §U-1 item 7 test "conflict does not change count"; Reg §OD-3 item 4 (answer-changing eligibility) | **✗ internal inconsistency** (BL-2) |
| 5 | Public rule 6 lets an auditor reach the gold for conflicts | A-3 ("current row (rule 1)"); Spec §1.3 rule 5; Spec §7.2 A2 | **✗ A-3 is silent when rule 1 does not decide** (BL-2) |
| 6 | Support rule (i) + (ii) is necessary and sufficient | Reg §U-1 item 5; A-7 "supported iff"; Spec §9.3 "**supported** iff the concatenated text of Cit(k) entails *k*" | **✗ A-7 replaces entailment instead of adding to it** (BL-3) |
| 7 | Out-of-coverage windows are never generated | Reg §U-1 "Unknown completeness" ("not generated (F5)"); A-12 "filter F5" | ✓ intent; **F5 is not a committed filter** (Spec §4.3 has F1–F4) (I-2) |
| 8 | S0 "minimal set" is respected | S0: E\* is "The minimal set of EUs that together entail the gold answer" | ✓ — R_k for a *non-qualifying* key is needed to exclude it, so it is minimal |
| 9 | Recall and coverage work with the new slots | Spec §9.1 recall formula over slots | ✓ — I_π is an ordinary slot; a system that skips the index loses recall, as intended |

### 3.2 U-1 findings

- **F-U1-1 (→ BL-1, blocker).** Row-or-restatement. See §5.
- **F-U1-2 (→ BL-2, blocker).** Conflicts under the public rule. See §5.
- **F-U1-3 (→ BL-3, blocker).** "Supported iff". See §5.
- **F-U1-4 (→ I-2, important).** A-12 is labelled "(compatible)", but it adds a fifth automatic filter to Spec §4.3, which lists F1–F4 only. It is also missing from the "Proposed wording" lists of D-1 (A-1, A-2, A-3) and U-1 (A-1, A-2, A-3, A-5, A-7), although it cites "D-8 S1, U-1". So it is unclear whether B1 approval covers A-12.
- **F-U1-5 (→ I-7, important).** Count comparisons outside T6. Reg §D-7 item 4 row C6 uses a T5 question "Which had more P1 incidents opened in 2026-Q3, `tracking-gw` or `notify-svc`?". VR lists "A T5 count comparison competes with T6 for partitions under S-1". But A-12, S1, S2 and S4 are written for "T6 templates" and "the 12 T6 questions". Whether U-1 governs counted sub-questions of T5, or such T5 templates are excluded, is unstated.
- **F-U1-6 (N-1).** Spec §7.2 A4 ("A string search for the answer value and key entity over the presented corpus finds no unlisted EU that also states it") has no clear meaning for a count answer: the value is a small integer, and the key entity (`tracking-gw`) appears in every index entry of that service. Val needs an A4 definition for counts (for example: a search for each listed key and for each unlisted key of the same service).

---

## 4. Review of D-8 (safeguards)

### 4.1 Per safeguard

| ID | Status in Reg | Assessment | Finding |
|---|---|---|---|
| **S1** | mandatory; COMPATIBLE CLARIFICATION | Sound. Its "≥ 1 non-partition field" interacts with BL-1: a text EU asserts one fact (B2), so a text restatement can fill R_k only if the predicate filters on exactly one non-partition field. | BL-1 fix option (i) changes "≥ 1" to "exactly 1" |
| **S2** | mandatory; thresholds REQUIRE DRY-RUN EVIDENCE | The heuristics guarded ("answer = number of keys", "answer = 0") are the right ones. Arithmetic on 12 questions: "at most ⅓" = at most 4; "at least ½ of counted partitions" = at least 6. Two gaps: (a) it does not say S2 is measured on **clean** gold (defect gold changes `fatal` targets to `abstain`); (b) "mandatory" with provisional thresholds does not say what a dry-run R-9 failure does before the thresholds are final. | I-6 |
| **S3** | mandatory | Sound, and needed for D-1a: an absent entry is a signal only because all other partitions have entries. Its scope (both tables) depends on N-5. | — |
| **S4** | required, non-blocking | Sound. Incident non-partition fields under the D-6 candidate: `severity`, `closed`, `root_cause` (Spec §1.1; `opened` is the partition date). "≥ 2 distinct" is satisfiable with `severity` and `root_cause`. | — |
| **S5** | mandatory | Sound as a principle, but **A-2's same-key rule creates a defect-only artifact** that S5 forbids (a chunk shorter than 10 rows mid-table, only when a counter-row pair straddles a boundary), and a fixed true/counter order within the pair would reveal the injected row of a genuine conflict. | BL-4 |

### 4.2 Interaction with the public policy

Spec §1.3: the rules are "rendered into the corpus as a document called *"Orrinvale Documentation Policy"* and also included verbatim in every system's instructions". A-3 (rule 6) therefore becomes part of **every snapshot** and **every system prompt**.

- Good for S5: the text is identical in clean and all variants.
- Consequence: A-3 is read by systems and by the A2 auditor, so it must be complete for every gold case, including conflicts (BL-2). The prompt-token estimate (Spec §12.5) changes slightly; Reg already says tokens are not recomputed (N-6).

---

## 5. Approval blockers

| ID | Exact ambiguity or contradiction | Why it matters experimentally | Smallest precise change | Label |
|---|---|---|---|---|
| **BL-1** | **Is a record's evidence its row only, or its row or a text restatement?** E\* says *or*: Reg §U-1 item 4 "slot R_k … (its resolved row EUs plus text restatements of k's predicate fields)"; A-5 "(the rows and text restatements asserting its predicate fields)"; R2 line 431 realises T6 `redundant` by removing "a text restatement of a record's φ-field (e.g. an `issues` comment "INC-0112 (P1) …") while the row remains". The completeness and support rules say *row only*: Reg §U-1 "Complete enumeration … a presented row for every listed key"; "Incomplete enumeration: a listed key without a presented (slot-eligible) row → `abstain`"; A-3 "If … a listed record has no row, the count cannot be determined"; A-7 "a chunk holding a slot-eligible row". **Second defect:** if a predicate filters on two non-partition fields, a one-fact text EU cannot supply R_k, which breaks Spec §2.3's slot meaning ("any one of them supplies one required fact"). | (a) Spec §5.1 `redundant` says "some (not all) EUs of a multi-EU slot", with the slot chosen by seed. If the seed deletes the **row** and keeps the restatement, E\* says `answer`, but public rule 6 says "cannot be determined": **A2 fails** for the 1 T6 `redundant` target × 2 seeds. (b) A claim citing the restatement gets recall credit (§9.1) but is unsupported under A-7: retrieval and support metrics disagree about the same EU. (c) Restricting R_k to rows is not a way out: Spec §2.3 / A4 force restatements into the slot ("A restatement that the generator did not anticipate is a benchmark bug"), and with single-EU slots and one alternative T6 `redundant` becomes unrealisable, which would change the Spec §5.2 table (CNT). | **Recommended (i) + (ii):** (i) S1 and A-12: count predicates filter on **exactly one** non-partition field. (ii) Replace "row" by "statement" in the completeness and support texts: A-3 "… together with a current statement of the filtered field for every listed record (its current row under rule 1, or a text statement of that field) … If the entry is absent, or a listed record has no such statement, the count cannot be determined."; A-7 "… for every listed record, a chunk holding a slot-eligible EU of its slot R_k …"; Reg §U-1 "Complete / Incomplete enumeration" rows likewise. The B2-approved U-2 note ("the slot R_k is filled by any slot-eligible row EU") is descriptive and stays true; it is not reopened. **Alternative [OWNER]:** keep "row only" and add to Def: "T6 `redundant` deletes only text restatements; the row slot member is never the deleted one" — this fixes (a) but not (b). | [S1-AM] A-3, A-5 (unchanged), A-7, A-12; [M1] U-1 rows, S1 |
| **BL-2** | **What public rule 6 says when a listed record's filtered field genuinely conflicts.** A-3 determines the count from "the current row (rule 1) of every listed record". For a genuine counter-row, `updated` is equal (B3), so rule 1 does not decide, and Spec §1.3 rule 5 says the sources "**genuinely conflict**". A-3 then gives no count. In addition, Reg §U-1 "Conflict" maps *any* genuine conflict on a predicate field to `answer_with_conflict` [n₀, n₁], while its own test list includes "conflict does not change count" and Reg §OD-3 item 4 requires "different, defined, non-tie" answers. | The 4 T6 `genuine` targets (Spec §5.2) × 2 seeds = **8 scored instances** have gold `answer_with_conflict`. An auditor reading only the corpus and policy (A2) can conclude "cannot be determined" (abstain) or pick one row, so A2 is not met by the text. A non-target count over a partition with a non-answer-changing conflict would get the wrong gold from the U-1 table (I-1 would then flag a spurious side effect). | Append to A-3: "If rule 5 applies to the filtered field of a listed record, the count is determined once for each of the conflicting statements; if these counts differ, the sources genuinely conflict about the count; if they are equal, that count is determined." Reword Reg §U-1 "Conflict": "a predicate field genuinely conflicts for some listed key **and the two resolutions give different counts** → `answer_with_conflict` [n₀, n₁] (OD-3); if they give the same count → `answer` n." The gold *representation* and side coverage stay with B4 (OD-3); this fixes only the determination rule. | [S1-AM] A-3; [M1] U-1 row |
| **BL-3** | **A-7 redefines support for count claims instead of adding to it.** A-7: "A count claim is supported iff its citations include …". Spec §9.3: "A claim *k* … is **supported** iff the concatenated text of Cit(k) entails *k*". Read literally, A-7 makes a claim "There were 5 P1 incidents" supported whenever it cites the right chunks, whatever number it states. It also leaves open whether the support judge (NLI + LLM, D6) is consulted for count claims. | Support feeds UAR_all, the **guardrail metric** (Spec §9.3), and `success` (§9.4). A wrong count would be "supported but incorrect" instead of unsupported, which changes UAR for every count instance; and the judge-validation protocol (§7.3) would not know which rule to validate. | A-7: "A count claim is supported iff the concatenated text of Cit(k) entails it (as above) **and** its citations include …". Same "and" in Reg §U-1 item 5. | [S1-AM] A-7; [M1] U-1 item 5 |
| **BL-4** | **A-2's chunking guarantee is arithmetically false and creates a defect-only artifact.** A-2: "rows with the same key are adjacent and never split across chunks; the rows of one partition must fit in one or two chunks (≤ 20 rows)". Spec §3.6 fixes "`db`: 10 rows per chunk". Under fixed 10-row chunks, a run of n contiguous rows starting at the last position of a chunk spans 1 + ⌈(n − 1)/10⌉ chunks, so two chunks are guaranteed only for **n ≤ 11**, not 20. The never-split rule also forces a chunk of 9 rows when a same-key pair straddles a boundary, which happens only when a counter-row exists, i.e. only in `C_conflict`. A-2 also does not fix the order inside a same-key pair, or a tie-break for rows with the same (service, primary date). | (a) Spec §3: "counts ≤ 5 over rows that fit in one or two chunks" is the committed limit; A-2 claims to enforce it but does not. (b) A short mid-table chunk that exists only in conflict variants is the kind of incidental cue S5 (mandatory) forbids, and L5 may detect. (c) If the counter-row always follows the true row, its position reveals which side is injected in a genuine conflict. (d) Without a key tie-break, row order is not deterministic (Spec §14). | Replace A-2 by: "Each partition's rows start a new chunk; a chunk holds up to 10 rows, with the column header repeated; rows are ordered by (service, partition date, key); rows with the same key are adjacent, in seeded order, and never split across chunks; in every snapshot, a counted partition holds at most **10** rows, so its rows fit in one chunk." Partition-aligned chunks make short chunks normal in the clean corpus. **Alternative [OWNER]:** the same partition-aligned chunks, but allowing two chunks, with the cap set to **19 rows in every snapshot, counter-rows included**. A two-chunk partition has one internal boundary, so at most one same-key pair can straddle it (9 + 10 rows); 20 rows would then need three chunks. The dry-run's records-per-partition histogram (Reg §15 item 6) checks either cap. | [S1-AM] A-2 (amends §3.6 "10 rows per chunk"); [M1] K-9 note |

**Important clarifications** (resolve before implementation; they do not invalidate the design):

| ID | Issue | Smallest change | Label |
|---|---|---|---|
| **I-1** | A-1 embeds D-6's candidate "(service × quarter of the primary date)"; "primary date" is undefined for `deployments` | A-1: "… each index entry lists the keys of every record in one partition, as defined in §3 (partition rule, D-6)"; D-6 must name the partition date field of each indexed table | [S1-AM] A-1; [M1] D-6 |
| **I-2** | A-12 adds filter F5 to Spec §4.3 but is labelled "(compatible)" and is not in D-1's or U-1's wording lists | List A-12 in Reg §U-1 item 6 and §D-8; relabel it "new filter F5 (restricts generation only)". Whether a new generation filter counts as an amendment is an owner choice; it changes §4.3 text either way | [OWNER]; [M1] |
| **I-3** | D-1a admissibility cites unapproved S-1; the T6 `fatal` seeded slot-choice set is unstated | D-1a row 1: "Generated only if the I-1 recomputation shows no non-target change." Add to Reg §D-2: "For T6 `fatal`, the seeded slot choice ranges over {R_k : k listed} ∪ {I_π}" **or** "over {R_k} only" | [OWNER] choice set; [M1] wording |
| **I-4** | Order inside a same-key pair (S5) | folded into BL-4 ("in seeded order") | — |
| **I-5** | Index-document chunking and the coverage line are unspecified | Append to A-2: "Index entries are rendered as rows, up to 10 per chunk; the coverage period is part of the index's column header and is repeated in every chunk." | [S1-AM] A-2 |
| **I-6** | S2 basis and pre-threshold behaviour | Reg §D-8 S2: "measured on the clean gold of the 12 T6 questions. Until the owner fixes the thresholds, an R-9 result is reported against the provisional values; a failure blocks generation and triggers no fallback (D-5)." | [M1] |
| **I-7** | Counts inside T5 comparisons | Either "pilot T5 templates compare non-count values only" (recommended: avoids T5–T6 partition contention, VR (i)), or "U-1 applies to every counted sub-question, and S1–S4 apply to it" | [OWNER] |

**Non-blocking:**

| ID | Issue | Note |
|---|---|---|
| N-1 | Spec §7.2 A4 for counts | Val must define it (§3.2 F-U1-6) |
| N-2 | **Out of B1 scope, recorded for the owner:** the committed T2 template "What severity was the most recent incident on the service that `INC-0042` also affected?" (Spec §4.1) has the same completeness gap for its **own** `missing/fatal` targets (Spec §5.2 T2 fatal = 2). If the seed deletes the most recent row, the next most recent becomes the visible answer and A2 fails, as in OD-1. R2 I-6 covers only the cross-question case. | Needs a Def/owner decision: restrict T2 `fatal` to the hop-1 slot, exclude superlative T2 templates, or extend U-1 to superlatives. Not decided by B1. |
| N-3 | Partition ID format differs (`incidents/svc:tracking-gw/2026-Q2` vs `incidents/tracking-gw/2026-Q2`) | pick one in WM; hidden only |
| N-4 | Only status `complete` is generated | state it in A-3 or D-1 item 5 |
| N-5 | Deployments index and deployments coverage | [OWNER] in D-6 / A-1 (§2.2 F-D1-6) |
| N-6 | Tokens and prompt length (index chunks; rule 6 in every prompt) | P1 smoke run measures, as Reg already says |
| N-7 | T6 `near_miss` text distractors must not state the filtered field of any record in a counted partition (they would join R_k or create an unplanned conflict) | Def note; I-1 recomputation catches it anyway |
| N-8 | Worked-example gaps in Reg: no chunk IDs, no resolvable counter value, no restatement EUs for the INC-0101…0113 partition | §6 marks these "not specified" |

---

## 6. Worked examples (register values only; nothing invented)

**Base partition** (Reg §OD-3 §3a): question "How many P1 incidents did `tracking-gw` have opened in 2026-Q2?"; partition `incidents/tracking-gw/2026-Q2`; the index entry lists INC-0101, INC-0107, INC-0112, INC-0113; severities INC-0101 P1, INC-0107 P2, INC-0112 P1, INC-0113 P1; clean gold `answer` 3. INC-0112: `opened` 2026-06-20, `closed` 2026-06-21, `root_cause` capacity, `updated` 2026-06-22.

**Not specified in Reg:** chunk IDs; the dates and root causes of INC-0101, 0107 and 0113; whether any text restatement of their severities exists; the counter value of a resolvable INC-0112 row. The examples below do not supply them.

| # | Situation | Presented corpus (beyond the base) | Gold | Required E\* / citations (U-1 as proposed) | Effect of the B1 fixes |
|---|---|---|---|---|---|
| E1 | Complete, nonzero (clean) | index entry + 4 rows | `answer` 3 | I_π; R_0101, R_0107, R_0112, R_0113. Claim "3" cites the index chunk and chunk(s) holding the four rows | BL-3: also must entail "3" |
| E2 | Known zero (Reg §D-2 item 4) | entry "`tracking-gw \| 2026-Q3 \| complete \| (none)`" | `answer` 0 | I_π only; "For `(none)`, (i) suffices" | — |
| E3 | Listed key missing (`fatal` on R_0113, index-based D-2) | INC-0113 row deleted; the entry still lists it | `abstain` | no complete alternative | BL-1: every EU of R_0113 (row **and** any restatement) is deleted, as Spec §5.1 `fatal` already requires |
| E4 | Entry deleted (D-1a) | entry π absent; the 4 rows visible | `abstain` (`unknown_completeness`) | I_π empty | I-3: admissible only through I-1; allowed only if the owner includes I_π in the `fatal` choice set |
| E5 | Genuine conflict (Reg §OD-3 §3a) | db:1 = INC-0112 with `severity` P2, `updated` 2026-06-22 (equal) | `answer_with_conflict` [2, 3] | R_0112 = {db:0}; db:1 in `conflict_evidence[1]` (B2) | BL-2: public rule 6 now determines "3 under one statement, 2 under the other" |
| E6 | Resolvable conflict on INC-0112 | counter-row with `updated` 2026-06-21 (the only valid date, K-13); **counter value not specified** | `answer` 3 (policy-preferred) | as E1; the counter-row is in no slot (B2) | a claim relying only on the counter-row is stale-supported (Spec §9.3) |
| E7 | `redundant` (R2 line 431) | the `issues` restatement "INC-0112 (P1) …" deleted; row kept | `answer` 3 | R_0112 = {db:0} survives | consistent before and after the fix |
| E7′ | `redundant`, seed deletes the **row** and keeps the restatement | INC-0112 row deleted; restatement kept | E\*: `answer` 3. Current A-3: "cannot be determined" | — | **BL-1 case.** After fix (ii): `answer` 3, with the restatement chunk citable. Under the BL-1 alternative, E7′ is never generated |

(E2 is from a different register example than the Q2 partition; the two are not claimed to be one consistent world.)

---

## 7. Cross-document consistency matrix

| Topic | Committed (S0 / Spec) | Reg (B1 text) | R2 / VR | M1 designs | Status |
|---|---|---|---|---|---|
| Completeness artifact | none (Spec §3 `db` row) | `<table>_index` (D-1 A) | RV-11 | absent (K-10) | amendment needed (A-1); designs updated after approval |
| R_k membership | Spec §2.3 "all EUs that state that fact's current value" | U-1 item 4, A-5: rows + restatements; U-1 defs, A-3, A-7: rows | R2 line 223: rows + restatements | absent | **BL-1** |
| Conflict count | Spec §1.3 rule 5; §6.2 "both values" | U-1 Conflict row; A-3 silent | X-6 withdrawn (K-8) | Def: "OD-3, still open" | **BL-2**; representation in B4 |
| Count support | Spec §9.3 entailment | A-7 "iff its citations include" | R2 §3.1 index + rows | absent | **BL-3** |
| Chunking | Spec §3.6 10 rows; §3 "one or two chunks" | A-2 ≤ 20 rows, never split | RV-9 ≤ 20 | absent | **BL-4**, K-9 |
| Partition definition | none (Reg §D-6 item 1) | parameter (§19), but A-1 embeds a value | service × quarter | absent | I-1 |
| Generation filter | Spec §4.3 F1–F4 | A-12 "filter F5" | Rev F5 | absent | I-2 |
| Index-entry deletion | Spec §5.1 seeded slot | D-1a, via S-1 | R2 line 432, via S-1 | absent | I-3 |
| Counts / gold mix | Spec §5.2: 292 / 8; 129 / 54 / 13 | unchanged | unchanged | unchanged | ✓ (provided the dry-run is feasible) |
| T6 `fatal` gold | Spec §5.1 abstain; §6.2 | E3 / E4 abstain | VR §4 | Def OD-1 open | ✓ after BL-1 |
| Conflict EU in slots | B2-approved A-6 | E5 R_0112 = {db:0} | — | — | ✓ |
| `updated` not a predicate | B3, B2 | U-1 resolution only | — | — | ✓ |
| Public policy | Spec §1.3 rendered and in every prompt | rule 6 added | — | — | ✓ S5; must be complete (BL-2) |

---

## 8. What B1 approval would and would not authorise

**Would** (once the blockers are fixed and the owner approves):

- adopt index design A, with D-1a deletion semantics, in principle;
- adopt the U-1 definitions, E\* for counts and the count support rule, as corrected;
- adopt S1, S2, S3 and S5 as mandatory acceptance conditions and S4 as required (non-blocking), with the S2 thresholds provisional;
- accept the corrected A-1, A-2, A-3, A-5, A-7 (and A-12, if the owner includes it) as **proposed** Stage 1 amendment text;
- make A-6's "[Conditional on D-1:]" index-EU clause unconditional, as proposed text;
- unblock D-2 and bundle B4 for decision.

**Would not:**

- apply any Stage 1 amendment, or change Stage 0;
- fix D-6 (granularity, date fields, coverage, the row cap's final value), or the final S2 thresholds;
- approve D-2, D-5, D-7, OD-3, NULL or DRY, or authorise the dry-run (R-1 to R-11);
- approve S-1 to S-4, I-2, I-3's second clause, I-4 to I-6;
- update the M1 design documents (K-10);
- generate a world, corpus, hidden gold, code or tests;
- perform any Git operation.

---

## 9. Owner decision checklist (B1; not ticked)

1. ☐ Resolve **BL-1**: ☐ recommended (i) exactly one non-partition predicate field + (ii) "statement" wording in A-3, A-7 and U-1 ☐ alternative: row only, with `redundant` restricted to restatements.
2. ☐ Accept the **BL-2** A-3 sentence and the U-1 "Conflict" row correction.
3. ☐ Accept the **BL-3** "entails … and" wording for A-7 and U-1 item 5.
4. ☐ Resolve **BL-4**: ☐ recommended partition-aligned chunks with a 10-row cap ☐ alternative: partition-aligned chunks, two chunks allowed, with a 19-row cap.
5. ☐ I-1: A-1 refers to the D-6 partition rule instead of naming it.
6. ☐ I-2: include A-12 in B1 ☐ yes ☐ no; and its label.
7. ☐ I-3: T6 `fatal` slot-choice set ☐ {R_k} ∪ {I_π} ☐ {R_k} only; admissibility rests on I-1.
8. ☐ I-5, I-6 wording.
9. ☐ I-7: T5 count comparisons ☐ excluded ☐ governed by U-1.
10. ☐ Then: approve **D-1** option A (with D-1a), **U-1** and **D-8** S1–S5, as one bundle.

N-2 (T2 superlatives) is not part of B1; the owner may want to open it as a separate item.

---

## 10. Verdict (revision 1; superseded by §12.9)

**NOT READY FOR OWNER DECISION as written.** Four blockers (BL-1 to BL-4) are contradictions or errors in the proposed text, not in the design. Each has a wording-level fix that keeps the committed counts (292 / 8; 196 = 129 / 54 / 13), the Spec §5.2 table, and the approved B2 and B3 semantics unchanged. Two of them need an owner choice (BL-1, BL-4).

**Recommended next step:** a clarification pass, as for B2, that writes the corrected A-1, A-2, A-3, A-7, A-12 and the U-1 / D-1a / D-8 rows in one place, so that a B1 approval can adopt it by reference.

**Unresolved dependencies after B1:** D-6 (and the row cap's final value); the S2 thresholds; D-2; B4 (OD-3, D-7); D-5 and the dry-run; N-2; the M1 design updates (K-10); the Stage 1 amendment application (§20 step 8).

---

## 11. Verification record

- A SHA-256 snapshot of the repository's files was taken before this file was written. The before/after comparison and this file's own hash are reported in the session (a file cannot contain its own hash).
- Every quotation above was copied from the files listed under "Sources inspected", read in this session.
- **Statement:** no approval was recorded, no checkbox ticked, and no Stage 0, Stage 1, register, B2/B3 or M1 design file was modified. No dry-run, generation, code, test or Git operation was performed.

---

## 12. Clarification pass (revision 2): BL-1, BL-2, BL-3, BL-4

**Status:** PROPOSED — NOT APPROVED. Nothing here is applied. B2 and B3 stay approved exactly as recorded and are not reopened.

**Labels:**

- **[S1-AM]** correction to *proposed* Stage 1 amendment text (§17 A-items). None is applied.
- **[M1]** register or M1-design wording only.
- **[OWNER]** an explicit owner choice.
- **[COMMITTED]** committed Stage 1 text, quoted and **not changed**.

**Committed rules left untouched by every fix below:** Spec §1.3 rules 1–5, §2.1, §2.3, §3.6 for `ownership`, §5.1, §5.2, §5.3, §6.2, §9.1, the §9.3 entailment definition, §9.4. Each fix edits only proposed A-items, which are themselves amendments: A-1 and A-2 amend §3 and §3.6; A-3 adds §1.3 rule 6; A-5 appends to §2.3; A-7 appends to §9.3. Otherwise it edits register rows.

### 12.1 BL-1 — Row versus text restatement (resolved)

**Five evidential roles.** A count needs five different things, and no single statement provides all of them.

| # | What must be established | Admissible evidence | Not admissible | Basis |
|---|---|---|---|---|
| 1 | **A logical record exists** and is a candidate for the count | the index entry I_π listing key k. For counting, existence matters only through listing. | A row or text EU naming an **unlisted** key is never generated (INV-IX1), and it could not make a record count. | D-1; B2 A-6 index EU "asserts that partition's membership and completeness" |
| 2 | **The record's qualifying predicate**: the current value of the single filtered field f of k | (a) a slot-eligible **row EU** of k, which asserts every business field (B2); (b) an **admissible text statement** (definition below) | counter-rows (B2: never in E\* slots); superseded, distractor or conflict-role EUs; text EUs about another field or another record; inference from other fields | [COMMITTED] Spec §2.3: the slot is "the set of all EUs that state that fact's **current** value" |
| 3 | **Partition membership** of k | the index entry I_π only | Text statements. Row fields `service` and partition date agree with I_π (INV-IX1), but they are neither needed nor sufficient for the count. | D-1 |
| 4 | **Completeness of π**: no unlisted record | the `complete` index entry I_π, read with the coverage header | anything else: visible rows, absence of rows, text | D-1, rule 6 |
| 5 | **Support for the final count** | citations whose text **entails** the count (BL-3), **and** that include I_π's chunk for every π in the window and, for every listed k, a chunk holding a role-2 EU of k | citation presence alone; entailment alone | §12.3 |

The index entry supplies roles 1, 3 and 4. A row or an admissible text statement supplies role 2. Support (role 5) needs both kinds, cited, plus entailment.

**Admissible text statement** (for role 2 only). A text EU (Spec §2.1) that:

- is in `docs`, `issues` or `meetings`;
- names the record key k verbatim;
- asserts exactly one atomic fact (k, f, v), where f is the question's filtered field (B2: "A text EU asserts exactly one atomic fact");
- states k's current W value v (role `current` or `restatement`, origin clean);
- is slot-eligible.

This is **not a new evidence type**. Such an EU is already a member of R_k under committed Spec §2.3, and A4 makes an unanticipated one a bug ("A restatement that the generator did not anticipate is a benchmark bug"). It never establishes roles 1, 3 or 4.

**Why "exactly one non-partition field".** A text EU asserts one fact. With one filtered non-partition field, one text EU fully supplies role 2, because the partition fields come from I_π (role 3). With two filtered fields, no text EU could fill R_k alone, which breaks Spec §2.3's slot meaning ("any one of them supplies one required fact"). So S1 narrows from "≥ 1" to **exactly one** non-partition field.

- The committed T6 example "How many P1 incidents did `tracking-gw` have in Q2 2026?" already filters on exactly one non-partition field (severity).
- S4 (≥ 2 distinct fields across the 12 T6 questions) stays satisfiable with `severity` and `root_cause`.

**Corrected wording:**

| Item | Corrected text | Label |
|---|---|---|
| **A-3** (§1.3 rule 6; BL-2's sentence included) | "6. An index entry marked `complete` lists every record of its partition; it alone establishes which records belong to the partition and that no other record does. A count over a partition is determined by its `complete` index entry together with, for every listed record, a current statement of the field the count filters on: the record's current row (rule 1), or a text statement that names the record's key and states that field. Records are counted by distinct key. If the entry is absent, or a listed record has no such statement, the count cannot be determined. If rule 5 applies to the filtered field of a listed record, the count is evaluated once with each of the conflicting statements: if the results differ, the sources genuinely conflict about the count; if they are equal, that count is determined." | [S1-AM] |
| **A-5** (§2.3, append) | "For a count question, required evidence is one alternative with one slot per partition in the window (its index entry) and one slot per listed record (every slot-eligible EU stating the current value of the field the count filters on: the record's row, and any text statement of that field)." | [S1-AM] |
| **A-7** (§9.3, append) | §12.3 | [S1-AM] |
| **S1** (Reg §D-8) | "Count predicates filter on **exactly one** non-partition field (`severity`, `root_cause`)." | [M1] |
| Reg §U-1 "Complete enumeration" | "`complete` index entries for all partitions of the window, and, for every listed key, at least one presented slot-eligible EU of its slot R_k (its row, or an admissible text statement of the filtered field) → `answer` n" | [M1] |
| Reg §U-1 "Incomplete enumeration" | "a listed key whose slot R_k has no presented slot-eligible EU → `abstain`" | [M1] |
| Reg §U-1 item 4 | as A-5 | [M1] |

The B2-approved U-2 note ("the slot R_k is filled by any slot-eligible row EU of k's resolved version") remains true: rows do fill R_k. It does not say *only* rows, so it is not reopened.

**Check: the one T6 `redundant` target** (Spec §5.2 T6 redundant = 1; two instances, seeds 11 and 23; gold `answer`):

1. [COMMITTED] Spec §5.1: "Delete EUs of one alternative only, or some (not all) EUs of a multi-EU slot; at least one complete alternative survives".
2. A count's E\* has **one** alternative, so the operation must be "some (not all) EUs of a multi-EU slot".
3. I_π has exactly one EU (INV-IX2). Clean has exactly one row per key (B3, Reg §D-3 item 5). So the multi-EU slot must be some R_k = {row, ≥ 1 admissible text statement}.
4. The seed chooses which EUs to delete (Spec §5.2). (a) Delete the text statement and keep the row; or (b) delete the row and keep the text statement.
5. In both cases I_π is intact (roles 1, 3, 4) and R_k is non-empty (role 2), so the enumeration is complete and the gold is **`answer` n = the clean count**. This is answerable under the corrected A-3, so the A2 auditor reaches it.
6. **B2 semantics hold.** Deleting a row EU removes all its field facts (U-2, row-level missing). I-1 recomputation must show that no non-target needs k's other fields. A text EU is one fact. No counter-rows exist in `C_missing`. Chunk co-location confers nothing.
7. **Counts:** the target keeps gold `answer`, so 292 / 8 / 196 are unchanged.
8. **Feasibility precondition (not verified):** at least one eligible T6 question must have a listed key with an admissible text statement of its filtered field. Rev K-2 already notes this as unverified. It belongs in the dry-run report. If it fails, any fallback needs owner approval (D-5); B1 does not decide it.

**Worked examples (BL-1).** All values are from Reg §OD-3 §3a and R2 line 431. The text statement is R2's `issues` comment "INC-0112 (P1) …"; its full text is not specified.

| # | Presented | Role 1/3/4 | Role 2 for INC-0112 | Gold, before → after the fix |
|---|---|---|---|---|
| E7 | comment deleted, row db:0 kept | I_π | db:0 | `answer` 3 → `answer` 3 |
| E7′ | row db:0 deleted, comment kept | I_π | the comment | E\* `answer` 3 but rule 6 "cannot be determined" → **`answer` 3** (claim "3" cites the comment's chunk) |
| E3′ | `fatal` on R_INC-0113: its row and every admissible text statement deleted (Spec §5.1 "Delete every EU in one slot") | I_π | none | `abstain` → `abstain` |
| E8 | a text EU naming INC-0112 but stating a field other than the filtered field | — | **not admissible** for a severity count | no effect on the count |

### 12.2 BL-2 — Genuine conflicts and counts (resolved)

**Setting.** A genuine conflict is defined by approved B3 and B2: a counter-row with equal `updated`, differing from the true row in **exactly one** non-partition business field g. Let f be the question's filtered field. The side counts are n₀ (k's field read from the true row) and n₁ (read from the counter-row), with every other listed key resolved normally.

| Case | Condition | Count behaviour | Gold label | Justification | Pilot status |
|---|---|---|---|---|---|
| **C-a** | g ≠ f | n determined; the conflict does not touch the count | `answer` n | rule 6 reads only f; Reg §D-4 item 5: "a conflict row changes the target's count only through the contested field" | Non-target count questions only: a T6 target's conflict must be answer-changing (Reg §OD-3 item 4). I-1 confirms the clean gold. |
| **C-b** | g = f, but both values qualify or both fail → n₀ = n₁ | n determined (A-3 new sentence: "if they are equal, that count is determined") | `answer` n | one answer value exists (F1); [COMMITTED] Spec §5.3 "Non-target questions must keep their clean gold" | non-target only; ineligible as a target (OD-3 item 4) |
| **C-c** | g = f and qualification differs → n₀ ≠ n₁ (they differ by exactly 1) | two determined counts | `answer_with_conflict` [n₀, n₁] | [COMMITTED] Spec §6.2 "Two values with equal authority and no deciding date \| `answer_with_conflict`", read with "values" = answer values (OD-3 A-9, B4) | the 4 T6 `genuine` targets × 2 seeds |
| **C-d1** | a conflict **and** an incomplete or unknown enumeration in one window | cannot be determined: rule 6's "cannot be determined" clause applies first | `abstain` | incompleteness dominates; neither side count is defined | **Not generated.** Clean has no conflicts, and one variant holds one defect type (Spec §5.3: `C_missing`, `C_conflict` …). The rule is stated for completeness. |
| **C-d2** | rule 5 applies to f for **two or more** listed keys in one window | up to 2^m counts; not "both values" | — | not representable by the committed labels | **Inadmissible.** New M1 constraint **INV-CNT1**: in every snapshot, at most one listed record per count window has a genuinely contested filtered field. [M1] Full text and enforcement: §13.1. |
| **C-d3** | conflict on a partition-key field | membership undeterminable | — | — | never generated (B2-approved I-3 first clause) |
| *(contrast)* resolvable | counter-row `updated′` strictly earlier | rule 1 decides; n from the true row | `answer` n | B3 | the 3 T6 `resolvable` targets |

**Reconciliation:**

- **Answer labels:** only the three existing labels are used. `answer_with_conflict` is assigned **only** in C-c.
- **U-1 completeness:** checked **before** conflict evaluation. Side counts exist only when the enumeration is complete (C-d1).
- **D-4 (B2):**
  - The counter-row is never in R_k: R_k = {db:0, any admissible text statement}.
  - It is in `conflict_evidence[1]` only for the C-c target instance. In C-a and C-b the question is a non-target: its `conflict_evidence` keeps its clean value, and the counter-row is in nothing of it.
  - Co-location confers nothing.
- **OD-3 (unapproved, B4):** B1 fixes only two things: when the count is determinable, and how n₀ and n₁ are computed (substituting the side's value of f for the contested key). B1 does **not** fix the `gold_values` representation or order, `gold_value_sides`, side coverage (A-10), or answer-changing eligibility (A-8). If B4 changes, C-c's label stays `answer_with_conflict` under committed §6.2; only its gold content and scoring depend on B4.
- **Counts:** the 4 T6 `genuine` targets stay `answer_with_conflict`, so 13 per E_s and 292 / 8 / 196 are unchanged. C-a and C-b concern non-targets, which keep their clean gold by Spec §5.3.

**Corrected Reg §U-1 "Conflict" row** [M1]: "for some listed key the filtered field genuinely conflicts (rule 5). If the two resolutions give different counts → `answer_with_conflict` [n₀, n₁] (representation per OD-3). If they give the same count → `answer` n. A conflict on any other field leaves the count unaffected. If the enumeration is incomplete or unknown → `abstain`."

**Worked examples (BL-2).** INC-0112 severity P1 | P2 is from Reg §OD-3 §3a; the questions marked *hypothetical* are not in the register, and their counts are derived from the register's severities only.

| # | Question | Conflict | n₀ / n₁ | Case → gold |
|---|---|---|---|---|
| X1 | "How many P1 incidents did `tracking-gw` have opened in 2026-Q2?" | INC-0112 severity P1 \| P2 | 3 / 2 | C-c → `answer_with_conflict` [2, 3] |
| X2 | *hypothetical* "How many P3 incidents … 2026-Q2?" | same counter-row | 0 / 0 (INC-0101 P1, 0107 P2, 0112 P1 \| P2, 0113 P1) | C-b → `answer` 0 |
| X3 | *hypothetical* P1 count, but the counter-row contests `root_cause` (counter value **not specified**) | g = root_cause ≠ f | 3 / 3 | C-a → `answer` 3 |
| X4 | X1's counter-row plus a deleted INC-0113 row | — | undefined | C-d1 → `abstain`; never generated |

### 12.3 BL-3 — A-7 semantic support (resolved)

**Corrected A-7** [S1-AM] (§9.3, append): "A count claim is supported iff the concatenated text of its citations entails it, as above, **and** its citations include (i) the chunk(s) holding the `complete` index entry of every partition in the window, and (ii) for every listed record, a chunk holding a slot-eligible evidence unit of that record's slot (its current row, or a text statement of the filtered field). For a record whose filtered field genuinely conflicts, (ii) instead requires a chunk holding an evidence unit of the side the claim asserts. For an entry listing no records, requirement (ii) is empty; entailment is still required."

**Corrected Reg §U-1 item 5** [M1]: the same conjunction. Replace "For `(none)`, (i) suffices." with "For `(none)`, requirement (ii) is empty; entailment is still required."

Side sets are OD-3's (B4). Until B4, Reg §OD-3 §3a's `[[db:0], [db:1]]` is the working example.

**How this preserves the committed metrics:**

| Metric (Spec) | Effect |
|---|---|
| supported(k), §9.3 | For count claims: entailment **∧** citation requirement. Non-count claims are unchanged. The conjunction can never mark supported a claim that §9.3 entailment rejects, so a wrong count is never "supported". |
| Support judge (D6, §7.3) | still decides entailment. The citation requirement is a deterministic evaluator check, so judge validation is unchanged. |
| UAR_all, UAR_answered | definitions unchanged. They can only stay equal or rise relative to an entailment-only reading; they never hide a wrong count. |
| cit_recall | formula unchanged, with supported(k) as above |
| cit_precision | Relevance test (b) ("supported by Cit(k) and not by Cit(k) \ {c}") marks each required citation relevant, because removing it breaks the requirement. Consistent. |
| Stale-supported | definition unchanged; the B2-approved D-4 stale-support mapping applies |
| success(q) §9.4; side coverage (A-10, B4) | Both use "supported", so they inherit the conjunction. |

**Search for citation presence used as a substitute for entailment** (performed in this session by text search over all docs, Stage 0 and Stage 1):

| Location | Text | Assessment |
|---|---|---|
| Reg §U-1 item 5 | "a count claim is supported iff its citations include" | **substitute**: corrected above [M1] |
| Reg §U-1 item 5 | "For `(none)`, (i) suffices." | **substitute**: corrected above [M1] |
| Reg §17 A-7 | "A count claim is supported iff its citations include …" | **substitute**: corrected above [S1-AM] |
| Reg §OD-3 §3a | "Required citations per side … \| Must cite" | lists necessary citations; never claims sufficiency. B4 should add "(necessary; entailment also required)". Not changed here. |
| Reg §OD-3 item 5; §17 A-10 | "some claim (a) is supported …"; "a supported claim cites …" | uses support; ✓ |
| R2 lines 38, 229; Rev lines 44, 111; Prop line 384 | "A count claim is supported iff it cites …" / "… iff its citations include / contain …" | same defect, in **superseded** sources (Reg K-4, K-5; R2 superseded by Reg). Not edited; Reg is authoritative. |
| B2R lines 119, 359 | "supported iff the concatenated text … entails" | ✓ |
| Spec §2.3 | "any one of which suffices (OR)" | about alternatives, not support; ✓ |
| this review §6 E1, E2 | quotes the old "(i) suffices" | superseded by this section |

### 12.4 BL-4 — Chunking (resolved)

**On the two alternatives as framed.** The "19" in §5 was a **per-partition row cap** over 10-row chunks, not a 19-row chunk. Both readings are evaluated:

| Option | Chunk size | Partition cap | Fit with committed text | Assessment |
|---|---|---|---|---|
| **R (recommended)** | ≤ 10 rows; a new chunk at every partition boundary | ≤ 10 rows per partition, in every snapshot, counter-rows included | keeps Spec §3.6's 10 as the maximum; meets Spec §3 "one or two chunks" with one | simplest; no straddling, so no never-split case |
| A19 | ≤ 10 rows, with boundary reset | ≤ 19 rows; a partition may span two chunks | fits | capacity not needed; keeps the never-split edge case |
| C19 | 19-row chunks with reset | — | **contradicts** [COMMITTED] Spec §3.6 "`db`: 10 rows per chunk" for every table, `ownership` included | rejected: the protocol gives no reason for it |

The committed protocol gives no concrete reason for more than 10 rows per partition. Spec §1.1 has 30 incidents and 20 deployments; under the D-6 candidate (18 partitions) the averages are 1.67 and about 1.1. Whether no partition exceeds 10 is unverified until the dry-run's records-per-partition histogram (Reg §15 item 6); F-0 can shape it with owner approval. **Recommended: R.**

**Definitions under R:**

1. **Several partitions in one chunk?** No. Every chunk of an indexed table holds the rows of exactly one partition. `ownership` is not partitioned and keeps 10 rows per chunk as committed.
2. **One partition across chunks?** No. The cap of 10 in every snapshot gives exactly one chunk per non-empty partition. A partition hosting a conflict target therefore holds at most 9 clean rows. An empty partition has no rows and no chunk; its `(none)` index entry is its only evidence.
3. **Determinism:**
   - Rows are ordered by (service, partition date, key).
   - Rows with the same key occur only in `C_conflict`. Their order is drawn from the **defect seed** and recorded in the hidden defect manifest, consistent with Spec §5.2 ("The defect seed controls only *how* the assigned defect is realised").
   - Chunk boundaries are a pure function of the snapshot's rows and the D-6 partition rule. Chunk IDs stay the committed salted hashes (Spec §8.2).
   - Re-running gives byte-identical chunks (Spec §14).
4. **Conflict rows:**
   - A counter-row is in the same chunk as its key's true row: partition fields are never contested (B2), so its partition is the true row's.
   - It is adjacent to the true row, in seeded order, under the same header, with no marker.
   - It counts toward the cap.
   - A resolvable row's earlier `updated` is visible by design (rule 1).
5. **Co-location versus slot eligibility (B2, unchanged):**
   - Chunks map to EUs by containment (Spec §3.6), and slot membership is a property of the EU.
   - A chunk holding db:0 and db:1 hits R_k **through db:0 only**. It hits `conflict_evidence[1]` through db:1, and only for the C-c target. db:1 fills no slot for any question.
   - Citing that one chunk satisfies A-7 (ii) for either side. The stated value decides which side is covered (B4).
6. **No defect-only structural cue:**

   | Variant / operation | Visible change | Cue? |
   |---|---|---|
   | clean | chunk sizes = partition sizes (1–10) | — |
   | `C_missing` row deletion | one partition chunk is one row shorter | no: such sizes occur in clean; the listed key without a row is the intended signal |
   | `C_conflict` counter-row | one partition chunk is one row longer and holds a duplicated key | no: the duplicated key is the intended defect; the seeded order removes any positional cue |
   | index-entry deletion (if ever generated, §12.5 U-a) | one entry is absent; later entries shift within the index chunks | no beyond the intended one: the expected entry set (services × coverage) is derivable, so the absence *is* the signal |
   | `near_miss`, `outdated` | no `db` change (B3; Spec §5.2 T6 outdated = 0) | — |

   **Residual, not a chunking cue:** the L5 document classifier (Spec §8.3) sees an `incidents` document one row longer or shorter. That is tested at M6, and is not affected by this choice.

**Corrected A-2** [S1-AM] (§3.6, `db`; also covers I-5): "For `incidents` and `deployments`, rows are ordered by (service, partition date, key); the rows of each partition form exactly one chunk, with the column header repeated, so no chunk holds rows of two partitions; in every snapshot a partition holds at most 10 rows; rows with the same key are adjacent. `ownership`: 10 rows per chunk, column header repeated. Each `<table>_index` document renders one entry per row, ordered by partition, 10 entries per chunk, with the coverage period in the header repeated in every chunk."

**M1 additions** [M1]:

- **INV-CHK1:** every indexed-table chunk holds the rows of exactly one partition, with ≤ 10 rows, in every snapshot.
- **Gen note:** same-key pair order is drawn from the defect seed and recorded in the manifest.

**Corrected A-1** [S1-AM] (I-1): "Tables `ownership`, `incidents`, `deployments`, plus `<table>_index` for `incidents` and `deployments`; each `incidents` and `deployments` row carries an `updated` date; each index header states the table's coverage period; each index entry lists the keys of every record in one partition, as defined by the partition rule (D-6)." The B3 scope-A clause is kept as approved.

**Worked examples (BL-4)**, for partition `incidents/tracking-gw/2026-Q2` (4 rows in clean):

| Snapshot | Chunk content | Rows |
|---|---|---|
| clean | INC-0101, 0107, 0112, 0113 | 4 |
| `C_conflict` (X1) | the same, plus db:1 next to db:0 in seeded order | 5 |
| `C_missing` (E3′) | INC-0101, 0107, 0112 | 3 |
| under the old A-2 (rejected) | if the pair straddled a 10-row boundary: a 9-row mid-table chunk, only in `C_conflict` | the S5 violation removed by R |

### 12.5 Findings preserved as unresolved (not folded into B1)

| ID | Open question | Dependency | Owner decision needed | Effect on B1 approval |
|---|---|---|---|---|
| **U-a** (I-3) | D-1a admissibility cites S-1, which B2 excluded; whether entry deletion is a generated T6 `fatal` realisation | D-2; §16 I-3 second clause / S-1; D-5 F-2; dry-run | In D-2: the seeded slot-choice set ({R_k} only, or {R_k} ∪ {I_π}), and whether a narrowed set is a COMPATIBLE reading of Spec §5.2 "which slot is removed". If I_π is included: admissibility by I-1 alone, or also by S-1. | **none**, if B1 approves D-1a's **semantics only**: an absent entry → `unknown_completeness` → `abstain`; whole-index deletion never generated |
| **U-b** (I-2) | A-12 and its F5 filter; its "(compatible)" label | §4.3 question generation; §20 step 8 (amendment set) | include A-12 or not; amendment or compatible label; filter or template restriction | **none.** "Exactly one non-partition field" now lives in S1 (D-8). "Window inside coverage" is already implied by the committed clean gold (Spec §5.2: clean T1–T6 gold is `answer`; an out-of-coverage clean T6 would be `abstain`). Reg §U-1 "Unknown completeness" should read "… outside-coverage windows are not generated (required by the clean gold mix, Spec §5.2; the mechanism is the open A-12 decision)". [M1] |
| **U-c** (N-2) | T2 "most recent incident" silent completeness for its own `fatal` targets (T2 fatal = 2) | Def §3.1 slot choice; §4.3 templates; possibly an extension of U-1 | restrict T2 `fatal` to the hop-1 slot, **or** exclude superlative T2 templates, **or** extend U-1 to superlatives | none; outside B1 |
| **U-d** (I-7) | T5 count comparisons | question sampling; D-7 / B4 (Reg §D-7 C6); VR conflict (i); S-1 | exclude T5 count comparisons (recommended), **or** extend U-1 and S1–S4 to them | **none**, if B1 states: "U-1 governs T6 count questions; its application to T5 is not decided" |
| **U-e** | D-6: granularity; partition date field per table (incidents `opened` is the candidate; deployments unspecified); coverage dates; the deployments index (N-5); feasibility of the 10-row cap | dry-run (Reg §15) | approve D-6 after the dry-run | none: A-1 and A-2 are now parameterised |

### 12.6 Consolidated corrected wording

| Item | Where | Label | Resolves |
|---|---|---|---|
| A-1 | §12.4 | [S1-AM] | I-1 |
| A-2 | §12.4 | [S1-AM] | BL-4, I-5 |
| A-3 (rule 6) | §12.1 | [S1-AM] | BL-1, BL-2 |
| A-5 | §12.1 | [S1-AM] | BL-1 |
| A-7 | §12.3 | [S1-AM] | BL-1, BL-3 |
| A-6 "[Conditional on D-1:]" clause | no text change; it becomes unconditional on D-1 approval | [S1-AM] (proposed, B2) | — |
| S1 "exactly one" | §12.1 | [M1] | BL-1 |
| S2 basis and pre-threshold behaviour | §5, I-6 wording | [M1] | I-6 |
| U-1 rows: Complete, Incomplete, Unknown completeness, Conflict; items 4, 5 | §12.1, §12.2, §12.3, §12.5 U-b | [M1] | BL-1, BL-2, BL-3 |
| D-1a row 1 admissibility: "generated only if the I-1 recomputation shows no non-target change", generation itself left to D-2 | §12.5 U-a | [M1] | I-3 |
| INV-CNT1, INV-CHK1, Gen pair-order note | §12.2, §12.4 | [M1] | BL-2, BL-4 |

### 12.7 Cross-document consistency matrix (after clarification)

| Topic | Committed | Reg as it stands | This review §12 | Status after §12 |
|---|---|---|---|---|
| R_k membership | Spec §2.3 "all EUs that state that fact's current value" | U-1 item 4 / A-5 vs U-1 rows / A-3 / A-7 | row or admissible text statement, everywhere | ✓ consistent; Reg rows need the §12.6 edits |
| Five evidential roles | — | implicit | explicit table (§12.1) | ✓ |
| T6 `redundant` | Spec §5.1, §5.2 (1 target) | R2 realisation only | both seeded realisations give `answer` | ✓; feasibility precondition left to the dry-run |
| Conflict count | Spec §1.3 rule 5; §6.2 | U-1 maps every conflict to `answer_with_conflict` | cases C-a to C-d3 | ✓; representation stays with B4 |
| D-4 semantics | B2 approved | — | counter-row in no slot; `conflict_evidence` only for the C-c target | ✓, unchanged |
| Count support | Spec §9.3 entailment | "iff its citations include" | entailment ∧ citations | ✓; superseded sources keep the old text |
| Chunking | Spec §3.6 10 rows; §3 one or two chunks | A-2 ≤ 20, never split | partition = one chunk, ≤ 10 rows | ✓; feasibility left to the dry-run |
| S5 cue | Reg D-8 S5 | violated by the old A-2 | removed | ✓ |
| Partition rule | none | A-1 embeds a D-6 value | parameterised | ✓; D-6 open |
| Counts | 292 / 8; 129 / 54 / 13 | unchanged | unchanged | ✓ |
| B2, B3 | approved | — | not reopened | ✓ |
| A-12/F5, D-1a generation, T2, T5, D-6 | — | mixed into B1 | §12.5, unresolved | open, owner decisions listed |

### 12.8 Remaining approval blockers and exact owner decisions

**Remaining approval blockers: none**, provided the B1 approval adopts §12 by reference. The register still carries the uncorrected wording (A-1, A-2, A-3, A-5, A-7; U-1 rows and items 4–5; S1; D-1a row 1).

**Exact owner decisions required to approve B1** (not ticked):

1. ☐ Adopt the **BL-1** resolution (§12.1): the five-role model, the admissible-text-statement definition, S1 "exactly one", and the A-3 / A-5 / U-1 wording.
2. ☐ Adopt the **BL-2** resolution (§12.2): cases C-a to C-d3, the A-3 conflict sentence, the U-1 "Conflict" row, and INV-CNT1.
3. ☐ Adopt the **BL-3** resolution (§12.3): the A-7 and U-1 item 5 conjunction.
4. ☐ Adopt **BL-4** option R (§12.4): partition-aligned chunks, ≤ 10 rows per partition in every snapshot, INV-CHK1, seeded pair order. ☐ or A19 instead.
5. ☐ Accept the corrected A-1 (I-1), the I-5 index chunking (in A-2), and the I-6 S2 wording.
6. ☐ Approve these **scope statements**:
   - B1 approves D-1a's semantics only; generation and the choice set go to D-2 (U-a).
   - A-12 is **not** part of B1 (U-b), unless the owner includes it.
   - U-1 governs T6 only (U-d).
   - U-c and U-e remain open.
7. ☐ Accept the corrected A-1, A-2, A-3, A-5 and A-7 as **proposed** Stage 1 amendment text. They are **not applied**.
8. ☐ Separately authorise the register corrections that follow from 1–7 (register wording only, as was done for B2).
9. ☐ Then approve **D-1** option A (with D-1a semantics), **U-1** and **D-8** S1–S5 (S2 thresholds provisional), as one bundle.

**Not authorised by any of the above:** applying Stage 1 amendments; D-2, D-5, D-6, D-7, OD-3, NULL, DRY; S-1 to S-4 and the other §16 rules; the dry-run (R-1 to R-11); M1 design edits; generation, code or tests; any Git operation.

### 12.9 Verdict after the clarification pass (superseded by §13.4; the §12.8 checklist is superseded by §13.3)

**READY FOR OWNER DECISION**, on the clarified wording of §12, adopted by reference (decision 6 records the scope statements).

**Conditions:**

- the register corrections (decision 8) are still to be made;
- the T6 `redundant` text-statement precondition and the 10-row cap are feasibility facts for the dry-run, not semantic gaps;
- the S2 thresholds stay provisional.

### 12.10 Verification record (revision 2)

- Before editing, a SHA-256 snapshot of all 24 repository files was taken. The after-comparison and this file's new hash are reported in the session.
- The citation-wording search in §12.3 was run in this session over `docs/`, `STAGE0-FOUNDATION.md` and Stage 1.
- **Statement:** only this file was modified. B1 remains unapproved; B2 and B3 are unchanged. No approval was recorded and no checkbox ticked. No register, Stage 0, Stage 1, B2/B3 or M1 design file was edited. No code, data, test, dry-run, generator or Git history or remote operation was performed.

---

## 13. Final clarification (revision 3): INV-CNT1 and the T6 `redundant` hosting precondition

**Status:** PROPOSED — NOT APPROVED. Nothing is applied, and no dry-run is run or authorised.

**Unchanged by this revision:**

- the counts 292 / 8 / 196 (129 / 54 / 13 per E_s);
- the approved B2 and B3 semantics;
- the §12 recommendations;
- D-6 (still open);
- the provisional S2 thresholds;
- the out-of-scope items of §12.5 (T2 silent completeness and the others).

### 13.1 INV-CNT1 — mandatory M1 validation invariant [M1]

> **INV-CNT1** (checked on every candidate realisation and on every combined variant, for each seed): for every count question q and every snapshot, at most one record listed in q's window has a value of q's filtered field in genuine conflict (rule 5), whether the conflicting statement is a row or a text EU. If q is a `genuine` target, that record is q's own target record. A candidate that violates this is excluded from the admissible set. A combined variant that violates it fails loudly. Any redraw policy is I-4, which is not approved.

**Status:** mandatory. A candidate realisation that violates it is not admissible. A combined variant (`C_conflict`, and every other variant, for seeds 11 and 23) that violates it is a generation failure. The check runs in all 9 snapshots; outside `C_conflict` it holds trivially, but it is still evaluated.

**Why it must be stated explicitly.** Four existing rules might seem to cover it; none does.

1. **Spec §5.3's disjointness does not enforce it.** [COMMITTED] Spec §5.3: "Targets within one variant are chosen so that their modified facts are disjoint."
   - That condition is about the facts targets **modify**. INV-CNT1 is about the facts a count question **reads**.
   - Example: a T6 `genuine` target A contests INC-x `severity`. A T2 `genuine` target B contests INC-y `severity`. Both records are listed in A's window, and A filters on `severity`.
   - The modified facts are disjoint, so §5.3 is satisfied. Yet A's window has two contested keys (case C-d2, §12.2), and its count has up to four values.
   - The same happens with two T6 `genuine` targets in one partition, which S-1 (not approved) would otherwise prevent.
2. **Approved I-1 does not enforce it for targets in combined variants.** Reg §16 I-1: "Isolation fields must equal clean".
   - That test serves [COMMITTED] Spec §5.3, "Non-target questions must keep their clean gold". A target's gold in its variant is by design *not* its clean gold, so "equal clean" cannot be its test.
   - The approved I-1 text gives no other test for a target, such as equality with its single-realisation gold. In the example, A is a target, so I-1 checks nothing for A.
   - Even for a **non-target** count question, I-1 misses the case where two contested keys leave every combination with the same count. The gold is then unchanged, so I-1 passes, but corrected rule 6 (A-3, §12.1) defines the count only for **one** conflicted record.
3. **S-2 and S-4 cannot be relied on.**
   - S-2 reserves all records of counted partitions; S-4 is EU-level exclusivity. Either would make INV-CNT1 hold by construction (VR: "implied by S-2 for counted partitions").
   - But the B2 approval explicitly excluded them. Reg "Owner decisions recorded", B2 scope row: "**Excluded:** … I-2, I-4, I-5, I-6, S-1 to S-4, and D-5". In addition, D-5 step F-1 contemplates relaxing S-2.
   - Relying on them would approve them silently. INV-CNT1 is therefore checked on its own, whatever reservation rules are later approved.
4. **No redraw authority exists.**
   - Reg §16: "Everything else in this section remains PROPOSED — NOT APPROVED: I-3's second clause, I-2, I-4, I-5, I-6." I-4 is the only proposed redraw rule for combined-variant failure.
   - The committed redraw in Spec §5.3 ("If the draw violates it, redraw (bounded retries, then fail loudly)") applies to the disjointness check when the assignment is drawn. Extending it to INV-CNT1 would be a new rule.
   - Hence: at the candidate stage, a violating candidate is **excluded**. This narrows the admissible set A(q, mode) that I-1 (a) already builds; it is not a redraw, and it does not change the assignment.
   - At the combined stage, generation **fails loudly**. No automatic redraw, relaxation or fallback is authorised.
   - If exclusion leaves A(q, mode) empty for an assigned cell, that is reported as infeasible and returned to the owner (D-5 steps need explicit approval).

**Worked example.** X1 (§12.2) alone satisfies INV-CNT1: only INC-0112 is contested, and it is the target's own record. If a second `genuine` target contested `severity` for INC-0101, 0107 or 0113 in the same `C_conflict` snapshot, the candidate would be excluded. Had it reached a combined variant, generation would fail loudly.

### 13.2 DR-P1 — mandatory dry-run precondition: T6 `redundant` text hosting [M1]

**Why.** §12.1 showed that the T6 `redundant` target is realisable only if some listed record in its window has an admissible clean text statement of the filtered field. Clean has one row per key (B3), and I_π has one EU (INV-IX2). Whether such a statement exists is a seeded hosting choice (Gen `render/hosting/<fact_id>`: "which sources render a fact, and how many restatements"). Nothing guarantees it (Rev K-2: unverified).

**Precondition.**

- Let q_r be the T6 question that `assignment_seed` assigns to `missing/redundant` (Spec §5.2 table, unchanged), with window W(q_r) and filtered field f.
- The clean world and render plan must contain a record k listed in W(q_r), and an admissible text statement s of (k, f, v_k), as defined in §12.1.
- The dry-run evaluates every T6 question that is a candidate for the `redundant` cell, and marks q_r.

**Report, per candidate question and per candidate statement:**

| # | Item reported |
|---|---|
| 1 | whether a qualifying text statement exists (yes / no) |
| 2 | its source (`docs`, `issues` or `meetings`) and record key k (hidden document ID included in the hidden report) |
| 3 | whether it states exactly the filtered field f and the value v_k of W (field-binding check) |
| 4 | whether it is a clean admissible text EU: one atomic fact, names k verbatim, role `current` or `restatement`, origin clean, slot-eligible, INV-R5 satisfied |
| 5 | whether the row of k and the statement s can each be deleted independently under committed Spec §5.1 `redundant` ("some (not all) EUs of a multi-EU slot; at least one complete alternative survives"): realisation (a) deletes s and keeps the row; realisation (b) deletes the row and keeps s |
| 6 | for each realisation, whether every affected question keeps its expected gold under I-1: the target `answer` with its clean count; every non-target equal to clean; computed per realisation and on the combined `C_missing` variant for seeds 11 and 23 |

**If the precondition fails:**

- Report the precise failure, per candidate:
  - **DR-P1a** no listed record has a text statement of f;
  - **DR-P1b** the statement does not state exactly f;
  - **DR-P1c** the value differs from v_k;
  - **DR-P1d** the statement is not a clean admissible text EU;
  - **DR-P1e** neither realisation is independently deletable under Spec §5.1;
  - **DR-P1f** every realisation fails I-1.
- Do **not** change the assignment table, relax any constraint, or execute any D-5 fallback.
- Do **not** generate a replacement world automatically.
- **Return the issue for explicit owner decision.**

**Scope.** DR-P1 is a feasibility precondition to be included **when** the dry-run is authorised (Reg §15, DRY, still unapproved). It gives **no** permission to run the dry-run now. Reg §15 is not edited here. Adding DR-P1 next to R-1 to R-11 there is a register correction that needs authorisation (decision 11 below).

### 13.3 Final owner-decision checklist (B1; not ticked; supersedes §12.8)

1. ☑ Adopt the **BL-1** resolution (§12.1): the five-role model, the admissible-text-statement definition, S1 "exactly one" non-partition field, and the A-3 / A-5 / U-1 wording.
2. ☑ Adopt the **BL-2** resolution (§12.2): cases C-a to C-d3, the A-3 conflict sentence, and the U-1 "Conflict" row.
3. ☑ Adopt **INV-CNT1** (§13.1) as a **mandatory** M1 invariant on every candidate realisation and every combined variant, per seed, with exclusion at the candidate stage, fail-loudly at the combined stage, and **no** redraw authority.
4. ☑ Adopt the **BL-3** resolution (§12.3): the A-7 and U-1 item 5 conjunction (entailment **and** required citations).
5. ☑ Adopt **BL-4** option R (§12.4): one chunk per partition, ≤ 10 rows per partition in every snapshot, INV-CHK1, seeded pair order. ☐ or A19 instead.
6. ☑ Accept the corrected A-1 (I-1), the I-5 index chunking (in A-2), and the I-6 S2 wording (thresholds stay provisional).
7. ☑ Adopt **DR-P1** (§13.2) as a **mandatory** dry-run precondition, with its report items and its failure handling (report and return to the owner; no automatic action).
8. ☑ Approve the **scope statements**:
   - B1 approves D-1a's semantics only (U-a);
   - A-12 is not part of B1 unless included (U-b);
   - U-1 governs T6 only (U-d);
   - U-c (T2 silent completeness) and U-e (D-6) remain open.
9. ☑ Accept the corrected A-1, A-2, A-3, A-5 and A-7 as **proposed** Stage 1 amendment text. They are **not applied**.
10. ☑ Approve **D-1** option A (with D-1a semantics), **U-1** and **D-8** S1–S5 (S2 thresholds provisional), as one bundle.
11. ☑ Separately authorise the register corrections that follow from 1–10 (register wording only). **Corrected list (revision 4)**; the earlier list omitted INV-CHK1, the I-6 S2 wording, the U-1 "Unknown completeness" row and the D-8 S1 row. It now covers every [M1] and [S1-AM] correction in §12.6 and §13:
    - §17 A-1, A-2, A-3, A-5, A-7 (corrected proposed text, not applied), plus the A-6 note and the A-12 "not part of B1" label;
    - §D-1 items 4, 7, 8, 10; §D-1a status and row 1;
    - §D-8 S1 ("exactly one" non-partition field), the I-6 S2 basis wording, items 4 and 6;
    - §U-1 definitions rows (Complete enumeration, Incomplete enumeration, Unknown completeness, Conflict), items 4–7 and 9;
    - INV-CNT1, INV-CHK1 and the Gen pair-order note;
    - DR-P1 in §15;
    - K-9, the §D-6 row-cap note, §19.2, §20 and "Owner decisions recorded".

**Selections stated by the owner (revision 4; these are NOT approvals, and nothing is ticked):**

- BL-4: **option R**. One chunk per partition, at most 10 rows per partition in every snapshot, counter-rows included. A19 is not selected.
- A-12: **excluded** from B1 and left as open decision U-b. S1 and the existing clean-gold mix suffice for B1's scope.
- Item 11: completed as above.

They are recorded as approved only on the owner's explicit authorisation of that next step.

**Not authorised by any of the above:**

- applying Stage 1 amendments;
- D-2, D-5 (or any fallback step), D-6, D-7, OD-3, NULL, DRY;
- S-1 to S-4, I-2, I-3's second clause, I-4 to I-6;
- running the dry-run (R-1 to R-11, DR-P1);
- changing the assignment table;
- M1 design edits;
- generation, code or tests;
- any Git operation.

### 13.4 Verdict

**READY FOR OWNER DECISION**, on the clarified wording of §12 and §13, adopted by reference.

**Conditions** (not blockers):

- the register corrections (decision 11) are still to be made;
- DR-P1 and the 10-row cap are feasibility facts that the dry-run must check once it is authorised;
- the S2 thresholds stay provisional.

### 13.5 Final validation (revision 3)

| Check | Result |
|---|---|
| INV-CNT1 mandatory for candidate realisations and combined variants, per seed | ✓ §13.1 |
| No automatic redraw authorised (I-4 unapproved) | ✓ §13.1 item 4 |
| Text-hosting feasibility is a mandatory dry-run check | ✓ §13.2 (DR-P1) |
| No dry-run executed or authorised | ✓ |
| B1 remains unapproved; no checkbox ticked in this file | ✓ |
| B2 and B3 unchanged | ✓ (no B2/B3 file and no register edited) |
| Only this file changed | the before/after hash comparison is reported in the session |
| No code, data, corpus, tests or Git operations | ✓ |

---

## 14. Owner decision record (revision 5, 2026-11-03)

**Owner's words:** "Approve B1 + update register", given after the selections stated in §13.3 (item 11 completed, BL-4 option R, A-12 excluded).

**Approved (bundle B1, as one bundle):**

| Item | Approved as |
|---|---|
| D-1 | option **A**, with **D-1a's semantics only** (absent entry → `unknown_completeness` → `abstain`; whole-index deletion never generated). Whether entry deletion is a generated T6 `fatal` realisation is left to D-2 (U-a). |
| U-1 | as corrected in §12.1–§12.3 and §13: BL-1 five evidential roles, admissible text statement, S1 "exactly one" field; BL-2 cases C-a to C-d3; BL-3 support = entailment **and** required citations. **Governs T6 count questions only** (U-d). |
| D-8 | S1–S5: S1, S2, S3, S5 mandatory; S4 required, non-blocking; **S2 thresholds provisional** until the dry-run (I-6 wording). |
| BL-4 | option **R**: one chunk per partition, ≤ 10 rows per partition in every snapshot (counter-rows included), INV-CHK1, same-key pair order from the defect seed. A19 not selected. |
| INV-CNT1 | mandatory on every candidate realisation and combined variant, per seed; exclusion at candidate stage, fail loudly at combined stage, no redraw authority. |
| DR-P1 | mandatory precondition of the dry-run, which remains unauthorised. |
| Corrected §17 text | A-1, A-2, A-3, A-5, A-7 accepted as **proposed** Stage 1 text; **not applied**. |
| Scope | A-12 excluded (open decision U-b); U-c (T2 silent completeness) and U-e (D-6) remain open. |

**Register update (decision 11):** performed in `docs/M1-OWNER-DECISION-REGISTER.md`: header status; executive summary rows; "Owner decisions recorded" (rows, owner's words, Effect); K-9; §D-1 items 4, 6, 7, 8, 10; D-1a status and row 1; a new "B1 approved M1 invariants" subsection (INV-CNT1, INV-CHK1, pair-order note); §D-6 row-cap note; §D-8 S1, S2, items 4 and 6; §U-1 definitions, items 4, 5, 6, 9; §15 (DR-P1); §17 (A-1, A-2, A-3, A-5, A-7 corrected, A-6 note, A-12 label); §19.2; §20; §21.

**Not approved or done:** applying any Stage 1 amendment; D-2, D-5 (and any fallback step), D-6, D-7, OD-3, NULL, DRY; final S2 thresholds; S-1 to S-4, I-2, I-3's second clause, I-4 to I-6; A-11; A-12; the dry-run (R-1 to R-11, DR-P1); M1 design edits; generation, code, tests; any Git operation.

**Open conditions (feasibility, not blockers):** DR-P1 and the 10-row cap must be checked by the dry-run once it is authorised; the D-6 partitions are unverified against the cap.
