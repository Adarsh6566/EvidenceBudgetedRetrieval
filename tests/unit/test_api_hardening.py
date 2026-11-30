"""API hardening (Day 5): deletion and traceability, model failures versus abstentions, input validation, host/origin/body-size guard,
unexpected errors, SQLite safety, clean startup. Fake provider only; no Ollama, no network."""

import json
import os

import pytest
from fastapi.testclient import TestClient

import api_support as A
from ebr.llm import providers as PV
from ebr.llm import types as T
from ebr_api.app import create_app

ASK = "What is the deployment region of Orion Gateway?"
JSON = {"content-type": "application/json"}


def loaded(tmp_path, **kwargs):
    client, fake, service = A.make_client(tmp_path, **kwargs)
    first = A.ingest(client, "Orion Gateway", A.ORION, visible_date="2026-11-01")
    second = A.ingest(client, "Quartz Ledger", A.QUARTZ, visible_date="2026-11-02")
    return client, fake, service, first, second


class Scripted:
    """A provider with scripted (text, finish_reason) answers per role."""

    def __init__(self, analyse, read):
        self.config, self.script, self.calls = A.CONFIG, {"analyse": analyse, "read": read}, 0

    def complete(self, request):
        text, finish = self.script[request.role]
        self.calls += 1
        return T.LLMResponse(text, 10, 5, 0, finish, self.config.model_id, "provider")


# --------------------------------------------------------------------------- deletion and traceability


def test_deleting_a_document_changes_the_corpus_but_every_old_query_record_stays_complete(tmp_path):
    client, _, service, orion, quartz = loaded(tmp_path)
    answered = client.post("/query", json={"question": ASK}).json()
    abstained = client.post("/query", json={"question": "What is the tier of Quartz Ledger?"}).json()
    before = {q["query_id"]: client.get(f"/queries/{q['query_id']}").json() for q in (answered, abstained)}
    version_before = service.corpus_version(A.LOCAL)
    for doc in (orion, quartz):
        assert client.delete(f"/documents/{doc['doc_id']}").status_code == 200
    assert service.corpus_version(A.LOCAL) == "empty" and client.get("/documents").json()["documents"] == []
    assert client.post("/query", json={"question": ASK}).status_code == 409  # the corpus is gone; no stale answer
    for query_id, record in before.items():
        after = client.get(f"/queries/{query_id}").json()
        assert after == record  # byte-for-byte the same stored record
    kept = before[answered["query_id"]]
    assert kept["corpus_version"] == version_before and kept["citations"][0]["chunk_text"] and kept["citations"][0]["quote_verified"] is True
    assert kept["model"]["model_id"] == "fake-api-model" and kept["policy"] == "hybrid-k3-suff"
    # re-ingesting the same document brings back the same corpus version and ids, so old records point at a reproducible corpus
    again = A.ingest(client, "Orion Gateway", A.ORION, visible_date="2026-11-01")
    assert again["doc_id"] == orion["doc_id"]


def test_deleting_one_document_leaves_the_others_answerable(tmp_path):
    client, _, _, orion, quartz = loaded(tmp_path)
    client.delete(f"/documents/{quartz['doc_id']}")
    assert client.post("/query", json={"question": ASK}).json()["values"] == ["eu-central"]
    gone = client.post("/query", json={"question": "What is the deployment region of Quartz Ledger?"}).json()
    assert gone["response_type"] == "abstain" and gone["abstention"]["category"] == "no_evidence"


# --------------------------------------------------------------------------- failures are never evidence-based abstentions


@pytest.mark.parametrize("analyse, read, why", [
    (("{\"subject\": \"Orion Gateway\", \"attribute\": \"region\"}", "length"), ("{\"statements\": []}", "stop"), "analyser output cut off"),
    (("{\"subject\": \"Orion Gateway\", \"attribute\": \"region\"}", "stop"), ("{\"statements\": []}", "length"), "reader output cut off"),
    (("{\"subject\": \"Orion Gateway\", \"attribute\": \"region\"}", "stop"), ("{\"statements\": []}", "refusal"), "refusal"),
    (("", "stop"), ("{\"statements\": []}", "stop"), "analyser returns nothing"),
    (("not json", "stop"), ("{\"statements\": []}", "stop"), "analyser returns prose"),
])
def test_every_kind_of_model_failure_is_reported_as_model_failure_even_when_the_rest_looks_like_no_evidence(tmp_path, analyse, read, why):
    client, _, _, _, _ = loaded(tmp_path, fake=Scripted(analyse, read))
    body = client.post("/query", json={"question": ASK}).json()
    assert body["response_type"] == "abstain", why
    assert body["abstention"]["category"] == "model_failure" and body["abstention"]["evidence_based"] is False, why
    assert body["abstention"]["category"] not in ("no_evidence", "conflicting_evidence", "unrecognised_question")
    assert body["failures"]["calls"], why


def test_a_provider_that_goes_down_mid_session_turns_answers_into_model_failures_and_recovers(tmp_path):
    state = {"down": False}

    def maybe(handler):
        def run(request):
            if state["down"]:
                raise T.ProviderError("UNREACHABLE", "cannot reach the local server")
            return handler(request)
        return run
    client, _, _, _, _ = loaded(tmp_path, fake=A.provider({"analyse": maybe(A.analyse), "read": maybe(A.read)}))
    question = "What is the tier of Orion Gateway?"  # not yet cached
    state["down"] = True
    down = client.post("/query", json={"question": question}).json()
    assert down["abstention"]["category"] == "model_failure" and down["failures"]["counts"]["provider_error"] >= 1
    state["down"] = False
    up = client.post("/query", json={"question": question}).json()  # the outage was not cached
    assert up["response_type"] == "answer" and up["values"] == ["tier-2"] and up["failures"]["calls"] == []


def test_health_reports_an_unreachable_provider_and_a_missing_model(tmp_path):
    class Down(PV.FakeProvider):
        def list_models(self):
            raise T.ProviderError("UNREACHABLE", "cannot reach the local server")

    class Missing(PV.FakeProvider):
        def list_models(self):
            return ["some-other-model"]
    for provider, expected in ((Down(A.CONFIG, {}), "UNREACHABLE"), (Missing(A.CONFIG, {}), "not installed")):
        client, _, _ = A.make_client(tmp_path, fake=provider, name=f"{expected[:4]}.sqlite3")
        health = client.get("/health").json()
        assert health["status"] == "degraded" and expected in health["detail"]


# --------------------------------------------------------------------------- input validation


@pytest.mark.parametrize("body", [
    b'{"title":"t","text":"bad \\ud800 text"}', b'{"title":"bad \\udc00","text":"x"}', b'{"title":"t","text":"x","visible_date":"\\ud800"}',
    b'{"title":"a\\u0000b","text":"x"}', b'{"title":"a\\tb","text":"x"}', b'{"title":"t","text":"nul \\u0000 inside"}', b'{"title":"t","text":"bell \\u0007"}',
    b'{"title":"t","text":"x","visible_date":"a\\u0001"}', b'not json', b'[]', b'{"title":5,"text":"x"}', b'{"title":"t","text":null}',
])
def test_unencodable_or_control_characters_and_malformed_bodies_are_422_not_500(tmp_path, body):
    client, _, _ = A.make_client(tmp_path)
    response = client.post("/documents", content=body, headers=JSON)
    assert response.status_code == 422, response.text
    assert client.get("/documents").json()["documents"] == []


def test_ordinary_whitespace_and_unicode_text_is_accepted(tmp_path):
    client, _, _ = A.make_client(tmp_path)
    body = {"title": "Café Gateway ✓", "text": "The deployment region of Café Gateway is eu-1.\r\n\tIndented line.\n\nSecond paragraph — with a dash."}
    assert client.post("/documents", json=body).status_code == 201


@pytest.mark.parametrize("question", [b'{"question":"Region of Orion Gateway \\ud800?"}', b'{"question":"a\\u0000b"}', b'{"question":"line\\nbreak"}', b'{"question":"   "}'])
def test_bad_questions_are_422_and_never_reach_the_model(tmp_path, question):
    client, fake, _, _, _ = loaded(tmp_path)
    assert client.post("/query", content=question, headers=JSON).status_code == 422 and fake.calls == 0


@pytest.mark.parametrize("path", ["/queries/0", "/queries/-1", "/queries/99999999999999999999", "/queries/abc", "/queries/1.5"])
def test_query_ids_outside_the_valid_range_are_422(tmp_path, path):
    client, _, _ = A.make_client(tmp_path)
    assert client.get(path).status_code == 422
    assert client.get("/queries/1").status_code == 404  # a valid id that does not exist


def test_document_limits_are_enforced_at_the_boundary(tmp_path):
    client, _, _ = A.make_client(tmp_path)
    exactly = "The deployment region of Orion Gateway is eu-central.\n\n" * 3000
    exactly = exactly[:200_000]
    assert client.post("/documents", json={"title": "t" * 200, "text": exactly}).status_code == 201
    assert client.post("/documents", json={"title": "t" * 201, "text": "x"}).status_code == 422
    assert client.post("/documents", json={"title": "ok", "text": "y" * 200_001}).status_code == 422
    assert client.post("/query", json={"question": "q" * 1001}).status_code == 422


# --------------------------------------------------------------------------- host, origin and body-size guard


def test_only_loopback_hosts_are_served_and_other_hosts_are_refused(tmp_path):
    client, _, _ = A.make_client(tmp_path, allowed_hosts=("127.0.0.1", "localhost", "[::1]"))
    for host, status in (("127.0.0.1:8731", 200), ("localhost:8731", 200), ("LOCALHOST", 200), ("[::1]:8731", 200),
                         ("evil.example", 421), ("evil.example:8731", 421), ("127.0.0.1.evil.example", 421), ("", 421), ("0.0.0.0:8731", 421)):
        assert client.get("/health", headers={"host": host}).status_code == status, host


def test_requests_from_other_web_origins_are_refused_and_the_ui_origin_is_allowed(tmp_path):
    client, _, _ = A.make_client(tmp_path)
    for origin in ("http://evil.example", "http://127.0.0.1:9999", "null", "https://127.0.0.1:5173", "http://127.0.0.1"):
        for method, path in (("get", "/health"), ("post", "/query"), ("delete", "/documents/d_000000000000")):
            response = getattr(client, method)(path, headers={"origin": origin})
            assert response.status_code == 403 and response.json()["detail"]["code"] == "origin_not_allowed", (origin, method)
    assert client.get("/health", headers={"origin": "http://127.0.0.1:5173"}).status_code == 200
    assert client.get("/health", headers={"origin": "http://localhost:5173/"}).status_code == 200
    assert client.get("/health").status_code == 200  # no Origin header (curl, scripts)
    assert "access-control-allow-origin" not in client.get("/health", headers={"origin": "http://127.0.0.1:5173"}).headers  # there is no CORS


def test_a_refused_cross_origin_write_changes_nothing(tmp_path):
    client, _, _ = A.make_client(tmp_path)
    response = client.post("/documents", json={"title": "x", "text": A.ORION}, headers={"origin": "http://evil.example"})
    assert response.status_code == 403 and client.get("/documents").json()["documents"] == []


def test_allowed_origins_can_be_configured_through_the_environment(tmp_path):
    env = {"EBR_API_ALLOWED_ORIGINS": "http://127.0.0.1:5174, http://localhost:5174"}
    app = create_app(A.provider(), db_path=str(tmp_path / "e.sqlite3"), env=env, use_environment=False, allowed_hosts=("testserver",))
    client = TestClient(app)
    assert client.get("/health", headers={"origin": "http://127.0.0.1:5174"}).status_code == 200
    assert client.get("/health", headers={"origin": "http://127.0.0.1:5173"}).status_code == 403  # the default no longer applies


def test_oversized_bodies_are_refused_with_413_before_being_parsed(tmp_path):
    client, _, _ = A.make_client(tmp_path, max_body_bytes=1000)
    response = client.post("/documents", content=b"x" * 5000, headers={**JSON})
    assert response.status_code == 413 and response.json()["detail"]["code"] == "request_too_large"

    def chunks():
        for _ in range(10):
            yield b"y" * 500  # no Content-Length: a chunked upload
    streamed = client.post("/documents", content=chunks(), headers=JSON)
    assert streamed.status_code == 413
    assert client.post("/documents", json={"title": "ok", "text": "small"}).status_code == 201  # small bodies still work


def test_the_default_body_limit_admits_the_largest_valid_document_even_fully_escaped(tmp_path):
    client, _, _ = A.make_client(tmp_path)
    worst = json.dumps({"title": "t", "text": "\n" * 200_000})  # every character becomes a two-byte escape
    assert len(worst.encode()) < 2_000_000
    assert client.post("/documents", content=worst, headers=JSON).status_code == 422  # whitespace-only: refused by validation, not by size


def test_an_unexpected_error_is_a_json_500_that_leaks_nothing(tmp_path):
    client, _, service, _, _ = loaded(tmp_path)
    quiet = TestClient(client.app, raise_server_exceptions=False)

    def boom(*args, **kwargs):
        raise RuntimeError("secret path C:\\Users\\someone\\keys.txt")
    service.query = boom
    response = quiet.post("/query", json={"question": ASK})
    assert response.status_code == 500 and response.json() == {"detail": {"code": "internal_error", "message": "The server hit an unexpected error."}}
    assert "secret" not in response.text and "Traceback" not in response.text


# --------------------------------------------------------------------------- SQLite safety and clean startup


def test_quotes_and_sql_text_in_titles_questions_and_ids_are_inert(tmp_path):
    client, _, service = A.make_client(tmp_path)
    title = "Orion Gateway'); DROP TABLE documents;--"
    doc = A.ingest(client, title, A.ORION)
    assert client.get("/documents").json()["documents"][0]["title"] == title
    answer = client.post("/query", json={"question": "What is the deployment region of Orion Gateway'); DROP TABLE queries;--?"}).json()
    assert answer["question"].endswith("--?") and service.store.counts(workspace_id=A.LOCAL.workspace_id)["queries"] == 1
    assert client.delete("/documents/x'; DROP TABLE chunks;--").status_code == 404
    assert client.delete(f"/documents/{doc['doc_id']}").status_code == 200 and service.store.counts(workspace_id=A.LOCAL.workspace_id)["documents"] == 0


def test_a_fresh_database_starts_empty_creates_its_directory_and_serves_health(tmp_path):
    path = tmp_path / "nested" / "deeper" / "fresh.sqlite3"
    assert not path.parent.exists()
    app = create_app(A.provider(), db_path=str(path), use_environment=False, allowed_hosts=("testserver",))
    client = TestClient(app)
    health = client.get("/health").json()
    assert path.exists() and health["status"] == "ok" and (health["documents"], health["chunks"], health["queries"]) == (0, 0, 0) and health["corpus_version"] == "empty"
    assert client.get("/documents").json() == {"documents": [], "corpus_version": "empty"}
    assert client.post("/query", json={"question": ASK}).status_code == 409
    assert os.listdir(path.parent) == ["fresh.sqlite3"]  # nothing else is written next to the database
