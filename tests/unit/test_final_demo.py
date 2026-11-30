"""The final demonstration script: its documents and scenario are valid, its server verification refuses old or non-fresh servers, its verdicts are
strict, and the API reports the version marker. No Ollama, no network (an in-process fake model and test client)."""

import importlib.util
import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api_support as A
from ebr.llm import providers as PV
from ebr_api import ingest as IN
from ebr_api.app import API_VERSION, PROTECTIONS, create_app

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
spec = importlib.util.spec_from_file_location("final_demo", os.path.join(ROOT, "demo", "final_demo.py"))
D = importlib.util.module_from_spec(spec)
spec.loader.exec_module(D)


class Installed(PV.FakeProvider):
    def list_models(self):
        return [self.config.model_id]


def app_client(tmp_path, provider=None):
    app = create_app(provider or Installed(A.CONFIG, {"analyse": A.analyse, "read": A.read}), db_path=str(tmp_path / "d.sqlite3"), use_environment=False,
                     allowed_hosts=("testserver", "127.0.0.1", "localhost"))
    return TestClient(app)


# --------------------------------------------------------------------------- documents and scenario


def test_every_demo_document_is_valid_and_states_facts_one_per_paragraph_naming_its_entity():
    assert len(D.DOCUMENTS) == 6 and len({title for title, _, _ in D.DOCUMENTS}) == 6
    for title, text, date in D.DOCUMENTS:
        document, chunks = IN.prepare_document(title, text, visible_date=date)
        assert chunks and document["title"] == title
        for paragraph in text.split("\n\n"):
            assert paragraph.endswith(".") and "\n" not in paragraph and len(paragraph.split()) >= 4


def test_the_scenario_covers_answers_missing_evidence_an_unrecognised_question_and_both_policies():
    expected = {s[3] for s in D.SCENARIO}
    assert {"answer", "no_evidence", "unrecognised_question"} <= expected
    assert {s[2] for s in D.SCENARIO} == {"hybrid-k3-suff", "budgeted"}
    for label, question, policy, outcome, value, document in D.SCENARIO:
        assert question.endswith("?") and (outcome != "answer" or (value and document in {t for t, _, _ in D.DOCUMENTS}))
    # the missing-evidence question names an entity that exists, and its attribute is stated only for ANOTHER entity (a real distractor)
    text = "\n".join(t for _, t, _ in D.DOCUMENTS)
    assert "Payment Gateway" in text and "request timeout of Notification Hub" in text and "request timeout of Payment Gateway" not in text


def test_the_known_limitation_step_is_declared_and_is_a_real_answerable_question():
    labels = {s[0] for s in D.SCENARIO}
    assert D.KNOWN_LIMITATIONS <= labels
    limitation = next(s for s in D.SCENARIO if s[0] in D.KNOWN_LIMITATIONS)
    assert limitation[3] == "answer" and "team lead of Platform Reliability" in " ".join(t for _, t, _ in D.DOCUMENTS)


def test_the_scripted_questions_never_contain_internal_terms():
    for _, question, *_ in D.SCENARIO:
        assert not any(word in question.lower() for word in ("gold", "chunk", "sidecar"))


# --------------------------------------------------------------------------- server verification


def test_a_current_hardened_fresh_server_passes_verification_and_reports_its_version(tmp_path):
    client = app_client(tmp_path)
    health = client.get("/health").json()
    assert health["api_version"] == API_VERSION == "0.3.0" and health["protections"] == list(PROTECTIONS)
    assert D.verify_server(client, health) == []


def test_an_old_server_without_the_version_marker_or_guards_is_refused(tmp_path):
    old = FastAPI()

    @old.get("/health")
    def health():
        return {"status": "ok", "provider_enabled": True, "model_installed": True, "documents": 0, "queries": 0}
    client = TestClient(old)
    problems = D.verify_server(client, client.get("/health").json())
    text = " ".join(problems)
    assert "api_version" in text and "Host" in text and "Origin" in text


def test_a_server_that_is_not_fresh_or_has_no_model_is_refused(tmp_path):
    client = app_client(tmp_path)
    A.ingest(client, "Orion Gateway", A.ORION)
    assert any("not fresh" in p for p in D.verify_server(client, client.get("/health").json()))
    assert D.verify_server(client, client.get("/health").json(), expect_fresh=False) == []
    bare = app_client(tmp_path / "x" if False else tmp_path, provider=PV.FakeProvider(A.CONFIG, {}))  # no list_models: the model cannot be confirmed
    assert any("not installed" in p for p in D.verify_server(bare, bare.get("/health").json()))
    disabled = TestClient(create_app(None, db_path=str(tmp_path / "n.sqlite3"), use_environment=False, allowed_hosts=("testserver",)))
    assert any("no language model" in p for p in D.verify_server(disabled, disabled.get("/health").json()))


# --------------------------------------------------------------------------- verdicts


def response(**over):
    base = {"response_type": "answer", "values": ["eu-west-1"], "answer_text": "s", "abstention": None, "warnings": [],
            "citations": [{"title": "Payments Platform Service Catalog", "quote_verified": True}],
            "failures": {"counts": {"parse_error": 0, "provider_error": 0, "grounding_error": 0, "empty_response": 0}, "calls": []}}
    base.update(over)
    return base


def test_the_verdicts_are_strict_about_value_citation_category_and_failures():
    doc = "Payments Platform Service Catalog"
    assert D.check(response(), "answer", "eu-west-1", doc) == []
    assert D.check(response(values=["us-east-2"]), "answer", "eu-west-1", doc)
    assert D.check(response(citations=[]), "answer", "eu-west-1", doc)
    assert D.check(response(citations=[{"title": doc, "quote_verified": False}]), "answer", "eu-west-1", doc)
    assert D.check(response(citations=[{"title": "Other", "quote_verified": True}]), "answer", "eu-west-1", doc)
    failed = {"parse_error": 1, "provider_error": 0, "grounding_error": 0, "empty_response": 0}
    assert D.check(response(failures={"counts": failed, "calls": []}), "answer", "eu-west-1", doc)  # a failure during the run is never a PASS
    abstain = response(response_type="abstain", values=[], answer_text=None, citations=[], abstention={"category": "no_evidence", "evidence_based": True, "reason": "r"})
    assert D.check(abstain, "no_evidence", None, None) == []
    assert D.check(abstain, "unrecognised_question", None, None)
    assert D.check(abstain, "answer", "x", doc)
    model_failure = response(response_type="abstain", values=[], citations=[], abstention={"category": "model_failure", "evidence_based": False, "reason": "r"})
    assert D.check(model_failure, "no_evidence", None, None)  # a model failure can never stand in for an evidence-based abstention


@pytest.mark.parametrize("policy", ["hybrid-k3-suff", "budgeted"])
def test_the_scenario_runs_end_to_end_against_the_api_with_a_fake_model_without_crashing(tmp_path, policy):
    client = app_client(tmp_path)
    for title, text, date in D.DOCUMENTS[:1]:
        assert client.post("/documents", json={"title": title, "text": text, "visible_date": date}).status_code == 201
    body = client.post("/query", json={"question": "What is the deployment region of Orion Gateway?", "policy": policy}).json()
    assert body["policy"] == policy and body["response_type"] in ("answer", "abstain")
