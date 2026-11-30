"""The erasure log: hash chain, tamper detection, torn writes, locking, and the intent/done purge with crash recovery (no server needed)."""

import datetime
import json
import os
import stat
import threading
import time

import pytest

from ebr_api import erasure_log as EL
from ebr_api import ids as IDS
from ebr_api import store as ST

NOW = datetime.datetime(2026, 11, 17, 9, 0, tzinfo=datetime.timezone.utc)
U1, W1 = "u_" + "1" * 32, "w_" + "1" * 32
U2, W2 = "u_" + "2" * 32, "w_" + "2" * 32
U3, W3 = "u_" + "3" * 32, "w_" + "3" * 32


@pytest.fixture
def log(tmp_path):
    return EL.ErasureLog(str(tmp_path / "backups" / "erasures.log"), now=lambda: NOW, lock_timeout=0.3)


def lines(log):
    with open(log.path, "rb") as handle:
        return handle.read().split(b"\n")[:-1]


def rewrite(log, new_lines):
    with open(log.path, "wb") as handle:
        handle.write(b"".join(l + b"\n" for l in new_lines))


def fill(log):
    log.append("intent", U1, W1)
    log.append("done", U1, W1)
    log.append("intent", U2, W2)
    return log


def test_entries_are_chained_numbered_and_carry_identifiers_only(log):
    first = log.append("intent", U1, W1)
    second = log.append("done", U1, W1)
    assert (first["seq"], second["seq"]) == (1, 2) and first["prev"] == EL.GENESIS and second["prev"] == first["hash"]
    assert sorted(first) == sorted(EL.FIELDS) and first["ts"] == "2026-11-17T09:00:00+00:00"
    entries, torn = log.read()
    assert entries == [first, second] and torn is False
    raw = open(log.path, encoding="utf-8").read()
    assert "@" not in raw and all(k in EL.FIELDS for k in json.loads(raw.splitlines()[0]))  # no e-mail, no content: ids and timestamps
    assert log.head() == {"count": 2, "hash": second["hash"]}
    assert EL.ErasureLog(log.path + ".missing").head() == {"count": 0, "hash": EL.GENESIS}


def test_a_missing_or_empty_log_is_an_empty_log(log):
    assert not log.exists() and log.read() == ([], False) and log.pending() == [] and EL.targets(log) == []
    assert log.contains(0, EL.GENESIS) and not log.contains(1, "a" * 64)


def test_every_kind_of_in_place_tampering_is_detected(log):
    fill(log)
    original = lines(log)
    cases = {}
    edited = json.loads(original[0])
    edited["user_id"] = U3
    cases["field edited"] = [json.dumps(edited, sort_keys=True, separators=(",", ":")).encode()] + original[1:]
    cases["entry deleted from the middle"] = [original[0], original[2]]
    cases["entries reordered"] = [original[1], original[0], original[2]]
    cases["entry duplicated"] = [original[0], original[0], original[1], original[2]]
    cases["garbage line"] = [original[0], b"not json", original[2]]
    cases["unexpected shape"] = [original[0], b'{"seq": 2}', original[2]]
    for name, new_lines in cases.items():
        rewrite(log, new_lines)
        with pytest.raises(EL.ErasureLogError):
            log.read()
        with pytest.raises(EL.ErasureLogError):
            log.append("done", U2, W2)  # nothing is ever appended to a log that does not verify
    rewrite(log, original)
    assert len(log.read()[0]) == 3  # and the untouched log verifies again


def test_dropping_entries_from_the_end_is_invisible_to_the_file_but_caught_by_a_backups_recorded_head(log):
    fill(log)
    recorded = log.head()  # what a backup taken now would store
    log.append("done", U2, W2)
    assert log.contains(recorded["count"], recorded["hash"])  # a newer log contains the backup's head
    rewrite(log, lines(log)[:1])  # an attacker (or an old copy) leaves only the first entry
    assert log.read()[0][0]["seq"] == 1 and not log.contains(recorded["count"], recorded["hash"])
    other = EL.ErasureLog(log.path + "2")
    other.append("intent", U3, W3)
    assert not other.contains(recorded["count"], recorded["hash"]) and not other.contains(1, recorded["hash"])  # an unrelated log is not "at least as new"


def test_a_torn_last_line_is_reported_ignored_and_discarded_by_the_next_append(log):
    fill(log)
    complete = open(log.path, "rb").read()
    for torn_tail in (b'{"seq":4,"ts":"2026', b'{"seq":4,"ts":"2026-11-17T09:00:00+00:00","event":"do\n', complete.split(b"\n")[0][:30]):
        with open(log.path, "wb") as handle:
            handle.write(complete + torn_tail)
        entries, torn = log.read()
        assert len(entries) == 3 and torn is True and log.pending() == [(U2, W2)]
        appended = log.append("done", U2, W2)
        assert appended["seq"] == 4 and log.read() == (log.read()[0], False) and len(log.read()[0]) == 4
        assert open(log.path, "rb").read().startswith(complete)  # the verified part is untouched
        with open(log.path, "wb") as handle:
            handle.write(complete)


def test_two_writers_never_interleave_and_a_held_lock_blocks_then_a_stale_one_is_cleared(log):
    slow = EL.ErasureLog(log.path, now=lambda: NOW, lock_timeout=20)
    threads = [threading.Thread(target=lambda: [slow.append("intent", U1, W1) for _ in range(10)]) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    entries, torn = log.read()
    assert len(entries) == 40 and not torn and [e["seq"] for e in entries] == list(range(1, 41))
    lock = log.path + ".lock"
    with open(lock, "w") as handle:
        handle.write("1")
    with pytest.raises(EL.ErasureLogError, match="locked"):
        log.append("done", U1, W1)
    os.utime(lock, (time.time() - 3600, time.time() - 3600))  # left behind by a crashed writer an hour ago
    assert log.append("done", U1, W1)["seq"] == 41 and not os.path.exists(lock)


def test_the_log_is_created_private_and_rejects_malformed_identifiers(log):
    log.append("intent", U1, W1)
    if os.name != "nt":
        assert stat.S_IMODE(os.stat(log.path).st_mode) == 0o600 and stat.S_IMODE(os.stat(os.path.dirname(log.path)).st_mode) == 0o700
    for args in (("intent", "u_bad", W1), ("intent", U1, "w_bad"), ("erase", U1, W1), ("intent", None, W1)):
        with pytest.raises((IDS.InvalidIdentifier, ValueError)):
            log.append(*args)
    assert len(log.read()[0]) == 1


# --------------------------------------------------------------------------- the purge with its record, against a real (SQLite) store


@pytest.fixture
def world(tmp_path):
    store = ST.SqliteStore(str(tmp_path / "w.sqlite3"))
    made = [store.create_user_with_workspace(email=f"user{i}@example.org", password_hash="x", created_at="2026-11-01T00:00:00+00:00") for i in (1, 2)]
    return store, made


def test_the_intent_is_on_disk_before_the_database_changes_and_done_follows(world, log):
    store, (a, b) = world
    seen = {}
    real = store.purge_user

    def spy(user_id):
        seen["log_before_delete"] = [e["event"] for e in log.read()[0]]
        return real(user_id)

    store.purge_user = spy
    result = EL.purge_user_with_log(store, log, a["user_id"])
    assert result == {"user": 1, "workspace_id": a["workspace_id"], "logged": True}
    assert seen["log_before_delete"] == ["intent"]  # durable BEFORE the delete
    assert [e["event"] for e in log.read()[0]] == ["intent", "done"] and log.pending() == []
    assert store.user_by_id(a["user_id"]) is None and store.user_by_id(b["user_id"]) is not None
    assert EL.targets(log) == [(a["user_id"], a["workspace_id"])]


def test_an_unknown_user_changes_and_logs_nothing(world, log):
    store, _ = world
    assert EL.purge_user_with_log(store, log, IDS.new_user_id()) == {"user": 0, "workspace_id": None, "logged": False}
    assert not log.exists()


def test_a_crash_between_intent_and_delete_is_finished_by_reconcile_and_reconcile_is_idempotent(world, log):
    store, (a, b) = world

    def boom(user_id):
        raise RuntimeError("process killed")

    real = store.purge_user
    store.purge_user = boom
    with pytest.raises(RuntimeError):
        EL.purge_user_with_log(store, log, a["user_id"])
    store.purge_user = real
    assert log.pending() == [(a["user_id"], a["workspace_id"])] and store.user_by_id(a["user_id"]) is not None  # started, not finished
    assert EL.reconcile(store, log) == [(a["user_id"], a["workspace_id"])]
    assert store.user_by_id(a["user_id"]) is None and log.pending() == [] and store.user_by_id(b["user_id"]) is not None
    assert EL.reconcile(store, log) == [] and len(log.read()[0]) == 2  # nothing more to do; nothing more written (the intent, then the one done)


def test_a_crash_after_the_delete_but_before_done_is_also_finished_by_reconcile(world, log):
    store, (a, _) = world
    log.append("intent", a["user_id"], a["workspace_id"])
    store.purge_user(a["user_id"])  # the database step completed; the process died before writing done
    assert log.pending() and EL.reconcile(store, log) == [(a["user_id"], a["workspace_id"])] and log.pending() == []


def test_purging_an_account_also_removes_invitations_that_name_its_address_or_were_used_by_it(world, log):
    store, (a, b) = world
    with store._connect() as db:
        for invite_id, email, used_by in (("a1", "user1@example.org", None), ("a2", "other@example.org", a["user_id"]), ("a3", "user2@example.org", None), ("a4", "unrelated@example.org", None)):
            db.execute("INSERT INTO invites (invite_id, token_hash, email, created_at, expires_at, used_by) VALUES (?, ?, ?, 'n', 'n', ?)", (invite_id, invite_id * 32, email, used_by))
    EL.purge_user_with_log(store, log, a["user_id"])
    with store._connect() as db:
        assert sorted(r[0] for r in db.execute("SELECT invite_id FROM invites")) == ["a3", "a4"]  # nobody else's invitation is touched
