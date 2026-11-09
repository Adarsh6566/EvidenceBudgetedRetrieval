# M1 — Generator Design

**Status:** Design for review. Nothing is implemented or generated.
**Date:** 2026-10-27
**Depends on:** [M1-WORLD-MODEL-DESIGN.md](M1-WORLD-MODEL-DESIGN.md) (cited as *WM §n*). Spec and Plan references as in that document.

## 1. Required properties in one paragraph

**Status:** these are design requirements. Nothing is implemented, and no property below has been verified. The tests that will check each one are listed in [M1-VALIDATION-PLAN §0.1](M1-VALIDATION-PLAN.md).

Given the same config bytes, the same seeds, the same `generator_version` and the same `schema_version`, the generator **must** produce **byte-identical** canonical artifacts. Spec §14 requires byte identity, hash-checked.

Each generation stage reads only its declared inputs and its own seed. Randomness is drawn from **named, keyed streams**, so that:

- adding, removing or reordering records in one stage cannot shift random draws in an unrelated stage or record;
- defect variants are built **only from the clean artifacts plus the shared assignment**, never from one another.

Any change that alters output bytes for fixed inputs must bump `generator_version`, and a golden-hash test enforces that. Whenever the generator cannot meet a constraint, it **fails loudly**. It never silently re-seeds.

## 2. Stages

Each stage is a pure function `stage(inputs, config_section, seed) → artifacts`. "Seed" names the governing seed from Spec §8.4.

| Stage | Name | Governing seed | Inputs | Outputs (all `data/hidden/` unless noted) |
|---|---|---|---|---|
| S0 | Config load and validation | — | `configs/m1/pilot.json` | normalised config; `config_sha256` |
| S1 | World | `world_seed` = 1001 | config §world | `world.json`, `id_salt.hex` |
| S2 | Render plan (clean) | `world_seed` (streams `render/*`) | `world.json`, render pools `configs/m1/pools/*.json` | `render_plan_clean.json` |
| S3 | Render text and chunk (clean) | none (deterministic) | `render_plan_clean.json`, `id_salt` | `data/public/<clean_id>/documents.jsonl`, `chunks.jsonl`, `policy.md`; hidden `eu_sidecar_clean.jsonl`, `chunk_map_clean.jsonl` |
| S4 | Questions and clean gold | `question_seed` = 2001 | world, clean plan, sidecar, chunks | `questions.json`, `build/gold_clean.jsonl` (all 100 questions), `question_report.json` (filter rejections per type) |
| S5 | Defect assignment | `assignment_seed` = 4001 | `questions.json` (eligibility), Spec §5.2 table (config) | `assignment.json` (exactly the 100 rows of WM §3.9), `assignment_trace.json` (accepted attempt index and rejected-attempt trace, §3.4; Reg C-3) |
| S6 | Split | `split_seed` = 3001 | `questions.json`, `assignment.json` | `splits.json` |
| S7 | Defect variants | `defect_seed` ∈ {11, 23}, one run per seed | **clean** world, plan, sidecar; `questions.json`; `assignment.json` | per (type, seed): `render_plan_<variant>.json`, `defect_manifest_<variant>.json` |
| S8 | Render, chunk and gold per variant | none (deterministic) | each variant plan; `id_salt`; questions; manifest | per variant: public `documents.jsonl`, `chunks.jsonl`; hidden `eu_sidecar_<v>.jsonl`, `chunk_map_<v>.jsonl`, `build/gold_<v>.jsonl` (all 100 questions; **split-independent**) |
| S9 | Inventory and split partition | none (deterministic) | questions, assignment, splits, all `build/` gold, `id_salt` | `instances.json`, `evaluation_sets.json`, `reuse_declarations.json`; gold copies partitioned into `dev/` and `heldout/` (§2.2); public dev question files and sealed held-out files (§2.2) |
| S10 | Validation and manifests | none | everything | `validation_report.json`; `artifact_manifest.json` per hidden directory; for each of the 9 public snapshot directories, the hidden `snapshot_manifest_<snapshot_key>.json` (§5.2); `build_manifest.json` (top level) |

### 2.1 Stage dependencies and what may change

| If this changes … | … these stages' outputs may change | … these must stay byte-identical |
|---|---|---|
| `world_seed` or config §world | S1–S10 | — |
| render pools | S2–S10 | S1 |
| `question_seed` | S4–S10 | S1–S3 |
| `assignment_seed` | S5–S10 (S6 too, because the split is stratified by mode, Spec §8.4) | S1–S4 |
| `split_seed` | S6, S9, S10 | S1–S5, S7, S8 |
| `defect_seed` = 11 only | S7–S10 for seed-11 variants | S1–S6; **all seed-23 variants** |
| `generator_version` with changed code | anything; must be declared (§6) | — |

These rows are test cases (Validation T-I3).

### 2.2 Public question files and held-out sealing

The Spec §8.2 layout places `questions_<split>.jsonl` under each public snapshot. M1 adds one safeguard, so that held-out separation is **enforceable rather than promised** (OD-15):

- `data/public/<snapshot_id>/questions_dev.jsonl` is written at S9. It contains `instance_id` and `text` only.
- Held-out question files are written to `data/sealed/<snapshot_id>/questions_heldout.jsonl`, **not** to `public/`.
- Their SHA-256 values are recorded as a **commitment** in `build_manifest.json` (`heldout_commitment`).
- A later command, `ebr-unseal` (Plan M10, P7), copies them into `public/` only when the git tag `pilot-freeze` exists. It verifies the commitment first.
- M1 implements only the sealed write and the commitment. Unsealing is out of scope.
- **Gold layout:**
  - S4 and S8 write split-independent gold for all 100 questions to `data/hidden/build/`. This is a generator and evaluator working area that the side-effect checks need.
  - S9 then writes per-split copies to `data/hidden/dev/gold_<snapshot>.jsonl` and `data/hidden/heldout/gold_<snapshot>.jsonl`, restricted to the instances of that split.
  - A change to `split_seed` therefore alters S6, S9 and S10 only (§2.1).
- **Enforcement boundary (stated honestly):**
  - M1 makes held-out separation enforceable **at the artifact level**: separate directories, sealed files, a commitment hash, and tests that dev artifacts contain no held-out content (T-L3, T-L4).
  - M1 **cannot** stop a dev-time tool from opening `data/hidden/build/`, `data/hidden/heldout/` or `world.json`. That needs run-time access control (the Spec §8.3 L2 audit hook, extended to these paths during dev phases), which is Plan M6/M9 work. Until then it is a requirement on downstream code, not a property M1 provides.

The corpus snapshots are shared between splits. That is not leakage: the corpus is the environment, not labels. Held-out questions' **texts, gold values, evidence IDs and template tuples** never appear in dev artifacts (Validation T-L3).

## 3. Random-number design

### 3.1 Requirements

- Draws for a record depend only on (stage seed, stream key). They do not depend on how many draws other records made.
- Results are identical across platforms and Python versions.
- No dependency beyond the standard library.

### 3.2 Construction: keyed counter-mode SHA-256 stream

```
stream_state(seed:int, key:str) = SHA256( b"ebr-rng-v1\x00" + str(seed).encode() + b"\x00" + key.encode("utf-8") )
block(i)                        = SHA256( stream_state + i.to_bytes(8, "big") )      # i = 0, 1, 2, …
```

Each block yields four big-endian 64-bit words, consumed in order. Primitives (`ebr/common/rng.py`):

| Primitive | Definition |
|---|---|
| `u64()` | next 64-bit word |
| `randbelow(n)` | rejection sampling: draw `u64()` until `w < floor(2^64 / n) * n`, return `w % n` |
| `randint(lo, hi)` | `lo + randbelow(hi − lo + 1)` |
| `choice(seq)` | `seq[randbelow(len(seq))]`; `seq` must already be in canonical order |
| `shuffle(list)` | Fisher–Yates, from the last index down, `j = randbelow(i + 1)` |
| `sample(seq, k)` | `shuffle(copy(seq))[:k]` |
| `bernoulli(num, den)` | `randbelow(den) < num` (integer probabilities only) |

**Not used:**

- `random.Random`: its higher-level methods' algorithms have changed between Python versions.
- `numpy`.
- `hash()`: salted per process.
- Floating point.

### 3.3 Stream key catalogue

A key is `<stage>/<purpose>/<stable-record-key>`. Every key used anywhere must appear in this table (Validation T-U6 lists the keys used by the code).

| Seed | Key pattern | Draws |
|---|---|---|
| world | `world/entity-names/<etype>` | name assignment from the fixed pools |
| world | `world/value/<subject>/<attribute>` | initial value |
| world | `world/history/<subject>/<attribute>` | whether a chain has history; number of links; change dates and values |
| world | `world/relation/<subject>/<attribute>` | relation targets (ownership, serving service, team membership) |
| world | `world/incidents/<inc_id>`, `world/deployments/<dep_id>`, `world/meetings/<mtg_id>` | row and meeting attributes |
| world | `ids/salt` | 32 bytes of `id_salt` |
| world | `render/hosting/<fact_id>` | which sources render a fact, and how many restatements |
| world | `render/doc/<doc_key>` | block order, filler selection, typo injection, template choice per block |
| question | `questions/candidates/<qtype>` | permutation of that type's candidate tuples |
| question | `questions/template/<candidate_key>` | surface template choice |
| question | `questions/t7/<entity_id>` | the missing attribute for T7 |
| assignment | `assign/<qtype>/<mode>/attempt-<k>` | order of eligible questions for each cell (k = retry index, §3.4) |
| split | `split/cell/<qtype>/<mode>` | which questions in a cell go to dev |
| split | `split/remainder` | tie-break among equal fractional remainders |
| defect (s) | `defect/<mode>/<base_qid>/choice` | which candidate slot, fact or alternative to act on |
| defect (s) | `defect/<mode>/<base_qid>/host` | host document, or a new document's metadata |
| defect (s) | `defect/<mode>/<base_qid>/value` | counterfact value; superseded-value choice |
| defect (s) | `defect/<mode>/<base_qid>/render` | templates and dates for injected blocks |

Defect streams are keyed by **base question**. The realisation for `q031` under seed 11 is therefore unaffected by the order in which other targets are processed, or by whether other targets exist.

### 3.4 Constrained sampling without silent re-seeding

Some stages must satisfy constraints: question counts, the service-spread rule, the assignment table, fact exclusivity. They use a **deterministic walk with a bounded retry index**:

1. **Questions (S4).**
   - For each type, the candidate tuples are permuted by `questions/candidates/<qtype>`.
   - The sampler walks the permutation and accepts a candidate iff all of these hold:
     - (a) filters F1–F4 pass (Spec §4.3);
     - (b) it does not violate the service-spread cap;
     - (c) its anchor and reserved facts are not required by any already-accepted question, and its required facts include no fact reserved by an accepted question (WM INV-Q5);
     - (d) the per-type **eligibility quotas** can still be met (§3.5).
   - Types are processed in the fixed order T4, T6, T5, T3, T2, T1, T7: most constrained first.
   - If the walk ends before the count is met → **fail** with a report. There is no retry with a different seed: the world config must change, which is a declared input change.
2. **Assignment (S5).**
   - Cells of the Spec §5.2 table are filled in a fixed order: diagnostic and most constrained first, then by ascending number of eligible questions.
   - Each cell draws from its eligible, unassigned questions in the order of `assign/<qtype>/<mode>/attempt-0`.
   - If a later cell becomes infeasible, the whole assignment restarts with `attempt-1`, and so on up to `attempt-99`. Then it fails.
   - The accepted attempt index and the rejected-attempt trace are recorded in the separate S5 output `assignment_trace.json` (Reg C-3), not in `assignment.json`. `assignment.json` stays exactly the 100 rows of WM §3.9, so `assignment_sha256` does not depend on the attempt index or the trace.
   - `assignment_trace.json` holds `accepted_attempt` and `rejected_attempts` (an ordered list of `{attempt, reason}`; with the S5 rules above the only reason is `cell_infeasible`). Further per-attempt detail, and any further reason, await S5 acceptance-boundary decisions that are not recorded in the owner register.
   - If S5 fails (attempt-99 exhausted), §7 applies: neither `assignment.json` nor `assignment_trace.json` is written.
   - **Unresolved (Reg C-3 items 4–5):** whether adding this record type bumps `schema_version`, and whether the added output file bumps `generator_version` (§6).
   - This is a retry inside a declared stream family, so it is reproducible. It is not silent re-seeding.
3. **Split (S6):** largest-remainder allocation (§3.6). No retries are needed.

### 3.5 Eligibility quotas (an implementation need, derived from Spec §5.2)

The assignment can succeed only if enough questions of each type are eligible for each mode. S4 therefore enforces minimum counts of eligible questions per (type, mode-family). The minimum is the Spec §5.2 row requirement, plus a margin in the config (default +1 where the type has enough candidates).

| Type | Needs (from the Spec §5.2 row) |
|---|---|
| T1 | 5 missing-eligible (3 fatal, 2 redundant); 4 with anchor history (2 both, 1 signalled, 1 silent); 2 near-miss; 2 resolvable; 2 genuine-capable |
| T2 | 4 missing (2 + 2); 2 history; 2 near-miss; 2 resolvable; 2 genuine |
| T3 | 7 missing (4 + 3); 5 history; 2 near-miss; 3 resolvable; 3 genuine |
| T4 | 3 missing (2 + 1); 11 history (all T4 anchors have history by type definition); 0 irrelevant; 0 conflict |
| T5 | 3 missing; 3 history; 2 near-miss; 2 resolvable; 2 genuine — **OD-3** (decided: Reg OD-3 and D-7) |
| T6 | 3 missing (2 fatal, 1 redundant) — **OD-1** (decided: Reg D-2, index-based `fatal`); 2 near-miss; 3 resolvable — **OD-2** (decided: Reg D-3, scope A); 4 genuine — **OD-3** (decided: Reg OD-3 and D-7). The dependent Stage 1 amendments are not applied |
| T7 | 15 near-miss (F4) |

A single question can be eligible for several modes. The quotas are **necessary** conditions. Sufficiency is established by the S5 assignment itself, which fails loudly if infeasible.

### 3.6 Split by largest remainder (Spec §8.1)

- Cells are (`qtype`, `mode`), with sizes from the Spec §5.2 table. Each cell's dev quota is `0.6 × n`.
- Exact rational arithmetic is used: quota numerators over 5. Each cell gets `floor`, and the remaining `60 − Σ floor` dev places go to the cells with the largest fractional remainders. Ties are broken by `split/remainder`.
- Within a cell, the dev members are the first `k` of a `split/cell/<qtype>/<mode>` permutation.
- **Result:** exactly 60 dev and 40 held-out. The T7 cell (15) gets exactly 9 dev, because 0.6 × 15 = 9 is an integer. R1 clean-answerable counts are therefore 51 / 34 (Spec §12.1). The realised per-cell split is written to `splits.json`.

## 4. Canonical serialization

### 4.1 JSON / JSONL

- UTF-8, no BOM.
- `json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)`.
- One record per line in JSONL, with `\n` line endings and a final newline.
- JSONL records are sorted by their primary key, in byte order of the UTF-8 encoded key.
- JSON arrays are emitted in the canonical order defined per field (WM §5.1). Arrays whose order carries no meaning (e.g. `about`, `services`) are sorted.
- Dates are strings. Integers are JSON integers. There are no floats; a float in any artifact is a validation error.

### 4.2 Rendered text

- Unicode NFC, `\n` line endings, no trailing whitespace on any line, exactly one final newline.
- Tabs are converted to spaces before hashing.
- Character offsets (`char_start`, `char_end`) index the NFC string by **code points**.

### 4.3 Forbidden sources of non-determinism (enforced by a lint test, T-U7)

- Iterating a `set` or an unsorted `dict` when producing output.
- `random`, `numpy.random`, `uuid`, `time`, `datetime.now`, `os.listdir` without sorting, `hash()`.
- Float arithmetic in generation code. The single documented exception is the F3 BM25 score (§8 note), which never reaches a serialized artifact.
- Locale-dependent formatting.

### 4.4 Configs

Configs are JSON (`configs/m1/pilot.json`, `configs/m1/pools/*.json`). M1 then needs only the standard library. Plan M1 names `configs/world/pilot.yaml`, so this is a naming deviation (OD-14).

The **normalised** config (canonical JSON of the parsed object) is what gets hashed, so whitespace edits do not change `config_sha256`.

### 4.5 Non-hashed metadata

`build_info.json` holds the wall-clock start and end time, hostname and Python version. It is excluded from every hash and never read by any stage.

## 5. Hashes and manifests

### 5.1 Artifact hashes

`sha256(file bytes)` of the canonical serialization, for every output file.

### 5.2 Directory manifest

`artifact_manifest.json` (WM §3.11) is written for hidden directories. It lists each file's SHA-256, byte length and record count, plus `inputs` (the SHA-256 of every input artifact).

Public snapshot directories hold only the Spec §8.2 files and contain no manifest. For each of them, S10 writes the hidden `data/hidden/snapshot_manifest_<snapshot_key>.json`, with the fields of WM §3.11, listing every file of that public directory (`documents.jsonl`, `chunks.jsonl`, `policy.md` and the dev question file written at S9). The file name is not fixed by Reg C-2. The snapshot manifest is not an input of the snapshot's identity (§5.4).

### 5.3 Build manifest

`data/hidden/build_manifest.json` contains:

- `generator_version`, `schema_version`, `config_sha256`, and all seeds;
- the SHA-256 of every directory manifest;
- `snapshot_ids`;
- `heldout_commitment` (§2.2);
- `build_sha256` = SHA-256 of the canonical manifest without this field.

### 5.4 Snapshot identity (Reg C-2)

Each snapshot has an internal `snapshot_key` (`clean`, `C_missing@s11`, …; WM §2). Three values are derived, in this order:

1. `snapshot_content` = the canonical JSON (§4.1) of the object with two members: `snapshot_key`, and `files`, a list of `{path, sha256}` for `chunks.jsonl` and `documents.jsonl` in path order. `sha256` is the SHA-256 of the file's bytes (§5.1).
2. `snapshot_hash` = the SHA-256 of the UTF-8 bytes of `snapshot_content`. (The Spec's run manifest has a `snapshot_hash` field in the form `sha256:<hex>`; the Spec does not define it.)
3. `snapshot_id` = the first 16 hex characters of `snapshot_hash`.

No other value is an input: not `generator_version`, `config_sha256`, `seeds`, `inputs`, `python_impl_version`, the dev or held-out question files, `policy.md`, or any hidden artifact. The ID therefore depends only on the `snapshot_key` and the bytes of `documents.jsonl` and `chunks.jsonl` (and so not on the split). Identical bytes regenerated under another `generator_version` keep the same ID. Including the `snapshot_key` keeps the 9 IDs distinct (T-I5), even if two seeds realise identical documents.

### 5.5 Frozen hashes in git

Generated data is git-ignored (`.gitignore` already ignores run output; `data/` will be added in the implementation PR). The **build manifest's file hashes** are committed as `configs/m1/frozen_hashes.json` once the pilot data is frozen (Spec §14). Anyone can then regenerate and compare.

## 6. Versioning and reproducibility policy

| Change | Required action | Test that enforces it |
|---|---|---|
| Code change that alters any output byte for the toy fixture or the pilot config | bump `generator_version` (minor); update golden hashes in the same commit | T-I2: golden hashes for `tests/fixtures/toy_config.json` pinned per `generator_version` |
| Record shape change | bump `schema_version` (major or minor) | T-U2 |
| Pool or template text change | counts as a config input change (pools are hashed inputs); bump `generator_version` only if code changed | T-I3 dependency matrix |
| Python version change | no action if the golden hashes still match; a mismatch is a bug in the determinism rules (§4.3) | T-I2 run in CI on two Python minor versions, if CI is available |

The pilot freeze records (`generator_version`, `schema_version`, `config_sha256`, `build_sha256`). After the freeze, any byte change is a new pilot build and must be reported as such (Spec §14).

## 7. Failure policy

The generator stops with a non-zero exit and a structured error (stage, constraint, record key) when:

- a validation invariant fails (WM §7, Defects §6);
- a constrained walk is exhausted (§3.4);
- an input hash does not match the manifest a stage was told to consume;
- an output already exists with a different hash, unless `--overwrite` is given and the old manifest is archived.

There is **no partial output**. Each stage writes to a temporary directory and renames it atomically on success.

## 8. Module layout

Location is `code/ebr/` (Plan layout), standard library only. Tests use `pytest`, plus `hypothesis` optionally for property tests.

| Module | Responsibility | Inputs → outputs | Determinism requirement | Principal failure modes |
|---|---|---|---|---|
| `common/canonical.py` | canonical JSON/JSONL dump and load, text normalisation, SHA-256 helpers | Python objects ↔ bytes | identical bytes for equal objects; rejects floats and NaN | non-canonical input order slipping through; float values |
| `common/rng.py` | keyed counter-mode stream and its primitives (§3.2) | (seed, key) → draws | platform- and version-independent | a key collision between purposes (prevented by the key catalogue test) |
| `common/ids.py` | salted opaque IDs | (salt, internal key) → public ID | pure | collision (checked; fail loudly) |
| `world/schema.py` | record dataclasses and validators (WM §3) | dicts ↔ records | pure | an invalid record accepted (T-U1) |
| `world/catalogue.py` | the attribute catalogue (WM §3.2.1) as data | — | constant | catalogue/spec drift |
| `world/precedence.py` | `rank(a, b)` and the policy text (WM §4) | statements → a / b / tie | pure | rule misordering (T-U9 truth table) |
| `world/generate.py` | S1 | config, seed → `world.json` | keyed streams per record | unsatisfiable config (fail) |
| `render/plan.py` | S2: build the render plan from the world | world, pools, seed → plan | keyed per document and fact | accidental restatement in filler (INV-R5) |
| `render/text.py` | S3/S8: plan → text plus EU spans, one renderer function per source | plan → documents, sidecar | pure | span drift; contract violation (INV-R1) |
| `corpus/chunker.py` | Spec §3.6 chunking | documents → chunks, chunk map | pure | an EU split across chunks (INV-R2) |
| `questions/generate.py` | S4 sampler, templates, eligibility | world, plan, sidecar, chunks, seed → questions | deterministic walk | quota exhaustion (fail) |
| `questions/filters.py` | F1–F4 | question, corpus → pass / fail + reason | pure | — |
| `questions/bm25_min.py` | minimal BM25 for F3 only (k1 = 1.2, b = 0.75, whitespace tokens, lowercase; ties by `chunk_id`) | chunks, query → ranking | pure; scores rounded to 12 decimals before ranking (see note below) | differs from the M9 retriever (documented; F3 is a generator-side filter) |
| `gold/compute.py` | gold as a pure function (Defects §4) | question, world, plan, sidecar, manifest → GoldRecord | pure | precedence or role bugs |
| `defects/assign.py` | S5 | questions, table, seed → assignment | bounded deterministic retries | infeasible table (fail) |
| `defects/transforms.py` | S7: the 8 mode transforms as plan operations | clean artifacts, target, seed → ops | keyed per base question | touching a non-candidate fact (INV-D1) |
| `defects/manifest.py` | apply ops; build manifest; closed-world delta check | clean plan + ops → variant plan, manifest | pure | undeclared diff (INV-D3) |
| `split/split.py` | S6 | questions, assignment, seed → splits | largest remainder | — |
| `inventory/instances.py` | S9: instances, evaluation sets, reuse declarations, public question files, sealing; `assert_reuse_declared()` | all of the above → inventory | pure | undeclared reuse (raises) |
| `validate/checks.py` | all invariants as functions returning a structured report | artifacts → report | pure | — |
| `cli.py` | `ebr-generate --stage …`, `ebr-validate` | config → artifacts | delegates | — |

Note on `bm25_min.py`: BM25 involves logarithms. To keep F3 deterministic across platforms, scores are computed with `math.log`, then **rounded to 12 decimal places** before ranking, and ties are broken by `chunk_id`. Platform differences below 1e-12 cannot change a ranking except at exact ties, which the tie-break resolves. This is the single, documented use of floating point, and it is confined to a filter decision. It never enters a serialized artifact: only the pass/fail outcome and the top-1 `chunk_id` are recorded.
