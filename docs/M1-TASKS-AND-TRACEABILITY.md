# M1 — Implementation Tasks, Decisions, Open Questions, and Traceability

**Status:** For review. Implementation has not started and waits for approval.
**Date:** 2026-10-27
**Status update (2026-11-04, F7 reconciliation).** The owner has decided OD-1, OD-2 and OD-3 (Reg D-2; Reg D-3, scope A; Reg OD-3 and D-7). OD-6 is partly resolved (§3.3). The option analysis in §3 is kept as the historical record, with a status line added under each decision. Statuses are taken from `M1-OWNER-DECISION-REGISTER.md`, the authority; this document decides nothing. **Not resolved here and still open:** K-10 (the wider WM update and the remaining design-document updates), S5 D1–D3, A-6, NULL, D-5, D-6, OD-4 (not reviewed in this reconciliation), and the Stage 1 amendments A-1 to A-10 (none applied).
**Package:**

- [M1-WORLD-MODEL-DESIGN.md](M1-WORLD-MODEL-DESIGN.md) (WM)
- [M1-GENERATOR-DESIGN.md](M1-GENERATOR-DESIGN.md) (Gen)
- [M1-DEFECT-TRANSFORMS.md](M1-DEFECT-TRANSFORMS.md) (Def)
- [M1-VALIDATION-PLAN.md](M1-VALIDATION-PLAN.md) (Val)
- this document

---

## 1. Decisions made in this package

Each decision is either required by a committed rule or is an implementation need. None changes Stage 0 or Stage 1.

| ID | Decision | Why | Where |
|---|---|---|---|
| DM-1 | Defects are **operations on a structured render plan** (add/remove block or document; no modify), followed by full deterministic re-rendering | Makes the clean→variant delta exact and checkable (Spec §5.1 manifest "every EU and document added, removed, or modified"); spans stay correct | Def §1 |
| DM-2 | RNG = **keyed counter-mode SHA-256 streams**, keyed by stage/purpose/record; stdlib only; no `random.Random`, no floats | Byte identity across platforms and versions (Spec §14); changing one stage or record cannot shift unrelated draws | Gen §3 |
| DM-3 | Reproducibility target is **byte-identical** canonical output (not merely semantic) | Spec §14 says byte-identical, hash-checked | Gen §1, §4 |
| DM-4 | Every T1–T6 question has **exclusive reserved (anchor) facts**; defects may remove or contest target-slot facts that are reserved facts; collateral facts removed with a whole row need not be reserved (Reg RR-1) | Needed for X6 = 0 (non-target gold unchanged, Spec §5.3). For text-fact operations, by design argument it implies the committed target-disjointness rule (to be tested, T-I11). For whole-row operations, non-target isolation is established by I-1 recomputation, and the S5 comparison unit (D3) is undecided | Def §2; WM INV-Q5 |
| DM-5 | Candidate sets are computed **from clean artifacts only**, before any defect seed is used | By design argument, for text-fact operations, disjointness then holds for both seeds and seeds cannot interact (to be tested, T-I11/T-I18). For whole-row operations, non-target isolation is established by I-1 recomputation (Reg RR-1), and the S5 comparison unit (D3) is undecided | Def §2.2, §1.4 |
| DM-6 | Gold uses a **set-level `resolve()`** that applies Spec §1.3 rules in order (authority filter → recency → decision) | Pairwise ranking is ambiguous with ≥ 3 statements | WM §4 |
| DM-7 | Counterfacts and signals live **in defect manifests, never in `world.json`** | The world stays the clean truth; defects stay auditable | WM §3.6 |
| DM-8 | **Held-out question files are sealed** outside `public/` with a hash commitment; dev and held-out hidden gold are in separate directories (`data/hidden/{build,dev,heldout}/`) | Makes held-out separation enforceable **at the artifact level** (Spec §8.1, L6). Tool-level access control is downstream (Val P17). | Gen §2.2 |
| DM-9 | **No cost fields in any M1 artifact.** M1 exports only the instance inventory, evaluation sets and `r0_question_text` reuse groups | Keeps output reuse and per-instance inference cost structurally separate (Spec §9.5) | WM §3.9 |
| DM-10 | Split by **largest remainder** on (type × mode) cells | Exactly 60/40 with T7 9/6 (Spec §8.1, §12.1) | Gen §3.6 |
| DM-11 | Constrained sampling uses **bounded, recorded retry indices inside declared streams**; never silent re-seeding; infeasible → fail with no partial output | Determinism and auditability | Gen §3.4, §7 |
| DM-12 | S4 enforces per-type **eligibility quotas** derived from the Spec §5.2 rows | The assignment table must be satisfiable; quotas are config, not random | Gen §3.5 |
| DM-13 | `instance_id`, `doc_id` and `chunk_id` are **salted hashes**, with the salt derived from `world_seed` | Opacity against accidental leakage plus deterministic regeneration; threat model stated | WM §2.1 |
| DM-14 | Chunk IDs include the chunk-text hash, so modified documents get new chunk IDs and untouched ones keep them | Exact chunk-level diff | WM §2.2 |
| DM-15 | Variants are built **only from clean artifacts + the shared assignment**, never from another variant; target order does not matter | No cross-variant reuse or dependence (T-I18) | Def §1.4 |

## 2. Implementation tasks

The **Plan** column maps each task to the committed `STAGE1-IMPLEMENTATION-PLAN.md` milestone it implements (OD-13).

**Two different gates:**

- **Can begin** means code and tests may be written now, against the proposed defaults, with OD-dependent behaviour parametrised. Rework is possible if an OD is decided differently.
- **Acceptance requires** means the task cannot be accepted (marked done) until those ODs are decided or their defaults confirmed.

No task is accepted on a default the owner has not confirmed. The OD classes are in §3.

| Task | Plan | Deliverable (files under `code/ebr/` unless noted) | Depends on (tasks) | Can begin | Acceptance requires | Tests that must pass | Acceptance criteria |
|---|---|---|---|---|---|---|---|
| **K1** Foundations | M1 | `pyproject.toml` (stdlib + pytest); `common/canonical.py`, `common/rng.py`, `common/ids.py`; `.gitignore` adds `data/` | — | now | — (no OD) | T-U3–T-U7, T-U22 | Known-answer RNG vectors committed; lint finds zero forbidden calls |
| **K2** Schema | M1, M2 | `world/schema.py`, `world/catalogue.py` | K1 | now | confirmation of OD-5, OD-8, OD-9, OD-12 | T-U1, T-U2 | Every WM §3 record has a validator; invalid fixtures are rejected with field-level errors |
| **K3** Precedence | M1 | `world/precedence.py` (`resolve`, `rank`, policy text) | K2 | now: rules 1–5 for `api_behaviour`, `policy`, `org` | **OD-2** (decided by Reg D-3, scope A: `incidents` and `deployments` rows carry `updated`; Stage 1 amendments not applied); confirmation of OD-7, OD-9 | T-U9 (the `record` cases `xfail` until OD-2) | Truth table passes, with no `xfail` remaining; `policy.md` text equals Spec §1.3 rules 1–5 verbatim |
| **K4** World generator | M1 | `world/generate.py`; `configs/m1/pilot.json`; toy fixture config | K2, K3 | now | confirmation of OD-12 | T-I6 (world part), T-I1 (S1 only) | Pilot entity counts per Spec §1.1; INV-W1–W7 hold; two builds byte-identical |
| **K5** Render plan, renderers, chunker | M3 | `render/plan.py`, `render/text.py`, `corpus/chunker.py`, `corpus/snapshot.py`; `configs/m1/pools/*.json` | K4 | now | **OD-4** (anchor history in clean); **OD-2** (decided by Reg D-3, scope A: `incidents` and `deployments` render `updated`; `ownership` rows undated); confirmation of OD-14 | T-U12, T-U13; INV-R1–R7 | Clean snapshot builds; INV-R5 and INV-R7 hold; a human reads 1 sample per source (Plan M3 acceptance) |
| **K6** Gold function | M4 | `gold/compute.py` | K3, K5 | now, with fixtures for the unambiguous Spec §6.2 rows | **OD-3** (decided by Reg OD-3 and D-7; A-8 to A-10 not applied); **OD-4**; **OD-1** (decided by Reg D-2: index-based T6 `fatal`, gold `abstain`; A-3 and A-5 not applied) | T-U11 | Every Spec §6.2 row fixture passes, including the OD-dependent ones |
| **K7** Questions | M4 | `questions/generate.py`, `questions/filters.py`, `questions/bm25_min.py`, `questions/templates/*.json` | K5, K6 | now (sampler, filters, exclusivity, T1–T5 templates) | **OD-1, OD-2, OD-3** (decided: Reg D-2, D-3 scope A, OD-3 and D-7; they change T6/T5 eligibility; the dependent Stage 1 amendments are not applied); confirmation of OD-6 (partly resolved, §3.3), OD-7, OD-10 | T-U14, T-U15; INV-Q1–Q6 | Exactly 100 questions in the Spec §4.1 counts; filter report written; quotas met |
| **K8** Assignment and split | M5, M6 | `defects/assign.py`, `split/split.py` | K7 | now (algorithm, on the toy table) | everything K7 requires (the assignment's feasibility depends on eligibility) | T-U8; T-I4, T-I7 | Cells equal the Spec §5.2 table; 60/40 with T7 9/6 |
| **K9** Defect transforms | M5 | `defects/transforms.py`, `defects/manifest.py` | K6, K8 | now, for the 6 modes not affected by OD-1/2/3 (`redundant`, `both_present`, `signalled`, `silent`, `near_miss`, and `resolvable`/`genuine` for non-`record`, value-type answers) | **OD-1, OD-2, OD-3** (decided; see §3.2; Stage 1 amendments not applied); confirmation of OD-7, OD-16 | T-U16–T-U21 | All 8 modes pass the toy fixtures; INV-D1–D13 implemented |
| **K10** Variants and inventory | M5, M6 | Gen S8 and S9 in `cli.py`; `inventory/instances.py` (incl. `assert_reuse_declared`, sealing, dev/held-out gold partition) | K9 | now (inventory, sealing and reuse code on the toy build) | everything K9 requires; confirmation of OD-15 | T-U10; T-I8–T-I10, T-I15–T-I17 | 9 snapshots; 300 / 292 / 8; E_s = 196 each; 100 reuse groups; held-out sealed |
| **K11** Validation and manifests | M6 | `validate/checks.py`, `ebr-validate`; manifests (Gen §5); `tests/leakage/` | K10 | now | everything K10 requires; confirmation of OD-17 | T-I1–T-I3, T-I5, T-I11–T-I14, T-I18, T-I19; T-L1–T-L4, T-L6, T-L7 (T-L5 per OD-17) | `validation_report.json` shows zero failures on toy and pilot |
| **K12** Pilot build freeze | M1–M5 acceptance | `configs/m1/frozen_hashes.json`; `tests/fixtures/golden_hashes_<ver>.json`; short build report in `docs/` | K11 | only after K1–K11 are accepted | **OD-11** (needs network approval); owner sign-off on every OD | full suite | Golden and frozen hashes committed; the Plan M8-A audit can start |

**Critical path:** K1 → K2 → K3 → K4 → K5 → K6 → K7 → K8 → K9 → K10 → K11 → K12.

**What can begin now vs what can be accepted now:**

- **Accepted without any owner decision:** K1 only.
- **Accepted once the non-blocking defaults are confirmed:** K2 and K4. Confirming the defaults is not a new decision.
- **Can begin now, but acceptance waits for an owner-level decision:**
  - K3 waited for OD-2, which is now decided (Reg D-3, scope A); confirmation of OD-7 and OD-9 remains in its acceptance column.
  - K5 waits for OD-4 (not reviewed here); OD-2 is now decided.
  - K6 waits for OD-4 (not reviewed here); OD-1 and OD-3 are now decided (Reg D-2; Reg OD-3 and D-7).
  - K7–K11 waited (transitively) for OD-1, OD-2 and OD-3, which are now decided. Their acceptance still depends on the open items in the status update above.
- **K12** waits for all of the above, plus OD-11.

**Parallelism:**

- K3 can proceed alongside K4 once K2 exists.
- K9's unit-test fixtures can be written alongside K5–K7.
- Work on K3, K5 and K6 that touches the `record` class, T6 `fatal` or derived-answer conflicts should be kept behind a parameter until OD-1, OD-2 and OD-3 are decided. *(OD-1 to OD-3 are now decided; whether to remove the parameter before the dependent Stage 1 amendments are applied is not decided here.)*

## 3. Open decisions

### 3.1 Approval classes

| Class | Meaning | ODs |
|---|---|---|
| **A — owner decision required** | Every available option either changes something the committed protocol fixes, or fills a gap in a way that defines gold labels or visible corpus content. This package recommends at most; it does not decide. | **OD-1, OD-2, OD-3** (all decided by the owner; see §3.2) |
| **B — default supported by the committed protocol** | The committed documents support one reading without changing their meaning. The default is implemented unless the owner objects; explicit confirmation is still requested. | OD-6 (partly resolved, §3.3), OD-7, OD-10 (OD-4 was moved out of this class: see its entry in §3.2) |
| **C — implementation default** | It affects only file layout, names, schema mechanics or test scope, not benchmark meaning. Confirmation requested. | OD-5, OD-8, OD-9, OD-12, OD-13, OD-14, OD-15, OD-16, OD-17 |
| **D — external action** | It needs something outside M1's boundaries. | OD-11 (network access for the name search) |

**Impact vocabulary used below.** Each option is assessed for:

- **Sem:** benchmark semantics, i.e. what a defect or condition means.
- **Ans:** answerability labels.
- **Gold:** gold response type or gold values.
- **Cnt:** assignment counts, or the 300/292/8/196 accounting.
- **Impl:** implementation detail only.

### 3.2 OD-1 to OD-4 in detail

#### OD-1 — `missing / fatal` for T6 aggregation questions (2 targets) — **Class A**

**Status (Register, checked 2026-11-04): RESOLVED by Reg D-2** (approved 2026-11-03; requires a Stage 1 amendment via D-1 and U-1). None of options L, G, H, D or R was chosen. D-2 adopts an **index-based** transformation: the generated T6 `fatal` slot is `R_k` only, no index-entry deletion is generated, and the counts stay 292 / 8 / 196. **Still open:** Stage 1 amendments A-3 and A-5 are not applied (Def says the A2 audit passes only once they are); D-6 and D-5 are unresolved. The analysis below is the historical option record.

**Committed rules involved:**

- **Spec §5.1** `fatal`: "Delete every EU in one slot of every alternative (choose the slot seeded; …)" → gold **abstain**.
- **Spec §5.2:** the T6 row has 2 `fatal` targets.
- **Spec §6.2:** no complete alternative → abstain.
- **Spec §7.2 A2:** the audit passes only if, "reading only the presented corpus and the public policy, the auditor reaches the gold response type and value"; every scored instance must pass A1–A6 before the pilot proceeds.
- **Spec §4.1:** T6 has "Hops 1", "Sources `db` (+1)", answer type count.
- **Spec §3:** counts ≤ 5 over rows in 1–2 chunks.

**The problem.** For a count question, E\* has one slot per counted row. Deleting one row's EU leaves no complete alternative, so the committed gold is `abstain`. But the presented corpus then simply shows a smaller count, and nothing in it reveals a missing row. An auditor following A2 would reach "answer: n − 1", not "abstain". So **the literal realisation is predicted to fail the committed A2 audit** for both T6 `fatal` targets. This is a tension *within* the committed protocol (§5.1 + §6.2 versus §7.2), not a gap only in this design.

**Competing interpretations and options:**

| Option | What it does | Sem | Ans | Gold | Cnt | Notes |
|---|---|---|---|---|---|---|
| **L** literal | delete one counted-row slot's EUs; gold abstain | no change on paper | corpus-unanswerable by the E\* definition | abstain | none | predicted A2 failure → the pilot cannot proceed per §7.2 |
| **G** gap marker | delete the row(s) and render a visible gap in the `db` chunk (e.g. "rows for 2026-Q2 unavailable") | **changes**: T6 "missing" becomes a *signalled* missing, a new visible cue not in Spec §5.1 | unanswerable, detectably | abstain | none | adds a new block kind to the corpus |
| **H** non-row slot | restrict T6 `fatal` targets to questions whose E\* has a non-row slot (the "+1" source in Spec §4.1, e.g. the statement that identifies the service), and delete that slot | narrows the seeded slot choice; T6 `fatal` then tests a missing identifier, not a missing row | unanswerable, detectably | abstain | none | relies on reading "db (+1)" as an extra evidence slot; possible tension with T6 "Hops 1" |
| **D** diagnostic | treat the 2 instances × 2 seeds as diagnostic, like silent staleness | changes | — | diagnostic | **changes** 292 → 288 scored, 8 → 12 diagnostic, E_s 196 → 194 | Stage 1 change |
| **R** reassign | move the 2 T6 `fatal` targets to another mode or type | — | — | — | **changes** the Spec §5.2 table | Stage 1 change |

**Recommendation:** no default. L conflicts with A2, G and H each add or narrow semantics, and D and R change committed counts. If the owner wants counts and gold labels preserved, H is the least invasive. It needs explicit approval of the "db (+1)" reading.

**Approval needed:** yes, explicit.

#### OD-2 — `conflicting / resolvable` for `record` facts (3 T6 targets) — **Class A**

**Status (Register, checked 2026-11-04): RESOLVED by Reg D-3, scope A** (bundle B3, approved 2026-11-02): option (a). `incidents` and `deployments` rows carry `updated`; `ownership` rows stay undated and current-only; WM §3.12 holds the statement-date rule. **Still open:** the Stage 1 amendments (A-4 and the `updated` clause of A-1) are not applied; the dry-run checks R-10 and R-11 have not been run. OD-9 (class C, naming of `record`) is unchanged. The analysis below is the historical option record.

**Committed rules involved:**

- **Spec §5.1** `resolvable`: "Add an EU asserting a different value, in a source/date that the public precedence policy (§1.3) ranks *below* the current EU" → gold: answer with the policy-preferred value.
- **Spec §5.2 note:** "**T6 conflicts** are rendered as a duplicated or contradictory incident row (e.g. the same incident key with two severities)". T6 has 3 `resolvable` targets.
- **Spec §1.3:** rules 2–4 cover `api_behaviour`, `policy` and `org` (ownership, leads) only. Rule 1 ranks "the later-dated statement" within one source. Rule 5: otherwise a genuine conflict.
- **Spec §1.1:** incident attributes are service, severity, opened/closed date, root-cause tag. **Spec §3:** `db` rows show the table name and column header; there are no statement dates.

**The problem.** The Spec §5.2 note requires T6 conflicts to be incident rows. Two rows in the same table are "one source", so only rule 1 can rank them. But rows carry no statement date, so rule 1 cannot decide and rule 5 makes every such conflict *genuine*. As committed, a `resolvable` T6 conflict has no realisation.

**Options:**

| Option | What it does | Sem | Ans | Gold | Cnt | Notes |
|---|---|---|---|---|---|---|
| **(a)** row statement date | render an `updated` column in `incidents` and `deployments` (the row's `Block.date`); the counterfact row has the same key and an earlier `updated` value, so rule 1 ranks it below | adds a visible column not listed in Spec §1.1/§3; policy and gold semantics unchanged | unchanged | answer (policy-preferred) | none | genuine T6 conflicts then use equal `updated` values (still per the §5.2 note) |
| **(b)** amend the public policy | add a rule ranking `db` as authoritative for records | **changes** the public policy text that every system receives | — | — | none | Stage 1 change |
| **(c)** reassign | move the 3 T6 `resolvable` targets to other modes or types | — | — | — | **changes** the Spec §5.2 table | Stage 1 change |
| **(d)** cross-source placement anyway | put the counterfact in `issues` and call it resolvable | — | — | **mislabels**: rule 5 makes it genuine | — | not allowed |

**Recommendation:** (a) is the only option that keeps the committed counts, the public policy and the gold semantics. It does add corpus content (a column), so it is **not** a pure implementation detail.

**Approval needed:** yes, explicit.

#### OD-3 — gold values for genuine conflicts with derived answers (T5: 2 targets; T6: 4 targets) — **Class A**

**Status (Register, checked 2026-11-04): RESOLVED by Reg OD-3 and D-7** (bundle B4, approved 2026-11-03): option (i), answer-level derived `gold_values`, with answer-changing eligibility and strict paired side coverage; D-7 option (a). **Still open:** A-8, A-9 and A-10 are proposed and NOT APPLIED; the stale-supported definition for non-final-hop resolvable conflicts stays open; OD-7 is recorded as an explicit B4 dependency; the per-side alias record has no name yet (WM §3.8). The analysis below is the historical option record.

**Committed rules involved:**

- **Spec §6.1:** `gold_values` is "one value except for conflicts".
- **Spec §6.2:** a genuine conflict → `answer_with_conflict` with "both values, each cited to its own side".
- **Spec §9.2:** for gold `answer_with_conflict`, correct iff "**both** gold values are present" in `final_values`, normalised **by answer kind** (count, entity, boolean, …).
- **Spec §5.2:** T5 has 2 `genuine` targets and T6 has 4. The T6 note above says these are contradictory rows.

**The problem.** For T5 (the answer is an entity or boolean) and T6 (the answer is a count), the conflicting *evidence* values (e.g. 90 vs 180 days; P1 vs P2) are not the *answer* values. "Both values" is undefined for derived answers. If a counterfact does not change the derived answer (e.g. retention 90 vs 120 when the other service has 30), the "conflict" does not affect the answer at all.

**Options:**

| Option | What it does | Sem | Ans | Gold | Cnt | Notes |
|---|---|---|---|---|---|---|
| **(i)** derived answers | `gold_values` = the answer computed under each side (two counts; two comparison outcomes); the counterfact value is chosen so that the two derived answers differ | consistent with "both values" read at answer level | unchanged | **defines** gold values | none | matches the §9.2 normalisers |
| **(ii)** evidence values | `gold_values` = the conflicting evidence values | changes what is scored | unchanged | **defines** gold values | none | does not fit the answer schema; the §9.2 normaliser cannot score it |
| **(iii)** value-type only | allow `genuine` only for value-type answers | — | — | — | **changes**: the T5 and T6 genuine cells become infeasible | Stage 1 change |

**Recommendation:** (i), as the reading most consistent with §6.1 and §9.2. It nevertheless defines gold labels the committed documents do not define.

**Approval needed:** yes, explicit.

#### OD-4 — does the clean corpus contain superseded values for a question's anchor facts? — **needs explicit confirmation** (moved out of class B on 2026-10-29)

**Committed rules involved:**

- **Stage 0 §8.3:** *Outdated* is defined as a defect: "A superseded version of an EU is present".
- **Spec §6.2 row 1:** clean answer = "no outdated or conflicting EU, or only ones the public policy resolves".
- **Spec §5.1:** `both_present` says "**Add** a rendered EU of the superseded value"; `outdated_only_signalled` says "keep/add"; `outdated_only_silent` says "keep".
- **Spec §2.2:** distractors may be "a superseded fact from a *different* chain", so superseded facts of *other* chains may exist in the corpus.

**Interpretations:**

| Option | What it means | Sem | Ans | Gold | Cnt |
|---|---|---|---|---|---|
| **(a)** no anchor history in clean | the clean corpus never states a superseded value of a question's own anchor chain; history appears only for non-anchor chains; "keep" in §5.1 resolves to "add" | matches Stage 0 §8.3 (presence of a superseded EU *is* the outdated defect) and §5.1 `both_present` "Add" | unchanged | unchanged | none |
| **(b)** anchor history allowed in clean | clean T4 instances may already contain resolvable outdated evidence | **changes** the clean condition: it would contain the outdated defect for some questions, which weakens the clean-vs-defect contrast | unchanged | unchanged (rule 1 resolves) | none |

**Recommendation:** default **(a)**, supported by Stage 0 §8.3, Spec §6.2 row 1 and Spec §5.1 "Add". The §5.1 words "keep" and "keep/add" stay satisfiable: there is nothing to keep, so the EU is added.

**Consequence to note:** clean T4 instances then have the same evidence structure as T1. T4 differs in phrasing ("current …") and in eligibility for the outdated modes.

**Approval needed:** explicit confirmation. Default (a) excludes past-value temporal questions such as Stage 0 §11.4's "What was the rate limit before the March change?", which narrows T4 to current-value questions. See [M1-OWNER-DECISION-EXAMPLES §4](M1-OWNER-DECISION-EXAMPLES.md).

### 3.3 Other open decisions

| ID | Class | Question | Default | Affects |
|---|---|---|---|---|
| **OD-5** | C | **Composite statements** (Spec §2.3 q031 A2) versus Spec §2.1 "one EU states one fact" → model shortcuts as `derived` facts; counterfact ID `<fact>x.s<seed>` (OD-5a) | as stated | K2 |
| **OD-6** | B | Confirm the **exclusivity strengthening** (DM-4); "keep their clean gold" = the fields `gold_response_type`, `gold_values`, `required_evidence`, `conflict_evidence`, `corpus_answerable` unchanged. It is stronger than Spec §5.3 disjointness and is required for X6 = 0. It constrains question sampling only. **Status (Register, checked 2026-11-04): partly resolved.** For whole-row operations it is resolved by Reg RR-1 (approved 2026-11-04): reservation stays fact-level and collateral facts are isolated by I-1 recomputation. The non-target invariance fields are those of Reg I-1 (approved via B2), which also include `count_spec` status, value and keys, so the five-field list above is incomplete. The exclusivity strengthening for text-fact operations is as in Def §2.2 and is not separately recorded as approved. S5 D3 stays open. | as stated | K7, K9 |
| **OD-7** | B | `api_behaviour` anchors are not genuine-eligible; rule 2 is read as "only the latest-version spec is authoritative" | as stated | K3, K7 |
| **OD-8** | C | Add `signal` to the EU role enum | add | K2 |
| **OD-9** | C | Name the authority class of incidents and deployments `record`. The name only; its precedence is OD-2. | `record` | K2, K3 |
| **OD-10** | B | F1's "conflict pair for planned conflicts" is checked at S8 via INV-D7, not at S4 | as stated | K7 |
| **OD-11** | D | Web-search the organisation name (Spec §1.1, before freezing) | owner runs it, or approves network access | K12 |
| **OD-12** | C | Team leads stored as rows of the `db` ownership table (rule 4) | as stated | K4, K5 |
| **OD-13** | C | This "M1" = Plan M1–M5 plus the split, leakage and inventory parts of M6; Plan numbering unchanged | as stated | — |
| **OD-14** | C | JSON instead of YAML for world and configs | JSON | K4, K5 |
| **OD-15** | C | Held-out sealing layout (`data/sealed/`, commitment hash; `data/hidden/{build,dev,heldout}/`) | as stated | K10 |
| **OD-16** | C | `fatal` removes a document when it has no `eu`/`signal` block left | as stated | K9 |
| **OD-17** | C | T-L5 (needs numpy) deferred to Plan M6, but mandatory before M10 | defer | K11 |

**Owner decisions required before the dependent tasks can be accepted:** OD-1, OD-2, OD-3 (class A) are now decided (§3.2), so only OD-11 (class D, for K12 only) remains from this list; the open items in the status update above still apply. OD-4 needs explicit confirmation of the T4 narrowing. The class B/C items proceed on their defaults unless the owner objects.

## 4. Requirements traceability

| # | Requirement | Source | Schema field / record | Generator function | Invariant | Test |
|---|---|---|---|---|---|---|
| R1 | 100 base questions in type counts 15/12/20/14/12/12/15 | Spec §4.1 | `BaseQuestion.qtype` | `questions.generate` | INV-Q1 | T-I4 |
| R2 | T1–T6 world-answerable (85); T7 not (15) | Spec §4.1–4.2 | `world_answerable`, `t7_missing_attribute` | `questions.generate` | INV-Q6 | T-U11, T-I4 |
| R3 | Service-spread cap (≤ 25%), all services and teams covered | Spec §4.3 | `services`, `teams` | sampler walk | INV-Q2 | T-I6 |
| R4 | Filters F1–F4 | Spec §4.3 | — | `questions.filters`, `bm25_min` | INV-Q4 | T-U14 |
| R5 | 60 dev / 40 held-out, stratified by type × mode; T7 9/6; R1 51/34 | Spec §8.1, §12.1 | `Split` | `split.split` | INV-I4 | T-U8, T-I7 |
| R6 | All instances of a base question in one split | Spec §8.1 | `Instance.split` | `inventory` | INV-I4 | T-I7 |
| R7 | Clean + 1 assigned defect mode per question; 3 instances | Spec §5.2, §5.4 | `Instance`, `Assignment` | `inventory` | INV-I1 | T-I8 |
| R8 | 4 defect types, 8 modes, Spec §5.2 counts | Spec §5.1–5.2 | `Assignment.mode` | `defects.assign` | INV-D13 | T-I4 |
| R9 | Two defect seeds 11 and 23 | Spec §8.4 | `DefectManifest.defect_seed` | S7 per seed | INV-D12 | T-I3, T-I18 |
| R10 | Assignment shared across seeds, governed by `assignment_seed` = 4001 | Spec §5.2, §8.4 | `assignment.json`; `assignment_sha256` in manifests | `defects.assign` (no defect seed input) | INV-D10 | T-I10 |
| R11 | Defect seed controls only the realisation | Spec §5.2, §8.4 | stream keys `defect/<mode>/<q>/*` | `defects.transforms` | INV-D10 | T-I3 |
| R12 | Target modified facts disjoint (covering both seeds) | Spec §5.3 | `candidate_fact_ids` | `cand()` from clean only | INV-D11 (a static necessary check), INV-Q5 (text-fact exclusivity); for whole-row operations, non-target isolation is I-1 recomputation (Reg RR-1) and sufficiency for Spec §5.3 waits on S5 D3 | T-I11 |
| R13 | Non-target gold unchanged; side effects = 0 | Spec §5.3, X6 | gold fields (OD-6) | `gold.compute` for all 100 per variant | Def §4 | T-I12 |
| R14 | Gold recomputed for all questions per variant | Spec §5.1, §5.3 | `gold_<snapshot>.jsonl` | S8 | — | T-I12, T-I13 |
| R15 | Gold behaviour table (answer / abstain / conflict / diagnostic) | Spec §6.2, D7 | `gold_response_type` | `gold.compute` | INV-D7 | T-U11, T-I16 |
| R16 | Two answerabilities (world vs corpus) | Spec §4.2 | `world_answerable`, `corpus_answerable` | `gold.compute` | — | T-U11 |
| R17 | 8 silent-staleness diagnostic instances, unscored | Spec §5.2, §5.4, D7 | `Instance.diagnostic`, gold `diagnostic` | `inventory` | INV-I2 | T-I9, T-I17 |
| R18 | 292 scored; E_s = 196 each; gold mix 129 / 54 / 13 per E_s | Spec §5.2, §5.4 | `EvaluationSet` | `inventory` | INV-I2, INV-I3 | T-I9 |
| R19 | 9 snapshots (clean + 4 × 2); 25 targets each | Spec §5.3 | `snapshot_id` | S7/S8 | INV-D13 | T-I5 |
| R20 | EU sidecar with spans, roles, provenance | Spec §2.1 | `EvidenceUnit` (+ `signal` role, OD-8) | `render.text` | INV-R1 | T-U13, T-I13 |
| R21 | Required evidence = alternatives of slots, including restatements | Spec §2.3 | `required_evidence` | `gold.compute` | INV-R5 | T-U11, T-I13 |
| R22 | Renderer contract (an EU in one block → one chunk) | Spec §2.1, §3.6 | `Block`, chunk map | `render.text`, `corpus.chunker` | INV-R1, INV-R2 | T-U12, T-U13 |
| R22a | Authoritative sources hold the current statement (precondition for policy-resolvable conflicts) | Spec §1.3 rules 2–4 | `Document.doc_class`, `is_latest_version` | `render.plan` | INV-R7 | T-I6 |
| R23 | Public precedence policy rules 1–5 | Spec §1.3 | statement fields on `Document`/`Block` | `world.precedence` | — | T-U9 |
| R24 | World facts with history chains, reference date 2026-09-30 | Spec §1.2 | `Fact.valid_from/valid_to/supersedes/chain_id` | `world.generate` | INV-W2 | T-U1, T-I6 |
| R25 | Entity counts and fictional names | Spec §1.1 | `Entity` | `world.generate` | INV-W1, INV-W6 | T-I4, T-I6 |
| R26 | Distractors are non-required, near-miss facts | Spec §2.2 | role `distractor` | `defects.transforms` (`near_miss`) | INV-D1 | T-U19 |
| R27 | Defect manifest lists every addition, removal, modification | Spec §5.1 | `DefectManifest` ops | `defects.manifest` | INV-D3–D5 | T-U21, T-I12 |
| R28 | Clean corpus never edited in place (purity) | Spec §5.1; Plan M5 test 4 | clean hashes | S7/S8 read-only | INV-D8 | T-I12 |
| R29 | Injected material indistinguishable | Spec §5.1, §8.3 L5 | `origin`, template catalogue | `defects.transforms` | INV-D2 | T-L5 (optional), Plan M8-A audit |
| R30 | Public/hidden separation; opaque IDs | Spec §8.2, D3 | public whitelist; salted IDs | `common.ids`, `corpus.snapshot` | INV-R6, INV-I6 | T-L1, T-L2, T-U22 |
| R31 | Held-out never leaks into dev | Spec §8.1, §8.3 L6 | sealed layout, separate gold directories | `inventory` sealing | — | T-L3, T-L4 (artifact level); tool level is downstream (Val P17) |
| R32 | Canaries in hidden files | Spec §8.3 L3 | `_canary` | S10 | — | T-L6 |
| R33 | Question text identical across a question's instances (R0 reuse) | Spec §12.1, §9.5 rule 1 | `text_sha256` | `questions.generate` | INV-Q3 | T-I15 |
| R34 | Only declared output reuse: `r0_question_text`, for config R0 only; clean shared by E_11/E_23 is membership, not reuse | Spec §9.5 rules 1–2, §13 | `ReuseDeclaration.applies_to_configs` | `inventory.assert_reuse_declared` | INV-I5 | T-U10, T-I15 |
| R35 | Expenditure vs per-instance inference cost not confusable | Spec §9.5 | **no cost fields in M1** | — | INV-I5 | T-I15 |
| R36 | No cross-instance caching or reuse beyond declared | Spec §9.5 rule 5 | reuse declarations | variants built from clean only | INV-D12 | T-I18, T-U10 |
| R37 | Byte-identical regeneration from seeds + config | Spec §14 | manifests, hashes | all stages | — | T-I1, T-I2 |
| R38 | All randomness from named seeds; no unseeded calls | Spec §14 | stream catalogue | `common.rng` | — | T-U6, T-U7 |
| R39 | Seeds world 1001, question 2001, assignment 4001, split 3001, defect 11/23 | Spec §8.4 | `seeds` in manifests | S0 config | — | T-I14 |
| R40 | Version-controlled world model; reproducible after generator changes | Spec §1.2, §14 | `schema_version`, `generator_version` | Gen §6 policy | — | T-I2, T-U2 |
| R41 | Typed answers enabling deterministic scoring | Spec §6.1, §9.2 | `answer_schema`, typed `value`, `aliases` | `gold.compute` | INV-W3 | T-U11 |
| R42 | `db` counts ≤ 5 over rows in 1–2 chunks | Spec §3 (structured data) | T6 templates | `questions.generate` | INV-Q4 extension | T-U14 |
| R43 | Audit inputs available for 300 instances (292 + 8) | Spec §7.2 | gold, manifests, render plans | S10 export | — | T-I13 |
| R44 | Organisation name collision check before freeze | Spec §1.1 | — | — (manual) | — | OD-11 |

**Stage 0 requirements** (STAGE0-FOUNDATION §8.1–8.3, §11.2–11.3) are carried through the Stage 1 Spec rows above: the world model as the single source of truth, planted evidence tags, deterministic seeded defect transforms over a frozen clean corpus, and paired clean/defect design. No Stage 0 requirement is implemented that the Stage 1 Spec superseded. In particular, Stage 0's "answer with staleness caveat" is dropped per D7.

## 5. Count and seed cross-check

The arithmetic was checked by hand against Spec §5.2 / §5.4.

- **Assignment column sums:** 15 + 10 + 12 + 9 + 4 + 25 + 12 + 13 = 100. **Row sums:** 15, 12, 20, 14, 12, 12, 15 = 100.
- **Instances:** 100 clean + 2 × 100 defect = 300. Diagnostic: 4 × 2 = 8. Scored: 300 − 8 = 292 = 100 + 192.
- **Per E_s:** 100 + (100 − 4) = 196.
  - answer = 85 + (10 + 12 + 10 + 12) = 129
  - abstain = 15 + (15 + 9 + 15) = 54
  - answer_with_conflict = 13
  - 129 + 54 + 13 = 196 ✓
- **Split:** 60 + 40 = 100; instances 180 + 120 = 300. T7: 0.6 × 15 = 9.
- **Snapshots:** 1 + 4 × 2 = 9. Targets per variant: 25. 4 × 25 × 2 = 200 defect instances ✓
- **Seeds:**
  - `assignment_seed` → S5 (and through stratification, S6).
  - `split_seed` → S6 only.
  - `defect_seed` → S7/S8 for its own variants only.
  - `world_seed` → S1–S3 and `id_salt`.
  - `question_seed` → S4.
  - No stage reads a seed it is not listed against (T-U6 key catalogue, T-I3).

## 6. Design-review log (revision 2, 2026-10-27)

This was a review of the five M1 documents against each other and against the committed Stage 0 and Stage 1 documents. No benchmark counts or semantics were changed. Stage 0 and Stage 1 are untouched.

| # | Finding | Kind | Fix |
|---|---|---|---|
| C1 | K3 was listed as blocked by OD-2/OD-9, while the parallelism note said K1–K5 were not blocked by OD-2 | internal contradiction (Tasks) | §2 now separates **can begin** from **acceptance requires**; K3 and K5 acceptance depend on OD-2; the parallelism text is corrected |
| C2 | Gen §2.2 put held-out gold under `data/hidden/heldout/`, but S8 wrote all-question gold per variant, so S8 output depended on the split, contradicting the Gen §2.1 dependency table (`split_seed` must not change S8) | cross-doc (Gen §2.1 vs §2.2, WM §3.8) | S4/S8 write split-independent gold to `data/hidden/build/`; S9 writes the per-split copies |
| C3 | Def §4 step 3 made `corpus_answerable` require a resolved value, so genuine conflicts would have been corpus-unanswerable; this contradicts Spec §4.2 and Def §4 step 4 | contradiction with committed rule | step 3 rewritten per Spec §4.2 |
| C4 | Def §3.6 appended the conflict slots to `required_evidence` in the gold record; Spec §6.1 keeps `conflict_evidence` separate, and Spec §9.1 appends at scoring time | contradiction with committed rule | gold keeps them separate; the append happens only in metrics |
| C5 | Def §3.5 placed `org` resolvable counterfacts in `docs`/`meetings` for **all** org facts; for `tier`, `region`, `oncall_rotation` and `role` (not in `db`; Spec §1.3 rule 4 covers only ownership and leads), resolve() would return `tie`, i.e. a mislabelled genuine conflict | latent gold mislabel | placement types P1/P2 defined; `org`-not-in-`db` uses P2 only; the genuine placement for those facts is added |
| C6 | No invariant guaranteed that authoritative sources hold the current statement, which P1 placements depend on | missing invariant | INV-R7 added; R22a traced; T-I6 covers it |
| C7 | The `r0_question_text` declaration did not restrict which configurations may use it; Spec §9.5 rule 1 is R0-specific | reuse boundary gap | `applies_to_configs = ["R0"]`; T-U10 case (e) |
| C8 | The manifest example used an existing document as host for a `genuine` policy conflict, which Def §3.6 realises via `add_document` | example inconsistency | example host changed to an injected document key |
| C9 | Gen §1, Gen §8 and parts of Def/WM/Tasks phrased design properties as guarantees ("guarantees", "by construction", "holds") | over-claim | relabelled as design requirements; property register Val §0.1 added; "verified: no" for all |
| C10 | OD-2 also affects K5 (`db` columns), not only K3 | dependency gap | K5 acceptance lists OD-2 |
| C11 | T5/T6 genuine quotas depend on OD-3 but did not reference it | dependency gap | Gen §3.5 rows updated |
| C12 | Held-out separation was described as enforceable without saying at which level | over-claim | artifact-level vs tool-level stated (Gen §2.2; Val P16/P17; DM-8) |
| C13 | **Committed-protocol tension, not fixable in M1:** the literal Spec §5.1 T6 `fatal` realisation yields a smaller visible count, which the Spec §7.2 A2 audit would not judge as `abstain` | Stage 1 internal tension | recorded under OD-1 (class A); no Stage 1 edit |
| C14 | **Committed-protocol gap:** Spec §5.2's note says T6 conflicts are row-level, but Spec §1.3 cannot rank two `db` rows (no statement dates), so T6 `resolvable` has no committed realisation | Stage 1 gap | recorded under OD-2 (class A); no Stage 1 edit |
| C15 | A possible tension between OD-1 option H (a "+1" non-row slot) and Spec §4.1 T6 "Hops 1" | interpretation risk | stated in OD-1 option H |

**Checked and found consistent:**

- **Seed ownership** (Gen §2.1 and §3.3; Tasks §5).
- **Counts:** 100 / 300 / 292 / 8 / 196 and the gold mix 129 / 54 / 13 (WM §1, Val T-I9, Tasks §5).
- **Defects:** four types, 8 modes, column sums 15/10/12/9/4/25/12/13, and 25 targets per variant (WM §1, Def INV-D13, Val T-I5).
- **Shared assignment** (Def INV-D10, Val T-I10).
- **Exclusivity and disjointness** (Def §2, WM INV-Q5, Val T-I11).
- **Non-target invariance fields** (Def §4, OD-6, Val T-I12).
- **Cost boundary:** no cost fields (WM §3.9, Val P15).
- **References:** every OD, INV and test ID referenced is defined.

**Readiness:**

- The package is **ready for owner review**.
- It is **not ready for full implementation acceptance** until the class-A decisions OD-1, OD-2 and OD-3 are made. *(Status 2026-11-04: OD-1, OD-2 and OD-3 are now decided; readiness still depends on the open items in the status update at the top.)*
- K1 can be accepted without decisions, and K2–K11 can begin on parametrised defaults.
