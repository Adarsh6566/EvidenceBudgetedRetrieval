"""The multi-user application on a real PostgreSQL: the HTTP API with the backend connected as the least-privilege RUNTIME role and administration as the ADMIN role,
two users end to end, and an account purge followed by a restore of an OLDER backup (the erasure log must remove the account again).
Runs only on the DISPOSABLE cluster (python deploy/db.py test on an isolated project).
"""

import json
import os
import threading

import pytest
from fastapi.testclient import TestClient

import api_support as A
import auth_support as S
import pg_roles_support as P
from auth_support import ORIGIN, PASSWORD, ingest, post
from ebr_api import admin as ADMIN
from ebr_api import auth as AU
from ebr_api import erasure_log as EL
from ebr_api import postgres_store as PGS
from ebr_api import roles as R
from ebr_api.app import create_app
from test_backup_restore import B, PG_URL, lab, live, url_for  # noqa: F401  (lab is a fixture)

needs_roles = pytest.mark.skipif(not (PG_URL and P.ALLOWED), reason=P.SKIP_REASON)
ASK = "What is the deployment region of Orion Gateway?"
ORION_US = "# Orion Gateway\n\nThe deployment region of Orion Gateway is us-east.\n\nThe service tier of Orion Gateway is tier-9."


class Cluster:
    """An application whose backend is the runtime role and whose administrator is the admin role, on a fresh schema."""

    def __init__(self, schema):
        self.clock = S.Clock()
        self.runtime = PGS.PostgresStore(P.conninfo_for(R.RUNTIME), schema=schema)
        self.admin = PGS.PostgresStore(P.conninfo_for(R.ADMIN), schema=schema)
        self.admin_auth = AU.AuthService(self.admin, now=self.clock, password_log2_n=4)
        self.auth = AU.AuthService(self.runtime, now=self.clock, password_log2_n=4, login_limiter=AU.RateLimiter(1000, 60), invite_limiter=AU.RateLimiter(1000, 60))
        self.app = create_app(A.provider(), store=self.runtime, use_environment=False, allowed_hosts=("testserver",), allowed_origins=("https://testserver",),
                              auth_mode="required", auth_service=self.auth, cookie_secure=True)

    def signup(self, email):
        client = TestClient(self.app, base_url="https://testserver")
        token = self.admin_auth.create_invite(email=email)  # only the admin role may create invitations
        assert post(client, "/auth/accept-invite", json={"token": token, "password": PASSWORD}).status_code == 201
        return client


@pytest.fixture
def cluster():
    P.provision_cluster()
    schema = P.new_schema_name("m_")
    P.prepare_schema(schema)
    yield Cluster(schema)
    P.drop_schema(schema)


@needs_roles
def test_two_users_end_to_end_with_the_backend_as_the_runtime_role(cluster):
    alice, bob = cluster.signup("alice@example.org"), cluster.signup("bob@example.org")
    ingest(alice, "Orion Gateway", A.ORION)
    ingest(bob, "Orion Gateway", ORION_US)
    a, b = post(alice, "/query", json={"question": ASK}).json(), post(bob, "/query", json={"question": ASK}).json()
    assert a["values"] == ["eu-central"] and b["values"] == ["us-east"]
    assert not any(w in json.dumps(a) for w in ("us-east", "tier-9")) and not any(w in json.dumps(b) for w in ("eu-central", "tier-2"))
    assert alice.get(f"/queries/{b['query_id']}").status_code == 404 and bob.get(f"/queries/{a['query_id']}").status_code == 404
    assert [q["query_id"] for q in alice.get("/queries").json()["queries"]] == [a["query_id"]]
    removed = alice.request("DELETE", f"/documents/{alice.get('/documents').json()['documents'][0]['doc_id']}?purge_history=true", headers=ORIGIN)
    assert removed.status_code == 200 and alice.get(f"/queries/{a['query_id']}").status_code == 404 and bob.get(f"/queries/{b['query_id']}").status_code == 200
    assert alice.request("DELETE", "/queries", headers=ORIGIN).json() == {"deleted": 0} and bob.request("DELETE", "/queries", headers=ORIGIN).json() == {"deleted": 1}


@needs_roles
def test_session_lifecycle_lockout_and_password_change_on_postgres(cluster):
    first = cluster.signup("a@example.org")
    anon = TestClient(cluster.app, base_url="https://testserver")
    for _ in range(AU.LOCK_AFTER):
        assert post(anon, "/auth/login", json={"email": "a@example.org", "password": "wrong wrong wrong"}).status_code == 401
    assert post(anon, "/auth/login", json={"email": "a@example.org", "password": PASSWORD}).status_code == 401  # locked
    cluster.clock.advance(minutes=15, seconds=1)
    second = TestClient(cluster.app, base_url="https://testserver")
    assert post(second, "/auth/login", json={"email": "a@example.org", "password": PASSWORD}).status_code == 200
    assert post(second, "/auth/password", json={"current_password": PASSWORD, "new_password": S.OTHER_PASSWORD}).status_code == 200
    assert second.get("/auth/me").status_code == 200 and first.get("/auth/me").status_code == 401  # the other session ended
    cluster.clock.advance(hours=13)
    assert second.get("/auth/me").status_code == 401  # idle past 12 hours
    lines = []
    assert ADMIN.main(["status"], env={"EBR_BACKUP_DIR": os.path.join(os.path.dirname(P.__file__), "nonexistent_backups")}, store=cluster.admin, out=lines.append) == 0 and "users" in lines[0]


@needs_roles
def test_two_users_asking_at_once_on_postgres_each_get_their_own_answer(cluster):
    alice, bob = cluster.signup("alice@example.org"), cluster.signup("bob@example.org")
    ingest(alice, "Orion Gateway", A.ORION)
    ingest(bob, "Orion Gateway", ORION_US)
    results = {}
    threads = [threading.Thread(target=lambda n=n, c=c: results.__setitem__(n, post(c, "/query", json={"question": ASK}).json())) for n, c in (("a", alice), ("b", bob))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert results["a"]["values"] == ["eu-central"] and results["b"]["values"] == ["us-east"] and results["a"]["query_id"] != results["b"]["query_id"]


@live
@needs_roles
def test_purging_an_account_then_restoring_an_older_backup_removes_it_again_and_its_sessions_stay_dead(lab, tmp_path):
    P.provision_cluster()
    clock = S.Clock()
    store = PGS.PostgresStore(url_for(lab.src))
    auth = AU.AuthService(store, now=clock, password_log2_n=4, login_limiter=AU.RateLimiter(1000, 60), invite_limiter=AU.RateLimiter(1000, 60))
    app = create_app(A.provider(), store=store, use_environment=False, allowed_hosts=("testserver",), allowed_origins=("https://testserver",), auth_mode="required",
                     auth_service=auth, cookie_secure=True)
    def signup(email):
        client = TestClient(app, base_url="https://testserver")
        assert post(client, "/auth/accept-invite", json={"token": auth.create_invite(email=email), "password": PASSWORD}).status_code == 201
        return client

    alice, bob = signup("alice@example.org"), signup("bob@example.org")
    ingest(alice, "Orion Gateway", A.ORION)
    ingest(bob, "Orion Gateway", ORION_US)
    post(alice, "/query", json={"question": ASK})
    post(bob, "/query", json={"question": ASK})
    older, _, _ = B.backup(lab.exec, lab.src, R.BACKUP, lab.dir, password=P.PASSWORDS[R.BACKUP])  # taken while alice still exists
    assert ADMIN.main(["purge-user", "--email", "alice@example.org", "--confirm", "alice@example.org"], env={"EBR_BACKUP_DIR": lab.dir}, store=store, out=lambda _: None) == 0
    assert alice.get("/documents").status_code == 401 and bob.get("/documents").status_code == 200  # live: alice is gone at once
    restored = lab.tag + "_old"
    report = B.restore(lab.exec, older, restored, lab.user)  # the OLD backup contains alice, her workspace, her documents, answers and session; the log removes them all
    assert report["erasures_replayed"] == 1 and report["privileges_reapplied"] is True
    after = PGS.PostgresStore(url_for(restored))
    assert after.user_by_email("alice@example.org") is None and after.user_by_email("bob@example.org") is not None
    with after._connect() as db:
        assert db.execute("SELECT count(*) AS n FROM sessions s JOIN users u ON u.user_id = s.user_id WHERE u.email = 'alice@example.org'").fetchone()["n"] == 0
        assert db.execute("SELECT count(*) AS n FROM documents").fetchone()["n"] == 3 + 1  # the lab's three legacy documents, and bob's
    revived = create_app(A.provider(), store=after, use_environment=False, allowed_hosts=("testserver",), allowed_origins=("https://testserver",), auth_mode="required",
                         auth_service=AU.AuthService(after, now=clock, password_log2_n=4), cookie_secure=True)
    alice_again = TestClient(revived, base_url="https://testserver")
    alice_again.cookies.set(S.COOKIE, alice.cookies.get(S.COOKIE))  # her old cookie, presented to the restored database
    assert alice_again.get("/documents").status_code == 401
    bob_again = TestClient(revived, base_url="https://testserver")
    bob_again.cookies.set(S.COOKIE, bob.cookies.get(S.COOKIE))
    assert bob_again.get("/documents").json()["documents"][0]["title"] == "Orion Gateway"  # bob's session and data survived the restore
    assert EL.ErasureLog(os.path.join(lab.dir, EL.LOG_NAME)).head()["count"] == 2
