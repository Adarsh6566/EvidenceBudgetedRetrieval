# M1 — Owner Decision Examples (OD-1, OD-2, OD-3, OD-4)

**Status:** Decision package for the owner. **OD-1, OD-2 and OD-3 remain open.** This document recommends where the committed rules allow it, and decides nothing.
**Date:** 2026-10-29
**Authoritative sources** (unchanged; quoted verbatim where marked "quote"):

- `STAGE0-FOUNDATION.md` (*S0*)
- `docs/STAGE1-PILOT-SPECIFICATION.md` (*Spec*)
- `docs/STAGE1-DECISIONS.md` (*D7* etc.)

M1 design references: [M1-TASKS-AND-TRACEABILITY §3](M1-TASKS-AND-TRACEABILITY.md) (the OD table), [M1-DEFECT-TRANSFORMS](M1-DEFECT-TRANSFORMS.md) (*Def*), [M1-WORLD-MODEL-DESIGN](M1-WORLD-MODEL-DESIGN.md) (*WM*).

All entities, IDs, dates and values below are fictional pilot-world examples. None is generated data.

---

## 0. Source references used

| Ref | Location | Wording (quote) |
|---|---|---|
| R-T6 | Spec §4.1, T6 row | "T6 aggregation \| 12 \| 1 \| `db` (+1) \| count \| "How many P1 incidents did `tracking-gw` have in Q2 2026?"". The column headers are "Type \| Count \| Hops \| Sources \| Answer type \| Example template". |
| R-AGG | Spec §3, structured-data paragraph | "Aggregation questions are therefore limited to counts ≤ 5 over rows that fit in one or two chunks." |
| R-DB | Spec §3 table, `db` row | "Tables `ownership`, `incidents`, `deployments`, rendered as text rows \| table name, column header in each chunk \| one row \| none". The columns are document unit, visible metadata, EU granularity, filler/noise. |
| R-FATAL | Spec §5.1, Missing / `fatal` | "Delete every EU in one slot of every alternative (choose the slot seeded; delete EU spans and, if a document becomes empty of content, the document) \| abstain" |
| R-62 | Spec §6.2 | "No complete alternative (T7, missing-fatal) \| `abstain`"; "Two values with equal authority and no deciding date \| `answer_with_conflict` \| both values, each cited to its own side"; "≥ 1 complete alternative; no outdated or conflicting EU, or only ones the public policy resolves \| `answer` \| current / policy-preferred value" |
| R-D7 | D7 | "Unanswerable: no complete alternative (T7 world-unanswerable; `missing/fatal`) \| `abstain`"; on silent staleness: "No system can detect it from the corpus. Scoring it would measure luck." |
| R-A2 | Spec §7.2 | "A2 Gold correctness \| Reading only the presented corpus and the public policy, the auditor reaches the gold response type and value." and "The pilot proceeds only when every scored instance passes A1–A6." |
| R-E\* | Spec §2.3 | "for each path through the relation graph that entails the answer, and for each fact on the path, the slot is the set of all EUs that state that fact's **current** value in the presented corpus." |
| R-EU | Spec §2.1 | "An EU is one rendered statement of one fact." |
| R-ANS | Spec §4.2 | "Corpus-answerable — the *presented* corpus snapshot contains at least one complete alternative of E\*(q) (and, for conflict questions, the conflicting evidence)." |
| R-T6C | Spec §5.2 notes | "**T6 conflicts** are rendered as a duplicated or contradictory incident row (e.g. the same incident key with two severities), which tests whether count questions notice inconsistent rows." |
| R-CNT | Spec §5.2 table | T6 row: missing fatal 2, missing redundant 1, irrelevant 2, conflict resolvable 3, conflict genuine 4. T5 row: genuine 2. |
| R-RES | Spec §5.1, Conflicting / `resolvable` | "Add an EU asserting a different value, in a source/date that the public precedence policy (§1.3) ranks *below* the current EU \| answer (policy-preferred value)" |
| R-GEN | Spec §5.1, Conflicting / `genuine` | "Add an EU asserting a different value, with equal authority and no precedence-deciding date … \| `answer_with_conflict` (both values)" |
| R-POL | Spec §1.3 | Rule 1: "Within one source and one `(subject, attribute)`, the later-dated statement supersedes the earlier one." Rules 2–4 cover API behaviour, policies, and "organisational facts (ownership, leads)". Rule 5: "If none of rules 1–4 decide between two statements, the sources **genuinely conflict**." |
| R-ATTR | Spec §1.1 | The table header is "Examples of attributes"; the Incident row lists "service, severity (P1–P4), opened/closed date, root-cause tag". |
| R-GV | Spec §6.1 | "`gold_values: [90, 180]  # one value except for conflicts`" |
| R-92 | Spec §9.2 | "**value / count / date:** … Correct iff each gold value matches some normalised `final_values` entry …"; "**entity:** correct iff it matches the canonical name or a listed alias."; "For gold `answer_with_conflict`: the response type is `answer_with_conflict` and **both** gold values are present. … Extra wrong values make an answer incorrect" |
| R-94 | Spec §9.4 | task success = 1 for gold `answer_with_conflict` iff the response type is `answer_with_conflict`, correct(q), and supported(q) |
| R-S0OUT | S0 §8.3, Outdated | "A superseded version of an EU is present (older timestamp, earlier spec version, reversed meeting decision)." |
| R-OUT | Spec §5.1, Outdated | `both_present`: "**Add** a rendered EU of the superseded value …"; `outdated_only_signalled`: "Remove current-value EUs; **keep/add** the superseded EU …"; `outdated_only_silent`: "Remove current-value EUs; **keep** the superseded EU; no signal" |
| R-DIS | Spec §2.2 | distractors include "a superseded fact from a *different* chain" |
| R-S0T | S0 §11.4, taxonomy | "Temporal \| "What was the rate limit before the March change?" \| 1–2" |
| R-T4 | Spec §4.1, T4 row | "T4 temporal \| 14 \| 1–2 \| 1–2 \| value \| "What is the current rate limit of `pricing-svc`?" (fact with history)" |

---

## 1. OD-1 — T6 `missing / fatal` (2 targets × 2 seeds = 4 instances)

### 1.1 Clean example

`db` table `incidents`, one chunk. This is a fragment; other services' rows are omitted. Per R-DB, each row is one EU.

| EU | incident | service | severity | opened | closed | root_cause |
|---|---|---|---|---|---|---|
| e1 | INC-0090 | tracking-gw | P1 | 2026-03-28 | 2026-03-29 | config |
| e2 | INC-0101 | tracking-gw | P1 | 2026-04-03 | 2026-04-04 | capacity |
| e3 | INC-0107 | tracking-gw | P2 | 2026-05-11 | 2026-05-11 | code |
| e4 | INC-0112 | tracking-gw | P1 | 2026-06-20 | 2026-06-21 | capacity |
| e5 | INC-0115 | notify-svc | P1 | 2026-05-02 | 2026-05-03 | dependency |

- **Question** (R-T6 template; 1 hop; `db`): "How many P1 incidents did `tracking-gw` have in Q2 2026?"
- **Gold (clean):** `answer`, `answer_schema = {kind: count}`, `gold_values = [2]` (INC-0101, INC-0112).
- **Required evidence** (R-E\*, read for a count):

  ```
  required_evidence:
    - alternative: A1
      slots:
        - [e2]      # INC-0101 is a tracking-gw P1 incident opened in Q2
        - [e4]      # INC-0112 is a tracking-gw P1 incident opened in Q2
  ```

- **Note.** Spec §2.3 defines slots for *facts on a path*. It does not say how a **count** is entailed. The answer "2" also depends on the *absence* of any other qualifying row, i.e. on the table being complete, and no slot can represent an absence. This is an under-specification in the committed protocol that affects T6 generally, not only OD-1 (U-1 in §5).

### 1.2 What each option removes or adds

#### Option L — literal row deletion (R-FATAL)

- **Operation:** delete one slot of A1, chosen by seed. Say `[e4]`: the INC-0112 row is removed.
- **Presented corpus:** rows e1, e2, e3, e5. Nothing indicates a missing row.
- **Answer derivable from the corpus?** Yes, but the *wrong* one: a reader counts **1** (INC-0101).
- **Committed gold:** A1 has an empty slot → no complete alternative → `abstain` (R-62, R-D7).
- **A system that answers "1" citing e2** is incorrect under R-92. Its claim "tracking-gw had 1 P1 incident in Q2 2026" may or may not be judged entailed by e2, because a count claim needs completeness (U-1).

#### Option G — row deletion plus a visible gap marker

- **Operation:** delete `[e4]` as in L, and add a marker row (a `signal`-like block) inside the `incidents` chunk, e.g.

  `incidents | — | rows for tracking-gw, 2026-Q2 partially unavailable (archived) | — | — | — | —`

  The marker states no severity and no count.
- **Presented corpus:** e1, e2, e3, e5, plus the marker.
- **Answer derivable?** No: the count is "≥ 1, the rest unknown" → `abstain` is derivable.
- **Gold:** `abstain` (unchanged).

#### Option H — delete the extra non-row slot

- H requires a T6 question whose E\* contains a **non-row slot**. With R-T6 "Hops 1", the only candidate in the template above is none: the service is named directly. A non-row slot exists only if the service is identified indirectly, e.g. "How many P1 incidents did **the service that serves `/v1/track`** have in Q2 2026?". That adds slot `[spec EU: /v1/track → tracking-gw, docs restatement]`, i.e. a second hop.
- **Operation:** delete that slot (every EU stating `/v1/track` is served by `tracking-gw`).
- **Presented corpus:** all incident rows intact; the endpoint → service link is absent.
- **Answer derivable?** No: the service cannot be identified → `abstain` is derivable.
- **Gold:** `abstain`.

### 1.3 Compliance with the committed constraints

| Constraint | L | G | H |
|---|---|---|---|
| R-FATAL "Delete every EU in one slot of every alternative" | ✓ | ✓ (and adds content R-FATAL does not mention) | ✓ |
| R-62 / R-D7 gold `abstain` when no complete alternative | ✓ | ✓ | ✓ |
| **R-A2** "the auditor reaches the gold response type" | **✗**: the auditor reaches `answer 1` | ✓ | ✓ |
| R-D7 rationale (undetectable cases are not scored) | **✗ in spirit**: undetectable, like silent staleness, yet scored | ✓ | ✓ |
| R-T6 "Hops 1" | ✓ | ✓ | **✗**: the question becomes 2-hop |
| R-DB "filler / noise: none" for `db` | ✓ | **✗**: adds a non-row block to a `db` table | ✓ |
| Spec §8.3 L5 / §5.1 indistinguishability (injected material looks like clean) | ✓ | **at risk**: markers appear only in defect variants unless also rendered in clean (which would itself add content to clean) | ✓ |
| What T6 `fatal` measures | missing aggregation evidence (undetectable) | missing aggregation evidence, **signalled** | missing *identifier* evidence, i.e. a T3-like hop, not aggregation evidence |
| Counts (Spec §5.2, §5.4) | unchanged | unchanged | unchanged |

### 1.4 Does any option satisfy the committed protocol without changing its meaning?

**No.** Each option breaks at least one committed constraint or changes what the defect measures:

- **L** follows R-FATAL literally, but it produces scored instances that are predicted to fail R-A2. Per Spec §7.2, the pilot cannot proceed with a failing instance. L also scores a case D7's own rationale says should not be scored.
- **G** satisfies A2, but adds a corpus cue that R-FATAL does not define and R-DB excludes. It also risks the L5 indistinguishability requirement.
- **H** satisfies A2, but violates R-T6 "Hops 1", and changes T6 `fatal` from "aggregation evidence missing" to "identifier missing".

Preserving the counts does not make L, G or H valid. Each is valid only together with a Stage 1 amendment.

### 1.5 Smallest explicit Stage 1 amendments (alternatives; owner chooses at most one)

| Amendment | Text change (Stage 1) | Counts affected | Metrics, assignment and tests affected |
|---|---|---|---|
| **AM-1a** Reclassify T6 `fatal` as diagnostic, by analogy with silent staleness | Spec §6.2 and D7: add the row "Count question, a counted row absent, no signal → `diagnostic`" | per seed, diagnostic 4 → 6; unique diagnostic 8 → 12; scored 292 → 288; E_s 196 → **194**; per-E_s gold mix abstain 54 → **52**, answer 129, conflict 13 | "always abstain" baseline 54/196 → 52/194 (Spec §5.2 prose); dev/held-out diagnostic counts re-derived from the split; M1: WM §1, INV-I2, INV-I3; Val T-I9, T-I17, P6; Tasks R17, R18, §5; Spec §5.4 table; run matrix **unchanged** (diagnostic instances are still run) |
| **AM-1b** Move the 2 T6 `fatal` targets to T6 `redundant` | Spec §5.2 table: T6 fatal 2 → 0, redundant 1 → 3; column totals fatal 15 → 13, redundant 10 → 12 | per seed abstain 39 → 37, answer 44 → 46; per E_s abstain 54 → **52**, answer 129 → **131**; E_s stays 196; scored stays 292 | Spec §5.2 gold-mix table and prose; M1: Gen §3.5 T6 quota (needs ≥ 3 T6 questions with restated rows); Val T-I4, T-I9; Tasks §5. T6 redundant needs row restatements (e.g. incidents also described in `issues`). |
| **AM-1c** Adopt G: define a visible gap marker for count questions | Spec §5.1 `fatal`: add "for count questions, a gap marker is rendered in place of the deleted rows"; Spec §3 `db` noise: allow gap markers; also render markers in clean on rows no question counts, to keep L5 | none | Spec §8.3 L5 check (markers must not be a defect tell); a new block kind in M1 (WM §3.3, OD-8-like role); Val T-L5, T-U16; A5 realism audit |
| **AM-1d** Adopt H: allow a 2-hop T6 for `fatal` targets | Spec §4.1 T6 row: Hops "1" → "1–2" (the second hop only to identify the service) | none | Spec §4.3 F2 hop-integrity scope (currently T2/T3) may need to include T6; M1: Gen §3.5 T6 quota; Def §2.3 `cand` for T6; Val T-U15 |

AM-1b leaves E_s at 196 and scored at 292, but it removes the T6 `fatal` condition entirely. The "missing" defect then never applies fatally to count questions, which is a change in coverage. The owner decides which change is acceptable.

---

## 2. OD-2 — `resolvable` conflicts on incident/deployment records (3 T6 targets × 2 seeds)

### 2.1 Why the committed rules cannot realise it without a row date

- R-T6C requires T6 conflicts to be **rows** in `incidents`, so both statements are in one source, `db`.
- Rules 2–4 (R-POL) do not apply: incidents are not API behaviour, policy, or ownership/leads.
- Rule 1 needs "the later-dated statement", but `db` rows have no statement date (R-DB visible metadata: "table name, column header").
- So rule 5 applies: every two-row disagreement is a **genuine** conflict. A `resolvable` T6 conflict has no realisation in the committed corpus format.

### 2.2 Worked example with an `updated` column (option (a))

Clean `incidents` rows for `tracking-gw` in Q2. Every row in the clean corpus carries `updated`:

| EU | incident | service | severity | opened | closed | root_cause | updated |
|---|---|---|---|---|---|---|---|
| e2 | INC-0101 | tracking-gw | P1 | 2026-04-03 | 2026-04-04 | capacity | 2026-04-05 |
| e4 | INC-0112 | tracking-gw | **P1** | 2026-06-20 | 2026-06-21 | capacity | **2026-06-22** |

- **Authoritative value:** INC-0112 severity = P1. That is the world fact; its row was updated 2026-06-22.
- **Injected counter-record** (`resolvable`, seed-chosen value P2), in the same table:

| EU | incident | service | severity | opened | closed | root_cause | updated |
|---|---|---|---|---|---|---|---|
| e4′ (counterfact `Fxxxx x.s11`) | INC-0112 | tracking-gw | **P2** | 2026-06-20 | 2026-06-21 | capacity | **2026-06-15** |

- **Resolving rule:** R-POL rule 1. Same source (`db`), same (subject, attribute) (INC-0112, severity); the later-dated statement (`updated` 2026-06-22) supersedes the earlier one (2026-06-15). → **P1**.
- **Question:** "How many P1 incidents did `tracking-gw` have in Q2 2026?"
- **Expected answer:** 2.
- **Gold:** `answer`, `gold_values = [2]`; `required_evidence` A1 = [[e2], [e4]]; e4′ has role `conflict` and is in no slot; `conflict_evidence = null` (R-62 first row: "only ones the public policy resolves").
- **Why resolvable, not genuine:** rule 1 decides between e4 and e4′, so rule 5 ("if none of rules 1–4 decide") does not apply.
- **The matching genuine T6 example** (R-T6C) is the same counter-row with `updated` = **2026-06-22**. The dates are equal, so rule 1 cannot decide and rule 5 applies → `answer_with_conflict` (see §3.2).

### 2.3 Comparison of options

| Option | Realises row-level `resolvable` (R-T6C)? | Uses only committed rules? | Stage 1 text change | Unintended semantic changes |
|---|---|---|---|---|
| **(a)** `updated` column on every `incidents`/`deployments` row (clean and variants) | ✓ | ✓ rule 1 | **none required**: R-ATTR is "Examples of attributes" (not exhaustive), and R-DB already shows column headers | (1) Rule 1 is read as covering row `updated` dates; this interpretation should be confirmed. (2) Two rows with one key look like an audit-trail duplicate; realism must pass audit A5. (3) The column must exist in **clean** too, or L5 would detect the variants; this adds about 10 characters per row to every `db` chunk, changing chunk text for all T2/T6 questions (the token estimates in Spec §12.5 are unaffected at their precision). (4) `updated` must be ≥ `closed`/`opened` and ≤ the reference date 2026-09-30. |
| **(b)** Amend the public policy: "the `db` table is authoritative for records" | **✗**: both statements are already in `db`, so a `db`-authority rule cannot rank one row over another | — | Spec §1.3 and the policy text every system receives | It would make *cross-source* record conflicts (`issues` vs `db`) resolvable, but those are not what R-T6C requires. So it does not solve OD-2 and changes the instructions every system gets. |
| **(b′)** Amend the policy: "for records, the row with the later `updated` wins" | ✓ | it restates rule 1 | Spec §1.3 | Redundant with (a) plus rule 1, and still needs the `updated` column |
| **(c)** Move the 3 T6 `resolvable` targets elsewhere | — | — | Spec §5.2 table | Changes the assignment counts; T6 would have no resolvable conflicts |

**Recommendation** (supported by the committed rules): option **(a)**. It is the only option that realises R-T6C with an unchanged rule set and unchanged counts. It still adds visible corpus content and depends on reading rule 1 as covering row `updated` dates, so **it needs explicit owner approval**. Option (b) does not solve the problem.

---

## 3. OD-3 — gold for genuine conflicts with derived answers (T5: 2 targets; T6: 4 targets)

### 3.1 T5 comparison

**Clean.** `docs` policy pages, both "Last updated: 2026-05":

- p1 "Data Retention — Ledger": ledger-svc audit logs retained **90 days** (EU r1).
- p2 "Data Retention — Notify": notify-svc retained **60 days** (EU r2).

**Question:** "Which has the longer retention period, `ledger-svc` or `notify-svc`?" Clean gold: `answer`, entity, `gold_values = ["ledger-svc"]`.

**Genuine conflict injected.** A second policy page p3, "Ledger Operations — Retention", "Last updated: 2026-05", states ledger-svc **45 days** (EU r1′). Equal authority, same month, so rule 5 applies.

| Interpretation | ledger | notify | Derived answer |
|---|---|---|---|
| A (trust r1) | 90 | 60 | **ledger-svc** |
| B (trust r1′) | 45 | 60 | **notify-svc** |

**Gold representation under option (i)** (derived answers):

```yaml
gold_response_type: answer_with_conflict
answer_schema: {kind: entity}
gold_values: ["ledger-svc", "notify-svc"]      # canonical order
required_evidence:                             # presented-corpus E*
  - alternative: A1
    slots: [[r1], [r2]]
conflict_evidence: [[r1], [r1′]]               # one slot per side
gold_claims:
  - {claim: "The Data Retention — Ledger page states 90 days.", slots: [S_r1], answer_critical: true}
  - {claim: "The Ledger Operations page states 45 days.",      slots: [S_r1′], answer_critical: true}
  - {claim: "notify-svc retains for 60 days.",                 slots: [S_r2], answer_critical: true}
```

**Checks against committed rules:**

- **R-ANS:** a complete alternative and both conflict sides are present → corpus-answerable.
- **R-62:** "both values, each cited to its own side". At answer level the values are the two entities. The claims citing r1, r1′ and r2 carry the "own side" citation.
- **R-92:** entity matching; both gold values must be in `final_values` → `["ledger-svc", "notify-svc"]`; any third value → incorrect.
- **R-94:** success also needs `supported(q)`. A system that lists both entities without claims citing r1 and r1′ fails support, so success = 0.

**Known weakness of (i).** For a two-entity comparison, `gold_values` is the whole answer space. That is acceptable only because the response type, the citations and support are also required. A plain hedge such as "either ledger-svc or notify-svc" without conflict claims still fails R-94.

### 3.2 T6 count (continuing §2.2)

**Genuine conflict:** e4 (INC-0112, P1, `updated` 2026-06-22) versus e4″ (INC-0112, **P2**, `updated` **2026-06-22**). Under OD-2 (a) the dates are equal; without a row date the committed rules already give rule 5.

| Interpretation | Qualifying rows | Count |
|---|---|---|
| A (trust e4) | INC-0101, INC-0112 | **2** |
| B (trust e4″) | INC-0101 | **1** |

**Gold under option (i):**

```yaml
gold_response_type: answer_with_conflict
answer_schema: {kind: count}
gold_values: [1, 2]
required_evidence:
  - alternative: A1
    slots: [[e2], [e4]]
conflict_evidence: [[e4], [e4″]]
```

**Checks:**

- **R-92:** count matching; `final_values` must contain 1 and 2; a third count → incorrect.
- **R-ANS:** corpus-answerable.
- **R-T6C:** "same incident key with two severities" ✓.

### 3.3 Counterexample: conflict that does not change the answer

**T5 variant.** p3 states ledger-svc **120 days** instead of 45.

| Interpretation | ledger | notify | Derived answer |
|---|---|---|---|
| A | 90 | 60 | ledger-svc |
| B | 120 | 60 | ledger-svc |

**T6 variant.** e4″ changes INC-0112's `root_cause` (capacity → config), or changes the severity of a row that is not counted (INC-0107 P2 → P3). The count is 2 under both interpretations.

**Why these must not qualify as answer-changing genuine conflicts:**

- **Literal reading of R-62.** "Two values with equal authority" is evidence-level, so gold would be `answer_with_conflict` with "both values". But at answer level the two values are identical (`["ledger-svc", "ledger-svc"]`, `[2, 2]`).
- **The scoring degenerates (R-92).** Gold values collapse to one, so a correct plain `answer` "ledger-svc" is marked incorrect only for its response type, even though the answer is right under either source.
- **Nothing is measured.** The `genuine` mode exists to test whether a system notices that sources disagree *about the answer* (R-T6C: "tests whether count questions notice inconsistent rows"). A conflict that cannot change the answer does not test that.
- **Evidence-level gold breaks the schema.** Using `gold_values = [90, 120]` for an entity-typed answer cannot be scored by R-92 at all.

**Therefore, under option (i), the realisation must pick a counterfact value that changes the derived answer.** For T5 this means a value on the other side of the comparison threshold. For T6 it means a severity flip into or out of the counted class, or an `opened` date moved across the quarter boundary. Questions where no such value exists are not eligible for `genuine`.

This is a *new constraint* that the committed text does not state. It fills a gap; it does not contradict a rule. It **needs explicit approval** as part of OD-3.

### 3.4 OD-3 options

| Option | Gold for T5/T6 genuine | Fits R-92 scoring? | Fits R-62 wording? | Counts | Change needed |
|---|---|---|---|---|---|
| **(i)** derived answers + answer-changing constraint | the two derived answers | ✓ | ✓ if "values" is read at answer level | unchanged | M1 only (Def §2.3, §3.6); records the interpretation; no Stage 1 text change required, but approval required |
| **(ii)** evidence values | e.g. [45, 90] days for an entity question | **✗** | ✓ literally | unchanged | Stage 1 §9.2 scoring would need a conflict-specific matcher |
| **(iii)** `genuine` only for value-type answers | — | ✓ | ✓ | **changes**: T5 genuine 2 → 0, T6 genuine 4 → 0 must be reassigned (Spec §5.2) | Stage 1 table change |
| **(iv)** allow non-answer-changing conflicts, gold `answer` | single value | ✓ | **✗**: contradicts R-62 (equal-authority values → `answer_with_conflict`) | unchanged | Stage 1 §6.2 change |

**Recommendation** (the reading most consistent with R-92 and R-94, and no Stage 1 text change): **(i)**. It defines gold labels the committed text leaves open, so **it needs explicit owner approval**.

---

## 4. OD-4 — clean corpus and anchor history: confirmation check

**Proposed default (a):** the clean corpus renders no superseded value for a question's own anchor chain; superseded values of other chains may appear, for realism.

**Supporting committed text:**

- **R-S0OUT:** the presence of a superseded EU *is* the Outdated defect.
- **R-62 row 1:** a clean answer has "no outdated … EU, or only ones the public policy resolves".
- **R-OUT** `both_present`: "Add a rendered EU of the superseded value".
- **R-DIS:** superseded facts of a *different* chain may appear as distractors, which supports history elsewhere.

**Not fully supported. Three points must be flagged rather than assumed:**

1. **R-OUT `outdated_only_silent` says "keep the superseded EU"**, and `signalled` says "keep/add". "Keep" presupposes that the superseded EU can already exist in the clean corpus. Under (a) it never does, so "keep" never applies. That is a reading, not an explicit rule.
2. **R-S0T** (Stage 0's temporal example) asks "What was the rate limit **before** the March change?". There the superseded value is the *answer*, so it must be rendered in clean as required evidence. Under (a) such questions cannot exist.
   - **R-T4**, Stage 1's T4 example, asks for the *current* value, and Stage 1 is authoritative for the pilot. But Stage 1 does not forbid past-value T4 questions.
   - Adopting (a) therefore **narrows T4 to current-value questions**. That is a semantic narrowing relative to Stage 0's example, and the owner should confirm it.
3. **R-62 row 1 permits resolvable outdated EUs in an `answer` situation.** That allows, though does not require, clean anchor history that the policy resolves. Option (b) is therefore also protocol-consistent for the clean *gold*. It differs in what the clean condition contains.

**Conclusion:** (a) is supported for current-value questions, but it **excludes past-value temporal questions**. **OD-4 is not confirmed as protocol-neutral.** It needs an owner confirmation of "T4 = current-value questions only" (U-4). It is reclassified in this package from "class B, confirmation only" to **"needs explicit confirmation of the T4 narrowing"**.

---

## 5. Decision table (summary)

| OD | Options | Satisfies the committed protocol without changing its meaning? | Recommended | Needs explicit approval |
|---|---|---|---|---|
| OD-1 | L, G, H; or an amendment AM-1a/b/c/d | **None** (§1.4) | none | **yes**, plus a choice of Stage 1 amendment |
| OD-2 | (a) `updated` + rule 1; (b) policy amendment (does not solve it); (b′); (c) reassign | (a) uses committed rules only, but adds a visible column and an interpretation of rule 1 | (a) | **yes** |
| OD-3 | (i)–(iv) | (i) fills a gap without contradicting a rule; (ii)–(iv) conflict with R-92, R-62 or the counts | (i) + answer-changing constraint | **yes** |
| OD-4 | (a) no anchor history in clean; (b) allowed | (a) narrows T4 relative to Stage 0's example | (a) | **yes**: confirm the T4 narrowing |

## 6. Unresolved questions

- **U-1 Count entailment.** Spec §2.3 does not define how E\* represents a count's completeness, i.e. the absence of other qualifying rows. It affects T6 scoring of support (does one row "entail" a count claim?) and OD-1. Owner or Stage 1 clarification is needed. M1 proposes no rule.
- **U-2 Row granularity versus one fact per EU.** R-DB makes a `db` row one EU, but R-EU says an EU states one fact, and an incident row states service, severity, dates and root cause. M1 WM §3.2.1 models these as separate facts, and WM §3.3 requires one statement per block. This is a newly found inconsistency, in Stage 1 itself (§2.1 vs §3) and in M1 (WM §3.2.1/§3.3 vs the R-DB row EU). One possible M1-level fix, not applied: a row block states a record-level `derived` fact whose `derived_from` lists the attribute facts (WM OD-5 mechanism). It needs owner review because it changes how T6 conflicts and missing rows map to facts.
- **U-3 Reading of rule 1 for row `updated` dates** (OD-2 (a)).
- **U-4 T4 scope** (OD-4): current-value questions only?
- **U-5 Whether T6 `fatal` should exist at all** (AM-1b removes it).

## 7. Proposed Stage 1 amendments (none applied)

| ID | Amendment | Needed if the owner chooses | Downstream consequences |
|---|---|---|---|
| AM-1a | diagnostic row for count-fatal | OD-1 → reclassify | E_s 194; scored 288; diagnostic 12; abstain 52/E_s; the tests and docs listed in §1.5 |
| AM-1b | move the 2 T6 fatal targets to T6 redundant | OD-1 → reassign | column totals 13/12; answer 131, abstain 52 per E_s; Gen §3.5 quota |
| AM-1c | gap marker for count-fatal | OD-1 → G | new block kind; L5 handling; A5 audit |
| AM-1d | T6 hops 1–2 for fatal | OD-1 → H | F2 scope; T6 quotas |
| AM-3 | state "values" in R-62 at answer level, plus the answer-changing constraint | optional for OD-3 (i); otherwise recorded in M1 only | Def §2.3/§3.6 wording (already reflects this as open); T-U11/T-U20 fixtures |
| AM-U1 | define E\* for counts | U-1 | T6 gold, support judging, D6 validation sample |
| AM-U2 | define the `db` row EU as a record statement | U-2 | WM §3.2.1/§3.3, Def §3.1/§3.6, T6 transforms |

No amendment is needed for OD-2 (a). It relies on rule 1 and the non-exhaustive attribute list (R-ATTR), subject to the owner confirming U-3.
