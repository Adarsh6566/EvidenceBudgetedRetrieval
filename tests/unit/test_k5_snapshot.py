"""K5 tests: clean snapshot assembly (ebr.corpus.snapshot).

  T-I1    Reproducibility: the snapshot bytes are identical across runs, directories and hash randomisation.
  T-I5    Snapshot identity (Reg C-2): ``snapshot_id`` recomputes from ``documents.jsonl``, ``chunks.jsonl`` and the key.
  INV-R2  Every EU lies fully inside exactly one chunk; the chunk map lists each EU once.
  INV-R6  Public files contain only whitelisted fields and opaque IDs.
  INV-R7  PARTIAL: only the part that K5 renders (current policy values of policy entities on a docs policy page) is checked.
          Authoritative presence for api_behaviour facts (api_specs) and ownership facts (db) is not implemented.
  T-I19   Failures are structured; an existing output of different content is never overwritten.

The reference model re-derives the page text from the contract with ``hashlib`` only (no import of ebr.common.rng).
"""

import hashlib
import json
import os
import re
import subprocess
import sys

import pytest

from ebr.common import canonical
from ebr.corpus import snapshot as S
from ebr.render import plan as P
from ebr.world import generate as g
from ebr.world import schema as s

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SEED = 1001


def load(name):
    with open(os.path.join(REPO, "tests", "fixtures", name), encoding="utf-8") as handle:
        return json.load(handle)


def make(seed=SEED, pool=None):
    world = g.generate_world(load("toy_config.json"), seed)
    parsed = P.parse_pool(pool if pool is not None else load("toy_pool.json"))
    return world, parsed, S.build_clean_snapshot(world, parsed, world_seed=seed)


# --------------------------------------------------------------------------- independent reference


class Ref:
    def __init__(self, seed, key):
        self.state = hashlib.sha256(b"ebr-rng-v1\x00" + str(seed).encode() + b"\x00" + key.encode("utf-8")).digest()
        self.block, self.buffer = 0, []

    def u64(self):
        if not self.buffer:
            digest = hashlib.sha256(self.state + self.block.to_bytes(8, "big")).digest()
            self.block += 1
            self.buffer = [int.from_bytes(digest[8 * i : 8 * i + 8], "big") for i in range(4)]
        return self.buffer.pop(0)

    def below(self, n):
        limit = (2**64 // n) * n
        while True:
            word = self.u64()
            if word < limit:
                return word % n


HOSTS = {("service", "tier"): "svc-page", ("service", "region"): "svc-page", ("team", "oncall_rotation"): "team-page",
         ("policy", "subject_service"): "policy-page", ("policy", "value_days"): "policy-page", ("policy", "effective_date"): "policy-page"}
TITLES = {"svc-page": "Service {name}", "team-page": "Team {name}", "policy-page": "Policy {name}"}
ETYPE_OF_CLASS = {"svc-page": "service", "team-page": "team", "policy-page": "policy"}


def expected_pages(world, pool_json, seed):
    """{doc_key: text}, derived from the contract text and the K4 world with hashlib only."""
    name = {e.entity_id: e.name for e in world.entities}
    etype = {e.entity_id: e.etype for e in world.entities}
    pages = {}
    for cls in ("svc-page", "team-page", "policy-page"):
        for entity in world.entities:
            if entity.etype != ETYPE_OF_CLASS[cls]:
                continue
            facts = [f for f in world.facts if f.subject == entity.entity_id and f.valid_to is None
                     and f.canonical_source == "docs" and (entity.etype, f.attribute) in HOSTS]
            if not facts:
                continue
            doc_key = f"docs:{cls}:{entity.entity_id.split(':', 1)[1]}"
            ref = Ref(seed, f"render/doc/{doc_key}")
            order = list(facts)
            for i in range(len(order) - 1, 0, -1):
                j = ref.below(i + 1)
                order[i], order[j] = order[j], order[i]
            lines = ["# " + TITLES[cls].format(name=entity.name), "Last updated: " + max(f.valid_from for f in facts)]
            for fact in order:
                frames = pool_json["frames"][f"{entity.etype}.{fact.attribute}"]
                frame = frames[ref.below(len(frames))]
                value = name[fact.value.v] if fact.value.t == "entity" else str(fact.value.v)
                lines.append("- " + frame.format(subject=entity.name, value=value))
            pages[doc_key] = "\n\n".join(lines) + "\n"
    return pages


@pytest.mark.vp("T-I1")
def test_T_I1_page_text_equals_an_independent_derivation_from_the_contract_for_several_seeds():
    for seed in (1001, 1002, 77):
        world, _, snap = make(seed)
        assert {d.document.doc_key: d.text for d in snap.documents} == expected_pages(world, load("toy_pool.json"), seed)


# --------------------------------------------------------------------------- T-I1 reproducibility


@pytest.mark.vp("T-I1")
def test_T_I1_two_builds_give_identical_bytes_for_every_file_and_the_same_identity():
    first, second = make()[2], make()[2]
    assert first.files == second.files
    assert (first.snapshot_content, first.snapshot_hash, first.snapshot_id) == (second.snapshot_content, second.snapshot_hash, second.snapshot_id)


@pytest.mark.vp("T-I1")
def test_T_I1_files_written_to_separate_directories_are_byte_identical(tmp_path):
    snap = make()[2]
    written = []
    for name in ("a", "b"):
        written.append(S.write_snapshot(snap, public_root=str(tmp_path / name / "public"), hidden_root=str(tmp_path / name / "hidden")))
    for file_name in snap.files:
        a, b = open(written[0][file_name], "rb").read(), open(written[1][file_name], "rb").read()
        assert a == b == snap.files[file_name]
    assert os.path.basename(os.path.dirname(written[0]["documents.jsonl"])) == snap.snapshot_id
    assert sorted(os.listdir(os.path.dirname(written[0]["documents.jsonl"]))) == ["chunks.jsonl", "documents.jsonl"]  # no policy.md here
    assert sorted(os.listdir(tmp_path / "a" / "hidden")) == ["chunk_map_clean.jsonl", "eu_sidecar_clean.jsonl"]


@pytest.mark.vp("T-I1")
def test_T_I1_snapshot_bytes_do_not_depend_on_hash_randomisation():
    script = (
        "import sys, json, hashlib; sys.path.insert(0, sys.argv[1]);"
        "from ebr.world import generate as g; from ebr.render import plan as P; from ebr.corpus import snapshot as S;"
        "w = g.generate_world(json.load(open(sys.argv[2], encoding='utf-8')), 1001);"
        "p = P.parse_pool(json.load(open(sys.argv[3], encoding='utf-8')));"
        "s = S.build_clean_snapshot(w, p, world_seed=1001);"
        "print(s.snapshot_id, hashlib.sha256(b''.join(s.files[k] for k in sorted(s.files))).hexdigest())"
    )
    seen = set()
    for hash_seed in ("0", "1", "random"):
        run = subprocess.run(
            [sys.executable, "-c", script, os.path.join(REPO, "code"), os.path.join(REPO, "tests", "fixtures", "toy_config.json"),
             os.path.join(REPO, "tests", "fixtures", "toy_pool.json")],
            capture_output=True, text=True, check=True, env={**os.environ, "PYTHONHASHSEED": hash_seed, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        seen.add(run.stdout.strip())
    snap = make()[2]
    assert seen == {f"{snap.snapshot_id} {hashlib.sha256(b''.join(snap.files[k] for k in sorted(snap.files))).hexdigest()}"}


@pytest.mark.vp("T-I1")
def test_T_I1_a_different_seed_gives_a_different_snapshot_and_id():
    ids_ = {make(seed)[2].snapshot_id for seed in (1001, 1002, 1003)}
    assert len(ids_) == 3


# --------------------------------------------------------------------------- T-I5 identity


@pytest.mark.vp("T-I5")
def test_T_I5_snapshot_id_recomputes_from_the_two_public_files_and_the_key():
    snap = make()[2]
    docs, chunks = snap.files["documents.jsonl"], snap.files["chunks.jsonl"]
    expected_content = (
        '{"files":[{"path":"chunks.jsonl","sha256":"' + hashlib.sha256(chunks).hexdigest()
        + '"},{"path":"documents.jsonl","sha256":"' + hashlib.sha256(docs).hexdigest() + '"}],"snapshot_key":"clean"}'
    )
    assert snap.snapshot_content == expected_content
    assert snap.snapshot_hash == hashlib.sha256(expected_content.encode("utf-8")).hexdigest()
    assert snap.snapshot_id == snap.snapshot_hash[:16] and re.fullmatch(r"[0-9a-f]{16}", snap.snapshot_id)


@pytest.mark.vp("T-I5")
def test_T_I5_identity_depends_only_on_the_key_and_the_two_public_files():
    snap = make()[2]
    docs, chunks = snap.files["documents.jsonl"], snap.files["chunks.jsonl"]
    base = S.snapshot_identity("clean", docs, chunks)
    assert base == (snap.snapshot_content, snap.snapshot_hash, snap.snapshot_id)
    assert S.snapshot_identity("C_missing@s11", docs, chunks)[2] != base[2]  # same bytes, different key, different ID
    assert S.snapshot_identity("clean", docs + b" ", chunks)[2] != base[2]
    assert S.snapshot_identity("clean", docs, chunks + b" ")[2] != base[2]
    # the hidden sidecar and chunk map are not inputs: dropping them does not change the identity
    assert S.snapshot_identity("clean", snap.files["documents.jsonl"], snap.files["chunks.jsonl"]) == base


@pytest.mark.vp("T-I5")
@pytest.mark.parametrize("key", ["", None, 5])
def test_T_I5_snapshot_key_must_be_a_non_empty_string(key):
    with pytest.raises(S.SnapshotError) as info:
        S.snapshot_identity(key, b"", b"")
    assert info.value.code == "SNAPSHOT_KEY"


# --------------------------------------------------------------------------- INV-R2 and sidecar


@pytest.mark.vp("INV-R2")
def test_INV_R2_every_eu_is_in_exactly_one_chunk_and_the_chunk_map_lists_each_eu_once():
    world, _, snap = make()
    chunk_map = canonical.canonical_jsonl_loads(snap.files["chunk_map_clean.jsonl"])
    listed = [eu for row in chunk_map for eu in row["eu_ids"]]
    assert sorted(listed) == sorted(u.eu_id for u in snap.eus) and len(listed) == len(set(listed))
    docs = {d.document.doc_key: d for d in snap.documents}
    by_unit = {u.eu_id: u for u in snap.eus}
    for row in chunk_map:
        for eu_id in row["eu_ids"]:
            unit = by_unit[eu_id]
            assert unit.doc_key == row["doc_key"] and row["char_start"] <= unit.char_start and unit.char_end <= row["char_end"]
        assert docs[row["doc_key"]].text[row["char_start"] : row["char_end"]] == next(
            c["text"] for c in snap.chunks if c["chunk_id"] == row["chunk_id"])
    ordinals = {}
    for row in sorted(chunk_map, key=lambda r: (r["doc_key"], r["ordinal"])):
        ordinals.setdefault(row["doc_key"], []).append(row["ordinal"])
    assert all(v == list(range(len(v))) for v in ordinals.values())


@pytest.mark.vp("INV-R2")
def test_INV_R2_the_sidecar_round_trips_through_k2_and_validates_against_the_world():
    world, _, snap = make()
    rows = canonical.canonical_jsonl_loads(snap.files["eu_sidecar_clean.jsonl"])
    units = [s.EvidenceUnit.from_dict(r) for r in rows]
    assert sorted(units, key=lambda u: u.eu_id) == sorted(snap.eus, key=lambda u: u.eu_id)
    s.validate_evidence_units(units, list(world.facts))
    assert [r["eu_id"] for r in rows] == sorted(r["eu_id"] for r in rows)  # primary-key order


@pytest.mark.vp("INV-R2")
def test_INV_R2_chunk_ids_are_the_salted_k1_ids_of_doc_id_ordinal_and_chunk_text():
    from ebr.common import ids

    world, _, snap = make()
    for row in canonical.canonical_jsonl_loads(snap.files["chunk_map_clean.jsonl"]):
        chunk = next(c for c in snap.chunks if c["chunk_id"] == row["chunk_id"])
        assert chunk["chunk_id"] == ids.chunk_id(world.id_salt, chunk["doc_id"], row["ordinal"], hashlib.sha256(chunk["text"].encode("utf-8")).hexdigest())
        assert chunk["header"].endswith(" | Last updated: " + next(d.document.visible_date for d in snap.documents if d.doc_id == chunk["doc_id"]))


# --------------------------------------------------------------------------- INV-R6


@pytest.mark.vp("INV-R6")
def test_INV_R6_public_files_have_exactly_the_whitelisted_fields_and_opaque_ids():
    snap = make()[2]
    docs = canonical.canonical_jsonl_loads(snap.files["documents.jsonl"])
    chunks = canonical.canonical_jsonl_loads(snap.files["chunks.jsonl"])
    assert docs and chunks
    assert all(sorted(r) == sorted(["doc_id", "source", "title", "visible_date", "text"]) for r in docs)
    assert all(sorted(r) == sorted(["chunk_id", "doc_id", "source", "header", "text"]) for r in chunks)
    assert all(re.fullmatch(r"d_[0-9a-f]{12}", r["doc_id"]) for r in docs)
    assert all(re.fullmatch(r"c_[0-9a-f]{12}", r["chunk_id"]) and re.fullmatch(r"d_[0-9a-f]{12}", r["doc_id"]) for r in chunks)
    blob = (snap.files["documents.jsonl"] + snap.files["chunks.jsonl"]).decode("utf-8")
    assert not re.search(r"F\d{4}", blob) and "eu:" not in blob
    for hidden_word in ("clean", "snapshot_key", "base_qid"):
        assert hidden_word not in json.dumps([{k: v for k, v in r.items() if k in ("doc_id", "chunk_id")} for r in docs + chunks])


@pytest.mark.vp("INV-R6")
def test_INV_R6_a_leak_or_an_extra_field_in_the_public_files_is_detected():
    snap = make()[2]
    docs = canonical.canonical_jsonl_loads(snap.files["documents.jsonl"])
    chunks_bytes = snap.files["chunks.jsonl"]
    for mutate in (
        lambda r: {**r, "role": "current"},  # extra field
        lambda r: {**r, "text": r["text"] + " see F0042"},  # fact id in text
        lambda r: {**r, "title": "eu:F0001:docs:0"},  # EU id in a field
        lambda r: {**r, "doc_id": "doc_0123456789ab"},  # not an opaque ID
        lambda r: {k: v for k, v in r.items() if k != "title"},  # missing field
    ):
        bad = canonical.canonical_jsonl_bytes([mutate(docs[0])] + docs[1:], "doc_id")
        with pytest.raises(S.SnapshotError) as info:
            S.check_public_files(bad, chunks_bytes)
        assert info.value.code == "INV-R6"
    chunks = canonical.canonical_jsonl_loads(chunks_bytes)
    bad_chunk = canonical.canonical_jsonl_bytes([{**chunks[0], "chunk_id": "c_zz"}] + chunks[1:], "chunk_id")
    with pytest.raises(S.SnapshotError):
        S.check_public_files(snap.files["documents.jsonl"], bad_chunk)
    S.check_public_files(snap.files["documents.jsonl"], chunks_bytes)  # the real files pass


# --------------------------------------------------------------------------- INV-R7 (partial) and accounting


@pytest.mark.vp("INV-R7")
def test_INV_R7_partial_current_policy_values_of_policy_entities_are_stated_on_their_docs_policy_page():
    world, _, snap = make()
    eu_by_fact = {u.fact_id: u for u in snap.eus}
    page_of = {d.document.doc_key: d for d in snap.documents}
    checked = 0
    for fact in world.facts:
        if fact.attribute == "value_days" and fact.valid_to is None:
            assert fact.authority_class == "policy" and fact.canonical_source == "docs"
            unit = eu_by_fact[fact.fact_id]
            assert unit.source == "docs" and unit.doc_key.startswith("docs:policy-page:")
            assert str(fact.value.v) in page_of[unit.doc_key].text[unit.char_start : unit.char_end]
            checked += 1
    assert checked == load("toy_config.json")["world"]["entity_counts"]["policy"]


@pytest.mark.vp("INV-R7")
def test_INV_R7_partial_the_parts_that_are_not_rendered_are_reported_not_hidden():
    world, _, snap = make()
    not_rendered = {n.fact_id: n.reason for n in snap.not_rendered}
    by_id = {f.fact_id: f for f in world.facts}
    for fact in world.facts:
        if fact.valid_to is None and fact.authority_class == "api_behaviour":
            assert "api_specs" in not_rendered[fact.fact_id]  # authoritative presence needs the api_specs renderer
        if fact.valid_to is None and fact.canonical_source == "db":
            assert "'db'" in not_rendered[fact.fact_id]  # ownership rows need OD-12 and a table layout
    assert any(by_id[i].attribute == "lead" for i in not_rendered)  # leads (OD-12) are never stated
    assert all(by_id[u.fact_id].valid_to is None for u in snap.eus)


# --------------------------------------------------------------------------- property over seeds


@pytest.mark.vp("INV-R2")
def test_INV_R2_the_contract_holds_for_many_seeds_and_every_page_chunks_cleanly():
    chunk_counts = set()
    for seed in range(4000, 4030):
        _, _, snap = make(seed)
        chunk_map = canonical.canonical_jsonl_loads(snap.files["chunk_map_clean.jsonl"])
        assert sorted(eu for r in chunk_map for eu in r["eu_ids"]) == sorted(u.eu_id for u in snap.eus)
        chunk_counts.add(len(snap.chunks))
    assert chunk_counts  # builds succeeded for every seed


# --------------------------------------------------------------------------- failure behaviour


@pytest.mark.vp("T-I19")
def test_T_I19_a_pool_missing_a_hosted_attribute_fails_before_any_output():
    bad = load("toy_pool.json")
    del bad["frames"]["policy.value_days"]
    with pytest.raises(s.SchemaError) as info:
        P.parse_pool(bad)
    assert info.value.record_type == "Pool.frames" or info.value.record_type == "Pool"


@pytest.mark.vp("T-I19")
def test_T_I19_an_existing_output_with_different_content_is_never_overwritten(tmp_path):
    snap_a, snap_b = make(1001)[2], make(1002)[2]
    roots = dict(public_root=str(tmp_path / "public"), hidden_root=str(tmp_path / "hidden"))
    paths = S.write_snapshot(snap_a, **roots)
    S.write_snapshot(snap_a, **roots)  # identical content: accepted
    hidden_bytes = open(paths["eu_sidecar_clean.jsonl"], "rb").read()
    clash = S.Snapshot(snap_b.snapshot_key, snap_b.documents, snap_b.eus, snap_b.chunks, snap_b.not_rendered,
                       {**snap_b.files, "documents.jsonl": snap_a.files["documents.jsonl"]}, snap_a.snapshot_content,
                       snap_a.snapshot_hash, snap_a.snapshot_id)
    with pytest.raises(S.SnapshotError) as info:
        S.write_snapshot(clash, **roots)
    assert info.value.code == "OUTPUT_EXISTS"
    assert open(paths["eu_sidecar_clean.jsonl"], "rb").read() == hidden_bytes  # nothing was changed


@pytest.mark.vp("T-I19")
def test_T_I19_the_snapshot_never_contains_unsupported_content_and_policy_md_is_not_produced():
    snap = make()[2]
    assert sorted(snap.files) == ["chunk_map_clean.jsonl", "chunks.jsonl", "documents.jsonl", "eu_sidecar_clean.jsonl"]
    sources = {u.source for u in snap.eus}
    assert sources == {"docs"} and {u.unit_kind for u in snap.eus} == {"text"} and {u.statement_kind for u in snap.eus} == {"fact"}
    assert {u.role for u in snap.eus} == {"current"} and {u.origin for u in snap.eus} == {"clean"}
    assert not any(k.startswith(("questions", "gold", "defect", "policy")) for k in snap.files)


@pytest.mark.vp("INV-R2")
def test_INV_R2_pages_that_need_several_chunks_map_every_eu_to_exactly_one_of_them():
    world = g.generate_world(load("toy_config.json"), SEED)
    pool = P.parse_pool(load("toy_pool.json"))
    snap = S.build_clean_snapshot(world, pool, world_seed=SEED, max_tokens=16)
    assert len(snap.chunks) > len(snap.documents)  # pages now split
    rows = canonical.canonical_jsonl_loads(snap.files["chunk_map_clean.jsonl"])
    by_unit = {u.eu_id: u for u in snap.eus}
    assert sorted(eu for r in rows for eu in r["eu_ids"]) == sorted(by_unit)
    per_doc = {}
    for r in rows:
        per_doc.setdefault(r["doc_key"], []).append(r)
    for doc_key, doc_rows in per_doc.items():
        doc_rows.sort(key=lambda r: r["ordinal"])
        assert [r["ordinal"] for r in doc_rows] == list(range(len(doc_rows)))
        assert all(a["char_end"] < b["char_start"] for a, b in zip(doc_rows, doc_rows[1:]))
        for r in doc_rows:
            for eu_id in r["eu_ids"]:
                unit = by_unit[eu_id]
                assert r["char_start"] <= unit.char_start and unit.char_end <= r["char_end"] and unit.doc_key == doc_key
    chunk_text_by_id = {c["chunk_id"]: c["text"] for c in snap.chunks}
    assert all(len(chunk_text_by_id[r["chunk_id"]].split()) <= 16 for r in rows)
    assert snap.snapshot_id != make()[2].snapshot_id  # different chunking, different chunks.jsonl, different identity


@pytest.mark.vp("INV-R5")
def test_INV_R5_building_a_snapshot_with_a_leaky_wording_pool_fails_instead_of_writing_it():
    from ebr.render import text as T

    world = g.generate_world(load("toy_config.json"), SEED)
    tier = next(f for f in world.facts if f.attribute == "tier" and f.valid_to is None)
    leaky = load("toy_pool.json")
    leaky["frames"]["service.region"] = ["{subject} runs in the {value} region next to " + str(tier.value.v) + "."]
    with pytest.raises(T.RenderError) as info:
        S.build_clean_snapshot(world, P.parse_pool(leaky), world_seed=SEED)
    assert info.value.code == "INV-R5"


@pytest.mark.vp("INV-R6")
def test_INV_R6_building_a_snapshot_with_an_internal_id_in_a_title_fails_in_the_public_check():
    leaky = load("toy_pool.json")
    leaky["titles"]["svc_page"] = "Service {name} F0042"
    world = g.generate_world(load("toy_config.json"), SEED)
    with pytest.raises(S.SnapshotError) as info:
        S.build_clean_snapshot(world, P.parse_pool(leaky), world_seed=SEED)
    assert info.value.code == "INV-R6"
