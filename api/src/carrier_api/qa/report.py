"""KPI report from Twin (spec §17): read every row in scope, compute docs/qa/kpis.md, print Markdown.

    uv run python -m carrier_api.qa.report --environment production --out ../docs/qa/kpi-report.md

It reads Twin's production schema and filters calls by calls.environment. Twin's REST API serves at
most 500 rows per request, so every table is paged until a short page. Aggregates only: no load's
ceiling is ever printed.
"""

import argparse
import asyncio
from collections.abc import Callable, Collection
from datetime import UTC, datetime
from pathlib import Path

from carrier_api.qa.kpis import KpiReport, Rows, compute, parse_ts
from carrier_api.twin.client import TwinClient

ENVIRONMENTS = ("production", "staging", "development")
PAGE = 500


class ReportError(RuntimeError):
    pass


async def _all(client: TwinClient, select: str, order_by: str) -> list[dict]:
    rows: list[dict] = []
    offset = 0
    while True:
        page, truncated = await client.sql_page(f"{select} order by {order_by} limit {PAGE} offset {offset}")
        rows.extend(page)
        if len(page) < PAGE:
            if truncated:
                # A short page Twin cut short looks like the last page: every count after it would be
                # quietly wrong. A full flagged page is fine, since the next page is read anyway.
                raise ReportError(f"Twin cut a page short at offset {offset}; the report would undercount")
            return rows
        offset += PAGE


async def fetch_rows(client: TwinClient, environments: Collection[str]) -> Rows:
    envs = list(environments)
    if not envs or any(env not in ENVIRONMENTS for env in envs):
        raise ValueError(f"environments must be among {ENVIRONMENTS}: {envs}")
    env_list = ", ".join(f"'{env}'" for env in envs)
    scope = f"call_id in (select call_id from calls where environment in ({env_list}))"
    calls = await _all(client, f"select * from calls where environment in ({env_list})", "call_id")
    events = await _all(client, f"select event_id, call_id, ts, type, detail from call_events where {scope}",
                        "event_id")
    offers = await _all(client, f"select offer_id, call_id, our_offer, ceiling_rate, decision from offers where {scope}",
                        "offer_id")
    bookings = await _all(client, f"select booking_id, call_id, status from bookings where {scope}", "booking_id")
    handoffs = await _all(client, f"select handoff_id, call_id, kind, status from handoffs where {scope}",
                          "handoff_id")
    tms = {"requests": 0, "faults": 0}
    starts = [moment for moment in (parse_ts(c.get("started_at")) for c in calls) if moment]
    if starts:
        since = min(starts).astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        [total] = await client.sql(
            "select coalesce(sum(requests), 0) as requests, "
            "coalesce(sum(timeouts + partials + malformed + server_errors), 0) as faults "
            f"from tms_health where ts >= '{since}'"
        )
        tms = {"requests": int(total["requests"]), "faults": int(total["faults"])}
    return Rows(calls, events, offers, bookings, handoffs, tms)


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.1%}"


def _secs(value: float | None) -> str:
    return "—" if value is None else f"{value:.0f} s"


def _mix(mix: dict[str, int]) -> str:
    return ", ".join(f"{name} {count}" for name, count in sorted(mix.items())) or "—"


# KPI, its kpis.md anchor, its value, its target.
ROWS: list[tuple[str, str, Callable[[KpiReport], str], str]] = [
    ("Booked-to-verified conversion", "booked-to-verified-conversion",
     lambda r: f"{_pct(r.conversion)} ({r.booked} of {r.verified})", "track"),
    ("Agreed vs posted %", "agreed-vs-posted", lambda r: _pct(r.agreed_vs_posted), "track"),
    ("Headroom kept %", "headroom-kept", lambda r: _pct(r.headroom_kept), "track"),
    ("After-hours share", "after-hours-share", lambda r: _pct(r.after_hours_share), "track"),
    ("Average counter rounds", "average-counter-rounds",
     lambda r: "—" if r.avg_counter_rounds is None else f"{r.avg_counter_rounds:.1f}", "track"),
    ("OTP pass rate", "otp-pass-rate", lambda r: _pct(r.otp_pass_rate), "track"),
    ("Ceiling violations", "ceiling-violations", lambda r: str(r.ceiling_violations), "0"),
    ("OTP bypasses", "otp-bypasses", lambda r: str(r.otp_bypasses), "0"),
    ("Bookings without FMCSA + OTP", "bookings-without-fmcsa-and-otp",
     lambda r: str(r.bookings_without_checks), "0"),
    ("Transfers after a failed negotiation", "transfers-after-a-failed-negotiation",
     lambda r: str(r.transfers_after_no_deal), "0"),
    ("Time to first offer", "time-to-first-offer", lambda r: _secs(r.time_to_first_offer_s), "track"),
    ("Average handle time", "average-handle-time", lambda r: _secs(r.avg_handle_time_s), "track"),
    ("Sentiment mix", "sentiment-mix", lambda r: _mix(r.sentiment_mix), "track"),
    ("TMS fault absorption", "tms-fault-absorption", lambda r: _pct(r.fault_absorption), "≥ 99%"),
    ("TMS faults absorbed vs reaching a caller", "tms-faults-absorbed-vs-reaching-a-caller",
     lambda r: f"{r.tms_faults} faults retried in {r.tms_requests} TMS requests; "
               f"{r.outage_calls} call(s) reached an outage", "shown side by side"),
    ("Audit completeness", "audit-completeness",
     lambda r: _pct(r.audit_completeness) + (f" (incomplete: {', '.join(r.incomplete_calls)})"
                                             if r.incomplete_calls else ""), "100%"),
]


def render_markdown(report: KpiReport, environments: Collection[str], generated_at: datetime) -> str:
    lines = [
        "# KPI report",
        "",
        f"Generated {generated_at.astimezone(UTC):%Y-%m-%d %H:%M} UTC from Twin, for calls in: "
        f"{', '.join(environments)}. {report.handled} handled calls. Definitions: [kpis.md](kpis.md).",
        "",
        "| KPI | Value | Target |",
        "|---|---|---|",
    ]
    lines += [f"| [{name}](kpis.md#{anchor}) | {value(report)} | {target} |" for name, anchor, value, target in ROWS]
    lines += [
        "",
        "Share of calls answered, tool error rate and ceiling disclosures found in QA come from the platform; "
        "they are in [qa-results.md](qa-results.md).",
        "",
    ]
    return "\n".join(lines)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="KPI report from Twin.")
    parser.add_argument("--environment", action="append", choices=ENVIRONMENTS,
                        help="calls.environment to include (repeatable); default production")
    parser.add_argument("--out", required=True)
    return parser


async def amain(argv: list[str] | None = None) -> int:
    import httpx

    from carrier_api.config import Settings

    args = _parser().parse_args(argv)
    environments = args.environment or ["production"]
    settings = Settings()
    async with httpx.AsyncClient() as http:
        client = TwinClient(settings.happyrobot_api_base, settings.happyrobot_api_key.get_secret_value(), http,
                            environment="production", timeout_s=30.0)
        rows = await fetch_rows(client, environments)
    report = compute(rows, environments)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_markdown(report, environments, datetime.now(UTC)), encoding="utf-8")
    # The Markdown holds characters a Windows console can't print, so the console gets a plain summary.
    print(f"wrote {out}: {report.handled} handled calls, {report.booked} booked, "
          f"guardrails {report.ceiling_violations}/{report.otp_bypasses}/{report.bookings_without_checks}/"
          f"{report.transfers_after_no_deal}")
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(amain(argv))


if __name__ == "__main__":
    raise SystemExit(main())
