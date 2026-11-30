"""The role commands of deploy/db.py without Docker: the production guard, masking, secrets handling and what is sent to the database."""

import importlib.util
import os
import stat
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


def load(name):
    sys.path.insert(0, os.path.join(ROOT, "deploy"))
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "deploy", f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RC = load("roles_cli")
DB = load("db")
CFG = {"EBR_DB_USER": "ebr", "EBR_DB_NAME": "ebr"}
MARK = "-secret-value-"


class Exec:
    def __init__(self, tables="users\ndocuments\nschema_migrations\n", code=0):
        self.calls, self.tables, self.code = [], tables, code

    def __call__(self, args, stdin_path=None, stdin_text=None, stdout_path=None):
        self.calls.append((list(args), stdin_text))
        if "-tA" in args:
            return 0, self.tables, ""
        return self.code, "", "boom: details" if self.code else ""


@pytest.fixture
def secrets_dir(tmp_path):
    os.makedirs(tmp_path / "secrets")
    for role in RC.roles.LOGIN_ROLES:
        (tmp_path / RC.roles.SECRET_FILES[role]).write_text(f"{role}{MARK}" + "x" * 12, encoding="utf-8")
    return str(tmp_path)


def run(command, args, execute, root, env):
    out_lines, err_lines = [], []
    code = RC.cli(command, args, execute, CFG, root=root, env=env, out=out_lines.append, err=err_lines.append)
    return code, out_lines, err_lines


def test_the_default_project_is_refused_without_production_and_nothing_is_sent(secrets_dir):
    for command in ("provision-roles", "apply-grants"):
        execute = Exec()
        code, out, err = run(command, [], execute, secrets_dir, {})
        assert code == 2 and execute.calls == [] and "--production" in err[0]
        code, _, _ = run(command, [], execute, secrets_dir, {"COMPOSE_PROJECT_NAME": "ebr"})
        assert code == 2 and execute.calls == []
    assert RC.refuse_production([], {"COMPOSE_PROJECT_NAME": "ebrdev"}) is None and RC.refuse_production(["--production"], {}) is None
    assert RC.refuse_production([], {"GITHUB_ACTIONS": "true"}) is None


def test_a_dry_run_prints_masked_statements_and_executes_nothing_but_the_table_listing(secrets_dir):
    execute = Exec()
    code, out, err = run("provision-roles", ["--dry-run"], execute, secrets_dir, {"COMPOSE_PROJECT_NAME": "ebrdev"})
    assert code == 0 and err == []
    text = "\n".join(out)
    assert "ebr_runtime" in text and "PASSWORD '********'" in text and MARK not in text
    assert len(execute.calls) == 1 and "-tA" in execute.calls[0][0]  # only the read-only table listing ran


def test_the_real_run_sends_one_transaction_on_stdin_and_never_a_password_on_a_command_line(secrets_dir):
    execute = Exec()
    code, out, err = run("provision-roles", [], execute, secrets_dir, {"COMPOSE_PROJECT_NAME": "ebrdev"})
    assert code == 0 and err == [] and "roles provisioned" in out[0]
    args, script = execute.calls[-1]
    assert "-1" in args and "ON_ERROR_STOP=1" in args
    assert all(MARK not in a for call, _ in execute.calls for a in call)
    assert "CREATE ROLE ebr_runtime" in script and 'OWNER TO ebr_owner' in script and 'GRANT SELECT, INSERT ON "public"."users" TO ebr_runtime' in script
    assert not any(MARK in line for line in out + err)


def test_apply_grants_only_resets_ownership_and_privileges_and_refuses_unknown_tables(secrets_dir):
    execute = Exec()
    assert run("apply-grants", [], execute, secrets_dir, {"COMPOSE_PROJECT_NAME": "ebrdev"})[0] == 0
    assert "CREATE ROLE" not in execute.calls[-1][1]
    rogue = Exec(tables="users\nrogue_table\n")
    code, _, err = run("apply-grants", [], rogue, secrets_dir, {"COMPOSE_PROJECT_NAME": "ebrdev"})
    assert code == 1 and "rogue_table" in err[0] and len(rogue.calls) == 1  # stopped before sending anything


def test_a_missing_secret_file_and_a_failing_script_are_clean_errors(secrets_dir, tmp_path):
    os.remove(os.path.join(secrets_dir, RC.roles.SECRET_FILES["ebr_backup"]))
    code, _, err = run("provision-roles", [], Exec(), secrets_dir, {"COMPOSE_PROJECT_NAME": "ebrdev"})
    assert code == 1 and "secret --roles" in err[0] and MARK not in err[0]
    failing = Exec(code=3)
    (tmp_path / RC.roles.SECRET_FILES["ebr_backup"]).write_text("b" * 24, encoding="utf-8")
    code, _, err = run("apply-grants", [], failing, str(tmp_path), {"COMPOSE_PROJECT_NAME": "ebrdev"})
    assert code == 1 and "rolled back" in err[0]


def test_role_secrets_are_created_once_in_a_private_directory_and_the_database_secret_is_untouched(tmp_path):
    db_secret = tmp_path / "secrets" / "ebr_db_password.txt"
    os.makedirs(db_secret.parent)
    db_secret.write_text("the-existing-password", encoding="utf-8")
    created = []

    def make(path):
        made = DB.make_secret(path)
        created.append((os.path.basename(path), made))
        return made

    lines = []
    assert RC.make_role_secrets(make, str(tmp_path), lines.append) == 0
    assert [n for n, made in created if made] == [f"{r}_password.txt" for r in RC.roles.LOGIN_ROLES] and all(line.startswith("created") for line in lines)
    first = {r: (tmp_path / RC.roles.SECRET_FILES[r]).read_text(encoding="utf-8") for r in RC.roles.LOGIN_ROLES}
    assert all(RC.roles.PASSWORD_PATTERN.match(v) for v in first.values()) and len(set(first.values())) == 4
    lines.clear()
    RC.make_role_secrets(make, str(tmp_path), lines.append)
    assert all("left unchanged" in line for line in lines)
    assert {r: (tmp_path / RC.roles.SECRET_FILES[r]).read_text(encoding="utf-8") for r in RC.roles.LOGIN_ROLES} == first  # never overwritten
    assert db_secret.read_text(encoding="utf-8") == "the-existing-password"  # the database secret is never read, rotated or rewritten
    if os.name != "nt":
        assert stat.S_IMODE(os.stat(tmp_path / RC.roles.SECRET_FILES["ebr_runtime"]).st_mode) == 0o644


def test_db_py_routes_the_new_commands_and_keeps_the_plain_secret_command(monkeypatch):
    seen = []
    monkeypatch.setattr(DB.roles_tools, "cli", lambda command, args, execute, cfg, **kw: seen.append((command, args)) or 0)
    assert DB.main(["secret", "--roles"]) == 0 and DB.main(["provision-roles", "--dry-run"]) == 0 and DB.main(["apply-grants"]) == 0
    assert seen == [("secret", ["--roles"]), ("provision-roles", ["--dry-run"]), ("apply-grants", [])]


def test_stack_up_with_roles_needs_the_role_secrets_and_adds_only_the_overlay(monkeypatch, tmp_path):
    called = []
    monkeypatch.setattr(DB, "docker_compose", lambda *args: called.append(args) or 0)
    monkeypatch.setattr(DB, "make_secret", lambda *a, **k: False)
    monkeypatch.setattr(DB.roles_tools, "secret_path", lambda role, root=None: str(tmp_path / f"{role}.txt"))
    assert DB.main(["stack-up", "--roles"]) == 2 and called == []  # the services could not log in: refuse before starting anything
    for role in ("ebr_migrator", "ebr_runtime"):
        (tmp_path / f"{role}.txt").write_text("x" * 24, encoding="utf-8")
    assert DB.main(["stack-up", "--roles"]) == 0
    assert called == [("-f", "compose.yaml", "-f", "compose.roles.yaml", "up", "-d", "--build", "--wait")]
    called.clear()
    assert DB.main(["stack-up"]) == 0 and called == [("-f", "compose.yaml", "up", "-d", "--build", "--wait")]  # without the flag nothing changes


def test_migrating_the_default_project_from_the_helper_is_refused_without_production(monkeypatch, capsys):
    ran = []
    monkeypatch.setattr(DB.subprocess, "call", lambda *a, **k: ran.append(a) or 0)
    monkeypatch.delenv("COMPOSE_PROJECT_NAME", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert DB.main(["migrate"]) == 2 and ran == [] and "refusing to migrate" in capsys.readouterr().err
    assert DB.main(["status"]) == 0 and len(ran) == 1  # status is read-only
    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "ebrdev")
    assert DB.main(["migrate"]) == 0 and len(ran) == 2
