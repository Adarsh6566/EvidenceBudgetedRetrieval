"""The per-service secret wiring of compose.roles.yaml, checked on the RENDERED configuration (`docker compose config`, which starts nothing and needs no running daemon).

Skipped where the Docker CLI is not available. Nothing here starts, builds or changes a container, volume or secret.
"""

import importlib.util
import json
import os
import subprocess

import pytest

from ebr_api import roles as R

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
spec = importlib.util.spec_from_file_location("db_helper_for_compose", os.path.join(ROOT, "deploy", "db.py"))
DB = importlib.util.module_from_spec(spec)
spec.loader.exec_module(DB)
DOCKER = DB.docker_exe()
needs_docker = pytest.mark.skipif(DOCKER is None, reason="the Docker CLI is not installed")


def render(*files):
    env = {**os.environ, "PATH": os.path.dirname(DOCKER) + os.pathsep + os.environ.get("PATH", "")}
    command = [DOCKER, "compose", *[a for f in files for a in ("-f", f)], "config", "--format", "json"]
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def secrets_of(config, service):
    return sorted(s if isinstance(s, str) else s["source"] for s in config["services"][service].get("secrets", []))


def env_of(config, service):
    return config["services"][service]["environment"]


@needs_docker
def test_each_service_mounts_only_the_secret_of_the_role_it_uses():
    config = render("compose.yaml", "compose.roles.yaml")
    assert secrets_of(config, "postgres") == ["ebr_db_password"]
    assert secrets_of(config, "migrate") == ["ebr_migrator_password"]
    assert secrets_of(config, "backend") == ["ebr_runtime_password"]
    assert secrets_of(config, "frontend") == []
    assert {"ebr_admin_password", "ebr_backup_password"}.isdisjoint(config.get("secrets", {})) and not any(
        n in json.dumps(config) for n in ("ebr_admin_password", "ebr_backup_password"))  # never mounted into a long-running service
    assert env_of(config, "backend")["EBR_DB_USER"] == R.RUNTIME and env_of(config, "backend")["EBR_DB_PASSWORD_FILE"] == "/run/secrets/ebr_runtime_password"
    migrate = env_of(config, "migrate")
    assert migrate["EBR_DB_USER"] == R.MIGRATOR and migrate["EBR_DB_SET_ROLE"] == R.OWNER and migrate["EBR_DB_APPLY_GRANTS"] == "1"
    assert migrate["EBR_DB_PASSWORD_FILE"] == "/run/secrets/ebr_migrator_password"
    assert "EBR_DB_SET_ROLE" not in env_of(config, "backend") and "EBR_DB_APPLY_GRANTS" not in env_of(config, "backend")  # the backend can neither take on the owner role nor grant


@needs_docker
def test_the_secret_files_are_the_ones_the_tooling_creates_and_no_password_is_in_the_configuration():
    config = render("compose.yaml", "compose.roles.yaml")
    for role in (R.MIGRATOR, R.RUNTIME):
        source = config["secrets"][f"{role}_password"]["file"].replace("\\", "/")
        assert source.endswith("/" + R.SECRET_FILES[role])  # secrets/ebr_<role>_password.txt, as `db.py secret --roles` writes
    for service in config["services"].values():
        assert not [k for k in service.get("environment", {}) if "PASSWORD" in k and k != "EBR_DB_PASSWORD_FILE" and k != "POSTGRES_PASSWORD_FILE"]
        assert "/run/secrets/" in json.dumps(service.get("environment", {})) or service is config["services"]["frontend"]
    secret_dir = os.path.join(ROOT, "secrets")
    if os.path.isdir(secret_dir):
        for name in os.listdir(secret_dir):
            with open(os.path.join(secret_dir, name), encoding="utf-8") as handle:
                value = handle.read().strip()
            assert not value or value not in json.dumps(config)  # whatever secrets exist on this machine are not rendered into the configuration


@needs_docker
def test_the_overlay_changes_nothing_but_the_database_identity_and_leaves_the_exposure_as_it_was():
    base, roles = render("compose.yaml"), render("compose.yaml", "compose.roles.yaml")
    for name in base["services"]:
        before, after = dict(base["services"][name]), dict(roles["services"][name])
        for key in ("environment", "secrets"):
            before.pop(key, None)
            after.pop(key, None)
        assert before == after, name  # images, networks, ports, capabilities, read-only filesystems, health checks: identical
    published = {n: s.get("ports") for n, s in roles["services"].items() if s.get("ports")}
    assert list(published) == ["frontend"] and published["frontend"][0]["host_ip"] == "127.0.0.1"
    assert roles["networks"]["private"]["internal"] is True
    assert secrets_of(base, "backend") == ["ebr_db_password"] and env_of(base, "backend")["EBR_DB_USER"] == "ebr"  # without the overlay nothing changed
    changed = {k for k in set(env_of(base, "backend")) | set(env_of(roles, "backend")) if env_of(base, "backend").get(k) != env_of(roles, "backend").get(k)}
    assert changed == {"EBR_DB_USER", "EBR_DB_PASSWORD_FILE", "EBR_AUTH_MODE", "EBR_AUTH_OFF_ACKNOWLEDGED", "EBR_TRUSTED_PROXIES"}  # the role, and accounts on
    assert env_of(base, "backend")["EBR_AUTH_MODE"] == "off" and env_of(base, "backend")["EBR_AUTH_OFF_ACKNOWLEDGED"] == "private-network-only"  # the current single-user deployment, stated
    assert env_of(roles, "backend")["EBR_AUTH_MODE"] == "required" and env_of(roles, "backend").get("EBR_AUTH_OFF_ACKNOWLEDGED", "") == ""


@needs_docker
def test_the_development_combination_still_renders_and_publishes_postgres_only_on_loopback():
    config = render("compose.yaml", "compose.dev-db.yaml", "compose.roles.yaml")
    ports = config["services"]["postgres"]["ports"]
    assert len(ports) == 1 and ports[0]["host_ip"] == "127.0.0.1"
