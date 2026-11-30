"""Command-line side of the PostgreSQL roles (standard library only; the SQL itself comes from ``code/ebr_api/roles.py``).

    python deploy/db.py secret --roles             create secrets/ebr_<role>_password.txt for the four login roles (never overwritten, never printed)
    python deploy/db.py provision-roles [--dry-run] [--reset-passwords] [--production]
                                                   create the roles, move table ownership to ebr_owner, apply the privileges (run as the container's bootstrap
                                                   superuser over its local socket, in ONE transaction)
    python deploy/db.py apply-grants [--production]
                                                   re-apply the privileges after a migration or a restore (idempotent)

These change CLUSTER-WIDE objects (roles) of the database they run against, so they refuse to run against the default Compose project ``ebr`` - the one that
holds the real data - unless ``--production`` is given. Development and CI use an isolated project (``COMPOSE_PROJECT_NAME=ebrci``) or a throw-away runner.
Nothing here prints a password: ``--dry-run`` masks them, and the real run sends the statements through the container's standard input, never on a command line.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "code"))
from ebr_api import roles  # noqa: E402  (pure data and string building; no database driver)

PRODUCTION_PROJECT = "ebr"


def project_name(env=None):
    env = os.environ if env is None else env
    return (env.get("COMPOSE_PROJECT_NAME") or PRODUCTION_PROJECT).strip() or PRODUCTION_PROJECT


def refuse_production(args, env=None):
    """A message if this command would change the real cluster without ``--production``; None if it may proceed."""
    env = os.environ if env is None else env
    if project_name(env) == PRODUCTION_PROJECT and "--production" not in args and env.get("GITHUB_ACTIONS") != "true":
        return ("refusing to change the roles of the default Compose project 'ebr' (the real data) without --production; for development use an isolated project, "
                "e.g. COMPOSE_PROJECT_NAME=ebrdev (its own volume)")
    return None


def secret_path(role, root=ROOT):
    return os.path.join(root, roles.SECRET_FILES[role])


def make_role_secrets(make_secret, root=ROOT, out=print):
    """Creates the four role password files that do not exist yet. ``make_secret(path)`` returns True if it created one."""
    for role in roles.LOGIN_ROLES:
        created = make_secret(secret_path(role, root))
        out(("created " if created else "already exists, left unchanged: ") + roles.SECRET_FILES[role])
    return 0


def read_passwords(root=ROOT):
    passwords = {}
    for role in roles.LOGIN_ROLES:
        path = secret_path(role, root)
        if not os.path.exists(path):
            raise FileNotFoundError(f"{roles.SECRET_FILES[role]} is missing; run `python deploy/db.py secret --roles` first")
        with open(path, encoding="utf-8") as handle:
            passwords[role] = handle.read().strip()
    return passwords


PSQL = ["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-1"]


def _tables(execute, user, database):
    code, out, err = execute(["psql", "-U", user, "-d", database, "-X", "-tA", "-v", "ON_ERROR_STOP=1", "-c", "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1"])
    if code != 0:
        raise RuntimeError(f"cannot list the tables ({err.strip()[:200] or 'exit code ' + str(code)})")
    return [line.strip() for line in out.splitlines() if line.strip()]


def run_script(execute, user, database, statements):
    code, _, err = execute([*PSQL, "-U", user, "-d", database], stdin_text=";\n".join(statements) + ";\n")
    if code != 0:
        raise RuntimeError(f"the script failed and was rolled back ({err.strip()[:300] or 'exit code ' + str(code)})")


def cli(command, args, execute, cfg, make_secret=None, root=ROOT, env=None, out=print, err=lambda text: print(text, file=sys.stderr)):
    """``execute`` is ``deploy.db.container_exec``; ``cfg`` the settings (user and database names). Returns the exit code."""
    if command == "secret":
        return make_role_secrets(make_secret, root, out)
    message = refuse_production(args, env)
    if message:
        err(message)
        return 2
    user, database = cfg["EBR_DB_USER"], cfg["EBR_DB_NAME"]
    try:
        if command == "provision-roles":
            statements = roles.provision_statements(read_passwords(root), database=database, reset_passwords="--reset-passwords" in args)
            tables = _tables(execute, user, database)
            statements += roles.prepare_schema_statements("public", tables) + roles.grant_statements("public", tables)
            if "--dry-run" in args:
                out(f"-- {len(statements)} statements for database {database}; passwords masked; nothing was executed")
                for statement in statements:
                    out(roles.mask(statement))
                return 0
            run_script(execute, user, database, statements)
            out(f"roles provisioned; privileges applied to {len(tables)} existing tables")
            return 0
        if command == "apply-grants":
            tables = _tables(execute, user, database)
            statements = roles.prepare_schema_statements("public", tables) + roles.grant_statements("public", tables)
            run_script(execute, user, database, statements)
            out(f"privileges applied to {len(tables)} tables")
            return 0
    except (OSError, RuntimeError, ValueError, roles.UndeclaredTable) as exc:
        err(f"{command}: {exc}")
        return 1
    err(f"unknown command {command}")
    return 2
