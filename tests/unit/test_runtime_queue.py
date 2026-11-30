"""The multi-user runtime: per-workspace runtimes (lazy, single-flight, atomic snapshots, own cache and ledger), the bounded FIFO model queue, the per-query deadline, and the
guarantee that a busy model never starves health checks or ingestion. Real service, real policies, a fake provider that can be held; threads, no network.
"""

import threading
import time

import pytest

import api_support as A
import auth_support as S
from auth_support import Site, ingest, post
from ebr.common import canonical
from ebr.llm import types as T
from ebr_api import app as APP
from ebr_api import ids as IDS
from ebr_api import runtime as RT
from ebr_api import service as SV
from ebr_api import store as ST
from ebr_api.auth import WorkspaceContext

ASK = "What is the deployment region of Orion Gateway?"


def ctx(workspace=None, user=None):
    return WorkspaceContext(workspace or IDS.new_workspace_id(), user or IDS.new_user_id())


class Held:
    """A provider whose ``read`` role blocks until released, so a query can be held mid-run."""

    def __init__(self):
        self.hold, self.started = threading.Event(), threading.Event()
        self.reads = 0

    def read(self, request):
        self.reads += 1
        self.started.set()
        assert self.hold.wait(20), "the test forgot to release the model"
        return A.read(request)

    def provider(self):
        return A.provider({"analyse": A.analyse, "read": self.read})


def until(predicate, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.005)
    return False


def two_workspaces(tmp_path, provider=None, **service_kw):
    store = ST.SqliteStore(str(tmp_path / "rt.sqlite3"))
    made = [store.create_user_with_workspace(email=f"u{i}@example.org", password_hash="x", created_at="2026-11-20T09:00:00+00:00") for i in (1, 2)]
    contexts = [WorkspaceContext(m["workspace_id"], m["user_id"]) for m in made]
    return SV.Service(store, provider or A.provider(), **service_kw), store, contexts


# --------------------------------------------------------------------------- the model queue


def test_questions_are_answered_in_arrival_order_one_at_a_time():
    gate = RT.ModelGate(depth=5, wait_seconds=5)
    first = gate.acquire("u0")
    order, tickets = [], {}

    def waiter(name):
        tickets[name] = gate.acquire(name)
        order.append(name)
        gate.release(tickets[name], name)

    threads = []
    for name in ("u1", "u2", "u3"):
        t = threading.Thread(target=waiter, args=(name,))
        t.start()
        threads.append(t)
        assert until(lambda n=len(threads): gate.status()["waiting"] == n)  # each is queued before the next arrives
    assert gate.status() == {"running": True, "waiting": 3, "depth": 5, "wait_seconds": 5}
    gate.release(first, "u0")
    for t in threads:
        t.join(5)
    assert order == ["u1", "u2", "u3"] and gate.status()["waiting"] == 0 and gate.status()["running"] is False


def test_the_queue_is_bounded_and_a_refusal_is_immediate_and_holds_nothing():
    gate = RT.ModelGate(depth=2, wait_seconds=5)
    running = gate.acquire("u0")
    queued = [threading.Thread(target=lambda n=n: gate.release(gate.acquire(n), n)) for n in ("u1", "u2")]
    for t in queued:
        t.start()
    assert until(lambda: gate.status()["waiting"] == 2)
    started = time.monotonic()
    with pytest.raises(RT.QueueFull) as caught:
        gate.acquire("u3")
    assert time.monotonic() - started < 0.5 and caught.value.status == 503 and caught.value.code == "model_busy" and caught.value.retry_after == 30
    assert gate.status()["waiting"] == 2  # the refused question joined nothing
    gate.release(running, "u0")
    for t in queued:
        t.join(5)
    gate.release(gate.acquire("u3"), "u3")  # and its user is not stuck: asking again later works


def test_one_user_cannot_have_two_questions_running_or_waiting():
    gate = RT.ModelGate(depth=5, wait_seconds=5)
    ticket = gate.acquire("same")
    with pytest.raises(RT.UserBusy) as caught:
        gate.acquire("same")
    assert caught.value.status == 429 and caught.value.code == "query_in_progress" and caught.value.retry_after <= 10
    gate.release(ticket, "same")
    gate.release(gate.acquire("same"), "same")


def test_a_question_that_waits_too_long_is_refused_and_leaves_the_queue_clean():
    gate = RT.ModelGate(depth=5, wait_seconds=0.3)
    running = gate.acquire("u0")
    started = time.monotonic()
    with pytest.raises(RT.QueueTimeout) as caught:
        gate.acquire("u1")
    assert 0.25 <= time.monotonic() - started < 2 and caught.value.status == 503 and caught.value.code == "model_busy_timeout"
    assert gate.status()["waiting"] == 0
    gate.release(running, "u0")
    gate.release(gate.acquire("u1"), "u1")  # the timed-out user may ask again


def test_the_gate_validates_its_settings():
    for kw in ({"depth": -1}, {"wait_seconds": 0}):
        with pytest.raises(ValueError):
            RT.ModelGate(**kw)
    RT.ModelGate(depth=0).release(object(), "nobody")  # releasing something never acquired is harmless


# --------------------------------------------------------------------------- per-workspace runtimes


def test_runtimes_are_built_lazily_one_per_workspace_and_only_for_workspaces_that_are_used(tmp_path):
    service, store, (a, b) = two_workspaces(tmp_path)
    assert service.registry.loaded() == []  # nothing is built at start-up
    service.ingest(a, "Orion Gateway", A.ORION)
    assert service.registry.loaded() == [a.workspace_id]
    service.documents(b)  # a plain store read does not build a runtime
    assert service.registry.loaded() == [a.workspace_id]
    service.corpus_version(b)
    assert service.registry.loaded() == sorted([a.workspace_id, b.workspace_id])
    ra, rb = service.runtime(a), service.runtime(b)
    assert ra is not rb and ra.cache is not rb.cache and ra.ledger is not rb.ledger and ra.reader is not rb.reader and ra.analyser is not rb.analyser and ra.client is not rb.client
    assert service.runtime(a) is ra  # the same one every time


def test_concurrent_first_requests_build_a_workspaces_runtime_exactly_once(tmp_path):
    built = []
    real = RT.WorkspaceRuntime

    def slow_factory(workspace_id):
        built.append(workspace_id)
        time.sleep(0.2)
        return real(workspace_id, store, None, now=lambda: "t")

    store = ST.SqliteStore(str(tmp_path / "s.sqlite3"))
    ws = store.create_user_with_workspace(email="a@example.org", password_hash="x", created_at="t")["workspace_id"]
    registry = RT.RuntimeRegistry(slow_factory)
    found = []
    threads = [threading.Thread(target=lambda: found.append(registry.get(ws))) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(built) == 1 and len({id(r) for r in found}) == 1 and len(found) == 8


def test_an_idle_runtime_is_dropped_and_rebuilt_from_the_store_but_never_while_it_is_answering(tmp_path):
    t = [0.0]
    store = ST.SqliteStore(str(tmp_path / "s.sqlite3"))
    ws = store.create_user_with_workspace(email="a@example.org", password_hash="x", created_at="t")["workspace_id"]
    builds = []

    def factory(workspace_id):
        builds.append(workspace_id)
        return RT.WorkspaceRuntime(workspace_id, store, None, now=lambda: "t", clock=lambda: t[0])

    registry = RT.RuntimeRegistry(factory, idle_seconds=100, clock=lambda: t[0])
    first = registry.get(ws)
    t[0] = 150.0
    assert registry.get(ws) is first  # the sweep runs at most once a minute and this use refreshed it
    t[0] = 400.0
    assert first.query_lock.acquire(blocking=False)  # a query is running on it
    store_ws = store.create_user_with_workspace(email="b@example.org", password_hash="x", created_at="t")["workspace_id"]
    registry.get(store_ws)  # triggers a sweep
    assert ws in registry.loaded()  # idle for 250 s, but busy: kept
    first.query_lock.release()
    t[0] = 800.0
    registry.get(store_ws)
    assert ws not in registry.loaded() and registry.evict(store_ws) is True and registry.evict(store_ws) is False
    assert registry.get(ws) is not first and len(builds) == 3  # rebuilt from the store on next use


def test_ingesting_swaps_in_a_new_snapshot_and_leaves_the_old_one_intact_for_a_running_query(tmp_path):
    service, store, (a, _) = two_workspaces(tmp_path)
    service.ingest(a, "Orion Gateway", A.ORION)
    runtime = service.runtime(a)
    old = runtime.snapshot
    old_chunks, old_version = len(old.index.chunks), old.version
    service.ingest(a, "Quartz Ledger", A.QUARTZ)
    new = runtime.snapshot
    assert new is not old and len(new.index.chunks) > old_chunks and new.version != old_version
    assert len(old.index.chunks) == old_chunks and old.version == old_version and set(old.policies) == set(new.policies)  # untouched: a query holding it is unaffected
    assert service.delete_document(a, service.documents(a)[0]["doc_id"])["corpus_version"] == runtime.corpus_version


# --------------------------------------------------------------------------- isolation of caches and ledgers


def test_identical_content_in_two_workspaces_never_shares_a_cached_answer(tmp_path):
    fake = A.provider()
    service, store, (a, b) = two_workspaces(tmp_path, fake)
    service.ingest(a, "Orion Gateway", A.ORION)
    service.ingest(b, "Orion Gateway", A.ORION)  # the very same text
    first = service.query(a, ASK)
    calls_after_a = fake.calls
    assert first["usage"]["cache_hits"] == 0 and calls_after_a == first["usage"]["model_calls"] > 0
    second = service.query(b, ASK)
    assert second["usage"]["cache_hits"] == 0 and fake.calls == 2 * calls_after_a  # B asked the model again: nothing of A's was reused
    again = service.query(a, ASK)
    assert again["usage"]["cache_hits"] == again["usage"]["model_calls"] and fake.calls == 2 * calls_after_a  # but within a workspace the cache works
    assert first["values"] == second["values"] == again["values"] == ["eu-central"]


def test_two_users_asking_at_once_each_get_their_own_usage_and_evidence(tmp_path):
    held = Held()
    service, store, (a, b) = two_workspaces(tmp_path, held.provider())
    service.ingest(a, "Orion Gateway", A.ORION)
    service.ingest(b, "Orion Gateway", "# Orion Gateway\n\nThe deployment region of Orion Gateway is us-east.\n\nThe service tier of Orion Gateway is tier-9.")
    baseline = SV.Service(ST.SqliteStore(str(tmp_path / "base.sqlite3")), A.provider())
    base_ctx = WorkspaceContext(IDS.LEGACY_WORKSPACE_ID, None)
    baseline.ingest(base_ctx, "Orion Gateway", A.ORION)
    expected_calls = baseline.query(base_ctx, ASK)["usage"]["model_calls"]
    results = {}
    runner = lambda name, c: results.__setitem__(name, service.query(c, ASK))  # noqa: E731
    first = threading.Thread(target=runner, args=("a", a))
    first.start()
    assert held.started.wait(5) and until(lambda: service.gate.status()["running"])
    second = threading.Thread(target=runner, args=("b", b))
    second.start()
    assert until(lambda: service.gate.status()["waiting"] == 1)  # B is queued behind A
    held.hold.set()
    first.join(10)
    second.join(10)
    assert results["a"]["values"] == ["eu-central"] and results["b"]["values"] == ["us-east"]
    for name in ("a", "b"):
        assert results[name]["usage"]["model_calls"] == expected_calls  # not the sum of both runs, not a share of the other's
    assert not any(w in str(results["a"]) for w in ("us-east", "tier-9")) and not any(w in str(results["b"]) for w in ("eu-central", "tier-2"))
    assert results["a"]["query_id"] != results["b"]["query_id"]  # (the history ids are not promised to follow queue order: each is written after its own run)


def test_a_run_that_fails_leaves_nothing_in_the_ledger_for_the_next_question(tmp_path):
    fake = A.provider({"analyse": A.analyse})  # no handler for "read": the engine stops the run with an error after the analyse call
    service, store, (a, _) = two_workspaces(tmp_path, fake)
    service.ingest(a, "Orion Gateway", A.ORION)
    with pytest.raises(T.LLMError):
        service.query(a, ASK)
    assert service.runtime(a).ledger.drain() == () and service.gate.status() == {"running": False, "waiting": 0, "depth": 10, "wait_seconds": 90}  # drained, and the gate was released
    fake._handlers["read"] = A.read
    good = service.query(a, ASK)
    assert good["values"] == ["eu-central"] and all(call["outcome"] == "ok" for call in good["failures"]["calls"]) and good["failures"]["calls"] == []
    assert good["usage"]["model_calls"] >= 2 and good["usage"]["cache_hits"] == 1  # only the analysis of the failed run was cached; nothing else was left over


def test_ingesting_while_a_question_runs_is_not_blocked_and_does_not_change_that_question(tmp_path):
    held = Held()
    service, store, (a, _) = two_workspaces(tmp_path, held.provider())
    service.ingest(a, "Orion Gateway", A.ORION)
    before = service.corpus_version(a)
    out = {}
    runner = threading.Thread(target=lambda: out.__setitem__("q", service.query(a, ASK)))
    runner.start()
    assert held.started.wait(5)
    started = time.monotonic()
    added = service.ingest(a, "Quartz Ledger", A.QUARTZ)  # the model is busy with our own question, and ingestion goes straight through
    assert time.monotonic() - started < 2 and added["created"] is True and added["corpus_version"] != before
    held.hold.set()
    runner.join(10)
    assert out["q"]["corpus_version"] == before and out["q"]["values"] == ["eu-central"]  # the running question used the corpus it started with
    assert service.query(a, ASK)["corpus_version"] == added["corpus_version"]  # the next one sees the new corpus


# --------------------------------------------------------------------------- the deadline


def test_after_the_query_deadline_no_new_model_call_starts_and_the_result_is_an_honest_model_failure(tmp_path):
    def slow_analyse(request):
        time.sleep(0.4)
        return A.analyse(request)

    fake = A.provider({"analyse": slow_analyse, "read": A.read})
    service, store, (a, _) = two_workspaces(tmp_path, fake, query_deadline=0.2)
    service.ingest(a, "Orion Gateway", A.ORION)
    result = service.query(a, ASK)
    assert fake.calls == 1  # only the analysis (already running when the deadline passed) reached the model
    assert result["response_type"] == "abstain" and result["abstention"]["category"] == "model_failure" and result["abstention"]["evidence_based"] is False
    assert result["failures"]["counts"]["provider_error"] >= 1 and any(c["detail"] == "DEADLINE" for c in result["failures"]["calls"])
    # the deadline belongs to ONE question: the next one gets a fresh one
    service.query_deadline = 30
    fake._handlers["analyse"] = A.analyse
    assert service.query(a, ASK)["values"] == ["eu-central"]


def test_the_deadline_wrapper_passes_everything_else_through_and_is_per_thread(tmp_path):
    fake = A.provider()
    wrapped = RT.DeadlineProvider(fake)
    assert wrapped.config is fake.config and wrapped.calls == 0
    with RT.query_deadline(0.0, clock=lambda: 10.0):
        seen = []
        t = threading.Thread(target=lambda: seen.append(getattr(RT._local, "deadline", None)))
        t.start()
        t.join()
        assert seen == [None]  # another thread has no deadline


# --------------------------------------------------------------------------- over HTTP: overload, fairness and starvation


def test_a_full_queue_is_refused_at_once_with_retry_after_while_health_status_and_ingestion_stay_responsive(tmp_path):
    held = Held()
    site = Site(tmp_path, provider=held.provider(), gate=RT.ModelGate(depth=1, wait_seconds=5))
    users = [site.signup(f"user{i}@example.org") for i in range(4)]
    for u in users:
        ingest(u, "Orion Gateway", A.ORION)
    responses = {}
    start = lambda i: threading.Thread(target=lambda: responses.__setitem__(i, post(users[i], "/query", json={"question": ASK})))  # noqa: E731
    t0 = start(0)
    t0.start()
    assert held.started.wait(5)
    t1 = start(1)
    t1.start()
    assert until(lambda: site.service.gate.status()["waiting"] == 1)
    began = time.monotonic()
    refused = post(users[2], "/query", json={"question": ASK})  # the queue (depth 1) is full
    busy = post(site.login("user0@example.org"), "/query", json={"question": ASK})  # user 0 (another browser tab) already has a question running
    assert time.monotonic() - began < 1.5
    assert refused.status_code == 503 and refused.json()["detail"]["code"] == "model_busy" and int(refused.headers["retry-after"]) == 30
    assert busy.status_code == 429 and busy.json()["detail"]["code"] == "query_in_progress" and int(busy.headers["retry-after"]) <= 10
    began = time.monotonic()
    assert site.client().get("/health").status_code == 200 and users[3].get("/status").json()["queue"]["waiting"] == 1
    assert ingest(users[3], "Quartz Ledger", A.QUARTZ)["created"] is True and users[3].get("/documents").status_code == 200
    assert time.monotonic() - began < 2  # a busy model starves neither the health check nor ingestion
    held.hold.set()
    t0.join(10)
    t1.join(10)
    assert responses[0].status_code == 200 and responses[1].status_code == 200
    assert post(users[2], "/query", json={"question": ASK}).status_code == 200  # and the refused user can simply try again


def test_a_question_that_waits_longer_than_the_limit_gets_503_with_retry_after(tmp_path):
    held = Held()
    site = Site(tmp_path, provider=held.provider(), gate=RT.ModelGate(depth=3, wait_seconds=0.4))
    a, b = site.signup("a@example.org"), site.signup("b@example.org")
    for u in (a, b):
        ingest(u, "Orion Gateway", A.ORION)
    first = threading.Thread(target=lambda: post(a, "/query", json={"question": ASK}))
    first.start()
    assert held.started.wait(5)
    waited = post(b, "/query", json={"question": ASK})
    assert waited.status_code == 503 and waited.json()["detail"]["code"] == "model_busy_timeout" and int(waited.headers["retry-after"]) >= 1
    held.hold.set()
    first.join(10)


# --------------------------------------------------------------------------- start-up settings


def test_the_queue_settings_default_to_the_agreed_values_and_must_fit_the_proxy_timeout():
    assert APP.service_settings({}) == {"depth": 10, "wait": 90.0, "deadline": 240.0, "provider_timeout": 90.0}
    assert APP.service_settings({"EBR_QUEUE_DEPTH": "3", "EBR_QUEUE_WAIT_SECONDS": "20"})["depth"] == 3
    assert APP.service_settings({"EBR_QUEUE_DEPTH": "30"})["depth"] == 30
    for bad in ({"EBR_QUEUE_DEPTH": "31"}, {"EBR_QUEUE_WAIT_SECONDS": "0"}, {"EBR_QUERY_DEADLINE_SECONDS": "5"}, {"EBR_PROVIDER_TIMEOUT_SECONDS": "x"},
                {"EBR_PROVIDER_TIMEOUT_SECONDS": "250", "EBR_QUERY_DEADLINE_SECONDS": "200"},  # one call longer than the whole question
                {"EBR_QUEUE_WAIT_SECONDS": "120", "EBR_QUERY_DEADLINE_SECONDS": "300", "EBR_PROVIDER_TIMEOUT_SECONDS": "100"}):  # worst case 520 s > the proxy's 430 s
        with pytest.raises(APP.StartupConfigError):
            APP.service_settings(bad)
    assert SV.PROVIDER_TIMEOUT_SECONDS + SV.QUERY_DEADLINE_SECONDS + SV.QUEUE_WAIT_SECONDS + 10 <= SV.PROXY_READ_TIMEOUT_SECONDS


def test_the_ollama_provider_is_built_with_the_ninety_second_call_timeout():
    provider = APP.build_provider({"EBR_OLLAMA_ENABLE": "1", "EBR_OLLAMA_MODEL": "some-model"})
    assert provider._timeout == 90.0
    assert APP.build_provider({}) is None
    assert APP.build_provider({"EBR_OLLAMA_ENABLE": "1", "EBR_OLLAMA_MODEL": "m", "EBR_PROVIDER_TIMEOUT_SECONDS": "45", "EBR_QUERY_DEADLINE_SECONDS": "100"})._timeout == 45.0


def test_the_entry_point_refuses_more_than_one_worker_and_unauthenticated_service_beyond_loopback():
    from ebr_api import __main__ as M
    assert M.enforce_single_worker({}) is None and M.enforce_single_worker({"WEB_CONCURRENCY": "1"}) is None
    for env in ({"WEB_CONCURRENCY": "2"}, {"UVICORN_WORKERS": "4"}, {"WEB_CONCURRENCY": "0"}):
        with pytest.raises(SystemExit, match="ONE worker"):
            M.enforce_single_worker(env)
    assert M.resolve_auth_mode({}, "127.0.0.1") == "off" and M.resolve_auth_mode({}, "localhost") == "off" and M.resolve_auth_mode({}, "[::1]") == "off"
    assert M.resolve_auth_mode({}, "0.0.0.0") == "required" and M.resolve_auth_mode({}, "10.0.0.5") == "required"  # beyond loopback, accounts are the default
    assert M.resolve_auth_mode({"EBR_AUTH_MODE": "required"}, "127.0.0.1") == "required"
    with pytest.raises(SystemExit, match="refused"):
        M.resolve_auth_mode({"EBR_AUTH_MODE": "off"}, "0.0.0.0")
    assert M.resolve_auth_mode({"EBR_AUTH_MODE": "off", "EBR_AUTH_OFF_ACKNOWLEDGED": "private-network-only"}, "0.0.0.0") == "off"
    with pytest.raises(SystemExit):
        M.resolve_auth_mode({"EBR_AUTH_MODE": "maybe"}, "127.0.0.1")
    with pytest.raises(APP.StartupConfigError):
        APP.create_app(None, env={"EBR_AUTH_MODE": "sometimes"}, use_environment=False, store=ST.SqliteStore(":memory:"))
