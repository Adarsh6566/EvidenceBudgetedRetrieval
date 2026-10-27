# Stage 1 — Implementation Plan

**Status:** Plan only. No code exists yet.
**Date:** 2026-10-27
**Implements:** [STAGE1-PILOT-SPECIFICATION.md](STAGE1-PILOT-SPECIFICATION.md) (cited as *Spec §n*) under the decisions in [STAGE1-DECISIONS.md](STAGE1-DECISIONS.md) (*D1–D8*).

## Principles

- **Deterministic first.** World model, renderers, question generation, defect injection, evidence mapping and most correctness scoring are rule-based and seeded. LLMs are used only where the research question needs them (the systems under test) or where no rule can work (claim-support judging), and both kinds of use are validated.
- **Hidden/public separation from day one.** The package layout makes leakage hard by construction (Spec §8.2). M6 then checks it.
- **Every milestone ends in tests that run offline** — no network, no paid API — except M8 (human annotation) and M10 (the pilot run, which needs explicit cost approval).
- **No policy code.** The evidence-aware policy is not implemented in Stage 1 or 2's early milestones. `code/ebr/systems/` contains baselines only.
- **Small, reviewable steps.** Each milestone is one or a few PRs and leaves the repo in a passing state.

## Repository layout (target)

```
code/
  pyproject.toml                 # package "ebr", python >= 3.11
  ebr/
    __init__.py
    common/        ids.py, seeds.py, hashing.py, io.py
    world/         schema.py, generator.py, policy_doc.py          # HIDDEN side
    evidence/      eu.py, sidecar.py, requirements.py               # HIDDEN side
    render/        docs.py, issues.py, meetings.py, api_specs.py, db.py, pools/
    corpus/        chunker.py, snapshot.py                           # builds data/public/
    questions/     templates/, generate.py, filters.py
    gold/          build.py, rules.py                                # HIDDEN side
    defects/       base.py, missing.py, outdated.py, irrelevant.py, conflicting.py, assign.py   # HIDDEN side
    leakage/       static_check.py, audit_hook.py, canaries.py, indistinguishability.py
    eval/          contract.py, mapping.py, retrieval_metrics.py, correctness.py,
                   support.py, citation.py, selective.py, cost.py, latency.py,
                   frontier.py, bootstrap.py, report.py
    judge/         nli.py, llm_judge.py, cache.py, validate.py
    retrieval/     bm25.py, dense.py, fusion.py, rerank.py, search_api.py   # PUBLIC side
    systems/       base.py, closed_book.py, oracle.py, hybrid_single.py, react_agent.py, thresholded.py  # PUBLIC side
    run/           runner.py, logging.py, manifest.py
  tests/
    unit/ ...      integration/ ...    fixtures/worked_examples/*.yaml
configs/
  world/pilot.yaml   questions/pilot.yaml   defects/pilot.yaml
  retrieval.yaml     models.yaml            price_table.yaml
  prompts/           runs/pilot_matrix.yaml
data/                # git-ignored except small committed fixtures
  public/<snapshot_id>/   hidden/
annotations/         # committed: audit and labelling CSVs
```

`ebr.systems` and `ebr.retrieval` may import only `ebr.common`, `ebr.corpus` (read-only loaders) and `ebr.run`. This rule is enforced by the M6 static check.

**Dependencies (to be added in the milestone that first needs them, not before):** `pyyaml`, `pytest`, `hypothesis` (property tests), `numpy`; M9 adds `bm25s` or `rank_bm25`, `sentence-transformers` (local embedder and cross-encoder), and the generator client SDK; M7 adds an NLI model for support judging. Versions are pinned in a lock file.

---

## M1 — Schema and hidden world model

| | |
|---|---|
| **Goal** | A typed, validated world model for Orrinvale Logistics, generated deterministically from `world_seed`. |
| **Files** | `ebr/world/schema.py` (dataclasses: Entity, Fact, Relation, History chain), `ebr/world/generator.py`, `ebr/world/policy_doc.py` (public precedence policy text, Spec §1.3), `configs/world/pilot.yaml`, `ebr/common/seeds.py`, `ebr/common/hashing.py` |
| **Inputs** | `configs/world/pilot.yaml` (entity counts, attribute ranges, timeline bounds, reference date 2026-09-30), `world_seed` |
| **Outputs** | `data/hidden/world.yaml`; `data/public/<id>/policy.md` |
| **Tests** | (1) same seed → byte-identical `world.yaml`; different seed → different. (2) Schema invariants: each (subject, attribute) chain has exactly one current fact at the reference date; `supersedes` links are acyclic; valid_from < valid_to; every entity reference resolves. (3) Entity counts match the config (Spec §1.1). (4) No generated person name appears in a small denylist of real public figures. (5) Property test: invariants hold for 50 random seeds. |
| **Depends on** | — |
| **Acceptance** | All tests pass. The world file is human-readable. The organisation name has been web-searched for collisions, with the result recorded in `annotations/name_check.md`. |

## M2 — Evidence units and provenance

| | |
|---|---|
| **Goal** | The EU sidecar format and the required-evidence (alternatives-of-slots) structure (Spec §2). |
| **Files** | `ebr/evidence/eu.py` (EU record, ID scheme `eu:<fact>:<source>:<i>`), `ebr/evidence/sidecar.py` (read/write `eu_sidecar.jsonl`), `ebr/evidence/requirements.py` (Alternative, Slot, path-to-requirement builder) |
| **Inputs** | World model; render plan (which facts are rendered where — produced by M3, but the data model is defined here first) |
| **Outputs** | Library code; JSON schema for EU and requirement records |
| **Tests** | (1) Requirement builder on a hand-made 5-fact toy world yields exactly the expected alternatives (including the two-path q031 example, Spec §2.3). (2) Serialisation round-trip. (3) Slot semantics: a slot hit by any member counts; an alternative needs all slots. |
| **Depends on** | M1 |
| **Acceptance** | Toy-world fixtures committed under `tests/fixtures/`; tests pass. |

## M3 — Document renderers and chunker

| | |
|---|---|
| **Goal** | Deterministic renderers for the five sources, the shared chunker, and the public corpus snapshot (Spec §3). |
| **Files** | `ebr/render/{docs,issues,meetings,api_specs,db}.py`, `ebr/render/pools/*.yaml` (sentence frames, filler, typo table), `ebr/corpus/chunker.py`, `ebr/corpus/snapshot.py`, `ebr/common/ids.py` (salted opaque IDs) |
| **Inputs** | `world.yaml`, render config, `world_seed` |
| **Outputs** | `data/public/<snapshot_id>/{documents,chunks}.jsonl`; `data/hidden/eu_sidecar.jsonl` with char spans |
| **Tests** | (1) **Span integrity:** for every EU, `document.text[char_start:char_end]` contains the asserted value string (or its rendered form). (2) **Renderer contract:** every EU lies inside exactly one chunk (containment, Spec §3.6). (3) **No orphan facts:** every fact marked "rendered" has ≥ 1 EU. (4) **Restatement completeness:** for every current fact, a string search for its value near its subject's name finds no span that is not a registered EU (this catches accidental restatements in filler). (5) Determinism: snapshot hash stable for a fixed seed. (6) IDs are opaque: no public ID contains `F0`, `eu:`, role names, or variant names. |
| **Depends on** | M1, M2 |
| **Acceptance** | Tests pass. A 1-page sample of each source is rendered into `annotations/render_samples/` and read by a human for plausibility (pass/fail recorded). |

## M4 — Question and gold-answer generation

| | |
|---|---|
| **Goal** | Exactly 100 base questions of types T1–T7 with gold records (Spec §4, §6), on the **clean** corpus. |
| **Files** | `ebr/questions/templates/*.yaml`, `ebr/questions/generate.py`, `ebr/questions/filters.py` (F1–F4), `ebr/gold/build.py`, `ebr/gold/rules.py` (Spec §6.2 table as code), `configs/questions/pilot.yaml` |
| **Inputs** | World model, EU sidecar, clean snapshot, `question_seed` |
| **Outputs** | `data/public/<id>/questions_all.jsonl` (text only, pre-split), `data/hidden/gold_clean.jsonl` |
| **Tests** | (1) Type counts exactly match Spec §4.1. (2) Every T1–T6 gold record has ≥ 1 alternative, all of whose EUs exist in the sidecar. (3) T7 records have no alternatives and ≥ 1 near-miss distractor. (4) Filters F1–F4 unit-tested on crafted positive and negative cases. (5) The service-spread constraint holds (no service in > 25% of questions). (6) The gold-rules table is tested case by case, with every row of Spec §6.2 as a fixture. |
| **Depends on** | M3 (needs the clean snapshot for F2/F3 BM25 checks — use a minimal BM25 here, or bring forward `ebr/retrieval/bm25.py` from M9) |
| **Acceptance** | Tests pass. The generation report lists filter rejection counts per type. |

## M5 — Defect injection

| | |
|---|---|
| **Goal** | Seeded transforms for the 8 defect modes, target assignment, variant snapshots, and recomputed gold (Spec §5). |
| **Files** | `ebr/defects/base.py` (transform interface, manifest), `missing.py`, `outdated.py`, `irrelevant.py`, `conflicting.py`, `assign.py` (the Spec §5.2 table as config + seeded assignment with fact-disjointness), `configs/defects/pilot.yaml` |
| **Inputs** | Clean snapshot, world model, sidecar, gold_clean, `assignment_seed` (one value; question → defect mode, shared by both seeds), `defect_seed ∈ {11, 23}` (how each assigned defect is realised) — Spec §5.2, §8.4 |
| **Outputs** | `data/hidden/assignment.json` (100 rows: question → type × mode); per seed: `data/public/<variant_snapshot_id>/…` for `C_missing`, `C_outdated`, `C_irrelevant`, `C_conflict` (8 variant snapshots in total); `data/hidden/defect_manifest_<variant>.json`; `data/hidden/gold_<variant>.jsonl` (all 100 questions recomputed) |
| **Tests** | (1) **Assignment:** per-cell counts equal the Spec §5.2 table; facts modified for different targets are disjoint; the assignment is **identical for seeds 11 and 23**; the instance inventory has exactly 300 instances, 8 of them diagnostic and 292 scored (Spec §5.4). (2) **Per-mode effect** (one test per mode): `missing/fatal` → target is corpus-unanswerable and gold = abstain; `missing/redundant` → still answerable; `outdated/both_present` → superseded EU exists with an earlier date than the current EU; `outdated/signalled` → current EU absent and a signal EU present; `irrelevant/near_miss` → 3 distractor EUs exist and E\* is unchanged; `conflict/resolvable` → the precedence rules pick the original value; `conflict/genuine` → the precedence rules return a tie. (3) **No side effects:** non-target gold identical to clean (Spec §5.3). (4) **Purity:** the clean snapshot hash is unchanged after injection. (5) Determinism per seed; the two seeds differ in realisation (which EUs or documents are touched) but not in assignment. |
| **Depends on** | M4 |
| **Acceptance** | Tests pass. Each mode has one rendered before/after example in `annotations/defect_examples/`, reviewed by a human. |

## M6 — Leakage checks

| | |
|---|---|
| **Goal** | Automated checks L1–L6 (Spec §8.3); L7 runs in M10. |
| **Files** | `ebr/leakage/static_check.py` (AST import scan), `audit_hook.py` (`sys.addaudithook` recorder), `canaries.py` (plant and scan), `indistinguishability.py` (L5 classifier), split builder `ebr/questions/split.py` |
| **Inputs** | Package source; all snapshots; hidden files; `split_seed` |
| **Outputs** | `data/hidden/splits.json`; `data/public/<id>/questions_{dev,heldout}.jsonl`; leakage report JSON |
| **Tests** | (1) The static check flags a deliberately bad fixture module and passes the real `ebr/systems/`. (2) The audit hook catches a fixture that opens `data/hidden/…`. (3) Canaries are planted in every hidden file, and the scanner finds a canary inserted into a fake log. (4) L4 public-schema whitelist. (5) L5 AUC computed on dev variants, must be ≤ 0.65. (6) L6 split hygiene; the split is stratified by type × defect assignment, with all three instances of a base question in the same split; dev = 60 questions / 180 instances, held-out = 40 / 120; the T7 cell splits 9/6 (Spec §8.1). |
| **Depends on** | M5 |
| **Acceptance** | All checks pass on the real snapshots and are wired into one `ebr-leakage-check` command that M10 runs as P0 and again before every execution phase that makes runs (P1, P2, P4, P5, P6, P7). |

## M7 — Metric implementation and unit tests

| | |
|---|---|
| **Goal** | Every metric in Spec §9, the evaluation-set aggregation (Spec §5.4), the frontier endpoint (D1), and the cluster bootstrap (Spec §9.7). |
| **Files** | `ebr/eval/contract.py` (output JSON schema + parser), `mapping.py` (chunk → EU containment), `retrieval_metrics.py`, `correctness.py` (normalisers by answer kind), `support.py` (interface to the support judge), `citation.py`, `selective.py` (coverage, selective accuracy, abstention P/R, AURC with ties, E-AURC), `cost.py` (per-instance inference cost IC from producing runs, and the expenditure ledger — two separate functions, Spec §9.5), `latency.py`, `frontier.py` (step frontier, log-cost area, shared range), `aggregate.py` (per-E_s computation and averaging over seeds; p95 over unique runs), `bootstrap.py` (cluster bootstrap over base questions, three-instance blocks), `report.py`; `ebr/judge/nli.py` (support judge, stubbed in tests) |
| **Inputs** | Logged responses (`responses.jsonl`, `events.jsonl`), hidden gold, sidecar, price table |
| **Outputs** | Per-instance metric rows; aggregate tables |
| **Tests** | (1) **All eight hand-worked examples** (Spec §10.1–10.8) as YAML fixtures with expected outputs, exact to 4 decimals; support verdicts are fixed in the fixture, so no model is called. (2) Edge cases: empty R(q); no claims; abstain without candidate; all-tie σ; #answered = 0 → undefined, not 0 or a crash; diagnostic instances excluded. (3) Frontier: hand-computed two-system example including non-overlapping cost ranges (→ undefined, Spec D1). (4) Bootstrap: on a synthetic dataset with a known difference, the CI covers it at the nominal rate (approximately, at 200 replicates, in a slow-marked test). (4b) **Block integrity:** in every replicate, each drawn base question contributes exactly its clean + 2 seed instances, for every system; a question drawn k times contributes k blocks; repeat-run rows are averaged per instance before resampling and never appear as extra rows. (4c) **Aggregation:** on a fixture with 2 questions × 3 instances, metrics computed via E_11/E_23 averaging equal the hand-computed values (clean weight 1, each seed instance weight ½), and ratio metrics are computed within each E_s and not pooled. (5) Property test: TaskSuccess of "always abstain" equals the gold-abstain share of each E_s (54/196 on the full pilot). (6) The correctness normaliser handles units, aliases and dates per the fixtures. (7) **Cost accounting:**

- An R0 fixture (1 run mapped to 3 instances) gives IC = the full run cost for each instance and expenditure = 1 run (Spec §10.8).
- A clean B1 instance enters both E_11 and E_23 at full IC.
- B1-A IC equals B1 IC.
- Smoke, repeat and superseded runs appear in expenditure and never in IC.
- `cache_read_tokens` lower `cost_billed` but not `cost_inference`.
- The frontier code reads only IC. |
| **Depends on** | M2 (data model). Independent of M3–M6 because it runs on fixtures, **so it can be built in parallel with M3–M6.** |
| **Acceptance** | All tests pass; the metric code has no dependency on any system module. |

## M8 — Manual annotation and judge validation

| | |
|---|---|
| **Goal** | Audit all pilot questions (Spec §7.2); build and validate the support judge and the correctness fallback judge (D6). |
| **Files** | `annotations/question_audit.csv`, `annotations/guidelines.md` (labelling instructions with examples), `annotations/response_labels_*.csv`, `ebr/judge/llm_judge.py`, `ebr/judge/validate.py` (agreement statistics, confusion matrices), `configs/prompts/judge_*.txt` |
| **Inputs** | Snapshots + gold (question audit, all 300 instances); dev outputs from M10 phase P2 (response labels, Spec §7.3) |
| **Outputs** | Audit pass/fail per instance; human labels; judge agreement report |
| **Tests** | (1) `validate.py` computes κ and agreement correctly on fixture label sets. (2) The audit CSV schema is checked: every one of the 292 scored instances × A1–A6, plus the 8 diagnostic instances × A1/A5/A6. |
| **Depends on** | **Part A** (question audit) depends on M5 and must finish before M10 starts. **Part B** (judge validation) runs **inside** M10 as phase P3: it depends on P2 outputs and gates P4. |
| **Acceptance** | Part A: every scored instance passes A1–A6. Part B: the D6 thresholds are met on a sample the judge prompt was *not* tuned on; otherwise iterate on a separate dev label set and re-validate on fresh labels. |

## M9 — Minimal retrieval baselines

| | |
|---|---|
| **Goal** | Shared retrieval stack and the systems R0, R1, R2, B1, B1-A, B2, B2-A (Spec §11). |
| **Files** | `ebr/retrieval/{bm25,dense,fusion,rerank,search_api}.py`, `ebr/systems/{base,closed_book,oracle,hybrid_single,react_agent,thresholded}.py`, `ebr/run/{runner,logging,manifest}.py`, `configs/{retrieval,models,price_table}.yaml`, `configs/prompts/{system_common,b1,b2,r0,r1}.txt` |
| **Inputs** | Public snapshot; question text; model config |
| **Outputs** | Batch directories with `manifest.json`, `events.jsonl`, `responses.jsonl` (per executed run: `run_uid`, `cost_inference`, `cost_billed`, `cache_read_tokens`); per-configuration `instance_outputs.jsonl` (instance → producing run, `reuse` flag); `runs/ledger.jsonl` (Spec §13) |
| **Tests** | (1) Retrieval: fixed toy corpus → exact expected rankings for BM25 and RRF; dense/rerank checked for determinism on the same machine. (2) **Fake LLM:** a scripted stub model replays canned responses, so B1/B2 control flow, step limits, token caps, context dropping, logging completeness and cost accounting are tested offline with zero API calls. (3) The oracle system's chunk selection uses the hidden gold — **it is the only system allowed to**, it lives behind an explicit `--oracle` runner flag, and the static check whitelists exactly this file. (4) The output contract parser handles malformed JSON (counted as a parse failure, not a crash). (5) Thresholded variants are pure functions of logged outputs. (6) The leakage audit hook is active in the runner, and the integration test confirms no hidden file is opened by B1/B2. (7) R0 executes once per base question on the clean instance. `instance_outputs.jsonl` maps its two defect instances to that run with `reuse: r0_question_text`, and every scored and diagnostic instance of every configuration has exactly one producing headline run. (8) Systems hold no state across instances: running instances in two different orders gives identical per-run usage under the fake LLM. |
| **Depends on** | M3 (snapshots), M6 (leakage tooling), M7 (contract) |
| **Acceptance** | All offline tests pass with the fake LLM, including an end-to-end fixture run that M7 scores. No real-generator call is made in M9: the first real calls are the M10 phase P1 smoke run (45 question-runs), which needs owner approval (O3). |

## M10 — Pilot execution and analysis

| | |
|---|---|
| **Goal** | Run the pilot matrix (Spec §12), check the failure criteria (Spec §15), and write the pilot report. |
| **Files** | `configs/runs/pilot_matrix.yaml`, `ebr/run/matrix.py`, `ebr/eval/report.py` outputs, `docs/stage1/pilot-results.md` (the report) |
| **Inputs** | Everything above; approved budget |
| **Outputs** | Batch directories (Spec §13); evaluation tables; risk–coverage plots; frontier dry run; X1–X16 checklist with values; the expenditure ledger (realised runs, calls, tokens, billed cost) against the Spec §12.4–12.5 estimates, reported separately from the per-instance inference costs on the frontier |
| **Procedure** | Phases exactly as in Spec §12.3:

- **P0** leakage check
- **P1** smoke (45 runs; approval O3 before P1, re-approval from P1's measured cost before P2)
- **P2** dev clean + seed 11 (891 runs)
- **P3** M8 Part B judge validation
- **P4** dev seed 23 (420 runs)
- **P5** freeze (tag `pilot-freeze`) plus contingency dev re-runs (0–1,311)
- **P6** non-determinism repeats (120)
- **P7** held-out, once (874)
- **P8** evaluate and report |
| **Tests** | The report generator is tested on fixture runs. The run itself is not a test. |
| **Depends on** | M1–M7, M8 Part A, M9. M8 Part B runs inside M10 as P3. |
| **Acceptance** | (a) Every failure criterion X1–X16 is evaluated and reported with its value. (b) Any failing X-criterion has a diagnosed cause and either a fix plus re-run, or an explicit decision recorded in STAGE1-DECISIONS. (c) The report states clearly that pilot numbers are machinery checks, not research results. (d) Stage 2 changes are listed: benchmark size from the power estimate, defect intensity grid, and whether B3 is added. |

---

## Dependency graph and suggested order

```
M1 ─► M2 ─► M3 ─► M4 ─► M5 ─► M6 ─┐
       │                         ├─► M9 ─► M10
       └──────► M7 ──────────────┘          ▲
                M8-A (after M5) ────────────┤
                M8-B ◄─► M10 phase P3 ──────┘
```

M7 can be built alongside M3–M6 because it runs on fixtures. M8-A (the question audit) is manual work that can overlap with M6 and M9, and must finish before M10 P0. M8-B is not a prerequisite of M10 as a whole: it *is* M10 phase P3, consuming P2 outputs and gating P4.

## Definition of done for Stage 1

- [ ] M1–M9 acceptance criteria met; offline test suite green.
- [ ] M8-A: all 292 scored pilot instances pass A1–A6; the 8 diagnostic instances pass A1/A5/A6.
- [ ] M10: phases P0–P8 complete, X1–X16 reported, judge validated per D6 (phase P3).
- [ ] STAGE1-DECISIONS open items (§9 there) resolved or explicitly deferred to Stage 2.
- [ ] Stage 2 plan drafted (not started).
