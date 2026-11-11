"""Deployment smoke checks for the PRODUCTION configuration (standard library only). Used by CI and runnable locally:

    python deploy/db.py smoke            read-only checks against a running `stack-up` (nothing is written)
    python deploy/db.py smoke --write    DISPOSABLE stacks only (GitHub Actions, or EBR_SMOKE_ALLOW_WRITE=1): refuses unless the database is empty, adds one clearly
                                         named document, restarts the backend to prove persistence, and always removes the document again (by title, with retries)

What it proves, from the outside and from `docker inspect`: only the Nginx port is published (loopback, one port), the UI and its security headers,
the API through the proxy, foreign Host/Origin and oversized bodies are refused, API docs are hidden, the model server is absent (503, not a crash),
every container is unprivileged / read-only / capability-free, the migration job finished with exit code 0, and the database password appears in
no container log and no image metadata. The password is read from the secret file only to be searched for; it is never printed.

``docker(args, compose=True)`` runs `docker compose -f compose.yaml <args>` (or the plain docker CLI with compose=False) and returns ``(returncode, stdout)``; db.py supplies it (the tests supply fakes).
"""

import http.client
import json
import os
import socket
import time

SERVICES = ("postgres", "backend", "frontend")
SMOKE_TITLE = "ci-smoke-document"
SECRET_TARGET = "/run/secrets/ebr_db_password"
REFUSALS = (ConnectionError, http.client.RemoteDisconnected, http.client.BadStatusLine, socket.timeout, OSError)


class Report:
    def __init__(self, out=print):
        self.results, self.out = [], out

    def check(self, name, ok, detail=""):
        self.results.append((name, bool(ok), detail))
        self.out(("PASS " if ok else "FAIL ") + name + ("" if ok or not detail else f": {detail}"))
        return bool(ok)

    @property
    def failed(self):
        return [r for r in self.results if not r[1]]


def http_call(port, method, path, body=None, headers=None, host="127.0.0.1", timeout=15):
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        payload = None if body is None else (body if isinstance(body, (bytes, bytearray)) else json.dumps(body).encode("utf-8"))
        hdrs = dict(headers or {})
        if payload is not None:
            hdrs.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=payload, headers=hdrs)
        response = conn.getresponse()
        data = response.read()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, data
    finally:
        conn.close()


def as_json(data):
    try:
        return json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


def port_is_closed(port, host="127.0.0.1"):
    try:
        with socket.create_connection((host, port), timeout=2):
            return False
    except OSError:
        return True


def compose_ps(docker):
    code, out = docker(["ps", "-a", "--format", "json"])
    if code != 0:
        raise RuntimeError("docker compose ps failed")
    text = out.strip()
    rows = json.loads(text) if text.startswith("[") else [json.loads(line) for line in text.splitlines() if line.strip()]
    return {row["Service"]: row for row in rows}


def wait_healthy(port, seconds=90):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            status, _, data = http_call(port, "GET", "/api/health", timeout=5)
            if status == 200 and (as_json(data) or {}).get("store") == "postgresql":
                return True
        except REFUSALS:
            pass
        time.sleep(2)
    return False


def run(docker, port, write=False, password_file=None, out=print):
    r = Report(out)
    rows = compose_ps(docker)

    # ---- topology: what is published, what is healthy, what ran
    r.check("all four services exist", set(rows) == {"postgres", "migrate", "backend", "frontend"}, str(sorted(rows)))
    published = [(svc, p) for svc, row in rows.items() for p in (row.get("Publishers") or []) if p.get("PublishedPort")]
    r.check("exactly one published port: the frontend on 127.0.0.1", len(published) == 1 and published[0][0] == "frontend" and published[0][1].get("URL") == "127.0.0.1"
            and published[0][1].get("PublishedPort") == port, str(published))
    r.check("services healthy", all(rows.get(s, {}).get("Health") == "healthy" and rows[s].get("State") == "running" for s in SERVICES), str({s: rows.get(s, {}).get("Health") for s in SERVICES}))
    ids = {s: rows[s]["ID"] for s in rows}
    code, inspected = docker(["inspect", *[ids[s] for s in ("postgres", "migrate", "backend", "frontend") if s in ids]], compose=False)
    info = {i["Config"]["Labels"].get("com.docker.compose.service"): i for i in json.loads(inspected)} if code == 0 else {}
    r.check("the migration job finished with exit code 0", info.get("migrate", {}).get("State", {}).get("ExitCode") == 0 and info["migrate"]["State"].get("Status") == "exited")
    for service in SERVICES:
        i = info.get(service)
        host = (i or {}).get("HostConfig", {})
        user = (i or {}).get("Config", {}).get("User", "")
        r.check(f"{service}: read-only filesystem, no new privileges, not privileged, capabilities dropped",
                bool(i) and host.get("ReadonlyRootfs") is True and "no-new-privileges:true" in (host.get("SecurityOpt") or []) and not host.get("Privileged")
                and "ALL" in (host.get("CapDrop") or []))
        if service != "postgres":  # the PostgreSQL entrypoint starts as root only to fix ownership, then runs as the postgres user
            r.check(f"{service}: runs as a non-root user", user not in ("", "0", "root") and not user.startswith("0:"), user)
    stray = [m.get("Source") for i in info.values() for m in (i.get("Mounts") or []) if m.get("Type") == "bind" and m.get("Destination") != SECRET_TARGET]
    r.check("no container uses host networking, and the only host bind mount is the read-only secret file (no Docker socket, no source tree)",
            all(i["HostConfig"].get("NetworkMode") != "host" for i in info.values()) and not stray, str(stray))

    # ---- closed ports
    for closed in (5432, 5433, 8731):
        r.check(f"host port {closed} is closed", port_is_closed(closed))

    # ---- the UI
    status, headers, body = http_call(port, "GET", "/")
    r.check("UI served", status == 200 and b"<div id=\"root\"" in body, str(status))
    r.check("security headers", headers.get("x-content-type-options") == "nosniff" and headers.get("x-frame-options") == "DENY"
            and "default-src 'none'" in headers.get("content-security-policy", "") and "unsafe-inline" not in headers.get("content-security-policy", ""))
    r.check("single-page-app fallback", http_call(port, "GET", "/some/client/route")[0] == 200)
    r.check("nginx health endpoint", http_call(port, "GET", "/nginx-health")[0] == 200)

    # ---- the API through the proxy
    status, _, data = http_call(port, "GET", "/api/health")
    health = as_json(data) or {}
    r.check("API health through Nginx reports PostgreSQL", status == 200 and health.get("store") == "postgresql" and bool(health.get("api_version")), f"{status} {health.get('store')}")
    r.check("API documentation is not exposed", all(http_call(port, "GET", f"/api/{p}")[0] == 404 for p in ("docs", "redoc", "openapi.json")))
    status, _, data = http_call(port, "POST", "/api/query", {"question": "Is a model configured?"})
    r.check("without a model, a question gets 503 provider_disabled (not a crash)", status == 503 and "provider_disabled" in json.dumps(as_json(data)), str(status))
    r.check("empty title is rejected by validation", http_call(port, "POST", "/api/documents", {"title": "", "text": "x"})[0] == 422)

    # ---- guards
    try:
        status = http_call(port, "GET", "/api/health", headers={"Host": "evil.example:8080"})[0]
        r.check("a foreign Host header gets no answer (DNS-rebinding guard)", False, f"answered {status}")
    except REFUSALS:
        r.check("a foreign Host header gets no answer (DNS-rebinding guard)", True)
    r.check("a foreign Origin is refused with 403", http_call(port, "GET", "/api/health", headers={"Origin": "http://evil.example"})[0] == 403)
    r.check("a 3 MB body is refused with 413", http_call(port, "POST", "/api/documents", b"x" * 3_000_000)[0] == 413)

    # ---- the password is nowhere it should not be
    if password_file and os.path.exists(password_file):
        with open(password_file, encoding="utf-8") as handle:
            secret = handle.read().strip()
        code, logs = docker(["logs", "--no-color"]) if secret else (0, "")
        images = {i["Config"]["Image"] for i in info.values()}
        leaked = [("logs", secret in logs)]
        for image in sorted(images):
            c1, history = docker(["history", "--no-trunc", image], compose=False)
            c2, meta = docker(["inspect", image], compose=False)
            leaked.append((image, secret in history or secret in meta))
        env_leak = any(secret in "\n".join(i["Config"].get("Env") or []) for i in info.values())
        r.check("the database password is in no log, image history, image metadata or container environment", code == 0 and not any(x for _, x in leaked) and not env_leak,
                "found in: " + ", ".join(n for n, x in leaked if x) + (" environment" if env_leak else ""))
    else:
        r.check("secret-leak scan (needs the password file)", False, "no password file to search for")

    # ---- write path and persistence (opt-in: it changes the data, then puts it back)
    if write:
        existing = stored_documents(port)
        foreign = [d for d in existing if d.get("title") != SMOKE_TITLE]
        if not r.check("write checks run only on an EMPTY database (a throw-away CI stack, never real data)", not foreign, f"{len(foreign)} existing document(s); nothing was written"):
            return r
        remove_smoke_documents(port, docker)  # leftovers of an earlier smoke run that died half way
        try:
            status, _, data = http_call(port, "POST", "/api/documents", {"title": SMOKE_TITLE, "text": "The smoke test marker stays after a backend restart."})
            doc_id = (as_json(data) or {}).get("doc_id")
            r.check("a document can be added through Nginx", status == 201 and bool(doc_id), str(status))
            r.check("the document is listed", doc_id in [d.get("doc_id") for d in stored_documents(port)])
            code, _ = docker(["restart", "backend"])
            r.check("backend restarted", code == 0 and wait_healthy(port))
            r.check("the document survived the backend restart (it is in PostgreSQL, not in memory)", doc_id in [d.get("doc_id") for d in stored_documents(port)])
        finally:
            # Runs on every path (failed check, exception, restart that left the backend down): removes by TITLE, so even a half-created document goes.
            left = remove_smoke_documents(port, docker)
            r.check("no smoke document is left behind", left == 0, f"{left} left")
    return r


def stored_documents(port):
    status, _, data = http_call(port, "GET", "/api/documents")
    if status != 200:
        raise RuntimeError(f"listing documents returned {status}")
    return (as_json(data) or {}).get("documents", [])


def remove_smoke_documents(port, docker, attempts=3):
    """Deletes every document titled SMOKE_TITLE (and only those), retrying while the backend recovers. Returns how many are still there."""
    remaining = -1
    for attempt in range(attempts):
        try:
            if attempt:
                docker(["start", "backend"])  # harmless if it is already running; revives a backend a failed restart left down
                wait_healthy(port, seconds=60)
            for doc in [d for d in stored_documents(port) if d.get("title") == SMOKE_TITLE]:
                http_call(port, "DELETE", f"/api/documents/{doc['doc_id']}")
            remaining = len([d for d in stored_documents(port) if d.get("title") == SMOKE_TITLE])
            if remaining == 0:
                return 0
        except (OSError, RuntimeError, KeyError, ValueError):
            continue
    return remaining if remaining >= 0 else 1


def write_allowed(env):
    """--write changes data and restarts the backend, so it runs only where the stack is disposable: on GitHub Actions, or when you say so explicitly."""
    return env.get("GITHUB_ACTIONS") == "true" or env.get("EBR_SMOKE_ALLOW_WRITE") == "1"


def cli(args, docker, env=None, out=print):
    env = os.environ if env is None else env
    write = "--write" in args
    unknown = [a for a in args if a != "--write"]
    if unknown:
        out(f"unknown argument(s): {' '.join(unknown)}")
        return 2
    if write and not write_allowed(env):
        out("refused: --write adds a document and restarts the backend, so it runs only against a disposable stack. It is allowed automatically on GitHub Actions "
            "(GITHUB_ACTIONS=true); anywhere else set EBR_SMOKE_ALLOW_WRITE=1 yourself, and use a separate COMPOSE_PROJECT_NAME / EBR_PUBLIC_PORT, never your real data. Nothing was done.")
        return 2
    port = int((env.get("EBR_PUBLIC_PORT") or "8080").strip())
    password_file = env.get("EBR_DB_PASSWORD_FILE") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "secrets", "ebr_db_password.txt")
    try:
        report = run(docker, port, write=write, password_file=password_file, out=out)
    except (RuntimeError, OSError, KeyError, ValueError) as error:
        out(f"FAIL smoke could not run: {error}. Is the stack up (python deploy/db.py stack-up)?")
        return 1
    out(f"{len(report.results) - len(report.failed)} passed, {len(report.failed)} failed")
    return 1 if report.failed else 0
