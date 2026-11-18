"""Shared test doubles."""

from datetime import UTC, datetime, timedelta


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
