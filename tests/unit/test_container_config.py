"""Container configuration (Dockerfiles, Compose, Nginx, ignore file, lock) checked statically, plus the API settings the containers rely on.

These tests need neither Docker nor a network. That the images really build and the stack really runs is verified by running them
(``python deploy/db.py stack-up``); what is pinned here is what must never regress: one published loopback port, private database and backend,
secrets only as mounted files, unprivileged read-only containers, one worker, migrations before the backend, no hardcoded credentials.
"""

import importlib.util
import os
import re

import pytest
from fastapi.testclient import TestClient

import api_support as A
from ebr_api.app import create_app

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def code_lines(text):
    return "\n".join(line for line in text.splitlines() if line.strip() and not line.strip().startswith("#"))


def service(text, name):
    """The text of one service in compose.yaml (a block indented two spaces under ``services:``)."""
    body = text.split("\nservices:\n", 1)[1].split("\nnetworks:\n", 1)[0]
    parts = re.split(r"^  (\w+):\n", body, flags=re.M)
    blocks = dict(zip(parts[1::2], parts[2::2]))
    return blocks[name]


COMPOSE = code_lines(read("compose.yaml"))


# --------------------------------------------------------------------------- the backend image


def test_the_backend_image_is_pinned_unprivileged_single_process_and_contains_only_the_code():
    text = read("Dockerfile.backend")
    code = code_lines(text)
    assert re.search(r"^FROM python:3\.11-slim-bookworm@sha256:[0-9a-f]{64}$", code, re.M)  # the Python version the project asserts, pinned by digest
    assert "COPY requirements-api.lock ./" in code and "pip install --only-binary=:all: -r requirements-api.lock" in code
    assert code.count("COPY ") == 2 and "COPY code/ ./code/" in code  # nothing else enters the image: no tests, data, secrets, demos, venv
    assert "COPY . " not in code and "ADD " not in code
    assert re.search(r"^USER 10001:10001$", code, re.M) and "USER root" not in code
    assert 'CMD ["python", "-m", "ebr_api"]' in code and "--workers" not in code and "gunicorn" not in code  # one worker: the index and lock are process-local
    assert "EXPOSE 8731" in code and "PASSWORD" not in code and "SECRET" not in code and "TOKEN" not in code


def test_the_lock_pins_every_dependency_exactly_and_matches_the_declared_versions():
    lock = read("requirements-api.lock")
    pins = [line for line in lock.splitlines() if line and not line.startswith("#")]
    assert pins and all(re.fullmatch(r"[A-Za-z0-9_.\-]+==[0-9][A-Za-z0-9_.\-]*", line) for line in pins), pins
    names = {line.split("==")[0].lower() for line in pins}
    assert {"fastapi", "uvicorn", "psycopg", "psycopg-binary", "starlette", "pydantic"} <= names
    declared = {m.group(1).lower().split("[")[0]: m.group(2) for m in re.finditer(r"^([A-Za-z0-9_.\[\]\-]+)==([0-9.]+)", read("requirements-api.txt"), re.M)}
    by_name = {line.split("==")[0].lower(): line.split("==")[1] for line in pins}
    assert all(by_name[name] == version for name, version in declared.items())  # the lock honours the direct pins
    assert "pytest" not in names and "psycopg-pool" not in names  # runtime only


# --------------------------------------------------------------------------- the frontend image, Nginx and the ignore file


def test_the_frontend_image_builds_with_node_and_serves_with_unprivileged_nginx():
    code = code_lines(read("Dockerfile.frontend"))
    assert re.search(r"^FROM node:24-alpine@sha256:[0-9a-f]{64} AS build$", code, re.M) and "npm ci" in code and "npm run build" in code
    assert re.search(r"^FROM nginxinc/nginx-unprivileged:[0-9.]+-alpine@sha256:[0-9a-f]{64}$", code, re.M) and "USER root" not in code
    assert "COPY --from=build /src/dist /usr/share/nginx/html" in code and "EXPOSE 8080" in code
    assert "node_modules" not in code.replace("COPY frontend/", "")  # dependencies come from `npm ci` against the lock file, never from a copied directory


def test_nginx_serves_the_ui_proxies_api_resolves_the_backend_late_and_sets_security_headers():
    conf = read("deploy", "nginx.conf")
    code = code_lines(conf)
    assert "listen 8080;" in code and "listen 8080 default_server;" in code and "server_tokens off;" in code and "client_max_body_size 2m;" in code
    assert "location /api/ {" in code and "rewrite ^/api/(.*)$ /$1 break;" in code and "proxy_pass $backend;" in code
    assert "set $backend http://backend:8731;" in code and "resolver 127.0.0.11" in code  # late resolution: a recreated backend (new IP) is found again
    assert "proxy_pass http://backend:8731/" not in code  # the static form would cache the old IP forever
    assert "proxy_set_header Host $http_host;" in code and "$proxy_host" not in code and "proxy_read_timeout 430s;" in code  # a model answer can take minutes
    assert "try_files $uri /index.html;" in code and "location = /nginx-health" in code
    # every location that adds a header also includes the security headers (nginx drops inherited add_header lines otherwise)
    for block in re.findall(r"location [^{]+\{(.*?)\n    \}", code, re.S):
        if "add_header" in block:
            assert "include /etc/nginx/nginx-security-headers.conf;" in block, block
    headers = read("deploy", "nginx-security-headers.conf")
    for needle in ("X-Content-Type-Options", "nosniff", "X-Frame-Options", "DENY", "Referrer-Policy", "Content-Security-Policy", "default-src 'none'",
                   "script-src 'self'", "connect-src 'self'", "frame-ancestors 'none'"):
        assert needle in headers
    assert "unsafe-inline" not in headers and "unsafe-eval" not in headers


def test_the_docker_build_context_is_an_allow_list_that_keeps_secrets_data_and_the_venv_out():
    lines = [l.strip() for l in read(".dockerignore").splitlines() if l.strip() and not l.startswith("#")]
    assert lines[0] == "*"  # everything is excluded unless re-allowed
    allowed = {l[1:] for l in lines if l.startswith("!")}
    assert allowed == {"code", "requirements-api.lock", "frontend", "deploy/nginx.conf", "deploy/nginx-security-headers.conf"}
    assert not allowed & {"secrets", "data", ".venv", ".env", "tests", ".git", "demo", "docs"}
    assert {"frontend/node_modules", "frontend/dist", "**/__pycache__"} <= set(lines)


# --------------------------------------------------------------------------- compose


def test_exactly_one_service_publishes_a_port_and_only_on_loopback():
    assert COMPOSE.count("ports:") == 1
    frontend = service(COMPOSE, "frontend")
    assert re.search(r'ports:\n\s+- "127\.0\.0\.1:\$\{EBR_PUBLIC_PORT:-8080\}:8080"', frontend)
    for name in ("postgres", "migrate", "backend"):
        assert "ports:" not in service(COMPOSE, name), name  # PostgreSQL and the backend are reachable only inside the compose network
    assert "0.0.0.0" not in COMPOSE  # nothing listens on every interface: the backend binds its address on the "web" network alone


def test_the_backend_starts_only_after_the_database_is_healthy_and_the_migrations_have_succeeded():
    backend, migrate, frontend = service(COMPOSE, "backend"), service(COMPOSE, "migrate"), service(COMPOSE, "frontend")
    assert re.search(r"migrate:\n\s+condition: service_completed_successfully", backend)
    assert re.search(r"postgres:\n\s+condition: service_healthy", backend) and re.search(r"postgres:\n\s+condition: service_healthy", migrate)
    assert re.search(r"backend:\n\s+condition: service_healthy", frontend)
    assert 'command: ["python", "-m", "ebr_api.migrate"]' in migrate and 'restart: "no"' in migrate  # a one-shot job
    assert "EBR_DB_WAIT_SECONDS" in backend  # and the store itself also waits for the schema before accepting work


def test_secrets_reach_the_containers_only_as_a_mounted_file_never_as_a_value():
    assert "file: ./secrets/ebr_db_password.txt" in COMPOSE
    for name in ("postgres", "migrate", "backend"):
        assert "- ebr_db_password" in service(COMPOSE, name), name
    assert "EBR_DB_PASSWORD_FILE: /run/secrets/ebr_db_password" in COMPOSE and "POSTGRES_PASSWORD_FILE: /run/secrets/ebr_db_password" in COMPOSE
    assert not re.search(r"(?m)^\s*(EBR_DB_PASSWORD|POSTGRES_PASSWORD|EBR_DATABASE_URL):", COMPOSE)
    assert "password" not in COMPOSE.lower().replace("ebr_db_password", "").replace("_password_file", "").replace("postgres_password_file", "")


def test_the_database_volume_project_name_and_credentials_names_are_preserved():
    assert re.search(r"^name: ebr$", COMPOSE, re.M)
    assert "ebr_pgdata:/var/lib/postgresql/data" in service(COMPOSE, "postgres") and re.search(r"^volumes:\n  ebr_pgdata:", COMPOSE, re.M)
    assert "POSTGRES_DB: ${EBR_DB_NAME:-ebr}" in COMPOSE and "POSTGRES_USER: ${EBR_DB_USER:-ebr}" in COMPOSE
    assert len(re.findall(r"image: postgres:16-alpine@sha256:[0-9a-f]{64}$", COMPOSE, re.M)) == 1  # the same image the volume was created by, pinned by digest


def test_application_containers_are_read_only_unprivileged_and_the_network_has_no_internet_route():
    for name in ("migrate", "backend", "frontend"):
        block = service(COMPOSE, name)
        assert "read_only: true" in block and "- ALL" in block and "no-new-privileges:true" in block, name
    assert re.search(r"private:\n    internal: true", COMPOSE)  # postgres, migrate, backend: no route out
    assert "edge" in service(COMPOSE, "frontend") and "edge" not in service(COMPOSE, "backend") and "edge" not in service(COMPOSE, "postgres")


def test_nginx_refuses_unknown_host_headers_forwards_the_real_one_and_hides_the_api_docs():
    code = code_lines(read("deploy", "nginx.conf"))
    default = code.split("server {", 2)[1]
    assert "listen 8080 default_server;" in default and "return 444;" in default  # DNS rebinding: a foreign Host gets no answer at all
    real = code.split("server {", 2)[2]
    assert "server_name 127.0.0.1 localhost;" in real and "default_server" not in real
    assert re.search(r"location ~ \^/api/\(docs\|redoc\|openapi\\\.json\) \{\s+return 404;", real)
    assert real.index("openapi") < real.index("location /api/ {")  # the block precedes the proxy rule


def test_nginx_limits_password_guessing_routes_tightly_and_the_api_generally_and_answers_429_in_json_with_retry_after():
    conf = read("deploy", "nginx.conf")
    code = code_lines(conf)
    assert re.search(r"limit_req_zone \$binary_remote_addr zone=ebr_auth:\d+m rate=6r/m;", code) and re.search(r"limit_req_zone \$binary_remote_addr zone=ebr_api:\d+m rate=20r/s;", code)
    assert "limit_req_status 429;" in code and "error_page 429 = @rate_limited;" in code
    auth = re.search(r"location ~ \^/api/auth/\(([^)]*)\)\$ \{\s+limit_req zone=ebr_auth burst=5 nodelay;", code)
    assert auth and set(auth.group(1).split("|")) == {"login", "accept-invite", "accept-reset", "password"}  # every route that checks a secret
    assert re.search(r"location /api/ \{\s+limit_req zone=ebr_api burst=\d+ nodelay;", code)
    assert code.index("location ~ ^/api/auth/") < code.index("location /api/ {")  # the tight rule is matched first (regex locations win over prefix ones)
    handler = code.split("location @rate_limited {", 1)[1].split("\n    }", 1)[0]
    assert 'add_header Retry-After "' in handler and "default_type application/json;" in handler and '"code":"rate_limited"' in handler and "return 429" in handler


def test_nginx_forwards_the_connecting_address_replacing_anything_the_client_sent_and_trusts_no_forwarded_header():
    code = code_lines(read("deploy", "nginx.conf"))
    assert code.count("proxy_set_header X-Forwarded-For $remote_addr;") == 2  # both proxied locations overwrite it
    assert "$proxy_add_x_forwarded_for" not in code and "real_ip" not in code and "set_real_ip_from" not in code  # the plain file never believes a client-supplied header
    headers = read("deploy", "nginx-security-headers.conf")
    assert 'Cross-Origin-Opener-Policy "same-origin"' in headers and 'Cross-Origin-Resource-Policy "same-origin"' in headers


def test_postgres_keeps_only_the_capabilities_its_entrypoint_needs_and_everything_has_a_process_limit():
    pg = service(COMPOSE, "postgres")
    assert "read_only: true" in pg and "- ALL" in pg and "no-new-privileges:true" in pg
    caps = set(re.findall(r"^\s+- (\w+)$", pg.split("cap_add:", 1)[1].split("pids_limit", 1)[0], re.M))
    assert caps == {"CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID"}
    assert "privileged" not in COMPOSE and "network_mode" not in COMPOSE and "/var/run/docker.sock" not in COMPOSE and "cap_add" not in "".join(service(COMPOSE, n) for n in ("migrate", "backend", "frontend"))
    for name in ("postgres", "migrate", "backend", "frontend"):
        assert "pids_limit:" in service(COMPOSE, name), name


def test_every_long_running_service_has_a_healthcheck_and_the_model_server_is_not_in_the_stack():
    for name in ("postgres", "backend", "frontend"):
        assert "healthcheck:" in service(COMPOSE, name), name
    assert set(re.findall(r"^  (\w+):\n", COMPOSE.split("\nservices:\n", 1)[1].split("\nnetworks:\n", 1)[0], re.M)) == {"postgres", "migrate", "backend", "frontend"}
    assert "ollama" not in COMPOSE.lower() and "EBR_OLLAMA" not in COMPOSE  # optional and native: not containerised, not enabled here


def test_the_backend_allows_the_proxy_host_and_the_published_origin_and_nothing_else():
    backend = service(COMPOSE, "backend")
    assert re.search(r"EBR_API_ALLOWED_HOSTS: localhost,127\.0\.0\.1(\s|$)", backend)  # the browser's own Host is forwarded, so there is no internal alias to allow
    assert "EBR_API_ALLOWED_ORIGINS: http://127.0.0.1:${EBR_PUBLIC_PORT:-8080},http://localhost:${EBR_PUBLIC_PORT:-8080}" in backend
    assert "EBR_DB_HOST: postgres" in COMPOSE and "*" not in re.search(r"EBR_API_ALLOWED_\w+: (.*)", backend).group(1)


def test_the_dev_override_publishes_postgres_on_loopback_and_joins_the_edge_network_because_internal_networks_cannot_publish():
    dev = code_lines(read("compose.dev-db.yaml"))
    assert re.search(r'ports:\n\s+- "127\.0\.0\.1:\$\{EBR_DB_PORT:-5433\}:5432"', dev)
    assert re.search(r"networks:\n\s+- private\n\s+- edge", dev)  # found the hard way: Docker silently publishes nothing from an internal-only network
    assert "backend" not in dev and "frontend" not in dev and "ollama" not in dev.lower()  # it touches PostgreSQL only
    assert "edge" not in service(COMPOSE, "postgres")  # the production stack keeps the database off the publishable network


# --------------------------------------------------------------------------- the API settings the containers use


def test_allowed_hosts_can_be_set_from_the_environment_and_everything_else_is_refused(tmp_path):
    app = create_app(A.provider(), db_path=str(tmp_path / "h.sqlite3"), env={"EBR_API_ALLOWED_HOSTS": "backend, localhost"}, use_environment=False)
    client = TestClient(app)
    assert client.get("/health", headers={"host": "backend:8731"}).status_code == 200
    assert client.get("/health", headers={"host": "localhost"}).status_code == 200
    for host in ("evil.example", "127.0.0.1", "backend.evil.example", "testserver"):
        assert client.get("/health", headers={"host": host}).status_code == 421, host  # the variable REPLACES the defaults


def test_without_the_variable_only_loopback_hosts_are_allowed_as_before(tmp_path):
    client = TestClient(create_app(A.provider(), db_path=str(tmp_path / "d.sqlite3"), env={}, use_environment=False))
    assert client.get("/health", headers={"host": "127.0.0.1:8731"}).status_code == 200
    assert client.get("/health", headers={"host": "backend:8731"}).status_code == 421


def test_the_origin_the_nginx_front_end_forwards_is_accepted_and_others_are_not(tmp_path):
    env = {"EBR_API_ALLOWED_HOSTS": "backend", "EBR_API_ALLOWED_ORIGINS": "http://127.0.0.1:8080,http://localhost:8080"}
    client = TestClient(create_app(A.provider(), db_path=str(tmp_path / "o.sqlite3"), env=env, use_environment=False))
    ok = client.post("/documents", json={"title": "t", "text": "A fact is here."}, headers={"host": "backend:8731", "origin": "http://127.0.0.1:8080"})
    assert ok.status_code == 201
    for origin in ("http://127.0.0.1:5173", "http://evil.example", "http://127.0.0.1:8081"):
        assert client.get("/health", headers={"host": "backend:8731", "origin": origin}).status_code == 403, origin


# --------------------------------------------------------------------------- the helper


def load_helper():
    spec = importlib.util.spec_from_file_location("deploy_db_stack", os.path.join(ROOT, "deploy", "db.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_helper_never_uses_the_volume_deleting_flag_and_uses_the_right_compose_files():
    helper = load_helper()
    source = read("deploy", "db.py")
    # `-v` appears once, as the bind-mount flag of `docker run` in the lock generator; no `down` call may ever carry it (that would delete the data)
    assert not re.search(r'"down"[^\n)]*("-v"|"--volumes")', source) and '"--volumes"' not in source
    calls = []
    original = helper.docker_compose
    helper.docker_compose = lambda *args: calls.append(args) or 0  # never reaches Docker
    try:
        assert helper.main(["down"]) == 0 and helper.main(["stack-down"]) == 0
    finally:
        helper.docker_compose = original
    assert calls == [("-f", "compose.yaml", "-f", "compose.dev-db.yaml", "down")] * 2
    assert helper.STACK_FILES == ["-f", "compose.yaml"] and helper.DEV_FILES == ["-f", "compose.yaml", "-f", "compose.dev-db.yaml"]


def test_the_helper_finds_docker_in_the_per_user_desktop_folder_when_it_is_not_on_path(tmp_path, monkeypatch):
    helper = load_helper()
    exe = tmp_path / "Programs" / "DockerDesktop" / "resources" / "bin" / "docker.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    monkeypatch.setattr(helper.shutil, "which", lambda name: None)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert helper.docker_exe() == str(exe)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "nowhere"))
    assert helper.docker_exe() is None
    monkeypatch.setattr(helper.shutil, "which", lambda name: "/usr/bin/docker")
    assert helper.docker_exe() == "/usr/bin/docker"


def test_the_lock_generator_keeps_only_pinned_lines_sorted_and_ignores_pip_noise():
    helper = load_helper()
    output = "WARNING: running as root\nZeta==1.0\n[notice] new pip\nalpha==2.1\n\nmid_pkg==0.3\n# comment==1\n"
    assert helper.parse_freeze(output) == ["alpha==2.1", "mid_pkg==0.3", "Zeta==1.0"]


def test_the_helper_refuses_the_lock_command_when_docker_is_missing(monkeypatch, capsys):
    helper = load_helper()
    monkeypatch.setattr(helper, "docker_exe", lambda: None)
    assert helper.make_lock() == 2 and "not installed" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["stack-up", "stack-ps", "stack-down", "lock", "up", "down", "migrate", "status", "test", "env", "secret"])
def test_every_documented_helper_command_is_handled(command):
    assert f"python deploy/db.py {command}" in load_helper().__doc__
