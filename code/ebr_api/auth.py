"""Accounts, passwords, sessions and invitations: the authentication core (standard library only; storage is the ``AuthStore`` side of the stores).

Model (invite-only; one private workspace per account):

* **Passwords** are hashed with ``hashlib.scrypt`` (N=2^15, r=8, p=1, 16-byte random salt; the parameters are in the stored string, so they can be raised later).
  12-128 characters after NFKC normalisation, not on a short list of obvious passwords, not the e-mail address. Unknown accounts are checked against a dummy hash, so a
  wrong e-mail and a wrong password cost the same time.
* **Sessions** are server-side. The browser holds an opaque 256-bit random token; the database holds only its SHA-256. A session ends after 12 hours without use or 14 days
  in all, when the user logs out, when the password is changed or reset, or when the account is deactivated or purged.
* **Invitations** are single-use tokens (7 days), stored hashed, bound to an e-mail address, created only by the admin tooling. Accepting one creates the account and its
  workspace and consumes the invitation in one transaction. A reset link is the same mechanism for an existing account.
* **Lockout**: 5 consecutive failures lock the account for 15 minutes, doubling per further failure up to one hour; a success resets the count. Every failure answers
  identically (``invalid_credentials``), whether the account exists, is locked or is deactivated, so the response says nothing about accounts.
* **Rate limiting** per client address on login, invitation and reset (in memory: this process serves every request).
* The ``audit_log`` receives short event codes with identifiers; never a password, a token, an attempted e-mail address, a document or a question.

``Principal`` is what an authenticated request is; ``WorkspaceContext`` is the ONLY thing the service accepts as authorisation to touch a workspace, and it can only be
made from a ``Principal`` (or, in local single-user mode, the fixed local one). A workspace id coming from a request is never trusted.
"""

from __future__ import annotations

import base64
import collections
import datetime
import hashlib
import hmac
import ipaddress
import secrets
import threading
import time
import unicodedata
from dataclasses import dataclass
from typing import Callable, Deque, Dict, Iterable, Optional, Tuple

from ebr_api import ids
from ebr_api import store as ST

__all__ = ["AuthError", "AuthService", "Principal", "WorkspaceContext", "RateLimiter", "hash_password", "verify_password", "new_token", "token_hash", "check_password_policy",
           "lock_seconds", "client_ip", "LOCAL_PRINCIPAL", "SESSION_IDLE_SECONDS", "SESSION_ABSOLUTE_SECONDS", "INVITE_DAYS", "GENERIC_LOGIN_MESSAGE"]

SESSION_IDLE_SECONDS = 12 * 3600
SESSION_ABSOLUTE_SECONDS = 14 * 24 * 3600
SESSION_TOUCH_SECONDS = 300
INVITE_DAYS = 7
MIN_PASSWORD, MAX_PASSWORD = 12, 128
LOCK_AFTER = 5
NO_SUCH_USER = "u_" + "0" * 32  # never created: the target of the "same work" writes of a failure that must not change any account
GENERIC_LOGIN_MESSAGE = "The e-mail address or password is not right, or the account is temporarily locked."
INVALID_INVITE_MESSAGE = "This link is not valid, has expired or was already used."
SCRYPT_LOG2_N, SCRYPT_R, SCRYPT_P = 15, 8, 1
_COMMON = frozenset("""password1234 password12345 123456789012 1234567890123 qwertyuiop12 qwertyuiopas passwordpassword iloveyou1234 letmein12345 administrator1
welcome12345 changeme1234 abcdefghijkl 111111111111 000000000000 qazwsxedcrfv""".split())


class AuthError(Exception):
    """A refusal with an HTTP status and a stable code. ``retry_after`` (seconds) is set for rate limits."""

    def __init__(self, status: int, code: str, message: str, retry_after: Optional[int] = None) -> None:
        super().__init__(message)
        self.status, self.code, self.retry_after = status, code, retry_after


@dataclass(frozen=True)
class Principal:
    user_id: Optional[str]  # None only for the fixed local principal of single-user mode
    workspace_id: str
    email: str
    role: str
    display_name: str = ""
    session_hash: Optional[str] = None
    local: bool = False

    def context(self) -> "WorkspaceContext":
        return WorkspaceContext(self.workspace_id, self.user_id)


@dataclass(frozen=True)
class WorkspaceContext:
    """Authorisation to act inside ONE workspace as one user. Only a ``Principal`` makes it; services accept nothing else."""

    workspace_id: str
    user_id: Optional[str]

    def __post_init__(self) -> None:
        ids.check_workspace_id(self.workspace_id)
        if self.user_id is not None:
            ids.check_user_id(self.user_id)

    @property
    def key(self) -> str:
        """What the query queue counts as 'one user': the account, or the workspace in local mode."""
        return self.user_id or self.workspace_id


LOCAL_PRINCIPAL = Principal(None, ids.LEGACY_WORKSPACE_ID, "local@localhost", "admin", "Local user", None, True)


# --------------------------------------------------------------------------- passwords and tokens


def _normalise(password: str) -> str:
    if not isinstance(password, str):
        raise AuthError(422, "weak_password", "The password must be text.")
    return unicodedata.normalize("NFKC", password)


def check_password_policy(password: str, email: str = "") -> None:
    """Raises ``AuthError(422, 'weak_password')`` with the rule that failed. (Length counts characters after NFKC normalisation.)"""
    value = _normalise(password)
    if not MIN_PASSWORD <= len(value) <= MAX_PASSWORD:
        raise AuthError(422, "weak_password", f"The password must have between {MIN_PASSWORD} and {MAX_PASSWORD} characters.")
    lowered = value.lower()
    if lowered in _COMMON or len(set(lowered)) < 4:
        raise AuthError(422, "weak_password", "That password is too easy to guess.")
    if email and lowered in (email.lower(), email.lower().split("@")[0]):
        raise AuthError(422, "weak_password", "The password must not be the e-mail address.")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise AuthError(422, "weak_password", "The password must not contain control characters.")


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str, *, log2_n: int = SCRYPT_LOG2_N) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(_normalise(password).encode("utf-8"), salt=salt, n=1 << log2_n, r=SCRYPT_R, p=SCRYPT_P, maxmem=1 << 27, dklen=32)
    return f"scrypt${log2_n}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(derived)}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time check. A malformed stored value is simply False."""
    try:
        scheme, log2_n, r, p, salt, expected = stored.split("$")
        if scheme != "scrypt":
            return False
        derived = hashlib.scrypt(_normalise(password).encode("utf-8"), salt=_unb64(salt), n=1 << int(log2_n), r=int(r), p=int(p), maxmem=1 << 27, dklen=len(_unb64(expected)))
        return hmac.compare_digest(derived, _unb64(expected))
    except (ValueError, TypeError, AttributeError, AuthError):
        return False


_dummy: Optional[str] = None


def _dummy_hash() -> str:
    global _dummy
    if _dummy is None:
        _dummy = hash_password(secrets.token_urlsafe(16))
    return _dummy


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def lock_seconds(failures: int) -> int:
    """0 below the threshold; 15 minutes at the fifth consecutive failure, doubling with each further one, at most an hour."""
    return 0 if failures < LOCK_AFTER else min(900 * 2 ** (failures - LOCK_AFTER), 3600)


# --------------------------------------------------------------------------- rate limiting and client address


class RateLimiter:
    """At most ``limit`` events per ``window`` seconds per key. Thread-safe; memory is bounded by pruning idle keys."""

    def __init__(self, limit: int, window: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.limit, self.window, self._clock = limit, window, clock
        self._events: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> Tuple[bool, int]:
        """``(allowed, retry_after_seconds)``. A refused attempt is not counted, so waiting out the window always works."""
        now = self._clock()
        with self._lock:
            events = self._events.setdefault(key, collections.deque())
            while events and events[0] <= now - self.window:
                events.popleft()
            if len(events) >= self.limit:
                return False, max(1, int(events[0] + self.window - now) + 1)
            events.append(now)
            if len(self._events) > 10_000:
                for stale in [k for k, v in self._events.items() if not v or v[-1] <= now - self.window]:
                    del self._events[stale]
            return True, 0


PRIVATE_NETWORKS = ("127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")  # what a deployment behind its own proxy may list in EBR_TRUSTED_PROXIES
DEFAULT_TRUSTED: Tuple[str, ...] = ()  # by default NO peer may choose the client address: a caller could otherwise dodge the rate limits with a forged X-Forwarded-For


def client_ip(peer: Optional[str], forwarded_for: Optional[str], trusted: Iterable[str] = DEFAULT_TRUSTED) -> str:
    """The caller's address. ``X-Forwarded-For`` counts only when the direct peer is in ``trusted`` (``EBR_TRUSTED_PROXIES``: the proxy in front); its LAST entry is the one the proxy added."""
    try:
        peer_ip = ipaddress.ip_address(peer or "")
    except ValueError:
        return "unknown"
    if forwarded_for and any(peer_ip in ipaddress.ip_network(n, strict=False) for n in trusted):
        last = forwarded_for.split(",")[-1].strip()
        try:
            return str(ipaddress.ip_address(last))
        except ValueError:
            return str(peer_ip)
    return str(peer_ip)


# --------------------------------------------------------------------------- the service


def _iso(moment: datetime.datetime) -> str:
    return moment.astimezone(datetime.timezone.utc).isoformat(timespec="seconds")


class AuthService:
    def __init__(self, store, *, now: Callable[[], datetime.datetime] = lambda: datetime.datetime.now(datetime.timezone.utc), idle_seconds: int = SESSION_IDLE_SECONDS,
                 absolute_seconds: int = SESSION_ABSOLUTE_SECONDS, login_limiter: Optional[RateLimiter] = None, invite_limiter: Optional[RateLimiter] = None,
                 password_log2_n: int = SCRYPT_LOG2_N) -> None:
        self.store, self._now = store, now
        self.idle_seconds, self.absolute_seconds = idle_seconds, absolute_seconds
        self.login_limiter = login_limiter or RateLimiter(10, 60)
        self.invite_limiter = invite_limiter or RateLimiter(10, 60)
        self.password_log2_n = password_log2_n

    # ---------------------------------------------------------- helpers

    def _stamp(self) -> str:
        return _iso(self._now())

    def _audit(self, event: str, user_id: Optional[str] = None, workspace_id: Optional[str] = None, ip: Optional[str] = None, detail: str = "") -> None:
        self.store.audit(ts=self._stamp(), event=event, user_id=user_id, workspace_id=workspace_id, ip=ip, detail=detail)

    def _limit(self, limiter: RateLimiter, ip: str, event: str) -> None:
        allowed, wait = limiter.allow(ip)
        if not allowed:
            self._audit("rate_limited", ip=ip, detail=event)
            raise AuthError(429, "rate_limited", "Too many attempts. Wait a little and try again.", retry_after=wait)

    def _new_session(self, user_id: str) -> str:
        token = new_token()
        now = self._now()
        self.store.create_session(token_hash=token_hash(token), user_id=user_id, created_at=_iso(now), expires_at=_iso(now + datetime.timedelta(seconds=self.absolute_seconds)))
        return token

    def _principal(self, user: dict, session_hash: Optional[str] = None) -> Principal:
        return Principal(user["user_id"], user["workspace_id"], user["email"], user["role"], user.get("display_name", ""), session_hash)

    # ---------------------------------------------------------- login / logout

    def login(self, email: str, password: str, ip: str) -> Tuple[str, Principal]:
        """Returns ``(session token, principal)`` or raises ``AuthError``. Every failure is the same 401 and does the same work: one password check, the same two database
        writes (against the account only when the password was really wrong, otherwise against a non-existent one) and one audit line, so neither the response nor its
        timing says whether the account exists, is locked or is deactivated."""
        self._limit(self.login_limiter, ip, "login")
        try:
            user = self.store.user_by_email(email)
        except ValueError:
            user = None
        stored = user["password_hash"] if user else _dummy_hash()
        correct = verify_password(password if isinstance(password, str) else "", stored)
        now = self._now()
        locked = bool(user and user["locked_until"] and user["locked_until"] > _iso(now))
        if user is None:
            self.store.record_login_failure(NO_SUCH_USER)
            self.store.set_lock(NO_SUCH_USER, None)
            self._audit("login_failed", ip=ip, detail="unknown")
        elif not correct:
            failures = self.store.record_login_failure(user["user_id"])
            seconds = lock_seconds(failures)
            self.store.set_lock(user["user_id"], _iso(now + datetime.timedelta(seconds=seconds)) if seconds else user["locked_until"])
            self._audit("login_failed", user["user_id"], user["workspace_id"], ip, "wrong_password" + (f";locked={seconds}s" if seconds else ""))
        elif locked or not user["is_active"]:
            self.store.record_login_failure(NO_SUCH_USER)  # the right password does not extend a lock or count as a failure, but costs the same two writes
            self.store.set_lock(NO_SUCH_USER, None)
            self._audit("login_failed", user["user_id"], user["workspace_id"], ip, "locked" if locked else "inactive")
        else:
            self.store.record_login_success(user["user_id"], _iso(now))
            token = self._new_session(user["user_id"])
            self._audit("login_ok", user["user_id"], user["workspace_id"], ip)
            return token, self._principal(user, token_hash(token))
        raise AuthError(401, "invalid_credentials", GENERIC_LOGIN_MESSAGE)

    def purge_expired_sessions(self) -> int:
        now = self._now()
        return self.store.purge_expired_sessions(now=_iso(now), idle_cutoff=_iso(now - datetime.timedelta(seconds=self.idle_seconds)))

    def authenticate(self, token: Optional[str]) -> Optional[Principal]:
        """The principal for a session token, or None. Refreshes the idle clock at most every few minutes."""
        if not token or not isinstance(token, str) or len(token) > 200:
            return None
        now = self._now()
        digest = token_hash(token)
        row = self.store.session_principal(digest, now=_iso(now), idle_cutoff=_iso(now - datetime.timedelta(seconds=self.idle_seconds)),
                                           touch_before=_iso(now - datetime.timedelta(seconds=SESSION_TOUCH_SECONDS)))
        if row is None:
            return None
        return Principal(row["user_id"], row["workspace_id"], row["email"], row["role"], row.get("display_name", ""), digest)

    def logout(self, principal: Principal) -> None:
        if principal.session_hash:
            self.store.delete_session(principal.session_hash)
        self._audit("logout", principal.user_id, principal.workspace_id)

    # ---------------------------------------------------------- invitations and resets

    def create_invite(self, *, email: str, role: str = "member", purpose: str = "invite", created_by: Optional[str] = None, days: int = INVITE_DAYS) -> str:
        """For the admin tooling. Returns the raw token (shown once; only its hash is stored)."""
        if role not in ("member", "admin") or purpose not in ("invite", "reset") or not 1 <= days <= 30:
            raise ValueError("role must be member or admin, purpose invite or reset, days 1-30")
        token = new_token()
        now = self._now()
        self.store.create_invite(invite_id=secrets.token_hex(8), token_hash=token_hash(token), purpose=purpose, email=email, role=role, created_by=created_by,
                                 created_at=_iso(now), expires_at=_iso(now + datetime.timedelta(days=days)))
        return token

    def accept_invite(self, token: str, password: str, display_name: str, ip: str) -> Tuple[str, Principal]:
        self._limit(self.invite_limiter, ip, "invite")
        digest = token_hash(token) if isinstance(token, str) and 0 < len(token) <= 200 else token_hash("")
        email = self.store.invite_email(digest, self._stamp())  # read-only: the address is the invitation's; nothing is consumed yet
        if email is None:
            self._audit("invite_rejected", ip=ip)
            raise AuthError(400, "invalid_invite", INVALID_INVITE_MESSAGE)
        check_password_policy(password, email)  # a weak password is refused BEFORE the invitation is consumed, so the user can try again
        try:
            made = self.store.accept_invite(token_hash=digest, now=self._stamp(), password_hash=hash_password(password, log2_n=self.password_log2_n),
                                            display_name=(display_name or "").strip()[:100])
        except (ST.InvalidInvite, ST.DuplicateEmail):
            self._audit("invite_rejected", ip=ip)
            raise AuthError(400, "invalid_invite", INVALID_INVITE_MESSAGE) from None
        token_value = self._new_session(made["user_id"])
        self._audit("invite_accepted", made["user_id"], made["workspace_id"], ip)
        return token_value, Principal(made["user_id"], made["workspace_id"], made["email"], made["role"], (display_name or "").strip()[:100], token_hash(token_value))

    def accept_reset(self, token: str, password: str, ip: str) -> None:
        self._limit(self.invite_limiter, ip, "reset")
        check_password_policy(password)
        digest = token_hash(token) if isinstance(token, str) and 0 < len(token) <= 200 else token_hash("")
        try:
            done = self.store.accept_reset(token_hash=digest, now=self._stamp(), password_hash=hash_password(password, log2_n=self.password_log2_n))
        except ST.InvalidInvite:
            self._audit("reset_rejected", ip=ip)
            raise AuthError(400, "invalid_invite", INVALID_INVITE_MESSAGE) from None
        self._audit("reset_ok", done["user_id"], None, ip)

    def change_password(self, principal: Principal, current: str, new: str, ip: str) -> None:
        """Needs the current password; ends every OTHER session of the account."""
        self._limit(self.login_limiter, ip, "password")
        if principal.local or not principal.user_id:
            raise AuthError(400, "not_available", "Local mode has no password.")
        user = self.store.user_by_id(principal.user_id)
        if user is None or not verify_password(current if isinstance(current, str) else "", user["password_hash"]):
            self._audit("password_change_failed", principal.user_id, principal.workspace_id, ip)
            raise AuthError(401, "invalid_credentials", "The current password is not right.")
        check_password_policy(new, principal.email)
        self.store.set_password(principal.user_id, hash_password(new, log2_n=self.password_log2_n))
        self.store.delete_user_sessions(principal.user_id, except_hash=principal.session_hash)
        self._audit("password_changed", principal.user_id, principal.workspace_id, ip)
