"""API end to end with a FAKE provider: ingestion, index rebuilding, answers with citations, abstention reasons versus model failures,
traceability. No Ollama, no network, no sockets (the test client calls the app in-process)."""

import json

import pytest

import api_support as A
from ebr.common import canonical
from ebr.llm import types as T
from ebr.systems import policies as POL
from ebr_api import service as SV

ASK_REGION = "What is the deployment region of Orion Gateway?"


def loaded(tmp_path, **kwargs):
    client, fake, service = A.make_client(tmp_path, **kwargs)
    A.ingest(client, "Orion Gateway", A.ORION, visible_date="2026-11-01")
    A.ingest(client, "Quartz Ledger", A.QUARTZ, visible_date="2026-11-02")
    return client, fake, service


# --------------------------------------------------------------------------- health, ingestion, index rebuilding


def test_health_reports_the_provider_corpus_and_policies(tmp_path):
    client, _, _ = A.make_client(tmp_path)
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["provider_enabled"] is True and body["corpus_version"] == "empty"
    assert body["default_policy"] == "hybrid-k3-suff" and body["policies"] == ["hybrid-k3-suff", "budgeted"]
    assert body["model"]["model_id"] == "fake-api-model" and (body["documents"], body["chunks"], body["queries"]) == (0, 0, 0)


def test_without_a_configured_model_ingestion_works_and_queries_return_503(tmp_path):
    from fastapi.testclient import TestClient
    from ebr_api.app import create_app
    client = TestClient(create_app(None, db_path=str(tmp_path / "x.sqlite3"), use_environment=False, allowed_hosts=("testserver",)))
    health = client.get("/health").json()
    assert health["status"] == "degraded" and health["provider_enabled"] is False
    A.ingest(client, "Orion Gateway", A.ORION)
    response = client.post("/query", json={"question": ASK_REGION})
    assert response.status_code == 503 and response.json()["detail"]["code"] == "provider_disabled"


def test_the_corpus_version_changes_with_the_corpus_and_ingestion_is_idempotent(tmp_path):
    client, _, _ = A.make_client(tmp_path)
    first = A.ingest(client, "Orion Gateway", A.ORION)
    again = client.post("/documents", json={"title": "Orion Gateway", "text": A.ORION}).json()
    assert first["created"] is True and again["created"] is False and again["corpus_version"] == first["corpus_version"] != "empty"
    second = A.ingest(client, "Quartz Ledger", A.QUARTZ)
    assert second["corpus_version"] != first["corpus_version"]
    listing = client.get("/documents").json()
    assert [d["title"] for d in listing["documents"]] == sorted(d["title"] for d in listing["documents"]) or len(listing["documents"]) == 2
    assert listing["corpus_version"] == second["corpus_version"] and all("text" not in d for d in listing["documents"])
    deleted = client.delete(f"/documents/{second['doc_id']}").json()
    assert deleted["corpus_version"] == first["corpus_version"]  # same corpus again, same version
    assert client.delete(f"/documents/{second['doc_id']}").status_code == 404
    client.delete(f"/documents/{first['doc_id']}")
    assert client.get("/health").json()["corpus_version"] == "empty"


def test_invalid_documents_and_questions_are_rejected_with_422(tmp_path):
    client, _, _ = A.make_client(tmp_path)
    for body in ({"title": "", "text": "x"}, {"title": "t", "text": ""}, {"title": "t", "text": "x", "source": "wiki"}, {"title": "t"}):
        assert client.post("/documents", json=body).status_code == 422
    assert client.post("/documents", json={"title": "t", "text": "   \n  "}).status_code == 422  # nothing to index (reaches the service)
    A.ingest(client, "Orion Gateway", A.ORION)
    for body in ({"question": ""}, {"question": "x" * 1001}, {"question": ASK_REGION, "policy": "bm25-k3"}, {"question": ASK_REGION, "policy": "oracle"}, {}):
        assert client.post("/query", json=body).status_code == 422


def test_a_query_before_any_document_is_a_409(tmp_path):
    client, fake, _ = A.make_client(tmp_path)
    response = client.post("/query", json={"question": ASK_REGION})
    assert response.status_code == 409 and response.json()["detail"]["code"] == "empty_corpus" and fake.calls == 0


# --------------------------------------------------------------------------- answers and citations


def test_an_answer_carries_citations_that_are_exact_substrings_of_the_ingested_documents(tmp_path):
    client, fake, _ = loaded(tmp_path)
    body = client.post("/query", json={"question": ASK_REGION}).json()
    assert body["policy"] == "hybrid-k3-suff" and body["response_type"] == "answer" and body["values"] == ["eu-central"]
    assert body["answer_text"] == "The deployment region of Orion Gateway is eu-central." and body["abstention"] is None and body["warnings"] == []
    (citation,) = body["citations"]
    assert citation["title"] == "Orion Gateway" and citation["header"] == "Orion Gateway | Last updated: 2026-11-01" and citation["quote_verified"] is True
    assert citation["quote"] in citation["chunk_text"] and citation["quote"] in A.ORION and citation["chunk_id"].startswith("c_")
    assert body["analysis"] == {"subject": "Orion Gateway", "attribute": "region"}
    assert body["usage"]["provider_calls"] >= 2 and body["usage"]["model_calls"] == body["usage"]["provider_calls"] + body["usage"]["cache_hits"]
    assert body["failures"]["counts"] == {"parse_error": 0, "provider_error": 0, "grounding_error": 0, "empty_response": 0} and body["failures"]["calls"] == []
    assert body["retrieval"][0]["k"] == 3 and body["corpus_version"] != "empty"
    assert {c["chunk_id"] for c in body["evidence_considered"]} >= {citation["chunk_id"]}


def test_the_budgeted_policy_can_be_selected_and_the_default_is_hybrid_k3_suff(tmp_path):
    client, _, _ = loaded(tmp_path)
    body = client.post("/query", json={"question": ASK_REGION, "policy": "budgeted"}).json()
    assert body["policy"] == "budgeted" and body["values"] == ["eu-central"] and body["retrieval"][0]["k"] == 1
    assert client.post("/query", json={"question": ASK_REGION}).json()["policy"] == "hybrid-k3-suff"


def test_a_repeated_question_is_served_from_the_shared_cache_with_no_new_model_call(tmp_path):
    client, fake, _ = loaded(tmp_path)
    first = client.post("/query", json={"question": ASK_REGION}).json()
    calls = fake.calls
    second = client.post("/query", json={"question": ASK_REGION}).json()
    assert fake.calls == calls and second["usage"]["provider_calls"] == 0 and second["usage"]["cache_hits"] == first["usage"]["model_calls"]
    assert second["values"] == first["values"] and second["query_id"] != first["query_id"]


def test_the_model_sees_only_the_question_or_chunk_text_and_the_attribute_list(tmp_path):
    client, fake, _ = loaded(tmp_path)
    body = client.post("/query", json={"question": ASK_REGION}).json()
    for request in fake.requests:
        fields = dict(request.fields)
        assert sorted(fields) in (["attributes", "question"], ["attributes", "chunk"])
        text = request.system + request.user
        assert not any(c["chunk_id"] in text or c["doc_id"] in text for c in body["evidence_considered"])  # no internal ids reach the model


# --------------------------------------------------------------------------- abstention: evidence-based versus model failure


def test_asking_for_an_attribute_the_documents_do_not_state_is_an_evidence_based_abstention(tmp_path):
    client, _, _ = loaded(tmp_path)
    body = client.post("/query", json={"question": "What is the tier of Quartz Ledger?"}).json()
    assert body["response_type"] == "abstain" and body["values"] == [] and body["citations"] == [] and body["answer_text"] is None
    assert body["abstention"]["category"] == "no_evidence" and body["abstention"]["evidence_based"] is True and body["abstention"]["decisions"]
    assert "do not state the asked attribute" in body["abstention"]["reason"]
    assert body["failures"]["calls"] == []


def test_a_question_that_names_no_known_entity_is_an_unrecognised_question(tmp_path):
    client, _, _ = loaded(tmp_path)
    body = client.post("/query", json={"question": "What is the weather today?"}).json()
    assert body["abstention"]["category"] == "unrecognised_question" and body["abstention"]["evidence_based"] is True and body["analysis"]["subject"] is None


def test_conflicting_statements_are_reported_as_conflicting_evidence(tmp_path):
    client, _, _ = loaded(tmp_path)
    A.ingest(client, "Orion Gateway update", "The service tier of Orion Gateway is tier-1.\n\nThe service tier of Orion Gateway is tier-3.")
    body = client.post("/query", json={"question": "What is the tier of Orion Gateway?"}).json()
    assert body["response_type"] == "abstain" and body["abstention"]["category"] == "conflicting_evidence"
    assert "tier-1" in body["abstention"]["reason"] and "tier-3" in body["abstention"]["reason"]


def test_the_conflict_wording_the_service_relies_on_is_the_cores_actual_wording():
    full = [POL.Candidate("c", 1, "s1", "A", "tier", "1"), POL.Candidate("c", 2, "s2", "A", "tier", "2")]
    kind, _, reason = POL.decide(POL.Analysis("A", "tier", None), {i: c for i, c in enumerate(full)})
    assert kind == "insufficient" and reason.startswith(SV.CONFLICT_PREFIX)


@pytest.mark.parametrize("read, expected", [
    (lambda r: "I found nothing useful", {"parse_error": 1}),
    (lambda r: "", {"empty_response": 1}),
    (lambda r: canonical.canonical_dumps({"statements": [{"subject": "Orion Gateway", "attribute": "region", "value": "eu-central", "quote": "invented sentence"}]}),
     {"grounding_error": 1}),
])
def test_a_failed_extraction_is_a_model_failure_never_an_evidence_based_abstention(tmp_path, read, expected):
    client, _, _ = loaded(tmp_path, fake=A.provider({"analyse": A.analyse, "read": read}))
    body = client.post("/query", json={"question": ASK_REGION}).json()
    assert body["response_type"] == "abstain" and body["abstention"]["category"] == "model_failure" and body["abstention"]["evidence_based"] is False
    assert body["abstention"]["reason"].startswith("The model layer did not complete cleanly")
    counts = body["failures"]["counts"]
    assert all(counts[k] >= v for k, v in expected.items()) and body["failures"]["calls"]


def test_a_provider_outage_is_a_model_failure_and_lists_the_failed_calls(tmp_path):
    def down(request):
        raise T.ProviderError("UNREACHABLE", "cannot reach the local server")
    client, _, _ = loaded(tmp_path, fake=A.provider({"analyse": down, "read": down}))
    response = client.post("/query", json={"question": ASK_REGION})
    body = response.json()
    assert response.status_code == 200 and body["abstention"]["category"] == "model_failure" and body["failures"]["counts"]["provider_error"] >= 1
    assert {c["detail"] for c in body["failures"]["calls"]} == {"UNREACHABLE"} and body["usage"]["input_tokens"] == 0


def test_an_answer_with_some_discarded_model_output_carries_a_warning(tmp_path):
    def read(request):
        good = json.loads(A.read(request))
        good["statements"].append({"subject": "Orion Gateway", "attribute": "tier", "value": "tier-9", "quote": "made up"})
        return canonical.canonical_dumps(good)
    client, _, _ = loaded(tmp_path, fake=A.provider({"analyse": A.analyse, "read": read}))
    body = client.post("/query", json={"question": ASK_REGION}).json()
    assert body["response_type"] == "answer" and body["values"] == ["eu-central"] and len(body["warnings"]) == 1
    assert body["failures"]["counts"]["grounding_error"] >= 1 and body["abstention"] is None


def test_classify_abstention_prefers_model_failure_and_needs_a_clean_run_for_evidence_based_reasons():
    from ebr.llm import ledger as LE
    ok = LE.LedgerEntry("read", "m", "p", "a" * 64, "b" * 64, 1, 1, 0, "provider", False, "stop", 0, 0, "ok")
    bad = LE.LedgerEntry("read", "m", "p", "a" * 64, "b" * 64, 1, 1, 0, "provider", False, "stop", 0, 0, "parse_error")
    unchecked = LE.LedgerEntry("read", "m", "p", "a" * 64, "b" * 64, 1, 1, 0, "provider", False, "stop", 0, 0)
    decisions = ({"after_call": 1, "action": "abstain", "reason": "no statement could be extracted from the retrieved chunks"},)
    analysis = POL.Analysis("A", "tier", None)
    assert SV.classify_abstention(analysis, decisions, (ok,))["category"] == "no_evidence"
    assert SV.classify_abstention(analysis, decisions, (ok, bad))["category"] == "model_failure"
    assert SV.classify_abstention(analysis, decisions, (unchecked,))["category"] == "model_failure"
    assert SV.classify_abstention(analysis, decisions, ())["category"] == "model_failure"  # no call at all proves nothing
    assert SV.classify_abstention(POL.Analysis(None, "tier", None), decisions, (ok,))["category"] == "unrecognised_question"


# --------------------------------------------------------------------------- traceability


def test_every_query_is_stored_with_corpus_version_policy_model_and_evidence_and_stays_retrievable(tmp_path):
    client, _, service = loaded(tmp_path)
    body = client.post("/query", json={"question": ASK_REGION, "policy": "budgeted"}).json()
    stored = client.get(f"/queries/{body['query_id']}").json()
    assert stored["query_id"] == body["query_id"] and stored["created_at"]
    for key in ("question", "policy", "corpus_version", "model", "citations", "evidence_considered", "retrieval", "usage", "failures", "values"):
        assert stored[key] == body[key], key
    assert stored["model"]["model_id"] == "fake-api-model" and set(stored["model"]["prompts"]) == {"analyse.v1", "read.v1"}
    assert stored["corpus_version"] == service.corpus_version(A.LOCAL)
    # the record keeps the cited text after the document is gone, and the corpus version records which corpus answered
    for document in client.get("/documents").json()["documents"]:
        client.delete(f"/documents/{document['doc_id']}")
    after = client.get(f"/queries/{body['query_id']}").json()
    assert after["citations"][0]["chunk_text"] and after["corpus_version"] == body["corpus_version"] != service.corpus_version(A.LOCAL)
    assert client.get("/queries/9999").status_code == 404


def test_a_restarted_app_sees_the_same_documents_and_corpus_version(tmp_path):
    client, _, service = loaded(tmp_path)
    version = service.corpus_version(A.LOCAL)
    again, _, service2 = A.make_client(tmp_path)  # same database file
    assert service2.corpus_version(A.LOCAL) == version and len(again.get("/documents").json()["documents"]) == 2
    assert again.post("/query", json={"question": ASK_REGION}).json()["values"] == ["eu-central"]
