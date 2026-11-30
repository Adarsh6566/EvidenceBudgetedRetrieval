"""Shared helpers for the multi-user API tests (not a test module): a controllable clock, an app in ``required`` mode on a temporary SQLite database, and sign-up helpers.

Passwords are hashed with a tiny scrypt cost here (the production cost is checked by its own test); everything else is the real code.
"""

import datetime

from fastapi.testclient import TestClient

import api_support as A
from ebr_api import auth as AU
from ebr_api import store as ST
from ebr_api.app import create_app

ORIGIN = {"Origin": "https://testserver"}
PASSWORD = "correct horse battery"
OTHER_PASSWORD = "another long passphrase"
START = datetime.datetime(2026, 11, 20, 9, 0, tzinfo=datetime.timezone.utc)
COOKIE = "__Host-ebr_session"


class Clock:
    def __init__(self, start=START):
        self.moment = start

    def __call__(self):
        return self.moment

    def advance(self, **kw):
        self.moment += datetime.timedelta(**kw)


class Site:
    """An application in ``required`` mode plus everything a test needs to drive and inspect it."""

    def __init__(self, tmp_path, *, provider=None, limiter=None, gate=None, query_deadline=None, name="site.sqlite3"):
        self.clock = Clock()
        self.store = ST.SqliteStore(str(tmp_path / name))
        self.auth = AU.AuthService(self.store, now=self.clock, password_log2_n=4, login_limiter=limiter or AU.RateLimiter(1000, 60), invite_limiter=AU.RateLimiter(1000, 60))
        self.fake = provider if provider is not None else A.provider()
        self.app = create_app(self.fake, store=self.store, use_environment=False, allowed_hosts=("testserver",), allowed_origins=("https://testserver",),
                              auth_mode="required", auth_service=self.auth, cookie_secure=True, gate=gate, query_deadline=query_deadline)
        self.service = self.app.state.service

    def client(self):
        return TestClient(self.app, base_url="https://testserver")

    def invite(self, email, role="member", purpose="invite"):
        return self.auth.create_invite(email=email, role=role, purpose=purpose)

    def signup(self, email, password=PASSWORD, name=""):
        """A fresh browser (its own cookie jar) that accepted an invitation. Returns the client."""
        client = self.client()
        token = self.invite(email)
        response = client.post("/auth/accept-invite", json={"token": token, "password": password, "display_name": name}, headers=ORIGIN)
        assert response.status_code == 201, response.text
        return client

    def login(self, email, password=PASSWORD):
        client = self.client()
        response = client.post("/auth/login", json={"email": email, "password": password}, headers=ORIGIN)
        assert response.status_code == 200, response.text
        return client


def post(client, path, **kw):
    return client.post(path, headers=ORIGIN, **kw)


def delete(client, path, **kw):
    return client.delete(path, headers=ORIGIN, **kw)


def ingest(client, title, text, **extra):
    response = post(client, "/documents", json={"title": title, "text": text, **extra})
    assert response.status_code == 201, response.text
    return response.json()
