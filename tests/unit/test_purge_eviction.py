"""After an administrator purges an account (a separate process), the running server drops that workspace's runtime (its index, cache and ledger) at its next request,
without waiting for the idle timeout. Real service, store and CLI.
"""

import api_support as A
import auth_support as S
from auth_support import Site, ingest, post
from ebr_api import admin as ADMIN
from ebr_api import ids as IDS
from ebr_api import runtime as RT

ASK = "What is the deployment region of Orion Gateway?"


def test_a_purged_workspace_leaves_the_servers_memory_at_the_next_request_and_others_stay(tmp_path):
    site = Site(tmp_path)
    alice, bob = site.signup("alice@example.org"), site.signup("bob@example.org")
    ingest(alice, "Orion Gateway", A.ORION)
    ingest(bob, "Orion Gateway", A.ORION)
    post(alice, "/query", json={"question": ASK})
    registry = site.service.registry
    registry._validate_seconds = 0  # check at every request (the default is every 10 seconds)
    a_ws, b_ws = (site.store.user_by_email(f"{n}@example.org")["workspace_id"] for n in ("alice", "bob"))
    assert sorted(registry.loaded()) == sorted([a_ws, b_ws])
    assert ADMIN.main(["purge-user", "--email", "alice@example.org", "--confirm", "alice@example.org"], env={"EBR_BACKUP_DIR": str(tmp_path / "bk")}, store=site.store, out=lambda _: None) == 0
    assert a_ws in registry.loaded()  # the CLI is another process: the server has not noticed yet
    assert bob.get("/documents").status_code == 200  # any request triggers the check
    assert registry.loaded() == [b_ws]  # alice's index, cache and ledger are gone from memory; bob's stayed
    assert post(bob, "/query", json={"question": ASK}).json()["values"] == ["eu-central"]


def test_the_check_never_fails_a_request_when_the_database_hiccups_and_is_throttled(tmp_path):
    calls = []
    t = [0.0]
    failing = [True]

    def validator(ids):
        calls.append(list(ids))
        if failing[0]:
            raise RuntimeError("database unavailable")
        return set(ids)

    import ebr_api.store as ST
    store = ST.SqliteStore(str(tmp_path / "s.sqlite3"))
    ws = store.create_user_with_workspace(email="a@example.org", password_hash="x", created_at="t")["workspace_id"]
    registry = RT.RuntimeRegistry(lambda w: RT.WorkspaceRuntime(w, store, None, now=lambda: "t"), clock=lambda: t[0], validator=validator, validate_seconds=10)
    registry.get(ws)
    t[0] = 11.0
    assert registry.get(ws).workspace_id == ws and len(calls) == 1  # the check failed quietly; the request was served
    registry.get(ws)
    registry.get(ws)
    assert len(calls) == 1  # and it is not repeated at every request within the interval
    t[0] = 22.0
    failing[0] = False
    registry.get(ws)
    assert len(calls) == 2 and registry.loaded() == [ws]


def test_existing_workspaces_reports_only_those_that_exist_and_validates_ids(tmp_path):
    import pytest
    import ebr_api.store as ST
    store = ST.SqliteStore(str(tmp_path / "s.sqlite3"))
    ws = store.create_user_with_workspace(email="a@example.org", password_hash="x", created_at="t")["workspace_id"]
    ghost = IDS.new_workspace_id()
    assert store.existing_workspaces([ws, ghost, IDS.LEGACY_WORKSPACE_ID]) == {ws, IDS.LEGACY_WORKSPACE_ID} and store.existing_workspaces([]) == set()
    assert store.existing_workspaces([ws] * 1000) == {ws}  # more ids than one statement carries
    with pytest.raises(IDS.InvalidIdentifier):
        store.existing_workspaces(["w_short"])
