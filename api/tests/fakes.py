"""Shared test doubles."""

from datetime import UTC, datetime, timedelta

from carrier_api.twin.writer import _check_columns


class RecordingWriter:
    """Stands in for TwinWriter: same column validation, records instead of sending."""

    def __init__(self) -> None:
        self.ops: list[tuple] = []
        self.critical: list[tuple] = []

    def enqueue_insert(self, table: str, values: dict) -> None:
        _check_columns(table, values)
        self.ops.append(("insert", table, values))

    def enqueue_update(self, table: str, pk: dict, updates: dict) -> None:
        _check_columns(table, pk, updates)
        self.ops.append(("update", table, pk, updates))

    async def write_now(self, kind, table, values=None, pk=None, updates=None, timeout_s=1.5) -> bool:
        _check_columns(table, values, pk, updates)
        self.critical.append((kind, table, values if kind == "insert" else (pk, updates)))
        return True

    def rows(self, table: str, kind: str = "insert") -> list[dict]:
        """Every row inserted (or update dict applied) to a table, queued or critical."""
        out = [op[2] if kind == "insert" else op[3] for op in self.ops if op[0] == kind and op[1] == table]
        out += [op[2] if kind == "insert" else op[2][1] for op in self.critical if op[0] == kind and op[1] == table]
        return out


class FakeClock:
    """A controllable Clock: time only moves when a test calls advance()."""

    def __init__(self, start: datetime = datetime(2026, 11, 18, 15, 0, tzinfo=UTC)) -> None:
        self._start = start
        self._elapsed = 0.0

    def now(self) -> datetime:
        return self._start + timedelta(seconds=self._elapsed)

    def monotonic(self) -> float:
        return self._elapsed

    def advance(self, seconds: float) -> None:
        self._elapsed += seconds
