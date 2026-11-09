# M1 — Validation Plan

**Status:** Test design for review. No tests exist yet, and none have been run.
**Date:** 2026-10-27
**Covers:** [M1-WORLD-MODEL-DESIGN.md](M1-WORLD-MODEL-DESIGN.md) (WM), [M1-GENERATOR-DESIGN.md](M1-GENERATOR-DESIGN.md) (Gen), [M1-DEFECT-TRANSFORMS.md](M1-DEFECT-TRANSFORMS.md) (Def).

## 0. Ground rules

- **Every test in this plan runs offline.** No model APIs, no network, no paid services, and no retrieval system: the M9 stack does not exist yet. The only test dependency is `pytest`, plus `hypothesis` optionally. The L5 indistinguishability check (T-L5) is the one exception, because it needs `numpy`; it is marked as optional for M1 (OD-17).
- **Three suites:**
  - **Unit (`tests/unit/`):** pure functions on hand-made fixtures, under 1 s each.
  - **Integration (`tests/integration/`):** run the generator end to end on the toy config and on the pilot config, then check artifacts. They are offline; a full pilot build is expected to take seconds to minutes on a laptop, which is an estimate, not a measurement.
  - **Leakage (`tests/leakage/`):** run on generated artifacts.
- **Fixtures:**
  - `tests/fixtures/toy_config.json`: a tiny world, e.g. 2 teams, 3 services, 2 endpoints, 2 policies, 6 incidents; 14 questions, 2 per type; a scaled assignment table with one target per mode.
  - `tests/fixtures/handmade/`: hand-written world, plan and sidecar snippets for the transform and gold tests. Each has expected outputs written by hand.
- **Expected results** are stated per test. "Pass" means exactly the stated outcome. Tests that check rejection must assert the specific error type and field.
- `ebr-validate` runs every invariant check against a build and writes `validation_report.json`. The integration tests call the same functions, so the CLI and the tests cannot drift apart.

## 0.1 Property status register

Every property the M1 package relies on has exactly one status:

- **Design requirement:** stated in the design; not yet implemented.
- **Planned test:** a test is specified that will check it, but it has not been written or run.
- **Experimentally verified:** the test has run and passed on a real build.

**At this stage no property is experimentally verified.** No code, test or build exists. A planned test is not a guarantee: it becomes evidence only when it has run and passed, and the result is recorded with the build hash.

| # | Property | Status now | Planned check | Verified? |
|---|---|---|---|---|
| P1 | Byte-identical regeneration from the same config, seeds and versions | design requirement + planned test | T-I1, T-I2 | no |
| P2 | Byte identity across Python versions and platforms | design requirement + planned test (only if CI with ≥ 2 Python versions exists) | T-I2 on two interpreters | no |
| P3 | Stream separation (changing one stage or seed leaves the declared others identical) | design requirement + planned test | T-U6, T-I3 | no |
| P4 | No unseeded or forbidden non-determinism in code | design requirement + planned test | T-U7 | no |
| P5 | Schema rejects invalid records | design requirement + planned test | T-U1, T-U2 | no |
| P6 | Counts: 100 questions; 300 / 292 / 8; E_s = 196; gold mix 129 / 54 / 13; 9 snapshots × 25 targets | design requirement + planned test | T-I4, T-I5, T-I9 | no; the arithmetic is hand-checked only (Tasks §5) |
| P7 | 60/40 split, all instances of a question in one split, T7 9/6, R1 51/34 | design requirement + planned test | T-U8, T-I7 | no |
| P8 | Assignment shared across seeds | design requirement + planned test | T-I10 | no |
| P9 | Target disjointness (both seeds) | design requirement; for text-fact operations, argued from fact-level exclusivity (Def §2.2) + planned test. For whole-row operations exclusivity is not the basis: INV-D11 is a static necessary check, its sufficiency for modified-fact disjointness waits on S5 D3, and non-target isolation is established by I-1 recomputation (Reg RR-1; T-I12) | T-I11, T-I12 | no; the argument is a design argument, not a proof checked on data |
| P10 | Defect isolation and non-target gold invariance (X6 = 0) | design requirement + planned test | T-I12, T-U21 | no |
| P11 | Per-target expected gold effect | design requirement + planned test | T-I16, T-U16–T-U20, T-U17b–T-U17d, T-U23–T-U25 | no |
| P12 | Evidence provenance and gold traceability | design requirement + planned test | T-I13 | no |
| P13 | Manifest completeness and integrity | design requirement + planned test | T-I14 | no |
| P14 | Only declared output reuse (R0 triples, R0 only) | design requirement + planned test | T-U10, T-I15 | no |
| P15 | No cost fields in M1 artifacts | design requirement + planned test | T-I15 | no |
| P16 | Held-out separation **at the artifact level** (sealed files, commitment, dev artifacts free of held-out content) | design requirement + planned test | T-L3, T-L4 | no |
| P17 | Held-out separation **at tool level** (dev-time tools cannot open held-out or build files) | design requirement on **downstream** code (Plan M6/M9); **no M1 test** | — | no |
| P18 | Public files are whitelisted and opaque | design requirement + planned test | T-L1, T-L2, T-U22 | no |
| P19 | Canaries in hidden files, absent from public files | design requirement + planned test | T-L6 | no |
| P20 | Injected material indistinguishable (L5 AUC ≤ 0.65) | design requirement + planned test (optional in M1, OD-17) | T-L5 | no |
| P21 | Every scored instance auditable per Spec §7.2 A1–A6 | design requirement; **manual** (Plan M8-A); T6 `fatal` is predicted to fail A2 under the literal reading (OD-1); Reg D-2 (approved 2026-11-03) replaces it with an index-based `fatal`, and the A2 audit passes only after the proposed A-3 and A-5 are applied (not applied) | manual audit | no |
| P22 | Rendered text realism | not testable automatically; manual (Spec §7.2 A5) | manual audit | no |

## 1. Unit tests

| ID | Target | Test | Expected result |
|---|---|---|---|
| T-U1 | Schema validation | For each record type (WM §3), build a valid record, then mutate one field at a time: wrong type, out-of-range, bad ID pattern, dangling reference, `valid_to ≤ valid_from`, float value, unknown enum | the valid record constructs; every mutation raises `SchemaError(record_type, field)` |
| T-U2 | Schema versioning | Load an artifact with a different major `schema_version`, a missing version, or an extra unknown field | rejected; the same major with a newer minor plus an optional field is accepted |
| T-U3 | Canonical JSON | Dump equal objects built in different insertion orders; dump objects containing a float, NaN, or a set | identical bytes; float, NaN and set raise |
| T-U4 | Text normalisation | Inputs with CRLF, trailing spaces, NFD characters, tabs, a missing final newline | normalised output equals the expected bytes; code-point offsets are preserved through normalisation |
| T-U5 | Hash helpers | Hash a known byte string and a known small JSONL | equals hard-coded SHA-256 vectors |
| T-U6 | RNG | (a) Known-answer vectors: `stream(1001, "world/value/svc:a/rate_limit_rps")` gives 5 hard-coded `u64` values. (b) `randbelow` is unbiased on small n, checked by exhaustive enumeration with a mocked word source. (c) `shuffle` and `sample` are deterministic. (d) **Key catalogue:** every key used by the code (collected by instrumentation) matches a pattern in Gen §3.3, and no two purposes share a key | vectors match; all keys catalogued; no collisions |
| T-U7 | Determinism lint | AST scan of `code/ebr/` for forbidden calls (Gen §4.3): `random.`, `numpy.random`, `uuid`, `time.time`, `datetime.now`, unsorted `os.listdir`, `hash(`, float literals outside `questions/bm25_min.py` | zero findings; a seeded bad fixture module is flagged |
| T-U8 | Split allocation | Largest-remainder allocation on the Spec §5.2 cell sizes with quota 0.6 | dev = 60 exactly; the T7 cell gets 9; every cell's dev count ∈ {⌊0.6n⌋, ⌈0.6n⌉}; same seed → same allocation |
| T-U9 | Precedence | Truth table for `resolve()` (WM §4): one case per rule 1–5, the rule-3 `effective_immediately` exception, month vs day precision, the rule-2 older-version case, a 3-statement case (docs counterfact later than a docs restatement, plus the latest spec), and `record` cross-source → tie | each case returns the hand-written value or `tie` |
| T-U10 | Reuse declarations | `assert_reuse_declared(src, dst, kind)` with: (a) a declared `r0_question_text` pair; (b) the same question's clean→defect pair under kind `generic`; (c) different questions with equal text (crafted); (d) a clean instance used in E_11 and E_23 | (a) passes; (b) raises `UndeclaredReuse`; (c) raises; (d) passes (evaluation-set membership, not reuse); additionally (e) an `r0_question_text` pair requested for config `B1-k5` raises (`applies_to_configs` = R0 only) |
| T-U11 | Gold function | One hand-made fixture per row of Spec §6.2, plus: missing-redundant; resolvable conflict; a genuine conflict (checks `corpus_answerable = true`, `conflict_evidence` set, conflict slots **not** appended to `required_evidence`); a T7 with a near-miss; a derived-fact alternative (Spec §2.3 q031 A2 shape) | computed `gold_response_type`, `gold_values`, `required_evidence`, `conflict_evidence` and `corpus_answerable` equal the hand-written expectations |
| T-U12 | Chunker | Documents of each source with known block layouts | chunk boundaries as specified (Spec §3.6); every EU inside exactly one chunk; an over-long `docs` paragraph splits at a sentence boundary |
| T-U13 | Renderer contract | Render a plan containing every block kind | each `eu` / `signal` block yields one EU whose span lies inside the block; "effective immediately" appears only from flagged blocks |
| T-U14 | Filters F1–F4 | Crafted positive and negative cases per filter (Plan M4 test 4) | correct pass/fail and reason codes |
| T-U15 | Eligibility predicates | Hand-made questions for each `cand(q, mode)` rule (Def §2.3), including genuine-ineligible `api_behaviour` | eligibility flags equal the expectations |
| T-U16 | Transform `fatal` | Toy question with two alternatives sharing a reserved slot, plus an unlisted restatement of the reserved fact | the op list removes every EU of the hitting-set facts, including the restatement; expected gold `abstain` |
| T-U17 | Transform `redundant` | Two alternatives, or one multi-EU slot | ≥ 1 alternative survives; value unchanged; E\* strictly smaller |
| T-U17b | `redundant` with a multi-fact `record_row`: thinning allowed (Def §2.3, §3.2; Reg RR-1, RR-3A) | Row EU `R_A` binds {service→fS, severity→fV, root_cause→fR}; text EUs `T_V` states fV, `T_S` states fS, `T_R` states fR. q has one alternative with S(fS) = {R_A, T_S} and S(fV) = {R_A, T_V}; `reserved_fact_ids(q)` = {fV}. All EUs are `slot_eligible = true` by fixture annotation | `cand(q, redundant)` = {fV} (a set of facts); fS and fR are not in `cand` or in `reserved_fact_ids(q)`. The admissible removal sets for fV are {T_V} and {R_A}; {R_A, T_V} is not admissible (no other alternative). Removing R_A removes its memberships in S(fS), S(fV) and S(fR); the survivors are S(fS) = {T_S} and S(fV) = {T_V}. Gold is `answer` with the same value; E\* is strictly smaller; the op list is one `remove_block` for R_A's block. `cand` is computed from `reserved_fact_ids` and slot membership only: no EU-level reservation input exists |
| T-U17c | `redundant` with a multi-fact `record_row`: removal set rejected | (i) As T-U17b, but S(fS) = {R_A} only. (ii) T-U17's two-alternative fixture, where the other alternative's only EU for one slot is the same row | (i) `cand` = {fV} still ({T_V} is admissible), but {R_A} is **not** admissible: S(fS) would be empty and no complete alternative survives. (ii) U = slot(f) (realisation (a)) is inadmissible when removing the shared row breaks the other alternative |
| T-U17d | `redundant` with a multi-fact `record_row`: collateral isolation by I-1 (Reg RR-1) | Target q and U = {R_A} (as T-U17b), with one non-target per world. W1: q4 uses no fact bound in R_A. W2: q2 has S(fR) = {R_A}. W3: q3 has S(fR) = {R_A, T_R} | `cand(q)` = {fV} in all three worlds; fS and fR are not reserved by q. I-1 recomputation of all questions: W1 admissible. W2: q2's `corpus_answerable`, `gold_response_type` and `required_evidence` differ from clean, so {R_A} is inadmissible. W3: q3's `gold_response_type`, `gold_values` and `corpus_answerable` are unchanged, and only `required_evidence` differs (the slot lost R_A; Spec §2.3, Def §4: identical to clean), so {R_A} is inadmissible. {T_V} stays admissible in W2 and W3. The rejection comes from the recomputed isolation-field equality, not from a static footprint rule (I-5 is not approved) |
| T-U18 | Transforms `both_present` / `signalled` / `silent` | Anchor with a 2-link chain | ops as in Def §3.3; superseded date < current date; signal text contains no chain value except f′ (INV-D9); gold answer / abstain / diagnostic |
| T-U19 | Transform `near_miss` | Distractor pool including one candidate that would complete another question's path | that candidate is skipped by side-effect screening; exactly 3 distractors added; gold unchanged |
| T-U20 | Transforms `resolvable` / `genuine` | Anchors of class policy, org stated in `db`, org **not** stated in `db` (e.g. `tier`), api_behaviour, record; plus a negative case: a P2 placement in a source with no `cur(f)` EU must be rejected for `resolvable` | placements per Def §3.5–3.6; resolve() gives the current value / `tie`; `api_behaviour` genuine is rejected as ineligible; `record` follows Reg D-3 scope A (OD-2; approved 2026-11-02, bundle B3) |
| T-U21 | Apply and closed-world delta | Apply an op list to a plan; then tamper: (a) silently edit an unrelated block; (b) drop one op's effect; (c) add an unlisted EU | clean application passes INV-D3/D4/D5; each tamper is detected with the specific invariant ID |
| T-U22 | Opaque IDs | Generate public IDs for all internal key shapes | they match `^d_[0-9a-f]{12}$` / `^c_…` / `^i_[0-9a-f]{16}$`; contain no internal substrings; are collision-free over 10⁵ synthetic keys |
| T-U23 | Transform `fatal` on a T6 count: slot `R_k` only (Reg D-2 item 6) | Toy count question whose `complete` index entry lists ≥ 3 keys, at least two others fully present. The seeded key k is: (a) a qualifying listed row with no text statement; (b) a non-qualifying listed row; (c) a listed key with its row **and** an admissible text statement of the filtered field (B1 review §12.1) | In each case the ops remove k's row EU and every admissible text statement of (k, f) ((c): both); the index entry is unchanged and no index-entry deletion is emitted; no EU states (k, f) afterwards (A4, A6); `corpus_answerable` = false; gold `abstain`; `count_spec` status `incomplete_enumeration` |
| T-U24 | T6 `redundant` contrast (Reg D-2 item 4 and item 6) | A listed key k that keeps both its row and an admissible text statement. Delete (i) the row only; (ii) the statement only | R_k stays non-empty; the count equals the clean n; gold `answer`; the case is `redundant`, not `fatal` (B1 review §12.1 E7, E7′) |
| T-U25 | Empty partition versus absent index entry, gold function only (Reg U-1; D-1a) | (i) Index entry `complete \| (none)`, no world member. (ii) A hand-built snapshot in which the entry for partition π is absent while π's rows stay visible. (iii) Contrast: the index is present but not cited. Optionally, (iv) listed keys of which none qualifies | (i) gold `answer` 0. (ii) gold `abstain` with `unknown_completeness`; the visible rows do not change it. (iii) gold `answer` n. (iv) gold `answer` 0. The transforms emit no index-entry deletion. No INV-IX1, INV-IX2 or partition-rule assertion is made |
| T-U26 | INV-C1 (Reg OD-3 item 3b): the two gold values of a conflict are distinct | Genuine fixtures for a direct value (T1–T3), a T5 pairwise question and a toy T6 count (keys listed explicitly). Negative: two sides with equal derived answers | `gold_values` are distinct after the Spec §9.2 normaliser, using the gold record's `numeric_tolerance`. The negative case is not a conflict target (U-1 conflict clause: equal counts give `answer`) |
| T-U27 | INV-C2: each gold value is derived from its side | The same fixtures; recompute the answer with each side's counterfact applied to the world model | each `gold_values` entry equals the answer computed under its own side; swapping the sides fails |
| T-U28 | INV-C3: a resolvable counterfact changes the answer if believed | Resolvable fixtures on a final hop and on a non-final hop (Reg OD-3 item 3b). Negative: a counterfact that leaves the answer unchanged | the answer changes if the counterfact were believed, evaluated on the world model; `resolve()` returns the current value with no tie. The unchanged-answer candidate is inadmissible |
| T-U29 | INV-C4: T1–T3 genuine, final-hop, class not `api_behaviour` | T1–T3 genuine candidates of classes policy, org, record and `api_behaviour`, with the contested fact on the final hop and on an earlier hop | accepted only for the final hop and a class in {policy, org, record}; `api_behaviour` is rejected (OD-7 is an explicit B4 dependency) |
| T-U30 | INV-C5: genuine T6, `conflict_evidence[0]` is exactly the true row, with no admissible text statement of the contested field | (i) A record with no admissible text statement of the contested field. (ii) A record with one (B1 review §12.1) | (i) accepted: `conflict_evidence[0]` is the true row's slot, and `conflict_evidence[1]` is the counter-row's slot. (ii) rejected |

**Deferred coverage (not specified here).**
- **INV-C6** (T5 conflict targets are pairwise): the question schema has no template-form field in WM (only `template_id`), so the test cannot yet identify pairwise versus threshold form.
- **INV-C7** (per-side aliases satisfy A1–A5): the per-side alias record has no name or schema in WM §3.8.
- **INV-IX1, INV-IX2, INV-CHK1, INV-CNT1** and pilot-level INV-C1 to C5 on real T6 instances depend on the partition rule (Reg D-6, not approved). No partition-dependent test is added.
- **Row eligibility** for true rows (K-10, Reg RR-3B) and the S5 comparison unit (D3) remain open.

## 2. Integration tests (toy config and pilot config)

| ID | Requirement | Test | Expected result |
|---|---|---|---|
| T-I1 | Same-seed reproducibility | Build twice from scratch in separate temp directories; compare every file | byte-identical, all files; equal `build_sha256` |
| T-I2 | Content-hash stability (golden) | Build the toy config; compare against `tests/fixtures/golden_hashes_<generator_version>.json`. "All hashes" are the hashes the Generator contract defines (Gen §5): the SHA-256 of each hashed output file, as listed in the directory manifests (Gen §5.2). Those files include `assignment_trace.json` (S5) and each hidden `snapshot_manifest_<snapshot_key>.json`. `build_info.json` is unhashed and excluded (Gen §4.5). `snapshot_ids` is a field of `build_manifest.json` (Gen §5.3), not a standalone file; it follows only the bytes of `documents.jsonl` and `chunks.jsonl` (Gen §5.4), while every manifest also changes with `generator_version` | all hashes match. A deliberate one-line change to a template pool must change the hash, and the test then demands a version bump (Gen §6) |
| T-I3 | Stream separation and dependency matrix | Rebuild with one input changed at a time, per Gen §2.1: question seed; assignment seed; split seed; defect seed 11 → 12; a pool edit | the outputs that must stay identical are identical; the ones that may change are listed. Notably, changing seed 11 leaves all `@s23` artifacts and S1–S6 byte-identical |
| T-I4 | Counts (pilot) | Inspect the pilot build | entities per Spec §1.1; questions 15/12/20/14/12/12/15; assignment cells equal the Spec §5.2 table |
| T-I5 | Snapshots | List the snapshots; recompute each `snapshot_id` (Gen §5.4); list each public snapshot directory | 9 snapshots (clean + 4 types × 2 seeds) with distinct `snapshot_id`s; each variant has 25 targets; each `snapshot_id` recomputes from `documents.jsonl`, `chunks.jsonl` and the `snapshot_key` alone; each public directory contains only the Spec §8.2 files |
| T-I6 | World invariants | Run INV-W1–W7, R1–R7, Q1–Q6 | all pass |
| T-I7 | 60/40 separation | `splits.json` vs the instance inventory | 60 dev / 40 held-out base questions; 180 / 120 instances; all 3 instances of a question share its split; T7 9 / 6; R1 clean-answerable 51 / 34 |
| T-I8 | Clean/defect instance construction | Inventory | 300 instances; each base question has 1 clean + 2 defect instances (seeds 11 and 23) of its single assigned mode; each defect instance's snapshot is `C_<its type>@s<seed>`; no instance belongs to a variant of another type |
| T-I9 | 292 / 8 accounting | Inventory and gold | diagnostic = 8 = the defect instances of the 4 `outdated_only_silent` questions, all with gold `diagnostic`; scored = 292; E_11 and E_23 each have 196 instances (100 clean + 96 defect), and their intersection is the 100 clean; per-E_s gold mix: answer 129, abstain 54, answer_with_conflict 13 |
| T-I10 | Shared assignment across seeds | All 8 manifests | identical `assignment_sha256`; the target set and modes of `C_t@s11` equal those of `C_t@s23` for every type t (INV-D10) |
| T-I11 | Target disjointness | All variants | the targets' `cand` sets are pairwise disjoint within each variant (INV-D11; a static necessary check, not proof of whole-row modified-fact disjointness, which waits on S5 D3; Reg RR-1); additionally, no fact reserved by one question is in another question's required evidence, across all 100 questions (INV-Q5, text-fact exclusivity) |
| T-I12 | Defect isolation | For each of the 8 variants | INV-D3–D8 pass; untouched documents and chunks are byte-identical to clean; `world.json`, `questions.json`, `assignment.json` and the clean snapshot are unchanged after S7/S8; non-target gold is identical in the Def §4 fields (X6 = 0). For whole-row operations, this I-1 equality is what establishes isolation of collateral facts (Reg RR-1) |
| T-I13 | Provenance and gold traceability | For every gold record in every snapshot | every `eu_id` in `required_evidence` and `conflict_evidence` exists in that snapshot's sidecar; its span text contains the asserted value; its `fact_id` is on the question's path (or is the cf/sig target); `computed_from` hashes equal the actual input hashes; every gold claim's slots exist |
| T-I14 | Manifest completeness and integrity | Every hidden `artifact_manifest.json`, each hidden `snapshot_manifest_<snapshot_key>.json` (Gen §5.2), and `build_manifest.json` | every file on disk is listed (the files of a public snapshot directory by its hidden snapshot manifest), and every listed file exists; hashes, byte lengths and record counts match; `inputs` hashes equal the producing stage's inputs; `build_sha256` recomputes; tampering with one byte of any file is detected; no public directory contains a manifest file |
| T-I15 | Undeclared cross-instance reuse | Inventory | exactly 100 `r0_question_text` groups, each = the 3 instances of one base question with equal `text_sha256`; no two instances outside a group share (text, snapshot); no artifact contains a cost field (INV-I5); `assert_reuse_declared` rejects every pair not covered (property test over random pairs) |
| T-I16 | Per-target expected effects | Every target in every variant | INV-D7: the computed gold type equals the mode's expected type |
| T-I17 | Silent-staleness diagnostics | `C_outdated@s11/@s23` | exactly 4 targets per seed with `diagnostic` gold; none of them appears in any E_s |
| T-I18 | Purity and order independence | Build the variants in the order s23 then s11, and build the targets of a variant in reversed `base_qid` order | byte-identical to the canonical build (INV-D12; Def §1.4) |
| T-I19 | Failure behaviour | (a) A config whose quotas are unsatisfiable. (b) An assignment table that is infeasible for the toy world. (c) A pre-existing output with a different hash | (a) and (b) fail with a structured error and write no partial outputs; (c) refuses without `--overwrite` |

## 3. Leakage tests

These cover the M1-side parts of Spec §8.3. L2, the runtime audit hook, and L7, closed-book, need systems, so they belong to Plan M6/M10.

| ID | Spec check | Test | Expected result |
|---|---|---|---|
| T-L1 | L4 public schema | Every file under `data/public/` | only whitelisted fields: documents `doc_id, source, title, visible date, text`; chunks `chunk_id, doc_id, source, header, text`; questions `instance_id, text`; `policy.md` |
| T-L2 | Opaque public IDs (Spec §8.2) | Scan public files | no `F\d{4}`, `eu:`, `q\d{3}`, role names, variant names, seed values in ID positions, or `doc_key` substrings |
| T-L3 | L6 held-out separation | Compare dev artifacts (dev public question files; `data/hidden/dev/*`) against held-out | none of the following appears in any dev artifact: a held-out `base_qid`, `instance_id`/`instance_key`, question text, (anchor entity, attribute, gold value) triple, or template-instantiation tuple |
| T-L4 | Held-out sealing (OD-15) | Inspect the layout | no held-out question file under `data/public/`; sealed files exist under `data/sealed/`; their SHA-256 equals `heldout_commitment`; `data/hidden/dev/` contains only dev instances' gold. This checks the **artifact layout** only, not tool access (P17). |
| T-L5 | L5 indistinguishability | Logistic regression on length, date, and bag-of-words with template IDs excluded, injected vs clean documents, dev variants | AUC ≤ 0.65 (Spec §8.3). Optional in M1 (needs numpy, OD-17); mandatory before Plan M10 |
| T-L6 | L3 canaries (generation side) | Each hidden file carries a deterministic canary token (`_canary` field or header line); scan all public files | every hidden file has a canary; no canary appears in any public file |
| T-L7 | Answer-string exposure in IDs and titles | Scan public document titles and IDs for gold values of their own anchor facts | no title is constructed from an anchor value (titles come from entity names only) |

## 4. What these tests cannot establish

- **Realism of rendered text.** That is Spec §7.2 A5, a manual audit (Plan M8-A).
- **Whether generators find questions hard.** That is the pilot (Plan M10).
- **Organisation-name collisions with real companies.** This needs a web search, which is outside M1's no-network boundary (OD-11).
- **Closed-book guessability (X1, L7).** This needs a model.

## 5. Acceptance for the M1 package

- All unit, integration and leakage tests **have been run and pass** on the toy config and the pilot config, except T-L5 if OD-17 defers it. Only then does a property's status in §0.1 change to "experimentally verified", recorded with the build hash.
- `validation_report.json` for the pilot build shows zero failures.
- The golden hashes are committed.
- Every class-A decision (OD-1, OD-2, OD-3; now decided by the owner: Reg D-2, D-3 scope A, OD-3 and D-7, with the dependent Stage 1 amendments not applied) is decided, and every class-B/C default is confirmed, before the tasks that depend on them are accepted ([M1-TASKS-AND-TRACEABILITY.md §2–§3](M1-TASKS-AND-TRACEABILITY.md)).
