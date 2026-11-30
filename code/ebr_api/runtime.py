"""Per-workspace runtimes and the model queue.

``WorkspaceRuntime`` is everything the retrieval engine needs for ONE workspace and nothing that belongs to another: its own immutable index snapshot, response cache,
usage ledger, reader, analyser and policies (the research engine is used unchanged: ``Index``, ``build_policies``, ``CachedClient``, ``LLMReader``, ``LLMAnalyzer``).
Because the cache, the ledger and the reader/analyser are per workspace, a cached answer, a usage count, a cache hit or a failure record can never cross workspaces.

* A runtime is built lazily on first use (``RuntimeRegistry.get``), from the workspace's own chunks, and dropped after a period of disuse.
* Ingesting or deleting builds a NEW snapshot beside the old one and swaps it in with one assignment, under the workspace's write lock. A query running at that moment
  keeps the snapshot it started with (and records that snapshot's corpus version); the next query sees the new one. The cache survives a swap (keys are content hashes).
* ``ModelGate`` admits model queries: one at a time (a local model answers one request at a time), first come first served, at most ``depth`` waiting, each waiting at most
  ``wait_seconds``, and never more than one running-or-waiting query per user. Requests beyond that are refused AT ONCE (they do not hold a server thread), which is why a
  burst of questions cannot starve health checks or ingestion.
* ``DeadlineProvider`` makes a query stop calling the model after its deadline: the next model call raises a ``ProviderError``, which the ledger records as a failure and the
  service reports as an honest ``model_failure`` abstention.
"""

from __future__ import annotations

import collections
import contextlib
import threading
import time
from dataclasses import dataclass
from typing import Callable, Deque, Dict, Optional

from ebr.llm import cache as cache_mod
from ebr.llm import ledger as led
from ebr.llm import providers, roles, vocabulary
from ebr.llm import systems as llm_systems
from ebr.llm.types import ProviderError
from ebr.systems.index import Index
from ebr_api import ids, ingest

__all__ = ["WorkspaceBusy", "Snapshot", "WorkspaceRuntime", "RuntimeRegistry", "ModelGate", "GateError", "UserBusy", "QueueFull", "QueueTimeout", "DeadlineProvider", "query_deadline"]


# --------------------------------------------------------------------------- the model queue


class GateError(Exception):
    """A query was not admitted. ``retry_after`` is a suggested wait in seconds."""

    status, code = 503, "model_busy"

    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class UserBusy(GateError):
    status, code = 429, "query_in_progress"


class QueueFull(GateError):
    status, code = 503, "model_busy"


class QueueTimeout(GateError):
    status, code = 503, "model_busy_timeout"


class ModelGate:
    """One model query at a time, FIFO, bounded."""

    def __init__(self, depth: int = 10, wait_seconds: float = 90.0, clock: Callable[[], float] = time.monotonic, retry_after: int = 30) -> None:
        if depth < 0 or wait_seconds <= 0:
            raise ValueError("depth must be >= 0 and wait_seconds > 0")
        self.depth, self.wait_seconds, self._clock, self._retry_after = depth, wait_seconds, clock, retry_after
        self._cond = threading.Condition()
        self._queue: Deque[object] = collections.deque()
        self._running: Optional[object] = None
        self._users: set = set()

    def acquire(self, user_key: str) -> object:
        """Returns a ticket once it is this user's turn. Raises ``UserBusy``, ``QueueFull`` or ``QueueTimeout`` (nothing is held after a refusal)."""
        with self._cond:
            if user_key in self._users:
                raise UserBusy("you already have a question running or waiting; wait for its answer", min(self._retry_after, 10))
            if len(self._queue) >= self.depth and (self._running is not None or self._queue):
                raise QueueFull(f"the model is busy and {len(self._queue)} questions are already waiting; try again shortly", self._retry_after)
            ticket = object()
            self._queue.append(ticket)
            self._users.add(user_key)
            deadline = self._clock() + self.wait_seconds
            try:
                while not (self._running is None and self._queue[0] is ticket):
                    remaining = deadline - self._clock()
                    if remaining <= 0:
                        raise QueueTimeout(f"the model did not become free within {int(self.wait_seconds)} seconds; try again shortly", self._retry_after)
                    self._cond.wait(remaining)
                self._queue.popleft()
                self._running = ticket
                return ticket
            except BaseException:
                with contextlib.suppress(ValueError):
                    self._queue.remove(ticket)
                self._users.discard(user_key)
                self._cond.notify_all()
                raise

    def release(self, ticket: object, user_key: str) -> None:
        with self._cond:
            if self._running is ticket:
                self._running = None
            self._users.discard(user_key)
            self._cond.notify_all()

    def status(self) -> Dict[str, object]:
        with self._cond:
            return {"running": self._running is not None, "waiting": len(self._queue), "depth": self.depth, "wait_seconds": self.wait_seconds}


class WorkspaceBusy(Exception):
    """The workspace is already ingesting or deleting something. Refused at once instead of waiting, so a burst of uploads cannot hold every server thread."""

    status, code, retry_after = 429, "workspace_busy", 2


# --------------------------------------------------------------------------- the per-query deadline


_local = threading.local()


@contextlib.contextmanager
def query_deadline(seconds: float, clock: Callable[[], float] = time.monotonic):
    """Within the block, every model call made by THIS thread after the deadline is refused (see ``DeadlineProvider``)."""
    previous = getattr(_local, "deadline", None)
    _local.deadline = clock() + seconds
    _local.clock = clock
    try:
        yield
    finally:
        _local.deadline = previous


class DeadlineProvider:
    """Wraps a provider so that a query past its deadline cannot start another model call. Everything else is passed through."""

    def __init__(self, provider) -> None:
        self._provider = provider

    @property
    def config(self):
        return self._provider.config

    def complete(self, request):
        deadline = getattr(_local, "deadline", None)
        if deadline is not None and _local.clock() >= deadline:
            raise ProviderError("DEADLINE", "the question ran past its time limit; no further model calls are made for it")
        return self._provider.complete(request)

    def __getattr__(self, name):  # list_models and anything else the health check uses
        return getattr(self._provider, name)


# --------------------------------------------------------------------------- the runtime of one workspace


@dataclass(frozen=True)
class Snapshot:
    """An immutable view of one workspace's corpus: the index, its version, and the policies built over it."""

    index: Index
    version: str
    policies: dict


class WorkspaceRuntime:
    def __init__(self, workspace_id: str, store, provider=None, *, now: Callable[[], str], max_chunk_tokens: int = ingest.DEFAULT_CHUNK_TOKENS,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.workspace_id = ids.check_workspace_id(workspace_id)
        self.store, self.provider, self._now, self._max_tokens, self._clock = store, provider, now, max_chunk_tokens, clock
        self.write_lock = threading.RLock()   # ingest, delete and rebuild
        self.query_lock = threading.Lock()    # the cache and ledger of this workspace serve one query at a time
        self.snapshot: Optional[Snapshot] = None
        self.last_used = clock()
        if provider is not None:
            self.cache = cache_mod.ResponseCache()
            self.ledger = led.Ledger(led.PriceTable({provider.config.model_id: led.ModelPrice(0, 0)}))  # local inference: price 0
            self.client = providers.CachedClient(provider, self.cache, self.ledger)
            attributes = vocabulary.default_attributes()
            self.reader, self.analyser = roles.LLMReader(self.client, attributes), roles.LLMAnalyzer(self.client, attributes)
        self.rebuild()

    @property
    def corpus_version(self) -> str:
        snapshot = self.snapshot
        return snapshot.version if snapshot else "empty"

    def touch(self) -> None:
        self.last_used = self._clock()

    def rebuild(self) -> None:
        """Builds a fresh snapshot from this workspace's chunks and swaps it in with one assignment."""
        with self.write_lock:
            chunks = self.store.public_chunks(workspace_id=self.workspace_id)
            if not chunks:
                self.snapshot = None
                return
            index = Index(chunks)
            policies = llm_systems.build_policies(index, self.reader, self.analyser) if self.provider is not None else {}
            self.snapshot = Snapshot(index, index.index_hash, policies)

    @contextlib.contextmanager
    def _exclusive(self):
        if not self.write_lock.acquire(blocking=False):
            raise WorkspaceBusy("this workspace is still processing your previous change; try again in a moment")
        try:
            yield
        finally:
            self.write_lock.release()

    def ingest(self, document: dict, chunks: list) -> bool:
        with self._exclusive():
            created = self.store.add_document(document, chunks, workspace_id=self.workspace_id)
            if created:
                self.rebuild()
            return created

    def delete_document(self, doc_id: str, purge_history: bool) -> bool:
        with self._exclusive():
            deleted = self.store.delete_document(doc_id, workspace_id=self.workspace_id, purge_history=purge_history)
            if deleted:
                self.rebuild()
            return deleted


# --------------------------------------------------------------------------- the registry


class RuntimeRegistry:
    """Builds runtimes lazily (once per workspace, even under concurrent first requests) and drops those unused for ``idle_seconds``."""

    def __init__(self, factory: Callable[[str], WorkspaceRuntime], *, idle_seconds: float = 3600.0, clock: Callable[[], float] = time.monotonic,
                 validator: Optional[Callable[[list], set]] = None, validate_seconds: float = 10.0) -> None:
        self._factory, self._idle, self._clock = factory, idle_seconds, clock
        self._validator, self._validate_seconds, self._last_validate = validator, validate_seconds, clock()
        self._lock = threading.Lock()
        self._runtimes: Dict[str, WorkspaceRuntime] = {}
        self._building: Dict[str, threading.Lock] = {}
        self._last_sweep = clock()

    def get(self, workspace_id: str) -> WorkspaceRuntime:
        ids.check_workspace_id(workspace_id)
        self._validate()  # a workspace purged since the last check is dropped BEFORE it can be looked up
        with self._lock:
            runtime = self._runtimes.get(workspace_id)
            if runtime is not None:
                runtime.touch()  # BEFORE the sweep: the workspace being asked for is in use now, whatever its idle time was
            self._sweep()
            if runtime is not None:
                return runtime
            gate = self._building.setdefault(workspace_id, threading.Lock())
        with gate:  # single flight: concurrent first requests for one workspace wait for the one build
            with self._lock:
                runtime = self._runtimes.get(workspace_id)
            if runtime is None:
                runtime = self._factory(workspace_id)
                with self._lock:
                    self._runtimes[workspace_id] = runtime
                    self._building.pop(workspace_id, None)
            runtime.touch()
            return runtime

    def _validate(self) -> list:
        """Drops the runtime of every loaded workspace that no longer exists (an account purged by the admin tooling, which runs in another process). Checked at most every
        ``validate_seconds``, so a purged workspace's index leaves memory within that time of the next request; a database hiccup is ignored and retried."""
        if self._validator is None or self._clock() - self._last_validate < self._validate_seconds:
            return []
        self._last_validate = self._clock()
        with self._lock:
            loaded = list(self._runtimes)
        if not loaded:
            return []
        try:
            alive = set(self._validator(loaded))
        except Exception:  # noqa: BLE001  (never fail a request because the check could not run)
            return []
        gone = [w for w in loaded if w not in alive]
        with self._lock:
            for workspace_id in gone:
                self._runtimes.pop(workspace_id, None)
        return gone

    def evict(self, workspace_id: str) -> bool:
        with self._lock:
            return self._runtimes.pop(workspace_id, None) is not None

    def loaded(self) -> list:
        with self._lock:
            return sorted(self._runtimes)

    def _sweep(self) -> None:
        now = self._clock()
        if now - self._last_sweep < 60:
            return
        self._last_sweep = now
        for workspace_id, runtime in list(self._runtimes.items()):
            if now - runtime.last_used > self._idle and runtime.query_lock.acquire(blocking=False):  # never drop one that is answering
                try:
                    del self._runtimes[workspace_id]
                finally:
                    runtime.query_lock.release()
