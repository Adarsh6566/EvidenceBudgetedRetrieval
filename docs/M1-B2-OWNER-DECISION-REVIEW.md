# M1 — Bundle B2 Owner-Decision Review (U-2 Evidence Units + D-4 Conflict-Row Semantics)

**Type:** Read-only review, with **revision 2: clarification pass for BL-1, BL-2 and BL-3** (§9). **Only this file was created or modified.** No approval was recorded.
**Date:** 2026-11-02

**Decision state at review time:**

- **B3 (OD-4 + D-3) is APPROVED with scope A** (2026-11-02).
- **A-11 is undecided.**
- **U-2 and D-4 (bundle B2) are PROPOSED — NOT APPROVED**, as is every other decision.

No B2 brief existed before this review: no file in `docs/` matched "B2".

**Sources inspected:**

| Short name | File and sections |
|---|---|
| Reg | `docs/M1-OWNER-DECISION-REGISTER.md`: §U-2, §D-4, §D-3 item 5 (B3), §U-1 item 5, §OD-3 §3a, §16, §17 A-6, "Owner decisions recorded" |
| S0 | `STAGE0-FOUNDATION.md` §8.1, §8.3 |
| Spec | `docs/STAGE1-PILOT-SPECIFICATION.md`: §2.1, §2.3, §5.1 (Conflicting rows), §5.3, §9.1, §9.3 |
| WM | `docs/M1-WORLD-MODEL-DESIGN.md`: §3.2 (`fact_id`), §3.3 (Block), §3.4, §3.4.1, INV-R1, INV-Q5 |
| Def | `docs/M1-DEFECT-TRANSFORMS.md`: §1.2, §2.1, §4, INV-D1, INV-D3 |
| Gen | `docs/M1-GENERATOR-DESIGN.md`: §2 rows S7, S8 |
| Val | `docs/M1-VALIDATION-PLAN.md`: P10, T-U21, T-I12 |
| Tasks | `docs/M1-TASKS-AND-TRACEABILITY.md`: K2, K9, OD-5 |

---

## 1. Purpose of B2 and its dependency on B3

**U-2** defines the units that missing transforms remove, that evidence slots count, and that citations map to: record, version, field, atomic fact, EU and chunk.

**D-4** decides that injected conflict rows do not fill evidence slots, so that a counter-row restating agreeing fields cannot change another question's gold (Reg §D-4 item 1; Spec §5.3: "Non-target questions must keep their clean gold … The run fails if side effects exceed 0").

**Dependency on B3** (approved, scope A):

- Counter-rows are dated, and ordered by `updated` (Reg §D-3 item 5).
- `ownership` rows are undated and current-only.
- Records are `incidents` and `deployments` rows only (Reg §U-2, Record row).

B2 must use exactly these semantics. Nothing below reopens them.

---

## 2. Review of U-2 (evidence-unit model)

### 2.1 Findings, by the ten questions

| # | Question | Finding | Class |
|---|---|---|---|
| 1 | Definitions mutually exclusive and precise? | **Mostly.** Record, field, atomic fact and chunk are distinct. Two gaps: **"Record version"** is defined as "a state of a record with `updated` … presentation may add counter-rows", which leaves open whether a counter-row *is* a record version (F-U2-1). **`updated`** is not stated to be either a field or not one (F-U2-2). | see F-U2-1, F-U2-2 |
| 2 | Record, version, presented row, EU unambiguous? | **No.** Reg §U-2 has no term "presented row", although its EU definition uses it ("a **row EU** (one presented row)"). The W version (`inc:INC-0112@v1`, Reg §OD-3 §3a) and the presented rows (`eu:inc:INC-0112:db:0`, `…:db:1`) are named in the example but not defined. | F-U2-1 (important) |
| 3 | Multiple versions of one logical record? | **Handled for the pilot, by construction.** W holds one true version (B3), so extra presented rows are counter-rows only. Resolution per key and field (Reg §U-1 table, "Version resolution") is well defined. Identical duplicates are defined (collapsed), but never generated in the pilot: clean has one row per key, `near_miss` adds no rows, and counter-rows always differ (B3). | F-U2-5 (non-blocking) |
| 4 | Scope A applied correctly? | **Yes for records, but the EU rule is not adapted to `ownership`.** Reg §17 A-6 says "a `db` row EU asserts every field fact of its row". An `ownership` row (entity, relation, value; WM OD-12) asserts **one** fact, not one fact per field, so "every field fact" is ill-defined for it. | F-U2-3 (important) |
| 5 | Several EUs per chunk without confusion? | **Yes, if** the evaluator rule is explicit: a citation or retrieval of chunk c makes every EU in EU(c) available (Spec §9.1 "EU(c)", "A slot *s* is **hit** by chunk set S iff s ∩ EU(S) ≠ ∅"), and slot membership, not chunk membership, decides credit. That rule is implied but not stated in Reg §U-2. | F-U2-6 (important) |
| 6 | Missing, conflict and reservation on compatible units? | **Yes.** Missing removes whole EUs (Reg §U-2 Mechanics; Spec §5.1 "delete EU spans"). Conflict adds a whole row EU. Reservation is "the deletable or contestable unit" (Reg §16 I-2). **But** the M1 designs still reserve *facts* (WM INV-Q5; Def §2.1 "reserved facts are exclusive"), which is already recorded as Reg §0 K-10. | F-U2-7 (important, M1 update) |
| 7 | Whole-row EU too coarse or too fine? | **Coarse in one known way:** a `fatal` on one field of a record (e.g. a T1 asking INC-0112's `root_cause`) deletes the whole row, removing all its field facts. This is acceptable because isolation forbids any other question from needing those facts (Reg §16, S-2/S-4), so it is consistent with Spec §5.1. **Not too fine:** no committed semantics needs field-level missingness (Reg NULL: deferred). | consistent |
| 8 | Absent vs present-but-not-retrieved vs known empty? | **Distinguishable, but two of the three depend on the index (D-1, bundle B1, not approved):** a listed key with no row → `abstain`; an entry `(none)` → known zero. Present-but-not-retrieved is corpus-complete, so gold is unchanged and an uncited count claim is unsupported (Reg §U-1 item 5). U-2 itself defines the index EU, so U-2 contains a term whose existence depends on an unapproved decision. | F-U2-4 (important) |
| 9 | Duplicates, identical values, conflicting values | Covered by B3's equal-date rules. Two gaps: **slot eligibility of an identical duplicate row** is unspecified (pilot never generates one, but fixtures will); the **counter-row's own `updated`** interacts with "contests exactly one field" (F-U2-2). | F-U2-5, F-U2-2 |
| 10 | Compatible with Stage 0 / Stage 1? | **Stage 1:** U-2 contradicts committed Spec §2.1 "An EU is one rendered statement of one fact" for `db` rows. That is why A-6 is a Stage 1 amendment (Reg §U-2 item 4). It also changes the sidecar's single `fact_id` field (Spec §2.1 YAML). **Stage 0:** §8.1 defines an EU as "The smallest piece of a document that states one fact … a table row/cell set", and "Each EU has … a timestamp". Stage 0 itself anticipates row EUs, but says "one fact" and "a timestamp", while undated `ownership` rows (B3 scope A) have no timestamp. Stage 1 governs; recorded as non-blocking. | F-U2-8 (non-blocking) |

### 2.2 U-2 findings

**F-U2-1 — Presented row vs record version (important).**

- The definitions should state:
  - *true version* (W): exactly one per record (B3);
  - *presented row* (P): a rendered row in a snapshot, either the rendering of the true version or a counter-row;
  - row EU: one-to-one with a presented row.
- A counter-row is a presented row and a row EU. It is **not** a W record version.
- **Smallest wording:** in Reg §U-2, replace the "Record version" row with: "**True version** (W): the single state of a record, with `updated` (B3). **Presented row** (P): one rendered row in a snapshot — the true version's rendering, or an injected counter-row. A counter-row is not a W version." Add to the EU row: "a row EU is exactly one presented row".
- **M1-only.**

**F-U2-2 — Is `updated` a field? (BLOCKER: see §4, BL-2.)**

**F-U2-3 — `ownership` row EU (important).**

- **Smallest wording:** "An `ownership` row EU asserts exactly one fact (entity, relation, value)."
- This belongs in the A-6 proposal text, which is Stage 1 amendment wording, still a proposal.

**F-U2-4 — Index EU depends on D-1 (important).**

- **Smallest wording:** in Reg §U-2 and A-6, mark the index-EU clause "conditional on D-1 approval".
- Approving U-2 then does not imply approving the index.
- **M1-only and proposal wording.**

**F-U2-5 — Identical duplicate rows (non-blocking).**

- State that identical duplicates (equal `updated`, identical fields) are interchangeable slot members of the same slot, and count once (Reg §U-2: "Several rows of one key fill **one** slot").
- Note that the pilot does not generate them.

**F-U2-6 — Chunk-to-slot rule (important).**

- **Smallest wording** (Reg §U-2 Mechanics): "Retrieval or citation of a chunk makes every EU in it available (Spec §9.1 EU(c)); slot credit arises only from EUs that are members of a slot; chunk co-location never confers slot credit."
- **M1-only.**

**F-U2-7 — M1 designs still fact-level (important; already Reg K-10).**

The following must be updated after approval:

- WM §3.4 `fact_id` (single), WM §3.3 "`eu` and `signal` blocks carry exactly one statement", and INV-R1 "Every `eu` / `signal` block yields exactly one EU";
- WM INV-Q5 and Def §2.1 (fact-level exclusivity);
- Val (no counter-row slot fixtures).

**F-U2-8 — Stage 0 §8.1 "timestamp" and "one fact" (non-blocking).** Stage 1 and B3 govern; no Stage 0 change is proposed.

---

## 3. Review of D-4 (conflict-row semantics)

### 3.1 Claims checked

| Proposed property | Check | Result |
|---|---|---|
| Uses the target record's existing key (Reg §D-4 item 5: "never a new key") | consistent with the index invariants (Reg §D-1a INV-IX1) and with B3 ("no new key") | ✓ |
| Presented as an additional row | consistent with Spec §5.2 note ("**T6 conflicts** are rendered as a duplicated or contradictory incident row") | ✓, but "row / version" terminology: F-U2-1 |
| Contests exactly one non-partition field | **ambiguous for resolvable conflicts:** a resolvable counter-row differs in the contested field **and** in `updated` (strictly earlier, B3). If `updated` is a field, two columns differ. Reg §OD-3 §3a contradicts itself here. | **BL-2** |
| Not a slot-eligible EU | **conflicts with Spec §9.1** for genuine conflicts: "For genuine-conflict instances, the conflict side slots are appended to every alternative". `conflict_evidence[1]` = {db:1} (Reg §OD-3 §3a) is such a side slot. Spec §9.1 Rel(q) also includes "all `conflict_evidence` EUs for genuine-conflict instances". So the counter-row **does** become a slot member at scoring time, for its own target. A-6's "never slot members" is too absolute. | **BL-1** |
| May still support agreeing-field claims textually | consistent with Spec §9.3 ("supported iff the concatenated text of Cit(k) entails k"). Under A-2 adjacency (bundle B1) the original row is in the same chunk, so such claims are supported by both rows anyway. | ✓, with a dependency on A-2 (B1) |
| Must not receive evidence-slot credit (for agreeing fields) | ✓ as an intent; the scope must exclude the target's appended conflict side (BL-1) | BL-1 |
| Must not alter partition membership or distinct-key counting | ✓: same key, and partition fields never contested. **But** Reg §D-4 item 5 hard-codes "Partition-key fields (`service`, `opened`)". That fits incidents only (deployments: `service`, `date`), and the partition definition belongs to D-6, which is not approved. | F-D4-2 (important) |
| Full gold recomputation for all 100 questions, per candidate and per combined variant | consistent with Spec §5.1/§5.3. The recomputation rule is Reg §16 I-1, which is **not** part of any bundle. Approving D-4 as worded implicitly relies on §16 I-1 and I-3. | **BL-3** |

### 3.2 The six ambiguities you asked about

| # | Facet | Finding |
|---|---|---|
| 1 | Counter-row as a database row or version | It is a *presented row*, **not** a W version (F-U2-1). It belongs in no W history chain. |
| 2 | As a presented evidence object | It is rendered in the same table and format as clean rows (S5, D-8), and adjacent to the true row (A-2, B1). |
| 3 | As an EU | One row EU: `origin: injected`, `role: conflict`, `field_bindings` (contested field → counterfact ID), `counterfact_fields: [field]` (Reg §OD-3 §3a). |
| 4 | Supporting a non-contested field | Yes, textually (§9.3 entailment). It gets no slot credit for that field. A claim about a non-contested field is also supported through the true row in the same chunk (A-2). |
| 5 | Inability to satisfy slots | It is excluded from **required-evidence (E\*) slots** of every question, **but** it is a member of `conflict_evidence` for its genuine-conflict target, which §9.1 appends at scoring time (BL-1). For resolvable conflicts it is in no slot and no conflict side. |
| 6 | Effect on the derived answer | **Resolvable:** none on gold (rule 1, B3), but a claim relying only on the counter-row's contested value is **stale-supported** (Spec §9.3: "supported **only** by EUs of role `superseded` or the policy-dominated side of a resolvable conflict"), so it is incorrect, with the stale flag set. **Genuine:** it defines side 1 of `gold_values` (Reg §OD-3). |

### 3.3 What each component must do (proposed duty table; M1-level)

| Component | Duty for a conflict row |
|---|---|
| **Generator** | Copy every non-contested field from the true row. Set the contested field to the counterfact value. Set `updated` per B3 (resolvable: in [L, `updated_true` − 1]; genuine: = `updated_true`). Use the same key. Place it adjacent to the true row (A-2, B1). Write `origin`, `role`, `field_bindings`, `counterfact_fields` and `slot_eligible: false` **only to the hidden sidecar**. Add it to `conflict_evidence` of a genuine target. Recompute gold for all 100 questions (§16 I-1). |
| **Retriever (system)** | No special handling. It sees only chunk text. It must not read sidecar metadata (Spec §8.2–8.3: L1, L2, L4). |
| **Evaluator (gold / mapping)** | Exclude conflict-role EUs from every E\* slot. Include them in `conflict_evidence` (genuine). Resolve per key and field by rule 1, or rule 5 on equal dates (B3). For resolvable conflicts, mark the counter-row's contested binding as the "policy-dominated side" for the §9.3 stale flag. |
| **Scorer** | Evidence recall / coverage: slot hits from slot members, plus the §9.1 conflict-side slots for genuine targets (BL-1). Evidence precision: chunk-level per Spec §9.1. Support: text entailment (§9.3). Stale flag: as above. Side coverage (OD-3, bundle B4): a value-stated claim citing a chunk holding the side's EU. |
| **Validation** | Exactly one non-partition field differs from the true row (`updated` excluded, per BL-2). The key is listed in the index (INV-IX1, B1). Not a member of any E\* slot. A member of `conflict_evidence` iff genuine. Its `updated` satisfies B3's interval. Non-target isolation fields unchanged (§16 I-1). The sidecar flags never appear in public files (L4). |

**F-D4-1 — Ownership duplicate rows (important).**

- Under B3 scope A, a genuine `ownership` conflict is "an undated duplicate `ownership` row" (Reg §D-3 item 5). D-4's definition, "Its key is the target record's own key", does not cover it, because ownership rows are not records.
- The slot rule is moot there: an ownership row asserts one fact, so it has no agreeing facts.
- The definition should still say so.
- **Smallest wording** (Reg §D-4 item 5): "D-4 applies to counter-rows of records (`incidents`, `deployments`). An undated duplicate `ownership` row (genuine org conflict, B3) asserts one counterfact, has no agreeing facts, is likewise in no E\* slot, and is a member of `conflict_evidence` of its target."
- **M1-only.**

**F-D4-2 — Partition-key fields hard-coded (important).**

- **Smallest wording:** replace "(`service`, `opened`)" with "the partition fields defined by D-6".
- Reg §D-6's candidate names `service` and quarter of `opened` for incidents. For deployments it says only "partitioned the same way", and A-1/A-2 say "primary date": **the deployment field is not named**.
- **Revision 2 correction:** the earlier text of this review named deployments' `date`. That was an inference and is withdrawn; the field is left to D-6.
- **M1-only, parameterised.**

**F-D4-3 — `slot_eligible` hidden-only (important).**

- State that `slot_eligible`, `role`, `origin` and `counterfact_fields` live only in the hidden sidecar and are excluded from public files (Spec §8.3 L4).
- **M1-only.**

**F-D4-4 — Stale flag mapping (important).**

- State that, for a resolvable conflict, the counter-row's contested binding is the "policy-dominated side" in Spec §9.3's stale-supported definition.
- **M1 clarification.** Spec §9.3 already contains the concept.

---

## 4. Approval blockers

| ID | Exact ambiguity or contradiction | Why it matters experimentally | Smallest precise change | Stage 1 amendment or M1 only |
|---|---|---|---|---|
| **BL-1** | Reg §17 A-6 says counterfact EUs "are never slot members" and Reg §D-4 item 3(a) says "Conflict rows fill no slot, for any question". **But** committed Spec §9.1 appends the conflict side slots to every alternative for genuine-conflict instances, and includes `conflict_evidence` EUs in Rel(q). Reg §OD-3 §3a puts db:1 in `conflict_evidence[1]`. | Read literally, evidence recall, complete coverage and precision for the 13 genuine-conflict instances per E_s would ignore the side-1 evidence the gold requires. Recall would then be wrong for exactly the instances that test conflict handling. | Replace in A-6 (and mirror in Reg §D-4 item 5): "EUs created as counterfacts (role `conflict`) are never members of any question's required-evidence (E\*) slots; for a genuine-conflict target they are members of `conflict_evidence`, which §9.1 appends to the alternatives when scoring that target." | Correction to **proposed** Stage 1 amendment text A-6 (not yet applied). Spec §9.1 needs no change. |
| **BL-2** | Whether `updated` is a field / atomic fact. Reg §OD-3 §3a says "Its agreeing fields (service, opened, closed, root_cause, updated)" (five agreeing), and then "asserting five field facts: four restating original facts, and one counterfact" (four agreeing). Reg §D-4 says the counter-row contests "**one** non-partition field", but a resolvable counter-row also differs in `updated` (B3: strictly earlier). | Validation of "exactly one field differs" and the evaluator's field binding depend on this. If `updated` were a field fact, it could be asked about, contested, or count as a restated fact in slots. Every resolvable record conflict would violate D-4's one-field rule. | Add to the Reg §U-2 "Field" row: "`updated` is the row's statement date (A-4, B3), **not** a field and not an atomic fact; it is never contested, never bound in `field_bindings`, and never asked." Correct Reg §OD-3 §3a's agreeing-field list to "service, opened, closed, root_cause". Reword D-4: "differs from the true row in exactly one non-partition field (and, if resolvable, in its `updated` date)". | Register / M1 wording, plus one clause in the proposed A-6 text ("field facts exclude `updated`"). Consistent with approved B3 A-4 ("the date of a row is its `updated` value"); B3 is not reopened. |
| **BL-3** | Reg §D-4 relies on §16 I-1 (recomputation, as "Guarantee") and I-3 (partition keys never contested). §16 is "PROPOSED — NOT APPROVED" and belongs to no bundle. I-3 also contains a separate clause, "at most one count question per partition", which is sampling constraint S-1 (D-5/dry-run territory). | Without a stated scope, approving B2 either silently approves sampling constraint S-1, or leaves D-4's own guarantee unapproved. Either outcome makes the approval record ambiguous. | Add to Reg §D-4 item 9: "B2 approval includes Reg §16 I-1 and the first clause of I-3 ('partition-key fields are never contested', with partition fields per D-6). It does not include I-3's one-count-question-per-partition clause, I-2, I-4, S-1 to S-4, or D-5." | **M1 / register only.** This is an explicit owner choice about approval scope (§6, item 3). |

**Important clarifications** (resolve before implementation; they do not invalidate the design): F-U2-1, F-U2-3, F-U2-4, F-U2-6, F-U2-7, F-D4-1, F-D4-2, F-D4-3, F-D4-4.

**Non-blocking:** F-U2-5, F-U2-8, plus the example gaps in §5 (missing chunk IDs; the resolvable counter value is not stated in Reg).

---

## 5. Worked examples (register terminology; no invented values)

### Example A — ordinary database row (clean snapshot)

| Item | Value | Source |
|---|---|---|
| Logical record key | `inc:INC-0112` | Reg §OD-3 §3a |
| Version identity (W) | `inc:INC-0112@v1` (the single true version, B3) | Reg §OD-3 §3a |
| Presented row | INC-0112 \| tracking-gw \| P1 \| 2026-06-20 \| 2026-06-21 \| capacity \| updated 2026-06-22 | Reg §OD-3 §3a |
| EU identity | `eu:inc:INC-0112:db:0` | Reg §OD-3 §3a |
| Chunk identity | **not specified in Reg**: an opaque salted hash (WM §2); the chunk holds up to 10 rows | — |
| Slot eligibility | yes (`role: current`) | Reg §OD-3 §3a |
| Field facts supported | service, severity, opened, closed, root_cause: five facts. `updated` is the row date, not a fact (BL-2). The original fact IDs are **not stated in Reg** (R2 §2.3 uses F0412–F0416 illustratively). | Reg §OD-3 §3a "five field facts" |

### Example B — resolvable conflict on INC-0112

| Item | Value | Source |
|---|---|---|
| Original row | db:0 as in Example A; `updated` 2026-06-22 | Reg §OD-3 §3a |
| Counter-row `updated` | **2026-06-21**, the only valid resolvable date (interval [max(opened 06-20, closed 06-21), 06-22 − 1 day]) | Reg §D-3 item 5; Reg §0 K-13 |
| Counter-row contested value | **not stated in Reg.** K-13 refers to examples (Ex §2.2, Prop §2.3) that use **P2** with an invalid date. P2 is used here **only** as the value those documents give. | Reg §0 K-13 |
| Why the original wins | same table, same key, same field: the later `updated` (06-22 > 06-21) supersedes (Spec §1.3 rule 1 with A-4; B3) | Reg §D-3 item 5 |
| Authoritative row for `severity` | db:0 (P1) | — |
| Slot credit | db:0: yes (R_INC-0112). Counter-row: none, in any slot and any `conflict_evidence` (resolvable → `conflict_evidence: null`) | Reg §D-4; Spec §6.2 row 1 |
| Non-contested fields | the counter-row textually supports claims about service, opened, closed and root_cause (§9.3), with no slot credit. A claim relying only on its `severity` = P2 is stale-supported → incorrect (Spec §9.3; F-D4-4). | — |
| Count gold (T6 question of §3a) | `answer` 3, the side-0 interpretation, because the policy-preferred value is P1 | derived from Reg §OD-3 §3a membership |

### Example C — genuine conflict on INC-0112

| Item | Value |
|---|---|
| Rows | db:0 (P1, updated 2026-06-22) and db:1 (P2, updated **2026-06-22**) (Reg §OD-3 §3a) |
| Why neither wins | equal `updated` → rule 1 does not decide; rules 2–4 do not apply to records → rule 5, a genuine conflict (B3: "with different values → genuine conflict") |
| Answer representation | `answer_with_conflict`, `gold_values: [2, 3]` |
| Evidence representation | `conflict_evidence: [[db:0], [db:1]]` (sides 0 and 1); `required_evidence` R_INC-0112 = {db:0} only |
| Side coverage | **both sides required**: a supported claim stating P1, citing a chunk holding db:0, and one stating P2, citing a chunk holding db:1. One chunk may hold both (A-2). Side coverage itself is OD-3 (bundle B4, not approved). |
| EU / slot accounting | db:1 is one row EU (`role: conflict`, `slot_eligible: false`). It is in no E\* slot, but it **is** a member of `conflict_evidence[1]`, which Spec §9.1 appends to the alternatives at scoring time (BL-1). |

### Example D — count conflict, INC-0112 (reproduced from Reg §OD-3 §3a)

- **Question:** "How many P1 incidents did `tracking-gw` have opened in 2026-Q2?"
- **Partition:** `incidents/tracking-gw/2026-Q2`. **Index lists:** INC-0101, INC-0107, INC-0112, INC-0113. **Clean gold:** `answer` 3.
- **World-truth row:** `eu:inc:INC-0112:db:0`, P1, opened 2026-06-20, closed 2026-06-21, capacity, updated 2026-06-22; clean / current / slot-eligible.
- **Injected row:** `eu:inc:INC-0112:db:1`, **P2**, same other values, updated 2026-06-22 (equal → rule 5); injected / conflict / not slot-eligible; `counterfact_fields: [severity]`; `field_bindings.severity = F0413x.s11`.
- **Other members:** INC-0101 (P1), INC-0107 (P2), INC-0113 (P1). **Their full rows are not given in Reg.**

| Side | INC-0112 taken as | Qualifying keys | Count |
|---|---|---|---|
| 0 (db:0) | P1 | INC-0101, INC-0112, INC-0113 | 3 |
| 1 (db:1) | P2 | INC-0101, INC-0113 | 2 |

**Gold:**

- `answer_with_conflict`, `gold_values: [2, 3]`
- optional `gold_value_sides: {"3": 0, "2": 1}`
- `conflict_evidence: [[db:0], [db:1]]`
- `required_evidence`: slots I_π, R_INC-0101, R_INC-0107, R_INC-0112 = {db:0}, R_INC-0113

**Required citations per side:**

- side 0 ("3"): the index chunk; the rows of INC-0101, INC-0107 and INC-0113; and db:0;
- side 1 ("2"): the same, with db:1 in place of db:0.

**Contributions:**

| Item | Role |
|---|---|
| Index entry | proves enumeration (U-1, B1) |
| db:0 | fills R_INC-0112 and conflict side 0 |
| db:1 | fills **no** E\* slot, but is conflict side 1, needed for the side-1 count-claim support (Reg §U-1 item 5 clause) and for side coverage (OD-3) |

**Inconsistency inside this Reg example:** "agreeing fields (service, opened, closed, root_cause, updated)" versus "four restating original facts" (BL-2).

---

## 6. Cross-document consistency matrix

| Rule / concept | Owner register | Stage 0 | Stage 1 (Spec) | M1 design | Status | Action |
|---|---|---|---|---|---|---|
| Record / version / EU / chunk terminology | Reg §U-2 table (Record, Record version, Field, Atomic fact, EU, Evidence chunk) | S0 §8.1 EU: "smallest piece … states one fact … a table row/cell set" | §2.1 "An EU is one rendered statement of one fact"; §3.6 chunking | WM §3.4 single `fact_id`; WM §3.3 "`eu` … blocks carry exactly one statement" | **inconsistent** (row EU vs one fact); "presented row" missing | A-6 amendment (proposed); F-U2-1; WM update after approval |
| Whole-EU missing transforms | Reg §U-2 Mechanics "act on **whole EUs only**" | not specified | §5.1 `fatal`: "Delete every EU in one slot … delete EU spans" | Def §1.2 ops (remove_block / remove_document; "no 'modify' op") | consistent | — |
| Conflict-row key reuse | Reg §D-4 item 5 "never a new key" | not specified | §5.2 note "duplicated or contradictory incident row" | not specified (Def §3.5/§3.6 predate rows-as-records) | consistent (Reg, Spec); M1 silent | Def update after approval |
| Conflict-row slot eligibility | Reg §D-4 (a); §17 A-6 "never slot members" | not specified | §2.3 slot = EUs stating the current value; §9.1 appends conflict side slots; Rel includes `conflict_evidence` | not specified | **contradiction (BL-1)** | correct A-6 / D-4 wording |
| Non-partition-field restriction | Reg §D-4 item 5 "(`service`, `opened`)"; §16 I-3 | not specified | not specified | not specified | incomplete (hard-coded; deployments) | F-D4-2 |
| Timestamp precedence | Reg §D-3 item 5 (approved B3); §17 A-4 | S0 §8.3: "If the corpus contains a resolution signal (authority, explicit supersession), gold follows it." | §1.3 rule 1 "the later-dated statement supersedes the earlier one" | not specified for rows | consistent (B3) | apply A-4 later (not B2) |
| Equal-date genuine conflict | Reg §D-3 item 5 "different values → genuine conflict (rule 5)" | S0 §8.3 "Otherwise gold is *report the conflict*" | §1.3 rule 5; §5.1 `genuine` "no precedence-deciding date" | Def §3.6 (text/org placements only) | consistent | — |
| Count distinct-key semantics | Reg §U-1 table "Count … (keys, not rows)"; §17 A-3 | not specified | not specified | not specified | proposal only (B1) | dependency |
| Count completeness | Reg §D-1, §D-1a, §U-1 (B1) | not specified | not specified (no completeness rule) | not specified | proposal only (B1) | dependency |
| Side-specific evidence support | Reg §U-1 item 5 (conflicted-key clause); §17 A-7 | not specified | §6.2 "each cited to its own side" (not checked by §9.4) | not specified | proposal only (B1 / B4) | dependency |
| Full gold recomputation | Reg §16 I-1; §D-4 item 5 | not specified | §5.3 "gold is recomputed for **all 100 questions** in the variant" | Def §4 non-target invariance; Gen S8 (gold for all 100) | consistent; approval scope unclear | **BL-3** |
| Conflict-side coverage scoring | Reg §OD-3; §17 A-10 (B4) | not specified | §9.4 success = type ∧ correct ∧ supported (no side check) | not specified | proposal only (B4) | dependency |
| `updated` as field vs row date | Reg §D-3 (approved: "date this row version was written"); §OD-3 §3a lists it among the agreeing fields | S0 §8.1 "Each EU has … a timestamp" | not specified | not specified | **inconsistent inside Reg (BL-2)** | BL-2 wording |
| Ownership row EU | Reg §U-2 Record row "one row asserts one org fact"; A-6 "asserts every field fact of its row" | not specified | §1.3 rule 4 | WM OD-12 (entity, relation, value) | ill-defined for the "field fact" wording | F-U2-3 |
| Stale-supported counter-row | not specified in D-4 | not specified | §9.3 "policy-dominated side of a resolvable conflict" | not specified | gap in D-4 | F-D4-4 |

---

## 7. Owner decision brief (B2)

1. **Purpose and dependency.** Define evidence units and isolate conflict rows, so that missing transforms, slot accounting and non-target gold stay correct. B2 depends on B3 (approved, scope A). B1 and then B4 depend on B2.
2. **U-2 choices.** No genuine alternatives are needed. The design is sound, and needs only precise wording: BL-2, F-U2-1, F-U2-3, F-U2-4, F-U2-6.
3. **D-4 choices.**
   - The register's options remain: (a) conflict rows fill no E\* slot; (b) allow them and drop affected targets (changes Spec §5.2 counts); (c) allow them and accept side effects (contradicts Spec §5.3).
   - (b) and (c) conflict with committed counts and rules, so only (a) is viable.
   - (a) needs the BL-1 wording, and the scope statement BL-3.
4. **Recommendation (PROPOSED — NOT APPROVED):**
   - Approve U-2 with the BL-2 and F-U2 clarifications.
   - Approve D-4 option (a) with the BL-1 wording, the BL-3 scope, and F-D4-1 to F-D4-4.
5. **Consequences.**
   - **Generator / retriever / evaluator / scorer / validation:** see the §3.3 duty table.
   - **Counts:** no change to 100 / 300 / 292 / 8 / 196, or to runs and calls.
6. **Stage 1 amendment proposals (separate from M1 clarifications):**
   - **A-6** (Spec §2.1): the final corrected proposed wording is in §9.4. It is **not applied**; committed Spec §2.1 is unchanged.

   - Spec §2.3 is covered by A-6's slot clause (Reg §D-4 item 8 "Docs: Spec §2.3").
   - **No other Stage 1 text change** is needed for B2.

   **M1 / register-only clarifications:** F-U2-1, F-U2-3 (register mirror), F-U2-4, F-U2-6, F-U2-7, F-D4-1 to F-D4-4, the BL-2 register wording, and the BL-3 scope sentence.
7. **Owner decisions needed to approve B2:**
   - ☐ U-2 approved with the clarifications listed (BL-2; F-U2-1, -3, -4, -6).
   - ☐ D-4 option (a) approved, with the BL-1 wording and F-D4-1 to F-D4-4.
   - ☐ BL-3 approval scope: B2 includes §16 I-1 and I-3's partition-key clause only. Alternatively, the owner may state a different scope.
   - ☐ Corrected A-6 wording accepted as the proposed Stage 1 amendment text (not applied).
8. **What B2 approval would authorise:**
   - Recording U-2 and D-4 (a) as approved design decisions in the register.
   - Correcting the register wording per BL-1 to BL-3 and the F-items.
   - Opening bundle B1 for decision.

   **What it would not authorise:**
   - Applying any Stage 1 amendment.
   - Editing M1 design documents beyond what the owner separately authorises.
   - The index (D-1), U-1 completeness, D-6 partitions, S-1 to S-4, D-5, or OD-3 side coverage.
   - Any implementation, data, gold, tests, dry-run, or Git operation.

---

## 8. Verdict (superseded by §9.8)

The original verdict of this review was **READY AFTER CLARIFICATION**. See §9.8 for the verdict after the clarification pass.

---

## 9. Clarification pass (revision 2): BL-1, BL-2, BL-3 and the important clarifications

**Status:** PROPOSED — NOT APPROVED. Nothing here is applied.

The owner register (`docs/M1-OWNER-DECISION-REGISTER.md`) is **not** edited by this pass, because it is outside the permitted files. The clarified wording below is what the owner would adopt, by reference, when deciding B2.

**Every clarification is tagged:**

- **[M1]** M1-only wording clarification;
- **[S1-AM]** proposed Stage 1 amendment text (not applied);
- **[DEP: x]** depends on another owner decision.

### 9.1 BL-1 — conflict evidence versus required-evidence slots (resolved)

**Committed wording checked:**

- Spec §2.3: "for each fact on the path, the slot is the set of all EUs that state that fact's **current** value in the presented corpus".
- Spec §9.1: "**Relevant EUs Rel(q):** all EUs in any slot of any alternative, plus all `conflict_evidence` EUs for genuine-conflict instances."
- Spec §9.1: "A slot *s* is **hit** by chunk set S iff s ∩ EU(S) ≠ ∅."
- Spec §9.1 (evidence recall): "For genuine-conflict instances, the conflict side slots are appended to every alternative, since a complete answer needs both sides."
- Spec §9.3: "A claim *k* … is **supported** iff the concatenated text of Cit(k) entails *k*."
- S0 §8.3 (Conflicting): "If the corpus contains a resolution signal (authority, explicit supersession), gold follows it. Otherwise gold is *report the conflict*."

**Clarified rules:**

| # | Rule | Tag |
|---|---|---|
| BL1-1 | An EU created as a counterfact (`role: conflict`), whether a row or a text EU, is **never a member of any question's required-evidence (E\*) slots** (§2.3 slots). This overrides the literal §2.3 inclusion of a counter-row's agreeing current values, which is why it is an amendment. | [S1-AM] via A-6 |
| BL1-2 | For a **genuine-conflict** instance, the counterfact EU **is** a member of that instance's `conflict_evidence` (one side). For a **resolvable** instance, `conflict_evidence` is `null` (Spec §6.2 row 1), and the counter-row is in no conflict side. | [M1]; consistent with committed §6.1 / §6.2 |
| BL1-3 | Committed Spec §9.1 is **unchanged**. Its "conflict side slots" are the `conflict_evidence` sides; they are appended to every alternative **for that genuine-conflict instance only**, when computing evidence recall and complete coverage. `conflict_evidence` EUs are in Rel(q) for evidence precision, exactly as §9.1 states. | consistent with committed §9.1 |
| BL1-4 | Outside BL1-3, a conflict EU receives **no** slot credit: no hit on any E\* slot, for any question or field. | [M1] |
| BL1-5 | **Support is unchanged** (§9.3). A claim citing a chunk that contains a conflict row is supported iff the cited text entails it. A conflict row may therefore support claims about its **non-contested** business fields when its text genuinely states them. Support never confers slot credit. | consistent with committed §9.3; [M1] note |
| BL1-6 | **Chunk co-location confers nothing.** Slot membership is a property of the EU, not of the chunk. A conflict row sharing a chunk with an ordinary slot member does not become slot-eligible, and the ordinary member does not lose eligibility. A §9.1 hit occurs through the ordinary member's EU. | [M1]; consistent with §9.1 "s ∩ EU(S)" |
| BL1-7 | Scoring rules owned by OD-3 / B4 (side coverage, derived gold values, success) are **not** defined or changed here. | [DEP: OD-3 / B4] |

### 9.2 BL-2 — `updated` is row metadata (resolved, within approved B3)

**Committed and approved wording checked:**

- Spec §1.3 rule 1: "Within one source and one `(subject, attribute)`, the later-dated statement supersedes the earlier one."
- Spec §1.3 rule 5: "If none of rules 1–4 decide between two statements, the sources **genuinely conflict**."
- Approved B3, Reg §D-3 item 5: "`updated` is the date this row version was written"; "the later `updated` wins (rule 1)"; "Equal `updated`: with identical values → duplicate (collapsed); with different values → genuine conflict (rule 5)".
- Approved A-4 (scope A): "the date of a row is its `updated` value … `opened`, `closed` and `date` are data, not statement dates."

**Clarified rules.** These do not alter B3; they state consequences of it.

| # | Rule | Tag |
|---|---|---|
| BL2-1 | `updated` is **row-level statement-date metadata**: the row's date for rule 1 (A-4, B3). | consistent with approved B3 |
| BL2-2 | `updated` is **not** a business field and **not** an atomic fact. It is not bound in `field_bindings`, not answerable (no question asks for it), not a predicate field of any question, and never contested. | [M1]; one clause in the A-6 proposal [S1-AM] |
| BL2-3 | **Business fields** are a record's attribute fields: for incidents, `service`, `severity`, `opened`, `closed`, `root_cause` (Spec §1.1 lists these as "Examples of attributes"); for deployments, `service`, `version`, `date`. A counter-row restates every business field except the contested one. `updated` is not one of the restated fields. | [M1] |
| BL2-4 | A **resolvable** record counter-row differs from the true row in **exactly one contested business field**, plus its strictly earlier `updated` (B3 interval). | [M1]; B3 unchanged |
| BL2-5 | A **genuine** record counter-row differs in **exactly one contested business field** and carries the **same** `updated` as the true row. | [M1]; B3 unchanged |
| BL2-6 | Timestamp precedence is **exactly as approved in B3**. Nothing in this pass changes it. | B3 |
| BL2-7 | **Undated `ownership` duplicate rows** (scope A). `ownership` rows carry no `updated`. A genuine org conflict is an undated duplicate `ownership` row for the same (entity, relation), differing **only in its value** (the one fact it asserts). There is no metadata difference. Rule 1 cannot decide (no dates) and rule 4 cannot decide (both in `db`), so rule 5 applies. A resolvable org conflict is **not** a `db` row: it is a text statement ranked below `db` by rule 4 (Reg §D-3 item 5, scope A; Def §3.5 P1). The ownership duplicate row is a conflict EU under BL1-1 and BL1-2. | [M1]; consistent with approved B3 scope A |

### 9.3 BL-3 — exact B2 approval scope over Reg §16 (resolved as a proposed boundary)

| §16 item | Included in B2 approval? | Note |
|---|---|---|
| **I-1** full structural gold recomputation for all 100 questions, per candidate realisation and per combined variant, per seed; with the isolation fields as listed | **Included** | consistent with committed Spec §5.3: "gold is recomputed for **all 100 questions** in the variant" |
| **I-3, first clause:** "Partition-key fields are never contested" | **Included** | the partition-key fields are **defined by D-6** [DEP: D-6]. This pass names no fields; Reg §D-6 is unresolved. |
| I-3, second clause: "at most one count question per partition" | **Not included** | sampling constraint S-1 [DEP: D-5 / dry-run] |
| I-2 reservation unit | Not included | [DEP: B1 / dry-run] |
| I-4 combined-variant retry | Not included | [DEP: dry-run] |
| I-5, I-6 | Not included | descriptive notes |
| S-1, S-2, S-3, S-4 | Not included | [DEP: D-5 / dry-run]. Note that S-3 overlaps the I-3 first clause. B2 includes that clause's content as stated in I-3, not S-3 as a sampling rule. |

**Proposed sentence** for Reg §D-4 item 9, to be adopted with the B2 decision [M1]:

> "B2 approval includes Reg §16 I-1 and the first clause of I-3 ('partition-key fields are never contested'), with partition-key fields as defined by D-6. It does not include I-3's one-count-question-per-partition clause, I-2, I-4, I-5, I-6, S-1 to S-4, or D-5."

### 9.4 Corrected A-6 (final proposed wording) — [S1-AM], NOT APPLIED

> **Spec §2.1 (PROPOSED — NOT APPROVED, NOT APPLIED):** "An EU is one rendered statement. A text EU asserts exactly one atomic fact. A `db` row EU is exactly one presented row of the `incidents` or `deployments` table and asserts every business-field fact of that row; the row's `updated` value is its statement date for rule 1, not a business field and not an atomic fact. An `ownership` row EU is exactly one presented `ownership` row and asserts exactly one fact (entity, relation, value). [Conditional on D-1:] an index EU is exactly one index entry and asserts that partition's membership and completeness. An EU created as a counterfact (role `conflict`) is never a member of any question's required-evidence slots; for a genuine-conflict instance it is a member of that instance's `conflict_evidence`, which is used for scoring as specified in §9.1. Slot membership is a property of an EU, never of the chunk that contains it." (The EU ID form gains record and partition keys.)

**Consistency with committed §9.1:**

- **Rel(q):** A-6 keeps conflict EUs in `conflict_evidence`, so §9.1's "plus all `conflict_evidence` EUs for genuine-conflict instances" still selects them.
- **Recall and coverage:** A-6 removes conflict EUs only from E\* slots, and §9.1's appended "conflict side slots" are the `conflict_evidence` sides. A-6 says they are "used for scoring as specified in §9.1", so §9.1 is not redefined.
- **Hits:** "A slot *s* is **hit** … iff s ∩ EU(S) ≠ ∅" remains EU-based, matching A-6's last sentence.
- **Result:** no conflict was found between A-6 and §9.1.

### 9.5 Important clarifications, sharpened

| ID | Clarification | Tag |
|---|---|---|
| F-U2-1 | **Logical record:** the keyed entity (`inc:INC-0112`). **True version (W):** its single state, with `updated` (B3), e.g. `inc:INC-0112@v1`. **Presented row (P):** one rendered row in a snapshot, either the true version's rendering (`eu:inc:INC-0112:db:0`) or an injected counter-row (`…:db:1`). A row EU is one-to-one with a presented row. A counter-row is **not** a W version. | [M1] |
| F-U2-3 | An `ownership` row EU asserts exactly one fact (entity, relation, value) | [S1-AM] (inside A-6) |
| F-U2-4 | The index EU exists only if D-1 is approved | [DEP: D-1 / B1]; marked in A-6 |
| F-D4-2 | Partition-key fields = those defined by D-6. No names are fixed here. | [DEP: D-6] |
| F-D4-3 | `slot_eligible`, `role`, `origin`, `counterfact_fields`, `field_bindings`, `field_spans`, the `conflict_evidence` membership and every other evaluation or control flag live **only in hidden files**. They are excluded from public documents and chunks (Spec §8.3 L4 whitelist). | [M1] |
| F-D4-4 | **Stale-support mapping.** For a resolvable record conflict, the counter-row's contested binding is "the policy-dominated side of a resolvable conflict" in committed Spec §9.3. A claim that states the counterfact value of the contested field, and whose only entailing EU is that counter-row, makes the answer **stale-supported**: counted incorrect by §9.2 and reported in the stale-citation rate. Claims about non-contested fields are not stale (BL1-5). | [M1]; uses committed §9.3 unchanged |
| F-U2-6 | Chunk co-location confers no slot credit (BL1-6) | [M1] |
| K-10 | M1 text sources keep the **fact-level** model: one text EU asserts exactly one atomic fact (WM §3.4; A-6). This pass does **not** expand OD-5 and does **not** approve composite-statement semantics; OD-5 remains class C, unconfirmed. | [DEP: OD-5] |

### 9.6 Final validation (performed by reading the cited texts)

| # | Check | Result |
|---|---|---|
| 1 | **BL-1, BL-2, BL-3 against the committed wording** (Spec §1.3 rules 1 and 5, §2.3, §5.3, §6.2, §9.1, §9.3; S0 §8.1, §8.3) | **BL-1:** consistent; §9.1 is kept intact (§9.4). **BL-2:** consistent with rules 1 and 5 and with approved B3 / A-4; S0 §8.1's "Each EU has … a timestamp" is not met by undated `ownership` rows, which is recorded as non-blocking (F-U2-8). **BL-3:** consistent with Spec §5.3. |
| 2 | **INC-0112 example (Reg §OD-3 §3a):** db:1 differs from db:0 in exactly one business field (`severity`), with an equal `updated` → genuine (BL2-5). Agreeing business fields: service, opened, closed, root_cause (four). R_INC-0112 = {db:0}; `conflict_evidence` = [[db:0], [db:1]]; gold [2, 3]. | **Consistent under the clarified rules.** One register wording defect remains: "agreeing fields (service, opened, closed, root_cause, **updated**)". It should read "service, opened, closed, root_cause" (BL-2). The register is not editable in this pass, so this is a pending register correction for the B2 decision. |
| 3 | **Example B (resolvable, Reg §D-3 item 5 / K-13):** counter-row `updated` 2026-06-21 < 2026-06-22, plus one contested business field | consistent with BL2-4. The contested value is still not stated in the register (P2 comes from earlier documents only). |
| 4 | **Corrected A-6 vs §9.1** | consistent (§9.4) |
| 5 | **No B2 approval recorded** | confirmed: no approval tick or status was added to this file or any other (§9.7) |
| 6 | **No other decision marked approved** | confirmed by search (§9.7) |
| 7 | **B3 unchanged** (approved, scope A) | confirmed: the register was not edited, and its hash is unchanged (§9.7) |
| 8 | **Only permitted files changed** | see §9.7 |

### 9.7 Verification record

Recorded at the end of the session, from a hash comparison of every working-tree file before and after this pass. See the final report for hashes.

### 9.8 Verdict after the clarification pass

**READY FOR OWNER DECISION**, on the clarified wording in §9.1–§9.5.

**Condition:** the register still carries the pre-clarification wording (A-6 "never slot members"; D-4 "(`service`, `opened`)"; §OD-3 §3a "… root_cause, updated"; no B2 scope sentence). A B2 approval should therefore **adopt §9 of this review by reference**, and authorise the corresponding register corrections.

**Exact owner decisions still required to approve B2:**

1. ☐ Approve **U-2**, with the definitions as clarified in §9.2 (BL-2) and §9.5 (F-U2-1, F-U2-3, F-U2-4, F-U2-6, K-10).
2. ☐ Approve **D-4 option (a)**, with §9.1 (BL-1) and §9.5 (F-D4-2, F-D4-3, F-D4-4).
3. ☐ Approve the **B2 scope over Reg §16** as in §9.3 (BL-3).
4. ☐ Accept the **corrected A-6 text (§9.4)** as the proposed Stage 1 amendment wording. It is not applied.
5. ☐ Authorise the register corrections that follow from 1–4: A-6; D-4 items 5 and 9; §OD-3 §3a agreeing-field list; U-2 rows. This is register wording only.

**Unresolved dependencies:**

- D-1 / U-1 / A-2 (B1);
- D-6 (partition fields);
- OD-3 (B4);
- D-5 and the dry-run (I-2, I-4, S-1 to S-4);
- OD-5;
- the M1 design-document updates (K-10).

**Statement:** no approvals were recorded, and no Stage 1 amendment, M1 design change, implementation, data, gold, test, dry-run or Git operation was performed.
