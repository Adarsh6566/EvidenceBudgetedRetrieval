"""The CI workflow (.github/workflows/ci.yml) and the deployment smoke checks (deploy/smoke.py).

The workflow itself can only run on GitHub; these tests pin what it must never lose (read-only permissions, no deploy or registry step, actions pinned
to commit SHAs, the password masked before it is written and never echoed, the same Python/Node versions as the images) and exercise the smoke-check
logic against a fake Docker and a fake HTTP server, including the ways it must FAIL.
"""

import json
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "deploy"))
import smoke as S  # noqa: E402

WORKFLOW = open(os.path.join(ROOT, ".github", "workflows", "ci.yml"), encoding="utf-8").read()
CODE = "\n".join(line for line in WORKFLOW.splitlines() if not line.strip().startswith("#"))


def job(name):
    body = CODE.split("\njobs:\n", 1)[1]
    parts = re.split(r"^  (\w+):\n", body, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))[name]


# --------------------------------------------------------------------------- the workflow file


def test_the_workflow_runs_on_push_pull_request_and_by_hand_with_read_only_permissions():
    assert re.search(r"^on:\n  push:\n    branches: \[main\]\n  pull_request:\n  workflow_dispatch:", CODE, re.M)
    assert re.search(r"^permissions:\n  contents: read$", CODE, re.M) and "write" not in re.findall(r"^permissions:\n((?:  .*\n)+)", CODE + "\n", re.M)[0]
    assert set(re.findall(r"^  (\w+):\n    name:", CODE, re.M)) == {"python", "frontend", "postgres", "stack"}


def test_nothing_in_the_workflow_can_publish_push_an_image_or_deploy():
    lowered = CODE.lower()
    for forbidden in ("docker login", "docker push", "docker/login-action", "docker/build-push-action", "ghcr.io", "push: true", "pull_request_target", "packages: write",
                      "id-token", "ssh ", "scp ", "kubectl", "aws ", "az ", "gcloud", "environment:", "deploy:", "${{ secrets.", "github_token"):
        assert forbidden not in lowered, forbidden


def test_every_third_party_action_is_pinned_to_a_full_commit_sha_and_checkout_keeps_no_credentials():
    uses = re.findall(r"^\s+- uses: (\S+)", CODE, re.M)
    assert uses and all(re.fullmatch(r"actions/[a-z\-]+@[0-9a-f]{40}", u) for u in uses), uses
    assert CODE.count("persist-credentials: false") == len([u for u in uses if u.startswith("actions/checkout")])


def test_the_database_password_is_generated_per_run_masked_before_it_is_written_and_never_printed():
    for name in ("postgres", "stack"):
        block = job(name)
        assert block.index("::add-mask::") < block.index("secrets/ebr_db_password.txt")
        assert 'password="$(openssl rand -hex 24)"' in block and "install -d -m 700 secrets" in block
        for line in block.splitlines():
            if re.search(r"\$\{?password\}?", line) and "echo" in line:
                assert "::add-mask::${password}" in line, line  # the only echo of the value is the mask registration
    assert "cat secrets" not in CODE.replace('"$(cat secrets/ebr_db_password.txt)"', "")  # reading it into a grep -F is fine; printing is not
    assert "set -x" not in CODE and "-x" not in re.findall(r"set -(\w+)", CODE)


def test_ci_uses_the_same_python_and_node_versions_and_pinned_dependencies_as_the_images():
    backend, frontend = open(os.path.join(ROOT, "Dockerfile.backend"), encoding="utf-8").read(), open(os.path.join(ROOT, "Dockerfile.frontend"), encoding="utf-8").read()
    py = re.search(r"FROM python:(\d+\.\d+)", backend).group(1)
    node = re.search(r"FROM node:(\d+)", frontend).group(1)
    assert CODE.count(f'python-version: "{py}"') == 3 and f'node-version: "{node}"' in CODE
    assert "pip install -r requirements-api.lock -r requirements-dev.txt" in job("python") and "npm ci" in job("frontend")
    assert "python -m pytest tests" in job("python") and "PYTHONPATH: code:tests/unit" in job("python")


def test_the_jobs_cover_images_compose_migrations_integration_tests_and_smoke_checks_with_the_projects_own_tooling():
    pg, stack, fe = job("postgres"), job("stack"), job("frontend")
    assert "compose.yaml config -q" in pg and "compose.dev-db.yaml config -q" in pg and "deploy/db.py up" in pg and "deploy/db.py test" in pg
    assert 'grep -q "up to date"' in pg and pg.count("deploy/db.py migrate") == 2  # applied, then rerun: must be a no-op
    assert "deploy/db.py stack-up" in stack and "deploy/db.py smoke --write" in stack and "compose.yaml config -q" in stack  # stack-up builds both images
    assert "npm test" in fe and "npm run build" in fe and "npm audit --audit-level=high" in fe
    for name in ("postgres", "stack"):
        assert re.search(r"if: always\(\)\n\s+run: python deploy/db\.py (down|stack-down)", job(name))
    assert "down -v" not in CODE and "volume rm" not in CODE


def test_the_secret_and_backups_never_enter_git_through_ci_or_the_images():
    ignore = open(os.path.join(ROOT, ".gitignore"), encoding="utf-8").read().split()
    assert "secrets/" in ignore and "backups/" in ignore and ".env" in ignore
    assert not os.path.exists(os.path.join(ROOT, ".github", "workflows", "deploy.yml"))


# --------------------------------------------------------------------------- the smoke checks, against fakes


def healthy_docker(publishers=None, extra_env=None, user="10001:10001", logs="", mounts=None):
    publishers = publishers if publishers is not None else {"frontend": [{"URL": "127.0.0.1", "TargetPort": 8080, "PublishedPort": 8080, "Protocol": "tcp"}]}
    rows, inspect = [], []
    for service in ("postgres", "migrate", "backend", "frontend"):
        rows.append({"Service": service, "ID": f"id_{service}", "State": "exited" if service == "migrate" else "running",
                     "Health": "" if service == "migrate" else "healthy", "Publishers": publishers.get(service, [])})
        inspect.append({"Id": f"id_{service}", "Config": {"Labels": {"com.docker.compose.service": service}, "Env": extra_env or ["A=b"], "Image": f"img_{service}",
                                                          "User": "" if service == "postgres" else user},
                        "State": {"ExitCode": 0, "Status": "exited" if service == "migrate" else "running"},
                        "Mounts": mounts if mounts is not None else [{"Type": "bind", "Source": "/x/secret", "Destination": "/run/secrets/ebr_db_password"}],
                        "HostConfig": {"ReadonlyRootfs": True, "SecurityOpt": ["no-new-privileges:true"], "Privileged": False, "CapDrop": ["ALL"], "NetworkMode": "ebr_private", "Binds": None}})

    def docker(args, compose=True):
        if args[:1] == ["ps"]:
            return 0, "\n".join(json.dumps(r) for r in rows)
        if args[:1] == ["inspect"]:
            return 0, json.dumps(inspect if len(args) > 2 else [{"Config": {}}])
        if args[:1] == ["logs"]:
            return 0, logs
        if args[:1] == ["history"]:
            return 0, "layer"
        if args[:1] == ["restart"]:
            return 0, ""
        return 1, ""
    return docker


class FakeWeb:
    def __init__(self, overrides=None, delete_failures=0):
        self.docs, self.overrides, self.delete_failures = {}, overrides or {}, delete_failures
        self.writes = []

    def __call__(self, port, method, path, body=None, headers=None, host="127.0.0.1", timeout=15):
        key = (method, path)
        if method in ("POST", "DELETE") and path.startswith("/api/documents"):
            self.writes.append((method, path))
        if key in self.overrides:
            return self.overrides[key]
        headers = headers or {}
        sec = {"x-content-type-options": "nosniff", "x-frame-options": "DENY", "content-security-policy": "default-src 'none'; script-src 'self'"}
        if headers.get("Host") == "evil.example:8080":
            raise ConnectionResetError
        if headers.get("Origin"):
            return 403, {}, b"{}"
        if path in ("/", "/some/client/route"):
            return 200, sec, b'<html><div id="root"></div>'
        if path == "/nginx-health":
            return 200, {}, b"ok"
        if path in ("/api/docs", "/api/redoc", "/api/openapi.json"):
            return 404, {}, b""
        if path == "/api/health":
            return 200, {}, json.dumps({"store": "postgresql", "api_version": "0.2.0"}).encode()
        if (method, path) == ("POST", "/api/query"):
            return 503, {}, b'{"detail":{"code":"provider_disabled"}}'
        if (method, path) == ("POST", "/api/documents"):
            if isinstance(body, (bytes, bytearray)):
                return 413, {}, b"{}"
            if not body.get("title"):
                return 422, {}, b"{}"
            self.docs["d_new"] = body
            return 201, {}, b'{"doc_id":"d_new"}'
        if (method, path) == ("GET", "/api/documents"):
            return 200, {}, json.dumps({"documents": [{"doc_id": k, "title": v["title"]} for k, v in self.docs.items()]}).encode()
        if method == "DELETE" and path.startswith("/api/documents/"):
            if self.delete_failures:
                self.delete_failures -= 1
                return 500, {}, b"{}"
            self.docs.pop(path.rsplit("/", 1)[1], None)
            return 200, {}, b"{}"
        return 500, {}, b""


@pytest.fixture
def web(monkeypatch):
    fake = FakeWeb()
    monkeypatch.setattr(S, "http_call", fake)
    monkeypatch.setattr(S, "port_is_closed", lambda port, host="127.0.0.1": True)
    monkeypatch.setattr(S, "wait_healthy", lambda port, seconds=90: True)
    return fake


def failures(report):
    return [name for name, ok, _ in report.results if not ok]


def test_a_healthy_production_stack_passes_every_check_read_only_and_with_writes(web, tmp_path):
    pw = tmp_path / "pw.txt"
    pw.write_text("s3cret-value")
    quiet = S.run(healthy_docker(), 8080, write=False, password_file=str(pw), out=lambda _: None)
    assert failures(quiet) == [] and len(quiet.results) >= 25 and web.docs == {}  # read-only: nothing was written
    loud = S.run(healthy_docker(), 8080, write=True, password_file=str(pw), out=lambda _: None)
    assert failures(loud) == [] and web.docs == {}  # the test document was added, survived the restart, and was removed again


def test_the_smoke_checks_fail_when_a_second_port_is_published_or_the_wrong_interface_is_used(web, tmp_path):
    pw = tmp_path / "pw.txt"
    pw.write_text("x" * 20)
    wide = {"frontend": [{"URL": "0.0.0.0", "PublishedPort": 8080}]}
    assert any("exactly one published port" in n for n in failures(S.run(healthy_docker(wide), 8080, password_file=str(pw), out=lambda _: None)))
    leaky = {"frontend": [{"URL": "127.0.0.1", "PublishedPort": 8080}], "postgres": [{"URL": "127.0.0.1", "PublishedPort": 5433}]}
    assert any("exactly one published port" in n for n in failures(S.run(healthy_docker(leaky), 8080, password_file=str(pw), out=lambda _: None)))


def test_the_smoke_checks_fail_on_a_leaked_password_a_root_container_or_an_exposed_port(web, tmp_path, monkeypatch):
    pw = tmp_path / "pw.txt"
    pw.write_text("topsecretpassword")
    leaked_log = failures(S.run(healthy_docker(logs="connecting with topsecretpassword"), 8080, password_file=str(pw), out=lambda _: None))
    assert any("password is in no log" in n for n in leaked_log)
    leaked_env = failures(S.run(healthy_docker(extra_env=["EBR_DB_PASSWORD=topsecretpassword"]), 8080, password_file=str(pw), out=lambda _: None))
    assert any("password is in no log" in n for n in leaked_env)
    assert any("non-root" in n for n in failures(S.run(healthy_docker(user="0"), 8080, password_file=str(pw), out=lambda _: None)))
    monkeypatch.setattr(S, "port_is_closed", lambda port, host="127.0.0.1": port != 5432)
    assert failures(S.run(healthy_docker(), 8080, password_file=str(pw), out=lambda _: None)) == ["host port 5432 is closed"]


def test_the_smoke_checks_fail_when_a_container_mounts_the_docker_socket_or_the_source_tree(web, tmp_path):
    pw = tmp_path / "pw.txt"
    pw.write_text("w" * 20)
    for source in ("/var/run/docker.sock", "/home/runner/work/repo"):
        mounts = [{"Type": "bind", "Source": source, "Destination": "/mnt"}, {"Type": "volume", "Source": "pgdata", "Destination": "/var/lib/postgresql/data"}]
        assert any("host bind mount" in n for n in failures(S.run(healthy_docker(mounts=mounts), 8080, password_file=str(pw), out=lambda _: None))), source
    named_volume_only = [{"Type": "volume", "Source": "pgdata", "Destination": "/var/lib/postgresql/data"}]
    assert failures(S.run(healthy_docker(mounts=named_volume_only), 8080, password_file=str(pw), out=lambda _: None)) == []  # a named volume is not a host bind


def test_the_smoke_checks_fail_when_the_guards_or_the_headers_are_missing(monkeypatch, tmp_path):
    pw = tmp_path / "pw.txt"
    pw.write_text("y" * 20)
    monkeypatch.setattr(S, "port_is_closed", lambda port, host="127.0.0.1": True)
    base = FakeWeb()

    def no_host_guard(port, method, path, body=None, headers=None, **kw):
        if (headers or {}).get("Host") == "evil.example:8080":
            return 200, {}, b"{}"  # answered: DNS rebinding possible
        return base(port, method, path, body, headers, **kw)

    monkeypatch.setattr(S, "http_call", no_host_guard)
    assert failures(S.run(healthy_docker(), 8080, password_file=str(pw), out=lambda _: None)) == ["a foreign Host header gets no answer (DNS-rebinding guard)"]
    docs_open = FakeWeb({("GET", "/api/docs"): (200, {}, b"")})
    monkeypatch.setattr(S, "http_call", docs_open)
    assert failures(S.run(healthy_docker(), 8080, password_file=str(pw), out=lambda _: None)) == ["API documentation is not exposed"]
    weak = FakeWeb({("GET", "/"): (200, {"x-content-type-options": "nosniff"}, b'<div id="root"')})
    monkeypatch.setattr(S, "http_call", weak)
    assert failures(S.run(healthy_docker(), 8080, password_file=str(pw), out=lambda _: None)) == ["security headers"]


def test_the_password_is_never_printed_even_when_it_is_found_and_a_missing_secret_file_is_a_failure(web, tmp_path):
    pw = tmp_path / "pw.txt"
    pw.write_text("do-not-print-me-0123456789")
    lines = []
    S.run(healthy_docker(logs="x do-not-print-me-0123456789 y"), 8080, password_file=str(pw), out=lines.append)
    assert not any("do-not-print-me" in line for line in lines)
    assert any("secret-leak scan" in n for n in failures(S.run(healthy_docker(), 8080, password_file=str(tmp_path / "missing.txt"), out=lambda _: None)))


def test_the_command_line_reports_exit_codes_and_bad_arguments(web, tmp_path):
    pw = tmp_path / "pw.txt"
    pw.write_text("z" * 20)
    lines = []
    env = {"EBR_PUBLIC_PORT": "8080", "EBR_DB_PASSWORD_FILE": str(pw)}
    assert S.cli([], healthy_docker(), env=env, out=lines.append) == 0 and "0 failed" in lines[-1]
    assert S.cli(["--bogus"], healthy_docker(), env=env, out=lines.append) == 2
    assert S.cli([], lambda args, compose=True: (1, ""), env=env, out=lines.append) == 1 and "stack-up" in lines[-1]


# --------------------------------------------------------------------------- --write can only touch a disposable, empty stack, and always cleans up


def run_write(web, tmp_path, docker=None, name="pw.txt"):
    pw = tmp_path / name
    pw.write_text("q" * 20)
    return S.run(docker or healthy_docker(), 8080, write=True, password_file=str(pw), out=lambda _: None)


def test_write_mode_is_refused_unless_the_stack_is_disposable_and_nothing_is_sent(web, tmp_path):
    lines = []
    docker_calls = []
    env = {"EBR_PUBLIC_PORT": "8080"}
    assert S.cli(["--write"], lambda args, compose=True: docker_calls.append(args) or (0, ""), env=env, out=lines.append) == 2
    assert "disposable" in lines[0] and "EBR_SMOKE_ALLOW_WRITE=1" in lines[0] and docker_calls == [] and web.writes == []  # not even a docker or HTTP call
    assert S.cli(["--write"], healthy_docker(), env={**env, "GITHUB_ACTIONS": "false", "EBR_SMOKE_ALLOW_WRITE": "0"}, out=lines.append) == 2
    assert S.write_allowed({"GITHUB_ACTIONS": "true"}) and S.write_allowed({"EBR_SMOKE_ALLOW_WRITE": "1"}) and not S.write_allowed({})


def test_write_mode_refuses_a_database_that_already_holds_documents(web, tmp_path):
    web.docs["d_real"] = {"title": "Quarterly report", "text": "real data"}
    report = run_write(web, tmp_path)
    assert failures(report) == ["write checks run only on an EMPTY database (a throw-away CI stack, never real data)"]
    assert not [w for w in web.writes if w[0] == "DELETE"] and set(web.docs) == {"d_real"}  # nothing added or deleted (the two rejected-input POSTs of the read-only part never store anything)


def test_write_mode_clears_leftovers_of_an_earlier_failed_run_but_only_those(web, tmp_path):
    web.docs["d_old"] = {"title": S.SMOKE_TITLE, "text": "left by a run that died"}
    assert failures(run_write(web, tmp_path)) == [] and web.docs == {}
    assert ("DELETE", "/api/documents/d_old") in web.writes


def test_the_smoke_document_is_removed_even_when_the_backend_restart_fails(web, tmp_path):
    base = healthy_docker()

    def restart_fails(args, compose=True):
        return (1, "boom") if args[:1] == ["restart"] else base(args, compose)

    report = run_write(web, tmp_path, restart_fails)
    assert "backend restarted" in failures(report) and "no smoke document is left behind" not in failures(report)
    assert web.docs == {}


def test_the_smoke_document_is_removed_when_a_check_raises_midway_and_when_the_first_deletes_fail(web, tmp_path, monkeypatch):
    real = web.__call__
    seen = {"gets": 0}

    def explode_after_create(port, method, path, body=None, headers=None, **kw):
        if method == "GET" and path == "/api/documents" and "d_new" in web.docs:
            seen["gets"] += 1
            if seen["gets"] == 1:
                raise ConnectionResetError("network dropped while listing")
        return real(port, method, path, body, headers, **kw)

    monkeypatch.setattr(S, "http_call", explode_after_create)
    with pytest.raises(ConnectionResetError):
        run_write(web, tmp_path)
    assert web.docs == {}  # the exception propagated, and the document was still deleted
    flaky = FakeWeb(delete_failures=2)  # the first two DELETEs fail (backend still recovering): the cleanup retries
    monkeypatch.setattr(S, "http_call", flaky)
    assert failures(run_write(flaky, tmp_path)) == [] and flaky.docs == {}


def test_a_document_that_cannot_be_removed_is_reported_loudly(web, tmp_path):
    web.delete_failures = 99
    report = run_write(web, tmp_path)
    assert "no smoke document is left behind" in failures(report) and "d_new" in web.docs


def test_the_workflow_targets_only_its_own_runner_and_the_leak_scan_runs_even_after_failures():
    stack, pg = job("stack"), job("postgres")
    assert "COMPOSE_PROJECT_NAME" not in CODE and "EBR_SMOKE_ALLOW_WRITE" not in CODE  # GITHUB_ACTIONS=true alone allows --write, on its own fresh runner
    assert "runs-on: ubuntu-24.04" in stack and "self-hosted" not in CODE  # a GitHub-hosted, discarded machine: there is no production stack on it
    assert re.search(r"if: always\(\)\n\s+run: \|\n\s+if docker compose .* grep -qF", pg)  # the PostgreSQL job scans its logs for the password even after failed tests
    for name in ("postgres", "stack"):
        block = job(name)
        assert block.index("if: failure()") < block.index("if: always()")  # diagnostics first, then cleanup
        assert "tail -n 60" in block or "--tail 80" in block  # failure logs are bounded


def test_backup_directories_are_created_private_on_posix():
    import tempfile
    import backup as B
    if os.name == "nt":
        pytest.skip("POSIX permission bits do not exist on Windows")
    target = os.path.join(tempfile.mkdtemp(), "new_backups")

    def fake(args, stdin_path=None, stdin_text=None, stdout_path=None, extra_env=None):
        if args[0] == "pg_dump":
            open(stdout_path, "wb").write(b"x")
        if args[0] == "psql":  # the metadata queries a backup now makes
            return 0, ("documents|0|"+chr(10)+"chunks|0|"+chr(10)+"queries|0|" if "md5(string_agg" in args[-1] else "1,2"), ""
        return 0, "TABLE", ""

    B.backup(fake, "ebr", "ebr", target)
    assert oct(os.stat(target).st_mode & 0o777) == "0o700"


def test_the_first_run_is_kept_simple_with_no_dependency_or_build_caching():
    assert not re.search(r"^\s+cache(-dependency-path)?:", CODE, re.M) and "actions/cache" not in CODE and "cache-from" not in CODE and "buildx" not in CODE.lower()
