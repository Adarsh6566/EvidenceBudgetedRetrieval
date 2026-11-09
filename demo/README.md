# K1–K6 demonstration

A small, deterministic run of the code that exists so far: toy world (K4) → clean evidence rendering and snapshot (K5) →
gold answers for a few hand-written questions (K6), using the K1 utilities throughout. It adds no research functionality;
question generation (K7) does not exist yet, so the six questions are written in `run_demo.py`.

## Setup

Python 3.11 or later, standard library only. The tests need pytest.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install pytest     # Windows; use .venv/bin/python on Linux or macOS
```

## Run (from the repository root)

```bash
.venv/Scripts/python demo/run_demo.py
```

The script uses the fixtures `tests/fixtures/toy_config.json` and `tests/fixtures/toy_pool.json` and world seed 1001. It can be
re-run: files that already exist with identical content are left alone, and it stops if one differs.

## Output: `data/demo/toy_k1_k6/` (ignored by Git)

| Path | Content |
|---|---|
| `world/world.json`, `world/id_salt.hex` | The toy world (entities and facts) and its ID salt |
| `public/<snapshot_id>/documents.jsonl`, `chunks.jsonl` | The public corpus: what a retrieval system may see |
| `hidden/eu_sidecar_clean.jsonl` | Evidence units with spans, roles and the fact each one states |
| `hidden/chunk_map_clean.jsonl` | Which evidence units each chunk contains |
| `hidden/gold_queries.json` | The six hand-written questions plus one T7 |
| `hidden/gold_clean.jsonl` | The validated gold records |
| `summary.json` | Counts and the snapshot ID |

## What the questions show

| ID | Type | Expected gold |
|---|---|---|
| q001 | T1 value | answer: the region of `tracking-svc` |
| q002 | T1 date | answer: a policy's effective date |
| q003 | T1 entity | answer: the service a policy applies to |
| q004 | T4 | answer: the current value of a fact with two earlier values |
| q005 | T2 | answer: two hops, both stated in the corpus |
| q006 | T3 | abstain: the first hop is not stated in any rendered source |
| q007 | T7 | abstain: the world never defines the attribute |

Only `docs` pages for team, service and policy facts are rendered so far, so most multi-hop paths abstain. That is expected.

## Check determinism and the tests

```bash
.venv/Scripts/python -m pytest -c code/ebr/pyproject.toml -q tests
```

Run the demo twice and compare the files under `data/demo/toy_k1_k6/` byte for byte: they are identical.
