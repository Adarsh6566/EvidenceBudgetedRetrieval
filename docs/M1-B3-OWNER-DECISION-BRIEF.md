# M1 — Bundle B3 Owner Decision Brief (OD-4 + D-3), revision 2

**Status:** **Bundle B3 APPROVED by the owner on 2026-11-02, with scope A** (§13). No Stage 1 amendment has been applied, nothing is implemented or generated, and no dry-run has been run.
**Date:** 2026-11-02

**Revision 2** applies the narrow correction requested for B3-U1 to B3-U5. The authoritative proposed wording is `docs/M1-OWNER-DECISION-REGISTER.md` (*Reg*), sections:

- §0 (K-13, K-14)
- §D-3 item 5, item 7 tests, item 9
- §OD-4 item 5
- §U-2 (Record)
- §15 item 4
- §17 A-1, A-4
- §20

**Sources consulted for this revision:**

- `docs/STAGE1-PILOT-SPECIFICATION.md` (*Spec*): §1.1 (incl. "ownership changes"), §1.2, §1.3 rules 1, 4, 5, §2.2, §3 (`db` row), §5.1 (`near_miss` row), §5.2 table (T2, T4, T6 rows)
- `docs/M1-WORLD-MODEL-DESIGN.md` (*WM*): §3.2.1, OD-12
- `docs/M1-DEFECT-TRANSFORMS.md` (*Def*): §3.3, §3.4, §3.6
- the worked examples in `docs/M1-OWNER-DECISION-EXAMPLES.md` (*Ex*), `docs/M1-PROTOCOL-AMENDMENT-PROPOSAL.md` (*Prop*), `docs/M1-AMENDMENT-ADVERSARIAL-REVIEW.md` (*Rev*), `docs/M1-REVISION-2-ARCHITECTURE-PROPOSAL.md` (*R2*)
- `STAGE0-FOUNDATION.md` (*S0*), searched for ownership: **it contains no ownership world model** (no occurrence of "ownership" or "owner"). Ownership history is defined by Stage 1 (Spec §1.1 "ownership changes"; §1.2 history chains; §1.3 rule 4).

---

## 1. What B3 proposes (after revision 2)

### OD-4 — current-state-only (Reg §OD-4)

- Questions ask for values current at the reference date (Spec §1.2: "**2026-09-30**, "today" for every question").
- The clean corpus renders no superseded value of a question's own anchor chain.
- Historical questions are deferred, not deleted.
- The optional note A-11 is offered.

### D-3 — row `updated` dates (Reg §D-3 item 5)

- **Scope** (owner choice, §3.1):
  - **A (recommended):** `incidents` and `deployments` rows only. `ownership` rows stay undated, current-only fact rows.
  - **B:** `ownership` rows carry `updated` as well.
- **Semantics:** the date the row version was written. Format ISO `YYYY-MM-DD`, day precision.
- **Constraints:** incidents `opened ≤ updated`, and `closed ≤ updated` if closed; deployments `date ≤ updated`; all `updated ≤ 2026-09-30`.
- **Resolution:** the later `updated` wins (rule 1). Equal dates with identical values → duplicate (collapsed); equal dates with different values → genuine conflict (rule 5).
- **Versions:** one true version per record in W. Resolvable counter-rows are strictly earlier, within [L, `updated_true` − 1 day]. Genuine counter-rows have an equal `updated`. No counter-row is ever later.
- **Variants:**
  - every incident and deployment row in every snapshot carries `updated`;
  - clean has one row per key;
  - missing deletes whole rows;
  - outdated is not applied to records;
  - `near_miss` adds no `db` rows.
- **Amendment text:**
  - **A-4** (Spec §1.3 rule 1), scoped per the choice;
  - the `updated` clause of **A-1** (Spec §3), scoped per the choice.

## 2. Why bundled

D-3's "one true version per record" is OD-4's current-state scope applied to records, and OD-4's consequence note relies on D-3 (Reg §19.1). B3 has no upstream dependency; B2, B1 and B4 depend on it.

## 3. Resolutions of B3-U1 to B3-U5

### 3.1 B3-U1 — scope of `updated` (owner choice; recommendation A)

**Committed facts that constrain the choice:**

- Spec §1.1 domain: "ownership changes".
- Spec §1.2: every (subject, attribute) has a history chain.
- Spec §1.3 rule 4: "For organisational facts (ownership, leads), the `db` ownership table is authoritative."
- Spec §5.2: the T2 row has `outdated both` 1 and `signalled` 1.
- WM §3.2.1: `owner_team` and `lead` have history, with canonical source `db`.
- WM OD-12: the ownership table holds rows (entity, relation, value).

| Aspect | **A: `incidents` and `deployments` only** | **B: also `ownership`** |
|---|---|---|
| Clean-world generation | the `ownership` table renders current values only, one undated row per (entity, relation). Ownership history appears only in dated text sources, for non-anchor chains. | `ownership` rows are dated. Non-anchor ownership history may also appear as older dated rows in `db`. |
| Historical ownership facts | kept in W, as committed. Expressed in text sources and ranked against `db` by **rule 4** (`db` authoritative). | kept in W. Expressed in `db` (rule 1 by `updated`) or in text (rule 4). |
| OD-4 compatibility | ✓: anchors current-only in clean | ✓: anchors current-only in clean; non-anchor dated history rows add resolvable staleness to clean paths, which Spec §6.2 row 1 permits ("only ones the public policy resolves") |
| T2 outdated (1 + 1) | ✓: the superseded statement is placed in a dated text host within [`f′.valid_from`, `f.valid_from`) (Def §3.3). `both_present`: rule 4 keeps the `db` current row → `answer`. `signalled`: all current EUs removed, superseded + signal → `abstain`. Feasibility is checked by dry-run R-11. | ✓: the superseded row is placed in `db` (the canonical source) with an earlier `updated`; rule 1 resolves it. More natural for a "same-source" T2. |
| Defect transforms | Def §3.3's "dated earlier than every `cur(f)` EU" needs a note: the undated `db` current row is excluded from the date comparison, because rule 4 decides. Def §3.6's genuine org conflict ("Same table, no row dates, so equal") is unchanged. | Def §3.3 works unchanged in `db`. Def §3.6 must change to "equal `updated`". |
| Row schemas | `ownership` unchanged | `ownership` gains `updated`, with bounds `valid_from ≤ updated ≤ 2026-09-30` (a new constraint to specify) |
| Validation | INV: exactly one `ownership` row per (entity, relation) except declared genuine duplicates | INV: the `ownership` date bounds; history-row ordering; equal-date genuine duplicates |
| Gold generation | unchanged: `resolve()` already applies rule 4 | `resolve()` applies rule 1 to `ownership` rows as well |
| Stage 1 amendment | within B3's existing A-1 / A-4, with the wording scoped to `incidents` and `deployments` | within A-1 / A-4, with the wording covering `ownership`; no further clause |

**Reasoning for A:**

- D-3 exists to resolve record conflicts (Spec §5.2: "**T6 conflicts** are rendered as a duplicated or contradictory incident row").
- A achieves this without changing the semantics of ownership facts. It keeps WM OD-12 and Def §3.6 intact, and relies on rule 4, which the committed protocol already provides for exactly these facts.
- B is internally consistent too, but adds a schema change, new date bounds for ownership, and transform changes, none of which the protocol requires.

**Neither alternative contradicts the committed protocol**, and neither needs an amendment beyond B3's own A-1 / A-4.

**Common clarification (both alternatives).** *Records* are `incidents` and `deployments` rows; `ownership` rows are fact rows (Reg §U-2). This removes the earlier ambiguity: Reg U-2 had defined a record as "a keyed entity of a `db` table", so "outdated is not applied to records" could have been read as forbidding T2 outdated targets on ownership.

### 3.2 B3-U2 — deployment date constraint (resolved)

**Rule:** `date ≤ updated ≤ 2026-09-30`.

**Reasoning:**

- `updated` is "the date this row version was written". A deployment row records an event on `date`, so it cannot be written before the event. This is the same logic as `opened ≤ updated` for incidents.
- The upper bound is the existing reference-date bound (Spec §1.2).
- `date` is a data field, not a statement date (A-4 now says so), so it does not interact with rule 1.
- Nothing beyond these two bounds is added: there is no minimum gap, and no relation to other rows.

**Recorded in:** Reg §D-3 item 5 (Constraints) and §17 A-4.

### 3.3 B3-U3 — worked examples and counter-row eligibility

**Valid interval** (Reg §D-3 item 5):

- L = max(`opened`, `closed` if present) for incidents, or `date` for deployments, using the counter-row's own field values. These equal the true row's except for the one contested field (D-4); if `closed` is the contested field, L uses the counter-row's own `closed`.
- **Resolvable:** `updated′` ∈ [L, `updated_true` − 1 day]. The record is eligible iff `updated_true` > L.
- **Genuine:** `updated′` = `updated_true`, which requires L ≤ `updated_true`.

**Verification of every `updated` example found.** The checks were done by reading the values in each document; no script or test was run.

| Document / location | Row | opened | closed | `updated′` | true `updated` | opened ≤ | closed ≤ | older than true | not later | Classification |
|---|---|---|---|---|---|---|---|---|---|---|
| Ex §2.2 e4′ (resolvable) | INC-0112 P2 | 06-20 | 06-21 | **06-15** | 06-22 | **✗** | **✗** | ✓ | ✓ | resolvable / gold `answer` (P1) correct; **date invalid** |
| Prop §2.3 e4′ | same | 06-20 | 06-21 | **06-15** | 06-22 | **✗** | **✗** | ✓ | ✓ | same |
| Rev §1.2 case 6 e4′ | same | 06-20 | 06-21 | **06-15** | 06-22 | **✗** | **✗** | ✓ | ✓ | same |
| Rev §1.2 case 6, "flip into predicate" variant (INC-0107 counter-row P1, "earlier `updated`", date unspecified) | INC-0107 | 05-11 | 05-11 | unspecified | 05-12 | — | — | — | — | only **05-11** is valid (interval [05-11, 05-11]) |
| Rev §4 X1 e4′ | INC-0112 P2 | 06-20 | 06-21 | **06-15** | 06-22 | **✗** | **✗** | ✓ | ✓ | date invalid |
| R2 §3.6 C5 | INC-0112 P2 | 06-20 | 06-21 | **06-15** | 06-22 | **✗** | **✗** | ✓ | ✓ | date invalid |
| R2 §8 X-1 | INC-0112 P2 | 06-20 | 06-21 | **06-15** | 06-22 | **✗** | **✗** | ✓ | ✓ | date invalid |
| Genuine e4″ / db:1 (Ex §3.2; Prop §2.3 twin, §3.3; Rev §1.2 case 9, §3.2; R2 §3.6 C6, §6.3; Reg OD-3 §3a) | INC-0112 P2 | 06-20 | 06-21 | 06-22 | 06-22 | ✓ | ✓ | equal (genuine) | ✓ | genuine / `answer_with_conflict` correct |
| Clean rows (Rev §1.1 table: INC-0090, 0101, 0107, 0112, 0113; Ex / Prop e2, e4) | — | — | — | — | — | ✓ all | ✓ all | n/a | n/a | — |

- **Corrected value** for the INC-0112 resolvable counter-row: **2026-06-21**, the only valid day. The conflict classification and gold are unchanged.
- **Not edited:** the source documents are outside the permitted files. Reg §0 K-13 records the invalid examples.

**Dry-run feasibility checks added** (Reg §15 item 4):

- **R-10:** report, before generation, any `conflicting/resolvable` cell that cannot be filled because too few records have `updated_true` > L. Diagnostics: per record, L, `updated_true` and the interval length; per cell, the number of eligible records.
- **R-11 (revision 3):** establish that each of the two T2 `outdated` cells — `both_present` (1 target) and `signalled` (1 target) — is **independently realisable** under the selected scope. For each candidate anchor (ownership anchors in particular) and each mode, R-11 checks:
  1. the canonical source;
  2. that a dated historical text host exists;
  3. that the host's date is in [`f′.valid_from`, `f.valid_from`);
  4. for `both_present`, that the current `db` row remains and rule 4 yields the current value (`answer`);
  5. for `signalled`, that every current EU is removed, the historical text and the supersession signal remain, and the result is `abstain`;
  6. that the two cells can be filled by distinct questions under the unchanged assignment and the isolation constraints;
  7. that structural gold recomputation (target, all non-targets, and the combined `C_outdated` variant per seed) confirms the expected result.

  **Reporting:**
  - Eligibility and admissibility are reported **separately for each mode**, not as a generic candidate count.
  - Failures carry reason codes R-11a to R-11h.
  - Nothing is changed or triggered automatically (no assignment change, no scope switch, no fallback).
  - Full specification: Reg §15 item 4.
- Neither check triggers a fallback (Reg D-5).

### 3.4 B3-U4 — irrelevant distractors (resolved; text-only)

**Committed meaning:**

- Spec §2.2: "Distractors are rendered statements of **non-required facts** …".
- Spec §5.1 `near_miss`: "Add 3 distractor EUs about sibling entities or adjacent attributes, rendered in plausible documents".
- Neither requires a `db` row.

**The three readings:**

| Reading | Verdict |
|---|---|
| An additional `db` row | **Rejected.** A new key would be a row with no W record, so it is not in the index, which violates INV-IX1 (index = W partition members). A row with an existing key is a duplicate that would enter that key's slot R_k (U-1) and could change count gold. |
| An existing row irrelevant to the question | already present in clean; it is not an *added* distractor, so it cannot realise the defect |
| **Text-only evidence** | **Adopted.** Text EUs in `issues`, `meetings` or `docs` hosts, stating non-required facts and screened by Def §3.4 (facts in no question's required evidence) and §16 I-1 (gold recomputation) |

**Minimum correction (applied in Reg):**

- The sentence "Irrelevant distractor rows carry clean-distribution dates" is replaced by: "`irrelevant/near_miss` adds **no** `db` row … No new key, no duplicate row and no index change arises from `near_miss`. Existing rows keep their clean `updated` values." (Reg §D-3 item 5; K-14.)
- Count gold is protected because a text mention of a counted record's predicate fields would be a required restatement, and is therefore excluded by the Def §3.4 screen.

This is a reconciliation, not a new semantics: it is the only reading consistent with the index invariants.

### 3.5 B3-U5 — T4 acknowledgement (retained)

OD-4 narrows T4 relative to S0 §11.4 ("What was the rate limit before the March change?").

- **Status:** a documented scope decision, **not** a formal amendment. Stage 1 already fixes current-state semantics (Spec §1.2; Spec §2.3 "current value"). Stage 0 is not changed, and its example is deferred, not deleted.
- **A-11** is optional. If included, it is a COMPATIBLE CLARIFICATION edit to Spec §4.1, applied with the approved amendment set.
- **Recorded in:** Reg §OD-4 item 5.

## 4. Semantic preservation check (re-run on the revised Reg text)

| # | Rule | Revised Reg location | Preserved? |
|---|---|---|---|
| 1 | Clean anchor facts current-only; historical questions deferred | §OD-4 table and item 4 | ✓ |
| 2 | Incident and deployment rows carry `updated` in ISO `YYYY-MM-DD` | §D-3 item 5, Scope / Format | ✓ (scope now explicit) |
| 3 | `opened ≤ updated`; `closed ≤ updated` if closed | Constraints | ✓, plus deployments `date ≤ updated` (added, §3.2) |
| 4 | `updated ≤ 2026-09-30` | Constraints | ✓ |
| 5 | Later `updated` wins (existing precedence rule) | Same-key ordering; A-4 | ✓ |
| 6 | Equal + identical values → duplicate, collapsed | Equal `updated` | ✓ |
| 7 | Equal + different values → genuine conflict | Equal `updated` | ✓ |
| 8 | One true version per record in clean | Historical versions; Consistency | ✓ |
| 9 | Resolvable counter-rows older than the true row | Historical versions; Counter-row date interval | ✓ (interval made explicit) |
| 10 | Genuine counter-rows have the same `updated` | same | ✓ |
| 11 | No counter-row later than the true row | Historical versions | ✓ |
| 12 | Every incident/deployment row in every snapshot carries `updated` | Consistency | ✓ (now worded exactly so) |
| 13 | Outdated not applied to records | Consistency; "records" defined in §U-2 | ✓ |

No rule was altered. The only additions are the deployment bound, the explicit interval, the scope statement, the record definition and the `near_miss` clarification. No internal inconsistency remains in Reg §D-3 / §OD-4, as far as this revision checked.

## 5. Consequences of approving B3

| Area | Consequence |
|---|---|
| Clean-world generation | One version per record. `updated` is generated within [L, 2026-09-30]. Anchor chains are current-only. Under A, ownership is current-only in `db`, with history in dated text for non-anchor chains. |
| Row schemas | `incidents(…, updated)`, `deployments(…, updated)`. Under B, also `ownership(…, updated)`. |
| Temporal ordering | Rule 1 by `updated` within one table and one key. `opened`, `closed` and `date` are data, not statement dates. |
| Defect transforms | No outdated on records. Record counter-rows follow the interval. `near_miss` is text-only. Under A, a note to Def §3.3 for undated `db` current rows; under B, Def §3.6 is revised. |
| Validation | The INVs in Reg §D-3 item 7; dry-run checks R-10 and R-11. |
| Gold generation | Records are resolved before any evaluation; rule 4 for ownership under A, and rule 1 as well under B. |
| Counts / budgets | No change to 100 / 300 / 292 / 8 / 196 or to the run and call budgets. Token estimates are not recomputed. |
| Follow-up corrections after approval (not done here) | Ex §2.2, Prop §2.3, Rev §1.2 case 6 and §4 X1, R2 §3.6 C5 and §8 X-1 (counter-row date → 2026-06-21); Def §3.3 or §3.6 per the scope; WM ownership schema under B |

## 6. Stage 1 clauses that would require amendment after approval

| Clause | Change | Status |
|---|---|---|
| Spec §1.3 rule 1 | append A-4 (scope A or B wording) | REQUIRES STAGE 1 AMENDMENT |
| Spec §3, `db` row | the `updated` clause of A-1 (scope A or B wording) | REQUIRES STAGE 1 AMENDMENT |
| Spec §4.1, T4 | A-11 (optional) | COMPATIBLE CLARIFICATION |

**Unchanged:** Spec §1.1, §1.2, §1.3 rules 2–5, §2.2, §2.3, §5.1, §5.2, §6.2; Dec D7; Stage 0.

## 7. Remaining owner choices

1. **Scope of `updated`:** A (recommended) or B.
2. **A-11:** include or omit.
3. **The decision:** approve, reject, or return (§9).

## 8. Available now versus waiting for the dry-run

| Item | When |
|---|---|
| OD-4 scope; A-11 choice | now |
| D-3 semantics; scope A/B; A-4 and A-1 wording | now |
| Whether enough resolvable record targets exist (R-10) | dry-run (Reg §15; not authorised by this brief) |
| Whether each T2 outdated cell (`both_present`, `signalled`) is independently realisable under the chosen scope, with per-mode eligibility and admissibility (R-11) | dry-run |

## 9. Final proposed decision text (choose one; nothing is pre-selected)

**Approve**

> "I approve Bundle B3 as written in `docs/M1-OWNER-DECISION-REGISTER.md` (revision of 2026-11-02): OD-4 current-state-only, with historical questions deferred and A-11 [include / omit]; and D-3 option (a) with **scope [A / B]** as specified in §D-3 item 5, amendment text A-4 and the `updated` clause of A-1 in the chosen scope wording. I note that feasibility checks R-10 and R-11 remain for the dry-run, and that the example and design-document corrections listed in `docs/M1-B3-OWNER-DECISION-BRIEF.md` §5 are follow-ups. This approval does not apply any Stage 1 amendment."

**Reject**

> "I reject Bundle B3 (OD-4 and D-3). Bundles B2, B1 and B4, which depend on B3, remain unapproved. Reason: ________."

**Return for correction**

> "I return Bundle B3 for the following correction to `docs/M1-OWNER-DECISION-REGISTER.md` only: ________ [state the exact section and change]. No other change is authorised."

## 10. Approval fields (mirroring Reg §20)

| Bundle | Decision | Recommended choice | Approve? |
|---|---|---|---|
| **B3** (joint) | OD-4 temporal scope | current-state-only | ☑ approved 2026-11-02 |
| **B3** (joint) | D-3 `updated` + rule-1 sentence | (a), scope A | ☑ approved 2026-11-02 (scope A) |

## 11. Changes made in revision 2

**Reg sections changed:**

- Executive summary, D-3 row
- §0, new rows K-13 and K-14
- §D-3 item 5 (rewritten: scope, deployment bound, counter-row interval, `near_miss` clause), item 7 tests, item 9 (scope field added, unticked)
- §OD-4 item 5 (acknowledgement)
- §U-2, Record row
- §15 item 4 (R-10, R-11)
- §17 A-1 (`updated` clause) and A-4
- §20, B3 D-3 row

**Brief sections changed:** the whole brief was revised:

- header and sources
- §1 updated
- §3 is new (the resolutions)
- §4 re-run
- §5 and §6 updated
- §7 is new
- §8 updated
- §9 replaced
- §10 updated
- §11 and §12 are new

## 12. Record

**Revision 3 (R-11 only):** Reg §15 item 4, the R-11 bullet replaced by the per-mode specification. Brief §3.3 (R-11 bullet) and §8 (R-11 row) updated. No other section of either file changed.

- At the time of revisions 2 and 3, every decision was PROPOSED — NOT APPROVED. B3 was approved afterwards (§13).
- No edits to Stage 0, Stage 1, the M1 design documents or any other review document.
- No code, tests, data, dry-run or Git commands.
- Integrity: SHA-256 hashes of every working-tree file were taken before this revision and compared afterwards (see the final report).

## 13. Owner decision

**Date:** 2026-11-02 · **Owner's words:** "Approve B3, scope A".

**Approved:**
- **OD-4:** current-state-only; historical questions deferred.
- **D-3:** option (a) with scope A: `updated` on every `incidents` and `deployments` row; `ownership` rows undated and current-only. This covers the specification in Reg §D-3 item 5, A-4 (scope-A wording), and the `updated` clause of A-1 (scope-A wording).

**Not decided by this approval:**
- whether to include the optional note A-11.

**Not done:**
- the Stage 1 amendments (A-4; the A-1 `updated` clause) are not applied;
- the dry-run checks R-10 and R-11 are not run;
- the follow-up corrections listed in §5 are not made: the example dates in Ex, Prop, Rev and R2, and the Def §3.3 note.
