"""The admin command line: accounts, invitations, deactivation, purge with the erasure log, pruning. Real code, a temporary SQLite database, a controllable clock."""

import datetime
import io
import json
import os

import pytest

import api_support as A
import auth_support as S
from ebr_api import admin as ADMIN
from ebr_api import auth as AU
from ebr_api import erasure_log as EL
from ebr_api import ids as IDS
from ebr_api import ingest as IN
from ebr_api import store as ST


@pytest.fixture
def cli(tmp_path):
    store = ST.SqliteStore(str(tmp_path / "admin.sqlite3"))
    clock = S.Clock()
    env = {"EBR_BACKUP_DIR": str(tmp_path / "backups"), "EBR_PUBLIC_URL": "https://ebr.example.test/"}

    def run(*argv, stdin="", ask=None):
        out, err = [], io.StringIO()
        import contextlib
        code = None
        with contextlib.redirect_stderr(err):
            try:
                code = ADMIN.main(list(argv), env=env, store=store, stdin=io.StringIO(stdin), out=out.append, ask=ask or (lambda prompt: PASSWORD), now=clock, password_log2_n=4)
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
                err.write(str(exc.code))
        return code, "\n".join(out), err.getvalue()

    run.store, run.clock, run.env, run.tmp = store, clock, env, tmp_path
    return run


PASSWORD = S.PASSWORD


def make_user(cli, email="alice@example.org"):
    token = AU.AuthService(cli.store, now=cli.clock, password_log2_n=4).create_invite(email=email)
    return AU.AuthService(cli.store, now=cli.clock, password_log2_n=4).accept_invite(token, PASSWORD, "", "10.0.0.1")


# --------------------------------------------------------------------------- the first administrator


def test_create_admin_reads_the_password_from_stdin_or_two_prompts_and_never_prints_it(cli):
    code, out, err = cli("create-admin", "--email", "Root@Example.org", "--password-stdin", stdin=PASSWORD + "\n")
    assert code == 0 and "created administrator root@example.org" in out and PASSWORD not in out + err
    user = cli.store.user_by_email("root@example.org")
    assert user["role"] == "admin" and user["workspace_id"] != IDS.LEGACY_WORKSPACE_ID and AU.verify_password(PASSWORD, user["password_hash"])
    answers = iter([PASSWORD, "something else"])
    code, out, err = cli("create-admin", "--email", "other@example.org", ask=lambda prompt: next(answers))
    assert code == 1 and "differ" in err and cli.store.user_by_email("other@example.org") is None


def test_create_admin_enforces_the_password_policy_and_refuses_a_second_account_for_an_address(cli):
    code, _, err = cli("create-admin", "--email", "root@example.org", "--password-stdin", stdin="short\n")
    assert code == 1 and "between 12 and 128" in err and cli.store.user_by_email("root@example.org") is None
    assert cli("create-admin", "--email", "root@example.org", "--password-stdin", stdin=PASSWORD + "\n")[0] == 0
    code, _, err = cli("create-admin", "--email", "ROOT@example.org", "--password-stdin", stdin=PASSWORD + "\n")
    assert code == 1 and "already exists" in err and cli.store.global_counts()["users"] == 1


def test_adopting_the_legacy_workspace_hands_everything_that_existed_before_accounts_to_the_first_admin_once(cli):
    doc = IN.prepare_document("Old notes", "An old fact is here.", created_at="2026-11-01T00:00:00+00:00")
    cli.store.add_document(*doc, workspace_id=IDS.LEGACY_WORKSPACE_ID)
    code, out, _ = cli("create-admin", "--email", "root@example.org", "--adopt-legacy", "--password-stdin", stdin=PASSWORD + "\n")
    assert code == 0 and "adopted the legacy workspace" in out
    assert [d["title"] for d in cli.store.documents(workspace_id=cli.store.user_by_email("root@example.org")["workspace_id"])] == ["Old notes"]
    code, _, err = cli("create-admin", "--email", "second@example.org", "--adopt-legacy", "--password-stdin", stdin=PASSWORD + "\n")
    assert code == 1 and "already has an owner" in err and cli.store.user_by_email("second@example.org") is None


# --------------------------------------------------------------------------- invitations and links


def test_an_invitation_prints_a_fragment_link_once_and_only_its_hash_is_stored(cli):
    code, out, _ = cli("invite", "--email", "new@example.org", "--days", "3")
    link = out.splitlines()[-1]
    assert code == 0 and link.startswith("https://ebr.example.test/#invite=") and "valid 3 day" in out
    token = link.split("#invite=")[1]
    with cli.store._connect() as db:
        rows = db.execute("SELECT token_hash, expires_at FROM invites").fetchall()
        assert rows[0][0] == AU.token_hash(token) and token not in json.dumps([list(r) for r in rows]) and rows[0][1] == "2026-11-23T09:00:00+00:00"
    assert token not in json.dumps(cli.store.list_audit(50))
    auth = AU.AuthService(cli.store, now=cli.clock, password_log2_n=4)
    assert auth.accept_invite(token, PASSWORD, "", "10.0.0.1")[1].email == "new@example.org"


def test_invitation_and_reset_commands_validate_their_arguments_and_the_account(cli):
    assert cli("invite", "--email", "x@example.org", "--days", "0")[0] == 1
    assert cli("invite", "--email", "not-an-address")[0] == 1
    make_user(cli)
    assert cli("invite", "--email", "alice@example.org")[0] == 1  # has an account already
    assert cli("reset-link", "--email", "nobody@example.org")[0] == 1  # a reset needs an account
    code, out, _ = cli("reset-link", "--email", "alice@example.org")
    assert code == 0 and "#reset=" in out and "valid 1 day" in out


def test_listings_show_state_without_secrets_and_an_open_invitation_can_be_revoked(cli):
    make_user(cli)
    cli("invite", "--email", "waiting@example.org", "--role", "admin")
    _, users, _ = cli("list-users")
    _, invites, _ = cli("list-invites")
    assert "alice@example.org  member  active  last login never" in users and "waiting@example.org  admin" in invites and "open" in invites and "used" in invites
    assert not any(w in users + invites for w in ("scrypt", "token", "password"))
    invite_id = [l for l in invites.splitlines() if "waiting@" in l][0].split()[0]
    assert cli("revoke-invite", invite_id)[1] == "revoked" and "no such open invitation" in cli("revoke-invite", invite_id)[1]


# --------------------------------------------------------------------------- managing accounts


def test_deactivate_reactivate_unlock_and_revoke_sessions(cli):
    token, principal = make_user(cli)
    auth = AU.AuthService(cli.store, now=cli.clock, password_log2_n=4)
    assert auth.authenticate(token) is not None
    assert "ended 1 session" in cli("revoke-sessions", "--email", "alice@example.org")[1] and auth.authenticate(token) is None
    token2, _ = auth.login("alice@example.org", PASSWORD, "10.0.0.1")
    assert "its sessions ended, its data is kept" in cli("deactivate", "--email", "alice@example.org")[1] and auth.authenticate(token2) is None
    assert "DEACTIVATED" in cli("list-users")[1]
    with pytest.raises(AU.AuthError):
        auth.login("alice@example.org", PASSWORD, "10.0.0.1")
    cli("reactivate", "--email", "alice@example.org")
    for _ in range(AU.LOCK_AFTER):
        with pytest.raises(AU.AuthError):
            auth.login("alice@example.org", "wrong wrong wrong", "10.0.0.1")
    assert "LOCKED until" in cli("list-users")[1]
    cli("unlock", "--email", "alice@example.org")
    assert "LOCKED" not in cli("list-users")[1] and auth.login("alice@example.org", PASSWORD, "10.0.0.1")[1].email == "alice@example.org"
    assert cli("deactivate", "--email", "ghost@example.org")[0] != 0


def test_every_administrative_action_is_audited_without_addresses_or_secrets(cli):
    make_user(cli)
    cli("deactivate", "--email", "alice@example.org")
    cli("reactivate", "--email", "alice@example.org")
    cli("invite", "--email", "someone@example.org")
    _, audit, _ = cli("audit", "--limit", "20")
    assert "user_deactivated" in audit and "user_reactivated" in audit and "invite_created" in audit and "cli" in audit
    assert not any(w in audit for w in ("@", "scrypt", PASSWORD, "someone"))


# --------------------------------------------------------------------------- purging an account


def test_purging_an_account_needs_its_address_repeated_logs_before_deleting_and_removes_everything(cli):
    _, alice = make_user(cli, "alice@example.org")
    _, bob = make_user(cli, "bob@example.org")
    for who in (alice, bob):
        doc, chunks = IN.prepare_document("Orion Gateway", A.ORION, created_at="2026-11-20T09:00:00+00:00")
        cli.store.add_document(doc, chunks, workspace_id=who.workspace_id)
        cli.store.add_query("2026-11-20T09:00:00+00:00", {"question": "q", "policy": "p", "corpus_version": "v", "model": {}, "response_type": "answer",
                                                         "citations": [{"doc_id": doc["doc_id"]}]}, workspace_id=who.workspace_id, user_id=who.user_id)
    code, _, err = cli("purge-user", "--email", "alice@example.org", "--confirm", "bob@example.org")
    assert code == 1 and "repeat the account's e-mail" in err and cli.store.user_by_email("alice@example.org") is not None
    assert not os.path.exists(os.path.join(cli.env["EBR_BACKUP_DIR"], "erasures.log"))  # nothing was logged for a refused purge
    code, out, _ = cli("purge-user", "--email", "alice@example.org", "--confirm", "ALICE@example.org")
    assert code == 0 and "erasure log" in out and "30 days" in out
    log = EL.ErasureLog(os.path.join(cli.env["EBR_BACKUP_DIR"], "erasures.log"))
    entries = log.read()[0]
    assert [e["event"] for e in entries] == ["intent", "done"] and entries[0]["user_id"] == alice.user_id and entries[0]["workspace_id"] == alice.workspace_id
    assert "alice" not in open(log.path, encoding="utf-8").read()  # identifiers only, never the address
    assert cli.store.counts(workspace_id=alice.workspace_id) == {"documents": 0, "chunks": 0, "queries": 0} and cli.store.user_by_email("alice@example.org") is None
    assert cli.store.counts(workspace_id=bob.workspace_id)["documents"] == 1 and cli.store.user_by_email("bob@example.org") is not None
    assert "user_purged" in cli("audit")[1] and cli("purge-user", "--email", "alice@example.org", "--confirm", "alice@example.org")[0] != 0


def test_reconcile_finishes_an_interrupted_purge_and_status_reports_the_log(cli):
    _, alice = make_user(cli)
    log = EL.ErasureLog(os.path.join(cli.env["EBR_BACKUP_DIR"], "erasures.log"))
    log.append("intent", alice.user_id, alice.workspace_id)  # the process died after writing the intent
    assert "1 unfinished" in cli("status")[1] and cli.store.user_by_email("alice@example.org") is not None
    assert "finished 1 interrupted purge" in cli("reconcile")[1]
    assert cli.store.user_by_email("alice@example.org") is None and "0 unfinished" in cli("status")[1] and "nothing to finish" in cli("reconcile")[1]


def test_prune_deletes_expired_history_and_sessions_everywhere(cli):
    token, alice = make_user(cli)
    old = "2026-09-01T00:00:00+00:00"
    cli.store.add_query(old, {"question": "old", "policy": "p", "corpus_version": "v", "model": {}, "response_type": "answer"}, workspace_id=alice.workspace_id, user_id=alice.user_id)
    with cli.store._connect() as db:  # an expired session of the account
        db.execute("INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at, expires_at) VALUES (?, ?, ?, ?, ?)", ("f" * 64, alice.user_id, old, old, old))
    cli.store._now = lambda: datetime.datetime(2026, 11, 20, 9, 0, tzinfo=datetime.timezone.utc)
    code, out, _ = cli("prune")
    assert code == 0 and "deleted 1 expired answer(s) and 1 expired session(s)" in out
    assert AU.AuthService(cli.store, now=cli.clock, password_log2_n=4).authenticate(token) is not None  # the live session is untouched
