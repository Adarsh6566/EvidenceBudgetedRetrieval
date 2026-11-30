"""The erasure log: a durable, tamper-evident record of account purges that lives OUTSIDE the database.

Why it exists: a backup file holds data that was later erased from the live database. Restoring that backup would bring the erased account back. The log records,
on the host next to the backups, which accounts were purged, so a restore can purge them again before the database is put in place.

Format: one JSON object per line, hash-chained::

    {"seq": 3, "ts": "...", "event": "intent"|"done", "user_id": "u_...", "workspace_id": "w_...", "prev": "<hash of entry 2>", "hash": "<sha256 of this entry>"}

It holds identifiers only: no e-mail, no document text, nothing a person typed. It is never pruned in this version (about 250 bytes per entry).

Order of a purge (``purge_user_with_log``): (1) append ``intent`` and fsync it, (2) delete in the database, (3) append ``done``. A crash after (1) leaves an
intent without a done; ``reconcile`` (run by the admin tooling and by every restore) repeats the idempotent purge and appends the done. A crash DURING (1) leaves
a torn last line; that line was never durable, so the purge never started, and the next append discards it.

Integrity: ``read`` verifies the sequence numbers, the chain and every hash, so an edited, reordered or mid-file-deleted entry is detected. Deleting entries from the END
(or replacing the file with an older copy) cannot be seen from the file alone; that is what the head recorded in every backup's metadata is for: a restore requires
the log to contain the backup's head entry, so a log that is older than the backup is refused.
"""

from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
import re
import time
from typing import Callable, Dict, List, Optional, Tuple

from ebr_api import ids

__all__ = ["ErasureLog", "ErasureLogError", "GENESIS", "default_path", "purge_user_with_log", "reconcile", "targets", "LOG_NAME"]

LOG_NAME = "erasures.log"
GENESIS = "0" * 64
FIELDS = ("seq", "ts", "event", "user_id", "workspace_id", "prev", "hash")
EVENTS = ("intent", "done")


class ErasureLogError(Exception):
    """The log is damaged, tampered with, or cannot be written. The message never contains an identifier's owner data (the log holds none)."""


def default_path(env=None) -> str:
    env = os.environ if env is None else env
    chosen = (env.get("EBR_BACKUP_DIR") or "").strip()
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(os.path.abspath(chosen) if chosen else os.path.join(here, "backups"), LOG_NAME)


def _entry_hash(entry: Dict[str, object]) -> str:
    body = {k: entry[k] for k in FIELDS if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _valid_shape(entry: object) -> bool:
    return (isinstance(entry, dict) and sorted(entry) == sorted(FIELDS) and isinstance(entry["seq"], int) and not isinstance(entry["seq"], bool)
            and entry["event"] in EVENTS and ids.USER_ID_RE.match(entry["user_id"] if isinstance(entry["user_id"], str) else "") is not None
            and ids.WORKSPACE_ID_RE.match(entry["workspace_id"] if isinstance(entry["workspace_id"], str) else "") is not None
            and isinstance(entry["prev"], str) and re.fullmatch(r"[0-9a-f]{64}", entry["prev"]) is not None
            and isinstance(entry["hash"], str) and re.fullmatch(r"[0-9a-f]{64}", entry["hash"]) is not None and isinstance(entry["ts"], str))


class ErasureLog:
    def __init__(self, path: str, *, now: Callable[[], datetime.datetime] = lambda: datetime.datetime.now(datetime.timezone.utc),
                 lock_timeout: float = 10.0) -> None:
        self.path = os.path.abspath(path)
        self._now = now
        self._lock_timeout = lock_timeout
        self._valid_end = 0

    # ------------------------------------------------------------------ reading

    def exists(self) -> bool:
        return os.path.isfile(self.path)

    def read(self) -> Tuple[List[Dict[str, object]], bool]:
        """``(entries, torn_tail)``. Verifies the chain. A final line that is not a complete valid entry is reported as torn (and ignored); any other defect raises."""
        if not self.exists():
            return [], False
        with open(self.path, "rb") as handle:
            raw = handle.read()
        lines = raw.split(b"\n")
        complete, tail = lines[:-1], lines[-1]  # a finished entry always ends with a newline
        entries: List[Dict[str, object]] = []
        previous = GENESIS
        torn = bool(tail)
        offset = 0
        for number, line in enumerate(complete, start=1):
            try:
                entry = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                if number == len(complete) and not tail:
                    torn = True  # a complete-looking last line that does not parse is a torn write whose newline landed
                    break
                raise ErasureLogError(f"entry {number} of the erasure log is not valid JSON") from None
            if not _valid_shape(entry):
                raise ErasureLogError(f"entry {number} of the erasure log has an unexpected shape")
            if entry["seq"] != number:
                raise ErasureLogError(f"entry {number} of the erasure log has sequence number {entry['seq']}: an entry was removed, added or reordered")
            if entry["prev"] != previous:
                raise ErasureLogError(f"entry {number} of the erasure log does not follow the previous one (the chain is broken)")
            if entry["hash"] != _entry_hash(entry):
                raise ErasureLogError(f"entry {number} of the erasure log was modified (its hash does not match)")
            entries.append(entry)
            previous = entry["hash"]
            offset += len(line) + 1
        self._valid_end = offset  # the byte length of the verified part, used to discard a torn tail
        return entries, torn

    def head(self) -> Dict[str, object]:
        """``{"count": n, "hash": last hash}`` (count 0 and the genesis hash for an empty or missing log). Raises if the log is damaged."""
        entries, _ = self.read()
        return {"count": len(entries), "hash": entries[-1]["hash"] if entries else GENESIS}

    def contains(self, count: int, digest: str) -> bool:
        """True if entry number ``count`` exists and has this hash (or ``count`` is 0 and the hash is the genesis): the log is at least as new as a backup that recorded it."""
        if count == 0:
            return digest == GENESIS
        entries, _ = self.read()
        return len(entries) >= count and entries[count - 1]["hash"] == digest

    # ------------------------------------------------------------------ writing

    @contextlib.contextmanager
    def _locked(self):
        directory = os.path.dirname(self.path)
        os.makedirs(directory, mode=0o700, exist_ok=True)
        lock = self.path + ".lock"
        deadline = time.monotonic() + self._lock_timeout
        while True:
            try:
                handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                break
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(lock) > 60:  # a crashed writer: the lock is only held for milliseconds
                        os.remove(lock)
                        continue
                except OSError:
                    pass
                if time.monotonic() > deadline:
                    raise ErasureLogError("the erasure log is locked by another process") from None
                time.sleep(0.02)
        try:
            os.write(handle, str(os.getpid()).encode())
            yield
        finally:
            os.close(handle)
            with contextlib.suppress(OSError):
                os.remove(lock)

    def append(self, event: str, user_id: str, workspace_id: str) -> Dict[str, object]:
        """Adds one entry and forces it to disk before returning. Discards a torn tail first. Raises ``ErasureLogError`` if the existing log does not verify."""
        if event not in EVENTS:
            raise ValueError("event must be 'intent' or 'done'")
        ids.check_user_id(user_id)
        ids.check_workspace_id(workspace_id)
        with self._locked():
            entries, torn = self.read()
            if torn:
                self._truncate_to(entries)
            previous = entries[-1]["hash"] if entries else GENESIS
            entry = {"seq": len(entries) + 1, "ts": self._now().astimezone(datetime.timezone.utc).isoformat(timespec="seconds"), "event": event, "user_id": user_id,
                     "workspace_id": workspace_id, "prev": previous}
            entry["hash"] = _entry_hash(entry)
            line = (json.dumps(entry, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(fd, line)
                os.fsync(fd)
            finally:
                os.close(fd)
            self._fsync_directory()
            return entry

    def _truncate_to(self, entries: List[Dict[str, object]]) -> None:
        fd = os.open(self.path, os.O_WRONLY)
        try:
            os.ftruncate(fd, self._valid_end)
            os.fsync(fd)
        finally:
            os.close(fd)

    def _fsync_directory(self) -> None:
        if os.name == "nt":
            return  # Windows cannot open a directory for fsync; the file itself was flushed
        fd = os.open(os.path.dirname(self.path), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    # ------------------------------------------------------------------ meaning

    def pending(self) -> List[Tuple[str, str]]:
        """``(user_id, workspace_id)`` of purges that have an intent and no later done (a crash happened in between)."""
        entries, _ = self.read()
        started: Dict[Tuple[str, str], str] = {}
        for entry in entries:
            started[(entry["user_id"], entry["workspace_id"])] = entry["event"]
        return sorted(pair for pair, last in started.items() if last == "intent")


def targets(log: ErasureLog) -> List[Tuple[str, str]]:
    """Every ``(user_id, workspace_id)`` the log mentions, completed or pending: what a restore must purge again."""
    entries, _ = log.read()
    return sorted({(e["user_id"], e["workspace_id"]) for e in entries})


# --------------------------------------------------------------------------- the purge itself


def purge_user_with_log(store, log: ErasureLog, user_id: str) -> Dict[str, object]:
    """Purges the account in the database with the intent/done record around it. ``store`` is an admin-role store (``user_by_id``, ``purge_user``).

    An unknown user changes nothing and writes nothing. If the database step fails the intent stays in the log (and ``reconcile`` finishes the job later)."""
    user = store.user_by_id(user_id)
    if user is None:
        return {"user": 0, "workspace_id": None, "logged": False}
    workspace_id = user["workspace_id"]
    log.append("intent", user_id, workspace_id)  # durable BEFORE anything is deleted
    result = store.purge_user(user_id)
    log.append("done", user_id, workspace_id)
    return {**result, "logged": True}


def reconcile(store, log: ErasureLog) -> List[Tuple[str, str]]:
    """Finishes purges that were started and not completed (idempotent: purging an already-purged account changes nothing). Returns the pairs it completed."""
    finished = []
    for user_id, workspace_id in log.pending():
        store.purge_user(user_id)
        log.append("done", user_id, workspace_id)
        finished.append((user_id, workspace_id))
    return finished
