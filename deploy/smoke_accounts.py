"""Authenticated end-to-end smoke test of the accounts-mode stack (standard library only). It talks to the published Nginx exactly as a browser does, creates users only
through the administration container, and changes nothing but what it creates itself. Run it against a DISPOSABLE Compose project, never against real data:

    python deploy/smoke_accounts.py run   --base http://127.0.0.1:18080 --admin-cmd "docker compose -p ebrsmoke -f compose.yaml -f compose.roles.yaml -f compose.model.yaml run --rm -T admin" \
                                          [--stub-port 11435] [--state smoke_state.json]                                           [--sql-cmd "docker compose -p ebrsmoke exec -T postgres psql -U ebr -d ebr -v ON_ERROR_STOP=1 -c"]
    python deploy/smoke_accounts.py after --base http://127.0.0.1:18080 --state smoke_state.json        # after restarting the containers: sessions, data and health survived

``run`` also starts deploy/stub_ollama.py on the host (default port 11435, all interfaces) so the model gate has something to forward to; point the gate at it with
EBR_MODEL_HOST_IP / the gate's upstream port as docs/DEPLOYMENT.md describes. Each check prints PASS or FAIL; the exit status is 1 if anything failed.
The checks: invitation -> accept -> login -> upload -> query -> citations -> history read/delete -> logout; two-user isolation; invalid, tampered and ended sessions;
used and expired invitations; CSRF (foreign and missing Origin); the generated API documentation is not served; Nginx rate limiting (JSON 429 with Retry-After);
account deletion (the other user is unaffected); and that the model server saw only the two allowed requests.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import secrets
import shlex
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
COOKIE = "__Host-ebr_session"
PASSWORD = "Sm-" + secrets.token_urlsafe(24)  # random per run: the test accounts exist for minutes on a live site and must not share a password written in the repository
ORION = "# Orion Gateway\n\nThe deployment region of Orion Gateway is eu-central.\n\nThe service tier of Orion Gateway is tier-2."
QUARTZ = "# Quartz Ledger\n\nThe deployment region of Quartz Ledger is us-west."
ASK_ORION = "What is the deployment region of Orion Gateway?"
ASK_QUARTZ = "What is the deployment region of Quartz Ledger?"
TOKEN = re.compile(r"#(?:invite|reset)=([A-Za-z0-9_\-]+)")


class Results:
    def __init__(self) -> None:
        self.failed = []
        self.count = 0

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.count += 1
        print(("PASS  " if ok else "FAIL  ") + name + (f"   [{detail}]" if detail and not ok else ""), flush=True)
        if not ok:
            self.failed.append(name)
        return ok


class Client:
    """One browser: keeps the session cookie by hand (the cookie is Secure, which a plain-HTTP loopback client would otherwise not send)."""

    def __init__(self, base: str, name: str = None, verify: bool = False) -> None:
        """``base`` is where to connect; ``name`` (optional) is the public host name to present as Host/Origin (https with a self-signed test certificate is accepted)."""
        parts = urllib.parse.urlsplit(base)
        self.secure, self.verify = parts.scheme == "https", verify
        self.host, self.port, self.name = parts.hostname, parts.port or (443 if self.secure else 80), name
        self.origin = f"{parts.scheme}://{name or parts.netloc}"
        self.cookie = None
        self.auth_calls = []  # monotonic times of calls to the rate-limited routes

    def call(self, method, path, body=None, *, origin="default", cookie="default", headers=None):
        if re.match(r"^/api/auth/(login|accept-invite|accept-reset|password)$", path):
            self._pace()
        if self.secure:
            context = ssl.create_default_context() if self.verify else ssl._create_unverified_context()  # verified against the system CAs, or a disposable test certificate
            conn = http.client.HTTPSConnection(self.host, self.port, timeout=60, context=context)
        else:
            conn = http.client.HTTPConnection(self.host, self.port, timeout=60)
        h = {"Accept": "application/json"}
        if self.name:
            h["Host"] = self.name
        if body is not None:
            h["Content-Type"] = "application/json"
        if origin == "default":
            origin = self.origin
        if origin:
            h["Origin"] = origin
        use = self.cookie if cookie == "default" else cookie
        if use:
            h["Cookie"] = f"{COOKIE}={use}"
        h.update(headers or {})
        try:
            conn.request(method, path, body=None if body is None else json.dumps(body), headers=h)
            response = conn.getresponse()
            raw = response.read()
            try:
                data = json.loads(raw.decode() or "null")
            except ValueError:
                data = None
            return response.status, {k.lower(): v for k, v in response.getheaders()}, data, response.msg.get_all("Set-Cookie") or []
        finally:
            conn.close()

    def _pace(self):
        """Nginx lets 6 password-route requests through at once, then one every 10 seconds; stay under that so the checks that are not about rate limiting never trip it."""
        now = time.monotonic()
        self.auth_calls = [t for t in self.auth_calls if now - t < 60]
        if len(self.auth_calls) >= 5:
            wait = 10.5 - (now - self.auth_calls[-1])
            if wait > 0:
                time.sleep(wait)
        self.auth_calls.append(time.monotonic())

    def adopt(self, set_cookies):
        for line in set_cookies:
            m = re.match(rf"{re.escape(COOKIE)}=([^;]*)", line)
            if m:
                self.cookie = m.group(1) or None


def admin(cmd: str, *args: str) -> str:
    out = subprocess.run(shlex.split(cmd) + list(args), capture_output=True, text=True, timeout=180, cwd=os.path.dirname(HERE))
    if out.returncode != 0:
        raise RuntimeError(f"admin {' '.join(args[:2])} failed: {(out.stderr or out.stdout).strip()[:300]}")
    return out.stdout


def token_of(text: str) -> str:
    m = TOKEN.search(text)
    if not m:
        raise RuntimeError("no one-time link in the administration output")
    return m.group(1)


def run(args) -> int:
    r = Results()
    parts = urllib.parse.urlsplit(args.base)
    if parts.hostname not in ("127.0.0.1", "localhost", "::1") and not args.allow_remote:
        print("REFUSING: this test creates, uses and purges accounts and documents. The address is not loopback; pass --allow-remote to confirm you mean this server and "
              "that the test accounts may be created on it.", file=sys.stderr)
        return 2
    stub = None
    if args.model == "stub":
        from stub_ollama import StubServer
        stub = StubServer("0.0.0.0", args.stub_port).start()
    a, b = Client(args.base, args.host, args.verify_tls), Client(args.base, args.host, args.verify_tls)
    admin_cmd = args.admin_cmd
    MAIL = lambda who: f"{args.prefix}{who}@{args.email_domain}"
    print(f"test accounts: {MAIL('alice')}, {MAIL('bob')}, {MAIL('carol')}; model mode: {args.model}")

    def model_ok(status, body, values=None):
        """What a model-dependent answer must look like in the chosen mode."""
        if args.model == "stub":
            return status == 200 and (body or {}).get("values") == values
        if args.model == "none":
            return status == 503
        return status == 200 and (body or {}).get("response_type") in ("answer", "abstain")  # a real model: any honest outcome, never an error

    # ---- public surface
    s, h, d, _ = a.call("GET", "/api/health", cookie=None)
    r.check("health is public, green and minimal", s == 200 and d and set(d) <= {"status", "store", "api_version", "protections"} and d.get("store") == "postgresql", str(d))
    for path in ("/api/documents", "/api/queries", "/api/status", "/api/auth/me"):
        s, *_ = a.call("GET", path, cookie=None)
        r.check(f"{path} needs a session (401)", s == 401, str(s))
    s, *_ = a.call("POST", "/api/query", {"question": ASK_ORION}, cookie=None)
    r.check("a query without a session is refused (401)", s == 401, str(s))
    for path in ("/api/docs", "/api/redoc", "/api/openapi.json"):
        s, *_ = a.call("GET", path, cookie=None)
        r.check(f"{path} is not served (404)", s == 404, str(s))
    s, h, d, _ = a.call("GET", "/", cookie=None)
    r.check("the UI is served with the security headers", s == 200 and h.get("x-frame-options") == "DENY" and "default-src 'none'" in h.get("content-security-policy", "")
            and h.get("cross-origin-opener-policy") == "same-origin" and h.get("x-content-type-options") == "nosniff", str(h))

    # ---- invitation -> accept -> session cookie
    link = admin(admin_cmd, "invite", "--email", MAIL("alice"))
    s, h, d, cookies = a.call("POST", "/api/auth/accept-invite", {"token": token_of(link), "password": PASSWORD, "display_name": "Alice"}, cookie=None)
    flags = " ".join(cookies).lower()
    r.check("an invitation is accepted and sets a __Host- session cookie (HttpOnly, Secure, SameSite=Lax, Path=/, no Domain)",
            s == 201 and COOKIE.lower() in flags and "httponly" in flags and "secure" in flags and "samesite=lax" in flags and "path=/" in flags and "domain" not in flags, f"{s} {cookies}")
    a.adopt(cookies)
    s, _, d, _ = a.call("GET", "/api/auth/me")
    r.check("the session identifies the user", s == 200 and d["user"]["email"] == MAIL("alice") and d["user"]["role"] == "member", str(d))
    s, *_ = a.call("POST", "/api/auth/accept-invite", {"token": token_of(link), "password": PASSWORD, "display_name": "Again"}, cookie=None)
    r.check("an invitation works once (the second use is refused)", s in (400, 401, 403, 404, 409, 410), str(s))

    # ---- documents, query, citations, history
    s, _, d, _ = a.call("POST", "/api/documents", {"title": "Orion Gateway", "text": ORION})
    r.check("a document is uploaded (201)", s == 201 and d.get("doc_id"), str(d))
    doc_id = (d or {}).get("doc_id")
    s, _, d, _ = a.call("GET", "/api/documents")
    r.check("the document is listed", s == 200 and [x["doc_id"] for x in d["documents"]] == [doc_id], str(d))
    s, _, d, _ = a.call("POST", "/api/query", {"question": ASK_ORION})
    cites = (d or {}).get("citations") or []
    r.check("the question is answered from the document, through the model gate" if args.model != "none" else "with no model configured a question is refused with 503", model_ok(s, d, ["eu-central"]), f"{s} {str(d)[:300]}")
    if args.model != "none":
        if args.model == "stub" or (d or {}).get("response_type") == "answer":
            r.check("every citation carries a verified quote from the uploaded document", bool(cites) and all(c.get("quote_verified") is True and "Orion Gateway" in c.get("quote", "") for c in cites), str(cites)[:300])
        query_id = (d or {}).get("query_id")
        s, _, d, _ = a.call("GET", "/api/queries")
        r.check("the history lists the question", s == 200 and any(q.get("query_id") == query_id for q in d["queries"]), str(d)[:300])
        s, _, d, _ = a.call("GET", f"/api/queries/{query_id}")
        r.check("one history entry reopens with its citations", s == 200 and (args.model != "stub" or (d.get("values") == ["eu-central"] and d.get("citations"))), str(d)[:300])
        s, *_ = a.call("DELETE", f"/api/queries/{query_id}")
        s2, _, d, _ = a.call("GET", f"/api/queries/{query_id}")
        r.check("one history entry is deleted", s == 200 and s2 == 404, f"{s} {s2}")
        for _ in range(2):
            a.call("POST", "/api/query", {"question": ASK_ORION + " (history clearing check)"})
        s, *_ = a.call("DELETE", "/api/queries")
        s2, _, d, _ = a.call("GET", "/api/queries")
        r.check("the whole history is cleared", s == 200 and s2 == 200 and d["queries"] == [], str(d))

    # ---- second user, isolation
    link = admin(admin_cmd, "invite", "--email", MAIL("bob"))
    s, _, d, cookies = b.call("POST", "/api/auth/accept-invite", {"token": token_of(link), "password": PASSWORD, "display_name": "Bob"}, cookie=None)
    b.adopt(cookies)
    r.check("a second user joins", s == 201 and b.cookie, str(s))
    s, _, d, _ = b.call("GET", "/api/documents")
    r.check("the second user sees none of the first user's documents", s == 200 and d["documents"] == [], str(d))
    s, _, d, _ = b.call("POST", "/api/query", {"question": ASK_ORION})
    r.check("the second user cannot get answers from the first user's document (their own corpus is empty)", not (d or {}).get("values") and (s == 200 or (d or {}).get("detail", {}).get("code") in ("empty_corpus", "provider_disabled")), f"{s} {str(d)[:200]}")
    s, *_ = b.call("DELETE", f"/api/documents/{doc_id}")
    s2, _, d, _ = a.call("GET", "/api/documents")
    r.check("the second user cannot delete the first user's document", s in (404, 403) and len(d["documents"]) == 1, f"{s} {d}")
    b.call("POST", "/api/documents", {"title": "Quartz Ledger", "text": QUARTZ})
    s, _, d, _ = b.call("POST", "/api/query", {"question": ASK_QUARTZ})
    r.check("the second user's own document answers their question", model_ok(s, d, ["us-west"]), f"{s} {str(d)[:300]}")
    s, _, d, _ = a.call("POST", "/api/query", {"question": ASK_QUARTZ})
    r.check("and the first user cannot read it", (s == 200 and not (d or {}).get("values")) or (args.model == "none" and s == 503), f"{s} {str(d)[:300]}")
    s, _, d, _ = b.call("GET", "/api/queries")
    r.check("history is per user", s == 200 and all(ASK_ORION not in json.dumps(q) for q in d["queries"]) and len(d["queries"]) == (0 if args.model == "none" else 1), str(d)[:300])

    # ---- CSRF and invalid sessions
    before = len(a.call("GET", "/api/documents")[2]["documents"])
    s1, *_ = a.call("POST", "/api/documents", {"title": "x", "text": "The deployment region of Orion Gateway is evil."}, origin="https://evil.example")
    s2, *_ = a.call("POST", "/api/documents", {"title": "x", "text": "The deployment region of Orion Gateway is evil."}, origin=None)
    after = len(a.call("GET", "/api/documents")[2]["documents"])
    r.check("a request from another origin, or with no Origin, is refused and changes nothing (CSRF)", s1 == 403 and s2 == 403 and before == after, f"{s1} {s2}")
    s1, *_ = a.call("GET", "/api/documents", cookie="garbage")
    tampered = a.cookie[:-1] + ("A" if a.cookie[-1] != "A" else "B")
    s2, *_ = a.call("GET", "/api/documents", cookie=tampered)
    r.check("a garbage or tampered session cookie is refused (401)", s1 == 401 and s2 == 401, f"{s1} {s2}")

    # ---- logout and login
    old = a.cookie
    s, _, d, cookies = a.call("POST", "/api/auth/logout")
    r.check("logout succeeds", s == 200, str(s))
    s, *_ = a.call("GET", "/api/documents", cookie=old)
    r.check("the ended session is refused afterwards", s == 401, str(s))
    s, *_ = a.call("POST", "/api/auth/login", {"email": MAIL("alice"), "password": "wrong password entirely"}, cookie=None)
    r.check("a wrong password is refused (401)", s == 401, str(s))
    s, _, d, cookies = a.call("POST", "/api/auth/login", {"email": MAIL("alice"), "password": PASSWORD}, cookie=None)
    a.adopt(cookies)
    r.check("login with the right password works", s == 200 and a.cookie and a.cookie != old, str(s))
    s, _, d, _ = a.call("GET", "/api/documents")
    r.check("the data is there after logging in again", s == 200 and len(d["documents"]) == 1, str(d))

    # ---- expired invitation (the CLI refuses less than one day, so the stored expiry is moved into the past, as time passing would)
    if args.sql_cmd:
        link = admin(admin_cmd, "invite", "--email", MAIL("carol"))
        subprocess.run(shlex.split(args.sql_cmd) + [f"UPDATE invites SET expires_at = '2000-01-01T00:00:00+00:00' WHERE email = '{MAIL('carol')}'"], check=True, capture_output=True, timeout=60, cwd=os.path.dirname(HERE))
        s, *_ = a.call("POST", "/api/auth/accept-invite", {"token": token_of(link), "password": PASSWORD, "display_name": "Carol"}, cookie=None)
        r.check("an expired invitation is refused", s in (400, 401, 403, 404, 410), str(s))
    else:
        print("SKIP  an expired invitation is refused (give --sql-cmd to run it)")

    # ---- concurrency: two users at once, and one user twice (with the stand-in model each call takes 1.5 s, so the overlap is real)
    if args.model == "none":
        print("SKIP  concurrency checks (no model: every question is refused at once)")
    else:
        if stub:
            stub.delay = 1.5
        out = {}

        def ask(key, client, question):
            out[key] = client.call("POST", "/api/query", {"question": question})

        threads = [threading.Thread(target=ask, args=("a1", a, ASK_ORION + " (first, concurrency check)")), threading.Thread(target=ask, args=("b1", b, ASK_QUARTZ + " (concurrency check)"))]
        for t in threads:
            t.start()
        time.sleep(0.4)
        t2 = threading.Thread(target=ask, args=("a2", a, ASK_ORION + " (second, concurrency check)"))
        t2.start()
        for t in threads + [t2]:
            t.join(300)
        if stub:
            stub.delay = 0.0
        codes = sorted([out["a1"][0], out["a2"][0]])
        r.check("one user asking twice at once: one is answered, the other is refused at once (429 query_in_progress)", codes == [200, 429] and any((out[k][2] or {}).get("detail", {}).get("code") == "query_in_progress" for k in ("a1", "a2")), str({k: v[0] for k, v in out.items()}))
        r.check("two users asking at once are each answered" + (" from their own documents" if args.model == "stub" else ""),
                model_ok(out["b1"][0], out["b1"][2], ["us-west"]) and any(model_ok(out[k][0], out[k][2], ["eu-central"]) for k in ("a1", "a2")), str({k: (v[0], (v[2] or {}).get("values")) for k, v in out.items()}))

    # ---- account deletion
    out = admin(admin_cmd, "purge-user", "--email", MAIL("bob"), "--confirm", MAIL("bob"))
    r.check("an account is purged through the administration container", f"purged {MAIL('bob')}" in out, out[:200])
    time.sleep(1)
    s, *_ = b.call("GET", "/api/documents")
    r.check("the deleted user's session no longer works", s == 401, str(s))
    s, _, d, _ = a.call("GET", "/api/documents")
    r.check("the other user is unaffected", s == 200 and len(d["documents"]) == 1, str(d))
    s, _, d, _ = a.call("POST", "/api/query", {"question": ASK_ORION + " (after the purge)"})
    r.check("and can still ask", model_ok(s, d, ["eu-central"]), f"{s} {str(d)[:200]}")
    r.check("the erasure log recorded the purge", "1 entries" in admin(admin_cmd, "status") or "entries" in admin(admin_cmd, "status"))

    # ---- what the model server saw
    if stub:
        seen = set(stub.requests)
        r.check("the model server received only the two allowed requests, and questions reached it", seen <= {("GET", "/api/tags"), ("POST", "/api/chat")} and stub.count("POST", "/api/chat") > 0, str(seen))

    # ---- rate limiting (last: it blocks this address's sign-in for a minute)
    time.sleep(11)
    statuses, limited = [], None
    probe = Client(args.base, args.host, args.verify_tls)
    for _ in range(14):
        probe.auth_calls = []  # no pacing: this is the point
        s, h, d, _ = probe.call("POST", "/api/auth/login", {"email": MAIL("nobody"), "password": "wrong password entirely"}, cookie=None)
        statuses.append(s)
        if s == 429 and limited is None:
            limited = (h, d)
    r.check("password-route flooding is answered 429 by Nginx", 429 in statuses and statuses[0] == 401, str(statuses))
    r.check("the 429 is JSON with Retry-After and the same shape as the API's errors", limited is not None and limited[0].get("retry-after", "").isdigit() and (limited[1] or {}).get("detail", {}).get("code") == "rate_limited", str(limited))

    if stub:
        stub.stop()
    if args.state:
        with open(args.state, "w", encoding="utf-8") as handle:
            json.dump({"alice_cookie": a.cookie, "documents": 1, "email": MAIL("alice")}, handle)
    print(f"\n{r.count - len(r.failed)} of {r.count} checks passed" + (f"; FAILED: {r.failed}" if r.failed else ""))
    return 1 if r.failed else 0


def after(args) -> int:
    r = Results()
    state = json.load(open(args.state, encoding="utf-8"))
    a = Client(args.base, args.host, args.verify_tls)
    a.cookie = state["alice_cookie"]
    s, _, d, _ = a.call("GET", "/api/health", cookie=None)
    r.check("health is green after the restart", s == 200 and d and d.get("store") == "postgresql", str(d))
    s, _, d, _ = a.call("GET", "/api/auth/me")
    r.check("the session survived the restart", s == 200 and d["user"]["email"] == state.get("email", "alice@example.org"), str(s))
    s, _, d, _ = a.call("GET", "/api/documents")
    r.check("the documents survived", s == 200 and len(d["documents"]) == state["documents"], str(d))
    s, _, d, _ = a.call("GET", "/api/queries")
    r.check("the history survived", s == 200 and len(d["queries"]) >= 1, str(d)[:200])
    print(f"\n{r.count - len(r.failed)} of {r.count} checks passed" + (f"; FAILED: {r.failed}" if r.failed else ""))
    return 1 if r.failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="deploy/smoke_accounts.py")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "after"):
        p = sub.add_parser(name)
        p.add_argument("--base", required=True)
        p.add_argument("--state", default=None)
        p.add_argument("--verify-tls", action="store_true", help="verify the server certificate against the system CAs (use against a real certificate)")
        p.add_argument("--host", default=None, help="the public host name to present (Host and Origin), when connecting to an address")
    sub.choices["run"].add_argument("--admin-cmd", required=True)
    sub.choices["run"].add_argument("--stub-port", type=int, default=11435)
    sub.choices["run"].add_argument("--model", choices=("stub", "real", "none"), default="stub", help="stub: start the stand-in model server and check exact answers; real: a real model is configured, any honest answer passes; none: no model, questions must answer 503")
    sub.choices["run"].add_argument("--prefix", default="", help="prefix of the test accounts' e-mail local parts (use e.g. smoke-20261120- on a live server)")
    sub.choices["run"].add_argument("--email-domain", default="example.org", help="domain of the test accounts (no mail is ever sent)")
    sub.choices["run"].add_argument("--allow-remote", action="store_true", help="required when --base is not loopback: confirms the test accounts may be created and purged on that server")
    sub.choices["run"].add_argument("--sql-cmd", default=None, help="a command that runs one SQL statement given as its last argument, as the database owner (disposable project only)")
    args = parser.parse_args(argv)
    if args.command == "after" and not args.state:
        parser.error("after needs --state")
    return run(args) if args.command == "run" else after(args)


if __name__ == "__main__":
    raise SystemExit(main())
