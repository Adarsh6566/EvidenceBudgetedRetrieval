"""The authentication core without HTTP: password hashing and policy, tokens, lockout arithmetic, the rate limiter, client addresses, and AuthService with a controllable clock."""

import threading
import unicodedata

import pytest

import auth_support as S
from ebr_api import auth as AU
from ebr_api import ids as IDS
from ebr_api import store as ST


# --------------------------------------------------------------------------- passwords


def test_the_default_hash_is_scrypt_with_a_random_salt_and_verifies_only_the_right_password():
    first, second = AU.hash_password("a long enough passphrase"), AU.hash_password("a long enough passphrase")
    assert first.startswith("scrypt$15$8$1$") and first != second  # N=2^15, r=8, p=1, a new salt every time
    assert AU.verify_password("a long enough passphrase", first) and AU.verify_password("a long enough passphrase", second)
    assert not AU.verify_password("a long enough passphrasE", first) and not AU.verify_password("", first)
    assert "long enough" not in first


@pytest.mark.parametrize("stored", ["", "x", "scrypt$15$8$1$only-four", "bcrypt$15$8$1$AAAA$BBBB", "scrypt$x$8$1$AAAA$BBBB", "scrypt$15$8$1$$", "scrypt$99$8$1$AAAA$BBBB", None, 5])
def test_a_malformed_stored_hash_is_simply_a_failed_check_never_an_error(stored):
    assert AU.verify_password("whatever password here", stored) is False


def test_passwords_are_compared_after_unicode_normalisation_and_non_text_never_verifies():
    stored = AU.hash_password("pass word with ﬁ ligature", log2_n=4)
    assert AU.verify_password(unicodedata.normalize("NFKC", "pass word with ﬁ ligature"), stored) and AU.verify_password("pass word with fi ligature", stored)
    assert AU.verify_password(b"bytes", stored) is False and AU.verify_password(None, stored) is False


@pytest.mark.parametrize("password, ok", [("a" * 12 + "bcd", True), ("x" * 11, False), ("x" * 129, False), ("x" * 128, False), ("abcdefghijkl", False), ("mnbvcxzlkjhg", True), ("password1234", False),
                                          ("aaaaaaaaaaaaaaaa", False), ("ab" * 20, False), ("tab\there password", False), ("new\nline password!", False), ("correct horse battery", True),
                                          ("ｃｏｒｒｅｃｔ　ｈｏｒｓｅ", True)])
def test_the_password_policy(password, ok):
    if ok:
        AU.check_password_policy(password, "someone@example.org")
    else:
        with pytest.raises(AU.AuthError) as caught:
            AU.check_password_policy(password, "someone@example.org")
        assert caught.value.status == 422 and caught.value.code == "weak_password" and password not in str(caught.value)


def test_the_password_may_not_be_the_address_or_its_local_part():
    for same in ("someone@example.org", "SOMEONE@example.ORG"):
        with pytest.raises(AU.AuthError):
            AU.check_password_policy(same, "someone@example.org")
    with pytest.raises(AU.AuthError):
        AU.check_password_policy("somebodyelse", "somebodyelse@example.org")
    with pytest.raises(AU.AuthError):
        AU.check_password_policy(12345678901234, "x@example.org")


def test_tokens_are_long_random_and_stored_only_as_a_hash():
    tokens = {AU.new_token() for _ in range(200)}
    assert len(tokens) == 200 and all(len(t) >= 43 for t in tokens)
    token = next(iter(tokens))
    assert AU.token_hash(token) != token and len(AU.token_hash(token)) == 64 and AU.token_hash(token) == AU.token_hash(token) and AU.token_hash(token) != AU.token_hash(token + "x")


def test_lock_durations_start_at_the_fifth_failure_double_and_stop_at_an_hour():
    assert [AU.lock_seconds(n) for n in range(0, 12)] == [0, 0, 0, 0, 0, 900, 1800, 3600, 3600, 3600, 3600, 3600]


# --------------------------------------------------------------------------- rate limiting and client address


def test_the_rate_limiter_counts_per_key_and_a_refusal_does_not_extend_the_wait():
    t = [100.0]
    limiter = AU.RateLimiter(2, 10, clock=lambda: t[0])
    assert limiter.allow("a") == (True, 0) and limiter.allow("a") == (True, 0)
    refused = limiter.allow("a")
    assert refused[0] is False and 1 <= refused[1] <= 11 and limiter.allow("b") == (True, 0)  # another client is unaffected
    t[0] = 105.0
    assert limiter.allow("a")[0] is False and limiter.allow("a")[1] == 6  # still counting from the FIRST event, not from the refused attempts
    t[0] = 110.5
    assert limiter.allow("a") == (True, 0)


def test_the_rate_limiter_forgets_idle_keys_so_memory_stays_bounded():
    t = [0.0]
    limiter = AU.RateLimiter(1, 1, clock=lambda: t[0])
    for i in range(10_100):
        t[0] += 0.001
        limiter.allow(f"k{i}")
    t[0] += 5
    limiter.allow("fresh")
    assert len(limiter._events) < 10_100


def test_the_rate_limiter_is_safe_under_concurrent_use():
    limiter = AU.RateLimiter(50, 60)
    results = []

    def hammer():
        results.extend(limiter.allow("same")[0] for _ in range(40))

    threads = [threading.Thread(target=hammer) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 50 and results.count(False) == 150  # exactly the limit got through


@pytest.mark.parametrize("peer, forwarded, expected", [
    ("203.0.113.9", "198.51.100.1", "203.0.113.9"),           # a direct caller cannot choose its own address
    ("172.18.0.5", "198.51.100.7", "198.51.100.7"),            # behind the proxy: the address the proxy recorded
    ("172.18.0.5", "6.6.6.6, 198.51.100.7", "198.51.100.7"),   # a client-supplied first entry is ignored: only the proxy's LAST one counts
    ("172.18.0.5", "not-an-ip", "172.18.0.5"), ("172.18.0.5", None, "172.18.0.5"), ("127.0.0.1", "198.51.100.8", "198.51.100.8"),
    (None, "198.51.100.9", "unknown"), ("garbage", "198.51.100.9", "unknown"), ("::1", "2001:db8::1", "2001:db8::1"),
])
def test_the_client_address_trusts_forwarding_only_from_the_proxy_network(peer, forwarded, expected):
    assert AU.client_ip(peer, forwarded, AU.PRIVATE_NETWORKS) == expected


def test_by_default_no_peer_may_choose_the_client_address():
    assert AU.DEFAULT_TRUSTED == ()
    for peer in ("192.168.1.50", "10.1.2.3", "172.18.0.5", "127.0.0.1", "203.0.113.9"):
        assert AU.client_ip(peer, "1.2.3.4") == peer  # a forged X-Forwarded-For changes nothing unless the deployment named its proxy network


# --------------------------------------------------------------------------- the service with a clock


@pytest.fixture
def svc(tmp_path):
    clock = S.Clock()
    store = ST.SqliteStore(str(tmp_path / "a.sqlite3"))
    return AU.AuthService(store, now=clock, password_log2_n=4, login_limiter=AU.RateLimiter(1000, 60), invite_limiter=AU.RateLimiter(1000, 60)), store, clock


def make_account(svc, email="a@example.org", password=S.PASSWORD):
    service, store, _ = svc
    token = service.create_invite(email=email)
    return service.accept_invite(token, password, "", "10.0.0.1")


def test_unknown_and_known_accounts_cost_the_same_number_of_password_checks(svc, monkeypatch):
    service, store, _ = svc
    make_account(svc)
    calls = []
    real = AU.verify_password
    monkeypatch.setattr(AU, "verify_password", lambda p, h: calls.append(h) or real(p, h))
    for email in ("a@example.org", "nobody@example.org", "not-an-address", ""):
        with pytest.raises(AU.AuthError):
            service.login(email, "wrong wrong wrong", "10.0.0.1")
    assert len(calls) == 4  # one scrypt per attempt, whether or not the account exists (an unknown one is checked against a dummy hash)
    assert calls[1] == calls[2] == calls[3] and calls[0] != calls[1]


def test_authenticate_rejects_anything_that_is_not_a_live_session_token(svc):
    service, store, clock = svc
    token, principal = make_account(svc)
    assert service.authenticate(token).email == "a@example.org" and service.authenticate(token).workspace_id == principal.workspace_id
    for bad in (None, "", 5, b"x", "x" * 201, AU.token_hash(token), token + "x", token[:-1]):
        assert service.authenticate(bad) is None
    service.logout(service.authenticate(token))
    assert service.authenticate(token) is None


def test_a_principal_makes_a_workspace_context_and_a_context_validates_its_ids():
    principal = AU.Principal(IDS.new_user_id(), IDS.new_workspace_id(), "a@example.org", "member")
    ctx = principal.context()
    assert ctx.workspace_id == principal.workspace_id and ctx.user_id == principal.user_id and ctx.key == principal.user_id
    assert AU.LOCAL_PRINCIPAL.context().key == IDS.LEGACY_WORKSPACE_ID and AU.LOCAL_PRINCIPAL.local
    for bad in (("w_short", None), (IDS.new_workspace_id(), "u_short"), ("", None), (None, None)):
        with pytest.raises(IDS.InvalidIdentifier):
            AU.WorkspaceContext(*bad)


def test_the_service_refuses_a_bare_workspace_id_as_authorisation(svc):
    from ebr_api import service as SV
    store = svc[1]
    service = SV.Service(store, None)
    ws = IDS.new_workspace_id()
    for call in (lambda: service.documents(ws), lambda: service.ingest(ws, "t", "A fact is here."), lambda: service.query(ws, "q"), lambda: service.get_query(ws, 1),
                 lambda: service.delete_document(ws, "d_000000000001"), lambda: service.queries(ws), lambda: service.clear_queries(ws), lambda: service.runtime(ws),
                 lambda: service.documents(None), lambda: service.documents({"workspace_id": ws})):
        with pytest.raises(TypeError, match="WorkspaceContext"):
            call()


def test_invitation_arguments_are_validated(svc):
    service = svc[0]
    for kw in ({"role": "root"}, {"purpose": "delete"}, {"days": 0}, {"days": 31}):
        with pytest.raises(ValueError):
            service.create_invite(email="a@example.org", **kw)
    with pytest.raises(ValueError):
        service.create_invite(email="no-at-sign")
    with pytest.raises(ValueError):
        service.create_invite(email="nobody@example.org", purpose="reset")  # a reset needs an account
