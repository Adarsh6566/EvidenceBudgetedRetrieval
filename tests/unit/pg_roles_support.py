"""Test support (not a test module): provisions the deployment roles in a DISPOSABLE PostgreSQL cluster and builds connection strings for them.

Roles are cluster-wide, so these helpers run only when the environment says the cluster is disposable: ``EBR_TEST_ALLOW_ROLE_CHANGES=1`` (set by
``deploy/db.py test`` when it runs on an isolated Compose project) or ``GITHUB_ACTIONS=true`` (a throw-away runner). Otherwise the tests that need them are skipped.
"""

import os
import secrets
import uuid

from ebr_api import migrate as MG
from ebr_api import roles as R

PG_URL = os.environ.get("EBR_TEST_POSTGRES_URL", "").strip()
ALLOWED = os.environ.get("EBR_TEST_ALLOW_ROLE_CHANGES") == "1" or os.environ.get("GITHUB_ACTIONS") == "true"
SKIP_REASON = "BLOCKED: role tests change cluster-wide roles and run only on a disposable cluster (EBR_TEST_ALLOW_ROLE_CHANGES=1 or GITHUB_ACTIONS=true) with EBR_TEST_POSTGRES_URL set"
AVAILABLE = bool(PG_URL) and ALLOWED
PASSWORDS = {role: secrets.token_urlsafe(24) for role in R.LOGIN_ROLES}  # new for every test process; provisioning resets the roles to these


def superuser():
    import psycopg
    return psycopg.connect(PG_URL, autocommit=True)


def database_name():
    from psycopg.conninfo import conninfo_to_dict
    return conninfo_to_dict(PG_URL).get("dbname") or "postgres"


def provision_cluster():
    with superuser() as conn:
        for statement in R.provision_statements(PASSWORDS, database=database_name(), reset_passwords=True):
            conn.execute(statement)


def conninfo_for(role, set_role=None):
    from psycopg.conninfo import make_conninfo
    extra = {"options": f"-c role={set_role}"} if set_role else {}
    return make_conninfo(PG_URL, user=role, password=PASSWORDS[role], **extra)


def prepare_schema(schema):
    """Creates the schema (as the superuser), migrates it as the MIGRATOR role (taking on ebr_owner), and applies privileges, exactly as a deployment does."""
    with superuser() as conn:
        conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
        tables = [r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = %s", (schema,)).fetchall()]
        for statement in R.prepare_schema_statements(schema, tables):
            conn.execute(statement)
    migrator = conninfo_for(R.MIGRATOR, set_role=R.OWNER)
    MG.apply_postgres(migrator, schema)
    MG.apply_grants_postgres(migrator, schema)


def drop_schema(schema):
    with superuser() as conn:
        conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def new_schema_name(prefix="r_"):
    return prefix + uuid.uuid4().hex[:12]
