"""The PostgreSQL roles: the declaration is complete and well formed (no server), and in a real, DISPOSABLE cluster the EFFECTIVE privileges equal the declaration
for every role and every table, the runtime role cannot do DDL or destructive account operations, and the store works end to end as the runtime role."""

import os
import re

import pytest

import pg_roles_support as P
from ebr_api import ids as IDS
from ebr_api import migrate as MG
from ebr_api import roles as R

needs_roles = pytest.mark.skipif(not P.AVAILABLE, reason=P.SKIP_REASON)
PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


# --------------------------------------------------------------------------- the declaration (no server)


def test_every_table_the_migrations_and_the_runner_create_has_declared_privileges():
    created = set()
    for migration in MG.load_migrations():
        created |= set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", migration.sql))
    created |= set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", MG.TRACKING_DDL)) | set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", MG.GATES_DDL))
    assert created == set(R.DECLARED_TABLES), created ^ set(R.DECLARED_TABLES)


def test_no_role_is_given_ddl_truncate_or_the_dangerous_deletes_by_the_declaration():
    for table, per_role in R.TABLE_PRIVILEGES.items():
        for role, privileges in per_role.items():
            assert set(privileges) <= {"SELECT", "INSERT", "UPDATE", "DELETE"}, (table, role)  # never TRUNCATE, REFERENCES or TRIGGER
    assert "DELETE" not in R.TABLE_PRIVILEGES["users"][R.RUNTIME] and "DELETE" not in R.TABLE_PRIVILEGES["workspaces"][R.RUNTIME]
    assert "UPDATE" not in R.TABLE_PRIVILEGES["audit_log"].get(R.RUNTIME, ()) + R.TABLE_PRIVILEGES["audit_log"].get(R.ADMIN, ())
    assert "DELETE" not in R.TABLE_PRIVILEGES["audit_log"].get(R.RUNTIME, ()) + R.TABLE_PRIVILEGES["audit_log"].get(R.ADMIN, ())
    for table in ("documents", "chunks", "queries", "query_sources"):
        assert "UPDATE" not in R.TABLE_PRIVILEGES[table][R.RUNTIME]  # stored data is immutable for the backend
    assert R.TABLE_PRIVILEGES["schema_migration_gates"] == {} and R.TABLE_PRIVILEGES["schema_migrations"][R.RUNTIME] == ("SELECT",)


def test_statements_are_idempotent_masked_and_only_accept_safe_passwords():
    good = {role: "A" * 24 for role in R.LOGIN_ROLES}
    statements = R.provision_statements(good, database="ebr")
    assert all("IF NOT EXISTS" in s or s.startswith(("ALTER ROLE", "GRANT", "REVOKE")) for s in statements)
    assert not any("PASSWORD 'AAAA" in R.mask(s) for s in statements) and any("PASSWORD '********'" in R.mask(s) for s in statements)
    assert not any("ALTER ROLE" in s and "PASSWORD" in s for s in statements)  # an existing role keeps its password unless asked
    assert any(s.startswith("ALTER ROLE") and "PASSWORD" in s for s in R.provision_statements(good, database="ebr", reset_passwords=True))
    for bad in ("short", "has space " * 3, "quote'd" + "A" * 20, "semi;colon" + "A" * 20, "A" * 200):
        with pytest.raises(ValueError):
            R.provision_statements({**good, R.RUNTIME: bad}, database="ebr")
    with pytest.raises(ValueError):
        R.provision_statements({R.RUNTIME: "A" * 24}, database="ebr")  # every login role needs a password
    with pytest.raises(ValueError):
        R.provision_statements(good, database='ebr"; DROP DATABASE x;--')


def test_an_undeclared_table_stops_the_grants_and_unknown_identifiers_are_refused():
    with pytest.raises(R.UndeclaredTable, match="rogue"):
        R.grant_statements("public", ["documents", "rogue"])
    with pytest.raises(ValueError):
        R.grant_statements('x"; DROP', ["documents"])
    statements = R.grant_statements("public", ["users", "documents"])
    assert 'GRANT SELECT, INSERT ON "public"."users" TO ebr_runtime' in statements
    assert 'GRANT UPDATE ("password_hash", "failed_logins", "locked_until", "last_login_at") ON "public"."users" TO ebr_runtime' in statements
    assert not any("ebr_backup" in s and s.startswith("GRANT") for s in statements)  # the backup role reads through pg_read_all_data only


def test_the_migration_step_can_take_on_the_owner_role_through_the_connection_options():
    from ebr_api import postgres_store as PGS
    env = {"EBR_DB_HOST": "h", "EBR_DB_PASSWORD": "p" * 20, "EBR_DB_USER": "ebr_migrator", "EBR_DB_SET_ROLE": "ebr_owner"}
    assert "role=ebr_owner" in PGS.conninfo_from_env(env)
    assert "role=" not in PGS.conninfo_from_env({k: v for k, v in env.items() if k != "EBR_DB_SET_ROLE"})
    for bad in ("Owner", "a b", "x;drop", "1abc", "-c search_path=x"):
        with pytest.raises(PGS.StoreConfigError):
            PGS.conninfo_from_env({**env, "EBR_DB_SET_ROLE": bad})


# --------------------------------------------------------------------------- effective privileges in a real cluster


@pytest.fixture(scope="module")
def cluster():
    P.provision_cluster()
    yield


@pytest.fixture
def schema(cluster):
    name = P.new_schema_name()
    P.prepare_schema(name)
    yield name
    P.drop_schema(name)


def connect(role, schema_name):
    import psycopg
    conn = psycopg.connect(P.conninfo_for(role), autocommit=True)
    conn.execute(f'SET search_path TO "{schema_name}"')
    return conn


@needs_roles
def test_the_roles_exist_without_any_dangerous_attribute(cluster):
    with P.superuser() as db:
        rows = db.execute("SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls, rolcanlogin, rolconnlimit FROM pg_roles WHERE rolname = ANY(%s)",
                          (list(R.ALL_ROLES),)).fetchall()
    assert {r[0] for r in rows} == set(R.ALL_ROLES)
    for name, sup, createdb, createrole, repl, bypass, login, limit in rows:
        assert not (sup or createdb or createrole or repl or bypass), name
        assert login is (name != R.OWNER) and (name == R.OWNER or limit == R.CONNECTION_LIMITS[name]), name


@needs_roles
def test_the_effective_privileges_of_every_role_on_every_table_equal_the_declaration(schema):
    with P.superuser() as db:
        tables = [r[0] for r in db.execute("SELECT tablename FROM pg_tables WHERE schemaname = %s", (schema,)).fetchall()]
        assert set(tables) == set(R.DECLARED_TABLES)
        for table in tables:
            qualified = f'"{schema}"."{table}"'
            for role in (R.RUNTIME, R.ADMIN, R.BACKUP):
                wanted, update_columns = R.expected_privileges(table, role)
                actual = {p for p in PRIVILEGES if p != "UPDATE" and db.execute("SELECT has_table_privilege(%s, %s, %s)", (role, qualified, p)).fetchone()[0]}
                table_update = db.execute("SELECT has_table_privilege(%s, %s, 'UPDATE')", (role, qualified)).fetchone()[0]
                columns = [r[0] for r in db.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = %s", (schema, table)).fetchall()]
                updatable = {c for c in columns if db.execute("SELECT has_column_privilege(%s, %s, %s, 'UPDATE')", (role, qualified, c)).fetchone()[0]}
                if table_update:
                    actual.add("UPDATE")
                    assert updatable == set(columns)
                assert actual == set(wanted), (table, role, actual, wanted)
                if "UPDATE" not in wanted:
                    assert updatable == set(update_columns), (table, role, updatable)
            owner = db.execute("SELECT tableowner FROM pg_tables WHERE schemaname = %s AND tablename = %s", (schema, table)).fetchone()[0]
            assert owner == R.OWNER, (table, owner)
        public_grants = db.execute("SELECT count(*) FROM pg_class c, aclexplode(c.relacl) a WHERE c.relnamespace = %s::regnamespace AND a.grantee = 0", (schema,)).fetchone()[0]
        assert public_grants == 0  # nothing is granted to PUBLIC
        assert db.execute("SELECT has_schema_privilege(%s, %s, 'CREATE')", (R.RUNTIME, schema)).fetchone()[0] is False
        assert db.execute("SELECT has_schema_privilege(%s, %s, 'CREATE')", (R.MIGRATOR, schema)).fetchone()[0] is True  # through ebr_owner


@needs_roles
def test_a_table_added_without_declared_privileges_stops_the_grants(schema):
    with P.superuser() as db:
        db.execute(f'CREATE TABLE "{schema}".rogue (id int)')
    with pytest.raises(R.UndeclaredTable, match="rogue"):
        MG.apply_grants_postgres(P.conninfo_for(R.MIGRATOR, set_role=R.OWNER), schema)


@needs_roles
def test_the_runtime_role_can_do_its_work_and_nothing_structural(schema):
    import psycopg
    with connect(R.RUNTIME, schema) as db:
        user_id, workspace_id = IDS.new_user_id(), IDS.new_workspace_id()
        db.execute("INSERT INTO users (user_id, email, password_hash, created_at) VALUES (%s, 'r@example.org', 'h', 'now')", (user_id,))
        db.execute("INSERT INTO workspaces VALUES (%s, %s, 'personal', 'now')", (workspace_id, user_id))
        db.execute("INSERT INTO documents (workspace_id, doc_id, source, title, visible_date, text, text_sha256, created_at) VALUES (%s, 'd_000000000001', 'docs', 't', 'u', 'x', 'h', 'n')", (workspace_id,))
        db.execute("INSERT INTO queries (workspace_id, created_at, question, policy, corpus_version, model_config, response_type, response_json) VALUES (%s, 'n', 'q', 'p', 'v', '{}', 'a', '{}')", (workspace_id,))
        db.execute("INSERT INTO audit_log (ts, event) VALUES ('now', 'login')")  # identity column: no sequence privilege is needed
        db.execute("UPDATE users SET failed_logins = 3, locked_until = 'later', password_hash = 'new', last_login_at = 'now' WHERE user_id = %s", (user_id,))
        db.execute("DELETE FROM documents WHERE doc_id = 'd_000000000001'")
        forbidden = [
            "CREATE TABLE mine (id int)", "ALTER TABLE documents ADD COLUMN x int", "DROP TABLE documents", "TRUNCATE documents", "CREATE INDEX i ON documents (title)",
            "DELETE FROM users", "DELETE FROM workspaces", "UPDATE users SET email = 'x@example.org'", "UPDATE users SET role = 'admin'", "UPDATE users SET is_active = false",
            "UPDATE documents SET title = 'x'", "UPDATE queries SET question = 'x'", "UPDATE audit_log SET event = 'x'", "DELETE FROM audit_log", "SELECT * FROM audit_log",
            "INSERT INTO schema_migrations VALUES (99, 'x', 'y')", "DELETE FROM schema_migrations", "SELECT * FROM schema_migration_gates",
            "INSERT INTO invites (invite_id, token_hash, email, created_at, expires_at) VALUES ('i', repeat('a', 64), 'a@b.c', 'n', 'n')", "UPDATE invites SET email = 'z@z.zz'",
            "CREATE ROLE evil", "CREATE SCHEMA evil", "COMMENT ON TABLE documents IS 'x'",
        ]
        for statement in forbidden:
            with pytest.raises(psycopg.errors.Error):
                db.execute(statement)
        db.execute("GRANT ALL ON documents TO ebr_runtime")  # PostgreSQL only WARNS when the grantor holds no grant option ...
        assert db.execute("SELECT has_table_privilege(current_user, 'documents', 'TRUNCATE')").fetchone()[0] is False  # ... and nothing was granted
        assert db.execute("SELECT count(*) FROM users").fetchone()[0] == 1  # and the allowed work above stands


@needs_roles
def test_the_admin_role_can_administer_accounts_but_not_change_structure_or_the_audit_log(schema):
    import psycopg
    admin = connect(R.ADMIN, schema)
    with admin as db:
        user_id, workspace_id = IDS.new_user_id(), IDS.new_workspace_id()
        db.execute("INSERT INTO users (user_id, email, password_hash, created_at) VALUES (%s, 'a@example.org', 'h', 'now')", (user_id,))
        db.execute("INSERT INTO workspaces VALUES (%s, %s, 'personal', 'now')", (workspace_id, user_id))
        db.execute("INSERT INTO invites (invite_id, token_hash, email, created_at, expires_at) VALUES ('i', repeat('a', 64), 'n@example.org', 'n', 'n')")
        db.execute("UPDATE users SET is_active = false, role = 'admin' WHERE user_id = %s", (user_id,))
        db.execute("INSERT INTO audit_log (ts, event) VALUES ('now', 'purge')")
        assert db.execute("SELECT count(*) FROM audit_log").fetchone()[0] == 1
        with connect(R.RUNTIME, schema) as runtime:  # the user's data, written by the backend
            runtime.execute("INSERT INTO documents (workspace_id, doc_id, source, title, visible_date, text, text_sha256, created_at) VALUES (%s, 'd_000000000001', 'a', 'b', 'c', 'd', 'e', 'f')", (workspace_id,))
        db.execute("DELETE FROM users WHERE user_id = %s", (user_id,))  # cascades through tables the admin cannot delete from directly (the owner performs the cascade)
        assert db.execute("SELECT count(*) FROM workspaces WHERE workspace_id = %s", (workspace_id,)).fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM documents WHERE workspace_id = %s", (workspace_id,)).fetchone()[0] == 0  # gone, though the admin has no DELETE on documents
        for statement in ("CREATE TABLE mine (id int)", "DROP TABLE users", "TRUNCATE users", "UPDATE audit_log SET event = 'x'", "DELETE FROM audit_log",
                          "INSERT INTO documents (workspace_id, doc_id, source, title, visible_date, text, text_sha256, created_at) VALUES ('w_" + "0" * 32 + "', 'd_000000000009', 'a', 'b', 'c', 'd', 'e', 'f')",
                          "SELECT * FROM schema_migration_gates"):
            with pytest.raises(psycopg.errors.Error):
                db.execute(statement)


@needs_roles
def test_the_backup_role_reads_everything_and_writes_nothing(schema):
    import psycopg
    with connect(R.RUNTIME, schema) as db:
        user_id = IDS.new_user_id()
        db.execute("INSERT INTO users (user_id, email, password_hash, created_at) VALUES (%s, 'b@example.org', 'h', 'now')", (user_id,))
    with connect(R.BACKUP, schema) as db:
        for table in R.DECLARED_TABLES:
            db.execute(f'SELECT count(*) FROM "{table}"').fetchone()
        assert db.execute("SELECT count(*) FROM users").fetchone()[0] == 1
        for statement in ("INSERT INTO audit_log (ts, event) VALUES ('n', 'e')", "UPDATE users SET email = 'x@example.org'", "DELETE FROM users", "TRUNCATE users",
                          "CREATE TABLE mine (id int)", "DROP TABLE users"):
            with pytest.raises(psycopg.errors.Error):
                db.execute(statement)


@needs_roles
def test_the_migrator_creates_objects_owned_by_the_owner_and_the_runtime_role_cannot_log_in_as_it(schema):
    import psycopg
    with connect(R.MIGRATOR, schema) as db:  # plain login: no SET ROLE, so DDL would make migrator-owned objects; the migration step always sets the role
        assert db.execute("SELECT pg_has_role(current_user, %s, 'MEMBER')", (R.OWNER,)).fetchone()[0] is True
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(P.conninfo_for(R.RUNTIME, set_role=None).replace(P.PASSWORDS[R.RUNTIME], "wrong-password-xxxxxxxxxxxx"), connect_timeout=5)
    with pytest.raises(psycopg.Error):
        connect(R.RUNTIME, schema).execute(f"SET ROLE {R.OWNER}")  # a data role cannot become the owner
