# M1 — World-Model Design

**Status:** Design for review. Nothing is implemented. Nothing is generated.
**Date:** 2026-10-27
**Authoritative inputs** (committed at `95ec323`, not modified):

- `STAGE0-FOUNDATION.md`
- `docs/STAGE1-DECISIONS.md` (cited as *D1–D8*, *O1–O8*)
- `docs/STAGE1-PILOT-SPECIFICATION.md` (cited as *Spec §n*)
- `docs/STAGE1-IMPLEMENTATION-PLAN.md` (cited as *Plan Mn*)

**Companion documents:** [M1-GENERATOR-DESIGN.md](M1-GENERATOR-DESIGN.md) · [M1-DEFECT-TRANSFORMS.md](M1-DEFECT-TRANSFORMS.md) · [M1-VALIDATION-PLAN.md](M1-VALIDATION-PLAN.md) · [M1-TASKS-AND-TRACEABILITY.md](M1-TASKS-AND-TRACEABILITY.md)

Open decisions are numbered **OD-n** and collected in [M1-TASKS-AND-TRACEABILITY.md §3](M1-TASKS-AND-TRACEABILITY.md). Where this design needs a rule that the committed documents do not state, it says so and links the OD rather than deciding silently.

---

## 0. Scope of "M1" in this package

The M1 requested here covers the data side of the pilot: the world, the clean corpus, the questions and gold, the defect assignment, the defect variants, the split, and the instance inventory. In the committed plan, that work spans **Plan M1–M5 and the split/leakage parts of Plan M6**. This package designs all of it together, because the schema must serve every stage. The task breakdown maps each task back to its Plan milestone. Metrics (Plan M7), judging (M8), retrieval and systems (M9) and the pilot run (M10) are out of scope. (OD-13)

## 1. Requirements this schema must carry

The full mapping is in the traceability table. The numbers the schema must reproduce exactly:

| Quantity | Value | Source |
|---|---|---|
| Base questions | 100: T1 15, T2 12, T3 20, T4 14, T5 12, T6 12, T7 15 | Spec §4.1 |
| World-answerable / world-unanswerable | 85 / 15 | Spec §4.1 |
| Split | 60 dev / 40 held-out base questions; T7 splits 9 / 6; R1 clean-answerable 51 / 34 | Spec §8.1, §12.1 |
| Conditions per base question | 2 (clean + one assigned defect mode) | Spec §5.2 |
| Instances per base question | 3 (clean, defect seed 11, defect seed 23) | Spec §5.4 |
| Unique instances | 300 | Spec §5.4 |
| Diagnostic instances | 8 (4 `outdated_only_silent` questions × 2 seeds) | Spec §5.2, §5.4 |
| Scored instances | 292 | Spec §5.4 |
| Evaluation set E_s (s ∈ {11, 23}) | 100 clean + 96 scored defect = 196 | Spec §5.4 |
| Gold mix per E_s | answer 129, abstain 54, answer_with_conflict 13 | Spec §5.2 |
| Corpus snapshots | 1 clean + 4 defect types × 2 seeds = 9 | Spec §5.3 |
| Targets per variant snapshot | 25 (each defect type has 25 targets) | Spec §5.2 |
| Assignment | one draw (`assignment_seed` = 4001), shared by both defect seeds | Spec §5.2, §8.4 |
| Seeds | world 1001, question 2001, assignment 4001, split 3001, defect {11, 23} | Spec §8.4 |
| Reference date | 2026-09-30 | Spec §1.2 |

## 2. Identifier conventions

There are two ID layers. **Internal keys** are stable and human-readable, and are used only in `hidden/`. **Public IDs** are opaque and are the only IDs systems ever see (Spec §8.2, D3).

| Object | Internal key (hidden) | Public ID | Derivation of public ID |
|---|---|---|---|
| Entity | `<etype>:<slug>`, e.g. `svc:pricing-svc`, `team:kestrel`, `ep:get-v1-shipments`, `inc:INC-0042` | none (entities have no public ID; names appear in text) | — |
| Fact | `F` + 4 digits, assigned in canonical order (§5.1) | none | — |
| Counterfact (injected contradicting statement) | `<fact_id>x.s<defect_seed>`, e.g. `F0510x.s11` (OD-5a) | none | — |
| Signal (injected "value changed" statement) | `<fact_id>sig.s<defect_seed>` | none | — |
| Document | `doc_key`, e.g. `docs:svc-page:pricing-svc`, `api_specs:pricing:v3`, `inj:C_conflict:s11:003` | `doc_id` = `d_` + 12 hex | salted SHA-256 of `doc_key` (salt §2.1) |
| Block (paragraph, turn, YAML entry, row) | `<doc_key>#b<nnn>` | none | — |
| Evidence unit | `eu:<fact_or_cf_or_sig_id>:<source>:<render_index>` (Spec §2.1) | none | — |
| Chunk | `<doc_key>#c<nnn>@<snapshot_kind>` | `chunk_id` = `c_` + 12 hex | salted SHA-256 of (`doc_id`, ordinal, chunk-text SHA-256) |
| Base question | `q` + 3 digits (`q001`–`q100`) | none | — |
| Instance | `<base_qid>@clean` or `<base_qid>@<variant>@s<seed>` (Spec §6.1 form) | `instance_id` = `i_` + 16 hex | salted SHA-256 of internal instance key |
| Snapshot | `snapshot_key`: `clean`, `C_missing@s11`, … | `snapshot_id` = 16 hex | first 16 hex characters of `snapshot_hash` = SHA-256 of `snapshot_content` (the `snapshot_key` plus the SHA-256 of `documents.jsonl` and of `chunks.jsonl`; Generator §5.4; Reg C-2) |

### 2.1 Salt and threat model

- `id_salt` = 32 bytes from the RNG stream `ids/salt` of `world_seed` (Generator §3). It is stored in `data/hidden/id_salt.hex`.
- **Threat model:** the opaque IDs exist to prevent *accidental* leakage, e.g. an ID such as `doc_outdated_3` reaching a prompt (D3).
- They do not defend against deliberate inversion by someone who knows the seed and the scheme. Our systems are *required* not to read `hidden/` (Spec §8.3 L1–L2), configs or seeds at run time. That requirement is enforced in Plan M6/M9, not in M1.
- **Determinism requires a derivable salt.** A secret random salt would break byte-identical regeneration (Spec §14).

### 2.2 Why chunk IDs include the content hash

- If a defect modifies a document, that document's chunks get new IDs in the variant. Untouched documents keep identical chunk IDs across all 9 snapshots.
- This makes the clean→variant diff exact at chunk level (INV-D3).
- Systems see only one snapshot per run (Spec §8.2), so the ID change itself reveals nothing to them.

## 3. Record types

Notation: `str`, `int`, `date` (ISO `YYYY-MM-DD`), `month` (`YYYY-MM`), `enum{…}`, `list[...]`, `?` = nullable.

There are **no floating-point fields anywhere** (Generator §4.3). Every record type is a frozen dataclass with a `validate()` function. Invalid records raise at construction (Validation T-U1).

### 3.1 `Entity` (hidden, `world.json`)

| Field | Type | Constraint | Serves |
|---|---|---|---|
| `entity_id` | str | `^(team|person|svc|ep|apiver|policy|inc|dep|mtg):[a-z0-9-]+$`; unique | Spec §1.1, §1.2 typed references |
| `etype` | enum{team, person, service, endpoint, api_version, policy, incident, deployment, meeting} | must match the ID prefix | Spec §1.1 |
| `name` | str | display name as rendered; unique within `etype` | rendering, question text |
| `ordinal` | int | 0-based within `etype`, canonical order | stable ID assignment (Generator §5.1) |

- `api_version` is an implementation entity. It exists because Spec §3 renders "one OpenAPI-style YAML file per endpoint-group per version", which needs version and release-date records. An endpoint group is the set of endpoints served by one service.
- The counts follow Spec §1.1 exactly: 4 teams, 12 people, 6 services, 8 endpoints, 8 policies, 30 incidents, 20 deployments, 12 meetings. `api_version` count is derived: 2–3 per endpoint group.

### 3.2 `Fact` (hidden, `world.json`)

The Spec §1.2 fields, plus four implementation fields marked ★.

| Field | Type | Constraint | Serves |
|---|---|---|---|
| `fact_id` | str | `^F\d{4}$`; unique | Spec §1.2 |
| `subject` | str | an existing `entity_id` | Spec §1.2 |
| `attribute` | enum per `etype` (§3.2.1) | must be allowed for the subject's `etype` | Spec §1.1 attribute lists |
| `value` | `{"t": enum{int, str, entity, date, month, enum}, "v": …}` | typed. `entity` → an existing `entity_id`; `int` → bounded per attribute | Spec §1.2, §9.2 typed answers |
| `unit` | str? | required for int attributes that have a unit (`rps`, `days`, `items`, `ms`) | Spec §1.2 |
| `valid_from` | date | ≤ reference date | Spec §1.2 |
| `valid_to` | date? | `null` iff current at the reference date; else > `valid_from` | Spec §1.2 |
| `supersedes` | str? | `fact_id` of the previous link in the same chain, or null | Spec §1.2 history |
| `authority_class` | enum{api_behaviour, policy, org, record} | determined by `attribute` (§3.2.1) | Spec §1.3. `record` ★ is **OD-9** |
| ★`chain_id` | str | `<subject>|<attribute>`; same for all links | history lookup |
| ★`fact_kind` | enum{attribute, relation, derived} | `relation` iff `value.t = entity`; `derived` iff `derived_from` is non-empty | Spec §1.2 relations; **OD-5** |
| ★`derived_from` | list[str] | `fact_id`s of the facts a shortcut statement composes; empty unless `derived` | **OD-5** |
| ★`canonical_source` | enum{docs, issues, meetings, api_specs, db} | the source that holds the authoritative statement under Spec §1.3 | gold precedence (§4) |

#### 3.2.1 Attribute catalogue

These are the only attributes in the pilot world. Each comes from the Spec §1.1 attribute lists.

| etype | attribute | value type | authority_class | canonical_source | may have history |
|---|---|---|---|---|---|
| service | `owner_team` | entity(team) | org | db | yes |
| service | `tier` | enum{tier-1, tier-2, tier-3} | org | docs | no |
| service | `rate_limit_rps` | int rps | api_behaviour | api_specs | yes |
| service | `retention_days` | int days | policy | docs | yes |
| service | `region` | enum{eu-west, us-east, ap-south} | org | docs | no |
| team | `lead` | entity(person) | org | db (OD-12) | yes |
| team | `oncall_rotation` | enum{weekly, biweekly} | org | docs | no |
| person | `team` | entity(team) | org | db | no |
| person | `role` | enum{engineer, manager, sre, pm} | org | docs | no |
| endpoint | `served_by` | entity(service) | api_behaviour | api_specs | no |
| endpoint | `default_page_size` | int items | api_behaviour | api_specs | yes |
| endpoint | `timeout_ms` | int ms | api_behaviour | api_specs | yes |
| endpoint | `auth_scope` | str | api_behaviour | api_specs | yes |
| api_version | `release_date` | date | api_behaviour | api_specs | no |
| policy | `subject_service` | entity(service) | policy | docs | no |
| policy | `value_days` | int days | policy | docs | yes |
| policy | `effective_date` | date | policy | docs | no |
| incident | `service` | entity(service) | record (OD-9) | db | no |
| incident | `severity` | enum{P1, P2, P3, P4} | record | db | no |
| incident | `opened` | date | record | db | no |
| incident | `closed` | date? | record | db | no |
| incident | `root_cause` | enum{config, capacity, dependency, code, unknown} | record | db | no |
| deployment | `service` | entity(service) | record | db | no |
| deployment | `version` | str | record | db | no |
| deployment | `date` | date | record | db | no |
| meeting | `date` | date | — (metadata) | meetings | no |
| meeting | `attendee` | entity(person), multi-valued: one fact per attendee | — | meetings | no |

Meeting **decisions** are not their own attribute. A decision is a rendering of some other fact in the `meetings` source, dated by the meeting.

The phrase "effective immediately" (Spec §1.3 rule 3) is reserved. Renderers may emit it only through a block with `effective_immediately: true`. This is a controlled flag (INV-R4), so the phrase can never appear by accident.

### 3.3 `Document` and `Block` (hidden render plan, `render_plan_<snapshot>.json`)

Documents are built from a **render plan** first, then rendered to text. Defects edit the plan, not the text ([M1-DEFECT-TRANSFORMS §1](M1-DEFECT-TRANSFORMS.md)).

**`Document`**

| Field | Type | Constraint | Serves |
|---|---|---|---|
| `doc_key` | str | unique; prefix = source | stable identity across snapshots |
| `source` | enum{docs, issues, meetings, api_specs, db} | | Spec §3 |
| `doc_class` | enum{svc_page, team_page, policy_page, doc_policy (the Documentation Policy page), issue, meeting, api_spec, db_table} | consistent with source | Spec §1.3, §3 |
| `title` | str | | Spec §3 visible metadata |
| `visible_date` | date or month | `month` only for `policy_page` (Spec §5.1 "same Last updated month") | Spec §3; precedence rule 1 |
| `date_precision` | enum{day, month} | | precedence ties (§4) |
| `version_label` | str? | required iff `api_spec` (e.g. `v3`) | Spec §1.3 rule 2, §3 |
| `is_latest_version` | bool? | required iff `api_spec`; exactly one `true` per endpoint group | Spec §1.3 rule 2 |
| `about` | list[entity_id] | the entities the document is about | distractor / host-document selection |
| `blocks` | list[Block] | non-empty; `block_key`s unique within the document | Spec §2.1 renderer contract |
| `origin` | enum{clean, injected} | `injected` iff created by a defect op | INV-D2 |

**`Block`**

| Field | Type | Constraint | Serves |
|---|---|---|---|
| `block_key` | str | `<doc_key>#b<nnn>` | diff identity |
| `kind` | enum{header, eu, filler, signal} | `signal` blocks, and `eu` blocks with `unit_kind` `text` or `ownership_row`, carry exactly one statement. A `record_row` block is one presented row and asserts every business-field fact in its `field_bindings` (Reg U-2, C-1). An `index_entry` block is one index entry (Reg D-1). | Spec §2.1 (one statement per paragraph/turn/field/row); Reg U-2 |
| ★`unit_kind` | enum{text, record_row, ownership_row, index_entry} | required iff kind ∈ {eu, signal}; `signal` blocks are `text` (§3.4.2) | Reg C-1 |
| `statement_ref` | str? | `fact_id`, counterfact ID or signal ID; required iff kind ∈ {eu, signal} and `unit_kind` ∈ {text, ownership_row}; absent for `record_row` and `index_entry`, whose facts come from the C-1 fields below | provenance |
| ★`record_key` | str? | required iff `unit_kind` = `record_row`; the `entity_id` of the incident or deployment (e.g. `inc:INC-0112`). A counter-row carries its target record's own key. | Reg C-1 |
| ★`field_bindings` | object? | required iff `unit_kind` = `record_row`. One key per business field rendered with a value: incidents `service`, `severity`, `opened`, `closed`, `root_cause`; deployments `service`, `version`, `date`. `updated` is never bound (Reg U-2). Each value is a fact ID whose subject is `record_key` and whose attribute equals the key, or a counterfact ID whose `target_fact_id` has that subject and attribute. A counter-row binds every field other than its `counterfact_fields` entry to the same fact ID as the true row of the same `record_key`, and the contested field to the counterfact ID. Fields without a value: §3.4.2 item 4. | Reg C-1 |
| ★`counterfact_fields` | list[str]? | required iff `unit_kind` = `record_row`; empty for a true row, exactly one entry for a counter-row | Reg C-1, D-4 |
| ★`partition_id`, ★`listed_keys` | str?, list[str]? | required iff `unit_kind` = `index_entry`; `listed_keys` equals the world model's partition members; no `field_bindings`. The form of `partition_id` follows D-6 and is not fixed here. | Reg C-1, D-1 |
| `template_id` | str | from the pool catalogue | determinism, L5 audit |
| `params` | object | canonical JSON; no free text except names and values from the world | rendering |
| `date` | date? | turn, comment or row date where the source has per-block dates (issues, meetings) | precedence rule 1 |
| `effective_immediately` | bool | default false; only meetings, only via a controlled template | Spec §1.3 rule 3 |

**Index documents (Reg D-1, approved 2026-11-03).** For each indexed table there is one document `<table>_index` (source `db`). Its header states the table's coverage period, and it has one `index_entry` block per partition in coverage, whether or not the partition has records. An entry has status `complete` and lists its keys, or `(none)`. **Blocked, not specified here:** the `doc_class` value of an index document (the enum above has none); the partition identity and the coverage period (Reg D-6, not approved); which tables are indexed (not decided).

### 3.4 `EvidenceUnit` (hidden, `eu_sidecar.jsonl`, **one file per snapshot**)

The Spec §2.1 fields, plus the ★ fields. Spans are per snapshot, because a variant re-renders the documents it touches.

| Field | Type | Constraint |
|---|---|---|
| `eu_id` | str | Spec §2.1 scheme; stable across snapshots for the same block |
| `fact_id` | str | for counterfacts and signals, the **target** fact (so conflict and staleness EUs link to the fact they contest) |
| ★`statement_kind` | enum{fact, counterfact, signal} | |
| ★`statement_ref` | str | equals `fact_id` for kind `fact`; the counterfact or signal ID otherwise |
| `doc_id` | str | public ID |
| ★`doc_key`, ★`block_key` | str | internal |
| `source` | enum | |
| `char_start`, `char_end` | int | `0 ≤ start < end ≤ len(text)`; the span lies inside the block's span |
| `asserted_value` | typed value | equals the fact's value (`fact`), the counterfact's value, or null (`signal`) |
| `doc_date` | date or month | the visible date applying to the statement (block date if present, else document date) |
| `role` | enum{current, superseded, conflict, distractor, restatement, **signal**} | Spec §2.1 enum plus `signal` (**OD-8**). Assigned per snapshot (§3.4.1). |
| `injected_by` | str? | `<variant>:<base_qid>:<op_index>`, or null |
| ★`unit_kind`, ★`record_key`, ★`field_bindings`, ★`counterfact_fields`, ★`partition_id`, ★`listed_keys` | as in the block (§3.3) | copied from the EU's block; present exactly when the block requires them (Reg C-1) |
| ★`field_spans` | object? | required iff `unit_kind` = `record_row`; for each key of `field_bindings`, `{char_start, char_end}` inside the EU's span; per snapshot like every span (Reg C-1) |
| ★`origin` | enum{clean, injected} | `injected` for an EU created by a defect op, else `clean`; the same meaning as `Document.origin` (Reg D-4) |
| ★`slot_eligible` | bool | evaluator-only (Reg D-4). For `text` and `ownership_row` EUs: `true` iff `role` ∈ {current, restatement} (§3.4.1; Spec §2.3). For `record_row` and `index_entry` EUs: §3.4.2 items 8, 9 and 10. |

The fields `fact_id`, `statement_kind`, `statement_ref` and `asserted_value` describe `text` and `ownership_row` units. For `record_row` and `index_entry` units see §3.4.2 items 5 and 6.

#### 3.4.1 Role assignment (per snapshot, pure function)

1. `statement_kind = signal` → `signal`.
2. `statement_kind = counterfact` → `conflict`.
3. The EU was added by an `irrelevant` / `near_miss` op → `distractor`. This rule precedes rule 4 so that a superseded fact from a different chain, used as a distractor, still gets `distractor` (Spec §2.2).
4. The fact is not current (`valid_to` ≠ null) → `superseded`.
5. The fact is current and this is its lowest-`render_index` surviving EU in the snapshot → `current`.
6. Otherwise → `restatement`.

`current` and `restatement` are both admissible slot members (Spec §2.3). The distinction only aids audit.

In the clean snapshot, roles are purely fact-based (rules 4–6). "Near-miss" in clean is a *relation* between a fact and a question, checked by the D(q) predicate (Defects §3.4). It is not a stored role, so F4's "a near-miss distractor EU exists" is evaluated with that predicate.

#### 3.4.2 Row and index metadata (Reg §C-1, approved 2026-11-03)

1. **Units.** A `text` EU asserts one fact. An `ownership_row` EU asserts exactly one fact (`statement_ref`). A `record_row` EU is one presented `incidents` or `deployments` row and asserts every business-field fact in its `field_bindings` (Reg U-2). An `index_entry` EU asserts no business-field fact.
2. **`field_bindings`.** The key set and the value rules are those of the `field_bindings` row in §3.3. `updated` is row metadata and is never bound.
3. **Counter-rows.** A counter-row has exactly one `counterfact_fields` entry. Every other field has the same fact ID as the true row of the same `record_key`; the contested field is bound to the counterfact ID.
4. **Fields without a value (null, not applicable): not specified here.** Their representation is conditional on the separate NULL decision (Reg NULL §), which is **not approved**. Until it is decided, the representation is undefined, and no field for it is added to this schema.
5. **Index entries.** `unit_kind` = `index_entry` with `partition_id` and `listed_keys` (the hidden fields of Reg D-1) and no `field_bindings`. The **EU ID form** for `record_row` and `index_entry` EUs is **not specified here**: it depends on the proposed Reg A-6, which is not applied. The `eu_id` scheme of §3.4 describes `text` and `ownership_row` units only.
6. **Not yet specified for row and index units.** The values of `fact_id`, `statement_kind` and `asserted_value`, and the §3.4.1 role rules for `record_row` and `index_entry` EUs (except the counter-row flags of item 8), are not specified here. They belong to the wider update of this document for the approved U-2, D-4 and D-1 (Reg K-10), which is outside Reg §C-1.
7. **Versioning: unresolved.** Whether these added fields need a `schema_version` bump is governed by §6 and Generator §6 and is not decided (Reg §C-1 item 8).
8. **Counter-rows (Reg D-4, U-2; approved).** A `record_row` EU created by a `conflicting` op has `origin` = `injected`, `role` = `conflict` and `slot_eligible` = `false`. It is never a member of any question's required-evidence slots, for any field. For a genuine-conflict instance it is a member of that instance's `conflict_evidence`, which Spec §9.1 appends at scoring time; for a resolvable instance `conflict_evidence` is null. Chunk co-location confers no slot credit. Its contested field is never a partition-key field (Reg I-3 first clause); the partition-key fields follow D-6, which is not approved.
9. **Blocked by unresolved decisions; not defined here.** The EU ID form of row and index EUs (A-6, not applied); null and not-applicable fields (NULL, not approved); a row-level or EU-level reservation or exclusivity unit (I-2, PC-4, not approved; Reg RR-1 keeps reservation fact-level); the S5 disjointness comparison (D1–D3, not decided); the partition rule and coverage (D-6, not approved); the roles and `slot_eligible` of true `record_row` EUs and of `index_entry` EUs beyond items 8 and 10 (the wider update, K-10).
10. **Slot mapping and true-row flags (Reg RR-3A, RR-3B; approved 2026-11-04).**
    - **Slot mapping (RR-3A).** A slot-eligible `record_row` EU belongs to the slot of each fact in its `field_bindings` that is not in `counterfact_fields`. The counterfact condition is a guard; it does not assert that a slot-eligible row can carry counterfact fields. An `index_entry` EU fills its `I_π` slot (Reg U-1); its flags and EU ID are not specified here. A question's required evidence includes only the slots on its own evidence path.
    - **True-row flags (RR-3B).** A true `record_row` EU has `origin` = `clean` (definitional: WM §3.4, the `origin` row). Reg U-2 identifies the row of the key's resolved version as the row eligible to fill `R_k` (the count slot defined in Reg U-1). The complete eligibility rule, including the treatment of other rows and the `role` mechanics, remains for the wider update (K-10). This design does not assign a universal `role` to a true row and does not state that `slot_eligible` is `true` for all true rows.

### 3.5 `Chunk` (public `chunks.jsonl`; hidden `chunk_map.jsonl`)

- **Public:** `chunk_id`, `doc_id`, `source`, `header`, `text`. This is the Spec §3.6 / §8.2 whitelist.
- **Hidden:** `chunk_id`, `doc_key`, `ordinal`, `char_start`, `char_end`, `eu_ids` (contained, by Spec §3.6 containment).

### 3.6 Statements created by defects (hidden, inside the defect manifest)

| Record | Fields | Serves |
|---|---|---|
| `Counterfact` | `cf_id`, `target_fact_id`, `asserted_value` (≠ the target's current value, and ≠ any historical value of the chain), `purpose` ∈ {conflict_resolvable, conflict_genuine}, `base_qid`, `variant`, `defect_seed` | Spec §5.1 conflicting; Spec §6.1 `conflict_evidence` |
| `Signal` | `sig_id`, `target_fact_id`, `template_id`, `date` (> the superseded EU's date), `base_qid`, `variant`, `defect_seed` | Spec §5.1 `outdated_only_signalled` |

Counterfacts and signals are **never** added to `world.json`. The world stays the clean truth.

### 3.7 `BaseQuestion` (hidden `questions.json`; public projection is text only)

| Field | Type | Constraint | Serves |
|---|---|---|---|
| `base_qid` | str | `q001`–`q100`, in canonical order (Generator §5.1) | |
| `qtype` | enum{T1..T7} | counts per Spec §4.1 | Spec §4.1 |
| `template_id` | str | 3–5 templates per type | Spec §4.3 step 3 |
| `fillers` | object | entity IDs and attribute names used in the template | L6 template-tuple check |
| `text` | str | NFC-normalised, single line | public |
| `text_sha256` | str | SHA-256 of `text` | INV-Q3 (identical across instances; R0 reuse) |
| `answer_schema` | `{kind: enum{value, entity, count, date, boolean}, unit?}` | | Spec §6.1, §9.2 |
| `path` | list[fact_id] | the relation path of the primary alternative, in hop order | Spec §2.3 |
| `anchor_fact_ids` | list[fact_id] | ≥ 1 for T1–T6; ∅ for T7. For T6, the fact (k, f) of each listed key (Reg RR-2) | defect targeting (Defects §2) |
| `reserved_fact_ids` | list[fact_id] | anchors plus the facts derived from them. Fact-level; collateral facts of a whole-row operation need not be reserved (Reg RR-1) | exclusivity (INV-Q5) |
| `services`, `teams` | list[entity_id] | | Spec §4.3 spread constraint |
| `world_answerable` | bool | `false` iff T7 | Spec §4.1, §4.2 |
| `eligible_modes` | list[mode] | computed by the eligibility predicates (Defects §2.3) | assignment |
| `t7_missing_attribute` | str? | T7 only: the attribute the world never defines for this entity | Spec §4.1 T7 |

### 3.8 `GoldRecord` (hidden; all 100 questions per snapshot in `data/hidden/build/gold_<snapshot>.jsonl`; per-split copies in `data/hidden/dev/` and `data/hidden/heldout/`, Gen §2.2)

Fields follow Spec §6.1 exactly: `question_id`, `instance_id` (the internal key form), `corpus_variant`, `defect` (`{type, mode, seed}` or null), `world_answerable`, `corpus_answerable`, `gold_response_type` ∈ {answer, abstain, answer_with_conflict, diagnostic}, `answer_schema`, `gold_values`, `aliases`, `numeric_tolerance` (int, 0 in the pilot), `required_evidence` (alternatives → slots → `eu_id`s), `conflict_evidence` (one slot per side, or null), `gold_claims` (`{claim, slots, answer_critical}`).

★`computed_from`: `{world_sha256, plan_sha256, sidecar_sha256, manifest_sha256?}`. This makes gold traceable to the exact inputs it was computed from.

**Count and conflict gold (Reg U-1 item 4, I-1, OD-3 items 3 and 3b; approved).**

- ★`count_spec` (count questions only): `status`, `value`, `keys`. `status` takes the five states defined by Reg U-1 (complete enumeration, known zero, incomplete enumeration, unknown completeness, conflict); the register spells only `incomplete_enumeration` and `unknown_completeness` as identifiers, so the other three identifiers are not fixed here. `value` and `keys` are the fields named in Reg I-1. How `value` is represented when `status` is `conflict` is not specified here.
- `required_evidence` for a count question is the single alternative of Reg U-1 item 4: one slot per partition in the window (its index entry, `I_π`) and one slot per listed record (`R_k`: every slot-eligible EU stating the current value of the field the count filters on, namely the record's row and any admissible text statement of that field).
- `gold_values` for `answer_with_conflict`: for T5 comparisons and T6 counts, the answer under each side; for a final-hop direct-value conflict, the two contested values.
- A per-side record (contested subject, field, value, value aliases, field aliases, the answer under that side and its aliases, validated under A1–A5) is required for genuine instances by Reg OD-3 item 3b. **Blocked:** the register gives no field name or shape for it.

Gold is a **pure function** of (question, world, snapshot render plan, sidecar, defect manifest) (Spec §6.1; Defects §4).

### 3.9 Assignment, split, instances, evaluation sets, reuse declarations (hidden)

| Record | Fields | Constraint |
|---|---|---|
| `Assignment` (`assignment.json`) | `base_qid`, `defect_type` ∈ {missing, outdated, irrelevant, conflicting}, `mode` ∈ {fatal, redundant, both_present, outdated_only_signalled, outdated_only_silent, near_miss, resolvable, genuine} | 100 rows; per-(type, mode) counts equal the Spec §5.2 table; the mode is in the question's `eligible_modes` |
| `Split` (`splits.json`) | `base_qid`, `split` ∈ {dev, heldout} | 60 / 40; stratified by `qtype` × `mode` (Spec §8.1) |
| `Instance` (`instances.json`) | `instance_key`, `instance_id`, `base_qid`, `condition` ∈ {clean, defect}, `variant` (`clean` or `C_<type>`), `defect_seed` (null or 11/23), `snapshot_key`, `split`, `diagnostic` (bool), `scored` (= ¬diagnostic) | exactly 300; 8 diagnostic; 292 scored |
| `EvaluationSet` (`evaluation_sets.json`) | `set_id` ∈ {E_11, E_23}, `split` ∈ {dev, heldout, all}, `instance_keys` | E_s(all) = 100 clean + 96 scored seed-s defect instances = 196 |
| `ReuseDeclaration` (`reuse_declarations.json`) | `kind` = `r0_question_text`, `applies_to_configs` = `["R0"]`, `group` (the 3 `instance_key`s of one base question), `question_text_sha256` | 100 groups. **The only declared output reuse**; clean-instance membership in both E_s is set membership, not reuse (Spec §9.5 rules 1–2, §13 `reuse` enum). Reuse under this kind by any configuration other than R0 is undeclared and must be rejected: Spec §9.5 rule 1 is specific to the closed-book baseline. |

There are **no cost fields** in any M1 record. Experiment expenditure and per-instance inference cost are computed downstream (Spec §9.5), from runs that do not exist yet. M1 supplies only what that accounting needs: the instance inventory, evaluation-set membership, and the declared reuse groups. Downstream code can therefore not confuse "this output was reused" with "this instance was cheaper" (INV-I5).

### 3.10 `DefectManifest` (hidden, one per variant snapshot)

See [M1-DEFECT-TRANSFORMS §1.3](M1-DEFECT-TRANSFORMS.md) for the operation schema. Top-level fields:

- `variant`, `defect_type`, `defect_seed`
- `clean_snapshot_sha256`, `assignment_sha256`
- `targets` (per base question: `mode`, `candidate_fact_ids`, `chosen`, `ops`, `expected_gold_response_type`)
- `counterfacts`, `signals`
- `touched_doc_keys`, `added_eu_ids`, `removed_eu_ids`
- `generator_version`, `schema_version`

### 3.11 Generation metadata (every artifact directory)

`artifact_manifest.json` (written for hidden stage directories only; for each public snapshot directory the equivalent file is the hidden `snapshot_manifest_<snapshot_key>.json`, Generator §5.2):

- `schema_version` (semver; §6), `generator_version` (semver)
- `config_sha256`, `seeds` (only those that influence the artifact)
- `inputs` (artifact name → SHA-256)
- `outputs` (file → SHA-256, byte length, record count)

There is **no wall-clock time and no Python version** in any hashed file. Build times and the Python version go in a non-hashed `build_info.json` (Generator §4.5). A snapshot's identity does not take any manifest field as input (§2; Generator §5.4; Reg C-2).

### 3.12 Record versions and `updated` (Reg U-2, D-3; approved)

- World truth (W) holds exactly one true version of each incident and each deployment (Reg U-2, OD-4), and that version carries `updated`. `ownership` rows are fact rows, not records, and carry no `updated` (Reg D-3 scope A).
- `updated` is the date the row version was written, in ISO `YYYY-MM-DD`. It is row-level statement-date metadata for precedence rule 1: not a business field, not an atomic fact, and never bound in `field_bindings`.
- Constraints: incidents `opened ≤ updated`, and `closed ≤ updated` if closed; deployments `date ≤ updated`; both `updated ≤ 2026-09-30`.
- Counter-rows: let L be max(`opened`, `closed` if present) for an incident or `date` for a deployment, computed with the counter-row's own field values. A genuine counter-row has `updated′` = `updated_true` (requires L ≤ `updated_true`). A resolvable counter-row has `updated′` in [L, `updated_true` − 1 day]; a record is resolvable-eligible only if `updated_true` > L. A counter-row with a later `updated` is never generated. Clean has exactly one row per key.
- Statement date and ordering (Reg D-3 item 5; approved): a `record_row` EU uses the row's `updated` value as its statement date (`doc_date`) for precedence rule 1 (§4). Among rows with the same key in the same table, the later `updated` wins (rule 1). Equal `updated` with identical values is a duplicate and collapses; equal `updated` with different values is a genuine conflict (rule 5).
- **Not specified here:** where `updated` is stored in `world.json` and the render plan, and the distribution of clean `updated` values. Both are open design choices.

## 4. Precedence: machine-readable form of Spec §1.3

`rank(a, b) → {a, b, tie}` over two **statements** about the same `chain_id`. A statement is an EU's (`source`, `doc_date`, `date_precision`, `authority_class`, `version_label`, `is_latest_version`, `effective_immediately`). It is implemented once, in `ebr/world/precedence.py`. Both the gold computation and the public policy text derive from it. Rules are applied in Spec order:

1. **Same `source`:** the later `doc_date` wins. Dates are compared at the coarser of the two precisions. Equal → continue.
2. **`api_behaviour`:** a statement in an `api_spec` with `is_latest_version = true` beats any `docs`, `issues` or `meetings` statement.
3. **`policy`:** a `docs` `policy_page` statement beats a `meetings` statement, **unless** the meeting block has `effective_immediately = true` and its date is later than the page's `visible_date` (compared at month precision when the page date is a month).
4. **`org`:** a `db` (ownership table) statement beats a non-`db` statement.
5. Otherwise → `tie`, i.e. a **genuine conflict**.

**Set-level resolution, used for gold.** Pairwise ranking alone is ambiguous when three or more statements disagree. For example, a later `docs` counterfact beats an earlier `docs` restatement under rule 1, but loses to the latest spec under rule 2. Gold therefore uses `resolve(statements of one chain in the presented corpus) → value | tie`, which applies the rules in order to the whole set:

1. **Authority filter (rules 2–4).** If the chain's `authority_class` has an authoritative source, and at least one statement is in it, keep only the statements in that source:
   - `api_behaviour`: the latest-version `api_spec`.
   - `policy`: the `docs` `policy_page`, except that meeting statements with `effective_immediately` dated later than the latest policy-page statement are also kept, and win (rule 3).
   - `org`: the `db` table.
2. **Recency within each source (rule 1).** Within each remaining source, keep only the statements with the latest `doc_date`, compared at the coarser precision.
3. **Decision.** If the remaining statements assert exactly one value, that value is resolved. Otherwise → `tie`: a genuine conflict (rule 5).

`rank(a, b)` is `resolve({a, b})`, kept for unit tests. Both functions are exercised by a truth-table test (Validation T-U9).

**Gaps that this design does not fill silently:**

- **Two `api_specs` statements in different version files.** Read literally, rule 2 is about other sources. This design reads "the API specification of the latest released version is authoritative" as also making older-version spec statements non-authoritative, so the authority filter keeps only the latest version. Rule 1 would give the same result, because older versions have earlier release dates. Recorded under OD-7 for confirmation.
- **`record` facts** (incidents, deployments): no Spec rule ranks `db` above other sources for these, so a cross-source disagreement is a **tie**. `db` rows also carry no statement date, so rule 1 cannot rank two rows. This affects the T6 `resolvable` cells: **OD-2** (class A) / OD-9.
- **`org` facts that are not ownership or leads** (`tier`, `region`, `oncall_rotation`, `role`): rule 4 covers only "ownership, leads", so these have no authoritative source. Only rule 1 can resolve them (Defects §3.5, P2).

## 5. Ordering and canonical identity

### 5.1 Canonical order (Generator §5.1)

- Entities sort by (`etype` order of §3.1, `ordinal`).
- Facts get their `fact_id` in order of (`subject` canonical order, attribute catalogue order of §3.2.1, `valid_from`).
- Questions get their `base_qid` in order of (`qtype`, acceptance order of the sampler). The sampler's walk is itself seeded and deterministic.

### 5.2 Value canonicalisation

- `int`: plain integers.
- `date`: ISO.
- `entity`: `entity_id`.
- `str` / `enum`: NFC, no surrounding whitespace.
- Aliases for gold are generated from the value type plus a fixed alias table, e.g. `90` days → "90 days", "ninety days", "3 months" (Spec §6.1).

## 6. Versioning

- `schema_version` follows semver:
  - **Major:** a record shape changes incompatibly.
  - **Minor:** an optional field is added.
  - **Patch:** documentation only.
- Each record type has a JSON-Schema-like validator. The version is embedded in every `artifact_manifest.json`.
- A reader rejects artifacts with a different major version (Validation T-U2).

## 7. Invariants (world, render, questions, inventory)

These are **design requirements**. None is implemented or verified yet. Each will be checked by `ebr/validate/` and the tests in the Validation plan. The defect invariants INV-D* are in [M1-DEFECT-TRANSFORMS §6](M1-DEFECT-TRANSFORMS.md).

| ID | Invariant | Source |
|---|---|---|
| INV-W1 | Entity counts equal Spec §1.1; IDs unique and well-formed | Spec §1.1 |
| INV-W2 | Every `chain_id` has exactly one fact with `valid_to = null`; `supersedes` links form a single acyclic chain ordered by `valid_from`; `valid_to` of a link = `valid_from` of its successor | Spec §1.2 |
| INV-W3 | Every entity reference resolves; value types match the attribute catalogue | Spec §1.2 |
| INV-W4 | `authority_class` and `canonical_source` equal the catalogue values for the attribute | Spec §1.3 |
| INV-W5 | Exactly one `api_version` per endpoint group has `is_latest_version`; release dates strictly increase with version | Spec §1.3 rule 2 |
| INV-W6 | No person name is in the real-person denylist; every name comes from the fixed invented list | Spec §1.1 |
| INV-W7 | Every `derived` fact's value follows from its `derived_from` facts (checked by evaluating the path) | OD-5 |
| INV-R1 | Every `eu` / `signal` block yields exactly one EU, whose span lies inside the block | Spec §2.1 renderer contract |
| INV-R2 | Every EU lies fully inside exactly one chunk | Spec §3.6 |
| INV-R3 | Every current fact that any question requires has ≥ 1 EU in the clean snapshot | Spec §2.3, §4.3 |
| INV-R4 | The string "effective immediately" (case-insensitive) occurs only in blocks with `effective_immediately = true` | Spec §1.3 rule 3 |
| INV-R5 | **Restatement completeness:** for every current fact, no text span outside its registered EUs contains both the subject name and the rendered value within one block | Spec §2.3, §7.2 A4 |
| INV-R6 | Public files contain only whitelisted fields (Spec §8.3 L4); no public ID matches `F\d{4}`, `eu:`, a role name, a variant name, or a `base_qid` | Spec §8.2 |
| INV-R7 | **Authoritative presence:** every current `api_behaviour` fact is stated in its group's latest-version `api_spec`; every current `policy` value in a `docs` `policy_page`; every current `owner_team`, `lead` and `person.team` fact in the `db` ownership table. Without this, P1 resolvable placements (Defects §3.5) would not resolve. | Spec §1.3 rules 2–4 |
| INV-Q1 | Type counts equal Spec §4.1 | Spec §4.1 |
| INV-Q2 | No service appears in > 25% of questions; all 6 services and 4 teams appear | Spec §4.3 |
| INV-Q3 | `text` is identical across a question's 3 instances (`text_sha256` equal) | Spec §12.1 (R0 reuse) |
| INV-Q4 | Filters F1–F4 hold for every accepted question | Spec §4.3 |
| INV-Q5 | **Exclusivity:** each fact in a question's `reserved_fact_ids` is in no other question's required evidence (any alternative). This invariant is fact-level. For collateral facts removed with a whole row, isolation is established by I-1 recomputation (Reg RR-1) | Derived from Spec §5.3 + X6; Defects §2.2 |
| INV-Q6 | T7: the `t7_missing_attribute` is undefined for that entity in the world; ≥ 1 EU of a near-miss fact (the D(q) predicate, Defects §3.4) exists in the clean corpus | Spec §4.1, F4 |
| INV-I1 | 300 instances = 100 clean + 200 defect; every base question has exactly 1 clean + 2 defect instances, with the same mode | Spec §5.2, §5.4 |
| INV-I2 | Diagnostic instances = the defect instances of `outdated_only_silent` questions = 8; scored = 292 | Spec §5.2, §5.4 |
| INV-I3 | E_s(all) has 196 instances for each s; E_11 ∩ E_23 = the 100 clean instances | Spec §5.4 |
| INV-I4 | All 3 instances of a base question share its split; dev = 60 questions / 180 instances; held-out = 40 / 120 | Spec §8.1 |
| INV-I5 | The only reuse groups are the 100 `r0_question_text` triples; no M1 artifact carries a cost field | Spec §9.5, §13 |
| INV-I6 | Instance internal keys are unique; public `instance_id`s are unique and opaque | Spec §8.2 |

### 7.1 Invariants approved in the owner register (statements as approved; no tests allocated yet)

The partition rule is Reg D-6, which is not approved. INV-IX1, INV-IX2 and INV-CHK1 are stated over "partition" as approved.

| ID | Invariant | Source |
|---|---|---|
| INV-IX1 | Index members equal the world model's partition members, in every snapshot | Reg D-1 item 8 |
| INV-IX2 | Exactly one entry per partition in coverage, except partitions whose entry deletion is declared in the snapshot manifest | Reg D-1 item 8, D-1a |
| INV-CHK1 | Every indexed-table chunk holds the rows of exactly one partition, with at most 10 rows, in every snapshot | Reg B1 invariants |
| INV-CNT1 | For every count question q and every snapshot, at most one record listed in q's window has a value of q's filtered field in genuine conflict (rule 5), whether the conflicting statement is a row or a text EU. If q is a `genuine` target, that record is q's own target record. A candidate that violates this is excluded from the admissible set. A combined variant that violates it fails loudly. Any redraw policy is I-4, which is not approved. Checked on every candidate realisation and every combined variant, for each seed. | Reg B1 invariants |
| INV-C1 | The two gold values of a conflict are distinct | Reg OD-3 item 3b |
| INV-C2 | Each gold value is derived from its side | Reg OD-3 item 3b |
| INV-C3 | A resolvable counterfact changes the answer if believed, evaluated on the world model, with the policy-preferred answer well-defined | Reg OD-3 item 3b |
| INV-C4 | T1–T3 genuine: the contested fact is final-hop and its class is not `api_behaviour` | Reg OD-3 item 3b |
| INV-C5 | Genuine T6: `conflict_evidence[0]` is exactly the true row, and the record has no admissible text statement of the contested field | Reg OD-3 item 3b |
| INV-C6 | T5 conflict targets are pairwise | Reg OD-3 item 3b |
| INV-C7 | Per-side aliases satisfy A1–A5 | Reg OD-3 item 3b |

Also approved (Reg OD-3 item 3b): per-side F1 with differing answers; `resolve()` returning `tie` on the contested field of a genuine instance; I-1 recomputation of all 100 questions per candidate and per combined `C_conflict` variant for seeds 11 and 23; the 13-per-seed quota (T1 2, T2 2, T3 3, T5 2, T6 4).

## 8. Deliberately not modelled

- Free-text prose generated by an LLM (O6).
- Permissions or access control.
- Multi-turn context.
- Additional sources.
- Defect intensity grids (Stage 2).

Fields that would serve only those are omitted.
