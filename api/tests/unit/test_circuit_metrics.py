from datetime import UTC, datetime

from carrier_api.tms.circuit import CircuitBreaker
from carrier_api.tms.metrics import TmsMetrics
from tests.fakes import FakeClock


def test_circuit_opens_after_six_failures_and_half_opens_after_20s():
    clock = FakeClock()
    breaker = CircuitBreaker(clock)
    for _ in range(5):
        breaker.record_failure()
    assert breaker.state == "closed"
    breaker.record_failure()
    assert breaker.state == "open"
    assert breaker.allow() is False
    clock.advance(20)
    assert breaker.state == "half_open"
    assert breaker.allow() is True
    assert breaker.allow() is False  # only one trial at a time
    breaker.record_failure()
    assert breaker.state == "open"


def test_half_open_success_closes():
    clock = FakeClock()
    breaker = CircuitBreaker(clock)
    for _ in range(6):
        breaker.record_failure()
    clock.advance(20)
    assert breaker.allow() is True
    breaker.record_success()
    assert breaker.state == "closed"
    assert breaker.allow() is True


def test_abandoned_half_open_trial_frees_its_slot():
    clock = FakeClock()
    circuit = CircuitBreaker(clock, failure_threshold=1, open_seconds=20.0)
    circuit.record_failure()
    clock.advance(21)
    assert circuit.allow() is True
    assert circuit.allow() is False
    circuit.release_trial()  # the probe was cancelled before it could record anything
    assert circuit.allow() is True


def test_circuit_success_resets_failure_count():
    breaker = CircuitBreaker(FakeClock())
    for _ in range(5):
        breaker.record_failure()
    breaker.record_success()
    for _ in range(5):
        breaker.record_failure()
    assert breaker.state == "closed"
    breaker.record_failure()
    assert breaker.state == "open"


def test_force_open_overrides():
    breaker = CircuitBreaker(FakeClock())
    breaker.force_open("maintenance")
    assert breaker.state == "forced_open"
    assert breaker.forced_reason == "maintenance"
    assert breaker.allow() is False
    breaker.clear_force()
    assert breaker.forced_reason is None
    assert breaker.state == "closed"
    assert breaker.allow() is True


def test_metrics_snapshot_percentiles_and_reset():
    metrics = TmsMetrics()
    for ms in range(1, 101):
        metrics.record("LOAD_QUERY", "ok", float(ms))
    metrics.record("LOAD_QUERY", "timeout", 3500.0)
    metrics.record("LOAD_GET", "partial", 10.0)
    metrics.record("LOAD_GET", "malformed", 10.0)
    metrics.record("LOAD_GET", "server_error", 10.0)
    metrics.record("LOAD_GET", "error", 10.0)
    now = datetime(2026, 11, 18, 15, 0, tzinfo=UTC)

    snap = metrics.snapshot_and_reset(now, "closed", 49, 12)

    assert set(snap) == {
        "ts", "requests", "ok", "timeouts", "partials", "malformed", "server_errors",
        "p50_ms", "p95_ms", "circuit_state", "board_size", "board_age_s",
    }
    assert snap["requests"] == 105
    assert snap["ok"] == 100
    assert (snap["timeouts"], snap["partials"], snap["malformed"], snap["server_errors"]) == (1, 1, 1, 1)
    assert snap["ts"] == now
    assert snap["circuit_state"] == "closed"
    assert (snap["board_size"], snap["board_age_s"]) == (49, 12)
    # percentiles over successful attempts only
    assert snap["p50_ms"] == 50
    assert snap["p95_ms"] == 95

    second = metrics.snapshot_and_reset(now, "closed", 49, None)
    assert second["requests"] == 0
    assert second["p50_ms"] == 0 and second["p95_ms"] == 0
    assert metrics.totals()["requests"] == 105
    assert metrics.totals()["errors"] == 1
