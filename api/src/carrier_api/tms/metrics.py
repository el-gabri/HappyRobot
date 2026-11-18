"""Per-attempt TMS telemetry: cumulative totals and per-minute snapshots for Twin."""

import math
import statistics
from datetime import datetime
from typing import Literal

Outcome = Literal["ok", "timeout", "partial", "malformed", "server_error", "error"]

_COUNTER_FOR: dict[str, str] = {
    "ok": "ok",
    "timeout": "timeouts",
    "partial": "partials",
    "malformed": "malformed",
    "server_error": "server_errors",
    "error": "errors",
}
_COUNTERS = ("requests", "ok", "timeouts", "partials", "malformed", "server_errors", "errors")


def _empty() -> dict[str, int]:
    return dict.fromkeys(_COUNTERS, 0)


class TmsMetrics:
    def __init__(self) -> None:
        self._totals = _empty()
        self._window = _empty()
        self._latencies: list[float] = []

    def record(self, command: str, outcome: Outcome, latency_ms: float) -> None:
        for counters in (self._totals, self._window):
            counters["requests"] += 1
            counters[_COUNTER_FOR[outcome]] += 1
        if outcome == "ok":
            self._latencies.append(latency_ms)

    def totals(self) -> dict[str, int]:
        return dict(self._totals)

    def snapshot_and_reset(
        self, now: datetime, circuit_state: str, board_size: int, board_age_s: int | None
    ) -> dict:
        """One `tms_health` row for the window since the last snapshot."""
        latencies = sorted(self._latencies)
        p50 = int(statistics.median(latencies)) if latencies else 0
        p95 = int(latencies[math.ceil(0.95 * len(latencies)) - 1]) if latencies else 0
        row = {
            "ts": now,
            "requests": self._window["requests"],
            "ok": self._window["ok"],
            "timeouts": self._window["timeouts"],
            "partials": self._window["partials"],
            "malformed": self._window["malformed"],
            "server_errors": self._window["server_errors"],
            "p50_ms": p50,
            "p95_ms": p95,
            "circuit_state": circuit_state,
            "board_size": board_size,
            "board_age_s": board_age_s,
        }
        self._window = _empty()
        self._latencies = []
        return row
