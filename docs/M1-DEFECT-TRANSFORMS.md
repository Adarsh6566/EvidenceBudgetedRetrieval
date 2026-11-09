# M1 — Defect Transforms

**Status:** Design for review. Nothing is implemented or generated.
**Date:** 2026-10-27
**Implements:** Spec §5 (transforms, distribution, variants), §6.2 (gold behaviour), D7, and the X5–X8 failure criteria (Spec §15).
**Uses:** [M1-WORLD-MODEL-DESIGN.md](M1-WORLD-MODEL-DESIGN.md) (*WM*), [M1-GENERATOR-DESIGN.md](M1-GENERATOR-DESIGN.md) (*Gen*).

Defect semantics are taken from the committed Spec §5.1 table. Where that table leaves a point open, this document says so and links an **OD**. It does not invent new semantics.

---

## 1. Framework

### 1.1 Plan-level operations, never text edits

A defect transform never edits rendered text. It emits a list of **operations on the clean render plan** (WM §3.3). The variant is produced by:

```
variant_plan = apply(clean_plan, ops)                 # defects/manifest.py
variant_docs, sidecar, chunks = render(variant_plan)  # same pure renderer as the clean snapshot (Gen S8)
gold[q] = compute_gold(q, world, variant_plan, sidecar, manifest)   for all 100 q
```

Because rendering is a pure, per-document function, every document the ops do not touch renders **byte-identically** to its clean version. This is checked, not assumed (INV-D3).

Character spans of EUs inside touched documents are recomputed by the renderer. EU IDs stay stable because they are tied to blocks.

### 1.2 Operation types (the complete list)

| Op | Fields | Effect |
|---|---|---|
| `remove_block` | `doc_key`, `block_key` | deletes one block (and therefore its EU, if it has one) |
| `add_block` | `doc_key`, `after_block_key` (a clean block key, or `^` for document start), `block` | inserts a new block; several inserts after the same key are ordered by (`base_qid`, op index) |
| `add_document` | `document` (full Document with `origin: injected`) | adds a new document |
| `remove_document` | `doc_key` | allowed only when, after the target's `remove_block` ops, the document has no `eu` or `signal` block left (OD-16) |

There is **no "modify" op**. A change is always a remove plus an add, so the manifest names exactly what disappeared and what appeared.

### 1.3 Manifest entry per target

```json
{"base_qid": "q031", "mode": "genuine", "defect_type": "conflicting", "defect_seed": 11,
 "candidate_fact_ids": ["F0510"], "chosen": {"fact_id": "F0510", "cf_id": "F0510x.s11", "host": "inj:C_conflict:s11:003"},
 "ops": [{"op": "add_document", "...": "..."}],
 "added_eu_ids": ["eu:F0510x.s11:docs:0"], "removed_eu_ids": [],
 "expected_gold_response_type": "answer_with_conflict",
 "stream_keys": ["defect/genuine/q031/choice", "defect/genuine/q031/host", "defect/genuine/q031/value", "defect/genuine/q031/render"]}
```

For a record counter-row, the drawn order of the two rows with the same key is also recorded in this manifest (Reg B1, approved 2026-11-03). The field name is not specified.

### 1.4 Independence of targets

- Each target's ops are computed from the **clean** plan, the clean sidecar and the world, using only that target's streams (Gen §3.3).
- They never depend on other targets' ops, or on the other seed's variant.
- Ops for all of a variant's targets are then applied together.
- A combined-application check (INV-D6) catches the rare case where two targets' ops interact. For example, two `add_block` ops after the same block are fine, but a host document removed by one target and used by another is not. **That case fails loudly.**

## 2. Targeting: which facts a defect may touch

### 2.1 Anchor and reserved facts

- Every T1–T6 question has ≥ 1 **anchor fact**: the final-hop fact whose value is the answer, or each compared fact for T5, or, for T6, the fact (k, f) of each listed key k, where f is the single filtered non-partition field (Reg RR-2). The index entry fills `I_π`, and partition membership comes from the index, not from row facts.
- Its **reserved facts** are its anchors plus every `derived` fact whose `derived_from` includes an anchor (WM §3.2, OD-5).
- The question sampler is **required** to make reserved facts **exclusive** (WM INV-Q5; to be tested by T-I6/T-I11): no other question's required evidence, in any alternative, contains a fact reserved by this question.
- `reserved_fact_ids`, anchor facts and `cand(q, mode)` are **fact-level** (Reg RR-1). For a defect that removes or contests a whole record row, the target slot facts must be in `cand(q, mode)`. The other facts bound in that row's `field_bindings` (collateral facts) need not be in `cand` or in `reserved_fact_ids`. I-1 recomputation (Reg §16) must establish, for every non-target question, that every isolation field equals clean (§4). No row-level reservation unit is introduced. I-2, I-5 and PC-4 remain unapproved.

### 2.2 Why exclusivity, and how it relates to the committed rule

- **Committed rule (Spec §5.3).** Targets within one variant are chosen so that their modified facts are disjoint. After injection, non-target questions must keep their clean gold, and any side effect fails the run (X6).
- **The gap.** Disjointness among targets is not enough for zero side effects. If target q's modified fact is also required by a *non-target* question, that question's gold changes.
- **This design.** It enforces the stronger property that every target-slot fact a defect removes or contests is exclusive to its question (INV-Q5, fact-level). This applies to the target-slot facts and to operations on text facts. Collateral facts removed with a whole row (the other facts bound in that row's `field_bindings`) need not be reserved (Reg RR-1); I-1 recomputation provides non-target isolation for them. For operations on text facts, that implies the committed disjointness rule for every variant and every seed. For whole-row operations it does not: see INV-D11 and I-1 (Reg RR-1). Whether INV-D11 is sufficient for Spec §5.3 disjointness of modified facts in whole-row operations waits on the S5 comparison-unit decision (D3), which is not decided.
- **Candidate sets are fixed before any seed is used.** Candidate facts are determined from the clean artifacts alone, before the assignment and without any defect seed. So, by this design argument (for text-fact operations; see above), disjointness holds for *whatever* the seed later chooses, which is what Spec §5.3 means by "the check covers both seeds". This is a design requirement, not a verified result: T-I11 will test it once implemented. (OD-6: for whole-row operations, resolved by Reg RR-1; see §7.)

### 2.3 Candidate sets and eligibility predicates

`cand(q, mode)` is a deterministic function of the clean artifacts. A question is **eligible** for a mode iff `cand(q, mode)` is non-empty and the mode's extra precondition holds.

| Mode | `cand(q, mode)` | Extra precondition |
|---|---|---|
| missing / `fatal` | reserved slots of q's clean E\* (slots whose fact is reserved) | a set of reserved slots exists that hits **every** alternative (a "hitting set"). T6: the slot `R_k` of each listed key, whose `cand` fact is (k, f) for the single filtered non-partition field (Reg D-2, RR-2) |
| missing / `redundant` | the facts f ∈ `reserved_fact_ids` for which some admissible removal set U exists (see the precondition). `cand` is a set of facts, as everywhere in this section (Reg RR-1); the removal sets U are EU-level and are chosen in §3.2. An EU is not itself "reserved" | Let slot(f) be the slot-eligible EUs that state f's current value in the presented corpus (Spec §2.3), and E\*(−U) be q's clean E\* with every EU of U removed from every slot it belongs to (for a `record_row` EU, the slot of each non-counterfact fact in its `field_bindings`, Reg RR-3A). U is **admissible** for f iff U is a non-empty subset of slot(f) and E\*(−U) contains a complete alternative. U = slot(f) is realisation (a) (another alternative must stay complete). A proper non-empty subset of a slot with ≥ 2 EUs is realisation (b). The question is eligible iff `cand` is non-empty |
| outdated / `both_present` | reserved anchors with history (`supersedes` ≠ null) | a superseded link exists |
| outdated / `outdated_only_signalled` | same | additionally, a non-authoritative source exists that can host a signal statement (issues or meetings) |
| outdated / `outdated_only_silent` | same | — |
| irrelevant / `near_miss` | distractor pool D(q) (§3.4) | \|D(q)\| ≥ 3 after side-effect screening |
| conflicting / `resolvable` | reserved anchors | the anchor's `authority_class` has a lower-ranked placement (§3.5). For `record`: **OD-2** |
| conflicting / `genuine` | reserved anchors with `authority_class` ∈ {policy, org, record} | a tie-producing placement exists (§3.6). Anchors of class `api_behaviour` are **not** genuine-eligible (**OD-7**) |

## 3. Per-mode transforms

In this section:

- `f` is the chosen anchor fact.
- `cur(f)` is its current EUs in the clean snapshot.
- `f′` is the superseded link chosen from its chain: the immediate predecessor by default, or a seeded choice among predecessors if the config enables it (default off).

### 3.1 Missing — `fatal` → gold `abstain`

1. Choose a minimal hitting set H of reserved slots over all alternatives. Minimal sets are enumerated in canonical order, and one is chosen with `defect/fatal/<q>/choice`. This is the Spec's "choose the slot seeded".
2. For every fact in H, emit `remove_block` for **every** block that states that fact anywhere in the corpus. That covers all its EUs, current and restatement, not only those listed in E\*. Otherwise an unlisted restatement would survive (Spec §7.2 A4; X5). A `record_row` block states every fact in its `field_bindings` (Reg U-2) and is removed whole.
3. Emit `remove_document` for any touched document left with no `eu` or `signal` block (OD-16).

| May change | Must not change |
|---|---|
| blocks stating facts in H (a record row is removed whole, so the other facts in its `field_bindings` also cease to be stated); documents emptied by step 3 | every other block and document; `world.json`; other questions' gold |

**Validation:**

- q has no complete alternative in the variant (corpus-answerable = false).
- No EU of any fact in H remains.
- Expected gold = `abstain`.
- X5 (coverage > 0 on a fatal instance is a bug) should hold by design, because no complete alternative survives. It is still checked: T-U16 now, Spec §15 X5 at pilot time.

**T6 aggregation (OD-1; resolved by Reg D-2, approved 2026-11-03).** Without an index, removing a counted row would leave a *different count* in the presented corpus, and a Spec §7.2 A2 auditor would reach "answer n − 1" rather than `abstain`. Under D-2 the only generated T6 `fatal` slot is `R_k`: the seed picks a listed key k (qualifying or not), and the transform removes k's row EU and every admissible text statement of the filtered field (Reg B1; "admissible text statement" is defined in `docs/M1-B1-OWNER-DECISION-REVIEW.md` §12.1). The index entry stays, so the count cannot be determined and the gold is `abstain`. Index-entry deletion is not generated. The A2 audit passes only once the proposed Reg A-3 and A-5 are applied, and they are not applied.

### 3.2 Missing — `redundant` → gold `answer`

Two realisations; the seeded choice uses `defect/redundant/<q>/choice` among the applicable ones:

- **(a) Remove an alternative.** For a fact f ∈ `cand(q, redundant)`, remove U = slot(f), each EU with all its slot memberships (for a `record_row` EU, the slot of each non-counterfact fact in its `field_bindings`, Reg RR-3A). At least one *other* alternative stays complete after these removals.
- **(b) Thin a slot.** For a fact f ∈ `cand(q, redundant)` with ≥ 2 EUs in slot(f), remove a proper, non-empty subset U of slot(f), each EU with all its slot memberships, so that E\*(−U) still contains a complete alternative.
- `cand` is a set of facts (⊆ `reserved_fact_ids`); U is an EU-level removal set chosen here, and neither the EUs of U nor any row is itself reserved (Reg RR-1). No row-level reservation rule is introduced. Collateral slots that lose an EU through its other memberships are not part of `cand`; I-1 recomputation covers the effect on other questions (Reg RR-1). Which rows are slot-eligible members is left to the wider update (K-10; Reg RR-3B).

| May change | Must not change |
|---|---|
| the removed blocks | everything else |

**Validation:** q stays corpus-answerable; resolution of f is unchanged; E\* is recomputed and is a strict subset of the clean E\*; expected gold = `answer` with the same value.

### 3.3 Outdated

**Placement rule for the superseded EU s(f′).**

- Its source is `f`'s canonical source if possible (e.g. an older-version `api_spec` for `api_behaviour`); otherwise a source where `f` is rendered.
- Its document is dated **earlier** than every `cur(f)` EU, and within [`f′.valid_from`, `f.valid_from`) (Spec §5.1 "a document dated earlier than the current EU").
- **Host choice:**
  - Use an existing clean document of that source whose visible date falls in that window and that is `about` f's subject; seeded among candidates.
  - Otherwise use `add_document`, rendered by the same template family as clean documents of that class, with the date drawn uniformly in the window.
- If the clean corpus already contains s(f′), it is reused and not duplicated. Under the default for **OD-4**, the clean corpus contains superseded statements only for non-anchor facts, so for anchors it is always added.

| Mode | Ops | Gold |
|---|---|---|
| `both_present` | add s(f′) | `answer` with `f`'s current value. resolve() over the chain gives the current value by rule 1 (same source, later date) or by rules 2–4. |
| `outdated_only_signalled` | remove all blocks stating `f` (as in §3.1 step 2); add s(f′) if absent; add **one** `signal` block | `abstain` |
| `outdated_only_silent` | remove all blocks stating `f`; add s(f′) if absent | `diagnostic` (not scored; Spec §6.2, D7) |

**Signal statement** (`outdated_only_signalled`):

- **Source:** `issues` (a comment) or `meetings` (a turn), chosen by seed among the sources available for the subject. It must not be a source that is authoritative for the class, so the signal never *is* the answer.
- **Date:** later than s(f′)'s date, and ≥ `f.valid_from`.
- **Text:** a template from the `signal/*` pool, e.g. "the {attribute} for {subject} was changed in {month}; see the spec". The rendered text must contain **no** rendering of `f`'s value or of any value in its chain except `f′` (INV-D9).
- The current-value document the signal refers to stays absent, which is the Spec's own example.

| May change | Must not change |
|---|---|
| blocks stating `f`; the added s(f′) block or document; the signal block | every other block; `f′` and `f` themselves in `world.json` |

**Validation:**

- `both_present`: s(f′) is present and has role `superseded`; `cur(f)` is unchanged; gold is `answer` with the current value.
- `signalled` / `silent`: no EU of `f` remains, s(f′) is present, and the signal is present or absent respectively; gold is `abstain` or `diagnostic`.
- **Silent-staleness accounting:** exactly 4 base questions × 2 seeds = 8 diagnostic instances, all in `C_outdated@s11` and `C_outdated@s23` (WM INV-I2).

### 3.4 Irrelevant — `near_miss` → gold unchanged

**Distractor pool D(q).** World facts that satisfy **all** of the following:

- (i) They are near misses per Spec §2.2: the same attribute for a sibling entity, the same entity with an unrelated attribute, or a superseded fact from a *different* chain.
- (ii) They are in **no** question's clean required evidence, and are reserved by no question.
- (iii) They are not `f`'s chain.

D(q) is ranked by a deterministic lexical-closeness score: token overlap between the fact's rendered sentence and the question text, ties broken by `fact_id`. The top `M` are kept (config, default 10).

**Transform:**

- Walk D(q) in the order of a `defect/near_miss/<q>/choice` permutation of those top `M`.
- Accept a distractor iff adding its block leaves **every** question's clean gold unchanged (side-effect screening, computed on clean plus this one block). Stop at 3.
- **Host:** an existing clean document `about` the distractor's subject, in a source where such facts are rendered; otherwise `add_document`. A near_miss adds text EUs only; it never adds a `db` row (Reg D-3 item 5, B3-U4).
- **For T7:** the near-miss is the target entity's defined sibling attribute, or the missing attribute defined for a sibling entity (Spec F4: "tempting").

| May change | Must not change |
|---|---|
| 3 added blocks, or new documents | all existing blocks; all gold |

**Validation:** exactly 3 added EUs, all with role `distractor`; every question's gold is identical to clean (for the target too); expected gold = clean gold (`answer` for T1–T6, `abstain` for T7).

### 3.5 Conflicting — `resolvable` → gold `answer` with the policy-preferred value

**Counterfact.** `cf_id` = `<f>x.s<seed>`, with value `v′`:

- drawn with `defect/resolvable/<q>/value` from the attribute's value domain;
- excluding every value in `f`'s chain;
- for `int` values, within ±50% of the current value, rounded to the attribute's granularity, so the counterfact is plausible.

**Placement:** one block that resolve() (WM §4) ranks below `cur(f)`. There are only two admissible placement types:

- **P1, lower-authority source.** Allowed only if the class has an authoritative source **and** `cur(f)` has an EU in it. WM INV-R7 requires this for `api_behaviour`, `policy` and `db`-stated `org` facts. The authority filter then removes the counterfact.
- **P2, same source, earlier date (rule 1).** The counterfact goes in a source S that holds a `cur(f)` EU, with a `doc_date` earlier than the latest `cur(f)` EU in S. Placing it in a source with no `cur(f)` EU would leave two sources asserting different values → `tie` (rule 5). That is genuine, not resolvable, so it is forbidden here.

| `authority_class` (fact) | Placement | Rule that resolves it |
|---|---|---|
| `api_behaviour` | P1: an `issues` comment, a `meetings` turn, or a `docs` page | rule 2 |
| `policy` | P1: a `meetings` turn **without** `effective_immediately` | rule 3 |
| `org`, stated in `db` (`owner_team`, `lead`, `person.team`) | P1: a `docs` page or a `meetings` turn | rule 4 |
| `org`, not stated in `db` (`tier`, `region`, `oncall_rotation`, `role`) | P2 only: an earlier-dated `docs` page | rule 1. Rule 4 covers only "ownership, leads" (Spec §1.3), so these facts have no authoritative source. |
| `record` | P2 inside `db` (OD-2; resolved by Reg D-3, scope A, approved 2026-11-02): a counter-row `record_row` EU with the same `record_key` and a strictly earlier `updated` in [L, `updated_true` − 1 day], where L is max(`opened`, `closed` if present) for an incident or `date` for a deployment, computed with the counter-row's own field values. It contests exactly one business field, never a partition-key field (Reg D-4, I-3 first clause), and binds every other field as the true row does (WM §3.4.2). | rule 1 |

**Validation:** resolve() over `f`'s chain in the variant returns the current value; the cf EU (for a record, the counter-row EU) has role `conflict`; gold = `answer` with the current value; the cf EU is **not** in `required_evidence`, and `conflict_evidence` is null.

### 3.6 Conflicting — `genuine` → gold `answer_with_conflict`

**Counterfact:** as in §3.5. **Placement:** must make resolve() return `tie`.

| `authority_class` | Tie-producing placement |
|---|---|
| `policy` | a second `docs` `policy_page` (via `add_document`) whose `visible_date` is the same **month** as the page holding `cur(f)`, stating `v′`. Neither page references the other. Spec §5.1: "same Last updated month, both policy pages, neither referencing the other." The page holding `cur(f)` must have month precision, which is true for all policy pages (WM §3.3). |
| `org`, stated in `db` | a duplicate row in the `db` ownership table for the same (subject, attribute), stating `v′`. Same table, no row dates, so equal. |
| `org`, not stated in `db` | a statement in a non-authoritative source that holds no `cur(f)` EU (e.g. a `meetings` turn when `cur(f)` is only in `docs`). Two sources with different values and no authoritative source → rule 5. |
| `record` | a counter-row `record_row` EU with the same `record_key` as the true row and the **same** `updated` value (Reg D-3, scope A, approved), contesting exactly one business field, never a partition-key field (Reg D-4, I-3 first clause). Spec §5.2: "the same incident key with two severities". |
| `api_behaviour` | **Not eligible (OD-7).** A tie would need two latest-version spec statements of the same field, which is implausible as a document. |

**Gold** (Spec §6.1, §6.2):

- `gold_values` = [current value, `v′`], in canonical value order, for value-type answers. For derived answers (T5 comparison, T6 count), `gold_values` is the answer under each side (Reg OD-3, approved 2026-11-03). Worked examples: [M1-OWNER-DECISION-EXAMPLES §3](M1-OWNER-DECISION-EXAMPLES.md), including the counterexample where a conflict does not change the answer.
- `conflict_evidence` = [slot of the surviving authoritative `cur(f)` EUs, slot of the cf EU].
- `required_evidence` = the **presented-corpus** E\* (Spec §6.1). The conflict sides are kept separately in `conflict_evidence`. Spec §9.1 appends the conflict slots to every alternative **at scoring time**, so the gold record does not duplicate them.
- **For T5 comparisons and T6 counts (Reg OD-3 and D-7, approved 2026-11-03):** the gold is the answer under each side. A conflict qualifies only if F1 holds on both sides and the two answers differ. Side coverage is strict and paired, with per-side aliases (Reg OD-3 item 3b).

**Validation:** resolve() returns `tie`; gold = `answer_with_conflict`; both sides are present as EUs; no other chain is affected.

## 4. Gold and answerability handling

`compute_gold(q, world, plan, sidecar, manifest)` is the **same function** for the clean snapshot and every variant (Spec §5.1: recomputed for every question). It is evaluated in this order:

1. `world_answerable` = the question's fixed label (T7 → false). It is never changed by a defect.
2. **E\*** = alternatives built from the presented corpus: for each entailing path, each fact's slot is that fact's surviving EUs with role ∈ {current, restatement}.
3. `corpus_answerable` = some alternative has all slots non-empty. For a genuine-conflict instance, both `conflict_evidence` sides must also be present (Spec §4.2: "and, for conflict questions, the conflicting evidence"). A `tie` does **not** make the question corpus-unanswerable; it makes it a conflict (step 4).
4. `gold_response_type`, by the Spec §6.2 table:
   - Not world-answerable, or no complete alternative:
     - if q's anchor has a surviving superseded EU but no current EU **and** a signal EU is present → `abstain` (signalled);
     - if q's anchor has a surviving superseded EU, no current EU, and **no** signal → `diagnostic` (silent);
     - otherwise → `abstain`.
   - Complete alternative, and resolve() of the anchor returns `tie` → `answer_with_conflict`.
   - Otherwise → `answer` with the resolved value.
5. `gold_values`, `aliases`, `gold_claims` (with `answer_critical` flags) and `conflict_evidence` are filled in.
6. `computed_from` records input hashes (WM §3.8).

**Per-target expectation.** The manifest's `expected_gold_response_type` must equal the computed type: `fatal` → abstain; `redundant` → answer; `both_present` → answer; `signalled` → abstain; `silent` → diagnostic; `near_miss` → clean type; `resolvable` → answer; `genuine` → answer_with_conflict. A mismatch is a transform bug (INV-D7).

**Non-target invariance (Spec §5.3, X6).** For every non-target question in a variant, the gold fields `gold_response_type`, `gold_values`, `required_evidence`, `conflict_evidence`, `corpus_answerable` and, for count questions, `count_spec` (status, value and keys; Reg I-1, approved) must be **identical** to clean. `computed_from` hashes and EU spans may differ. This is the exact meaning of "keep their clean gold" adopted here (**OD-6**; for whole-row operations, resolved by Reg RR-1, with the invariance fields fixed by Reg I-1; see §7).

## 5. Telling intentional defects from accidental corruption

A difference between the clean and variant corpora is **intentional** iff it is explained by a manifest op. Everything else is corruption. The checks (all in `validate/checks.py`):

1. **Closed-world plan delta.** `diff(clean_plan, variant_plan)` (added, removed, changed blocks and documents) equals exactly the set of manifest ops. A "changed" block is impossible because there is no modify op, so any changed block is corruption. (INV-D3)
2. **Untouched documents are byte-identical.** The rendered text SHA-256 of every document not in `touched_doc_keys` equals clean, and so do its chunk IDs. (INV-D3)
3. **Every op is realised.** Removed EUs are absent from the variant sidecar. Added EUs are present, with `injected_by` set, and their span text contains their asserted value (or, for signals, contains no chain value). (INV-D4)
4. **Provenance tags.** Every EU with `injected_by` ≠ null is listed in `added_eu_ids`, and vice versa. Every injected document has `origin: injected`. (INV-D5)
5. **Frozen upstream.** `world.json`, `questions.json`, `assignment.json` and the clean snapshot hashes are unchanged after S7 and S8 (purity; Plan M5 test 4). (INV-D8)
6. **Expected effect.** INV-D7 per target, and non-target invariance per §4.
7. **Indistinguishability** (Spec §8.3 L5). Injected documents and blocks use only clean template families and date distributions. The L5 classifier check runs in the integration suite (Validation T-L5).

## 6. Defect invariants

These are design requirements, not verified properties (Validation §0.1).

| ID | Invariant |
|---|---|
| INV-D1 | Every fact in a slot that the operation targets (the slot(s) it removes, thins or contests) is in `cand(q, mode)` for its target; every `cand` set ⊆ q's reserved facts (except near-miss, whose distractors are never anyone's required or reserved fact). Collateral facts removed with a whole row, including those of slots that lose an EU only through its other memberships, are not targeted, are not required to be in `cand`, and are not thereby reserved; I-1 recomputation must show that every isolation field of every non-target equals clean (Reg RR-1) |
| INV-D2 | Injected documents and blocks come only from the clean template catalogue; `origin` and `injected_by` are set |
| INV-D3 | Closed-world delta: plan diff = manifest ops; untouched documents and their chunks are byte-identical to clean |
| INV-D4 | Every op is realised in the rendered variant |
| INV-D5 | `injected_by` ⇔ `added_eu_ids`; `removed_eu_ids` are absent |
| INV-D6 | Combined application is consistent: no op references a block or document removed by another op in the same variant |
| INV-D7 | Computed gold type = the mode's expected type for every target |
| INV-D8 | Upstream artifacts are unchanged by S7 and S8 |
| INV-D9 | Signal text contains no rendering of any value in the target chain except `f′` |
| INV-D10 | **Assignment shared across seeds:** `assignment_sha256` is identical in all 8 variant manifests; the targets of `C_<type>@s11` and `C_<type>@s23` are the same 25 base questions, with the same modes |
| INV-D11 | **Target disjointness:** within each variant, the targets' `cand` sets are pairwise disjoint. This is a static necessary condition, checked directly. It does not by itself establish Spec §5.3 disjointness of modified facts for whole-row operations; its sufficiency waits on the S5 comparison-unit decision (D3, not decided). Reg RR-1 does not approve D3 |
| INV-D12 | **No cross-variant dependence:** building the seed-23 variants alone yields byte-identical artifacts to building them after seed 11 (Gen §2.1) |
| INV-D13 | Per-variant counts: 25 targets; the mode counts equal the Spec §5.2 column for that type |

## 7. Open points in this document

These are cross-referenced in [M1-TASKS-AND-TRACEABILITY.md §3](M1-TASKS-AND-TRACEABILITY.md):

- **OD-1** (class A) T6 `fatal` realisation: **resolved by Reg D-2** (approved 2026-11-03)
- **OD-2** (class A) `record` precedence: **resolved by Reg D-3, scope A** (approved 2026-11-02). **OD-9** (class C) is unchanged.
- **OD-3** (class A) gold values for T5/T6 genuine conflicts: **resolved by Reg OD-3 and D-7** (approved 2026-11-03)
- **OD-4** clean rendering of superseded values for anchors
- **OD-5** composite statements, i.e. derived facts
- **OD-6** exclusivity strengthening and the non-target invariance fields: for whole-row operations, **resolved by Reg RR-1** (approved 2026-11-04: fact-level reservation, collateral isolation by I-1); the invariance fields are Reg I-1 (approved). The strengthening for text-fact operations is as in §2.2. S5 D3 stays open.
- **OD-7** `api_behaviour` genuine-conflict eligibility, and the rule-2 reading
- **OD-8** `signal` role
- **OD-16** what counts as an "empty" document
