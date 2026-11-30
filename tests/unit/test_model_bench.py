"""The candidate-model benchmark (deploy/oci/model_bench.py): its fixed cases, its scoring and its verdicts, with an oracle model, a useless model and a real socket to a stub
server. No Ollama, no model, no network beyond 127.0.0.1."""

import importlib.util
import os
import re

from ebr.common import canonical
from ebr.llm import providers as PV
from ebr.llm import types as T

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
spec = importlib.util.spec_from_file_location("model_bench", os.path.join(ROOT, "deploy", "oci", "model_bench.py"))
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

CONFIG = T.ModelConfig("fake", "oracle-model", (("seed", 0),))


def oracle_analyse(request):
    question = request.field("question")
    for attribute, template in M.QUESTIONS.items():
        pattern = re.escape(template).replace(r"\{E\}", "(?P<e>.+)")
        found = re.fullmatch(pattern.replace("\\ ", " "), question)
        if found:
            return canonical.canonical_dumps({"subject": found["e"], "attribute": attribute})
    return canonical.canonical_dumps({"subject": None, "attribute": None})


def oracle_read(request):
    chunk, statements = request.field("chunk"), []
    for attribute, template, _ in M.FACTS:
        pattern = re.escape(template).replace(r"\{E\}", "(?P<e>[A-Z][a-z]+ [A-Z][a-z]+)").replace(r"\{v\}", "(?P<v>[\\w-]+)").replace("\\ ", " ")
        for m in re.finditer(pattern, chunk):
            statements.append({"subject": m["e"], "attribute": attribute, "value": m["v"], "quote": m.group(0)})
    return canonical.canonical_dumps({"statements": statements})


class Installed(PV.FakeProvider):
    def list_models(self):
        return [self.config.model_id]


def provider(read=oracle_read, analyse=oracle_analyse):
    return Installed(CONFIG, {"analyse": analyse, "read": read})


def test_the_fixed_cases_are_deterministic_and_every_expected_fact_is_stated_in_its_passage():
    first, second = M.read_cases(12), M.read_cases(12)
    assert first == second and M.analyse_cases(12) == M.analyse_cases(12)
    for _, text, expected in first:
        assert len(expected) == 3
        for subject, attribute, value in expected:
            template = next(t for a, t, _ in M.FACTS if a == attribute)
            assert any(sentence in text for sentence in [template.format(E=subject, v=value)])  # the value is written exactly as the engine will have to quote it
    assert len({c[0] for c in M.read_cases(12)}) == 12 and len({q for q, _, _ in M.analyse_cases(12)}) > 6


def test_an_oracle_scores_perfectly_and_meets_every_proposed_threshold():
    result = M.run_model(provider(), M.read_cases(12), M.analyse_cases(12), log=lambda line: None)
    assert result["read_recall"] == 1.0 and result["read_precision"] == 1.0 and result["analyse_accuracy"] == 1.0 and result["clean_calls"] >= 0.95
    assert all(M.verdict(result, M.PROPOSED).values())
    assert result["question_estimate_seconds"]["p95"] >= result["analyse_seconds"]["p95"]


def test_a_useless_model_and_a_distracted_model_are_told_apart_and_fail_the_proposed_thresholds():
    useless = provider(read=lambda r: "this is not json", analyse=lambda r: canonical.canonical_dumps({"subject": None, "attribute": None}))
    result = M.run_model(useless, M.read_cases(6), M.analyse_cases(6), log=lambda line: None)
    assert result["read_recall"] == 0.0 and result["analyse_accuracy"] == 0.0 and result["clean_calls"] < 0.95 and not all(M.verdict(result, M.PROPOSED).values())

    def distracted_read(request):  # attributes the distractor entity's fact to the passage's heading entity: the failure the corpus is built to expose
        chunk = request.field("chunk")
        heading = chunk.split("\n", 1)[0].lstrip("# ").strip()
        statements = []
        for m in re.finditer(r"[^.\n]+\.", chunk):
            sentence = m.group(0).strip()
            for attribute, template, _ in M.FACTS:
                pattern = re.escape(template).replace(r"\{E\}", "(?P<e>[A-Z][a-z]+ [A-Z][a-z]+)").replace(r"\{v\}", "(?P<v>[\\w-]+)").replace("\\ ", " ")
                found = re.fullmatch(pattern, sentence)
                if found:
                    statements.append({"subject": heading, "attribute": attribute, "value": found["v"], "quote": sentence})
        return canonical.canonical_dumps({"statements": statements})

    wrong = M.run_model(provider(read=distracted_read), M.read_cases(12), M.analyse_cases(6), log=lambda line: None)
    # the engine's own grounding refuses a statement whose subject is not in its quote, so precision stays high: the damage shows as lost recall and counted rejections
    assert wrong["read_recall"] < M.PROPOSED["read_recall"] and wrong["clean_calls"] < 1.0 and wrong["failures"]
    assert not M.verdict(wrong, M.PROPOSED)["read_recall"]


def test_it_goes_through_the_allow_listed_transport_and_reports_a_missing_model_as_a_result_not_a_crash(capsys, tmp_path):
    import json
    import sys
    sys.path.insert(0, os.path.join(ROOT, "deploy"))
    import stub_ollama
    server = stub_ollama.StubServer("127.0.0.1", 0).start()
    try:
        out = tmp_path / "bench.json"
        code = M.main(["--model", "stub-model:latest", "--address", "127.0.0.1", "--port", str(server.port), "--reads", "2", "--analyses", "2", "--out", str(out)])
        assert code == 0
        data = json.loads(out.read_text())
        assert data["results"][0]["model"] == "stub-model:latest" and "meets_proposed_thresholds" in data["results"][0]
        assert {r for r in server.requests} <= {("GET", "/api/tags"), ("POST", "/api/chat")} and server.count("POST", "/api/chat") > 0  # only the two permitted requests
    finally:
        server.stop()
    code = M.main(["--model", "nothing-here", "--address", "127.0.0.1", "--port", "1", "--reads", "1", "--analyses", "1"])
    assert code == 1 and "ERROR" in capsys.readouterr().out  # the server cannot be reached: a result for that model, not a traceback
    import pytest
    with pytest.raises(Exception):
        M.main(["--model", "x", "--address", "8.8.8.8"])  # a public address is refused before anything is sent
