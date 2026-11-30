"""Accounts and sessions through the HTTP API in ``required`` mode: default-deny, cookies, CSRF, invitations, lockout, rate limits, expiry, revocation,
and what each of two users can and cannot see. Real application, real (SQLite) store, a controllable clock; no network.
"""

import json

import pytest
from fastapi.routing import APIRoute

import api_support as A
import auth_support as S
from auth_support import ORIGIN, PASSWORD, Site, delete, ingest, post
from ebr_api import admin as ADMIN
from ebr_api import app as APP
from ebr_api import auth as AU
from ebr_api import erasure_log as EL

ASK = "What is the deployment region of Orion Gateway?"
ORION_US = "# Orion Gateway\n\nThe deployment region of Orion Gateway is us-east.\n\nThe service tier of Orion Gateway is tier-9."
EXPECTED_PUBLIC = {"/health", "/auth/login", "/auth/accept-invite", "/auth/accept-reset"}


@pytest.fixture
def site(tmp_path):
    return Site(tmp_path)


# --------------------------------------------------------------------------- default deny


def test_the_public_routes_are_exactly_the_pinned_ones_and_every_other_route_needs_a_session(site):
    assert APP.PUBLIC_PATHS == EXPECTED_PUBLIC
    client = site.client()
    routes = [r for r in site.app.routes if isinstance(r, APIRoute)]
    paths = {r.path for r in routes}
    assert EXPECTED_PUBLIC <= paths and {"/documents", "/query", "/queries", "/queries/{query_id}", "/documents/{doc_id}", "/status", "/auth/me", "/auth/logout", "/auth/password"} <= paths
    checked = 0
    for route in routes:
        url = route.path.replace("{doc_id}", "d_000000000001").replace("{query_id}", "1")
        for method in route.methods - {"HEAD", "OPTIONS"}:
            response = client.request(method, url, headers=ORIGIN)
            if route.path in EXPECTED_PUBLIC:
                assert response.status_code != 401 or response.json()["detail"]["code"] == "invalid_credentials", (method, route.path)
            else:
                assert response.status_code == 401 and response.json()["detail"]["code"] == "not_authenticated", (method, route.path, response.status_code)
                checked += 1
    assert checked == 12  # every method of every non-public route (a new route changes this number on purpose)


def test_a_forged_or_garbage_session_cookie_is_refused_and_unknown_paths_reveal_nothing(site):
    client = site.client()
    for cookie in ("", "x", "a" * 500, "' OR 1=1 --", S.COOKIE, site.auth._now().isoformat()):
        client.cookies.clear()
        client.cookies.set(S.COOKIE, cookie)
        assert client.get("/documents").status_code == 401
    assert site.client().get("/nope").status_code == 404 and site.client().get("/docs").status_code == 404 and site.client().get("/openapi.json").status_code == 404


def test_the_public_health_check_says_only_whether_the_service_is_up(site):
    body = site.client().get("/health").json()
    assert set(body) == {"status", "store", "api_version", "protections"} and body["status"] == "ok" and "authentication" in body["protections"]
    assert not any(word in json.dumps(body) for word in ("fake-api-model", "corpus_version", "documents", "waiting"))


# --------------------------------------------------------------------------- cookies and CSRF


def test_the_session_cookie_is_host_only_http_only_secure_and_same_site(site):
    client = site.client()
    response = post(client, "/auth/accept-invite", json={"token": site.invite("a@example.org"), "password": PASSWORD})
    header = response.headers["set-cookie"].lower()
    assert header.startswith("__host-ebr_session=") and "httponly" in header and "secure" in header and "samesite=lax" in header and "path=/" in header
    assert "domain=" not in header and f"max-age={AU.SESSION_ABSOLUTE_SECONDS}" in header
    token = client.cookies.get(S.COOKIE)
    assert len(token) >= 40 and token not in response.text  # the token is only in the cookie, never in the body
    stored = site.store.session_principal(AU.token_hash(token), now=site.auth._stamp(), idle_cutoff="0", touch_before="0")
    assert stored["email"] == "a@example.org"
    with site.store._connect() as db:
        assert token not in " ".join(str(v) for row in db.execute("SELECT * FROM sessions") for v in row)  # only the hash is stored
    assert client.get("/auth/me").json()["user"]["email"] == "a@example.org"


def test_state_changing_requests_need_an_allowed_origin_even_with_a_valid_session(site):
    alice = site.signup("a@example.org")
    for method, path, body in (("POST", "/documents", {"title": "t", "text": "A fact is here."}), ("POST", "/query", {"question": ASK}), ("DELETE", "/queries", None),
                               ("DELETE", "/documents/d_000000000001", None), ("POST", "/auth/logout", None), ("POST", "/auth/password", {"current_password": PASSWORD, "new_password": "x" * 14})):
        missing = alice.request(method, path, json=body)
        assert missing.status_code == 403 and missing.json()["detail"]["code"] == "origin_required", (method, path)
        foreign = alice.request(method, path, json=body, headers={"Origin": "https://evil.example"})
        assert foreign.status_code == 403 and foreign.json()["detail"]["code"] == "origin_not_allowed", (method, path)
    assert alice.get("/documents").status_code == 200  # reading needs no Origin (same-origin GETs do not send one)
    assert site.store.global_counts()["documents"] == 0  # nothing got through
    login = site.client().post("/auth/login", json={"email": "a@example.org", "password": PASSWORD})
    assert login.status_code == 403 and login.json()["detail"]["code"] == "origin_required"  # login is state-changing too


def test_a_form_style_post_cannot_carry_the_body(site):
    alice = site.signup("a@example.org")
    response = alice.post("/documents", data={"title": "t", "text": "A fact is here."}, headers=ORIGIN)
    assert response.status_code == 422 and site.store.global_counts()["documents"] == 0


# --------------------------------------------------------------------------- invitations


def test_an_invitation_creates_the_account_once_and_a_replay_is_refused_like_any_bad_link(site):
    token = site.invite("new@example.org")
    first = post(site.client(), "/auth/accept-invite", json={"token": token, "password": PASSWORD, "display_name": "  New Person "})
    assert first.status_code == 201 and first.json()["user"] == {"email": "new@example.org", "display_name": "New Person", "role": "member", "local": False}
    replay = post(site.client(), "/auth/accept-invite", json={"token": token, "password": "something else entirely", "display_name": ""})
    unknown = post(site.client(), "/auth/accept-invite", json={"token": "no-such-token", "password": PASSWORD})
    assert replay.status_code == unknown.status_code == 400 and replay.json() == unknown.json() and replay.json()["detail"]["code"] == "invalid_invite"
    assert site.store.global_counts()["users"] == 1


def test_an_expired_invitation_and_a_deleted_one_look_exactly_like_an_unknown_one(site):
    token, other = site.invite("late@example.org"), site.invite("gone@example.org")
    site.store.revoke_invite(next(i["invite_id"] for i in site.store.list_invites() if i["email"] == "gone@example.org"))
    site.clock.advance(days=AU.INVITE_DAYS, seconds=1)
    bodies = [post(site.client(), "/auth/accept-invite", json={"token": t, "password": PASSWORD}) for t in (token, other, "x" * 43)]
    assert {r.status_code for r in bodies} == {400} and len({r.text for r in bodies}) == 1
    assert site.store.global_counts()["users"] == 0


def test_a_weak_password_is_refused_without_using_up_the_invitation(site):
    token = site.invite("weak@example.org")
    for bad in ("short", "password1234", "weak@example.org", "aaaaaaaaaaaaaaaa", "x" * 200):
        response = post(site.client(), "/auth/accept-invite", json={"token": token, "password": bad})
        assert response.status_code == 422 and response.json()["detail"]["code"] == "weak_password", bad
    assert post(site.client(), "/auth/accept-invite", json={"token": token, "password": PASSWORD}).status_code == 201  # still usable


def test_a_token_in_a_url_query_or_an_unknown_field_is_not_accepted(site):
    token = site.invite("q@example.org")
    assert post(site.client(), f"/auth/accept-invite?token={token}", json={"password": PASSWORD}).status_code == 422
    assert post(site.client(), "/auth/accept-invite", json={"token": token, "password": PASSWORD, "role": "admin"}).status_code == 422  # a role cannot be chosen by the invitee
    assert site.store.global_counts()["users"] == 0


def test_inviting_an_address_that_has_an_account_is_refused_and_a_race_creates_one_account(site):
    site.signup("a@example.org")
    with pytest.raises(Exception):
        site.invite("A@Example.org")
    token = site.invite("b@example.org")
    again = site.auth.create_invite(email="b@example.org")  # two open invitations for one address are allowed; only one account can come of them
    assert post(site.client(), "/auth/accept-invite", json={"token": token, "password": PASSWORD}).status_code == 201
    assert post(site.client(), "/auth/accept-invite", json={"token": again, "password": PASSWORD}).status_code == 400
    assert site.store.global_counts()["users"] == 2


# --------------------------------------------------------------------------- login, lockout, rate limits


def test_every_login_failure_is_the_same_answer_and_the_account_locks_then_recovers(site):
    site.signup("a@example.org")
    anon = site.client()
    unknown = post(anon, "/auth/login", json={"email": "ghost@example.org", "password": PASSWORD})
    wrong = post(anon, "/auth/login", json={"email": "a@example.org", "password": "not the password"})
    assert unknown.status_code == wrong.status_code == 401 and unknown.json() == wrong.json() and wrong.json()["detail"]["code"] == "invalid_credentials"
    for _ in range(AU.LOCK_AFTER - 1):
        post(anon, "/auth/login", json={"email": "a@example.org", "password": "not the password"})
    locked = post(anon, "/auth/login", json={"email": "a@example.org", "password": PASSWORD})  # the right password, but the account is locked
    assert locked.status_code == 401 and locked.json() == wrong.json()
    site.clock.advance(minutes=14)
    assert post(anon, "/auth/login", json={"email": "a@example.org", "password": PASSWORD}).status_code == 401  # still locked
    site.clock.advance(minutes=1, seconds=1)
    assert post(anon, "/auth/login", json={"email": "a@example.org", "password": PASSWORD}).status_code == 200  # 15 minutes after the lock
    assert site.store.user_by_email("a@example.org")["failed_logins"] == 0
    events = [(e["event"], e["detail"]) for e in site.store.list_audit(50)]
    assert ("login_ok", "") in events and any(e == "login_failed" and d.startswith("wrong_password;locked=900s") for e, d in events)


def test_repeated_failures_lock_for_longer_and_an_administrator_can_unlock(site):
    site.signup("a@example.org")
    anon = site.client()
    for _ in range(AU.LOCK_AFTER + 1):
        post(anon, "/auth/login", json={"email": "a@example.org", "password": "nope nope nope"})
    assert site.store.user_by_email("a@example.org")["locked_until"] > site.auth._stamp()
    lines = []
    assert ADMIN.main(["unlock", "--email", "a@example.org"], store=site.store, out=lines.append) == 0
    assert post(anon, "/auth/login", json={"email": "a@example.org", "password": PASSWORD}).status_code == 200


def test_login_attempts_are_rate_limited_per_client_with_a_retry_after(tmp_path):
    t = [0.0]
    site = Site(tmp_path, limiter=AU.RateLimiter(3, 60, clock=lambda: t[0]))
    site.signup("a@example.org")
    anon = site.client()
    codes = [post(anon, "/auth/login", json={"email": "a@example.org", "password": "wrong wrong wrong"}).status_code for _ in range(3)]
    limited = post(anon, "/auth/login", json={"email": "a@example.org", "password": PASSWORD})
    assert codes == [401, 401, 401] and limited.status_code == 429 and limited.json()["detail"]["code"] == "rate_limited"
    assert 1 <= int(limited.headers["retry-after"]) <= 61
    t[0] = 61.0
    assert post(anon, "/auth/login", json={"email": "a@example.org", "password": PASSWORD}).status_code == 200  # waiting it out works
    assert any(e["event"] == "rate_limited" for e in site.store.list_audit(50))


def test_a_deactivated_account_cannot_log_in_or_keep_a_session_and_reactivation_restores_login(site):
    alice = site.signup("a@example.org")
    assert ADMIN.main(["deactivate", "--email", "a@example.org"], store=site.store, out=lambda _: None) == 0
    assert alice.get("/auth/me").status_code == 401
    assert post(site.client(), "/auth/login", json={"email": "a@example.org", "password": PASSWORD}).status_code == 401
    ADMIN.main(["reactivate", "--email", "a@example.org"], store=site.store, out=lambda _: None)
    assert post(site.client(), "/auth/login", json={"email": "a@example.org", "password": PASSWORD}).status_code == 200


# --------------------------------------------------------------------------- session lifetime


def test_a_session_expires_after_twelve_idle_hours_but_activity_keeps_it_alive_until_the_absolute_limit(site):
    alice = site.signup("a@example.org")
    for _ in range(3):  # 11 hours apart: each use refreshes the idle clock
        site.clock.advance(hours=11)
        assert alice.get("/auth/me").status_code == 200
    site.clock.advance(hours=12, seconds=1)
    assert alice.get("/auth/me").status_code == 401  # idle for more than 12 hours
    again = site.login("a@example.org")
    for _ in range(30):  # 11 hours apart for 330 hours: always active, but 14 days (336 h) is the end
        site.clock.advance(hours=11)
        assert again.get("/auth/me").status_code == 200
    site.clock.advance(hours=11)
    assert again.get("/auth/me").status_code == 401  # past the absolute limit although it was in constant use


def test_logout_ends_only_this_session_and_clears_the_cookie(site):
    first = site.signup("a@example.org")
    second = site.login("a@example.org")
    response = post(first, "/auth/logout")
    assert response.status_code == 200 and "max-age=0" in response.headers["set-cookie"].lower()
    assert first.get("/auth/me").status_code == 401 and second.get("/auth/me").status_code == 200


def test_revoking_sessions_from_the_admin_tooling_ends_them_at_once(site):
    alice, again = site.signup("a@example.org"), None
    again = site.login("a@example.org")
    assert ADMIN.main(["revoke-sessions", "--email", "a@example.org"], store=site.store, out=lambda _: None) == 0
    assert alice.get("/documents").status_code == 401 and again.get("/documents").status_code == 401


def test_changing_the_password_needs_the_old_one_ends_other_sessions_and_keeps_this_one(site):
    first = site.signup("a@example.org")
    second = site.login("a@example.org")
    assert post(first, "/auth/password", json={"current_password": "wrong password!", "new_password": S.OTHER_PASSWORD}).status_code == 401
    assert post(first, "/auth/password", json={"current_password": PASSWORD, "new_password": "short"}).status_code == 422
    assert post(first, "/auth/password", json={"current_password": PASSWORD, "new_password": S.OTHER_PASSWORD}).status_code == 200
    assert first.get("/auth/me").status_code == 200 and second.get("/auth/me").status_code == 401
    assert post(site.client(), "/auth/login", json={"email": "a@example.org", "password": PASSWORD}).status_code == 401
    assert post(site.client(), "/auth/login", json={"email": "a@example.org", "password": S.OTHER_PASSWORD}).status_code == 200


def test_a_reset_link_sets_a_new_password_ends_every_session_and_works_once(site):
    alice = site.signup("a@example.org")
    token = site.invite("a@example.org", purpose="reset")
    assert post(site.client(), "/auth/accept-invite", json={"token": token, "password": S.OTHER_PASSWORD}).status_code == 400  # a reset link is not an invitation
    assert post(site.client(), "/auth/accept-reset", json={"token": token, "password": S.OTHER_PASSWORD}).status_code == 200
    assert alice.get("/auth/me").status_code == 401
    assert post(site.client(), "/auth/login", json={"email": "a@example.org", "password": S.OTHER_PASSWORD}).status_code == 200
    assert post(site.client(), "/auth/accept-reset", json={"token": token, "password": PASSWORD}).status_code == 400  # replayed


# --------------------------------------------------------------------------- two users


def two_users(site):
    alice, bob = site.signup("alice@example.org"), site.signup("bob@example.org")
    ingest(alice, "Orion Gateway", A.ORION)
    ingest(bob, "Orion Gateway", ORION_US)
    return alice, bob


def test_each_user_gets_answers_and_citations_only_from_their_own_documents(site):
    alice, bob = two_users(site)
    a, b = post(alice, "/query", json={"question": ASK}).json(), post(bob, "/query", json={"question": ASK}).json()
    assert a["values"] == ["eu-central"] and b["values"] == ["us-east"] and a["corpus_version"] != b["corpus_version"]
    for answer, forbidden in ((a, ("us-east", "tier-9")), (b, ("eu-central", "tier-2"))):
        assert not any(word in json.dumps(answer) for word in forbidden)
    assert [d["title"] for d in alice.get("/documents").json()["documents"]] == ["Orion Gateway"] == [d["title"] for d in bob.get("/documents").json()["documents"]]
    assert alice.get("/documents").json()["corpus_version"] != bob.get("/documents").json()["corpus_version"]


def test_a_query_id_of_another_user_is_indistinguishable_from_an_unused_one(site):
    alice, bob = two_users(site)
    mine = post(alice, "/query", json={"question": ASK}).json()["query_id"]
    theirs = post(bob, "/query", json={"question": ASK}).json()["query_id"]
    assert alice.get(f"/queries/{mine}").status_code == 200 and bob.get(f"/queries/{theirs}").status_code == 200
    foreign, missing = alice.get(f"/queries/{theirs}"), alice.get("/queries/99999")
    assert foreign.status_code == missing.status_code == 404 and foreign.json()["detail"]["code"] == missing.json()["detail"]["code"] == "not_found"
    assert foreign.json()["detail"]["message"].replace(str(theirs), "N") == missing.json()["detail"]["message"].replace("99999", "N")
    assert [q["query_id"] for q in alice.get("/queries").json()["queries"]] == [mine] and [q["query_id"] for q in bob.get("/queries").json()["queries"]] == [theirs]
    assert delete(alice, f"/queries/{theirs}").status_code == 404 and bob.get(f"/queries/{theirs}").status_code == 200


def test_a_workspace_cannot_be_named_in_a_request_in_any_way(site):
    alice, bob = two_users(site)
    bob_ws = site.store.user_by_email("bob@example.org")["workspace_id"]
    for path, body in (("/documents", {"title": "t", "text": "A fact is here.", "workspace_id": bob_ws}), ("/query", {"question": ASK, "workspace_id": bob_ws})):
        assert post(alice, path, json=body).status_code == 422
    mine = alice.get("/documents").json()
    assert alice.get(f"/documents?workspace_id={bob_ws}").json() == mine  # an unknown query parameter changes nothing
    assert alice.get("/documents", headers={"X-Workspace-Id": bob_ws}).json() == mine and mine != bob.get("/documents").json()
    assert alice.get(f"/queries?workspace_id={bob_ws}").json()["queries"] == []
    assert site.store.counts(workspace_id=bob_ws)["documents"] == 1  # nothing of alice's activity landed in bob's workspace


def test_deleting_documents_and_history_acts_only_on_the_callers_own_data(site):
    alice, bob = two_users(site)
    doc = alice.get("/documents").json()["documents"][0]["doc_id"]  # the same public id exists in both workspaces? no: different text, different id
    bob_doc = bob.get("/documents").json()["documents"][0]["doc_id"]
    assert delete(alice, f"/documents/{bob_doc}").status_code == 404 and len(bob.get("/documents").json()["documents"]) == 1
    qa = post(alice, "/query", json={"question": ASK}).json()["query_id"]
    qb = post(bob, "/query", json={"question": ASK}).json()["query_id"]
    removed = delete(alice, f"/documents/{doc}?purge_history=true").json()
    assert removed["purged_history"] is True and alice.get(f"/queries/{qa}").status_code == 404 and bob.get(f"/queries/{qb}").status_code == 200
    assert post(alice, "/query", json={"question": ASK}).status_code == 409  # no documents left: refused, nothing stored
    ingest(alice, "Orion Gateway", A.ORION)
    q2 = post(alice, "/query", json={"question": ASK}).json()["query_id"]
    assert delete(bob, "/queries").json()["deleted"] == 1 and alice.get(f"/queries/{q2}").status_code == 200  # bob's clear-history leaves alice's
    assert alice.get("/queries").json()["queries"] and bob.get("/queries").json()["queries"] == []
    assert delete(alice, f"/queries/{q2}").json() == {"deleted": q2} and delete(alice, f"/queries/{q2}").status_code == 404


def test_the_same_document_in_both_workspaces_is_two_documents_and_one_users_delete_leaves_the_other(site):
    alice, bob = site.signup("alice@example.org"), site.signup("bob@example.org")
    a, b = ingest(alice, "Orion Gateway", A.ORION), ingest(bob, "Orion Gateway", A.ORION)
    assert a["doc_id"] == b["doc_id"] and a["created"] is True and b["created"] is True  # not "already exists": bob's copy is bob's
    assert delete(alice, f"/documents/{a['doc_id']}").status_code == 200
    assert post(alice, "/query", json={"question": ASK}).status_code == 409 and post(bob, "/query", json={"question": ASK}).json()["values"] == ["eu-central"]


def test_the_status_endpoint_reports_the_callers_own_workspace_and_the_queue(site):
    alice, bob = two_users(site)
    status = alice.get("/status").json()
    assert status["documents"] == 1 and status["user"]["email"] == "alice@example.org" and status["queue"]["depth"] == 10 and status["auth_mode"] == "required"
    assert "workspace_id" not in json.dumps(status)
    assert site.client().get("/status").status_code == 401


# --------------------------------------------------------------------------- deleting an account


def test_purging_an_account_ends_its_sessions_removes_its_data_logs_the_erasure_and_leaves_others_alone(site, tmp_path):
    alice, bob = two_users(site)
    qa = post(alice, "/query", json={"question": ASK}).json()["query_id"]
    post(bob, "/query", json={"question": ASK})
    alice_ws = site.store.user_by_email("alice@example.org")["workspace_id"]
    lines = []
    env = {"EBR_BACKUP_DIR": str(tmp_path / "backups")}
    with pytest.raises(SystemExit):
        ADMIN.main(["purge-user", "--email", "alice@example.org", "--confirm", "wrong@example.org"], env=env, store=site.store, out=lines.append)
    assert site.store.user_by_email("alice@example.org") is not None  # a wrong confirmation changes nothing
    assert ADMIN.main(["purge-user", "--email", "alice@example.org", "--confirm", "alice@example.org"], env=env, store=site.store, out=lines.append) == 0
    assert alice.get("/documents").status_code == 401 and alice.get(f"/queries/{qa}").status_code == 401  # the session died with the account
    assert site.store.counts(workspace_id=alice_ws) == {"documents": 0, "chunks": 0, "queries": 0} and site.store.user_by_email("alice@example.org") is None
    log = EL.ErasureLog(str(tmp_path / "backups" / "erasures.log"))
    assert [e["event"] for e in log.read()[0]] == ["intent", "done"] and log.read()[0][0]["workspace_id"] == alice_ws
    assert bob.get("/documents").json()["documents"] and bob.get("/queries").json()["queries"]
    reborn = site.signup("alice@example.org")  # the address can be invited again, and starts EMPTY: nothing of the old account comes back
    assert reborn.get("/documents").json()["documents"] == [] and reborn.get("/queries").json()["queries"] == []
    assert not any("alice" in e["detail"] for e in site.store.list_audit(100))


def test_no_stored_audit_line_contains_a_password_token_or_address(site):
    alice = site.signup("alice@example.org")
    post(site.client(), "/auth/login", json={"email": "alice@example.org", "password": "wrong wrong wrong"})
    post(site.client(), "/auth/login", json={"email": "attacker-typed@example.org", "password": "wrong wrong wrong"})
    post(alice, "/auth/logout")
    dump = json.dumps(site.store.list_audit(100))
    for secret in (PASSWORD, "wrong wrong wrong", "attacker-typed", "alice@example.org", "@"):
        assert secret not in dump, secret
    with site.store._connect() as db:
        assert db.execute("SELECT count(*) FROM audit_log").fetchone()[0] >= 4


# --------------------------------------------------------------------------- local mode


def test_local_single_user_mode_has_no_accounts_and_needs_no_origin(tmp_path):
    client, _, service = A.make_client(tmp_path)
    assert client.get("/auth/me").json() == {"user": {"email": "local@localhost", "display_name": "Local user", "role": "admin", "local": True}, "auth_mode": "off"}
    for path, body in (("/auth/login", {"email": "a@b.cc", "password": "x"}), ("/auth/accept-invite", {"token": "t", "password": "x"}), ("/auth/accept-reset", {"token": "t", "password": "x"})):
        assert client.post(path, json=body).status_code == 404
    assert client.post("/documents", json={"title": "t", "text": "A fact is here."}).status_code == 201  # no Origin, no session
    assert client.get("/health").json()["corpus_version"] != "empty" and client.get("/docs").status_code == 200
