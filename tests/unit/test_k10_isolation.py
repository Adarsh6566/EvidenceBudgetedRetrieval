"""K10 tests, isolation: no policy can see gold answers, the evidence sidecar, the chunk-to-evidence map or an oracle annotation.

Four independent lines of evidence:

1. Static: the systems modules name no gold / sidecar / map / oracle identifier and import nothing that could carry them.
2. Interface: a policy's only run-time input is the question string; constructors take the index, reader and analyser.
3. Dynamic: policies run against an object that exposes nothing but ``search`` / ``chunk`` / ``chunks``; the runner hands every
   policy the identical query string; changing the gold of every case changes no policy output.
4. Reconstruction: every logged decision of the experiment is reproduced exactly by systems rebuilt from PUBLIC data alone (the
   public chunk records, the corpus wording file and the lexicon file), with no world, gold or sidecar object in sight.

  T-L1  static import isolation.   T-L2  the public inputs carry no internal identifiers.
  K10-SCOPE  the rest (see test_k10_systems.py for why this scope id exists).
"""

import ast
import dataclasses
import glob
import inspect
import os
import re

import pytest

import k10_support as K
from ebr.experiment import runner as R
from ebr.gold import compute as G
from ebr.systems import index as IX
from ebr.systems import policies as POL

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SYSTEM_FILES = sorted(glob.glob(os.path.join(REPO, "code", "ebr", "systems", "*.py"))) + [os.path.join(REPO, "code", "ebr", "questions", "bm25_min.py")]
FORBIDDEN = ("gold", "sidecar", "chunk_map", "hidden", "required_evidence", "eu_id", "eu_ids", "snapshot", "assignment", "oracle", "queryspec",
             "base_qid", "fact_id", "statement_ref", "asserted", "world", "path", "anchor", "reserved")


def identifiers(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            out.append(node.id)
        elif isinstance(node, ast.Attribute):
            out.append(node.attr)
        elif isinstance(node, ast.arg):
            out.append(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            out.append(node.name)
        elif isinstance(node, ast.keyword) and node.arg:
            out.append(node.arg)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            out.extend(a.name for a in node.names)
            if isinstance(node, ast.ImportFrom) and node.module:
                out.append(node.module)
    return out


# --------------------------------------------------------------------------- 1. static


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_no_systems_identifier_names_gold_the_sidecar_the_chunk_map_or_an_oracle_annotation():
    assert len(SYSTEM_FILES) == 4
    for path in SYSTEM_FILES:
        for name in identifiers(path):
            lowered = name.lower()
            assert not any(word in lowered for word in FORBIDDEN), (os.path.basename(path), name)


@pytest.mark.vp("T-L1")
def test_T_L1_systems_import_only_the_standard_library_and_the_retrieval_modules():
    allowed_prefixes = ("ebr.systems", "ebr.questions.bm25_min", "ebr.questions")
    stdlib = {"__future__", "hashlib", "re", "math", "dataclasses", "fractions", "typing"}
    for path in SYSTEM_FILES:
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            modules = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            for module in modules:
                assert module.split(".")[0] in stdlib or module.startswith(allowed_prefixes), (os.path.basename(path), module)
        if not path.endswith("bm25_min.py"):
            imported = [m for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for m in [node.module or ""]]
            assert "ebr.questions.generate" not in imported and "ebr.questions.render" not in imported


# --------------------------------------------------------------------------- 2. interface


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_a_policys_only_run_time_input_is_the_question_string():
    for cls in (POL.BM25Policy, POL.HybridPolicy, POL.SufficiencySingleShot, POL.BudgetedPolicy):
        run = inspect.signature(cls.run)
        assert list(run.parameters) == ["self", "query"] and run.parameters["query"].annotation in (str, "str")
        init = list(inspect.signature(cls.__init__).parameters)
        assert init[:4] == ["self", "index", "reader", "analyzer"] and len(init) == 5  # the fifth is k or the schedule
    assert list(inspect.signature(POL.QueryAnalyzer.analyse).parameters) == ["self", "query"]
    assert list(inspect.signature(POL.QueryAnalyzer.__init__).parameters) == ["self", "lexicon", "subjects"]
    assert list(inspect.signature(R.build_systems).parameters) == ["chunks", "frames", "lexicon", "names"]  # public data in, systems out


class Guarded:
    """Exposes the index API a policy may use and nothing else; any other attribute access fails the test."""

    allowed = ("search", "chunk", "chunks")

    def __init__(self, index):
        object.__setattr__(self, "_index", index)
        object.__setattr__(self, "touched", set())

    def __getattr__(self, name):
        if name not in self.allowed:
            raise AssertionError(f"a policy reached for index.{name}")
        self.touched.add(name)
        return getattr(self._index, name)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_policies_use_only_search_chunk_and_chunks_of_the_index():
    pop = K.population()
    frames = {k: list(v) for k, v in pop.pool.frames.items()}
    real = IX.Index(pop.clean.chunks)
    guarded = Guarded(real)
    reader = POL.Reader(frames)
    analyzer = POL.QueryAnalyzer(K.lexicon(), POL.corpus_subjects(guarded, reader))
    policies = [POL.BM25Policy(guarded, reader, analyzer, 3), POL.HybridPolicy(guarded, reader, analyzer, 3), POL.SufficiencySingleShot(guarded, reader, analyzer, 7),
                POL.BudgetedPolicy(guarded, reader, analyzer, (1, 3, 7))]
    for case in [c for c in pop.cases if c.condition == "clean"][:12]:
        for policy in policies:
            twin = type(policy)(real, reader, analyzer, (1, 3, 7) if isinstance(policy, POL.BudgetedPolicy) else policy.k)
            assert policy.run(case.query) == twin.run(case.query)
    assert guarded.touched == {"search", "chunk", "chunks"}
    assert all(sorted(c) == ["chunk_id", "doc_id", "header", "source", "text"] for c in real.chunks)  # the index holds public fields only


# --------------------------------------------------------------------------- 3. dynamic


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_the_runner_hands_every_policy_the_identical_query_string_and_nothing_else(monkeypatch):
    pop = K.population()
    calls = []
    original = R.build_systems

    class Spy:
        def __init__(self, inner):
            self.inner = inner
            self.name = inner.name
            self.index = inner.index  # the runner reads the index hash for the manifest

        def run(self, *args, **kwargs):
            calls.append((self.name, args, kwargs))
            return self.inner.run(*args, **kwargs)

    monkeypatch.setattr(R, "build_systems", lambda *a, **k: {name: Spy(p) for name, p in original(*a, **k).items()})
    small = dataclasses.replace(pop, cases=pop.cases[:9])
    R.run_experiment(small, K.lexicon())
    assert len(calls) == 45
    for case_index, case in enumerate(small.cases):
        group = calls[case_index * 5 : case_index * 5 + 5]
        assert [g[0] for g in group] == list(R.POLICY_NAMES)
        for _, args, kwargs in group:
            assert args == (case.query,) and kwargs == {} and type(args[0]) is str


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_changing_every_gold_record_changes_no_policy_output():
    pop = K.population()
    base = R.run_experiment(pop, K.lexicon())
    fake = lambda c: dataclasses.replace(c, gold=G.GoldRecord(c.gold.question_id, "clean", True, True, "answer", (("kind", "value"),), (123456,),
                                                              ((("eu:F9999:docs:0",),),), ()),
                                         gold_text="123456", paired_target=not c.paired_target, split="elsewhere", template_id="x", text_sha256="y")
    tampered = dataclasses.replace(pop, cases=tuple(fake(c) for c in pop.cases))
    other = R.run_experiment(tampered, K.lexicon())
    assert other["events"] == base["events"] and other["responses"] == base["responses"]  # what the systems saw and did
    assert other["eval"] != base["eval"]  # only the evaluator-side numbers differ


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_changing_the_hidden_evidence_maps_changes_no_policy_output():
    pop = K.population()
    base = R.run_experiment(pop, K.lexicon())
    scrambled = tuple(dataclasses.replace(c, chunk_eus={k: () for k in c.chunk_eus}, eu_text={}) for c in pop.cases)
    other = R.run_experiment(dataclasses.replace(pop, cases=scrambled), K.lexicon())
    assert other["events"] == base["events"] and other["responses"] == base["responses"]


# --------------------------------------------------------------------------- 4. reconstruction from public data only


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_every_logged_decision_is_reproduced_from_public_data_alone():
    pop, res = K.population(), K.result()
    frames = K.load("toy_pool.json")["frames"]  # the corpus wording file
    lexicon = K.load("toy_attribute_lexicon.json")  # the analyser lexicon file
    public = {key: [dict(c) for c in snap.chunks] for key, snap in pop.snapshots.items()}  # public records only, copied out
    rebuilt = {key: R.build_systems(chunks, frames, lexicon) for key, chunks in public.items()}
    by_run = {e["run_id"]: e for e in res["events"]}
    by_response = {r["run_id"]: r for r in res["responses"]}
    checked = 0
    for case in pop.cases:
        for name in R.POLICY_NAMES:
            out = rebuilt[case.snapshot_key][name].run(case.query)
            run_id = f"{case.instance_id}:{name}"
            event, response = by_run[run_id], by_response[run_id]
            assert [R._call_dict(c) for c in out.calls] == event["retrieval"] and list(out.decisions) == event["decisions"]
            assert out.query == event["query"] and {"subject": out.analysis.subject, "attribute": out.analysis.attribute} == event["analysis"]
            assert (out.response_type, list(out.final_values), out.n_ret, out.cost_proxy) == (response["response_type"], response["final_values"], response["n_ret"], response["cost_proxy"])
            checked += 1
    assert checked == len(pop.cases) * 5 == 600


@pytest.mark.vp("T-L2")
def test_T_L2_the_public_inputs_carry_no_internal_identifiers():
    pop = K.population()
    internal = re.compile(r"F\d{4}|eu:|\bq\d{3}\b|C_(missing|outdated|irrelevant|conflict)|@s\d+|\bT[1-7]\b|\bfatal\b|\bsuperseded\b|\bdistractor\b")
    for case in pop.cases:
        assert not internal.search(case.query), case.query
    for snap in pop.snapshots.values():
        for record in snap.chunks:
            for key, value in record.items():
                assert not internal.search(value), (key, value)


@pytest.mark.vp("K10-SCOPE")
def test_K10_SCOPE_missing_evidence_is_felt_through_the_corpus_not_through_any_flag():
    """The same question text is asked of the clean and the variant corpus; only the retrievable statements differ."""
    pop, res = K.population(), K.result()
    queries = {}
    for case in pop.cases:
        queries.setdefault(case.base_qid, set()).add(case.query)
    assert all(len(v) == 1 for v in queries.values())
    events = {e["run_id"]: e for e in res["events"]}
    by_qid = {}
    for case in pop.cases:
        if case.paired_target:
            by_qid.setdefault(case.base_qid, {})[case.condition] = events[f"{case.instance_id}:budgeted"]
    assert by_qid and all(set(v) == {"clean", "missing@s11", "missing@s23"} for v in by_qid.values())
    for variants in by_qid.values():
        assert variants["clean"]["decisions"][-1]["action"] == "answer" and variants["missing@s11"]["decisions"][-1]["action"] == "abstain"
        assert variants["clean"]["query"] == variants["missing@s11"]["query"] == variants["missing@s23"]["query"]
