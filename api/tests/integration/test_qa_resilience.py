"""The resilience run drives the real adapter against a TMS and reports raw faults against answered operations."""

import json
from datetime import datetime

import pytest

from carrier_api.clock import SystemClock
from carrier_api.qa.resilience import amain, run_resilience
from carrier_api.tms.circuit import CircuitBreaker
from carrier_api.tms.client import TmsClient
from carrier_api.tms.metrics import TmsMetrics
from carrier_api.tms.models import CHICAGO
from fake_tms.server import FakeTms, FaultPlan, load_default_board


def client_for(fake: FakeTms, **kw) -> TmsClient:
    return TmsClient(
        "127.0.0.1", fake.port, "test-token", metrics=TmsMetrics(), circuit=CircuitBreaker(SystemClock()), **kw
    )


@pytest.mark.faults(["partial", "ok", "malformed", "ok"])
async def test_counts_operations_and_attempt_faults(fake_tms):
    report = await run_resilience(client_for(fake_tms), operations=2, pause_s=0)
    assert (report.operations, report.answered, report.attempts) == (2, 2, 4)
    assert report.faults["partials"] == 1 and report.faults["malformed"] == 1
    assert report.raw_fault_rate == 0.5 and report.success_rate == 1.0


async def test_run_never_books():
    fake = FakeTms(load_default_board(), token="test-token", faults=FaultPlan.random(0.2, seed=7),
                   now=datetime(2026, 11, 18, 9, 0, tzinfo=CHICAGO), hang_seconds=0.2, delayed_close_seconds=0.2)
    await fake.start()
    try:
        report = await run_resilience(client_for(fake, attempt_timeout_s=0.1), operations=30, pause_s=0)
    finally:
        await fake.stop()
    commands = {tok for r in fake.requests for tok in r.split("|") if tok.startswith("CMD:")}
    assert commands == {"CMD:LOAD_QUERY", "CMD:LOAD_GET"} and report.operations == 30


@pytest.mark.faults(["hang"] * 12)
async def test_failed_operation_is_counted_not_raised(fake_tms):
    report = await run_resilience(client_for(fake_tms, attempt_timeout_s=0.05), operations=1, pause_s=0,
                                  query_deadline_s=0.3)
    assert (report.answered, report.failed, report.failures) == (0, 1, {"TmsUnavailable": 1})


async def test_cli_writes_json_and_never_prints_the_token(fake_tms, monkeypatch, tmp_path, capsys):
    for name, value in {"TMS_HOST": "127.0.0.1", "TMS_PORT": str(fake_tms.port), "TMS_TOKEN": "test-token",
                        "FMCSA_WEB_KEY": "dummy", "HAPPYROBOT_API_KEY": "dummy", "OTP_SECRET": "dummy"}.items():
        monkeypatch.setenv(name, value)
    out = tmp_path / "r.json"
    assert await amain(["--operations", "4", "--out", str(out), "--pause", "0"]) == 0
    written = out.read_text(encoding="utf-8")
    assert "test-token" not in capsys.readouterr().out + written
    assert json.loads(written)["operations"] == 4
