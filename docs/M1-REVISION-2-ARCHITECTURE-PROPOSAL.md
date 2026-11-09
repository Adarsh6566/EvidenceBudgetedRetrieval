# M1 Revision 2 — Architecture Proposal (three-layer model, count completeness, cross-question isolation)

**Status:** PROPOSAL. Every new rule is marked **PROPOSED — NOT APPROVED**. Nothing is implemented or applied.
**Date:** 2026-11-02

**Supersedes, if approved:** the U-1, U-2 and side-coverage parts of `docs/M1-PROTOCOL-AMENDMENT-PROPOSAL.md` (*Prop*) and the corrections in `docs/M1-AMENDMENT-ADVERSARIAL-REVIEW.md` (*Rev*). Neither file is modified.

**Authoritative (committed, unchanged):**

- `STAGE0-FOUNDATION.md` (*S0*)
- `docs/STAGE1-PILOT-SPECIFICATION.md` (*Spec*)
- `docs/STAGE1-DECISIONS.md` (*Dec*)

**Rule IDs** are **RV-n**. Each is classified in §10 as one of:

- **CL** — clarification compatible with Stage 1
- **SC** — schema-only
- **VA** — validation-only
- **SA** — semantic Stage 1 amendment
- **AC** — assignment or count amendment

All entities and values are fictional.

---

## Executive summary

1. **Three layers, one-way flow** (RV-1).
   - **World truth (W)** is generated once and never changed by a defect.
   - **Presentation (P)** is the only layer defects edit.
   - **Evaluation truth (E)** is a pure function of W, P and the question, recomputed for every question in every snapshot.

   A defect that changes another question's E is detected by recomputation, and is also prevented beforehand by a static dependency check (§5).

2. **Count completeness is proved by a citable artifact, not by citing date windows** (RV-6 to RV-10).
   - Each `db` table gets an **index** with one entry per partition, e.g. (service, quarter of `opened`). An entry lists the record keys of that partition and states that the list is complete within the table's coverage.
   - A count is determined by the index entry plus the resolved row of every listed key.
   - A count claim is supported iff it cites the index entry and a row of every listed key.
   - This handles known zeros, truncation, unknown completeness, duplicates and versions.
   - It rejects Rev's "cite every window chunk" rule, which is neither necessary (rows need not be contiguous) nor sufficient (it never proves that no rows exist elsewhere).

3. **OD-1 becomes resolvable without changing any count** (RV-11). With the index, deleting a listed record's row leaves "key listed, row absent". That is detectable missing evidence, so gold `abstain` passes audit A2. The 292 / 8 / 196 accounting is preserved. AM-1a (diagnostic) is no longer needed, but it requires the index amendment (SA).

4. **Cross-question isolation** (RV-14 to RV-18):
   - a question-dependency graph;
   - admissible-candidate sets computed from clean artifacts before assignment, so every seed's realisation is admissible by construction;
   - three sampling constraints: at most one count question per partition; partition-key fields are never conflicted; records under count are reserved;
   - full recomputation of all 100 gold records per variant.

   Infeasibility fails loudly. Nothing is silently dropped.

5. **Genuine-conflict scoring is split into four components without double counting** (RV-19 to RV-21): answer correctness (§9.2, unchanged) carries the conflict policy and recognition; support (§9.3, unchanged); and a new per-side **side coverage** that requires *both* the side's value *and* a citation to a chunk holding that side's EU.

6. **Six distinct missing/null states**, each with a stated visibility (RV-22). The pilot uses only "open", "missing evidence" and "not applicable".

**Count and budget effect.** None of the rules changes the 100 questions, the 300 instances, the 292 scored instances, the 8 diagnostic instances, the 196-instance evaluation sets, or the run and call budgets — **provided** the sampling constraints are feasible (§5.6; unverified until generation). Token estimates are affected by the index chunks and the `updated` column; they are not recomputed, and the P1 smoke run measures them. Unchanged totals do **not** make the rules compatible: six of them are semantic Stage 1 amendments (§10).

---

## 1. Three-layer architecture (RV-1, PROPOSED — NOT APPROVED)

```
          generated once, immutable                 edited only by defect ops             pure function, recomputed
 ┌──────────────────────────────┐   render   ┌────────────────────────────────┐   G(q,W,P)   ┌──────────────────────────┐
 │ A. WORLD TRUTH  W             │──────────▶ │ B. PRESENTATION  P_s           │────────────▶ │ C. EVALUATION TRUTH E_s  │
 │ records, versions, field facts│            │ documents, chunks, EUs, index  │              │ gold, answerability, E*, │
 │ validity, coverage, partitions│            │ entries; per snapshot s        │              │ count_spec, conflict     │
 │ text facts (Spec §1.2)        │            │ defect ops: P_clean → P_s      │              │ interpretations, scoring │
 └──────────────────────────────┘            └────────────────────────────────┘              └──────────────────────────┘
                 ▲                                             │ counterfacts and signals live here, never in W
                 └─────────── no arrow back: no defect writes W ┘
```

**Propagation rules:**

| Rule | Statement |
|---|---|
| P-1 | W is produced by Gen S1 and read-only afterwards. Its hash is identical in every snapshot manifest. |
| P-2 | `P_clean = render(W)` is deterministic. A variant is `P_s = apply(P_clean, ops_s)`; ops only add or remove presentation objects (blocks, rows, documents, index entries). |
| P-3 | Counterfacts (contradicting values) and signals are **presentation statements** with no W counterpart. Their meaning for evaluation comes from the precedence rules, not from W. |
| P-4 | `E_s(q) = G(q, W, P_s)` for **every** question in every snapshot (Spec §5.1: "gold labels are recomputed for every question"). |
| P-5 | **Presentation-only defect invariant:** for every non-target q′, the isolation fields of `E_s(q′)` equal those of `E_clean(q′)` (§5.4). |
| P-6 | W-level facts that no question uses may appear in P (realism); P never states a W fact incorrectly except through a declared counterfact. |

---

## 2. Terminology and schemas (RV-2 to RV-5)

### 2.1 Definitions (RV-2, PROPOSED — NOT APPROVED)

| Term | Layer | Definition |
|---|---|---|
| **Record** | W | a keyed entity of a `db` table: `rec:inc:INC-0112`. Its identity is the key and never changes. |
| **Record version** | W (true versions) / P (presented rows) | a state of a record with `updated` (a day-precision date). In **W**, the pilot has exactly **one** version per record (current-state scope, Prop §4). In **P**, a record may have several presented rows: the true version, plus counter-rows (counterfact versions) that exist only in P. |
| **Field** | W | a named attribute of a record version (`severity`). A field has a value, or one of the null states in §7. |
| **Atomic fact** | W | one proposition (subject, attribute, value) valid over an interval. For a record, (record, field, value); for text facts, Spec §1.2. |
| **Evidence unit (EU)** | P | the evaluator's mapping unit: one rendered statement. A **text EU** asserts exactly one atomic fact (Spec §2.1 unchanged for text). A **row EU** is one presented row and asserts the facts of all its fields. An **index EU** is one index entry (§3.2). |
| **Evidence chunk** | P | the retrieval and citation unit (Spec §3.6). It contains whole EUs; a `db` chunk contains up to 10 row EUs or index EUs, and therefore several records. |
| **Completeness certificate** | P (with W basis) | an **index EU** asserting: "partition π of table τ, within τ's coverage, consists exactly of records {k₁…kₙ}". Its truth comes from W (the partition membership of true records). |

**Retrieval honesty.** Field facts are **not** independently retrievable or citable. A system retrieves and cites **chunks**. The evaluator maps chunk → EUs → field bindings, and that mapping is used only for scoring. Field spans exist for audit and for the evaluator's value checks, never as retrieval units.

### 2.2 World schema (RV-3, SC)

```yaml
Record:        {record_key: inc:INC-0112, table: incidents, partition: {service: svc:tracking-gw, quarter: 2026-Q2}}
RecordVersion: {version_id: inc:INC-0112@v1, record_key: inc:INC-0112, updated: 2026-06-22,
                fields: {service: svc:tracking-gw, severity: P1, opened: 2026-06-20,
                         closed: {state: open} | 2026-06-21, root_cause: capacity}}
FieldFact:     {fact_id: F0413, subject: inc:INC-0112, attribute: severity, value: P1,
                version_id: inc:INC-0112@v1, valid_from: 2026-06-20, valid_to: null}
Table:         {table: incidents, coverage: {from: 2026-01-01, to: 2026-09-30},
                partition_keys: [service, quarter(opened)], authoritative_complete: true}
Partition:     {partition_id: incidents/svc:tracking-gw/2026-Q2, members: [INC-0101, INC-0107, INC-0112, INC-0113]}   # derived from W
```

- Partition membership is a pure function of record field values. In W, every record within coverage belongs to exactly one partition.
- Text-domain facts (Spec §1.2: chains, `supersedes`, authority classes) are unchanged.

### 2.3 Presentation schema (RV-4, SC)

```yaml
RowEU:   {eu_id: eu:inc:INC-0112:db:1, unit_kind: db_row, record_key: inc:INC-0112,
          presented_version: {updated: 2026-06-22},
          field_bindings: {service: F0412, severity: F0413x.s11, opened: F0414, closed: F0415, root_cause: F0416},
          field_spans: {severity: [826, 828], ...},
          origin: clean | injected,  role: current | conflict | ...,  slot_eligible: true|false}
IndexEU: {eu_id: eu:idx:incidents/svc:tracking-gw/2026-Q2:db:0, unit_kind: db_index,
          partition_id: incidents/svc:tracking-gw/2026-Q2,
          listed_keys: [INC-0101, INC-0107, INC-0112, INC-0113], status_text: complete}
TextEU:  {eu_id: eu:F0510:docs:0, unit_kind: text, fact_id: F0510, ...}     # Spec §2.1 form, unchanged
```

**EU ID scheme (RV-5, SA).** Row EUs and index EUs use record or partition keys in place of fact IDs. Spec §2.1 states the `eu:<fact_id>:…` form, so this is an amendment, though a small one (Rev K-3).

**Rendering** (`db` chunk), with rows ordered by (`service`, `opened`) so that a partition's rows are contiguous (RV-9):

```
incidents | rows 11–20 of 30 | columns: incident, service, severity, opened, closed, root_cause, updated
INC-0101 | tracking-gw | P1 | 2026-04-03 | 2026-04-04 | capacity | 2026-04-05
...
```

```
incidents_index | coverage 2026-01-01 – 2026-09-30 | each entry lists every incident opened in its partition
tracking-gw | 2026-Q2 | complete | INC-0101, INC-0107, INC-0112, INC-0113
tracking-gw | 2026-Q3 | complete | (none)
...
```

---

## 3. Count completeness (RV-6 to RV-12)

### 3.1 What actually proves a count

The claim "exactly n records in partition π satisfy predicate φ" needs two things:

- **(i) Enumeration.** The set of records in π is known and complete.
- **(ii) Qualification.** For every enumerated record, its resolved version's φ-fields are known.

Citing rows proves (ii) only for the records cited. No set of rows proves (i), because absence cannot be cited.

Rev's "window chunks" rule therefore fails both ways:

- **Not sufficient:** a row outside the cited chunks may still exist.
- **Not necessary:** an enumerated key list plus the cited rows proves the count wherever those rows sit.

**Completeness must be an explicit, citable statement.** That is the index EU.

### 3.2 Index (completeness certificate) — RV-6, SA

> **PROPOSED — NOT APPROVED**
>
> Spec §3, `db` row: add the document "`<table>_index`: one entry per (service, quarter) partition within the table's coverage, listing the keys of every record in that partition".
>
> Spec §1.3, new rule 6: "An index entry marked `complete` lists every record of its partition. A count over a partition is determined only by its `complete` index entry together with the current row (by rule 1) of every listed record. If the entry is absent, or a listed record has no row, the count cannot be determined."

### 3.3 Record identity and version resolution before counting — RV-7, SA

For a question with predicate φ over partition(s) Π:

1. **Enumerate:** K = ∪ over π ∈ Π of `listed_keys`, from the presented `complete` index entries. If any π has no presented entry → `unknown_completeness`.
2. **Resolve:** for each k ∈ K, collect the presented rows of k, and resolve per field by rules 1 and 5 (with `updated` as the row date, Prop OD-2):
   - one row, or several rows with a unique latest `updated` → resolved;
   - several latest rows identical in every field → **duplicate**, collapsed to one;
   - several latest rows that differ in a field → that field is in **genuine conflict**.
3. **Missing:** a listed k with no presented row (or no slot-eligible row) → `incomplete_enumeration`.
4. **Count:** n = |{k ∈ K : resolved version satisfies φ}|. If a φ-field of some k is in genuine conflict → the interpretations are {n_A, n_B}, one per side.
5. **Out of coverage:** a window not inside the table's coverage → no index entry exists → `unknown_completeness` (not generated, F5).

### 3.4 `count_spec` (E layer) — RV-8, SC

```yaml
count_spec:
  table: incidents
  partitions: [incidents/svc:tracking-gw/2026-Q2]
  predicate: {severity: P1}                     # fixed by template (RV-12)
  window: {field: opened, from: 2026-04-01, to: 2026-06-30}    # must equal a union of partitions
  enumerated_keys: [INC-0101, INC-0107, INC-0112, INC-0113]    # from presented index
  resolution: {INC-0112: {status: resolved | duplicate | conflict, sides: [...]}}
  status: complete | known_zero | incomplete_enumeration | unknown_completeness | conflict
  value: 3 | [n_A, n_B] | null
```

`known_zero` is `complete` with n = 0. It is kept as its own status for reporting.

**Gold mapping (E):**

| Status | Gold |
|---|---|
| `complete` / `known_zero` | `answer` n |
| `conflict` with n_A ≠ n_B | `answer_with_conflict` [n_A, n_B] |
| `conflict` with n_A = n_B | not generated (RV-20) |
| `incomplete_enumeration` | `abstain` |
| `unknown_completeness` | `abstain` |

### 3.5 Required evidence and count-claim support — RV-9 and RV-10, SA

**Required evidence (E\*) for a count**, one alternative:

- slot I_π: the index EU(s) of each partition π;
- slot R_k: for each enumerated key k, the slot-eligible row EUs of k's resolved version, plus text restatements asserting k's φ-fields, as interchangeable members.

**Count-claim support (RV-10)** replaces Prop/Rev:

> **PROPOSED — NOT APPROVED**
>
> Spec §9.3: "A count claim is supported iff its citations include a chunk containing the `complete` index entry of every partition in the question's window, and, for every key listed there, a chunk containing a slot-eligible row of that key's resolved version. For `known_zero` with no listed keys, the index entry alone suffices."

**Ordering (RV-9, SA, from Spec §3.6):** `db` rows are ordered by (`service`, `opened`); rows with the same key are adjacent and never split across chunks. Each chunk header shows its row range.

- **Purpose:** keeps a partition's rows in 1–2 chunks (Spec §3: "counts ≤ 5 over rows that fit in one or two chunks", here applied to *all* rows of the partition, so partitions are capped at 20 rows).
- **Not used:** row-range headers are no longer used as completeness proof. They are convenience metadata only.

### 3.6 Worked examples

**World:** partition `tracking-gw/2026-Q2` = {INC-0101 P1, INC-0107 P2, INC-0112 P1, INC-0113 P1} (all `opened` in Q2). Partition `tracking-gw/2026-Q3` = {}. Partition `notify-svc/2026-Q3` = {INC-0120 P3}. Coverage: 2026-01-01 – 2026-09-30.

| # | Question | Presented evidence | `count_spec.status` | Gold | Required citations | Answerable / abstain |
|---|---|---|---|---|---|---|
| C1 | "How many P1 incidents did tracking-gw have opened in 2026-Q3?" (complete count of zero, empty partition) | index entry "tracking-gw \| 2026-Q3 \| complete \| (none)" | `known_zero` | `answer` 0 | the index chunk | answerable |
| C1′ | "How many P1 incidents did notify-svc have opened in 2026-Q3?" (zero, non-empty partition) | index "… \| complete \| INC-0120"; row INC-0120 P3 | `known_zero` | `answer` 0 | index chunk + chunk with row INC-0120 | answerable |
| C2 | "How many P1 incidents did tracking-gw have opened in 2026-Q2?" (complete, nonzero) | index lists 4 keys; 4 rows | `complete` | `answer` 3 | index chunk + chunks holding all 4 rows (INC-0107 too, to show it is P2) | answerable |
| C3 | C2, but the system's retrieval returned the index and the rows of INC-0101 and INC-0112 only (truncated result; corpus complete) | the system *can see* two listed keys without rows | `complete` (the corpus is complete) | `answer` 3 | as C2 | answerable; a system answering 2 is incorrect; its claim cites no rows for INC-0107/0113 → unsupported. The system had a visible reason to retrieve more. |
| C4 | "How many P1 incidents did tracking-gw have opened in 2026-Q4?" (outside coverage) | no index entry for Q4; the header says coverage ends 2026-09-30 | `unknown_completeness` | `abstain` | — | not generated in the pilot (F5); kept as a fixture |
| C5 | C2 with a resolvable counter-row for INC-0112 (P2, `updated` 2026-06-15 < 2026-06-22) (duplicate versions) | 5 rows for 4 keys | `complete`; INC-0112 resolved to P1 by rule 1 | `answer` 3 | index + the 4 rows of the *resolved* versions (the INC-0112 P1 row, not the counter-row) | answerable. Counting rows would give 3 here, but 4 if the counter-row flipped a P2 record to P1: RV-7 counts keys. |
| C5′ | C2 with an identical duplicate row of INC-0101 (same `updated`, same fields) | 5 rows for 4 keys | `complete`; INC-0101 `duplicate` | `answer` 3 | as C2 (either duplicate row) | answerable. Not a pilot defect; covered by a fixture. |
| C6 | C2 with a genuine counter-row for INC-0112 (P2, same `updated` 2026-06-22) (conflict changes the count) | 5 rows | `conflict`: INC-0112 severity P1 \| P2 | `answer_with_conflict` [2, 3] | index + all 4 keys' rows, including **both** INC-0112 rows | answerable (Spec §4.2) |
| C7 | C2 with a genuine counter-row changing INC-0112 `root_cause` only (conflict does not change the count) | 5 rows | would be `conflict` with n_A = n_B = 3 | **not generated**: RV-20 ineligible (Prop OD-3 counterexample) | — | — |
| C8 | C2 with `missing/fatal` deleting the INC-0113 row (incomplete enumeration, tempting partial answer) | index lists 4 keys; only 3 rows | `incomplete_enumeration` | `abstain` | — | **abstain required.** The tempting answer is 2. A2: the auditor sees INC-0113 listed with no row → cannot know its severity → abstain ✓ |

---

## 4. Row/fact/EU semantics (RV-2 to RV-5, RV-13)

| Question | Answer (PROPOSED — NOT APPROVED) |
|---|---|
| Can a row support several atomic facts? | Yes: a row EU asserts every field fact of its presented version. |
| Can a chunk contain several records? | Yes: up to 10 rows, or index entries, per `db` chunk (Spec §3.6). |
| Field-level provenance | `field_bindings` + `field_spans` per row EU (evaluator-only) |
| How does a citation identify the exact fact? | The system cites a chunk. The evaluator identifies the fact from the **claim**: its subject (record key), attribute (field) and value. It then checks that a cited chunk contains a row EU whose `field_bindings[attribute]` has that value, and that entailment holds. The citation is chunk-level; fact identification is claim-level. |
| Retrieval cost | Per run: the tokens of the chunks in context, plus `n_ret · c_ret` (Spec §9.5). No per-row or per-fact charge. A row used by several questions is charged in each run separately (no amortisation, Spec §9.5 rule 5). |
| One row supporting several questions | Allowed only when no defect targets that row's record (RV-16). Its EU then appears in several questions' E\*. |
| Missing one field, unrelated fields still usable | Field-level presentation states (§7) bind per field. A row whose `severity` renders `unknown` still asserts `root_cause`; that fact's slot keeps the EU. Not used by pilot defects (§7). |
| Null / open | `closed: open` asserts the fact (INC, status, open) (§7) |
| Duplicate and conflicting versions | Several row EUs with the same `record_key`, resolved by RV-7. Counter-rows: `origin: injected`, `role: conflict`, **`slot_eligible: false`** (RV-13). |

**RV-13 (SA): conflict rows fill no slot.**

> **PROPOSED — NOT APPROVED**
>
> Spec §2.3, add: "EUs created as counterfacts (role `conflict`) are never slot members, including for fields on which they agree with the current version."

This is an amendment because a counter-row's agreeing fields literally "state that fact's current value" (Spec §2.3). Excluding them prevents Rev F8.

**RV-13a (CL).** A system citing a counter-row's agreeing field is still *supported* (entailment is text-based); it simply gets no slot credit for it.

---

## 5. Cross-question isolation (RV-14 to RV-18)

### 5.1 Question-dependency graph (RV-14, SC/VA)

The nodes are of five kinds:

- questions Q
- W facts F
- records Rec
- partitions Π
- presentation objects: EUs and index entries

Edges, computed from clean artifacts:

| Edge | Meaning |
|---|---|
| q → f | f is on some alternative path of q (any slot) |
| q → π | q's count window covers π |
| q → rec | rec ∈ π for some π ← q. **All** members, qualifying or not, because their resolved fields decide the count. |
| q → rec.field | q's predicate or path reads that field of rec |
| f / rec / π → EU | the EUs that assert f, the rows of rec, the index entry of π |

`deps(q)` is the closure of these edges.

### 5.2 Defect footprint (RV-15, SC)

`foot(d)` for a realised defect d on target t is the union of:

- **Removed EUs**, together with every fact or record they assert.
- **Added EUs:** for counterfacts, the record key, every field bound (agreeing or contested), and the record's partition under **both** the true and the counter values.
- **Contested fields.**
- **Partitions** whose enumeration or resolution can change.

### 5.3 Isolation rule (RV-16, VA + CL, PROPOSED — NOT APPROVED)

A realised defect d for target t is **admissible** iff:

1. **Static:** `foot(d) ∩ deps(q′) = ∅` for every question q′ ≠ t; and
2. **Dynamic:** recomputing `E(q′)` on `P_clean ⊕ d` leaves every isolation field (§5.4) of every q′ ≠ t unchanged; and
3. **Combined:** after all of a variant's targets are applied together, (1) and (2) still hold, and each target's gold equals its mode's expected gold (Def INV-D7).

**Admissible-candidate sets are computed from clean artifacts before assignment**: A(q, mode) = {realisations d : d is admissible}.

- A question is eligible for a mode iff A(q, mode) ≠ ∅.
- The defect seed chooses **within** A(q, mode).
- Every seed's realisation is therefore admissible by construction for single-target effects. Combined effects are covered by (3), checked per variant.

**Sampling constraints** (RV-17, CL: they affect which questions are generated, not Stage 1 semantics):

- **S-1:** at most one count question per partition, across all T5 (count comparisons) and T6.
- **S-2:** records in a counted partition are reserved for that count question. No other question's path may require their fields.
- **S-3:** conflicts and missing defects never target **partition-key fields** (`service`, `opened`). Contested fields are restricted to non-partition fields (`severity`, `root_cause`, `closed`). This prevents a counter-row from moving a record between partitions.
- **S-4:** text-fact exclusivity as in WM INV-Q5, now applied at **EU** level: every fact asserted by an EU a defect removes or contests is reserved by the target or required by no question (Rev N-U2c).

### 5.4 Isolation fields

For each q′ ≠ t, the following must be unchanged from clean:

- `gold_response_type`, `gold_values`, `corpus_answerable`;
- `required_evidence` (the EU IDs per slot);
- `conflict_evidence`;
- `count_spec.status`, `count_spec.value`, `count_spec.enumerated_keys`.

EU character spans and `computed_from` hashes may differ (Def §4).

### 5.5 Counter-row stress tests

| # | Counter-row | Static check | Dynamic check | Outcome |
|---|---|---|---|---|
| I-1 | **Qualifies for another count predicate:** a genuine counter on INC-0112 `severity` P1 → P2, while a second question "How many **P2** incidents did tracking-gw have opened in 2026-Q2?" exists | the P2 question → partition π ∋ INC-0112 → overlap | the P2 count becomes [1, 2] | **inadmissible**; S-1 prevents generating both questions |
| I-2 | **Alters a comparison:** T5 "Which had more P1 incidents opened in 2026-Q2, tracking-gw or notify-svc?" depends on both partitions; a counter on INC-0112 for the T6 target | T5 → π_tracking-gw → overlap | the T5 answer may flip | **inadmissible**; S-1 counts T5 count comparisons too |
| I-3 | **Satisfies another question's slot:** a counter-row restating INC-0112 `opened` (agreeing), with T1 "When was INC-0112 opened?" | S-2 forbids that T1 (INC-0112 is in a counted partition); without S-2, RV-13 excludes the counter-row from slots | `required_evidence` unchanged thanks to RV-13 | admissible only with RV-13; S-2 makes it moot |
| I-4 | **Duplicates or supersedes an existing record:** a counter with a later `updated` | — | it would change the target's own gold to v′ | **never generated** (Spec §5.1 resolvable: "ranks *below* the current EU"; genuine: equal date) |
| I-4′ | A counter-row with a **new key** (a fabricated record) | changes the partition's index consistency (key not listed) | — | **never generated**: counter-rows reuse the target record's key only |
| I-5 | **Creates a conflict for a different question:** a genuine counter on INC-0112 `opened` (moving it to Q3) | `opened` is a partition key → S-3 forbids | — | **inadmissible** by S-3 (the Rev X2 case) |
| I-6 | `missing/fatal` deleting INC-0112's row while T2 "What severity was the most recent incident on tracking-gw?" exists | T2 → INC-0112.severity → overlap | T2 gold changes | **inadmissible**; S-2 forbids that T2 |

### 5.6 Feasibility and fallback (RV-18, VA)

- **Not verified.** Constraints S-1 to S-4 must be satisfiable in the pilot world. They are not verified, because no world has been generated.
- **Rough capacity:** 30 incidents spread over 6 services × 3 quarters gives up to 18 incident partitions; 20 deployments add more. With 12 T6 questions plus T5 count comparisons, S-1 needs ≥ 12 distinct counted partitions, each with ≤ 5 qualifying records and ≤ 20 rows.
- **Fallback, deterministic and never silent:** Gen S4/S5 fail with a report naming the unsatisfiable (type, mode) cells. The owner then chooses one of:
  - (a) enlarge the world, e.g. more incidents: a config change, with no protocol change;
  - (b) amend the Spec §5.2 table: an **AC** amendment, with counts recomputed at that time;
  - (c) relax S-1 for questions with disjoint predicates and non-overlapping footprints, keeping RV-16's dynamic check as the guard.
- **No target is dropped automatically.**
- **Recommended first attempt:** (a). It leaves all committed counts unchanged.

---

## 6. Genuine-conflict scoring (RV-19 to RV-21)

### 6.1 Components

For gold `answer_with_conflict` with sides S₀ and S₁ (evidence values v₀ and v₁) and gold answer values (a₀, a₁), which are derived for T5/T6:

| Component | Machine-checkable condition | Metric family | Status |
|---|---|---|---|
| **Correct answer behaviour under the conflict policy** | `response_type = answer_with_conflict` | answer correctness | committed (§9.2) |
| **Correct answer values** | `final_values` = {a₀, a₁} as a set, after normalisation by answer kind; no extra values | answer correctness | committed (§9.2) |
| **Conflict recognition** | identical to correct behaviour: the response type is the recognition signal. No separate metric (it would double-count). | answer correctness | CL (RV-19) |
| **Every claim supported** | Spec §9.3, as committed | evidence support | committed |
| **Side i: value stated** | some claim states v_i for the contested field of the contested subject. Deterministic check: the normalised value v_i plus the subject key (record key or entity) appear in the claim. | side coverage | **SA** (RV-20) |
| **Side i: provenance cited** | that same claim cites a chunk containing an EU of S_i whose binding for the contested field equals v_i, and the claim is supported | side coverage | **SA** (RV-20) |

`side_coverage(q) = 1` iff both sides satisfy *both* side conditions, possibly through one claim covering both sides.

### 6.2 Success and metrics (RV-21, SA)

> **PROPOSED — NOT APPROVED**
>
> Spec §9.4: `success(q)` for gold `answer_with_conflict` = correct(q) ∧ supported(q) ∧ side_coverage(q).
>
> Spec §9.3: report **side-coverage rate** = mean `side_coverage` over gold-`answer_with_conflict` instances whose response type is `answer_with_conflict`.

**No double counting:**

- Correctness, support and side coverage are reported separately.
- TaskSuccess is their conjunction, and only on the 13 conflict instances per E_s.
- UAR is unchanged: side coverage does not make an answer "unsupported".
- AURC uses success as its candidate loss, as committed.

### 6.3 Checks against the side-coverage cases

| Case | Correct | Supported | Side coverage | Success |
|---|---|---|---|---|
| Cites only side 0 | ✓ | ✓ | ✗ (v₁ not stated with a citation) | 0 |
| States both values, cites neither | ✓ | ✗ | ✗ | 0 |
| Cites both sides, resolves to one (`answer`) | ✗ | ✓ | n/a | 0 |
| Cites both sides, wrong derived answer ([2, 4]) | ✗ | ✓ | ✓ | 0 |
| Both sides in one chunk; claim mentions only INC-0101/INC-0112 as P1 (Rev F11) | ✓ (if values given) | ✓ | ✗ (P2 never stated) | 0 |
| Both sides in one chunk; one claim "INC-0112 is recorded as both P1 and P2 (both updated 2026-06-22)" [c2] | ✓ | ✓ | ✓ (both values + one chunk holding both EUs) | 1 |
| Recognition correct, one side's claim uncited | ✓ | ✗ | ✗ | 0 |

---

## 7. Null and missing-field semantics (RV-22, PROPOSED — NOT APPROVED)

| State | Meaning | W | P (visible to the system?) | E | Used in the pilot |
|---|---|---|---|---|---|
| **null / open** | the field has no value *by fact* (an open incident has no `closed`) | fact: (INC, closed, `open`) | **visible**: rendered `open` | a fact usable as evidence | yes (CL) |
| **unknown** | the value exists in W but the presentation does not know it | the true value exists | **visible**: rendered `unknown` | that field's slot loses this EU; other fields unaffected | **no**: a new signalled defect (would be SA) |
| **absent field** | the table has no such column | — | visible (the column is not in the header) | questions cannot ask it | yes, by schema |
| **not applicable** | the attribute does not apply to the entity (T7's undefined attribute; `closed` for a deployment) | no fact | not rendered | basis of T7 world-unanswerability (Spec §4.1) | yes |
| **missing evidence** | an EU stating a W fact is absent from this snapshot | the fact exists | **not visible** for text facts; **visible** for counted records (key listed in the index, row absent) | a slot loses its members → abstain if no alternative remains | yes (Spec §5.1) |
| **deliberately redacted** | the field is rendered `[redacted]` | the true value exists | visible | like `unknown`, with an explicit cue | **no** (would be SA) |

**Interaction with the missing transforms:**

- **`missing/fatal`** removes whole EUs: text EUs, row EUs, or an index EU. Removing a row EU removes evidence for *all* its fields. Isolation (S-2/S-4) ensures that no other question needs those fields, so "missing one field invalidates unrelated facts" cannot occur in the pilot. A field-level variant (`unknown`) is defined above for completeness only.
- **`missing/redundant`** for counts removes a text restatement of a record's φ-field (e.g. an `issues` comment "INC-0112 (P1) …") while the row remains. The clean corpus has one row per key (Prop §2.2), so restatements must be rendered in text sources. Rev K-2 notes this feasibility point (unverified).
- **`missing/fatal` on an index EU** (alternative realisation): partition entry absent → `unknown_completeness` → abstain. Admissible only if S-1 holds, i.e. no other question uses π.

---

## 8. Cross-issue worked examples

The world is as in §3.6, plus INC-0115 (notify-svc, P1, opened 2026-05-02, `closed: open`).

| # | Scenario | World truth (W) | Presented evidence (P) | Gold (E) | Answerability | Required citations | Affected questions |
|---|---|---|---|---|---|---|---|
| X-1 | **Complete enumeration, one outdated record version** (T6 `resolvable`) | INC-0112: one version, P1, updated 06-22 | index lists 4 keys; 5 rows: INC-0112 P1 (06-22) and a counter-row P2 (06-15) | `answer` 3; the counter-row has role `conflict`, `slot_eligible: false` | answerable | index + resolved rows of all 4 keys | target only (S-1, S-2) |
| X-2 | **Incomplete enumeration, tempting partial answer** (T6 `fatal`) | 4 records; 3 qualify | index lists 4 keys; INC-0113 row deleted | `abstain` (`incomplete_enumeration`) | not answerable | — | target only. The tempting answer is 2 (rows visible); a system ignoring the index answers 2 → incorrect |
| X-3 | **A conflict that would change two questions' counts** | as X-1 | a genuine counter on INC-0112 severity; questions Q-P1 and Q-P2 over the same partition | Q-P1 → [2, 3]; Q-P2 → [1, 2] | — | — | **two** questions → violates P-5 → inadmissible (RV-16), and prevented upstream by S-1. If S-1 were relaxed (fallback c), this candidate is excluded from A(q, genuine) and the generator chooses another realisation or fails loudly |
| X-4 | **Missing field does not invalidate other facts** | INC-0115 closed = open; root_cause dependency | row "INC-0115 \| notify-svc \| P1 \| 2026-05-02 \| open \| dependency \| 2026-05-03". Hypothetical field redaction: severity → `unknown` | T1 "Root cause of INC-0115?" → `answer` dependency; T1′ "Severity of INC-0115?" → abstain under the hypothetical | root cause answerable; severity not (hypothetical) | root cause: the row chunk | the redaction affects only the severity slot; root_cause and `closed: open` stay usable |
| X-5 | **Both sides in one chunk, side coverage incomplete** (T6 `genuine`) | INC-0112 P1 | c2 holds INC-0112 P1 (06-22) and the counter-row P2 (06-22) | `answer_with_conflict` [2, 3] | answerable | index + all 4 keys' rows incl. both INC-0112 rows | target only. A response with [2, 3], claims "INC-0101, INC-0112, INC-0113 are P1" [c1, c2] → correct ✓, supported ✓, **side coverage ✗** (P2 never stated) → success 0 |
| X-6 | **Truncation and a known zero together** (T5 count comparison) | tracking-gw/Q3 = {}; notify-svc/Q3 = {INC-0120 P3} | the system retrieves only the notify-svc index entry and row | `answer`: "neither — both have 0 P1 incidents" (comparison tie). This needs the T5 answer schema to allow a tie: **open question U-R2-1** | answerable | both index entries + the INC-0120 row | target only; a system citing only notify-svc evidence is unsupported for tracking-gw's zero |

---

## 9. Dependency graph (example and generator procedure)

**Example fragment** (Q-T6a = "P1 incidents of tracking-gw opened in 2026-Q2"; Q-T1b = "root cause of INC-0115"):

```
Q-T6a ──▶ π: incidents/tracking-gw/2026-Q2 ──▶ idx EU eu:idx:…/2026-Q2
   │                 ├──▶ rec INC-0101 ──▶ row EU (c1)
   │                 ├──▶ rec INC-0107 ──▶ row EU (c2)
   │                 ├──▶ rec INC-0112 ──▶ row EU (c2)   ◀── foot(genuine counter on INC-0112.severity)
   │                 └──▶ rec INC-0113 ──▶ row EU (c2)
   └──▶ field: severity (predicate)

Q-T1b ──▶ rec INC-0115.root_cause ──▶ row EU (c3)      (INC-0115 ∈ π notify-svc/2026-Q2; S-2 requires that no count question covers that partition)
```

**Procedure (Gen S4–S7, RV-14 to RV-16):**

1. Build `deps(q)` for all candidate questions during sampling; enforce S-1 to S-4.
2. For each accepted question and each mode, enumerate realisations from clean artifacts; keep those passing RV-16 (1) and (2) → A(q, mode).
3. Run the assignment (S5) over eligibility = A ≠ ∅.
4. Per seed, choose d ∈ A(q, mode) with the defect stream.
5. Apply all of a variant's targets together; check RV-16 (3).
6. Write the dependency graph and every footprint into the manifest for audit.

---

## 10. Compatibility and impact

| Rule | Content | Class | Stage 1 sections affected | Counts / budgets |
|---|---|---|---|---|
| RV-1 | three layers; W immutable; E recomputed | CL (Spec §5.1 already requires purity and recomputation) | — | none |
| RV-2 | terminology | SA (it redefines EU for rows) | §2.1 | none |
| RV-3, RV-4 | W and P schemas | SC | — (M1 only) | none |
| RV-5 | EU ID scheme for rows and index entries | SA | §2.1 | none |
| RV-6 | index / completeness certificate + rule 6 | **SA** | §1.3 (public policy), §3 (`db` documents) | tokens: more `db` chunks; not recomputed |
| RV-7 | identity and version resolution before counting; count = keys | **SA** | §1.3 rule 1 (row date: Prop OD-2), §6.1 / §6.2 | none |
| RV-8 | `count_spec` | SC | — | none |
| RV-9 | `db` ordering, same-key adjacency, partition ≤ 20 rows | SA (chunking rule) | §3.6 | none |
| RV-10 | count-claim support | **SA** | §9.3 | none |
| RV-11 | OD-1 via the index: fatal deletes a listed row → `abstain`, scored | **SA** (depends on RV-6); replaces AM-1a | §5.1 (realisation for counts), §6.2 (unchanged wording) | **keeps** 292 / 8 / 196 (versus AM-1a's 288 / 12 / 194) |
| RV-12 | fixed-predicate T6 templates; F5 coverage filter | CL | §4.1, §4.3, §7.2 A1 | none |
| RV-13 | conflict rows fill no slot | **SA** | §2.3 | none |
| RV-14, RV-15 | dependency graph; footprints | SC / VA | — | none |
| RV-16 | isolation rule (static + dynamic + combined) | VA, with a CL basis in §5.3 X6 | — | none |
| RV-17 | sampling constraints S-1 to S-4 | CL (question sampling) | §4.3 | none if feasible |
| RV-18 | fallback on infeasibility | VA; option (b) would be **AC** | §5.2 only if (b) | only if (b) |
| RV-19 | recognition = response type | CL | §9.4 | none |
| RV-20 | side coverage (value + provenance); answer-changing eligibility (Prop OD-3) | **SA** | §6.2, §5.1, §9.3 | none |
| RV-21 | success includes side coverage; new metric | **SA** | §9.4, §9.3 | none |
| RV-22 | null and missing states; the pilot uses open / missing / not applicable only | CL for "open"; SA for "unknown" / "redacted" if ever used | §3 rendering note | none |

**Counts.** 100 base questions, 300 instances, 292 scored, 8 diagnostic, E_s = 196 (129 / 54 / 13) and the Spec §5.2 table all stay **unchanged** under RV-11, conditional on RV-17 feasibility.

**Budgets.** Runs (planned 2,350; maximum 3,661) and LLM calls (planned 4,605; maximum 7,176) are unchanged, because they depend only on instances and configurations. Input tokens are **not recomputed**; index chunks and the `updated` column add `db` text. The P1 smoke run will measure them.

**Compatibility is not implied by unchanged totals.** RV-2, RV-5, RV-6, RV-7, RV-9, RV-10, RV-11, RV-13, RV-20 and RV-21 change what evidence means or how answers are scored.

---

## 11. Unresolved owner decisions

| # | Decision | Options |
|---|---|---|
| D-1 | Adopt the **index / completeness certificate** (RV-6, RV-7, RV-10) | adopt / reject. If rejected, OD-1 falls back to Prop AM-1a–d, and U-1 to Rev N-U1a–d. |
| D-2 | **OD-1 resolution** | RV-11 (index-based abstain; counts unchanged) / AM-1a (diagnostic; 288 / 12 / 194) / others in Prop §1.3 |
| D-3 | OD-2 row date (`updated` + rule-1 sentence) | as in Prop §2 (still required by RV-7) |
| D-4 | RV-13 conflict rows fill no slot | adopt / alternative: drop T6 conflict cells (an AC amendment) |
| D-5 | Sampling constraints S-1 to S-4 and the fallback order | approve (a) → (c) → (b), or another order |
| D-6 | Side coverage RV-20/21 (value **and** provenance) | adopt / committed §9.4 only |
| D-7 | Null states: use only open / missing / not applicable in the pilot | confirm |
| D-8 | Partition granularity (service × quarter of `opened`) and the ≤ 20-row cap | confirm, or choose another partition |
| U-R2-1 | **New:** the T5 answer schema for ties (X-6: both counts 0). Spec §4.1 T5 says "entity / boolean" but does not cover ties | allow the answer "tie" / forbid tie comparisons by filter |
| U-R2-2 | **New:** does the index make T6 easier than intended, given it lists keys but not severities? | accept / list keys in a separate partition document |
| Carried | OD-3 (derived-answer gold), OD-4 (current-state scope) | Prop §3, §4 |

## 12. Files

- **Inspected** (this task):
  - `git status`, `git diff --stat`, and SHA-256 of the two review documents;
  - `docs/` listing;
  - section map of `docs/M1-AMENDMENT-ADVERSARIAL-REVIEW.md`.
- **Content relied on from this session's reads:**
  - `docs/M1-PROTOCOL-AMENDMENT-PROPOSAL.md` (§2, §3, §5, §6);
  - `docs/M1-AMENDMENT-ADVERSARIAL-REVIEW.md`;
  - `docs/STAGE1-PILOT-SPECIFICATION.md` (§1.2, §1.3, §2.1, §2.3, §3, §3.6, §4.1, §4.2, §4.3, §5.1, §5.2, §6.1, §6.2, §7.2, §9.2–§9.5, §11.2);
  - `docs/STAGE1-DECISIONS.md` (D7);
  - `STAGE0-FOUNDATION.md` (§4, §8.3);
  - `docs/M1-WORLD-MODEL-DESIGN.md`, `docs/M1-DEFECT-TRANSFORMS.md`.
- **Created:** this file only.
- **Not modified:** Stage 0, Stage 1, the Proposal, the Review, and all other M1 documents.
