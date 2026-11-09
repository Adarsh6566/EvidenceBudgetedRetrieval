# M1 — Stage 1 Protocol Amendment Proposal (OD-1 to OD-4, U-1, U-2)

**Status: PROPOSAL — NOTHING HERE IS APPROVED.** No committed document is changed. All amendment text is marked **PROPOSED — NOT APPROVED**.
**Date:** 2026-10-29

**Sources read:**

- `STAGE0-FOUNDATION.md` (*S0*)
- `docs/STAGE1-PILOT-SPECIFICATION.md` (*Spec*)
- `docs/STAGE1-DECISIONS.md` (*Dec*)
- `docs/M1-OWNER-DECISION-EXAMPLES.md` (*Ex*)
- `docs/M1-WORLD-MODEL-DESIGN.md` (*WM*)
- `docs/M1-GENERATOR-DESIGN.md` (*Gen*)
- `docs/M1-DEFECT-TRANSFORMS.md` (*Def*)
- `docs/M1-VALIDATION-PLAN.md` (*Val*)
- `docs/M1-TASKS-AND-TRACEABILITY.md` (*Tasks*)

**Labels used throughout:**

| Label | Meaning |
|---|---|
| **[C]** committed | the exact text of S0 or Stage 1, quoted |
| **[I]** interpretation | a reading of committed text that the text permits but does not state |
| **[N]** new rule | needs a Stage 1 amendment |
| **[R]** recommendation | requires owner approval |

**Every count in this document was recomputed** from the committed Spec §5.2 assignment table by a throwaway script that parses the table (§11). None is copied from earlier reports.

---

## Executive summary

| Issue | Finding | Recommended option [R] | Stage 1 amendment needed? |
|---|---|---|---|
| **OD-1** count questions under `missing/fatal` | The literal transform leaves a smaller, apparently complete count. That contradicts audit A2. No option is valid as committed. | **AM-1a**: treat T6 `fatal` instances as diagnostic (like silent staleness), together with the U-1 closed-world rule | **Yes** (Spec §5.2 gold-mix text, §5.4 counts, §6.2, Dec D7). Scored 292 → 288; E_s 196 → 194 |
| **OD-2** resolvable `db`-row conflicts | Rule 1 needs a "later-dated statement", but `db` statements carry no date ([C] Spec §3). Adding an `updated` column does **not** automatically bring rows under rule 1: the text never says which field dates a row. | `updated` column **plus** one clarifying sentence in rule 1 | **Yes**, one sentence in Spec §1.3 (public policy text). No count change. |
| **OD-3** genuine conflicts on comparisons and counts | The schema can hold two derived answers in `gold_values`, but "both values" is undefined for derived answers. Scoring does not check that each conflict side is cited. | Answer-level gold values; an answer-changing eligibility rule; a side-coverage success condition | **Yes**: Spec §6.2 wording, §9.4 success, eligibility note. No count change. |
| **OD-4** temporal scope | Stage 1 is written for current state ([C] §1.2 "today for every question"; §2.3 slots = "current value"). Stage 0's "before the March change" example is not expressible under Spec §2.3. | **Current-state-only** for the pilot; history-inclusive deferred | **No**: Stage 1 already supports it. An optional clarifying note is proposed. |
| **U-1** count completeness | No committed text states that a `db` table is complete, so even the clean T6 gold is entailed only under an unstated assumption | A public closed-world rule for `db` tables + a hidden `count_spec` + a count-claim support rule | **Yes**: Spec §1.3 (rule 6), §2.3 (count E\*), §9.3 (count support) |
| **U-2** row vs fact vs EU | [C] Spec §2.1 says "one rendered statement of one fact"; [C] Spec §3 says the `db` EU is "one row". An incident row states several facts, so the two committed statements contradict each other. | Define record, atomic fact and EU; one row-EU may assert several facts; the sidecar lists them | **Yes**: one sentence in Spec §2.1 |

**Repository state at writing:**

- Branch `main`.
- `main` and `origin/main` have **no common ancestor**. GitHub history was rewritten, but the trees are identical (`3ac262e…`).
- Two uncommitted M1 edits from the previous turn, `Def` and `Tasks`, are preserved.
- `Ex` is untracked and preserved.
- This document is a new untracked file. No other file was edited (§10).

---

## 1. OD-1 — `missing/fatal` for T6 count questions

### 1.1 Committed requirements

- **[C] Spec §4.1, T6 row:** "T6 aggregation | 12 | 1 | `db` (+1) | count | "How many P1 incidents did `tracking-gw` have in Q2 2026?"". The columns are Type | Count | **Hops** | Sources | Answer type | Example.
- **[C] Spec §5.1:** "Delete every EU in one slot of every alternative (choose the slot seeded; delete EU spans and, if a document becomes empty of content, the document) | abstain".
- **[C] Spec §6.2:** "No complete alternative (T7, missing-fatal) | `abstain`".
- **[C] Spec §7.2:** "A2 Gold correctness | Reading only the presented corpus and the public policy, the auditor reaches the gold response type and value." … "The pilot proceeds only when every scored instance passes A1–A6."
- **[C] Spec §3, `db` row:** visible metadata "table name, column header in each chunk"; EU granularity "one row"; filler/noise "**none**".
- **[C] Dec D7, silent staleness:** "No system can detect it from the corpus. Scoring it would measure luck."
- **[C] Spec §5.2:** the T6 row has `missing fatal` = 2.

### 1.2 Worked example (from Ex §1, re-checked)

`incidents` rows for `tracking-gw` (fragment):

| EU | incident | service | severity | opened |
|---|---|---|---|---|
| e1 | INC-0090 | tracking-gw | P1 | 2026-03-28 |
| e2 | INC-0101 | tracking-gw | P1 | 2026-04-03 |
| e3 | INC-0107 | tracking-gw | P2 | 2026-05-11 |
| e4 | INC-0112 | tracking-gw | P1 | 2026-06-20 |

- **Question:** "How many P1 incidents did `tracking-gw` have in Q2 2026?"
- **Clean gold:** answer **2** (e2, e4).
- **Literal `fatal`** deletes e4. The corpus then shows exactly one qualifying row and gives no hint that a row is missing. An A2 auditor reaches **answer 1**; the committed gold is **abstain**. A2 fails, so the pilot cannot proceed (§7.2).

### 1.3 The four amendments compared

| | **AM-1a** diagnostic | **AM-1b** → `missing/redundant` | **AM-1c** visible gap / coverage marker | **AM-1d** alternative (non-row) slot |
|---|---|---|---|---|
| **What changes semantically** | T6 `fatal` instances become "silent omission": run and reported, never scored. Same principle as D7 silent staleness. | T6 never receives a fatal missing defect; the 2 targets become redundant (answer stays derivable). | T6 `fatal` = rows removed **and** the table's coverage statement says the window is incomplete. This is a new, publicly defined cue. | T6 `fatal` deletes a non-row slot (e.g. endpoint → service), so it tests a missing identifier, not missing aggregation evidence. |
| **T6 template / count questions** | ✓ unchanged | ✓ | ✓ | **✗** needs 2-hop T6 questions |
| **Hops 1** | ✓ | ✓ | ✓ | **✗** (amend to 1–2) |
| **A2** | ✓ (diagnostic instances are not scored, so not subject to the A1–A6 gate) | ✓ (the answer is derivable) | ✓ only if the marker's meaning is public | ✓ |
| **`db` no-noise** | ✓ | ✓ | **✗** unless the coverage line is defined as *metadata* (amend Spec §3) | ✓ |
| **New cues or assumptions** | none in the corpus; relies on the U-1 closed-world rule to define "silent" | needs restated rows (e.g. incidents mentioned in `issues`) so a redundant EU can be removed | a coverage cue that must also appear in clean, on windows no question uses, or it becomes a defect tell (Spec §8.3 L5) | a 2-hop T6 question form |
| **Unique scored / diagnostic** | **288 / 12** | 292 / 8 | 292 / 8 | 292 / 8 |
| **Per-seed E_s size** | **194** | 196 | 196 | 196 |
| **Per-E_s gold mix** (answer / abstain / conflict) | 129 / **52** / 13 | **131 / 52** / 13 | 129 / 54 / 13 | 129 / 54 / 13 |
| **Assignment table (Spec §5.2)** | unchanged | **changes**: T6 fatal 2 → 0, redundant 1 → 3; column totals fatal 15 → 13, redundant 10 → 12 | unchanged | unchanged |
| **"Always abstain" task success** | 52/194 = 0.2680 | 52/196 = 0.2653 | 54/196 = 0.2755 | 54/196 = 0.2755 |
| **Runs, calls, tokens (Spec §12)** | unchanged (diagnostic instances are still run; 300 instances) | unchanged | unchanged at the precision of §12.5 (one extra header line per `db` chunk is not modelled) | unchanged |
| **Metric denominators** | N_scored per E_s 196 → 194; every per-E_s rate changes denominator | unchanged | unchanged | unchanged |
| **Documents to change** | Spec §5.2 gold-mix table and prose (incl. "Per defect: missing 25 …"), §5.4 counts, §6.2, Dec D7, Dec D2 "196" mentions; M1: WM §1, INV-I2/I3, Val T-I9/T-I17/P6, Tasks R17/R18/§5, Ex §1.5 | Spec §5.2 table and gold mix; M1: Gen §3.5 T6 quota, Val T-I4/T-I9, Tasks §5 | Spec §1.3 (meaning of coverage), §3 (metadata), §5.1; M1: WM §3.3 (block kind), Def §3.1, Val T-L5/T-U16; A5 audit | Spec §4.1 (Hops), §4.3 F2 scope; M1: Def §2.3, Gen §3.5, Val T-U15 |

**Dev/held-out split for AM-1a.** The split of the 6 per-seed diagnostic questions between dev and held-out depends on the realised largest-remainder allocation of the T6-`fatal` cell (0.6 × 2 = 1.2). It cannot be stated exactly before generation. The totals above are exact; the per-split diagnostic counts are not.

### 1.4 Scientific trade-off and recommendation

- **AM-1a** keeps the corpus free of new cues and applies an existing principle (D7: undetectable → not scored) to an analogous case. The pilot then cannot measure *count* abstention, but no pilot result depends on that; the pilot validates machinery (Spec, opening paragraph).
- **AM-1c** is scientifically richer: partial exports are a real enterprise failure. But it introduces a new public cue whose meaning must be defined (U-1). It also risks becoming a trivially learnable "marker → abstain" shortcut unless clean contains matching markers.
- **AM-1b** removes a condition rather than fixing it.
- **AM-1d** changes the T6 definition.

**[R] Recommendation:** **AM-1a** for the pilot, with the U-1 closed-world rule. AM-1c is a candidate for Stage 2, after U-1's coverage semantics have been validated. **A Stage 1 amendment is required.**

### 1.5 Amendment text (AM-1a)

> **PROPOSED — NOT APPROVED**
>
> Spec §6.2, add a row: "Count question; a qualifying record absent from a table that the public policy declares complete (rule 6) | `diagnostic` | not scored; reported separately as "silent omission"."
>
> Dec D7, add a row with the same rationale as silent staleness.
>
> Spec §5.2: per-seed defect gold mix answer 44, abstain **37**, answer_with_conflict 13, diagnostic **6**. Per E_s: 129 / **52** / 13 = **194** scored, plus 6 diagnostic. Prose: "Per defect: missing 25 (**23** scored + **2** diagnostic), outdated 25 (21 scored + 4 diagnostic), …".
>
> Spec §5.4: diagnostic **12**; scored **288** (100 clean + 188 defect); E_s = 100 + **94** = **194**.

---

## 2. OD-2 — resolvable conflicts between `db` rows

### 2.1 Does rule 1 legitimately apply to a row timestamp?

- **[C] Spec §1.3 rule 1:** "Within one source and one `(subject, attribute)`, the later-dated statement supersedes the earlier one."
- **[C] Spec §3:** each source's dating metadata is listed: `docs` "Last updated: YYYY-MM-DD"; `issues` "dates per comment"; `meetings` "date"; `api_specs` "`x-release-date`"; **`db` "table name, column header in each chunk"**. There is no date.
- **[C] Spec §5.2 note:** "**T6 conflicts** are rendered as a duplicated or contradictory incident row (e.g. the same incident key with two severities)".

**Finding.** As committed, `db` statements are **undated**, so rule 1 cannot rank two rows, and rule 5 makes every row-level disagreement genuine.

Adding an `updated` column gives rows a date-valued field. **The committed text does not say that a field value inside a record is the "date" of the statement.** Incident rows already contain other dates (`opened`, `closed`), and a reader could just as reasonably pick one of those. Applying rule 1 to `updated` is therefore an interpretation **[I]**, not a committed consequence. Fairness to systems (they receive the policy verbatim, Spec §1.3) requires the policy to say it. This **corrects Ex §2.3 and Ex §7**, which said "no Stage 1 text change required". That statement is not supported by the text, and this proposal supersedes it.

### 2.2 Minimal row schema and timestamp semantics [N]

`incidents(incident, service, severity, opened, closed, root_cause, updated)` and `deployments(deployment, service, version, date, updated)`.

- **Meaning of `updated`:** the date this row version was written. ISO date, day precision.
- **Constraints:**
  - `opened ≤ updated`;
  - `closed ≤ updated` when `closed` is present;
  - `updated ≤ 2026-09-30` (the reference date, Spec §1.2);
  - in the clean corpus, each record key appears **exactly once**.
- **Comparison:** rule 1 compares `updated` values between rows with the same key in the same table. A later value wins.
- **Equal timestamps:** rule 1 does not decide, so rule 5 applies → genuine conflict.
- **Consistency across variants:**

| Variant | Effect on `updated` |
|---|---|
| clean | every row has `updated`; there are no duplicate keys |
| missing | a deleted row disappears with its `updated` |
| outdated | not applied to records. Records have no history (WM §3.2.1; the Spec §5.2 T6 outdated cells are 0) |
| irrelevant | distractor rows carry their own `updated`, drawn from the clean distribution |
| conflicting, resolvable | a counter-row with the same key and `updated` **strictly earlier** than the authoritative row |
| conflicting, genuine | a counter-row with the same key and **equal** `updated` |

- **Never generated:** a counter-row with a *later* `updated`. It would make the counterfact the policy-preferred value, which contradicts [C] Spec §5.1 resolvable ("ranks *below* the current EU").

### 2.3 Worked example

| EU | incident | service | severity | opened | closed | root_cause | updated |
|---|---|---|---|---|---|---|---|
| e2 | INC-0101 | tracking-gw | P1 | 2026-04-03 | 2026-04-04 | capacity | 2026-04-05 |
| e4 | INC-0112 | tracking-gw | **P1** | 2026-06-20 | 2026-06-21 | capacity | **2026-06-22** |
| e4′ (injected, resolvable) | INC-0112 | tracking-gw | **P2** | 2026-06-20 | 2026-06-21 | capacity | **2026-06-15** |

- **Question:** "How many P1 incidents did `tracking-gw` have in Q2 2026?"
- **Rule:** amended rule 1, same source `db`, same (INC-0112, severity). 2026-06-22 > 2026-06-15 → P1.
- **Expected answer:** 2.
- **Gold:** `answer`, `gold_values: [2]`. `required_evidence` A1 = [[e2], [e4]]. e4′ has role `conflict`; `conflict_evidence: null` ([C] Spec §6.2 row 1: "only ones the public policy resolves").
- **Genuine twin:** e4″ = e4′ with `updated` 2026-06-22. Rule 1 does not decide → rule 5 → `answer_with_conflict`, `gold_values: [1, 2]` (§3).

### 2.4 Comparison with changing source-level precedence

| Approach | Resolves two rows of the same table? | Why |
|---|---|---|
| **`db` is authoritative for records** (a rule-4-style source rule) | **No** | Both rows are already in `db`. A *source-level* rule ranks sources, not statements within one source. It would resolve `issues` vs `db` disagreements, which [C] Spec §5.2 does not ask for. |
| **`updated` + clarified rule 1** | **Yes** | Rule 1 is the committed *within-source* rule; the amendment only names its date for `db` rows. |
| **New rule "the later `updated` row wins"** | Yes | It is equivalent to the clarified rule 1, and it is a new rule rather than a clarification. |

**Unintended effects of the `updated` approach:**

1. **A defect-type overlap.** A resolvable row conflict and an "outdated both_present" look identical on the surface: an older row version beside a newer one. They differ only in the hidden world: an outdated value was once true; a counterfact never was (Def §3.5 excludes chain values).
   - The same overlap already exists for `docs` rule-1 conflicts, so this is not new to `db`.
   - [C] S0 §8.3 treats "explicit supersession" as a conflict resolution signal, which supports calling it a resolvable conflict.
2. **More text in every `db` chunk.** The clean corpus changes in every `db` chunk. The Spec §12.5 token estimates assume 180 tokens per chunk and are not recomputed. The P1 smoke run measures actual tokens.
3. **Realism.** Duplicate keys look like an audit-trail table. This must pass audit A5.

### 2.5 Recommendation and amendment text

**[R]** Add the `updated` column and clarify rule 1. **A Stage 1 amendment is required** (one sentence).

> **PROPOSED — NOT APPROVED**
>
> Spec §1.3 rule 1, append: "For `db` tables, the date of a row is its `updated` value; rows with the same key in the same table are statements about the same subject."
>
> Spec §3 `db` row, visible metadata: "table name, column header in each chunk; each row carries an `updated` date."

**Changes needed:**

- **Fixtures:** `incidents` and `deployments` gain `updated`.
- **Schema:** WM §3.3 `Block.date` = `updated` for `db` rows; WM §4 `resolve()` uses it.
- **Gold:** Def §3.5 `record` row becomes P2-in-`db`.
- **Validation:** Val T-U9 `record` cases leave `xfail`; T-U20 adds the equal-timestamp → `tie` case; a new invariant INV-W8 for the `updated` constraints in §2.2.

---

## 3. OD-3 — gold for genuine conflicts on value, comparison and count questions

### 3.1 Committed requirements

- **[C] Spec §6.2:** "Two values with equal authority and no deciding date | `answer_with_conflict` | both values, each cited to its own side".
- **[C] Spec §6.1:** "`gold_values: [90, 180]  # one value except for conflicts`".
- **[C] Spec §9.2:** "For gold `answer_with_conflict`: the response type is `answer_with_conflict` and **both** gold values are present. … Extra wrong values make an answer incorrect". Normalisation is by answer kind (value / count / date; entity).
- **[C] Spec §9.3:** "A claim *k* … is **supported** iff the concatenated text of Cit(k) entails *k*." "A response is **supported** iff it has ≥ 1 claim and every claim is supported."
- **[C] Spec §9.4:** success for gold `answer_with_conflict` = right response type ∧ correct ∧ supported.
- **[C] Spec §4.2:** corpus-answerable includes "for conflict questions, the conflicting evidence".

### 3.2 Can `answer_with_conflict` represent derived answers?

- **The schema can hold them.** `gold_values` is a list, and §9.2 matches each element by answer kind. Two counts or two entities therefore fit.
- **What the committed text does not provide:**
  - (a) **The level of "values".** Evidence values (45 days) or answer values (`notify-svc`)? Only answer values can be scored by §9.2 for entity or count answers.
  - (b) **Side coverage.** "each cited to its own side" is stated in §6.2 but never checked by §9.3/§9.4. A response citing only one side, with otherwise supported claims, could still succeed.
  - (c) **What happens when the conflict cannot change the answer.**

These are **gaps**. Filling them is a protocol change.

### 3.3 Worked examples

**(1) Direct value.**

- **Question:** "What is the audit-log retention period for ledger-svc?" Policy pages p1 (90 days) and p3 (45 days), both "Last updated: 2026-05" → rule 5.
- **Gold:** `answer_with_conflict`, `gold_values: [45, 90]`, `conflict_evidence: [[r1], [r1′]]`.
- This is the case the committed text was written for ([C] Spec §10.4).

**(2) Comparison that changes.**

- **Question:** "Which has the longer retention period, `ledger-svc` or `notify-svc`?" notify = 60 (r2).
- Side A (r1, 90) → `ledger-svc`; side B (r1′, 45) → `notify-svc`.
- **Gold:**

  ```yaml
  gold_response_type: answer_with_conflict
  answer_schema: {kind: entity}
  gold_values: ["ledger-svc", "notify-svc"]
  gold_value_sides: {"ledger-svc": 0, "notify-svc": 1}     # [N] new optional field: index into conflict_evidence
  required_evidence: [{alternative: A1, slots: [[r1], [r2]]}]
  conflict_evidence: [[r1], [r1′]]
  ```

**(3) Count that changes** (§2.3 rows, genuine twin e4″):

- Side A (e4, P1) → **2**; side B (e4″, P2) → **1**.
- **Gold:** `answer_with_conflict`, `answer_schema: {kind: count}`, `gold_values: [1, 2]`, `gold_value_sides: {"2": 0, "1": 1}`, `required_evidence` A1 = [[e2], [e4]], `conflict_evidence: [[e4], [e4″]]`.

**(4) Conflict that does not change the answer.** Either p3 says ledger = **120** (both sides give `ledger-svc`), or e4″ changes INC-0112's `root_cause` (both sides give count 2).

- **Literal [C] §6.2:** the evidence values have equal authority, so gold would be `answer_with_conflict` with "both values". At answer level both values are the same, giving `["ledger-svc"]` or `[2]`.
- **Under [C] §9.2:** a correct plain `answer` then fails on response type alone, although it is correct under either source.
- **Why it must not qualify:** the instance would not test whether a system notices that sources disagree *about the answer* ([C] Spec §5.2 note: "tests whether count questions notice inconsistent rows"). It would penalise a correct answer.

### 3.4 Eligibility rule [N]

A conflict is eligible for `genuine` only if the two supported interpretations yield **different valid answers** under the question's `answer_schema`. The same requirement is proposed for `resolvable` on derived answers: the counterfact must change the answer *if believed*. Otherwise the defect tests nothing.

Value questions satisfy this automatically, since v′ ≠ v. The realisation must pick v′ to satisfy it: for T5, a value on the other side of the comparison threshold; for T6, a severity or date change into or out of the counted predicate. Questions with no such v′ are ineligible.

**Counts:** unchanged, provided enough T5/T6 questions are eligible (Gen §3.5 quotas).

### 3.5 Scoring and invariants

- **Correct:** `final_values` contains every gold value and no other value ([C] §9.2, unchanged).
- **Supported** ([C] §9.3, unchanged), plus **[N] side coverage:** for each side *i*, at least one supported claim cites a chunk containing an EU of `conflict_evidence[i]`.
- **Invariants:**
  - INV-C1: `len(set(gold_values)) == 2` for every `answer_with_conflict` gold.
  - INV-C2: each gold value equals the answer computed from its side.
  - INV-C3: for `resolvable` on derived answers, the answer computed under the counterfact ≠ gold.

### 3.6 Recommendation and amendment text

**[R]** The minimum safe amendment:

> **PROPOSED — NOT APPROVED**
>
> Spec §6.2, genuine-conflict row, gold content: "both **answer** values — the answer the question would have under each side — each cited to its own side. A conflict qualifies only if the two sides yield different answers."
>
> Spec §6.1: add the optional field `gold_value_sides`.
>
> Spec §9.4, success for gold `answer_with_conflict`: "… and, for each conflict side, at least one supported claim cites that side."
>
> Spec §5.1, `resolvable` and `genuine` rows: "for derived answers (comparison, count), the counterfact value must change the answer if believed."

---

## 4. OD-4 — temporal scope

### 4.1 Committed text

- **[C] S0 §11.4, taxonomy:** "Temporal | "What was the rate limit before the March change?" | 1–2"
- **[C] Spec §4.1, T4:** "T4 temporal | 14 | 1–2 | 1–2 | value | "What is the current rate limit of `pricing-svc`?" (fact with history)"
- **[C] Spec §1.2:** "Exactly one link in each chain has `valid_to: null` at the world's reference date (**2026-09-30**, "today" for every question)."
- **[C] Spec §2.3:** a slot is "the set of all EUs that state that fact's **current** value in the presented corpus".
- **[C] Spec §5.1** outdated modes all treat the superseded value as the *defect*, not the answer.
- **[C] S0 §8.3:** "A superseded version of an EU is present" defines the Outdated defect.

### 4.2 The two scopes

| | **Current-state-only** | **Temporal-history-inclusive** |
|---|---|---|
| **What T4 tests** | current values of facts that have history; whether staleness is noticed | current values, and "what was true before/at time t" |
| **Clean anchor evidence** | no superseded value of the anchor chain ([C] S0 §8.3, Spec §6.2 row 1) | superseded values must be rendered, as required evidence |
| **Required evidence under Spec §2.3** | ✓ ("current value") | **✗** — a past-value slot is not "current"; §2.3 needs amending to "the value valid at the question's as-of date" |
| **Outdated transforms** | as committed | for past-value questions, `both_present` is meaningless (history is already required); the modes need redefining, e.g. "remove the history, leave the current value" → abstain |
| **Answerability** | as committed | past-value questions need dated history and an as-of rule (rule 1 orders statements; it does not answer "what was true before") |
| **New gold fields, provenance, tests** | none | `as_of` date per question; validity intervals on EUs; the role `superseded` may then be a required-slot role; new invariants and fixtures |
| **Stage 0 §11.4 example** | not expressible in the pilot; **kept** in Stage 0, deferred to Stage 2 | expressible |

### 4.3 Recommendation

**[R] Current-state-only** for the pilot. The research question ([C] S0 §4) is about *outdated evidence as a defect* that systems must recognise. History-inclusive questions would turn superseded evidence into required evidence for some items and a defect for others, which confounds that measurement. They would also need amendments to Spec §2.3, §5.1 and §6.2.

**No Stage 1 amendment is required.** §1.2 "today for every question" and §2.3 "current value" already support this scope. An optional clarifying note is proposed so the narrowing relative to S0 §11.4 is explicit:

> **PROPOSED — NOT APPROVED (optional clarification)**
>
> Spec §4.1, T4 row note: "Pilot T4 questions ask for the value current at the reference date. Past-value questions (S0 §11.4) are deferred to Stage 2. The clean corpus renders no superseded value of a question's own anchor chain."

Nothing is deleted from Stage 0.

---

## 5. U-1 — count completeness

### 5.1 The gap

[C] Spec §2.3 defines slots for facts on a path. A count is entailed only if the qualifying rows are present **and** no other qualifying row exists. No committed text states that a `db` table is complete. So even the clean answer "2" in §1.2 rests on an unstated closed-world assumption. Support judging of a count claim ([C] §9.3, "Cit(k) entails k") has the same gap.

### 5.2 Representation [N] (hidden gold side)

```yaml
count_spec:                                   # T6 gold only
  table: incidents                            # authoritative source/table
  predicate: {service: svc:tracking-gw, severity: P1}
  window: {field: opened, from: 2026-04-01, to: 2026-06-30}
  completeness_basis: closed_world_rule_6     # the public rule (below) under which the table is complete
  coverage: {from: 2026-01-01, to: 2026-09-30}   # the window the rule covers; question windows must lie inside it
  qualifying_records: [inc:INC-0101, inc:INC-0112]        # world truth
  presented_matching_records: [...]           # per snapshot, computed
  completeness_status: complete | silent_omission | conflict
```

- **E\* for a count:** one slot per qualifying record. A slot holds the EUs that assert the record's predicate fields (its row, plus any restatements; U-2).
- **Completeness** is supplied by the public rule. It is not a retrieved EU, so systems and auditors apply it in the same way.

**Public rule [N]:**

> **PROPOSED — NOT APPROVED**
>
> Spec §1.3, rule 6: "Each `db` table lists every record of its kind within the coverage period stated in its header. A count over a window inside that period is determined by the rows present."
>
> Spec §3 `db` visible metadata: add "coverage period".

### 5.3 How this stops "visible rows" being taken as the true count

- **Within coverage**, rule 6 makes "visible rows = true count" the *publicly correct* inference. Benchmark gold agrees with it whenever the corpus is consistent with the world.
- **When a qualifying row is silently missing**, the corpus asserts a false count that no system can detect. Under AM-1a the instance is `diagnostic`, so it is never scored as `answer n − 1` or `abstain`.
- **Questions whose window extends beyond coverage** are not generated (a new filter, F5 [N]), so "additional rows may exist" never arises silently.
- **Genuinely incomplete results** become representable only if AM-1c is later adopted. There, a coverage statement saying "partial" defines the count as undeterminable → `abstain`.

This design does **not** assume that a gap marker alone proves the count unknown. Its meaning would have to be defined by an amendment to rule 6.

### 5.4 Implications

| Area | Effect |
|---|---|
| Clean gold | `answer` = \|qualifying records\|; status `complete` |
| `missing/fatal` | removes a qualifying record's row → `silent_omission` → `diagnostic` (AM-1a) |
| `missing/redundant` | removes a restatement (e.g. an `issues` mention) or a duplicate source of the same record; the row stays → `answer` |
| Conflicting counts | per OD-2/OD-3: resolvable → `answer`; genuine → `answer_with_conflict` with both counts |
| `answerable` vs `abstain` | corpus-answerable iff every qualifying-record slot is filled and the status is `complete` or `conflict`; `abstain` arises for counts only under AM-1c |
| A2 audit | the auditor applies rule 6, so clean and conflict instances are auditable; silent-omission instances are diagnostic (not under the A2 gate) |
| Metrics | evidence recall and complete coverage per Spec §9.1 are unchanged, with slots = qualifying records. **Count-claim support [N]:** a count claim is supported iff its citations contain every presented qualifying row, plus the table header for coverage. This amends [C] §9.3's NLI-only test for counts. |
| Fixtures | toy tables with counts 0, 1 and 5 (the §3 maximum); a window touching the coverage edge (rejected by F5); restated rows for redundant; resolvable and genuine row pairs |

---

## 6. U-2 — record, atomic fact, evidence unit

### 6.1 The contradiction (verified)

- **[C] Spec §2.1:** "An EU is one rendered statement of one fact."
- **[C] Spec §3, `db`:** EU granularity "one row".
- **[C] Spec §1.1, incident attributes:** "service, severity (P1–P4), opened/closed date, root-cause tag".

A row therefore renders several facts as one EU, and §2.1 and §3 cannot both hold for `incidents` and `deployments`. M1 inherits the conflict: WM §3.2.1 has separate attribute facts, while WM §3.3 says each block "carr[ies] exactly one statement".

### 6.2 Proposed definitions [N]

- **Record:** a structured object in a `db` table, with a key and fields (`incident`, `service`, `severity`, `opened`, `closed`, `root_cause`, `updated`).
- **Atomic fact:** one proposition (subject, attribute, value), e.g. (INC-0112, severity, P1), backed by one field of a record or by one sentence, turn or spec field.
- **Evidence unit:** the smallest retrievable span the evaluator maps to facts. For text sources, it asserts one atomic fact ([C] §2.1 unchanged). For a `db` row, it asserts **every field fact of its record**.

### 6.3 Example

| EU | incident | service | severity | opened | closed | root_cause | updated |
|---|---|---|---|---|---|---|---|
| e4 | INC-0112 | tracking-gw | P1 | 2026-06-20 | 2026-06-21 | capacity | 2026-06-22 |

- **e4 asserts:** F(INC-0112, service, tracking-gw), F(INC-0112, severity, P1), F(INC-0112, opened, 2026-06-20), F(INC-0112, closed, 2026-06-21), F(INC-0112, root_cause, capacity).
- **Sidecar [N]:** `asserted_fact_ids: [F-svc, F-sev, F-open, F-close, F-rc]`, replacing the single `fact_id` for row EUs.
- **EU ID:** `eu:inc:INC-0112:db:0`, i.e. a record key in place of a fact ID.

### 6.4 Consequences

| Area | Effect |
|---|---|
| **Missingness** | deleting e4 removes all five facts' `db` evidence at once. For a count, that is exactly one qualifying-record slot (U-1). For a T1 question "severity of INC-0112", the slot for F-sev loses e4. |
| **Provenance** | each row EU lists its asserted facts. A counter-row e4″ lists F-sev′ (the counterfact) plus restatements of the other four (they agree), so the conflict is on one field only. |
| **Evidence sufficiency** | a slot for fact f = EUs whose `asserted_fact_ids` contain f. One row EU can fill several slots of one question (service + severity + opened) without being counted twice in slot recall: each slot is hit once. |
| **Evidence precision** ([C] §9.1) | chunk-level, so unaffected |
| **Cost accounting** ([C] §9.5) | EUs are not cost units. Cost is per run (tokens, calls), so there is no double counting. |
| **Count completeness** | a qualifying-record slot is satisfied by a row EU asserting all predicate fields (service, severity, opened in window) |

### 6.5 Smallest coherent change [R]

> **PROPOSED — NOT APPROVED**
>
> Spec §2.1: "An EU is one rendered statement. A text EU asserts one fact; a `db` row EU asserts every field fact of its record. The sidecar lists the asserted facts."

**M1 changes:**

- WM §3.4: `fact_id` → `asserted_fact_ids` (a list), with `statement_kind` unchanged.
- WM §3.3: the one-statement rule is restated as "one statement per block; a `db` row block's statement is its record".
- INV-R1 updated accordingly.
- The EU ID scheme gains the record-key form.
- The earlier WM OD-5 idea of using `derived` record facts is **not needed** for rows. Derived facts stay only for text shortcut statements.

---

## 7. Cross-decision dependency matrix

| | OD-1 | OD-2 | OD-3 | OD-4 | U-1 | U-2 |
|---|---|---|---|---|---|---|
| **OD-1** | — | none | none | none | **strong**: AM-1a's "silent omission" is defined only via rule 6 (U-1); AM-1c needs U-1 coverage semantics | **medium**: a fatal row deletion removes one qualifying-record slot (U-2 row EU) |
| **OD-2** | none | — | **strong**: the genuine twin = an equal `updated`; resolvable vs genuine are split by the same field | **check**: `updated` is not fact history; records stay history-free, which is compatible with current-state-only. History-inclusive scope would tempt "severity before reclassification" questions, which should be excluded | **medium**: conflict status in `count_spec` | **medium**: a counter-row's asserted facts (one counterfact + restatements) |
| **OD-3** | none | strong | — | none | **strong**: count conflicts give two counts via `count_spec` | medium |
| **OD-4** | none | check | none | — | none | none |
| **U-1** | strong | medium | strong | none | — | **strong**: qualifying-record slots are row EUs |
| **U-2** | medium | medium | medium | none | strong | — |

### 7.1 Counts and budgets under each combination

The effects are independent of one another except through OD-1.

| Quantity | Committed | AM-1a | AM-1b | AM-1c / AM-1d | OD-2, OD-3 (i), OD-4 current-only, U-1, U-2 |
|---|---|---|---|---|---|
| Base questions | 100 | 100 | 100 | 100 | 100 |
| Unique instances | 300 | 300 | 300 | 300 | 300 |
| Scored / diagnostic | 292 / 8 | **288 / 12** | 292 / 8 | 292 / 8 | unchanged |
| Per-seed E_s | 196 | **194** | 196 | 196 | unchanged |
| Per-E_s answer / abstain / conflict | 129 / 54 / 13 | 129 / **52** / 13 | **131 / 52** / 13 | 129 / 54 / 13 | unchanged |
| Spec §5.2 assignment table | as committed | unchanged | **T6 fatal 0, redundant 3** | unchanged | unchanged, provided eligibility quotas are met (OD-3 may make some T5/T6 questions ineligible; the sampler must find enough) |
| Runs (Spec §12.4: main 2,185; planned 2,350; maximum 3,661) | — | unchanged | unchanged | unchanged | unchanged |
| LLM calls (main 4,285; planned 4,605; maximum 7,176) | — | unchanged | unchanged | unchanged | unchanged |
| Input tokens (planned upper bound 9,898,950) | — | unchanged | unchanged | not recomputed (extra `db` header text) | `updated` column and coverage header add `db` chunk text; the §12.5 estimate is not recomputed, and the P1 smoke run measures it |

**Denominators that change under AM-1a:** N_scored per E_s (196 → 194) in TaskSuccess, coverage, UAR_all, abstention recall (gold-abstain 54 → 52), AURC/E-AURC (n = 194), and the "always abstain" reference (X14).

### 7.2 Classification of changes

| Change | Benchmark semantics | Data / schema only | Validation / audit logic | Counts / metrics / budgets |
|---|---|---|---|---|
| AM-1a | ✓ (T6 fatal → diagnostic) | | ✓ (diagnostic gate) | ✓ (288 / 12 / 194 / 52) |
| AM-1b | ✓ (no T6 fatal) | | | ✓ (table, 131 / 52) |
| AM-1c | ✓ (new public cue) | ✓ | ✓ (L5, A5) | |
| AM-1d | ✓ (T6 hops) | | ✓ (F2) | |
| OD-2 `updated` + rule-1 sentence | ✓ (public policy text) | ✓ | ✓ | (tokens only, not modelled) |
| OD-3 answer-level values + side coverage + eligibility | ✓ | ✓ (`gold_value_sides`) | ✓ (§9.4 success) | |
| OD-4 current-state-only | (no change: already committed) | | ✓ (clean anchor invariant) | |
| U-1 rule 6 + `count_spec` + count support | ✓ (public policy; support rule) | ✓ | ✓ (F5, support) | |
| U-2 EU definition | ✓ (definitional) | ✓ (`asserted_fact_ids`) | ✓ (INV-R1) | |

### 7.3 Additional contradictions found

- **X-1** OD-2 "no amendment needed" (Ex §2.3, §7) is not supported by the text (§2.1 above). Superseded here; Ex is not edited.
- **X-2** [C] Spec §9.4 does not enforce [C] §6.2 "each cited to its own side". This affects **all** genuine conflicts, including value questions, not only OD-3's derived cases.
- **X-3** Surface overlap between `outdated/both_present` and rule-1 `resolvable` conflicts. It exists already for `docs` (§2.4). Recorded only; no fix proposed.

---

## 8. Affected artefacts

| Artefact | AM-1a | OD-2 | OD-3 | OD-4 note | U-1 | U-2 |
|---|---|---|---|---|---|---|
| Spec §1.3 (public policy) | | rule 1 sentence | | | rule 6 | |
| Spec §2.1 | | | | | | EU sentence |
| Spec §2.3 | | | | | count E\* | |
| Spec §3 (`db` row) | | `updated` | | | coverage | |
| Spec §4.1 / §4.3 | | | | T4 note | F5 filter | |
| Spec §5.1 | | | derived-answer counterfact rule | | | |
| Spec §5.2 / §5.4 | gold mix, counts | | | | | |
| Spec §6.1 / §6.2 | §6.2 row | | `gold_value_sides`; row wording | | | |
| Spec §9.3 / §9.4 | denominators | | side coverage | | count support | |
| Dec D2 / D7 | D7 row; "196" | | | | | |
| WM | §1, INV-I2/I3 | §3.3 date, §4 | §3.8 field | INV (clean anchor) | `count_spec` | §3.3, §3.4, INV-R1 |
| Gen | §3.5 (T6) | | §3.5 eligibility | | F5 | |
| Def | §3.1 | §3.5/§3.6 `record` | §2.3, §3.6 | §3.3 | §3.1, §3.2 | §1–§3 row ops |
| Val | T-I9, T-I17, P6 | T-U9, T-U20, INV-W8 | T-U11, T-U20, INV-C1–C3 | T-U18 | new count fixtures | T-U13, T-U21 |
| Tasks | R17, R18, §5 | K3, K5 | K6, K7, K9 | OD-4 entry | new R-row | K2 |
| Metrics | E_s 194 | — | §9.4 success | — | count support | — |

## 9. Owner decision checklist

| # | Decision | Options | Consequences | Recommended [R] |
|---|---|---|---|---|
| 1 | **OD-1** T6 fatal | AM-1a / AM-1b / AM-1c / AM-1d | §1.3 table | **AM-1a** (Stage 1 amendment: §5.2, §5.4, §6.2, D7) |
| 2 | **OD-2** record conflicts | (a) `updated` + rule-1 sentence / (b) source-level rule (does not solve it) / (c) reassign targets | §2.4 | **(a)** (Stage 1 amendment: §1.3 sentence, §3 metadata) |
| 3 | **OD-3** derived conflicts | (i) answer-level values + eligibility + side coverage / (ii) evidence values (breaks §9.2) / (iii) value-type only (changes the table) / (iv) gold `answer` (contradicts §6.2) | §3 | **(i)** (Stage 1 amendment: §6.1, §6.2, §5.1, §9.4) |
| 4 | **OD-4** temporal scope | current-state-only / history-inclusive | §4.2 | **current-state-only** (no amendment; optional note) |
| 5 | **U-1** completeness | rule 6 + `count_spec` + count support / leave implicit | leaving it implicit leaves clean T6 gold and count support undefined | **rule 6 + `count_spec`** (Stage 1 amendment: §1.3, §2.3, §3, §9.3, §4.3 F5) |
| 6 | **U-2** EU definition | row EU asserts all field facts / derived record facts | §6 | **row EU asserts all field facts** (Stage 1 amendment: one §2.1 sentence) |
| 7 | **X-2** side coverage for all genuine conflicts | adopt with OD-3 / leave | §7.3 | adopt with OD-3 |

**Cannot be resolved without changing the committed protocol:** OD-1 (any option), OD-2 (the rule-1 date for rows), OD-3 (derived-answer gold and side coverage), U-1 (no completeness rule exists), U-2 (§2.1 vs §3). **OD-4** is resolvable within the committed text.

## 10. Edits made in this step

None, apart from creating this file. `M1-OWNER-DECISION-EXAMPLES.md` §2.3 and §7 contain the statement "no Stage 1 text change required" for OD-2. §2.1 here shows that it is unsupported. It is superseded here rather than edited, so that the owner sees both.

## 11. Count verification (method)

The committed Spec §5.2 table was parsed directly. Rows: T1 15, T2 12, T3 20, T4 14, T5 12, T6 12, T7 15 = 100. Columns: fatal 15, redundant 10, both 12, signalled 9, silent 4, irrelevant 25, resolvable 12, genuine 13 = 100.

**Per-seed defect gold:**

- answer = redundant 10 + both 12 + irrelevant on T1–T6 10 + resolvable 12 = **44**
- abstain = fatal 15 + signalled 9 + irrelevant on T7 15 = **39**
- conflict = **13**
- diagnostic = **4**

**Per E_s:** answer 85 + 44 = 129; abstain 15 + 39 = 54; conflict 13; total **196**. Unique: diagnostic 2 × 4 = 8; scored 300 − 8 = **292**.

- **AM-1a:** 2 fatal → diagnostic per seed. Abstain 39 − 2 = 37 → per E_s 52; diagnostic 6 → unique 12; scored 288; E_s 129 + 52 + 13 = **194**.
- **AM-1b:** 2 fatal → redundant. Answer 44 + 2 = 46 → per E_s 131; abstain 37 → per E_s 52; E_s 131 + 52 + 13 = **196**.
