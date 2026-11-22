"""The KPI report reads every page Twin serves and prints every KPI."""

import json
from datetime import UTC, datetime

import httpx
import pytest

from carrier_api.qa.kpis import Rows, compute
from carrier_api.qa.report import ReportError, amain, fetch_rows, render_markdown
from carrier_api.twin.client import TwinClient

BASE = "https://twin.test/api/v2"
KPI_NAMES = ["Booked-to-verified conversion", "Agreed vs posted %", "Headroom kept %", "After-hours share",
             "Average counter rounds", "OTP pass rate", "Ceiling violations", "OTP bypasses",
             "Bookings without FMCSA + OTP", "Transfers after a failed negotiation", "Time to first offer",
             "Average handle time", "Sentiment mix", "TMS fault absorption",
             "TMS faults absorbed vs reaching a caller", "Audit completeness"]


def sql_of(call) -> str:
    return json.loads(call.request.content)["sql"]


def pages(calls: list[int], truncated: bool | str = False):
    """Answer the calls queries with these page sizes in turn, the tms_health aggregate with one row,
    and every other query with nothing. truncated marks the calls pages as cut short by Twin: True marks
    every one, "full" only the full ones."""
    remaining = list(calls)

    def respond(request: httpx.Request) -> httpx.Response:
        sql = json.loads(request.content)["sql"].lower()
        if "from tms_health" in sql:
            return httpx.Response(200, json={"rows": [{"requests": 10, "faults": 2}]})
        if "from calls" in sql and "call_id in" not in sql and remaining:
            size = remaining.pop(0)
            rows = [{"call_id": f"c{len(remaining)}-{i}", "started_at": "2026-11-20 15:00:00", "environment": "production"}
                    for i in range(size)]
            flagged = truncated is True or (truncated == "full" and size == 500)
            return httpx.Response(200, json={"rows": rows, "truncated": flagged})
        return httpx.Response(200, json={"rows": []})

    return respond


@pytest.fixture
async def client():
    async with httpx.AsyncClient() as http:
        yield TwinClient(BASE, "key", http, environment="production")


async def test_fetch_reads_every_page(respx_mock, client):
    route = respx_mock.post(f"{BASE}/twin/sql").mock(side_effect=pages(calls=[500, 3]))
    rows = await fetch_rows(client, ["production"])
    assert len(rows.calls) == 503
    assert "offset 500" in sql_of(route.calls[1])
    assert rows.tms == {"requests": 10, "faults": 2}


async def test_a_short_page_twin_cut_short_is_an_error(respx_mock, client):
    # Final review: Twin flags an answer it cut short (for size, say) with "truncated". A short page looks
    # like the last one, so every count after it would be quietly wrong. Carrier Desk refuses such an
    # answer (app/src/lib/desk/twin.ts); the report does too.
    respx_mock.post(f"{BASE}/twin/sql").mock(side_effect=pages(calls=[3], truncated=True))
    with pytest.raises(ReportError):
        await fetch_rows(client, ["production"])


async def test_a_full_page_flagged_truncated_still_pages_on(respx_mock, client):
    # A full page may be flagged for hitting the row cap; the next page is read either way.
    respx_mock.post(f"{BASE}/twin/sql").mock(side_effect=pages(calls=[500, 500, 3], truncated="full"))
    rows = await fetch_rows(client, ["production"])
    assert len(rows.calls) == 1003


async def test_fetch_rejects_unknown_environment(respx_mock, client):
    route = respx_mock.post(f"{BASE}/twin/sql")
    with pytest.raises(ValueError):
        await fetch_rows(client, ["prod'; drop table calls"])
    assert not route.called


async def test_cli_writes_the_report_and_prints_only_what_a_windows_console_can_show(monkeypatch, tmp_path, capsys):
    # Dry run 2026-11-21: printing the Markdown ("≥", "—") crashed on a cp1252 console after the file was written.
    async def no_rows(client, environments):
        return Rows([], [], [], [], [])

    monkeypatch.setattr("carrier_api.qa.report.fetch_rows", no_rows)
    for name in ("FMCSA_WEB_KEY", "HAPPYROBOT_API_KEY", "OTP_SECRET", "TMS_TOKEN"):
        monkeypatch.setenv(name, "dummy")
    out = tmp_path / "kpi-report.md"
    assert await amain(["--out", str(out)]) == 0
    assert "| KPI | Value | Target |" in out.read_text(encoding="utf-8")
    capsys.readouterr().out.encode("cp1252")


def test_render_prints_dash_for_none_and_every_kpi():
    text = render_markdown(compute(Rows([], [], [], [], [])), ["production"], datetime(2026, 11, 20, tzinfo=UTC))
    assert "—" in text and all(name in text for name in KPI_NAMES)
