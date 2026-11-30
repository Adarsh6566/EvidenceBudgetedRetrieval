"""Sessions, invitations, lockout, audit and account administration at the STORE level, on SQLite, PostgreSQL, and PostgreSQL connected as the runtime/admin roles
(so the privilege matrix is proven sufficient for exactly these operations, and an administrator-only operation really needs the administrator role).
"""

import threading

import pytest

from ebr_api import ids as IDS
from ebr_api import store as ST
from test_workspace_isolation import STAMP, world  # noqa: F401  (world is a fixture)

NOW = "2026-11-20T09:00:00+00:00"
LATER = "2026-11-20T10:00:00+00:00"
FUTURE = "2026-11-27T09:00:00+00:00"
PAST = "2026-11-19T09:00:00+00:00"
EARLY = "2026-11-20T08:00:00+00:00"
H64 = lambda c: c * 64  # noqa: E731


def new_invite(world, email="carol@example.org", token=None, purpose="invite", expires=FUTURE, role="member"):
    token = token or H64("a")
    world.admin.create_invite(invite_id=token[:8], token_hash=token, purpose=purpose, email=email, role=role, created_by=None, created_at=NOW, expires_at=expires)
    return token


def accept(world, token, now=LATER, password="hash-of-a-password"):
    return world.store.accept_invite(token_hash=token, now=now, password_hash=password)


# --------------------------------------------------------------------------- invitations


def test_accepting_an_invitation_creates_the_account_and_workspace_and_consumes_it_once(world):
    token = new_invite(world, "Carol@Example.org")
    assert world.store.invite_email(token, LATER) == "carol@example.org"
    made = accept(world, token)
    assert made["email"] == "carol@example.org" and made["role"] == "member" and IDS.WORKSPACE_ID_RE.match(made["workspace_id"])
    user = world.store.user_by_email("carol@example.org")
    assert user["user_id"] == made["user_id"] and user["workspace_id"] == made["workspace_id"] and user["password_hash"] == "hash-of-a-password"
    assert world.store.invite_email(token, LATER) is None
    with pytest.raises(ST.InvalidInvite):
        accept(world, token)  # replay
    assert [i["used_at"] for i in world.admin.list_invites() if i["email"] == "carol@example.org"] == [LATER]


@pytest.mark.parametrize("case", ["unknown", "expired", "wrong_purpose", "revoked"])
def test_an_invitation_that_is_unknown_expired_of_the_wrong_kind_or_revoked_is_refused_the_same_way(world, case):
    token = H64("b")
    if case == "expired":
        new_invite(world, token=token, expires=PAST)
    elif case == "wrong_purpose":
        new_invite(world, "alice@example.org", token=token, purpose="reset")  # a reset link is not an invitation
    elif case == "revoked":
        new_invite(world, token=token)
        assert world.admin.revoke_invite(token[:8]) is True
    with pytest.raises(ST.InvalidInvite):
        accept(world, token)
    assert world.store.invite_email(token, LATER) is None and world.admin.global_counts()["users"] == 2  # only the two fixture accounts


def test_an_account_created_in_between_makes_the_acceptance_fail_and_leaves_the_invitation_unused(world):
    token = new_invite(world, "dave@example.org")
    world.store.create_user_with_workspace(email="dave@example.org", password_hash="x", created_at=NOW)
    with pytest.raises(ST.DuplicateEmail):
        accept(world, token)
    assert world.admin.list_invites()[0]["used_at"] is None  # the whole acceptance rolled back, including consuming the invitation
    assert world.admin.global_counts()["workspaces"] == 4  # the legacy one, the two fixtures and dave's own: no orphan workspace from the failed attempt


def test_many_simultaneous_acceptances_of_one_invitation_create_exactly_one_account(world):
    token = new_invite(world, "erin@example.org")
    outcomes = []

    def go():
        try:
            outcomes.append(accept(world, token)["user_id"])
        except (ST.InvalidInvite, ST.DuplicateEmail) as exc:
            outcomes.append(type(exc).__name__)

    threads = [threading.Thread(target=go) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(1 for o in outcomes if o.startswith("u_")) == 1 and len(outcomes) == 8
    assert sum(1 for u in world.admin.list_users() if u["email"] == "erin@example.org") == 1


def test_inviting_rules_an_existing_address_cannot_be_invited_and_a_reset_needs_an_account(world):
    with pytest.raises(ST.DuplicateEmail):
        new_invite(world, "alice@example.org")
    with pytest.raises(ValueError):
        new_invite(world, "nobody@example.org", purpose="reset")
    new_invite(world, "alice@example.org", purpose="reset", token=H64("c"))  # fine: an account exists


# --------------------------------------------------------------------------- reset links


def test_a_reset_sets_the_password_clears_the_lock_ends_every_session_and_works_once(world):
    world.store.create_session(token_hash=H64("1"), user_id=world.user_a, created_at=NOW, expires_at=FUTURE)
    world.store.create_session(token_hash=H64("2"), user_id=world.user_a, created_at=NOW, expires_at=FUTURE)
    world.store.record_login_failure(world.user_a)
    world.store.set_lock(world.user_a, FUTURE)
    token = new_invite(world, "alice@example.org", purpose="reset")
    done = world.store.accept_reset(token_hash=token, now=LATER, password_hash="new-hash")
    assert done["user_id"] == world.user_a
    user = world.store.user_by_id(world.user_a)
    assert user["password_hash"] == "new-hash" and user["failed_logins"] == 0 and user["locked_until"] is None
    assert world.store.session_principal(H64("1"), now=LATER, idle_cutoff=EARLY, touch_before=NOW) is None
    with pytest.raises(ST.InvalidInvite):
        world.store.accept_reset(token_hash=token, now=LATER, password_hash="again")
    assert world.store.user_by_id(world.user_b)["password_hash"] == "x"  # nobody else's password moved


# --------------------------------------------------------------------------- sessions


def test_a_session_resolves_to_its_account_until_it_expires_idles_or_the_account_is_deactivated(world):
    world.store.create_session(token_hash=H64("1"), user_id=world.user_a, created_at=NOW, expires_at=FUTURE)
    look = lambda token=H64("1"), now=LATER, idle=EARLY, touch=NOW: world.store.session_principal(token, now=now, idle_cutoff=idle, touch_before=touch)  # noqa: E731
    found = look()
    assert found["user_id"] == world.user_a and found["workspace_id"] == world.a and found["email"] == "alice@example.org" and found["role"] == "member"
    assert look(token=H64("9")) is None
    assert look(now=FUTURE) is None  # past the absolute expiry
    assert look(idle="2026-11-20T09:30:00+00:00") is None  # last seen before the idle cutoff
    assert world.admin.set_user_active(world.user_a, False) is True and look() is None  # deactivated: the row may exist, the session is dead
    assert world.admin.set_user_active(world.user_a, True) is True


def test_using_a_session_refreshes_its_idle_clock_only_when_it_is_stale(world):
    world.store.create_session(token_hash=H64("1"), user_id=world.user_a, created_at=NOW, expires_at=FUTURE)
    world.store.session_principal(H64("1"), now=LATER, idle_cutoff=EARLY, touch_before="2026-11-20T09:30:00+00:00")  # last seen 09:00 < 09:30: refreshed to 10:00
    assert world.scalar("SELECT last_seen_at FROM sessions WHERE token_hash = ?", H64("1")) == LATER
    world.store.session_principal(H64("1"), now="2026-11-20T10:01:00+00:00", idle_cutoff=EARLY, touch_before="2026-11-20T09:56:00+00:00")  # seen 10:00 is newer: left alone
    assert world.scalar("SELECT last_seen_at FROM sessions WHERE token_hash = ?", H64("1")) == LATER


def test_ending_sessions_one_all_but_one_expired_and_with_the_account(world):
    for n, user in (("1", world.user_a), ("2", world.user_a), ("3", world.user_a), ("4", world.user_b)):
        world.store.create_session(token_hash=H64(n), user_id=user, created_at=NOW, expires_at=FUTURE if n != "3" else PAST)
    assert world.store.delete_session(H64("1")) is True and world.store.delete_session(H64("1")) is False
    assert world.store.delete_user_sessions(world.user_a, except_hash=H64("2")) == 1  # keeps "2", ends "3"; bob's is not touched
    assert world.scalar("SELECT count(*) FROM sessions") == 2
    world.store.create_session(token_hash=H64("5"), user_id=world.user_a, created_at=NOW, expires_at=PAST)
    assert world.store.purge_expired_sessions(now=LATER, idle_cutoff="2026-11-19T00:00:00+00:00") == 1
    assert world.admin.set_user_active(world.user_b, False) and world.scalar("SELECT count(*) FROM sessions WHERE user_id = ?", world.user_b) == 0  # deactivation ends sessions


def test_a_session_must_belong_to_an_existing_account_and_the_token_is_unique(world):
    with pytest.raises(Exception):
        world.store.create_session(token_hash=H64("1"), user_id=IDS.new_user_id(), created_at=NOW, expires_at=FUTURE)
    world.store.create_session(token_hash=H64("1"), user_id=world.user_a, created_at=NOW, expires_at=FUTURE)
    with pytest.raises(Exception):
        world.store.create_session(token_hash=H64("1"), user_id=world.user_b, created_at=NOW, expires_at=FUTURE)
    with pytest.raises(Exception):
        world.store.create_session(token_hash="not-a-sha256", user_id=world.user_b, created_at=NOW, expires_at=FUTURE)


# --------------------------------------------------------------------------- lockout counters and audit


def test_failures_are_counted_locked_and_cleared(world):
    assert [world.store.record_login_failure(world.user_a) for _ in range(3)] == [1, 2, 3]
    world.store.set_lock(world.user_a, FUTURE)
    assert world.store.user_by_id(world.user_a)["locked_until"] == FUTURE and world.store.user_by_id(world.user_b)["failed_logins"] == 0
    world.admin.set_lock(world.user_a, None, reset_failures=True)
    user = world.store.user_by_id(world.user_a)
    assert user["failed_logins"] == 0 and user["locked_until"] is None
    world.store.record_login_failure(world.user_a)
    world.store.set_lock(world.user_a, FUTURE)
    world.store.record_login_success(world.user_a, LATER)
    user = world.store.user_by_id(world.user_a)
    assert (user["failed_logins"], user["locked_until"], user["last_login_at"]) == (0, None, LATER)


def test_the_audit_log_records_events_is_append_only_and_truncates_what_it_is_given(world):
    world.store.audit(ts=NOW, event="login_ok", user_id=world.user_a, workspace_id=world.a, ip="10.0.0.1")
    world.store.audit(ts=LATER, event="x" * 200, detail="d" * 500)
    rows = world.admin.list_audit(10)
    assert [r["ts"] for r in rows] == [LATER, NOW] and len(rows[0]["event"]) == 64 and len(rows[0]["detail"]) == 200
    assert rows[1]["user_id"] == world.user_a and rows[1]["ip"] == "10.0.0.1"
    with pytest.raises(ValueError):
        world.admin.list_audit(0)
    assert world.admin_scalar("SELECT count(*) FROM audit_log") == 2
    world.admin.purge_user(world.user_a)
    assert world.admin_scalar("SELECT count(*) FROM audit_log") == 2  # the log has no foreign keys: an account purge leaves the (content-free) record


# --------------------------------------------------------------------------- administration


def test_deleting_an_account_removes_its_sessions_and_the_invitations_that_name_it(world):
    world.store.create_session(token_hash=H64("1"), user_id=world.user_a, created_at=NOW, expires_at=FUTURE)
    token = new_invite(world, "alice@example.org", purpose="reset")
    other = new_invite(world, "zed@example.org", token=H64("e"))
    world.admin.purge_user(world.user_a)
    assert world.scalar("SELECT count(*) FROM sessions") == 0 and [i["email"] for i in world.admin.list_invites()] == ["zed@example.org"]
    assert world.store.invite_email(other, LATER) == "zed@example.org" and world.store.invite_email(token, LATER) is None


def test_the_administrator_listings_show_no_secret(world):
    new_invite(world, "frank@example.org")
    users, invites = world.admin.list_users(), world.admin.list_invites()
    assert {u["email"] for u in users} == {"alice@example.org", "bob@example.org"} and all("password_hash" not in u for u in users)
    assert all("token_hash" not in i for i in invites) and invites[0]["email"] == "frank@example.org"


def test_the_legacy_workspace_can_be_adopted_exactly_once_by_a_new_account(world):
    doc = __import__("ebr_api.ingest", fromlist=["x"]).prepare_document("Old", "An old fact is here.", created_at=STAMP)
    world.store.add_document(*doc, workspace_id=IDS.LEGACY_WORKSPACE_ID)
    owner = world.admin.create_user_with_workspace(email="owner@example.org", password_hash="x", created_at=NOW, role="admin", adopt_legacy=True)
    assert owner["workspace_id"] == IDS.LEGACY_WORKSPACE_ID
    assert world.admin.user_by_email("owner@example.org")["workspace_id"] == IDS.LEGACY_WORKSPACE_ID and world.admin.user_by_email("owner@example.org")["role"] == "admin"
    assert [d["title"] for d in world.store.documents(workspace_id=owner["workspace_id"])] == ["Old"]  # what existed before accounts is now theirs
    assert world.scalar("SELECT kind FROM workspaces WHERE workspace_id = ?", IDS.LEGACY_WORKSPACE_ID) == "personal"
    with pytest.raises(ValueError):
        world.admin.create_user_with_workspace(email="second@example.org", password_hash="x", created_at=NOW, adopt_legacy=True)
    assert world.admin.user_by_email("second@example.org") is None  # the failed attempt left no half-made account
