# M1 — Owner Decision Register

**Status:** Consolidated register for owner decision. **Bundle B3 (OD-4 + D-3, scope A) and bundle B2 (U-2 + D-4) were approved by the owner on 2026-11-02, and bundle B1 (D-1 with D-1a semantics, U-1, D-8) on 2026-11-03, D-2 on 2026-11-03, bundle B4 (OD-3, D-7) on 2026-11-03, and the contract clarifications C-1, C-2 and C-3 (§C) on 2026-11-03, and the row-level reservation decisions RR-1, RR-2, RR-3A and RR-3B (§RR) on 2026-11-04** (see "Owner decisions recorded"). **Every other decision remains PROPOSED — NOT APPROVED.** No Stage 1 amendment has been applied, and no implementation or Git history operation is authorised by this document.
**Date:** 2026-11-02 (creation date)
**Last updated:** 2026-11-04
**Self-contained:** each decision states its committed constraint, options, consequences, recommendation, proposed wording, required changes, dependencies, and an approval field.

**Status labels**

| Label | Meaning |
|---|---|
| **PROPOSED — NOT APPROVED** | applies to every recommendation in this document |
| **REQUIRES STAGE 1 AMENDMENT** | adopting it changes committed Stage 1 text |
| **COMPATIBLE CLARIFICATION** | fits the committed text as written |
| **REQUIRES DRY-RUN EVIDENCE** | should not be finalised before the feasibility dry-run (§15) |

**Change-type codes:** SEM (benchmark semantics) · SCH (schema) · VAL (validation) · MET (metric/scoring) · CNT (assignment table or counts).

**Sources reconciled.** All were read in this session; their SHA-256 hashes were verified unchanged before and after writing this register (§21).

| Short name | File |
|---|---|
| Ex | `docs/M1-OWNER-DECISION-EXAMPLES.md` |
| Prop | `docs/M1-PROTOCOL-AMENDMENT-PROPOSAL.md` |
| Rev | `docs/M1-AMENDMENT-ADVERSARIAL-REVIEW.md` |
| R2 | `docs/M1-REVISION-2-ARCHITECTURE-PROPOSAL.md` |
| VR | `docs/M1-REVISION-2-VALIDATION-REPORT.md` |
| WM, Gen, Def, Val, Tasks | the five M1 design documents |
| S0 | `STAGE0-FOUNDATION.md` |
| Spec | `docs/STAGE1-PILOT-SPECIFICATION.md` |
| Dec | `docs/STAGE1-DECISIONS.md` |

---

## Executive summary

| ID | Decision | Recommended option | Labels | Change type | Wait for dry-run? |
|---|---|---|---|---|---|
| **D-1** | Completeness index | **APPROVED 2026-11-03 (B1):** **A:** keys + status, per partition (D-1a semantics only). Safeguards S1, S2, S3 and S5 are mandatory; S4 is required but non-blocking; the S2 numerical thresholds stay provisional until the dry-run | REQUIRES STAGE 1 AMENDMENT | SEM, SCH, VAL | no (adopt in principle) |
| **D-2** | OD-1: `missing/fatal` on counts | **APPROVED 2026-11-03:** **index-based abstain** (keeps 292 / 8 / 196); generated fatal slot type is `R_k` only | REQUIRES STAGE 1 AMENDMENT (via D-1 / U-1) | SEM | no (but depends on D-1) |
| **D-3** | OD-2: row `updated` timestamps | **APPROVED 2026-11-02 (B3, scope A):** `updated` on every `incidents` and `deployments` row; `ownership` rows undated, current-only + one sentence clarifying rule 1 | REQUIRES STAGE 1 AMENDMENT | SEM, SCH | no |
| **D-4** | Conflict-row isolation | **APPROVED 2026-11-02 (B2), option (a):** conflict EUs are never members of required-evidence slots, but remain in `conflict_evidence` for genuine conflicts (Spec §9.1 unchanged); full gold recomputation (§16 I-1) | REQUIRES STAGE 1 AMENDMENT | SEM, VAL | no |
| **D-5** | Sampling fallback order | F-0 → F-1 → F-2 → F-2c → F-3 → F-4. No step is automatic; every step needs explicit owner approval before execution | COMPATIBLE CLARIFICATION for F-0 to F-2; F-3 and F-4 need Stage 1 amendment | VAL; CNT for F-4 | **yes** |
| **D-6** | Partition granularity and incident date range | service × quarter of `opened`; coverage 2026-01-01 to 2026-09-30 (candidate) | REQUIRES STAGE 1 AMENDMENT (as part of D-1); REQUIRES DRY-RUN EVIDENCE | SEM, SCH | **yes** |
| **D-7** | T5 tie policy | **APPROVED 2026-11-03 (B4):** exclude ties via committed F1; each conflict side must also satisfy F1 | COMPATIBLE CLARIFICATION (F1), plus a small amendment for conflicts | VAL; SEM (conflicts) | no |
| **D-8** | Difficulty safeguards | **APPROVED 2026-11-03 (B1):** adopt S1–S5: S1, S2, S3 and S5 are mandatory acceptance conditions; S4 is required but non-blocking; the S2 numerical thresholds stay provisional until the dry-run | S1 COMPATIBLE CLARIFICATION; others VAL | VAL | thresholds: yes |
| **OD-3** | Genuine conflicts: derived gold, side coverage | **APPROVED 2026-11-03 (B4):** answer-level gold values; answer-changing eligibility; side coverage = value + provenance | REQUIRES STAGE 1 AMENDMENT | SEM, MET | no |
| **OD-4** | Temporal scope | **APPROVED 2026-11-02 (B3):** **current-state-only**; historical questions deferred (A-11 not yet decided) | COMPATIBLE CLARIFICATION (optional note) | — | no |
| **U-1** | Count completeness | **APPROVED 2026-11-03 (B1):** index enumeration + record resolution + index-and-evidence support rule (entailment **and** required citations); governs T6 only | REQUIRES STAGE 1 AMENDMENT | SEM, SCH, MET | no |
| **U-2** | Record / fact / EU / chunk | **APPROVED 2026-11-02 (B2):** row EU asserts all business-field facts (`updated` is metadata); text EU one fact; `ownership` row EU one fact; chunk = retrieval and citation unit | REQUIRES STAGE 1 AMENDMENT | SEM, SCH | no |
| **C-1** | `field_bindings` contract | **APPROVED 2026-11-03:** minimum schema and counter-row binding rules (§C). NULL handling stays conditional on the separate NULL decision; the index-entry EU ID form stays dependent on A-6 | no Stage 1 change; WM design edit pending | SCH | no |
| **C-2** | Snapshot identity | **APPROVED 2026-11-03:** content-based `snapshot_id` / `snapshot_hash` from `snapshot_key` and the hashes of `documents.jsonl` and `chunks.jsonl` (§C) | no Stage 1 change; WM, Gen and Val edits pending | SCH, VAL | no |
| **C-3** | Assignment trace | **APPROVED 2026-11-03:** separate `assignment_trace.json`; `assignment.json` stays exactly 100 rows; the `schema_version` question is unresolved (§C) | no Stage 1 change; Gen edit pending | SCH | no |
| **RR-1** | Row-level reservation (Option B) | **APPROVED 2026-11-04:** fact-level `cand` / `reserved_fact_ids`; collateral facts of a whole-row operation isolated by I-1; U-2 "Reservation unit" bullet clarified; I-2, I-5, PC-4 (the former S-4; clarified in §RR) unapproved | no Stage 1 change; WM, Def, Val edits made | VAL | no |
| **RR-2** | T6 candidate facts | **APPROVED 2026-11-04:** only (k, f) per listed key; index entry fills `I_π` (§RR) | no Stage 1 change | SEM | no |
| **RR-3A** | Slot mapping | **APPROVED 2026-11-04:** slot-eligible `record_row` EU fills the slot of each non-counterfact bound fact; index entry fills `I_π` (§RR) | no Stage 1 change | SCH | no |
| **RR-3B** | True-row flags | **APPROVED 2026-11-04:** `origin` = `clean` only; resolved-version row per U-2; eligibility and `role` mechanics left to K-10 (§RR) | no Stage 1 change | SCH | no |
| **NULL** | Null and missing states | Pilot uses **open**, **not applicable**, **missing evidence** only | COMPATIBLE CLARIFICATION | SCH | no |
| **DRY** | Authorise the feasibility dry-run as the first M1 code task | Authorise, with the limited scope in §15 | — (no protocol change) | — | — |

**Counts.** No recommended option changes the 100 base questions, 300 instances, 292 scored / 8 diagnostic, 196 per evaluation set (gold mix 129 answer / 54 abstain / 13 conflict), or the run and call budgets. This holds **provided** the dry-run shows the sampling constraints are feasible. Only AM-1a (D-2's alternative) and F-4 (D-5's last resort) change counts.

Token estimates (Spec §12.5) are **not** recomputed. The index chunks and the `updated` column add `db` text, and the P1 smoke run measures this.

---

## Owner decisions recorded

| Date | Bundle | Decision | Option approved | Not yet done |
|---|---|---|---|---|
| 2026-11-02 | **B3** | OD-4 temporal scope | current-state-only; historical questions deferred | **A-11** (optional Spec §4.1 note): include or omit is **not decided** |
| 2026-11-02 | **B3** | D-3 row `updated` timestamps | option (a), **scope A**: `incidents` and `deployments` rows carry `updated`; `ownership` rows stay undated and current-only (§D-3 item 5) | the Stage 1 amendments (A-4; the `updated` clause of A-1, scope-A wording) are **not applied**; dry-run checks R-10 and R-11 not run; the follow-up example and design-document corrections (B3 brief §5) not done |
| 2026-11-02 | **B2** | U-2 evidence-unit model | approved with the clarifications in `docs/M1-B2-OWNER-DECISION-REVIEW.md` §9.2 and §9.5 | the A-6 Stage 1 amendment is **not applied**; M1 design documents not updated |
| 2026-11-02 | **B2** | D-4 conflict-row isolation | option (a), with the conflict-row semantics in `docs/M1-B2-OWNER-DECISION-REVIEW.md` §9.1 and §9.5 | as above |
| 2026-11-02 | **B2** | Scope over §16 | exactly as in `docs/M1-B2-OWNER-DECISION-REVIEW.md` §9.3: **I-1 in full** and **only I-3's first clause** (partition-key fields are never contested, with fields as defined by D-6). **Excluded:** I-3's one-count-question-per-partition clause, I-2, I-4, I-5, I-6, S-1 to S-4, and D-5. | D-6 partition fields unresolved |
| 2026-11-02 | **B2** | A-6 wording | the corrected wording in `docs/M1-B2-OWNER-DECISION-REVIEW.md` §9.4 is accepted as **proposed** Stage 1 amendment text (§17 A-6) | **not applied** to Stage 1 |
| 2026-11-02 | **B2** | Register corrections | the follow-on wording corrections of `docs/M1-B2-OWNER-DECISION-REVIEW.md` §9.8 item 5 are authorised and made: §17 A-6; §D-4 items 5 and 9; §U-2 rows; §OD-3 §3a agreeing-field list; §16 approval markers | — |
| 2026-11-03 | **B1** | D-1 completeness index, with D-1a | option **A**; D-1a approved for its **semantics only** (an absent entry → `unknown_completeness` → `abstain`; whole-index deletion never generated) | whether entry deletion is a generated T6 `fatal` realisation is **left to D-2** (review U-a); S-1 is not approved |
| 2026-11-03 | **B1** | U-1 count completeness | approved as corrected in `docs/M1-B1-OWNER-DECISION-REVIEW.md` §12.1–§12.3 and §13: five evidential roles; admissible text statement; conflict cases C-a to C-d3; support = entailment **and** required citations; **governs T6 count questions only** | T5 count comparisons not decided (U-d); T2 silent completeness open (U-c) |
| 2026-11-03 | **B1** | D-8 safeguards | S1–S5 approved: S1 (**exactly one** non-partition predicate field), S2, S3, S5 mandatory; S4 required, non-blocking; **S2 thresholds provisional** until the dry-run | final S2 thresholds (after the dry-run) |
| 2026-11-03 | **B1** | BL-4 chunking | option **R**: one chunk per partition, at most 10 rows per partition in every snapshot (counter-rows included); INV-CHK1; same-key pair order seeded from the defect seed. A19 not selected. | whether the D-6 partitions meet the 10-row cap is unverified (dry-run histogram) |
| 2026-11-03 | **B1** | INV-CNT1 | mandatory M1 invariant on every candidate realisation and every combined variant, per seed; exclusion at the candidate stage, fail loudly at the combined stage; **no redraw authority** (I-4 unapproved) | — |
| 2026-11-03 | **B1** | DR-P1 | mandatory precondition of the dry-run (T6 `redundant` text hosting; §15) | the dry-run itself is **not authorised** (DRY open) and was not run |
| 2026-11-03 | **B1** | A-12 | **excluded** from B1; left as open decision **U-b** | owner decision U-b |
| 2026-11-03 | **B1** | Corrected §17 text | A-1, A-2, A-3, A-5 and A-7 as corrected in `docs/M1-B1-OWNER-DECISION-REVIEW.md` §12 are accepted as **proposed** Stage 1 amendment text | **not applied** to Stage 1 |
| 2026-11-03 | **B1** | Register corrections | the full list of `docs/M1-B1-OWNER-DECISION-REVIEW.md` §13.3 item 11 is authorised and made (register wording only) | M1 design documents not updated |
| 2026-11-03 | **D-2** | OD-1 `missing/fatal` for T6 count questions | **index-based** transformation. The generated T6 fatal slot set is **`R_k` only**: index-entry deletion is **not generated** in this pilot. Fatal on `R_k` deletes the record row **and every admissible text statement** of the target's filtered field. The selected key may be **qualifying or non-qualifying**. D-1a index-entry-deletion semantics are preserved for completeness but are **not part of the generated slot set**. | A-3 and A-5 (and A-1, A-2, A-7) stay proposed and **NOT APPLIED**; whether the narrowed slot set is a COMPATIBLE reading of Spec §5.2 "which slot is removed" is **not decided**; feasibility of admissible keys is untested (S-1, D-5, D-6 and DRY unresolved); M1 design documents not updated |
| 2026-11-03 | **D-2** | Register corrections | the limited update authorised by the owner is made: D-2 recorded as approved; D-2 items 4–6 corrected to the approved B1 semantics; `R_k` recorded as the only generated fatal slot type | — |
| 2026-11-03 | **B4** | OD-3 derived gold and side coverage | answer-level derived gold ([v₀, v₁] for direct values; [answer under side 0, answer under side 1] for T5 comparisons; [n₀, n₁] for T6 counts), with **strict paired side coverage** under C1–C4 (§OD-3 item 3b) and **per-side aliases stored in hidden gold, validated under A1–A5** | A-9 and A-10 **NOT APPLIED**; U-d (T5 count comparisons) open; the stale-supported diagnostic for non-final-hop resolvables **open** |
| 2026-11-03 | **B4** | D-7 tie eligibility | option (a): F1 must hold on **both** conflict sides, and the two answers must differ | A-8 **NOT APPLIED** |
| 2026-11-03 | **B4** | Candidate-selection clarifications | (i) T1–T3 `genuine` conflicts only on the **final-hop** fact; (ii) T5 conflict targets **pairwise** questions only (threshold-form questions are never conflict targets); (iii) genuine T6 targets only on records with **no admissible text statement** of the contested field. Recorded as compatible clarifications of candidate selection. | no Stage 1 sentence contradicting them was found (Spec §5.2 "Eligibility drives the zeros"; defect seed controls only "how"); this is a reading, re-checked when amendments are applied; feasibility of the 13 genuine targets per seed is **not established** (needs the dry-run) |
| 2026-11-03 | **B4** | OD-7 | recorded as an explicit B4 dependency: `api_behaviour` anchors are **not** genuine-conflict eligible | — |
| 2026-11-03 | **B4** | Resolvable conflicts on non-final hops | permitted, provided the answer-changing condition is checked against the world model and the policy-preferred answer remains well-defined | the stale-supported diagnostic definition for these cases is **open** (semantics unchanged) |
| 2026-11-03 | **B4** | A-8, A-9, A-10 | updated as **proposed** Stage 1 amendment text (§17) | **NOT APPLIED**; A-7 is also not applied |
| 2026-11-03 | **B4** | DR-P2 | included in the **future** DRY specification (§15) only | the dry-run is **not authorised** and was not run |
| 2026-11-03 | **B4** | Register corrections | the listed register-only corrections are authorised and made | M1 design documents not updated |
| 2026-11-03 | **C-1** | `field_bindings` contract | the minimum schema and counter-row binding rules of §C item C-1 | NULL handling stays conditional on the separate NULL decision (unapproved); the index-entry EU ID form stays dependent on A-6 (**not applied**); WM §3.3, §3.4 and §3.4.2 were updated afterwards (status checked 2026-11-04, §C) |
| 2026-11-03 | **C-2** | Snapshot identity | content-based contract: `snapshot_content` = canonical JSON of `{snapshot_key, files}` (path and SHA-256 of `documents.jsonl` and `chunks.jsonl`); `snapshot_hash` = its SHA-256; `snapshot_id` = its first 16 hex characters; the snapshot's file manifest is hidden; the public directory holds only the Spec §8.2 files; `python_impl_version` leaves the hidden `artifact_manifest.json` contract | WM (§2 snapshot row, §3.11), Gen (§2 S10, §5.2, §5.4) and Val (T-I2, T-I5, T-I14) were updated afterwards (status checked 2026-11-04, §C) |
| 2026-11-03 | **C-3** | Assignment trace | separate `assignment_trace.json` (accepted attempt index and rejected-attempt trace); `assignment.json` stays exactly 100 rows; S5's output manifest lists the trace | whether the trace needs a `schema_version` bump is **unresolved** (no bump assumed); Gen §3.4 and §2 (S5 row) were updated afterwards (status checked 2026-11-04, §C); the trace's contents depend on S5 acceptance-boundary decisions that are **not recorded** in this register |
| 2026-11-03 | **C-1 to C-3** | Register update | the register-only update recording C-1, C-2 and C-3 is made | WM, Gen, Val, Stage 0 and Stage 1 **not edited by this register update**; WM, Gen and Val were updated afterwards (rows above); Stage 0 and Stage 1 were not edited |
| 2026-11-04 | **RR-1** | Row-level reservation, Option B | `reserved_fact_ids`, anchor facts and `cand` stay fact-level; target slot facts must be in `cand`; collateral facts removed with a whole row need not be reserved; I-1 recomputation must show every isolation field of every non-target equals clean; no row-level reservation unit; explicit clarification of the U-2 "Reservation unit" bullet (§RR) | I-2, I-5, PC-4 (the former S-4; §RR) **remain unapproved**; S5 D1–D3 **not decided** |
| 2026-11-04 | **RR-1** | PC-4 clarification | PC-4 denotes the former S-4 constraint (EU-level exclusivity); the B2 exclusion of "S-1 to S-4" continues to cover it; RR-1 does not adopt it; it remains available as a possible future by-construction constraint (§RR, "PC-4 clarification") | S-4 / PC-4 **not adopted and not renamed**; PC-1 to PC-3 naming **unresolved** |
| 2026-11-04 | **RR-2** | T6 candidate facts | each listed key contributes only (k, f) for the single filtered non-partition field; the index entry fills `I_π` (§RR) | A-6 (index-entry EU ID and flags) |
| 2026-11-04 | **RR-3A** | Slot mapping | a slot-eligible `record_row` EU belongs to the slot of each fact in its `field_bindings` not in `counterfact_fields` (guard only); an index entry fills `I_π`; question evidence includes only slots on its own path (§RR) | which rows are slot-eligible (RR-3B, K-10); A-6 |
| 2026-11-04 | **RR-3B** | True-row flags | `origin` = `clean` only; the U-2 resolved-version row is the row eligible to fill `R_k`; no universal `slot_eligible = true`, no universal `role` (§RR) | complete eligibility rule and `role` mechanics (K-10) |
| 2026-11-04 | **RR-1 to RR-3B** | Design-document update | WM, Def and Val updated within the approved scope only (§RR "Applied edits"); this register updated | Gen, Tasks, Stage 0, Stage 1 **not edited**; K-10, S5 D3, A-6 **not implemented** |

**Owner's words (RR-1 to RR-3B):** the owner approved all four proposed row-level reservation decisions (Decision 1 = RR-1, Decision 2 = RR-2, Decision 3A = RR-3A, Decision 3B = RR-3B) "exactly as proposed", with no wording changes (2026-11-04), and asked for WM, Def, Val and this register to be updated strictly within that scope.

**Owner's words (B3):** "Approve B3, scope A".

**Owner's words (B1):** "Approve B1 + update register" (2026-11-03), given after the selections of review §13.3 (item 11 completed, BL-4 option R, A-12 excluded). The review file is the supporting record for B1.

**Owner's words (C-1 to C-3):** "Apply the following owner decisions to `docs/M1-OWNER-DECISION-REGISTER.md` only" (2026-11-03): C-1 approve the minimum `field_bindings` schema and counter-row binding rules, keep NULL handling conditional on its separate decision, keep the index-entry EU ID form dependent on A-6; C-2 approve the content-based `snapshot_id` / `snapshot_hash` contract using `snapshot_key` and the hashes of `documents.jsonl` and `chunks.jsonl`, and record the associated WM, Generator Design and Validation changes as required follow-up work; C-3 approve a separate `assignment_trace.json`, preserving `assignment.json` as exactly 100 rows, and keep the `schema_version` decision unresolved.

**Owner's words (B4):** "I explicitly approve B4 with the nine decisions in the revision 3 approval checklist" (2026-11-03): (1) OD-3 answer-level derived gold and strict paired side coverage under C1–C4, per-side aliases in hidden gold validated under A1–A5; (2) D-7 option (a); (3) the candidate-selection clarifications; (4) OD-7 as an explicit B4 dependency; (5) resolvable conflicts on non-final hops; (6) A-8, A-9, A-10 proposed, NOT APPLIED; (7) DR-P2 in the future DRY specification only; (8) the listed register corrections as a separate register-only update; (9) U-d open. Each side needs its own claim, with its answer paired to that side's contested value and supported by a citation containing that side's evidence unit. The stale-supported definition for non-final-hop resolvables stays open.

**Owner's words (D-2):** "I approve the recommended D-2 design, subject to these explicit decisions": (1) index-based missing/fatal; (2) generated T6 fatal slot set restricted to `R_k` only, no index-entry deletion generated in this pilot; (3) fatal on `R_k` deletes the record row and every admissible text statement of the target's filtered field; (4) the selected key may be qualifying or non-qualifying; (5) D-1a entry-deletion semantics preserved but not in the generated slot set (2026-11-03).

**Owner's words (B2):** "I approve Bundle B2 in full, based on the clarified wording in `docs/M1-B2-OWNER-DECISION-REVIEW.md` §9." The review file is the supporting record for B2.

**Effect:** bundles B3, B2, B1 and B4, decision D-2, the contract clarifications C-1, C-2 and C-3, and the row-level reservation decisions RR-1, RR-2, RR-3A and RR-3B are approved. **Not approved:** D-5, D-6, NULL, DRY, the final S2 thresholds, S-1 to S-4, I-2, I-3's second clause, I-4 to I-6, A-11, A-12, and the application of any Stage 1 amendment (A-1 to A-10 stay NOT APPLIED). **Open and undecided:** U-d (T5 count comparisons), the stale-supported diagnostic definition for non-final-hop resolvables, and the `schema_version` question for `assignment_trace.json` (C-3). No dry-run was run or authorised.

## 0. Reconciliation: contradictions between documents (recorded, not resolved silently)

| # | Contradiction | Where | Status in this register |
|---|---|---|---|
| K-1 | "No amendment is needed for OD-2 (a)" | Ex line 344 (and Ex §2.3) | **Superseded** by Prop §2.1. The committed text gives `db` statements no date ("table name, column header in each chunk"), so applying rule 1 to `updated` needs a stated rule. D-3 requires an amendment. |
| K-2 | OD-3 option (i) "no Stage 1 text change" | Ex §3.4, line 288 | **Superseded** by Prop §3.6. "Both values" is undefined for derived answers, and §9.4 does not check side coverage, so OD-3 requires an amendment. |
| K-3 | OD-1 recommendation AM-1a (counts reduced to 288 / 12 / 194) | Prop §1.4 | **Superseded** by R2 RV-11 (index-based abstain, counts kept), validated in VR §4. Both remain options in D-2. |
| K-4 | Prop rule 6: "determined by the **rows** present" | Prop §5.2 | **Defective** (Rev F1: duplicate keys miscounted). Replaced by U-1 record resolution. |
| K-5 | Rev N-U1b: support = "every window chunk" | Rev §1.4 | **Rejected** by R2 §3.1: it is neither necessary nor sufficient for completeness. U-1 uses index + rows. |
| K-6 | Side coverage: Prop §3.5 (citation only) → Rev N-SC (value condition) → R2 RV-20 (value + provenance via a subject-key string check) → VR (string check brittle; use field-binding match) | | OD-3 adopts the VR form. |
| K-7 | R2 fallback (a) "enlarge the world" is "a config change, no protocol change" | R2 §5.6 | **Wrong**: Spec §1.1 fixes the sizes ("Incident \| 30", "Deployment \| 20"). Corrected in D-5. |
| K-8 | R2 example X-6 is a tie (both counts 0) | R2 §8 | Contradicts committed F1. **Withdrawn** in D-7. |
| K-9 | R2 RV-9 "partition ≤ 20 rows" reinterprets Spec §3 "counts ≤ 5 over rows that fit in one or two chunks" | R2 §3.5 | Flagged in D-6; requires amended wording. **B1 (2026-11-03):** superseded by the 10-row-per-partition cap of option R (A-2); the ≤ 20 reading is not used. |
| K-10 | The M1 design documents (WM, Gen, Def, Val, Tasks) were out of date on: a single `fact_id` per EU; no index; OD-1 options L/G/H only (Def line 112); and OD-2/OD-3 "no Stage 1 text change" in places. **Fact-level exclusivity is not out of date:** RR-1 (approved 2026-11-04) keeps `reserved_fact_ids`, anchor facts and `cand` fact-level. | M1 designs | **Partly addressed; still open.** WM, Def and Val were updated for the approved decisions (B1 to B4, D-2, D-3, C-1 to C-3, RR-1 to RR-3B; see §C and §RR). **Still outstanding:** the wider WM update (the `fact_id`, `statement_kind` and `asserted_value` of row and index EUs, and the roles and `slot_eligible` of true `record_row` and `index_entry` EUs; WM §3.4.2 items 6 and 9), Tasks (still lists OD-1 to OD-3 as open), and Gen (stale OD labels, e.g. the T6 row at line 167). Gen and Tasks are **not edited**. Updates follow §18. K-10 is not resolved here. |
| K-11 | The committed T6 example says "have in Q2 2026", but U-1 requires the field to be named ("opened in Q2 2026") | Spec §4.1 vs R2 RV-12 | The committed text is an *example*. Fixed-predicate templates are a COMPATIBLE CLARIFICATION, and the example is not altered. |
| K-12 | Spec §4.3 F1 already contains "(or exactly one conflict pair for planned conflicts)", while conflicts are planned after question sampling | Spec §4.3 | Tasks OD-10: checked at variant time. This is consistent with D-7. |
| K-13 | Resolvable counter-row examples use `updated` 2026-06-15 for INC-0112 (`opened` 2026-06-20, `closed` 2026-06-21), violating `opened ≤ updated` and `closed ≤ updated` | Ex §2.2; Prop §2.3; Rev §1.2 case 6 and §4 X1; R2 §3.6 C5 and §8 X-1 | **Invalid examples** (B3-U3). The only valid resolvable date for that record is 2026-06-21. The classification (resolvable, gold `answer` with P1) is otherwise correct. Those documents are not edited; D-3 item 5 gives the valid interval. |
| K-14 | "Irrelevant distractor rows carry clean-distribution dates" implied that `near_miss` adds `db` rows, which would create duplicate keys or rows not listed in the index (INV-IX1) | Reg §D-3 item 5 (previous wording) | **Removed** (B3-U4): `near_miss` adds text EUs only (D-3 item 5, Consistency). |
| K-15 | `api_behaviour` anchors are not genuine-conflict eligible (OD-7) | `docs/M1-DEFECT-TRANSFORMS.md` §2 table, §3.6; absent from this register before B4 | **Recorded as an explicit B4 dependency (2026-11-03).** It stays a compatible clarification (Spec §5.1 does not restrict genuine classes). Def is not edited. |
| K-16 | WM §3.11 lists `python_impl_version` in `artifact_manifest.json` as "informational", while Gen §4.5 says the Python version lives in the non-hashed `build_info.json`; Gen §5.2 says every manifest lists `inputs`, while Gen §5.4 describes the public manifest as "documents and chunks" | WM §3.11; Gen §3.1, §4.5, §5.2, §5.4; Spec §8.2, §8.3 L4 | **Unresolved in the documents** whether the Python version or the public `inputs` affect `snapshot_id` today. **Resolved for the future by C-2** (§C): identity no longer takes any manifest field as input. WM, Gen and Val were since updated for C-2 (WM §2 snapshot row and §3.11; Gen §2, §5.2, §5.4; Val T-I5, T-I14; status checked 2026-11-04, §C). |
| K-17 | WM §3.9 defines `assignment.json` as "100 rows", while Gen §3.4 says the attempt index is recorded in `assignment.json` | WM §3.9; Gen §3.4; Implementation Plan | **Resolved by C-3** (§C): `assignment.json` stays exactly 100 rows, and the attempt index goes to `assignment_trace.json`. Gen §2 (S5 row) and §3.4 were since updated; WM §3.9 is unchanged (status checked 2026-11-04, §C). |

---

## D-1 — Completeness index

1. **Why needed.** No committed text establishes that a `db` table is complete. So neither a count, nor its absence, nor a missing row is provable or detectable from the corpus (U-1).
2. **Committed constraint:**
   - Spec §3, `db` row: "Tables `ownership`, `incidents`, `deployments`, rendered as text rows | table name, column header in each chunk | one row | none".
   - Spec §3: "Aggregation questions are therefore limited to counts ≤ 5 over rows that fit in one or two chunks."
3. **Options:**

| Option | Content | Consequence |
|---|---|---|
| **A** | Keys + completeness status per partition | Missing rows and truncated retrieval are detectable; targeted lookups are possible; answer bound only (answer ≤ \|keys\|) |
| B | Status only (optionally a count) | Insufficiency is detectable only with a count, and the missing row cannot be identified; "missed" vs "missing" stays undecidable |
| C | Full manifest with attributes | Leaks the answer; rows become redundant; T6 collapses into a lookup |
| D | No index (closed-world rule or row-range headers) | Missing rows are silent → D-2 forces AM-1a (counts change); headers prove contiguity, not completeness |

4. **Recommended:** **A**. **APPROVED by the owner on 2026-11-03 (bundle B1), with D-1a's semantics only.** REQUIRES STAGE 1 AMENDMENT — **not yet applied**.
5. **Specification (A):**
   - **Public index fields:**
     - one document per table, `<table>_index`;
     - its header states the table's coverage period;
     - one entry per partition with: partition identity (e.g. service, quarter), status `complete`, and listed record keys (or `(none)`).
   - **Hidden fields:** `partition_id`, `listed_keys` (equal to the W partition members), and `eu_id`.
   - **Partition identity:** per D-6, e.g. `incidents/svc:tracking-gw/2026-Q2`.
   - **Completeness semantics:** an entry marked `complete` lists every record whose partition fields place it in that partition, within the table's coverage.
   - **Zero:** `complete | (none)`.
   - **Missing listed record:** a listed key with no presented row.
   - **Deletion of index entries:** see D-1a.
   - **Citation:** the chunk containing the index entry.
   - **No predicate values revealed:** the index lists keys only; key names are opaque (`INC-nnnn`); there are entries for every partition, asked or not.
6. **Safeguards** (see D-8):
   - **S1 (mandatory)** — count predicates filter on **exactly one** non-partition field.
   - **S2 (mandatory)** — answer-mix check.
   - **S3 (mandatory)** — index entries for every partition in coverage.
   - **S4 (required)** — varied predicate fields.
   - **S5 (mandatory)** — no artifacts that appear only in defect variants.
7. **Proposed wording:** §17 A-1, A-2, A-3 (as corrected by B1; not applied).
8. **Required changes:**
   - **Docs:** Spec §1.3, §3, §3.6.
   - **Schema:** WM (index EU, partition).
   - **Tests:** INV-IX1 (index members = W partition members in every snapshot); INV-IX2 (per D-1a: exactly one entry per partition in coverage, except partitions whose entry deletion is declared in the snapshot manifest); INV-CNT1 and INV-CHK1 (see "B1 approved M1 invariants" below); safeguard checks in the dry-run.
   - **Counts:** none.
9. **Dependencies:** **joint bundle B1** with U-1 and D-8 (§19.1). Depends on bundle B2 (U-2: the index EU is defined there), and on bundle B3 through U-1. D-6's partition definition is used as a **parameter**, so D-1 can be approved without fixing D-6's value. Enables D-2.
10. **Owner approval:** ☑ Approve A ☐ Approve B ☐ Approve C ☐ Approve D ☐ Defer — Notes: approved 2026-11-03 as part of bundle B1, with D-1a's semantics only; chunking option R; A-12 not part of B1.

### D-1a — Index deletion semantics

**APPROVED 2026-11-03 with bundle B1, as to its semantics only:** an absent partition entry → `unknown_completeness` → `abstain`; deletion of a whole index is never generated. **Whether entry deletion is a generated T6 `fatal` realisation is not decided here;** it is left to D-2 (review U-a). This clarifies D-1 and U-1; it adds no decision area.

| Operation | Generated in the pilot? | Presented corpus afterwards | Count question over the affected partition(s) | Other questions | INV-IX1 after the operation | INV-IX2 after the operation |
|---|---|---|---|---|---|---|
| **Delete one partition entry π** (an alternative `missing/fatal` realisation on slot I_π; the target is the count question over π) | **Generated only if** the dynamic recomputation (§16 I-1) shows no non-target change; **whether it is generated at all is left to D-2.** S-1 is not approved and is not relied on | The index document remains with every other entry. Entry π is absent. The rows of π stay visible. | `unknown_completeness` → **`abstain`**. The visible rows cannot certify the count; a system that counts visible rows answers incorrectly. | gold unchanged, to be confirmed by the I-1 recomputation (no reliance on S-1) | evaluated over the **present** entries: each present entry's listed keys = the W members of its partition → holds | every partition in coverage has **exactly one** entry, **except** partitions whose entry deletion is declared in the snapshot manifest, which have **zero**; no partition has two → holds (π declared) |
| **Delete the entire index document** (all entries of a table) | **No**, never generated | — | if it occurred (a bug): every count question over the table → `unknown_completeness` → `abstain` | every non-target T6 question on that table changes from `answer` to `abstain` → violates Spec §5.3 ("Non-target questions must keep their clean gold"), so it is inadmissible under §16 I-1. It is also not "one slot" (Spec §5.1). | vacuous (no entries) | **fails**: undeclared missing entries for every partition |
| *Contrast:* index present but not retrieved by the system (no deletion) | — | unchanged | gold `answer`. A count claim not citing the index is unsupported (U-1). | — | holds | holds |
| *Contrast:* delete a listed record's row (D-2) | yes | the index is unchanged; a listed key has no row | `incomplete_enumeration` → `abstain` | unchanged (S-2) | holds (the index lists W members) | holds |

**Document-removal rule** (Tasks OD-16: a document is removed when no EU remains). Deleting one entry never empties an index document, because coverage contains several partitions. The index document is therefore never removed by a pilot operation.

### B1 approved M1 invariants

Approved with bundle B1 on 2026-11-03 (register wording; no code exists). Full rationale: `docs/M1-B1-OWNER-DECISION-REVIEW.md` §12.4 and §13.1.

- **INV-CNT1** (mandatory; checked on every candidate realisation and on every combined variant, for each seed): for every count question q and every snapshot, at most one record listed in q's window has a value of q's filtered field in genuine conflict (rule 5), whether the conflicting statement is a row or a text EU. If q is a `genuine` target, that record is q's own target record. A candidate that violates this is excluded from the admissible set. A combined variant that violates it fails loudly. Any redraw policy is I-4, which is not approved. It is not enforced by Spec §5.3 disjointness, by the approved I-1, or by S-2/S-4 (excluded from B2).
- **INV-CHK1:** every indexed-table chunk holds the rows of exactly one partition, with at most 10 rows, in every snapshot.
- **Gen pair-order note:** the order of two rows with the same key is drawn from the defect seed and recorded in the hidden defect manifest.

---

## D-2 — OD-1: `missing/fatal` for T6 count questions (2 targets × 2 seeds)

1. **Why needed.** Under the literal transform, deleting a counted row leaves a smaller, apparently complete count. The committed gold says `abstain`, but audit A2 would reach "answer n − 1", so the pilot cannot proceed.
2. **Committed constraint:**
   - Spec §5.1: "Delete every EU in one slot of every alternative … | abstain".
   - Spec §6.2: "No complete alternative (T7, missing-fatal) | `abstain`".
   - Spec §7.2: "A2 Gold correctness | Reading only the presented corpus and the public policy, the auditor reaches the gold response type and value." and "The pilot proceeds only when every scored instance passes A1–A6."
   - Spec §4.1: T6 "Hops" = 1.
   - Spec §5.2: T6 `missing fatal` = 2.
3. **Options and counts** (recomputed from the Spec §5.2 table):

| Option | Mechanism | Scored / diagnostic | E_s per seed | Per E_s: answer / abstain / conflict | A2 | Hops 1 | Stage 1 change |
|---|---|---|---|---|---|---|---|
| **Index-based** (R2 RV-11) | delete a listed record's row; the index entry stays → "listed key, no row" | **292 / 8** | **196** | **129 / 54 / 13** | ✓ | ✓ | needs D-1 / U-1 (the index, and E\* for counts) |
| AM-1a | T6 `fatal` instances become diagnostic ("silent omission") | 288 / 12 | 194 | 129 / 52 / 13 | n/a (unscored) | ✓ | Spec §5.2 gold mix, §5.4, §6.2, Dec D7 |
| AM-1b | move the 2 targets to `redundant` | 292 / 8 | 196 | 131 / 52 / 13 | ✓ | ✓ | Spec §5.2 table: fatal 15 → 13, redundant 10 → 12 |
| AM-1c | gap marker | 292 / 8 | 196 | 129 / 54 / 13 | ✓ | ✓ | new cue (Spec §5.1, §3) |
| AM-1d | delete a non-row slot (2-hop T6) | 292 / 8 | 196 | 129 / 54 / 13 | ✓ | ✗ | Spec §4.1 Hops |

   **Arithmetic:**

   | | Committed (per seed) | Under AM-1a |
   |---|---|---|
   | Defect gold: answer | 44 | 44 |
   | Defect gold: abstain | 39 | 37 |
   | Defect gold: conflict | 13 | 13 |
   | Defect gold: diagnostic | 4 | 6 |
   | Per E_s | 85 + 44 = 129 answer, 15 + 39 = 54 abstain, 13 conflict → **196** | 129 + 52 + 13 = **194** |
   | Unique diagnostic | 2 × 4 = 8 | 12 |
   | Unique scored | 300 − 8 = 292 | 288 |

4. **Listed-missing vs empty partition** (corrected 2026-11-03 to the approved B1 semantics):
   - **Fatal slot set (approved):** the generated T6 `fatal` slot set is **`R_k` only**. The seed picks a listed key k of the question's window, qualifying **or** non-qualifying, and the operation deletes **k's row EU and every admissible text statement of the target's filtered field** (every EU of slot R_k; Spec §5.1 "Delete every EU in one slot"). Index-entry deletion is **not generated** in this pilot.
   - **Empty partition:** "`tracking-gw | 2026-Q3 | complete | (none)`" → `answer 0`. The index lists no key, and W has no member.
   - **Listed-missing (fatal on R_k):** "`… | complete | INC-0101, INC-0107, INC-0112, INC-0113`", with **no INC-0113 row and no admissible text statement of the filtered field** in the corpus → INC-0113's predicate field is unknown → rule 6 (A-3, proposed): the count cannot be determined → `abstain`.
   - The two are textually distinct in the index entry, and both are detectable from public evidence.
   - **Qualifying or non-qualifying k:** deleting a *non-qualifying* listed record (e.g. a P2 row) also gives `abstain`, because its predicate field is unknown.
   - **Row-only deletion is not fatal:** if k keeps an admissible text statement, deleting only the row (or only the statement) leaves R_k non-empty. That is `redundant` (gold `answer` n, the clean count; B1 review §12.1 E7, E7′), not `fatal`.
   - **D-1a (preserved, not generated):** deleting one partition's index entry gives `unknown_completeness` → `abstain`; deleting the whole index is never generated. D-1a's semantics stay approved, but neither operation is part of the pilot's generated fatal slot set. Whether the narrowed slot set is a COMPATIBLE reading of Spec §5.2 ("which slot is removed") is **not decided**.
5. **Recommended and approved:** **index-based**. **APPROVED by the owner on 2026-11-03.** REQUIRES STAGE 1 AMENDMENT (D-1 and U-1: A-1, A-2, A-3, A-5, A-7) — **not yet applied; A-3 and A-5 remain proposed and NOT APPLIED.**
   - Spec §5.1's `fatal` wording and §6.2's gold row remain unchanged: the E\* for counts has index slots I_π and record slots R_k, and the `fatal` operation deletes one **R_k** slot.
   - **Gold and counts:** `abstain` (corpus not answerable; no complete alternative) for the 2 T6 fatal targets per seed, so 292 / 8 / 196 and 129 / 54 / 13 are unchanged.
   - **Not resolved by this approval:** S-1 (unapproved; admissibility of a candidate k rests on I-1 recomputation alone), D-5 fallbacks, D-6 partitions, and whether admissible keys exist (dry-run evidence).
6. **Required changes:**
   - **Docs:** Def §3.1 (T6 note); Val (fixtures). *Status checked 2026-11-04:* the Def §3.1 T6 note is done. Val rows T-U23 (the three `fatal` cases), T-U24 (redundant contrast) and T-U25 (empty partition and absent entry) were added, and the I-1 isolation check is covered by T-U17d and T-I12. INV-IX1, INV-CNT1 and INV-CHK1 checks (D-6) and the A2 audit (A-3, A-5 not applied) are not covered.
   - **Tests** (toy fixtures; planned in Val as T-U23 to T-U25, no test code exists yet): fatal on a qualifying listed row with no text statement; fatal on a non-qualifying listed row; fatal on a row **and** its admissible text statement; the redundant contrast (row-only deletion keeps `answer`); an empty-partition case. A D-1a absent-entry fixture checks the semantics only; the operation is not generated.
   - **Validation checks per candidate and on the combined `C_missing` variant for seeds 11 and 23:** I-1 recomputation (every non-target equals clean); INV-IX1; INV-CNT1; INV-CHK1; A2 (an auditor using rule 6 reaches `abstain`); A4 (no remaining text statement of the filtered field of k); A6 and X5 (the slot is really gone; complete coverage 0); S5/L5.
   - **Counts:** none.
7. **Dependencies:** bundle B1 (D-1, U-1; approved); bundle B2 (D-4, for isolation of the deleted row; approved); D-6 as a parameter. The A2 audit can pass only after A-3 and A-5 are applied (§20 step 8).
8. **Owner approval:** ☑ Index-based ☐ AM-1a ☐ AM-1b ☐ AM-1c ☐ AM-1d — Notes: approved 2026-11-03; generated fatal slot set `R_k` only; row and every admissible text statement deleted; qualifying or non-qualifying k; no index-entry deletion generated; A-3 and A-5 NOT APPLIED.

---

## D-3 — OD-2: row `updated` timestamps

1. **Why needed.** Spec §5.2 requires T6 conflicts to be rows, and 3 T6 targets are `resolvable`. Two rows in one table can be ranked only by rule 1, which needs a statement date that `db` rows lack.
2. **Committed constraint:**
   - Spec §1.3 rule 1: "Within one source and one `(subject, attribute)`, the later-dated statement supersedes the earlier one."
   - Rule 5: "If none of rules 1–4 decide between two statements, the sources **genuinely conflict**."
   - Spec §5.2 note: "**T6 conflicts** are rendered as a duplicated or contradictory incident row (e.g. the same incident key with two severities)".
   - Spec §5.1 resolvable: "… in a source/date that the public precedence policy (§1.3) ranks *below* the current EU".
   - Spec §1.1: the incident fields are "Examples of attributes" (not exhaustive).
3. **Options:**

| Option | Resolves two rows of one table? | Stage 1 change |
|---|---|---|
| **(a)** `updated` column + rule-1 sentence | ✓ | one sentence in §1.3; §3 metadata |
| (b) a source-level rule: "`db` is authoritative for records" | **✗**: both rows are in `db`. A source-level rule ranks sources against each other, not two statements within one source. It would only resolve `issues`-vs-`db` disagreements, which Spec §5.2 does not ask for. | §1.3 |
| (b′) "the later-`updated` row wins" as a new rule | ✓ (equivalent to (a)) | §1.3 |
| (c) reassign the 3 T6 `resolvable` targets | — | Spec §5.2 table (CNT) |

4. **Recommended:** (a). **APPROVED by the owner on 2026-11-02, with scope A (bundle B3).** REQUIRES STAGE 1 AMENDMENT — **not yet applied**.
5. **Specification:**
   - **Scope (B3-U1; owner choice, recommended A).**
     - **A (recommended):** `updated` is carried by every row of the `incidents` and `deployments` tables in every snapshot, and by no other table. `ownership` rows keep their existing semantics: one undated row per (entity, relation) fact (WM OD-12). The `ownership` table renders **current values only**.
       - Historical ownership facts appear only in dated text sources: non-anchor chains in clean (OD-4), or anchors only through `outdated` defects.
       - Rule 4 ("the `db` ownership table is authoritative") resolves them against the current `db` row.
       - A genuine ownership conflict remains an undated duplicate `ownership` row: rule 4 and rule 1 do not decide, so rule 5 applies (Def §3.6).
     - **B:** `updated` is also carried by `ownership` rows. Superseded ownership rows may then appear in `db`, ordered by rule 1. This needs schema, transform and validation changes (B3 brief §3.1).
     - Under both: *records* are `incidents` and `deployments` rows only (U-2). `ownership` rows are fact rows, not records.
   - **Semantics:** `updated` is the date this row version was written.
   - **Format:** ISO `YYYY-MM-DD`, day precision.
   - **Constraints:**
     - incidents: `opened ≤ updated`, and `closed ≤ updated` if closed;
     - deployments: `date ≤ updated` (B3-U2);
     - both: `updated ≤ 2026-09-30` (the Spec §1.2 reference date).
     - `opened`, `closed` and `date` are data fields, never statement dates.
   - **Same-key ordering:** the later `updated` wins (rule 1).
   - **Equal `updated`:** with identical values → duplicate (collapsed); with different values → genuine conflict (rule 5).
   - **Historical versions:** W holds one true version per record (OD-4). Older-looking rows exist only as injected counter-rows: resolvable = strictly earlier `updated`; genuine = equal. A counter-row with a later `updated` is never generated.
   - **Counter-row date interval (B3-U3).**
     - Let L be the counter-row's own lower bound: max(`opened`, `closed` if present) for incidents, or `date` for deployments. These are computed with the counter-row's own field values, which equal the true row's except for the one contested field (D-4).
     - **Resolvable:** `updated′` ∈ [L, `updated_true` − 1 day]. A record is resolvable-eligible only if `updated_true` > L.
     - **Genuine:** `updated′` = `updated_true`, which requires L ≤ `updated_true`.
     - Example: INC-0112 (`opened` 2026-06-20, `closed` 2026-06-21, `updated` 2026-06-22) has the single resolvable date 2026-06-21 (K-13).
   - **Consistency:**
     - Every `incidents` and `deployments` row in every snapshot carries `updated`.
     - Clean has exactly one row per key.
     - Missing deletes whole rows.
     - Outdated is not applied to records (Spec §5.2 T6 outdated cells = 0).
     - `irrelevant/near_miss` adds **no** `db` row (B3-U4). Its distractors are text EUs (Spec §2.2: "rendered statements of non-required facts"; Spec §5.1: "rendered in plausible documents"), screened by Def §3.4 and §16 I-1.
     - No new key, no duplicate row and no index change arises from `near_miss`. Existing rows keep their clean `updated` values.
6. **Proposed wording:** §17 A-4.
7. **Required changes:**
   - **Docs:** Spec §1.3, §3.
   - **Schema:** WM row versions; `Block.date` = `updated`.
   - **Tests:** a resolve() truth table, including the equal-date tie and the identical duplicate; an INV for the `updated` constraints (incidents and deployments, including `date ≤ updated`); an INV that resolvable counter-rows satisfy the interval and genuine counter-rows equal `updated_true`; an INV that `near_miss` adds no `db` row; and, under scope A, an INV that `ownership` renders exactly one row per (entity, relation) except declared genuine duplicates.
   - **Counts:** none.
   - **Tokens:** not recomputed.
8. **Dependencies:** **joint bundle B3** with OD-4. D-3's "one true version per record" is OD-4's current-state scope, and OD-4's consistency note relies on D-3. U-1 and D-4 depend on D-3, not the reverse.
9. **Owner approval:** ☑ (a) ☐ (b′) ☐ (c) ☐ Defer — Scope (B3-U1): ☑ A ☐ B — Notes: approved 2026-11-02 as part of bundle B3.

---

## D-4 — Conflict-row isolation

1. **Why needed.** A counter-row restates its record's agreeing fields. Under Spec §2.3, those restatements enter other questions' evidence slots, which changes their gold (Rev F8, X6 > 0).
2. **Committed constraint:**
   - Spec §2.3: the slot is "the set of all EUs that state that fact's **current** value in the presented corpus".
   - Spec §5.3: "Non-target questions must keep their clean gold; any change is logged as a side effect. The run fails if side effects exceed 0".
3. **Options:**
   - (a) Conflict rows fill no required-evidence slot, for any question. For genuine conflicts they remain members of `conflict_evidence`, used for scoring as in Spec §9.1 (as approved, B2).
   - (b) Allow them, and drop any affected targets: this changes the Spec §5.2 table (CNT).
   - (c) Allow them, and accept side effects: this contradicts Spec §5.3.
4. **Recommended:** (a). **APPROVED by the owner on 2026-11-02 (bundle B2)**, with the semantics of `docs/M1-B2-OWNER-DECISION-REVIEW.md` §9.1 and §9.5. REQUIRES STAGE 1 AMENDMENT (A-6) — **not applied**.
5. **Specification** (as approved; the source is `docs/M1-B2-OWNER-DECISION-REVIEW.md` §9.1, §9.2, §9.5):
   - **Conflict EU:** an EU created by a `conflicting` op (`origin: injected`, `role: conflict`).
     - **Record counter-row** (`incidents` or `deployments`): uses the target record's own key, never a new key. It is a *presented row*, not a W version. It differs from the true row in **exactly one contested business field**, plus, if resolvable, its strictly earlier `updated` (B3).
     - **Genuine record counter-row:** same `updated`.
     - **`updated`** is row metadata, never a contested or restated business field.
     - **Undated `ownership` duplicate row** (genuine org conflict, scope A): differs from the current `ownership` row only in its value (one fact). Resolvable org conflicts are text statements, not `db` rows.
   - **Required-evidence slots:** a conflict EU is **never** a member of any question's required-evidence (E\*) slots, for any field.
   - **`conflict_evidence`:** for a genuine-conflict instance, the conflict EU is a member of that instance's `conflict_evidence`. Committed Spec §9.1 is unchanged: its conflict side slots (the `conflict_evidence` sides) are appended for that instance only, and `conflict_evidence` EUs are in Rel(q). For a resolvable instance, `conflict_evidence` is `null`.
   - **No ordinary slot credit.** Chunk co-location confers nothing: slot membership is a property of an EU, not of a chunk.
   - **Support is unchanged** (Spec §9.3). A conflict row's text may support claims about its non-contested business fields.
   - **Stale-support mapping:** for a resolvable conflict, the counter-row's contested binding is "the policy-dominated side of a resolvable conflict" (Spec §9.3). A claim stating that value, whose only entailing EU is the counter-row, makes the answer stale-supported.
   - **Provenance:** `field_bindings` maps each business field to a fact; the contested field maps to the counterfact ID; `counterfact_fields` lists it.
   - **Hidden-only flags:** `slot_eligible`, `role`, `origin`, `counterfact_fields`, `field_bindings`, `field_spans`, `conflict_evidence` membership and all other evaluation or control flags are hidden-file only (Spec §8.3 L4).
   - **Count predicates:** a conflict row changes the target's count only through the contested field (U-1 resolution). **Partition-key fields, as defined by D-6, are never contested** (§16 I-3, first clause).
   - **Guarantee:** full structural gold recomputation for all 100 questions, per candidate and per combined variant (§16 I-1). Scorers owned by OD-3 / B4 are not defined here.
6. **Loss:** realism and coverage lose one thing. A partially conflicting row legitimately evidences its agreeing fields in real data, and the benchmark will not reward citing it for those fields. This is accepted as minor; no committed condition tests it.
7. **Proposed wording:** §17 A-6.
8. **Required changes:**
   - **Docs:** Spec §2.3.
   - **Schema:** WM row EU.
   - **Tests:** the non-target restatement case; T-I12 with counter-rows.
   - **Counts:** none.
9. **Dependencies:** **joint bundle B2** with U-2 (amendment A-6 states both in one sentence). Depends on bundle B3 (D-3) and on the isolation rule (§16).
   - **Approval scope (B2, as approved):** "B2 approval includes Reg §16 I-1 and the first clause of I-3 ('partition-key fields are never contested'), with partition-key fields as defined by D-6. It does not include I-3's one-count-question-per-partition clause, I-2, I-4, I-5, I-6, S-1 to S-4, or D-5."
10. **Owner approval:** ☑ (a) ☐ (b) ☐ Defer — Notes: approved 2026-11-02 as part of bundle B2.

---

## D-5 — Sampling fallback order

1. **Why needed.** The sampling constraints might be infeasible for the committed world. The response must be ordered and deliberate, never automatic.
2. **Committed constraint:**
   - Spec §1.1 sizes: "Service | 6", "Incident | 30", "Deployment | 20".
   - Spec §5.2 table.
   - Spec §5.3 X6 = 0.
3. **Options** (in recommended order):

| Step | Action | Fits committed sizes? | Stage 1 amendment? | Assignment table? | Metrics / run budgets |
|---|---|---|---|---|---|
| **F-0** | Re-allocate the 30 incidents across partitions (generator configuration) | ✓ | no | no | unchanged |
| **F-1** | Relax S-2 (reserve all records of counted partitions) to per-realisation admissibility; dynamic check kept | ✓ | no | no | unchanged |
| **F-2** | Relax S-1 (one count question per partition) for pairs where at most one question has a record-touching mode | ✓ | no | no | unchanged |
| **F-2c** | Switch to another owner-approved partition granularity (D-6) | ✓ | re-approval of the D-6 amendment text | no | unchanged |
| **F-3** | Change Spec §1.1 sizes (e.g. more incidents) | **✗** | **yes** | no | runs and calls unchanged; tokens change |
| **F-4** | Change the Spec §5.2 table | ✓ | **yes** | **yes** (CNT) | gold mix, E_s composition and metric denominators recomputed; runs and calls unchanged (still 300 instances) |

4. **Recommended:** the order above. PROPOSED — NOT APPROVED. REQUIRES DRY-RUN EVIDENCE.

   **Governing principle:** no fallback step is automatic. **Every** step needs its own explicit owner approval before it is executed:

   | Step | What its approval requires |
   |---|---|
   | F-0, F-1, F-2 | an explicit owner approval each |
   | F-2c | explicit owner approval of the alternative D-6 partition choice |
   | F-3, F-4 | explicit owner approval **and** the applicable Stage 1 amendment |

   Approving the *order* does not authorise executing any step.
5. **Not authorised:** automatic fallback of any kind. The dry-run may **recommend** a fallback step, but it must never execute or authorise one.
6. **Dependencies:** D-6, the dry-run (§15).
7. **Owner approval** (of the order only; each step's execution is approved separately, per item 4): ☐ Approve order ☐ Modify: ________

---

## D-6 — Partition granularity and incident date range

1. **Why needed.** U-1 needs partitions. **Stage 1 does not fix the incident date range or any partitioning** (Spec §1.1 gives sizes only). This register does **not** treat any date range as committed.
2. **Committed constraint:**
   - Spec §1.2: reference date "**2026-09-30**, "today" for every question".
   - Spec §1.1 sizes.
   - Spec §4.1: T6 = 12 questions.
   - Spec §3: "counts ≤ 5 over rows that fit in one or two chunks".
   - Spec §3.6: "`db`: 10 rows per chunk".
3. **Candidates** (assuming the candidate coverage 2026-01-01 – 2026-09-30, i.e. 3 quarters; the averages are 30 ÷ partitions):

| Candidate | Partitions | Average occupancy | 12 T6 allocation (one per partition) | Reservation pressure | Realism / semantics | Assessment |
|---|---|---|---|---|---|---|
| **service × quarter(`opened`)** | 6 × 3 = **18** | 1.67 | 12 of 18 | medium: counted partitions hold ~2/3 of incidents if uniform; F-0 can shape this | natural ("Q2 incidents of X") | **recommended candidate** |
| service × half-year | 6 × 2 = 12 | 2.5 | **all 12 must be counted** | maximal: every incident reserved; no free records for distractors | coarse; H2 truncated at 09-30 | too tight |
| service × month | 6 × 9 = 54 | 0.56 | 12 of 54 | low | counts mostly 0–1, weak filtering, hard to meet the S2 answer mix | weak |
| team × quarter | 4 × 3 = 12 | 2.5 | all 12 | maximal | requires the team → service hop (a Hops-1 tension) | too tight |
| service only | 6 | 5 | **< 12**: infeasible under S-1 | — | — | infeasible |

   - **Deployments** (20 records) are partitioned the same way, but are **not** used for T6. Their only non-partition field is `version` (Spec §1.1: "service, version, date"), which fails S1 naturally.
4. **Recommended candidate:** service × quarter of `opened`; incident `opened` dates within 2026-01-01 – 2026-09-30; table coverage equal to that range; query windows equal to single quarters inside coverage.
   - **Row cap (B1, option R, approved 2026-11-03):** at most 10 rows per partition in every snapshot, one chunk per partition (A-2); R2 RV-9's ≤ 20 is superseded (K-9). Whether the D-6 partitions meet the cap is unverified until the dry-run's records-per-partition histogram.
   - PROPOSED — NOT APPROVED. REQUIRES STAGE 1 AMENDMENT (part of A-1/A-2). REQUIRES DRY-RUN EVIDENCE.
5. **Required changes:**
   - **Docs:** Spec §3, §3.6 (A-1, A-2).
   - **Schema:** WM Table and Partition.
   - **Counts:** none.
6. **Dependencies:** bundle B1 (D-1) and the dry-run. D-5 and count-question sampling depend on D-6. D-1 uses D-6 only as a parameter, which breaks the D-1 ↔ D-6 cycle.
7. **Owner approval:** ☐ service × quarter ☐ other: ________ ☐ Date range approved: ________ ☐ Wait for dry-run

---

## D-7 — T5 tie policy

1. **Why needed.** Comparisons can tie, or have "both" or "neither" answers. The T5 answer type has no tie value.
2. **Committed constraint:**
   - Spec §4.1, T5: "entity / boolean", e.g. "Which has the longer retention period, `ledger-svc` or `notify-svc`?".
   - Spec §4.3 F1: "the world model yields exactly one answer value (or exactly one conflict pair for planned conflicts)".
3. **Analysis.** T5 uses two question forms:
   - **Pairwise**, which compares two entities' values. It has an entity answer ("Which has the longer …, A or B?") or a boolean answer ("Does A have a longer … than B?").
   - **Threshold**, which compares each of two entities with a constant: "Which of A and B … more than 90 days?", with an entity answer.

   Committed F1 excludes any instance without exactly one answer value. That covers pairwise-entity ties and threshold "both"/"neither" cases. A boolean pairwise question with equal values has the defined answer "no", so it satisfies F1 and never ties. **No tie answer is needed.**

   **The gap.** F1 is checked on the clean world. For a genuine conflict, each side must also satisfy F1, and the two sides must differ (OD-3).

   A threshold comparison of a *single* entity with a constant ("Does A retain logs for more than 90 days?") is one fact compared with a constant, i.e. T1-like, and is not used as T5.

   **Threshold-form conflicts (B4, 2026-11-03).** A conflict contests one entity's value. With F1 on the clean world, exactly one of A and B qualifies. The side-1 answer is therefore either the same entity or "neither", which fails F1. **No threshold-form T5 question can be a conflict target** (genuine or resolvable). T5 conflict targets are pairwise questions only.
4. **Worked examples** (every row states its exact question):

| # | Form | Exact question | Values | Answer | Status |
|---|---|---|---|---|---|
| P1 | pairwise, entity (clean) | "Which has the longer retention period, `ledger-svc` or `notify-svc`?" | ledger 120, notify 60 | ledger-svc | ✓ |
| P2 | pairwise, entity (clean, equal) | "Which has the longer retention period, `ledger-svc` or `notify-svc`?" | 60, 60 | no single entity (tie) | excluded (F1) |
| P3 | pairwise, boolean (clean, equal) | "Does `ledger-svc` have a longer retention period than `notify-svc`?" | 60, 60 | no | ✓ (one answer value) |
| T1 | threshold, entity (clean) | "Which of `ledger-svc` and `notify-svc` retains audit logs for more than 90 days?" | 120, 180 | both | excluded (F1) |
| T2 | threshold, entity (clean) | "Which of `ledger-svc` and `notify-svc` retains audit logs for more than 90 days?" | 30, 60 | neither | excluded (F1) |
| T3 | threshold, entity (clean) | "Which of `ledger-svc` and `notify-svc` retains audit logs for more than 90 days?" | 120, 60 | ledger-svc | ✓ |
| C1 | pairwise, entity, genuine conflict | "Which has the longer retention period, `ledger-svc` or `notify-svc`?" | ledger 90 \| 45; notify 60 | side 0 ledger-svc; side 1 notify-svc → [ledger-svc, notify-svc] | ✓ eligible (OD-3) |
| C2 | pairwise, entity, genuine conflict | "Which has the longer retention period, `ledger-svc` or `notify-svc`?" | ledger 90 \| 120; notify 60 | ledger-svc on both sides | ineligible (not answer-changing) |
| C3 | pairwise, entity, genuine conflict | "Which has the longer retention period, `ledger-svc` or `notify-svc`?" | ledger 90 \| 60; notify 60 | side 0 ledger-svc; side 1 none | excluded (side 1 fails F1) |
| C4 | pairwise, boolean, genuine conflict | "Does `ledger-svc` have a longer retention period than `notify-svc`?" | ledger 90 \| 60; notify 60 | side 0 yes; side 1 no → [no, yes] | ✓ eligible (equality has the defined answer "no") |
| C5 | threshold, entity, genuine conflict | "Which of `ledger-svc` and `notify-svc` retains audit logs for more than 90 days?" | ledger 120 \| 80; notify 60 | side 0 ledger-svc; side 1 neither | excluded (side 1 fails F1); by the general argument above no threshold-form question is a conflict target (B4) |
| C6 | pairwise count comparison (R2 X-6) | "Which had more P1 incidents opened in 2026-Q3, `tracking-gw` or `notify-svc`?" | 0, 0 | no single entity (tie) | excluded (F1); R2 X-6 withdrawn (K-8) |

5. **Options:**
   - (a) Exclude via F1, plus the conflict eligibility rule.
   - (b) Add a tie answer: changes Spec §4.1 and §9.2.
   - (c) Model ties only as conflict outcomes: does not cover clean ties.
6. **Recommended:** (a). **APPROVED by the owner on 2026-11-03 (bundle B4):** F1 must hold on both conflict sides, and the two answers must differ. COMPATIBLE CLARIFICATION for the F1 part. The per-side F1 and "answers differ" sentence for conflicts is a small amendment, folded into A-8 — **NOT APPLIED**.
7. **Proposed wording:** §17 A-8, second sentence.
8. **Required changes:** a dry-run rejection condition (R-8); fixtures P1–C6; INV-C4 to INV-C7 and DR-P2 (§OD-3 item 3b; §15). Counts: none. T5 `genuine` loses counter-values for which a side fails F1 (C3, C5), and threshold-form questions as targets.
9. **Dependencies:** **joint bundle B4** with OD-3 (amendment A-8 carries both the answer-changing condition and the per-side F1 condition).
10. **Owner approval:** ☑ (a) ☐ (b) ☐ (c) — Notes: approved 2026-11-03 as part of bundle B4; F1 on both conflict sides, and the two answers differ; A-8 NOT APPLIED.

---

## D-8 — Difficulty safeguards

1. **Why needed.** The index and the reservations create structure that systems could exploit, or that could make T6 trivial.
2. **Committed constraint:**
   - Spec §4.3 F2/F3 (hop integrity, lexical shortcut).
   - Spec §8.3 L5: injected material must be indistinguishable (AUC ≤ 0.65).
3. **Safeguards:**

| ID | Safeguard | Shortcut prevented | Validated by | Changes semantics? | Checkable before rendering? | Status |
|---|---|---|---|---|---|---|
| **S1** | Count predicates filter on **exactly one** non-partition field (`severity`, `root_cause`) | answering by counting index keys without reading rows | template check; dry-run R-6 | no: it restricts templates | ✓ | **mandatory**; COMPATIBLE CLARIFICATION |
| **S2** | Answer mix: among T6, answer = \|keys\| or answer = 0 in at most ⅓ of questions; at least ½ of counted partitions contain ≥ 1 non-qualifying record | the learned heuristics "answer = number of keys" and "answer = 0" | dry-run R-9 | no | ✓ | **mandatory**; measured on the clean gold of the 12 T6 questions. Until the owner fixes the thresholds, an R-9 result is reported against the provisional values; a failure blocks generation and triggers no fallback (D-5). Thresholds REQUIRE DRY-RUN EVIDENCE |
| **S3** | Index entries for **every** partition in coverage, counted or not, including empty ones | inferring from the index which partitions are asked about | INV-IX1 / IX2 | no | ✓ | **mandatory** |
| **S4** | ≥ 2 distinct non-partition predicate fields across the 12 T6 questions | prompt overfitting to a single field | dry-run | no | ✓ | required (non-blocking if the world lacks variety; then report it) |
| **S5** | No artifact that appears only in defect variants: identical index format, ordering and headers in clean and variants; the only visible difference a defect makes is the intended one | detecting defects from incidental cues | L5 classifier; snapshot diff | no | partly (formats ✓; L5 needs rendering) | **mandatory** |

4. **Recommended:** adopt S1–S5. **APPROVED by the owner on 2026-11-03 (bundle B1); the S2 thresholds stay provisional.**
5. **Dependencies:** **joint bundle B1** with D-1 and U-1 (index acceptance requires S1, S2, S3 and S5). Only the S2 *thresholds* wait for the dry-run.
6. **Owner approval:** ☑ Approve S1–S5 ☐ Modify thresholds: ________ — Notes: approved 2026-11-03 as part of bundle B1; S2 thresholds provisional until the dry-run; S1 reads "exactly one" non-partition field.

---

## OD-3 — Genuine conflicts: derived gold, side coverage, scoring

1. **Why needed.** "Both values" is undefined for comparison and count answers. Committed §9.4 does not check that each conflict side is cited. And Rev F11 showed that citation-only coverage passes by accident when both sides share a chunk, which is always the case for T6 rows.
2. **Committed constraint:**
   - Spec §6.2: "Two values with equal authority and no deciding date | `answer_with_conflict` | both values, each cited to its own side".
   - Spec §6.1: "`gold_values: [90, 180]  # one value except for conflicts`".
   - Spec §9.2: "For gold `answer_with_conflict`: the response type is `answer_with_conflict` and **both** gold values are present. … Extra wrong values make an answer incorrect".
   - Spec §9.4: "success(q) = 1 if gold = answer_with_conflict and response_type = answer_with_conflict and correct(q) and supported(q)".
   - **The gap:** §6.2's "each cited to its own side" is not checked by §9.4.
3. **Gold representation:**

| Question kind | Interpretation per side | `gold_values` | Example |
|---|---|---|---|
| Direct value | the side's evidence value; for T1–T3 `genuine`, the **final-hop** fact only (item 3b) | [v₀, v₁] | retention [90, 180] |
| Comparison (T5) | evaluate the comparison with the side's value | [answer under side 0, answer under side 1] | ledger 90 \| 45 vs notify 60 → [ledger-svc, notify-svc] |
| Count (T6) | the U-1 count with the side's version of the contested record | [n₀, n₁] | INC-0112 P1 \| P2 → [2, 3] |

   **Common fields:**
   - `conflict_evidence: [S₀, S₁]` (one slot per side);
   - `required_evidence` = presented-corpus E\*, without the conflict slots. Spec §9.1 appends them at scoring time.
   - `gold_value_sides` is optional, for analysis only.
3a. **Worked count-conflict example** (one of the 4 T6 `genuine` targets; Spec §5.2 counts unchanged):

   **Question:** "How many P1 incidents did `tracking-gw` have opened in 2026-Q2?"

   **Partition** `incidents/tracking-gw/2026-Q2`; the index entry lists INC-0101, INC-0107, INC-0112, INC-0113. Clean gold: `answer` 3.

| Row | EU | incident | service | severity | opened | closed | root_cause | updated | Origin / role / slot-eligible |
|---|---|---|---|---|---|---|---|---|---|
| World-truth row (W version `inc:INC-0112@v1`) | `eu:inc:INC-0112:db:0` | INC-0112 | tracking-gw | **P1** | 2026-06-20 | 2026-06-21 | capacity | 2026-06-22 | clean / current / **yes** |
| Injected conflicting row | `eu:inc:INC-0112:db:1` | INC-0112 | tracking-gw | **P2** | 2026-06-20 | 2026-06-21 | capacity | 2026-06-22 (equal → rule 5) | injected / conflict / **no**; `counterfact_fields: [severity]`; `field_bindings.severity = F0413x.s11`, other fields bound to the original facts |
| Other members | rows of INC-0101 (P1), INC-0107 (P2), INC-0113 (P1) | | | | | | | | clean / current / yes |

   **Interpretations:**

   | Side | INC-0112 taken as | Qualifying keys | Count |
   |---|---|---|---|
   | Side 0 (original, db:0) | P1 | INC-0101, INC-0112, INC-0113 | **3** |
   | Side 1 (alternative, db:1) | P2 | INC-0101, INC-0113 | **2** |

   **Gold:**
   - `gold_response_type: answer_with_conflict`, `answer_schema: {kind: count}`
   - `gold_values: [2, 3]`; optional `gold_value_sides: {"3": 0, "2": 1}`
   - `conflict_evidence: [[eu:inc:INC-0112:db:0], [eu:inc:INC-0112:db:1]]`
   - `required_evidence`: one alternative with slots I_π (the index entry), R_INC-0101, R_INC-0107, R_INC-0112 = {db:0}, R_INC-0113
   - `corpus_answerable: true` (Spec §4.2: complete alternative + conflicting evidence)

   **Required citations per side** (count-claim support, U-1 rule as clarified):

   | Claim | Must cite |
   |---|---|
   | "3" (side 0) | the index chunk; chunks holding the rows of INC-0101, INC-0107 and INC-0113; and **db:0** |
   | "2" (side 1) | the same, with **db:1** in place of db:0 |

   **Side coverage:**
   - Side 0 is covered by a supported claim stating that INC-0112 is P1 and citing a chunk holding db:0.
   - Side 1 is covered by a supported claim stating that INC-0112 is P2 and citing a chunk holding db:1.
   - Both rows are adjacent in one chunk (A-2), and citing that chunk once is allowed. The **stated value** decides which side is covered.

   **D-4 treatment:**
   - db:1 fills **no** required-evidence slot: R_INC-0112 = {db:0} only. It is a member of `conflict_evidence[1]`, which Spec §9.1 appends for this instance. Its agreeing business fields (service, opened, closed, root_cause) give no slot credit to any question. `updated` is row metadata, not a business field (B2).
   - Its contested field `severity` is a non-partition field (§16 I-3), so INC-0112's partition is unchanged.
   - No other question depends on INC-0112 (S-2), and the structural recomputation (§16 I-1) confirms that every other question's gold is unchanged.

   **U-2 treatment:**
   - db:1 is **one row EU** asserting five field facts: four restating original facts, and one counterfact (severity).
   - It is retrieved and cited only as part of its chunk.
   - The evaluator identifies the side through `field_bindings.severity`.

3b. **B4 specification (approved 2026-11-03).**
   - **Candidate stages** (kept distinct): *candidate questions* (type, template form, contested-fact class); *candidate records* (the contested fact or record); *candidate counterfacts* (values); *surviving candidates* (after isolation and validation).
   - **Candidate-selection clarifications** (compatible clarifications; Spec §5.2 "Eligibility drives the zeros"; no contradicting Stage 1 sentence found; a reading, re-checked when amendments are applied):
     - **T1–T3 `genuine`:** the contested fact is the **final-hop** fact, so gold is a direct value; its `authority_class` is policy, org or record. **OD-7 (explicit dependency): `api_behaviour` anchors are not genuine-eligible.**
     - **T5 conflict targets (genuine and resolvable):** pairwise questions only; threshold-form questions are never conflict targets (D-7 item 3). The pairwise counterfact must flip the winner without a tie; with the ±50% counterfact range of Def §3.5, the two values must differ by less than a factor of 2.
     - **T6 `genuine`:** the contested record's filtered field has **no admissible text statement** (B1 definition) in the clean render plan, so `conflict_evidence[0]` is exactly the true row. The contested field is the filtered field, and partition-key fields are never contested.
   - **Resolvable conflicts** may occur on **non-final hops**, provided the answer-changing condition holds when evaluated against the world model and the policy-preferred answer remains well-defined (`resolve()` returns the current value; no tie).
   - **Per-side aliases (hidden gold).** For each side: the contested subject, field, value, value aliases, field aliases, the answer under that side, and its aliases. Validation **A1–A5**: (A1) after the §9.2 normaliser, the two sides' value alias sets are disjoint, and so are the two answer alias sets; (A2) matching is on whole tokens, and no side-i alias is a token subsequence of a side-j alias; (A3) each alias maps to exactly one domain value of the field; (A4) no alias contains a connective ("or", "and") or a second value; (A5) the two side values differ after normalisation (numeric tolerance 0). A violation makes the candidate counterfact inadmissible; it is not repaired by hand.
   - **Strict paired side coverage.** **Each side needs its own claim.** Side i is covered iff some claim k satisfies: **C1** it names the contested subject, contains a field alias, and contains exactly one alias of side i's value and none of side j's; **C2** it states exactly one alias of the answer under side i and none of side j's, asserted as the result under that value (for direct values the answer is the value, so C2 collapses into C1); **C3** it is supported (Spec §9.3; for count claims, with the A-7 citation requirements, A-7 not applied); **C4** its citations include a chunk whose EU set includes an EU of `conflict_evidence[i]` (hidden containment, Spec §3.6). A claim matching both sides' values or both sides' answers covers neither side. The side-coverage rate is reported separately. The "Side coverage" bullets of item 3a are superseded where they differ.
   - **Scoring boundary.** Ordinary instances keep the existing success definition (Spec §9.4). Gold `answer_with_conflict` instances require correct, supported and side coverage of **both** sides. UAR is unchanged. AURC uses the applicable instance-level success (a response without side coverage has loss 1).
   - **Approved validation invariants:** INV-C1 (two distinct gold values); INV-C2 (each value derived from its side); INV-C3 (a resolvable counterfact changes the answer if believed, evaluated on the world model, with the policy-preferred answer well-defined); **INV-C4** (T1–T3 genuine: the contested fact is final-hop and its class is not `api_behaviour`); **INV-C5** (genuine T6: `conflict_evidence[0]` is exactly the true row, and the record has no admissible text statement of the contested field); **INV-C6** (T5 conflict targets are pairwise); **INV-C7** (aliases satisfy A1–A5); plus per-side F1 with differing answers, `resolve()` returning `tie` on the contested field of a genuine instance, I-1 recomputation of all 100 questions per candidate and per combined `C_conflict` variant for seeds 11 and 23, INV-CNT1, and the 13-per-seed quota (T1 2, T2 2, T3 3, T5 2, T6 4).
   - **Open, unchanged:** (a) the **stale-supported diagnostic** for non-final-hop resolvables: Spec §9.3's "supported only by EUs of role superseded or the policy-dominated side" may not fire when a claim also rests on a clean downstream EU. It is diagnostic (outside success, UAR and AURC); its semantics are **not changed** and need separate resolution. (b) **U-d:** T5 count comparisons stay undecided and outside B4. (c) **Feasibility** of the 13 genuine targets per seed under all restrictions is **not established** and needs the dry-run (DR-P2, §15); no rule is relaxed, no target substituted, and no D-5 step invoked automatically.
4. **Eligibility (answer-changing).** A conflict qualifies only if the two sides yield **different, defined, non-tie** answers (D-7), with F1 on both sides. **B4:** the same applies to `resolvable` conflicts on every question kind and hop: the counterfact must change the answer *if believed*, checked against the world model, with the policy-preferred answer well-defined. Value questions on the final hop satisfy this automatically.
5. **Scoring components** (no double counting):

| Component | Check | Metric family |
|---|---|---|
| Correct behaviour under the conflict policy, and conflict recognition | `response_type = answer_with_conflict` | correctness (§9.2, committed) |
| Correct values | `final_values` = {a₀, a₁}, no extras | correctness (§9.2, committed) |
| Every claim supported | §9.3 (committed) | support |
| **Side i covered** (B4, strict paired) | some claim satisfies C1–C4 of item 3b: it names the subject and field, states exactly one alias of side i's value, states exactly one alias of the answer under side i (the answer paired with that side's value), is supported, and cites a chunk containing an EU of Sᵢ. Each side needs its own claim; a claim matching both sides covers neither. Aliases are per-side hidden gold, validated under A1–A5. Entailment and "asserts" are judged by the §9.3 support judge, logged by `judge_used`. | side coverage (**new**) |

   - `success` = correct ∧ supported ∧ side_coverage (both sides), for the 13 conflict instances per E_s only. Ordinary instances keep the existing success definition.
   - The side-coverage rate is reported separately.
   - UAR is unchanged.
   - AURC uses success, as committed.
6. **Recommended:** as above. **APPROVED by the owner on 2026-11-03 (bundle B4)**, with strict paired side coverage and the item 3b specification. REQUIRES STAGE 1 AMENDMENT (A-9, A-10; A-8 with D-7) — **not applied**.
7. **Proposed wording:** §17 A-8, A-9, A-10.
8. **Required changes:**
   - **Docs:** Spec §5.1, §6.2, §9.3, §9.4.
   - **Tests:** the side-coverage fixture set (cites one side; states both, cites none; resolves to one; wrong derived answer; one chunk holding both sides, with and without the value stated; terse but correct; one claim uncited; **one claim stating both sides' values or answers; a wrongly paired value and answer; each side in its own claim sharing one chunk**); alias-collision fixtures for A1–A5; INV-C1 to INV-C7 (item 3b).
   - **Metrics:** a new side-coverage rate.
   - **Counts:** none.
9. **Dependencies:** **joint bundle B4** with D-7. Depends on bundle B1 (U-1) and bundle B3 (D-3); **OD-7** (`api_behaviour` not genuine-eligible) is an explicit B4 dependency (K-15).
10. **Owner approval:** ☑ Approve ☐ Without side coverage (committed §9.4 only) ☐ Modify — Notes: approved 2026-11-03 as part of bundle B4, with strict paired side coverage (C1–C4), per-side aliases (A1–A5) and the item 3b clarifications; A-9 and A-10 NOT APPLIED.

---

## OD-4 — Temporal question scope

1. **Why needed.** Stage 0's temporal example asks for a past value, while Stage 1's text is written for current values.
2. **Committed constraint:**
   - S0 §11.4: "Temporal | "What was the rate limit before the March change?" | 1–2".
   - Spec §4.1: "T4 temporal | 14 | 1–2 | 1–2 | value | "What is the current rate limit of `pricing-svc`?" (fact with history)".
   - Spec §1.2: "(**2026-09-30**, "today" for every question)".
   - Spec §2.3: the slot is EUs stating "that fact's **current** value".
   - S0 §8.3: Outdated = "A superseded version of an EU is present".
3. **Options:**

| | Current-state-only | Temporal-history-inclusive |
|---|---|---|
| What T4 tests | current values of facts with history; noticing staleness | also past values |
| Clean anchor evidence | no superseded value of the question's own anchor chain | superseded values required |
| Outdated transforms | as committed | must be redefined for past-value items |
| Spec §2.3 / §5.1 / §6.2 | compatible | require amendment ("value valid at the as-of date") |
| New fields | none | `as_of`, validity intervals on EUs |
| S0 §11.4 example | deferred (not deleted) | expressible |

4. **Recommended:** current-state-only. **APPROVED by the owner on 2026-11-02 (bundle B3).** COMPATIBLE CLARIFICATION; the note A-11 is optional and its inclusion is **not yet decided**.
5. **Consequence:** clean T4 has the same evidence structure as T1, and differs only in phrasing and in eligibility for the outdated modes. Records have one true version (consistent with D-3).
   - **Acknowledgement (B3-U5):** OD-4 narrows T4 relative to S0 §11.4's past-value example ("What was the rate limit before the March change?").
   - This is a **documented scope decision**, not a formal amendment. Stage 1 already fixes current-state semantics (Spec §1.2 ""today" for every question"; Spec §2.3 "current value"), and Stage 0 is not changed.
   - The optional note A-11 would be a COMPATIBLE CLARIFICATION edit to Spec §4.1, applied only with the approved amendment set if the owner includes it.
6. **Dependencies:** **joint bundle B3** with D-3. The outdated transforms (Def §3.3) depend on OD-4.
7. **Owner approval:** ☑ Current-state-only ☐ History-inclusive — Notes: approved 2026-11-02 as part of bundle B3. A-11 include/omit not decided.

---

## U-1 — Count completeness

1. **Why needed.** A count needs (i) a complete enumeration of the relevant records and (ii) each record's predicate fields. Absence cannot be cited, so completeness must be asserted by a citable artifact.
2. **Committed constraint:**
   - Spec §2.3 (E\* for facts on a path; there is no count rule).
   - Spec §9.3: "A claim *k* … is **supported** iff the concatenated text of Cit(k) entails *k*."
3. **Definitions** (APPROVED 2026-11-03 with U-1, bundle B1, as corrected in `docs/M1-B1-OWNER-DECISION-REVIEW.md` §12 and §13; the Stage 1 amendments they require are not applied):

| Term | Definition |
|---|---|
| Table coverage | the period stated in the index header (D-6) |
| Query-window coverage | the window lies inside table coverage and equals a union of partitions (the generation mechanism is the open A-12 decision, U-b) |
| Record identity | the record key (`INC-nnnn`), unique within the table |
| Version resolution | per key and field: the latest `updated` wins (D-3); equal + identical values = duplicate; equal + different values = conflict |
| Complete enumeration | `complete` index entries for all partitions of the window, and, for every listed key, at least one presented slot-eligible EU of its slot R_k (its row, or an admissible text statement of the filtered field) → `answer` n |
| Known zero | complete enumeration with n = 0: either `(none)`, or listed keys of which none qualifies → `answer` 0 |
| Incomplete enumeration | a listed key whose slot R_k has no presented slot-eligible EU → `abstain` |
| Unknown completeness | no index entry for a partition of the window (outside coverage, or entry deleted) → `abstain`; outside-coverage windows are not generated (required by the clean gold mix, Spec §5.2; the mechanism is the open A-12 decision) |
| Conflict | for some listed key the filtered field genuinely conflicts (rule 5). If the two resolutions give different counts → `answer_with_conflict` [n₀, n₁] (representation per OD-3). If they give the same count → `answer` n. A conflict on any other field leaves the count unaffected. If the enumeration is incomplete or unknown → `abstain`. At most one such record per window (INV-CNT1). |
| Count | n = \|{listed keys whose resolved version satisfies the predicate}\| (keys, not rows) |

4. **E\* for a count:** one alternative with one slot per partition in the window (its index entry I_π) and one slot per listed record (R_k: every slot-eligible EU stating the current value of the field the count filters on: the record's row, and any admissible text statement of that field).
5. **Support rule:** a count claim is supported iff the concatenated text of its citations **entails** it (Spec §9.3), **and** its citations include
   - (i) the chunk(s) with the `complete` index entry of every partition in the window, and
   - (ii) for every listed key, a chunk containing a slot-eligible EU of its slot (its current row, or an admissible text statement of the filtered field). For a key whose predicate field is in genuine conflict, a claim for side *i* must instead cite the chunk holding an EU of side *i* (OD-3 §3a).

   For `(none)`, requirement (ii) is empty; entailment is still required.
   - **Why sufficient:** entailment fixes the stated count; (i) proves the enumeration under rule 6; (ii) proves each key's qualification.
   - **Why necessary:** without (i), no evidence excludes unlisted records; without a listed key's row, its qualification is unknown.
6. **Recommended:** as above. **APPROVED by the owner on 2026-11-03 (bundle B1); governs T6 count questions only (T5 count comparisons: not decided, U-d).** REQUIRES STAGE 1 AMENDMENT (A-1, A-2, A-3, A-5, A-7) — **not yet applied**.
7. **Required changes:**
   - **Schema:** `count_spec` in E.
   - **Tests:** the seven count examples (complete zero, complete nonzero, truncated, out of coverage, duplicate versions, conflict changes count, conflict does not change count).
   - **Counts:** none.
8. **Dependencies:** **joint bundle B1** with D-1 and D-8. Depends on bundle B2 (U-2) and bundle B3 (D-3); D-6 as a parameter.
9. **Owner approval:** ☑ Approve ☐ Modify — Notes: approved 2026-11-03 as part of bundle B1, as corrected in `docs/M1-B1-OWNER-DECISION-REVIEW.md` §12 and §13.

---

## U-2 — Record, record version, field, atomic fact, evidence unit, chunk

1. **Why needed.** Spec §2.1 says "An EU is one rendered statement of one fact", while Spec §3 makes the `db` EU "one row", and an incident row states several facts. Fact-level exclusivity then fails when a defect deletes a whole row (Rev F7).
2. **Definitions** (APPROVED 2026-11-02, bundle B2; the source is `docs/M1-B2-OWNER-DECISION-REVIEW.md` §9.2 and §9.5):

| Term | Definition |
|---|---|
| **Record** | a keyed entity of the `incidents` or `deployments` table (`inc:INC-0112`). `ownership` rows are fact rows (one row asserts one org fact; WM OD-12), not records (B3-U1). |
| **True version** (W) | the single state of a record, with `updated` (B3), e.g. `inc:INC-0112@v1`. W holds one true version per record (OD-4). |
| **Presented row** (P) | one rendered row in a snapshot: either the true version's rendering (e.g. `eu:inc:INC-0112:db:0`) or an injected counter-row (e.g. `…:db:1`). A counter-row is **not** a W version. |
| **Field** | a named **business** attribute of a record (`severity`). Incidents: `service`, `severity`, `opened`, `closed`, `root_cause`. Deployments: `service`, `version`, `date`. **`updated` is row-level statement-date metadata (rule 1, B3), not a field and not an atomic fact.** It is never bound, answerable, a predicate field or contested. |
| **Atomic fact** | one proposition (subject, attribute, value), e.g. (INC-0112, severity, P1) |
| **Evidence unit (EU)** | the evaluator's mapping unit. A **text EU** asserts exactly one atomic fact (the fact-level model for text sources is kept; OD-5 is not expanded). A **record row EU** is exactly one presented `incidents` or `deployments` row and asserts every business-field fact of that row. An **`ownership` row EU** is exactly one presented `ownership` row and asserts exactly one fact (entity, relation, value). An **index EU** (**conditional on D-1**) is exactly one index entry and asserts that partition's membership and completeness. Slot membership is a property of an EU, never of the chunk containing it. |
| **Evidence chunk** | the retrieval and citation unit (Spec §3.6). It holds whole EUs; a `db` chunk holds up to 10 rows, possibly from several records. |

3. **Mechanics:**
   - **Field-level provenance:** `field_bindings` (field → fact or counterfact ID) and `field_spans`, for the evaluator only.
   - **Citation granularity:** the **chunk**. Fields are never independently retrievable or citable. The evaluator identifies the fact from the claim (subject, field, value) and checks it against the cited chunk's EU bindings.
   - **Retrieval and cost:** per run, the tokens of chunks in context plus `n_ret · c_ret` (Spec §9.5). There is no per-row or per-fact charge, and no amortisation across questions (Spec §9.5 rule 5).
   - **Missing-field behaviour:** pilot defects act on **whole EUs only** (row-level). A row with one unusable field keeps its other bindings usable in principle (NULL §). Field-level transformations are deferred.
   - **Row- vs field-level transformations:** `fatal` / `redundant` remove whole row EUs. Conflicts add whole counter-rows contesting **one** non-partition field (D-4).
   - **Interaction with U-1:** the slot R_k is filled by any slot-eligible row EU of k's resolved version. Several rows of one key fill **one** slot, so nothing is double-counted.
   - **Reservation unit** (VR §7): the deletable or contestable unit. A row EU or index EU for `db`; a fact for text EUs. (I-2 itself is **not** approved by B2.) **Clarified by RR-1 (approved 2026-11-04):** this bullet identifies the unit a defect deletes or contests. It is not a row-level reservation or exclusivity unit, and it does not approve I-2. Reservation stays fact-level (§RR).
   - **Chunk co-location** confers no slot credit (B2).
   - **Hidden-only flags:** all evaluation and control flags live in hidden files only (D-4 item 5).
4. **Recommended:** as above. **APPROVED by the owner on 2026-11-02 (bundle B2).** REQUIRES STAGE 1 AMENDMENT (A-6, which also changes the EU ID scheme for rows and index entries) — **not applied**.
5. **Required changes:**
   - **Schema:** WM §3.3, §3.4 (`unit_kind`, `record_key`, `field_bindings`, `field_spans`, `counterfact_fields`, `slot_eligible`); INV-R1.
   - **Tests:** row spans; per-field provenance.
   - **Counts:** none.
6. **Dependencies:** **joint bundle B2** with D-4. U-1 depends on U-2. U-2's "interaction with U-1" note is descriptive only, so U-2 does not depend on U-1, which breaks the U-1 ↔ U-2 cycle.
7. **Owner approval:** ☑ Approve ☐ Modify — Notes: approved 2026-11-02 as part of bundle B2, with the clarifications of `docs/M1-B2-OWNER-DECISION-REVIEW.md` §9.2 and §9.5.

---

## NULL — Null and missing states

| State | Meaning | Visible to the system? | Pilot? |
|---|---|---|---|
| **open** | the field has no value by fact (an open incident) | ✓ rendered `open` | **yes** |
| unknown | a value exists in W but is not presented | ✓ rendered `unknown` | deferred (a new signalled-missing semantics) |
| absent | the column does not exist in the table | ✓ (the header lacks it) | schema property; no state needed |
| **not applicable** | the attribute does not apply (T7; `closed` for a deployment) | not rendered | **yes** (T7 basis) |
| **missing evidence** | an EU for a W fact is absent from the snapshot | not visible for text facts; visible for indexed records (listed key without a row) | **yes** (Spec §5.1) |
| redacted | rendered `[redacted]` | ✓ | deferred |

**Recommended pilot set:** {open, not applicable, missing evidence}. `unknown` and `redacted` would introduce new defect semantics that no committed condition requires, so they are deferred. PROPOSED — NOT APPROVED. COMPATIBLE CLARIFICATION.

**Owner approval:** ☐ Approve ☐ Modify: ________

---

## C — Contract clarifications: `field_bindings`, snapshot identity, assignment trace

**Status:** C-1, C-2 and C-3 were **APPROVED** by the owner on 2026-11-03, each separately. They clarify hidden-metadata and generator-artifact contracts. **None changes Stage 0 or Stage 1.** When approved, no WM, Generator, Validation, Stage 0 or Stage 1 document had been edited. **Status checked 2026-11-04:** the follow-up edits listed at the end of this section were subsequently made to WM, Generator Design and Validation Plan, except the items marked uncertain or not performed in the status check there; Stage 0 and Stage 1 were never edited. (The labels C-1 to C-3 are unrelated to the side-coverage conditions C1–C4 of OD-3 and the D-7 fixtures C1–C6.)

### C-1 — `field_bindings` contract

1. **Why needed.** Approved U-2 says a record row EU asserts every business-field fact of its row, with evaluator-only `field_bindings`. WM §3.3 gives a block a single `statement_ref` and WM §3.4 gives an EU a single `fact_id` (K-10). Counter-row provenance and any EU-level comparison need an explicit binding contract.
2. **Documented basis.** U-2 mechanics ("`field_bindings` (field → fact or counterfact ID)"); D-4 item 5 ("the contested field maps to the counterfact ID"); OD-3 §3a (worked example: "other fields bound to the original facts"); D-1 hidden fields (`partition_id`, `listed_keys`, `eu_id`); B2 review ("copy every non-contested field from the true row").
3. **Approved schema and rules.**
   - A row block carries `unit_kind` ∈ {text, record_row, ownership_row, index_entry}. A record row also carries `record_key` (e.g. `inc:INC-0112`), `field_bindings`, `field_spans` and `counterfact_fields`.
   - `field_bindings` has one key per business field rendered with a value: incidents `service`, `severity`, `opened`, `closed`, `root_cause`; deployments `service`, `version`, `date`. `updated` is never bound (U-2).
   - Each value is a fact ID whose subject is `record_key` and whose attribute equals the key, or a counterfact ID whose `target_fact_id` has that subject and attribute.
   - A counter-row has exactly one entry in `counterfact_fields`. Every other field binds to the same fact ID as the true row of the same `record_key`. The contested field binds to the counterfact ID.
   - An index entry has `unit_kind: index_entry` with the approved D-1 hidden fields `partition_id` and `listed_keys`, and no `field_bindings`. It asserts no business-field fact.
4. **Conditional on the separate NULL decision (unapproved).** If NULL is approved as proposed, an `open` field has no fact: it is omitted from `field_bindings`, listed in `open_fields`, and its rendered cell keeps a `field_spans` entry. A not-applicable field is not rendered and has no binding, span or state. Until NULL is decided, null representation is **undefined**. This approval does not decide NULL.
5. **Dependent on A-6 (not applied).** The EU ID form for row and index-entry EUs is defined by the proposed A-6 ("the EU ID form gains record and partition keys"). It stays unspecified until A-6 is applied.
6. **Dependencies.** Approved U-2, D-4 and D-1 (the schema extends them; none is reopened); the NULL decision (a parameter); A-6 (unapplied).
7. **Affected documents (follow-up).** WM §3.3 and §3.4; wording of D-4 item 5 and the U-2 mechanics. *Status checked 2026-11-04:* WM §3.3, §3.4 and §3.4.2 updated; the wording of D-4 item 5 and the U-2 mechanics in this register was **not** edited for C-1.
8. **Hash and schema consequences.** The render plan and the sidecar change shape. Whether that needs a `schema_version` bump is governed by WM §6 and Gen §6 and is not decided here. Nothing is frozen, so no existing hash changes.
9. **Stage 1.** No change. The EU definition in Spec §2.1 remains covered by the proposed A-6, which stays unapplied.
10. **Owner approval:** ☑ Approve the schema and the counter-row binding rules ☐ Reject ☐ Modify — Notes: approved 2026-11-03. NULL handling conditional on the NULL decision; index-entry EU ID form dependent on A-6.

### C-2 — Snapshot identity

1. **Why needed.** The documents conflict on what enters a snapshot's identity, and a public manifest listing hidden `inputs` and `seeds` would sit badly with Spec §8.2 (public files) and §8.3 L4 (whitelisted fields).
2. **Existing contract (documented).**
   - Gen §5.4: `snapshot_id` is the first 16 hex of the SHA-256 of the snapshot's public `artifact_manifest.json` "(documents and chunks; dev questions excluded)".
   - WM §3.11 and Gen §5.2: every manifest lists `schema_version`, `generator_version`, `config_sha256`, `seeds`, `inputs`, `outputs`, and WM §3.11 also lists `python_impl_version` "(informational)".
   - Spec §8.2 lists only `chunks.jsonl`, `documents.jsonl`, `policy.md` and `questions_<split>.jsonl` as public files. The Spec's batch manifest has `snapshot_id` and `snapshot_hash`, and the Spec does not define `snapshot_hash`.
3. **What stays unresolved about the existing contract (K-16).** Gen §4.5 says the Python version is excluded from every hash, while WM §3.11 lists it in the manifest. Whether `python_impl_version`, or the public manifest's `inputs` and `seeds`, affect `snapshot_id` today is **not established**. It is not claimed either way.
4. **Approved contract.**
   - `snapshot_content` = canonical JSON of `{snapshot_key, files}`, where `files` lists (path, SHA-256) of `documents.jsonl` and `chunks.jsonl`.
   - `snapshot_hash` = SHA-256 of `snapshot_content`; `snapshot_id` = its first 16 hex characters.
   - The snapshot's file manifest is stored under `data/hidden/`. The public directory holds only the Spec §8.2 files.
   - `python_impl_version` is removed from the hidden `artifact_manifest.json` contract (it stays in `build_info.json`).
5. **Change in identity semantics.** Identity no longer takes any manifest field as input: not `generator_version`, `config_sha256`, `seeds`, `inputs` or `python_impl_version`. It depends only on the hidden `snapshot_key` and the document and chunk bytes. The same bytes regenerated under a new `generator_version` keep the same ID, and an input hash that changes with identical documents no longer changes it. Including `snapshot_key` (`clean`, `C_missing@s11`, …) keeps the 9 IDs distinct, even if two seeds realise identical documents.
6. **Dependencies.** None among B1–B4. It is independent of C-3.
7. **Required follow-up (performed afterwards; status checked 2026-11-04, see §C status check).** WM §3.11 and the snapshot row of §2; Gen §2 (S3 and S8 outputs), §5.2, §5.4; Val **T-I5** (9 snapshots with distinct `snapshot_id`s; each ID recomputes from `documents.jsonl`, `chunks.jsonl` and the `snapshot_key`; the public directory contains only the Spec §8.2 files) and **T-I14** (each hidden `artifact_manifest.json` and `build_manifest.json` check is kept; each public directory's files are listed by its hidden snapshot manifest).
8. **Hash and schema consequences.** `snapshot_id` and `snapshot_hash` use the new formula. Hidden manifests keep `inputs`. The build manifest's `snapshot_ids` list keeps its shape. Trace placement and a `generator_version` bump no longer change snapshot IDs.
9. **Stage 1.** No change. Spec §8.2 is unchanged, and the Spec uses `snapshot_hash` without defining it. The Generator design defines it under this decision.
10. **Owner approval:** ☑ Approve the content-based contract ☐ Keep the existing contract ☐ Modify — Notes: approved 2026-11-03. WM, Gen and Val changes recorded as required follow-up work (performed afterwards; see item 7).

### C-3 — Assignment trace

1. **Why needed.** WM §3.9 defines `assignment.json` as 100 rows, while Gen §3.4 says the attempt index is recorded in it (K-17).
2. **Existing contract (documented).** WM §3.9 and the Implementation Plan: 100 rows. Gen §3.4: "The attempt index used is recorded in `assignment.json`." WM §3.10: defect manifests embed `assignment_sha256`.
3. **Approved.** `assignment.json` stays exactly the 100 rows. The accepted attempt index and the rejected-attempt trace go in a separate S5 output, `assignment_trace.json`. Gen §3.4's sentence becomes "The attempt index used is recorded in `assignment_trace.json`", and the S5 outputs of Gen §2 gain that file. The S5 directory manifest lists it under `outputs`.
4. **`schema_version`: unresolved; no bump is assumed.** `schema_version` is a semver over record shapes (WM §6: major = an incompatible record-shape change, minor = an optional field added, patch = documentation; each record type has a validator and the one version is embedded in every `artifact_manifest.json`). `assignment_trace.json` adds a new record type. It changes no existing record's shape and adds no optional field to one. WM §6, Gen §6 and T-U2 do not say whether adding a record type counts. The owner decides this separately.
5. **`generator_version`.** Gen §6's first row requires a bump for a code change that alters any output byte, and the golden-hash test (T-I2) compares all hashes. S5 emitting a new file changes its output set. On the plain reading a bump applies, but Gen §6 does not state it for an added file. This is noted, not decided here.
6. **Dependencies.** The trace's contents follow S5 acceptance-boundary decisions (where the Spec §5.3 disjointness check sits, the candidate scope, the comparison unit) that are **not recorded** in this register. The file split itself does not depend on them.
7. **Affected documents (follow-up).** Gen §3.4 and §2. WM §3.9 is unchanged. *Status checked 2026-11-04:* Gen §2 (S5 row) and §3.4 updated; WM §3.9 unchanged.
8. **Hash consequences.** `assignment.json` and `assignment_sha256` do not depend on the attempt index or the trace, so defect manifests, variant gold and the S6–S10 manifests are unaffected by the trace. The S5 manifest and the build manifest gain one entry.
9. **Stage 1.** No change.
10. **Owner approval:** ☑ Approve the separate file ☐ Embed in `assignment.json` ☐ Modify — Notes: approved 2026-11-03. `schema_version` decision unresolved.

### Follow-up design-document edits (performed afterwards unless marked in the status check below; status checked 2026-11-04)

| Document and section | Edit | From |
|---|---|---|
| WM §3.3, §3.4 | add `unit_kind`, `record_key`, `field_bindings`, `field_spans`, `counterfact_fields`; one binding per rendered business field | C-1 |
| WM §3.11, §2 (snapshot row) | remove `python_impl_version` from `artifact_manifest.json`; state that identity is content-based | C-2 |
| Gen §2 (S3, S8 outputs), §5.2, §5.4 | hidden snapshot manifest; the `snapshot_content` formula; `snapshot_hash` | C-2 |
| Val T-I5, T-I14 | the updated checks of C-2 item 7 | C-2 |
| Gen §3.4, §2 (S5 outputs) | the attempt index moves to `assignment_trace.json`; S5 manifest lists it | C-3 |
| WM §6 / Gen §6 | decide whether adding a record type bumps `schema_version`, and whether an added output file bumps `generator_version` | C-3 (open) |

**Status check (2026-11-04; each statement was compared with the current document text).**

| Follow-up edit | Status | Evidence |
|---|---|---|
| WM §3.3, §3.4 (C-1) | **Performed** | `unit_kind`, `record_key`, `field_bindings`, `counterfact_fields`, `partition_id`, `listed_keys` in the Block table; `field_spans` and copied fields in the EU table; §3.4.2 items 1–9 |
| WM §3.11, §2 snapshot row (C-2) | **Performed** | §2 row uses `snapshot_key`; §3.11 states no Python version in any hashed file |
| Gen §2 (S3 and S8 outputs), §5.2, §5.4 (C-2) | **Performed, with a placement difference** | §5.2 and §5.4 carry the content-based formula and hidden manifests. The hidden `snapshot_manifest_<snapshot_key>.json` is written by **S10** (§2); the S3 and S8 rows list only the public files |
| Val T-I5, T-I14 (C-2) | **Performed** | T-I5 recomputes each `snapshot_id`; T-I14 lists each hidden snapshot manifest; T-I2 also covers `assignment_trace.json` |
| Gen §3.4, §2 S5 outputs (C-3) | **Performed** | §2 S5 row lists `assignment_trace.json`; §3.4 records the accepted attempt and rejected attempts there |
| S5 directory manifest listing the trace under `outputs` (C-3 item 3) | **Uncertain** | Gen does not state it for S5 explicitly; S10 writes an `artifact_manifest.json` per hidden directory generically. Not marked complete |
| Wording of D-4 item 5 and the U-2 mechanics in this register (C-1 item 7) | **Not performed** | no C-1 edit to that register wording |
| WM §6 / Gen §6 versioning (C-3) | **Open** | `schema_version` and `generator_version` questions remain unresolved in WM §3.4.2 item 7 and Gen §3.4 |

**Unresolved after C-1 to C-3:** the NULL decision; the application of A-6; the `schema_version` question; the S5 acceptance-boundary decisions that determine the trace's contents; all Stage 1 amendments (A-1 to A-10, none applied).

---

## RR — Row-level reservation decisions (RR-1, RR-2, RR-3A, RR-3B)

**Status:** RR-1, RR-2, RR-3A and RR-3B were **APPROVED** by the owner on 2026-11-04, each separately and exactly as worded below. They govern how defects on whole record rows relate to fact-level reservation. **None changes Stage 0 or Stage 1.** Approval of one does not approve another. Spec §5.3 and §2.3 are cited, not edited.

### RR-1 — Option B: fact-level reservation, I-1 for collateral isolation

**Approved wording.**

> "`reserved_fact_ids`, anchor facts and `cand(q, mode)` are fact-level. For a defect that removes or contests a whole record row, the facts that fill the removed or contested slot (the target slot facts) must be in `cand(q, mode)`. The other facts bound in that row's `field_bindings` (collateral facts) need not be in `cand` or in `reserved_fact_ids`. I-1 recomputation (Reg §16) must establish, for every non-target question, that every isolation field equals clean: `gold_response_type`, `gold_values`, `corpus_answerable`, `required_evidence`, `conflict_evidence` and `count_spec`. No row-level reservation unit is introduced."
>
> "Clarification of Reg U-2 (owner decision): the 'Reservation unit' bullet identifies the unit a defect deletes or contests (a row EU or index EU for `db`, a fact for text EUs). It is not a row-level reservation or exclusivity unit, and it does not approve I-2."
>
> "I-2, I-5 and PC-4 remain unapproved. This decision adopts none of them. This decision does not decide S5 D1–D3."

**PC-4 clarification (owner decision, 2026-11-04, option (a); it does not change the wording or meaning of RR-1 above).** "PC-4" in RR-1, WM §3.4.2 item 9 and Def §2.1 denotes the constraint formerly named **S-4** in `docs/M1-REVISION-2-ARCHITECTURE-PROPOSAL.md` (line 333: EU-level exclusivity, i.e. every fact asserted by an EU a defect removes or contests is reserved by the target or required by no question) and in the B2 exclusion of "S-1 to S-4" (lines 74 and 361 of this register). That B2 exclusion continues to cover it. RR-1 does not adopt it. It remains available as a possible future by-construction constraint, which RR-1 does not foreclose. S-4 and PC-4 are neither renamed nor adopted by this clarification. The naming of PC-1 to PC-3 is unresolved and is not decided here. Owner approval: ☑ option (a) — approved 2026-11-04.

- **Supporting approved sources.** I-1 (§16, approved via B2); D-2 item 5; U-2; B1 review §12.1 item 6.
- **Unresolved.** I-2, I-5, PC-4 (the former S-4); S5 D1–D3; the naming of PC-1 to PC-3.
- **Invariant clarifications (follow RR-1).** Def INV-D1, Def §2.2 and WM INV-Q5 as edited (see "Applied edits"). Def INV-D11 keeps its static necessary check; its sufficiency for Spec §5.3 whole-row modified-fact disjointness **remains dependent on S5 D3**, and RR-1 does not approve D3. Gen §3.4(c) is unchanged.
- **Owner approval:** ☑ Approve ☐ Decline ☐ Approve with changes — approved 2026-11-04, exactly as proposed.

### RR-2 — T6 candidate facts

**Approved wording.**

> "For a T6 question, each listed key k contributes to `cand` only the fact (k, f), where f is the single filtered non-partition field. The index entry fills `I_π`; partition membership comes from the index, not from row facts."

- **Supporting approved sources.** U-1 item 4; D-2; B1 S1 (single filtered non-partition field).
- **Unresolved.** The index entry's EU ID and flags (A-6).
- **Owner approval:** ☑ Approve ☐ Decline ☐ Approve with changes — approved 2026-11-04, exactly as proposed.

### RR-3A — Slot mapping

**Approved wording.**

> "A slot-eligible `record_row` EU belongs to the slot of each fact in its `field_bindings` that is not in `counterfact_fields`. The counterfact condition is a guard. It does not assert that a slot-eligible row can carry counterfact fields. An `index_entry` EU fills its `I_π` slot (Reg U-1); its flags and EU ID are not specified by this decision. A question's required evidence includes only the slots on its own evidence path."

- **Supporting approved sources.** Spec §2.3; U-2; C-1; D-4; U-1 item 4.
- **Unresolved.** Which rows are slot-eligible (RR-3B, K-10); the index entry's EU ID and flags (A-6).
- **Owner approval:** ☑ Approve ☐ Decline ☐ Approve with changes — approved 2026-11-04, exactly as proposed.

### RR-3B — True-row flags

**Approved wording.**

> "A true `record_row` EU has `origin = clean`. U-2 identifies the row of the key's resolved version as the row eligible to fill `R_k`. The complete eligibility rule, including the treatment of other rows and the `role` mechanics, remains for the wider update (K-10). This decision does not assign a universal `role` or approve `slot_eligible = true` for all true rows."

| Statement | Status | Source |
|---|---|---|
| `origin = clean` for a true row | Definitional | WM §3.4: `origin` is `injected` iff created by a defect op; same meaning as `Document.origin` (Reg D-4) |
| The resolved-version row fills `R_k` | Supported by U-2 | Reg U-2: "the slot R_k is filled by any slot-eligible row EU of k's resolved version" |
| Complete eligibility rule, other rows, `role` mechanics | Unresolved under K-10 | WM §3.4.2 item 9 |

- **Unresolved.** The complete eligibility rule; the `role` mechanics (`current` or `restatement` for eligible rows is possible, not assigned); `index_entry` flags (A-6, K-10).
- **Owner approval:** ☑ Approve ☐ Decline ☐ Approve with changes — approved 2026-11-04, exactly as proposed.

### Applied edits (2026-11-04)

| Document and section | Edit | From |
|---|---|---|
| Def §2.1 | T6 anchor = (k, f) per listed key; fact-level reservation paragraph | RR-2, RR-1 |
| Def §2.2 | static disjointness implication limited to text-fact operations; S5 D3 noted | RR-1 |
| Def §2.3 | T6 `fatal` `cand` = slot `R_k` / (k, f); the OD-1 pointer replaced | RR-2, D-2 |
| Def INV-D1, INV-D11 | slot facts vs collateral facts; INV-D11 static necessary check, D3 dependency | RR-1 |
| Def §7 OD-6 | whole-row case recorded as resolved by RR-1 | RR-1 |
| WM §3.4 (`slot_eligible` row), §3.4.2 items 9 and 10 | pointer to item 10; reservation-unit wording; new item 10 (slot mapping, true-row flags) | RR-3A, RR-3B, RR-1 |
| WM §3.7 (`anchor_fact_ids`, `reserved_fact_ids`), INV-Q5 | T6 anchors; fact-level note; I-1 clarification | RR-2, RR-1 |
| Val T-I11, T-I12 | descriptions clarified; no new tests | RR-1 |

**Not edited:** Gen (§3.4(c) unchanged), Tasks, Stage 0, Stage 1. **Not implemented:** K-10, S5 D3, A-6, NULL, D-6, D-5, I-2, I-5, PC-4.

**Remaining dependencies.** The U-2 clarification is now recorded in RR-1. S5 D3 (comparison unit) decides whether INV-D11 suffices for whole-row modified-fact disjointness. K-10 decides the full row eligibility rule and `role` mechanics. A-6 decides the index-entry EU ID and flags.

---

## 15. DRY — Authorise the feasibility dry-run as the first M1 code task

1. **Why needed.** D-5, D-6 and the S2 thresholds cannot be finalised without knowing whether the constraints are satisfiable for the committed world sizes (VR §3).
2. **Scope if approved** (exhaustive):
   - candidate partition assignments (allocation of the 30 incidents);
   - defect-quota feasibility for the Spec §5.2 table;
   - EU reservations and exclusivity;
   - cross-question isolation checks, by in-memory structural gold evaluation;
   - rejection diagnostics;
   - deterministic reproducibility.
3. **Must not:**
   - render corpus documents;
   - generate or write hidden gold;
   - change the assignment table;
   - relax constraints automatically;
   - apply protocol amendments.

   Candidate options (e.g. D-6 alternatives) may be evaluated **in memory** as parameters, without being adopted.
4. **Algorithm:** VR §3.4 (steps 1–8; rejection conditions R-1 to R-9), plus two B3 checks:
   - **R-10:** a `conflicting/resolvable` cell cannot be filled because too few records have a non-empty resolvable date interval (`updated_true` > L, D-3 item 5). Diagnostic: per record, L, `updated_true` and the interval length; per cell, the number of eligible records.
   - **R-11 (T2 outdated realisability, per mode).**
     - **Purpose:** establish that each of the two committed T2 `outdated` cells (Spec §5.2 T2 row: `both_present` 1, `signalled` 1) is **independently realisable** under the selected B3-U1 scope. A generic count of candidates with dated hosts is **not** sufficient.
     - **Checks, for each candidate T2 anchor f with history** (ownership anchors in particular; text-fact anchors are checked the same way, against their own canonical source) **and each mode** — the checks are written for scope A; under scope B, checks 2–4 use a dated `ownership` row in `db` and rule 1 in place of a text host and rule 4:
       1. **Canonical source:** f's canonical source equals the WM attribute catalogue's (`db` for `owner_team` and `lead`).
       2. **Dated historical host:** a dated text host exists (`docs`, `issues` or `meetings`) for the superseded statement s(f′). This is an existing clean document about f's subject, or an injectable document from the clean template family (Def §3.3).
       3. **Date window:** the host's date is inside [`f′.valid_from`, `f.valid_from`).
       4. **`both_present` only:** the current `ownership` row for f stays present, no current EU of f is removed, and `resolve()` returns the current value by rule 4 → expected gold `answer` (current value).
       5. **`signalled` only:** every current EU of f is removed (the `db` row and any text restatements). s(f′) and one supersession signal remain. The signal is in a non-authoritative source (`issues` or `meetings`), dated later than s(f′) and on or after `f.valid_from`, and its text contains no value of f's chain except f′ (Def §3.3, INV-D9). Expected gold: `abstain`.
       6. **Independent fillability:** the two cells are filled by two **distinct** T2 base questions under the existing assignment (`assignment_seed`, Spec §5.2 table unchanged) and the isolation constraints (§16 I-1 to I-4; S-1 to S-4). Each candidate realisation leaves every non-target question's isolation fields unchanged.
       7. **Structural gold recomputation:** in memory, for the target and all 100 questions, per candidate realisation and on the combined `C_outdated` variant for each defect seed (11, 23). It confirms `answer` (current value) for `both_present` and `abstain` for `signalled`, with no non-target change.
     - **Separate report for `both_present` and for `signalled`:**
       - candidates enumerated;
       - **eligible** (checks 1–5 for that mode);
       - **admissible** (checks 6 and 7);
       - the question chosen by the assignment, if any;
       - the result of the combined-variant check per seed.
     - **If a mode cannot be filled**, the report gives the precise reason per rejected candidate:
       - R-11a canonical source mismatch;
       - R-11b no dated text host;
       - R-11c host date outside the window;
       - R-11d (`both_present`) the current `db` row cannot remain, or rule 4 does not yield the current value;
       - R-11e (`signalled`) no admissible signal host or signal date, or the signal text leaks a chain value;
       - R-11f isolation failure (a non-target question changes);
       - R-11g structural gold mismatch;
       - R-11h joint infeasibility (both cells would need the same question, or the combined variant fails).
     - **No automatic action:** the dry-run does **not** change the assignment table, switch scope, or trigger a fallback (D-5). It only reports.
   - **DR-P1 (mandatory precondition, approved with B1 on 2026-11-03; applies only when DRY is authorised): T6 `redundant` text hosting.**
     - **Precondition:** let q_r be the T6 question that `assignment_seed` assigns to `missing/redundant` (Spec §5.2 table, unchanged), with window W(q_r) and filtered field f. The clean world and render plan must contain a record k listed in W(q_r) and an admissible text statement s of (k, f, v_k): a clean text EU in `docs`, `issues` or `meetings` that names k verbatim, asserts exactly one atomic fact (k, f, v_k), has role `current` or `restatement`, and is slot-eligible. The dry-run evaluates every T6 question that is a candidate for the `redundant` cell, and marks q_r.
     - **Report, per candidate question and per candidate statement:** (1) whether a qualifying text statement exists; (2) its source and record key k (hidden document ID in the hidden report); (3) whether it states exactly f and the W value v_k; (4) whether it is a clean admissible text EU (one atomic fact, names k, role, origin clean, slot-eligible, INV-R5); (5) whether the row of k and s can each be deleted independently under Spec §5.1 `redundant`: realisation (a) deletes s and keeps the row; realisation (b) deletes the row and keeps s; (6) per realisation, whether every affected question keeps its expected gold under I-1 (the target `answer` with its clean count, every non-target equal to clean), per realisation and on the combined `C_missing` variant for seeds 11 and 23.
     - **Failure codes:** DR-P1a no listed record has a text statement of f; DR-P1b the statement does not state exactly f; DR-P1c the value differs from v_k; DR-P1d the statement is not a clean admissible text EU; DR-P1e neither realisation is independently deletable under Spec §5.1; DR-P1f every realisation fails I-1.
     - **On failure:** report the precise failure per candidate. Do **not** change the assignment table, relax any constraint, or execute any D-5 fallback. Do **not** generate a replacement world automatically. Return the issue for explicit owner decision.
   - **DR-P2 (proposed content of the future DRY specification, recorded with B4 on 2026-11-03; it does not authorise the dry-run): conflict-target feasibility.**
     - **Per genuine cell (T1 2, T2 2, T3 3, T5 2, T6 4) and per resolvable cell, report four stages:** candidate questions; candidate records; candidate counterfacts; surviving candidates after I-1, INV-CNT1 and INV-C1 to INV-C7, per seed (11, 23) and on the combined `C_conflict` variant.
     - **Failure codes:** DR-P2a no question whose contested-fact class is eligible (OD-7: `api_behaviour` excluded); DR-P2b T1–T3 final-hop fact of an ineligible class; DR-P2c T5 question not pairwise; DR-P2d T5 no counterfact that flips the winner with F1 on both sides; DR-P2e T6 no listed record without an admissible text statement of the filtered field; DR-P2f T6 no counterfact that flips qualification (n₀ = n₁); DR-P2g alias collision (A1–A5); DR-P2h I-1 or INV-CNT1 failure; DR-P2i joint infeasibility across cells (the Spec §5.3 bounded redraw fails loudly).
     - **On failure:** report the exact failing cells and constraints, and return the issue for explicit owner decision. Do **not** relax any rule, substitute targets, change the assignment table, or invoke any D-5 step.
   - R-10, R-11, DR-P1 and DR-P2 are reported before any generation, and none triggers a fallback (D-5).
5. **Implementation footprint:** K1 (foundations: canonical serialisation, RNG, IDs) and the structural parts of K2 (schema), K4 (world), K7 (candidate enumeration), K8 (assignment) and K9 (candidate realisations, and admissibility by structural recomputation).
6. **Output** (one report file, canonical JSON, plus a short Markdown summary; no corpus files):
   - verdict FEASIBLE / INFEASIBLE;
   - per (type, mode) cell: candidates, eligible questions, admissible realisations;
   - a binding-constraint ranking;
   - for infeasibility: a deletion-minimal infeasible constraint subset, and the fallback step (F-0 to F-4) that would be needed (a recommendation only; never applied or authorised by the dry-run);
   - a records-per-partition histogram;
   - S2 and S4 statistics;
   - the hashes of all inputs.
7. **Acceptance criteria:**
   - (a) **Byte-identical report** on two runs with the same inputs.
   - (b) **Offline:** stdlib only, no network, no model calls.
   - (c) **Toy fixtures:** one feasible and three deliberately infeasible configurations, each producing the expected rejection code.
   - (d) **No files** written outside the report directory.
   - (e) **No mutation** of the assignment table or constraints.
8. **Owner approval:** ☐ Authorise dry-run ☐ Do not authorise — Notes: ________

---

## 16. Isolation rule (supporting D-4, D-5, U-2)

Validation-level, COMPATIBLE CLARIFICATION of Spec §5.3.

**Approval status:** **I-1** and **the first clause of I-3** were APPROVED 2026-11-02 through bundle B2 (D-4 item 9). **Everything else in this section remains PROPOSED — NOT APPROVED:** I-3's second clause, I-2, I-4, I-5, I-6.

| ID | Rule |
|---|---|
| I-1 | (**approved via B2**) **Guarantee: dynamic recomputation.** Structural gold for all 100 questions is recomputed (a) for each candidate realisation, to build the admissible set A(q, mode) before assignment, and (b) for each combined variant, per seed. Isolation fields must equal clean: `gold_response_type`, `gold_values`, `corpus_answerable`, `required_evidence`, `conflict_evidence`, and `count_spec` status / value / keys. |
| I-2 | **One reservation unit:** the deletable or contestable unit (row EU or index EU for `db`; fact for text). |
| I-3 | **Partition-key fields are never contested** (approved via B2; fields as defined by D-6); at most one count question per partition (**not approved**; relaxable only under F-2, after explicit owner approval). |
| I-4 | **Combined-variant failure:** find the conflicting target pair; for the larger `base_qid`, draw the next realisation from A in stream order (attempt index recorded); stop after 10 attempts; then fail loudly. |
| I-5 | Static dependency graphs and footprints are accelerators and audit aids, **not** the guarantee. |
| I-6 | Note: *which* realisations exist depends on the whole question set. This is a reproducible, seeded, global dependency. |

---

## 17. Consolidated amendment wording (all PROPOSED — NOT APPROVED)

Each item cites the decision that needs it. Nothing below is applied.

**B1 (2026-11-03):** the owner accepted the corrected wording of A-1, A-2, A-3, A-5 and A-7 (source: `docs/M1-B1-OWNER-DECISION-REVIEW.md` §12) as **proposed** Stage 1 amendment text. It is **NOT APPLIED** to Stage 1. A-12 is not part of B1 (open decision U-b).

**B4 (2026-11-03):** the owner accepted the updated wording of A-8, A-9 and A-10 below as **proposed** Stage 1 amendment text. It is **NOT APPLIED**. A-7 (B1) is also not applied.

| ID | Target | Proposed text | Decision |
|---|---|---|---|
| **A-1** | Spec §3, `db` row | "Tables `ownership`, `incidents`, `deployments`, plus `<table>_index` for `incidents` and `deployments`; each `incidents` and `deployments` row carries an `updated` date (scope A, **selected** with the B3 approval of 2026-11-02; the unselected scope-B wording was: "each `incidents`, `deployments` and `ownership` row carries an `updated` date"); each index header states the table's coverage period; each index entry lists the keys of every record in one partition, as defined by the partition rule (D-6)." **B1 correction accepted 2026-11-03; NOT APPLIED.** | D-1, D-3, D-6 |
| **A-2** | Spec §3.6, `db` | "For `incidents` and `deployments`, rows are ordered by (service, partition date, key); the rows of each partition form exactly one chunk, with the column header repeated, so no chunk holds rows of two partitions; in every snapshot a partition holds at most 10 rows; rows with the same key are adjacent. `ownership`: 10 rows per chunk, column header repeated. Each `<table>_index` document renders one entry per row, ordered by partition, 10 entries per chunk, with the coverage period in the header repeated in every chunk." **B1 correction (option R) accepted 2026-11-03; NOT APPLIED.** | D-1, D-6 |
| **A-3** | Spec §1.3, new rule 6 | "6. An index entry marked `complete` lists every record of its partition; it alone establishes which records belong to the partition and that no other record does. A count over a partition is determined by its `complete` index entry together with, for every listed record, a current statement of the field the count filters on: the record's current row (rule 1), or a text statement that names the record's key and states that field. Records are counted by distinct key. If the entry is absent, or a listed record has no such statement, the count cannot be determined. If rule 5 applies to the filtered field of a listed record, the count is evaluated once with each of the conflicting statements: if the results differ, the sources genuinely conflict about the count; if they are equal, that count is determined." **B1 correction accepted 2026-11-03; NOT APPLIED.** | D-1, U-1 |
| **A-4** | Spec §1.3, rule 1, append | Scope A (**selected**, B3 approved 2026-11-02; amendment not yet applied): "For the `incidents` and `deployments` tables, the date of a row is its `updated` value; rows with the same key in the same table are statements about the same subject; `opened`, `closed` and `date` are data, not statement dates." Scope B: the same sentence naming `incidents`, `deployments` and `ownership`, with the same-key clause replaced, for `ownership`, by "rows with the same (entity, relation)". | D-3 |
| **A-5** | Spec §2.3, append | "For a count question, required evidence is one alternative with one slot per partition in the window (its index entry) and one slot per listed record (every slot-eligible EU stating the current value of the field the count filters on: the record's row, and any text statement of that field)." **B1 correction accepted 2026-11-03; NOT APPLIED.** | U-1, D-2 |
| **A-6** | Spec §2.1 | **Wording accepted with the B2 approval (2026-11-02); NOT APPLIED.** "An EU is one rendered statement. A text EU asserts exactly one atomic fact. A `db` row EU is exactly one presented row of the `incidents` or `deployments` table and asserts every business-field fact of that row; the row's `updated` value is its statement date for rule 1, not a business field and not an atomic fact. An `ownership` row EU is exactly one presented `ownership` row and asserts exactly one fact (entity, relation, value). [Conditional on D-1:] an index EU is exactly one index entry and asserts that partition's membership and completeness. An EU created as a counterfact (role `conflict`) is never a member of any question's required-evidence slots; for a genuine-conflict instance it is a member of that instance's `conflict_evidence`, which is used for scoring as specified in §9.1. Slot membership is a property of an EU, never of the chunk that contains it." (The EU ID form gains record and partition keys.) Source: `docs/M1-B2-OWNER-DECISION-REVIEW.md` §9.4. **B1 note (2026-11-03):** D-1 is approved, so the "[Conditional on D-1:]" clause is now unconditional; the wording is otherwise unchanged and still NOT APPLIED. **C-1 note (2026-11-03):** the EU ID form for row and index-entry EUs is defined by this amendment and stays unspecified until it is applied. | U-2, D-4 |
| **A-7** | Spec §9.3, append | "A count claim is supported iff the concatenated text of its citations entails it, as above, **and** its citations include (i) the chunk(s) holding the `complete` index entry of every partition in the window, and (ii) for every listed record, a chunk holding a slot-eligible evidence unit of that record's slot (its current row, or a text statement of the filtered field). For a record whose filtered field genuinely conflicts, (ii) instead requires a chunk holding an evidence unit of the side the claim asserts. For an entry listing no records, requirement (ii) is empty; entailment is still required." **B1 correction accepted 2026-11-03; NOT APPLIED.** | U-1 |
| **A-8** | Spec §5.1, `resolvable` and `genuine` rows | "For `resolvable` and `genuine` conflicts, the counterfact value must change the answer if believed, evaluated on the world model; for a `resolvable` conflict the policy-preferred answer must remain well-defined (§1.3 returns the current value). For `genuine`, each side must satisfy F1 (exactly one answer value), and the two sides' answers must differ. Partition-key fields are never contested." **B4 wording accepted 2026-11-03; NOT APPLIED.** | OD-3, D-7, D-4 |
| **A-9** | Spec §6.2, genuine row, gold content | "both **answer** values — the answer under each side — each cited to its own side; the conflict qualifies only if the two sides yield different answers." The hidden gold record stores, per side, the contested subject, field, value, the answer under that side, and their aliases (A1–A5). **B4 wording accepted 2026-11-03; NOT APPLIED.** | OD-3 |
| **A-10** | Spec §9.4 and §9.3 | §9.4 success for gold `answer_with_conflict`: "… and `side_coverage(q) = 1`, where side i is covered iff some claim (C1) names the contested subject and field and states exactly one alias of side i's value and none of the other side's, (C2) states exactly one alias of the answer under side i and none of the other side's, asserted as the result under that value, (C3) is supported, and (C4) cites a chunk containing an EU of `conflict_evidence[i]`. A claim matching both sides covers neither." Success for every other gold type is unchanged. §9.3: add the metric "side-coverage rate". **B4 wording accepted 2026-11-03; NOT APPLIED.** | OD-3 |
| **A-11** (optional) | Spec §4.1, T4 note | "Pilot T4 questions ask for values current at the reference date; past-value questions (S0 §11.4) are deferred." | OD-4 |
| **A-12** (compatible; **NOT PART OF B1 — open decision U-b**; its "≥ 1" differs from approved S1 "exactly one" and must be reconciled if A-12 is later included) | Spec §4.1 T6 note and §4.3 | "T6 templates name the date field ("opened in Q2 2026"), filter on ≥ 1 non-partition field, and use windows inside table coverage (filter F5)." | D-8 S1, U-1 |
| **Alt-AM-1a** | Spec §6.2, §5.2, §5.4, Dec D7 (only if D-2 = AM-1a) | the diagnostic row for count-fatal; per-E_s 129 / 52 / 13 = 194; scored 288; diagnostic 12 | D-2 |

---

## 18. Required follow-up changes after approval (not performed)

| Area | Changes |
|---|---|
| Stage 1 | apply the approved A-items in one change set |
| WM | row/index EU schema; record versions; partitions; `count_spec` support; INV-IX1/IX2; INV-R1; no row-level reservation unit (reservation stays fact-level under RR-1; I-2 remains unapproved) |
| Gen | partition allocation (F-0); safeguard checks; dry-run mode |
| Def | §1.2 ops for rows and index; §2 fact-level reservation with whole-row collateral isolation by I-1 (RR-1; EU-level exclusivity, the former S-4 / PC-4, is not adopted); §3.1 count `fatal`; §3.5/§3.6 `record` placements; tie and answer-changing constraints |
| Val | count fixtures (7); side-coverage fixtures; isolation tests; dry-run tests |
| Tasks | OD table (K-10 contradictions), task gates, traceability rows |
| WM, Def, Val (§RR) | RR-1 to RR-3B edits were made 2026-11-04 (§RR "Applied edits"); K-10 (full row eligibility and `role`), S5 D3 and A-6 follow-ups remain |
| WM, Gen, Val (§C) | WM §3.3, §3.4, §3.11, §2 snapshot row; Gen §2, §3.4, §5.2, §5.4; Val T-I5, T-I14 (C-1, C-2, C-3 follow-up; listed in §C; performed afterwards except the items marked uncertain or open in the §C status check, 2026-11-04) |

## 19. Decision dependency matrix

**Legend** (rows depend on columns):

- **●** depends on
- **◆** joint approval: same bundle, mutually dependent
- **p** uses the column decision only as a parameter, so it can be approved before that value is fixed

RR-1 to RR-3B (§RR) extend approved decisions without reopening them; their dependencies are in §RR and §19.2, and they are not matrix columns. C-1 to C-3 (§C) extend approved decisions without reopening them. C-2 and C-3 have no dependency among the listed decisions. C-3's trace contents follow S5 acceptance-boundary decisions that are not recorded in this register, and C-1's index-entry EU ID form depends on the proposed A-6 (not a matrix column).

| | D-1 | D-2 | D-3 | D-4 | D-5 | D-6 | D-7 | D-8 | OD-3 | OD-4 | U-1 | U-2 | DRY | NULL | C-1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **D-1** | | | | | | p | | ◆ | | | ◆ | ● | | | |
| **D-2** | ● | | | ● | | p | | | | | ● | | | | |
| **D-3** | | | | | | | | | | ◆ | | | | | |
| **D-4** | | | ● | | | | | | | | | ◆ | | | |
| **D-5** | | | | | | ● | | | | | | | ● | | |
| **D-6** | ● | | | | | | | | | | | | ● | | |
| **D-7** | | | | | | | | | ◆ | | | | | | |
| **D-8** | ◆ | | | | | | | | | | ◆ | | ● (S2 thresholds only) | | |
| **OD-3** | | | ● | | | | ◆ | | | | ● | | | | |
| **OD-4** | | | ◆ | | | | | | | | | | | | |
| **U-1** | ◆ | | ● | | | p | | ◆ | | | | ● | | | |
| **U-2** | | | | ◆ | | | | | | | | | | | |
| **DRY** | p | | | | | p | | | | | | | | | |
| **C-1** | ● |  |  | ● |  |  |  |  |  |  |  | ● |  | p |  |
| **C-2** |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| **C-3** |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |

### 19.1 Cycles found in the previous matrix, and their resolution

| Cycle | Why it is a real or apparent cycle | Resolution |
|---|---|---|
| D-1 ↔ U-1 | the index (D-1) and the completeness rule (U-1) define each other: rule 6 / A-3 references both | **joint bundle B1** |
| D-1 ↔ D-8 | index acceptance requires S1, S2, S3 and S5; the safeguards are defined in terms of the index | **joint bundle B1** |
| D-1 ↔ D-6 | D-1 needs *a* partition definition; D-6 chooses *which* | **broken**: D-1 uses D-6 as a parameter (p); D-6 depends on D-1 |
| U-1 ↔ U-2 | U-1 uses U-2's row EU; U-2 only describes the interaction | **broken**: one-way U-1 → U-2 |
| D-4 ↔ U-2 | the conflict-row rule and the row-EU definition share amendment A-6 | **joint bundle B2** |
| D-3 ↔ OD-4 | "one true version per record" (D-3) is the current-state scope (OD-4) | **joint bundle B3** |
| D-7 ↔ OD-3 | the per-side F1 condition and answer-changing eligibility share A-8 | **joint bundle B4** |

### 19.2 Joint approval bundles

A bundle is approved or rejected as a whole. Each member keeps its own decision ID and owner approval field, to record the option chosen within the bundle.

| Bundle | Members | Depends on |
|---|---|---|
| **B3** | OD-4, D-3 | — |
| **B2** | U-2, D-4 | B3 |
| **B1** | D-1, U-1, D-8 (S2 thresholds provisional until the dry-run) — **APPROVED 2026-11-03** | B2, B3; D-6 as a parameter |
| **B4** | OD-3, D-7 — **APPROVED 2026-11-03** | B1, B3 |
| — | D-2 — **APPROVED 2026-11-03** | B1, B2 |
| — | C-1, C-2, C-3 — **APPROVED 2026-11-03** (each separately, §C) | C-1: U-2, D-4, D-1 (extends them); NULL as a parameter. C-2 and C-3: none |
| — | RR-1, RR-2, RR-3A, RR-3B — **APPROVED 2026-11-04** (each separately, §RR) | U-2, D-2, D-4, C-1, I-1, U-1 (extend them, none reopened); RR-3A uses RR-3B only as a parameter |
| — | NULL | none (independent) |
| — | DRY | none (parameters only) |
| — | D-6 | B1, DRY evidence |
| — | D-5 | D-6, DRY evidence |

**Approved:** B3 and B2 (2026-11-02), B1 and B4 (2026-11-03; the S2 thresholds stay provisional), D-2 and C-1 to C-3 (2026-11-03), RR-1 to RR-3B (2026-11-04). **Approvable now:** NULL and DRY at any point.

**Wait for dry-run evidence:** D-6 (final granularity and date range), the D-8 S2 thresholds, and the triggering of D-5's steps. The D-5 *order* itself is approvable now.

The required edges from the original brief are all represented above:

- D-1 → D-2 and U-1 (B1)
- D-3 → OD-2 (D-3 *is* OD-2) and OD-4 (B3)
- D-4 → U-2 (B2) and isolation (§16)
- D-5 → D-6 and the dry-run
- D-6 → count-question sampling
- D-7 → OD-3 (B4)
- D-8 → index acceptance (B1)
- U-1 → U-2
- OD-3 → side-coverage scoring
- OD-4 → the outdated transforms

## 20. Owner approval checklist (recommended order)

| Step | Bundle | Decision | Recommended choice | Approve? |
|---|---|---|---|---|
| 1 | **B3** (joint) | OD-4 temporal scope | current-state-only | ☑ approved 2026-11-02 |
| 1 | **B3** (joint) | D-3 `updated` + rule-1 sentence | (a), scope A | ☑ approved 2026-11-02 (scope A) |
| 2 | **B2** (joint) | U-2 terminology and EU model | as clarified (review §9.2, §9.5) | ☑ approved 2026-11-02 |
| 2 | **B2** (joint) | D-4 conflict rows fill no required-evidence slot | (a), as clarified (review §9.1, §9.5); §16 scope per review §9.3 | ☑ approved 2026-11-02 |
| 3 | **B1** (joint) | D-1 index design (incl. D-1a deletion semantics) | A, with S1, S2, S3, S5 mandatory | ☑ approved 2026-11-03 (D-1a semantics only; option R chunking) |
| 3 | **B1** (joint) | U-1 count completeness and support rule | as specified (incl. the conflicted-key clause) | ☑ approved 2026-11-03 (T6 only) |
| 3 | **B1** (joint) | D-8 safeguards | S1–S5: S1, S2, S3, S5 mandatory; S4 required (non-blocking); S2 thresholds provisional | ☑ approved 2026-11-03 (S2 thresholds provisional) |
| 4 | — | D-2 OD-1 resolution | index-based (292 / 8 / 196) | ☑ approved 2026-11-03 (`R_k` only) |
| 5 | **B4** (joint) | OD-3 derived gold + side coverage | as specified | ☑ approved 2026-11-03 (strict paired side coverage; A-9, A-10 not applied) |
| 5 | **B4** (joint) | D-7 ties | exclude via F1; each conflict side satisfies F1 | ☑ approved 2026-11-03 (A-8 not applied) |
| any | — | NULL states | {open, not applicable, missing evidence} | ☐ |
| any | — | DRY authorisation | authorise, limited scope | ☐ |
| any | — | C-1 `field_bindings` contract | minimum schema and counter-row binding rules; NULL handling and the index-entry EU ID form conditional | ☑ approved 2026-11-03 |
| any | — | C-2 snapshot identity | content-based `snapshot_id` / `snapshot_hash` | ☑ approved 2026-11-03 (WM, Gen, Val follow-up performed afterwards; §C status check) |
| any | — | C-3 assignment trace | separate `assignment_trace.json`; `assignment.json` exactly 100 rows | ☑ approved 2026-11-03 (`schema_version` unresolved) |
| any | — | RR-1 Option B, with the U-2 "Reservation unit" clarification | fact-level reservation; collateral isolation by I-1; I-2, I-5, PC-4 unapproved | ☑ approved 2026-11-04 (S5 D3 not decided) |
| any | — | RR-2 T6 candidate facts | (k, f) per listed key only | ☑ approved 2026-11-04 |
| any | — | RR-3A slot mapping | slot-eligible row fills non-counterfact bound facts' slots; index entry fills `I_π` | ☑ approved 2026-11-04 (A-6 open) |
| any | — | RR-3B true-row flags | `origin` = `clean` only; resolved-version row per U-2; rest for K-10 | ☑ approved 2026-11-04 (K-10 open) |
| 6 | — | D-5 fallback order (order only) | F-0 → F-1 → F-2 → F-2c → F-3 → F-4. No step is automatic. F-0, F-1 and F-2 each need explicit owner approval before execution. F-2c needs approval of the alternative D-6 partition. F-3 and F-4 need approval plus the Stage 1 amendment. The dry-run may recommend a step, never execute or authorise it. | ☐ |
| 7 | — | D-6 partition + date range | after the dry-run | ☐ |
| 7 | — | D-8 S2 thresholds (final) | after the dry-run | ☐ |
| 8 | — | Consolidated amendment text (§17) | approve the selected A-items for application | ☐ |

**Repository note** (not a design decision): local `main` and `origin/main` share no common ancestor (the trees are identical). The divergence must be resolved by an explicit owner instruction before any commit of approved amendments. It is not addressed here.

## 21. Verification record

- **F10 and F11 corrections (2026-11-04):** only this register (the `Last updated` line in the header, the §19 introduction sentence, and this entry) and `docs/M1-DEFECT-TRANSFORMS.md` (§2.3 `redundant` row; §3.2 realisations (a) and (b) and the closing bullet) were edited. The matrix structure, the empty C-2 and C-3 cells, all approved wording and all decision statuses are unchanged. K-10, S5 D1–D3, A-6, I-2, I-5 and the PC-1 to PC-3 naming remain open. No code, test, dry-run, data generation, API call or Git operation was performed.

- **F6 status correction (2026-11-04):** only this register was edited, limited to the stale C-1, C-2 and C-3 implementation statuses (the three "Owner decisions recorded" rows and the C-1 to C-3 register-update row, K-16, K-17, the §C status line, C-1 item 7, C-2 items 7 and 10, C-3 item 7, the §C follow-up heading, a new §C status check table, the §18 WM/Gen/Val row, the §20 C-2 row, and this entry). Each status was compared with the current WM, Gen and Val text. No other document was edited; no approved decision or semantics changed; no code, test, dry-run, data generation, API call or Git operation was performed.

- **F2, F4, F5 documentation corrections (2026-11-04):** only this register (K-10; the WM and Def rows of §18; this entry) and `docs/M1-DEFECT-TRANSFORMS.md` (§2.2, the "This design" bullet) were edited. RR-1 to RR-3B wording, WM, Val, Gen, Tasks, the B1 review, Stage 0 and Stage 1 were not edited. K-10, S5 D1–D3, A-6, I-2, I-5 and the PC-1 to PC-4 naming are unchanged. No code, test, dry-run, data generation, API call or Git operation was performed.

- **PC-4 clarification update (2026-11-04):** only this register was edited, limited to the "Owner decisions recorded" table, the executive-summary RR-1 row, the RR-1 clarification paragraph and unresolved line in §RR, and this entry. The RR-1 wording and meaning, WM, Def, Val, Gen, Tasks, the B1 review, Stage 0 and Stage 1 were not edited. WM §3.4.2 item 9 and Def §2.1 still use the label "PC-4", which the clarification now defines. No code, test, dry-run, data generation, API call or Git operation was performed.

- **RR-1 to RR-3B update (2026-11-04):** this register, `docs/M1-WORLD-MODEL-DESIGN.md`, `docs/M1-DEFECT-TRANSFORMS.md` and `docs/M1-VALIDATION-PLAN.md` were edited, strictly within the approved scope (§RR "Applied edits"). A before/after SHA-256 comparison of all repository files (excluding `.git`) was made in the session. Stage 0, Stage 1, Generator Design, Tasks and the other documents were not edited; K-10, S5 D3 and A-6 were not implemented; no Stage 1 amendment was applied; no code, test, dry-run, data generation, API call or Git operation was performed.

- **C-1 to C-3 update (2026-11-03):** only this register was edited (before/after SHA-256 comparison of all repository files, excluding `.git`, made in the session). WM, Generator Design, Validation Plan, Stage 0, Stage 1 and the other design documents were not edited; no Stage 1 amendment was applied; no schema or generator change was implemented; no dry-run, test, data generation or Git operation was performed.

- **B4 update (2026-11-03):** only this register was edited (before/after SHA-256 comparison of all repository files, excluding `.git`, made in the session). Stage 0, Stage 1, the M1 design documents and the B1 review were not edited; no Stage 1 amendment (A-7 to A-10 included) was applied; no dry-run, test, data generation or Git operation was performed.

- **D-2 update (2026-11-03):** only this register was edited (before/after SHA-256 comparison of all repository files, excluding `.git`, made in the session). Stage 0, Stage 1, the M1 design documents and the B1 review were not edited; no Stage 1 amendment was applied; no dry-run, test, data generation or Git operation was performed.

- **B1 update (2026-11-03):** only this register and `docs/M1-B1-OWNER-DECISION-REVIEW.md` were edited. A before/after SHA-256 comparison of all files in the repository (excluding `.git`) was made in the session. Stage 0, Stage 1 and the M1 design documents were not edited, no Stage 1 amendment was applied, no dry-run, code, data or Git operation was performed.

- **Hashes before and after writing this register** (SHA-256, identical):

| Document | Hash prefix |
|---|---|
| `M1-OWNER-DECISION-EXAMPLES.md` | `115750c2…` |
| `M1-PROTOCOL-AMENDMENT-PROPOSAL.md` | `6da22b73…` |
| `M1-AMENDMENT-ADVERSARIAL-REVIEW.md` | `36dfe123…` |
| `M1-REVISION-2-ARCHITECTURE-PROPOSAL.md` | `fe194607…` |
| `M1-REVISION-2-VALIDATION-REPORT.md` | `106617df…` |
| Stage 0 | `698f8689…` |
| Spec | `7f3b5620…` |
| Dec | `668104be…` |
| WM | `5c1af132…` |
| Gen | `d41247c5…` |
| Def | `5e35c81b…` |
| Val | `840408e5…` |
| Tasks | `e31abacd…` |

- **Counts used:** recomputed from the committed Spec §5.2 table: rows 15 / 12 / 20 / 14 / 12 / 12 / 15; columns 15 / 10 / 12 / 9 / 4 / 25 / 12 / 13; per seed 44 / 39 / 13 / 4; per E_s 129 / 54 / 13 = 196.
