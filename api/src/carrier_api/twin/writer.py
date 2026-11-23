"""Ordered, retrying write path to Twin.

One consumer applies writes in the order they were queued, so a row's insert
always lands before its updates. Calls never wait on Twin except for the few
critical writes (agreement, booking, handoff), which wait up to 1.5 s without
overtaking older queued writes, and otherwise stay queued in order.
"""

import asyncio
import logging
from collections import deque
from dataclasses import dataclass
from typing import Literal

from carrier_api.clock import Clock
from carrier_api.twin.client import TwinClient, TwinError
from carrier_api.twin.columns import TABLES

log = logging.getLogger(__name__)

PERMANENT_RETRIES = 3


@dataclass
class _Op:
    kind: Literal["insert", "update"]
    table: str
    values: dict | None = None
    pk: dict | None = None
    updates: dict | None = None
    # Set for a critical write waiting its turn behind older queued writes: True once applied.
    applied: asyncio.Future | None = None


def _check_columns(table: str, *column_sets: dict | None) -> None:
    if table not in TABLES:
        raise ValueError(f"unknown Twin table {table!r}")
    allowed = set(TABLES[table])
    for columns in column_sets:
        unknown = set(columns or {}) - allowed
        if unknown:
            raise ValueError(f"unknown columns for {table}: {sorted(unknown)}")


def _is_permanent(error: TwinError) -> bool:
    return 400 <= error.status < 500 and error.status not in (408, 429)


class TwinWriter:
    def __init__(
        self,
        client: TwinClient,
        clock: Clock,
        *,
        max_queue: int = 10000,
        backoff_s: tuple[float, ...] = (1, 2, 5, 10, 30),
    ) -> None:
        self._client = client
        self._clock = clock
        self._max_queue = max_queue
        self._backoff = backoff_s
        self._queue: deque[_Op] = deque()
        self._dropped = 0
        self._wakeup = asyncio.Event()

    # --- producers ----------------------------------------------------------
    def enqueue_insert(self, table: str, values: dict) -> None:
        _check_columns(table, values)
        self._push(_Op("insert", table, values=values))

    def enqueue_update(self, table: str, pk: dict, updates: dict) -> None:
        _check_columns(table, pk, updates)
        self._push(_Op("update", table, pk=pk, updates=updates))

    async def write_now(
        self,
        kind: Literal["insert", "update"],
        table: str,
        values: dict | None = None,
        pk: dict | None = None,
        updates: dict | None = None,
        timeout_s: float = 1.5,
    ) -> bool:
        """Write within timeout_s, keeping queue order. True once applied; False if it is still queued.

        When older writes are queued, this one waits its turn instead of overtaking them,
        so a newer value never lands before an older one (or a row's update before its insert).
        """
        _check_columns(table, values, pk, updates)
        op = _Op(kind, table, values=values, pk=pk, updates=updates)
        if self._queue:
            op.applied = asyncio.get_running_loop().create_future()
            self._push(op)
            try:
                return await asyncio.wait_for(asyncio.shield(op.applied), timeout=timeout_s)
            except TimeoutError:
                log.warning("critical Twin write to %s still queued after %.1fs", table, timeout_s)
                return False
        try:
            await asyncio.wait_for(self._apply(op), timeout=timeout_s)
            return True
        except (TwinError, TimeoutError) as exc:
            log.warning("critical Twin write to %s deferred to queue: %s", table, exc)
            self._push(op)
            return False

    def _push(self, op: _Op) -> None:
        if len(self._queue) >= self._max_queue:
            dropped = self._queue.popleft()
            self._dropped += 1
            log.error("Twin write queue full; dropped oldest write to %s", dropped.table)
        self._queue.append(op)
        self._wakeup.set()

    # --- consumer -------------------------------------------------------------
    async def _apply(self, op: _Op) -> None:
        if op.kind == "insert":
            await self._client.insert(op.table, op.values or {})
        else:
            await self._client.update(op.table, op.pk or {}, op.updates or {})

    async def run(self) -> None:
        while True:
            if not self._queue:
                self._wakeup.clear()
                await self._wakeup.wait()
                continue
            op = self._queue[0]
            attempt = 0
            applied = False
            while True:
                try:
                    await self._apply(op)
                    applied = True
                    break
                except TwinError as exc:
                    if _is_permanent(exc) and attempt >= PERMANENT_RETRIES - 1:
                        self._dropped += 1
                        log.error("dropping Twin write to %s after %d attempts: %s", op.table, attempt + 1, exc)
                        break
                    delay = self._backoff[min(attempt, len(self._backoff) - 1)]
                    attempt += 1
                    await asyncio.sleep(delay)
                except Exception:  # never let the writer die
                    log.exception("unexpected error writing to Twin %s", op.table)
                    await asyncio.sleep(self._backoff[0])
            if op.applied is not None and not op.applied.done():
                op.applied.set_result(applied)
            if self._queue and self._queue[0] is op:
                self._queue.popleft()

    async def drain(self, timeout_s: float) -> bool:
        """Wait (while run() is consuming) until the queue is empty. True if drained."""
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout_s
        while self._queue and loop.time() < end:
            await asyncio.sleep(0.01)
        return not self._queue

    def queue_depth(self) -> int:
        return len(self._queue)

    def dropped(self) -> int:
        return self._dropped
