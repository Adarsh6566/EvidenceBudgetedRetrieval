"""Regression tests for the findings of the independent security review: equal work on every failed login, no forgeable client address, a health check that can pass in
accounts mode, a bounded worker pool, a cached model probe, and refused (not queued) concurrent uploads.
"""

import json
import os
import re
import threading
import urllib.request

import pytest
from fastapi.testclient import TestClient

import api_support as A
import auth_support as S
from auth_support import ORIGIN, PASSWORD, Site, ingest, post
from ebr_api import admin as ADMIN
from ebr_api import app as APP
from ebr_api import auth as AU

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Counting:
    """A store wrapper that records the calls a login makes, to prove every failure path does the same work."""

    def __init__(self, store):
        self._store, self.calls = store, []

    def __getattr__(self, name):
        target = getattr(self._store, name)
        if not callable(target):
            return target

        def counted(*a, **k):
            self.calls.append(name)
            return target(*a, **k)

        return counted


@pytest.fixture
def site(tmp_path):
    return Site(tmp_path)


def test_every_failed_login_does_the_same_database_work_whatever_the_reason(site):
    site.signup("locked@example.org")
    site.signup("inactive@example.org")
    site.signup("normal@example.org")
    ADMIN.main(["deactivate", "--email", "inactive@example.org"], store=site.store, out=lambda _: None)
    for _ in range(AU.LOCK_AFTER):
        post(site.client(), "/auth/login", json={"email": "locked@example.org", "password": "wrong wrong wrong"})
    counting = Counting(site.store)
    auth = AU.AuthService(counting, now=site.clock, password_log2_n=4, login_limiter=AU.RateLimiter(1000, 60))
    shapes = {}
    for label, email, password in (("unknown", "ghost@example.org", PASSWORD), ("wrong", "normal@example.org", "wrong wrong wrong"), ("locked-right", "locked@example.org", PASSWORD),
                                   ("inactive-right", "inactive@example.org", PASSWORD)):
        counting.calls.clear()
        with pytest.raises(AU.AuthError):
            auth.login(email, password, "10.0.0.1")
        shapes[label] = list(counting.calls)
    assert len({tuple(v) for v in shapes.values()}) == 1, shapes  # the identical sequence of store operations, so the timing says nothing
    assert shapes["wrong"] == ["user_by_email", "record_login_failure", "set_lock", "audit"]
    user = site.store.user_by_email("locked@example.org")
    before = (user["failed_logins"], user["locked_until"])
    with pytest.raises(AU.AuthError):
        auth.login("locked@example.org", PASSWORD, "10.0.0.1")  # the RIGHT password on a locked account
    after = site.store.user_by_email("locked@example.org")
    assert (after["failed_logins"], after["locked_until"]) == before  # neither counts as a failure nor extends the lock, though it did the same writes
    assert site.store.user_by_email("normal@example.org")["failed_logins"] == 1  # while a wrong password on a real account really counts


def test_a_forged_forwarding_header_cannot_dodge_the_login_rate_limit(tmp_path):
    t = [0.0]
    site = Site(tmp_path, limiter=AU.RateLimiter(3, 60, clock=lambda: t[0]))
    site.signup("a@example.org")
    codes = [site.client().post("/auth/login", json={"email": "a@example.org", "password": "wrong wrong wrong"}, headers={**ORIGIN, "X-Forwarded-For": f"203.0.113.{i}"}).status_code
             for i in range(5)]
    assert codes == [401, 401, 401, 429, 429]  # a different "client address" in every request bought nothing


def test_the_event_loop_gets_a_larger_worker_pool_than_the_default_when_the_app_starts(site):
    import anyio.to_thread
    with TestClient(site.app, base_url="https://testserver") as started:
        assert started.get("/health").status_code == 200
        async def tokens():
            return anyio.to_thread.current_default_thread_limiter().total_tokens

        assert started.portal.call(tokens) == APP.THREAD_POOL == 64
    assert APP.MAX_QUEUE_DEPTH + 11 < APP.THREAD_POOL  # a full queue plus the running question leaves most of the pool free


def test_the_container_health_check_passes_against_the_public_health_body_in_required_mode(site, monkeypatch):
    monkeypatch.setenv("EBR_API_HOST", "172.30.252.2")  # the check reads where the backend listens and the host name it accepts from its own environment
    monkeypatch.setenv("EBR_API_ALLOWED_HOSTS", "ebr.example.org,www.example.org")
    text = open(os.path.join(ROOT, "compose.yaml"), encoding="utf-8").read()
    command = re.search(r'test: \["CMD", "python", "-c", "((?:[^"\\]|\\.)*)"\]', text)
    code = command.group(1).replace('\\"', '"')
    body = site.client().get("/health").json()
    assert body["status"] and body["api_version"] and body["store"]

    class Reply:
        def read(self):
            return json.dumps({**body, "store": "postgresql"}).encode()  # as in production

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    real = urllib.request.urlopen
    asked = []
    urllib.request.urlopen = lambda request, *a, **k: asked.append((request.full_url, request.get_header("Host"))) or Reply()
    try:
        with pytest.raises(SystemExit) as passed:
            exec(code, {})
        assert passed.value.code == 0  # healthy, so the frontend that waits for the backend can start in accounts mode
        assert asked == [("http://172.30.252.2:8731/health", "ebr.example.org")]  # asked at its own network address, with the first host name it allows (else it would answer 421)
    finally:
        urllib.request.urlopen = real


def test_the_model_server_is_asked_at_most_once_every_few_seconds_however_often_health_is_called(tmp_path):
    asked = []
    base = type(A.provider())

    class Listing(base):
        def list_models(self):
            asked.append(1)
            return ["fake-api-model"]

    site = Site(tmp_path, provider=Listing(A.CONFIG, {"analyse": A.analyse, "read": A.read}))
    client = site.client()
    for _ in range(20):
        assert client.get("/health").json()["status"] == "ok"
    assert len(asked) == 1
    site.service._probe_clock = lambda: site.service._probe_at + 6  # past the probe's lifetime
    client.get("/health")
    assert len(asked) == 2


def test_a_second_upload_while_the_first_is_still_being_processed_is_refused_not_queued(site):
    alice = site.signup("a@example.org")
    ws = site.store.user_by_email("a@example.org")["workspace_id"]
    runtime = site.service.registry.get(ws)
    assert runtime.write_lock.acquire(blocking=False)  # another request of the same user is in the middle of an ingest
    outcome = []
    try:
        thread = threading.Thread(target=lambda: outcome.append(post(alice, "/documents", json={"title": "t", "text": "A fact is here."})))
        thread.start()
        thread.join(5)
        bob = site.signup("b@example.org")
        assert ingest(bob, "Other", "Another fact is here.")["created"] is True  # one user's busy workspace never blocks another's
    finally:
        runtime.write_lock.release()
    refused = outcome[0]
    assert refused.status_code == 429 and refused.json()["detail"]["code"] == "workspace_busy" and refused.headers["retry-after"] == "2"
    assert post(alice, "/documents", json={"title": "t", "text": "A fact is here."}).status_code == 201  # and it works once the first is done
    assert site.store.counts(workspace_id=ws)["documents"] == 1
