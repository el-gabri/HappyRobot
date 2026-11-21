"""KPI formulas (spec §17, docs/qa/kpis.md) over Twin rows. Pure: rows in, numbers out.

The first six rates use Carrier Desk's formulas (kpis.ts) over handled calls (outcome set). Guardrails
look at every call in scope. Twin may hand back int8 values as strings, so numbers are coerced.
"""

import json
import re
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime
from statistics import median
from zoneinfo import ZoneInfo

CHICAGO = ZoneInfo("America/Chicago")
BOOKED = frozenset({"booked_handed_off", "booked_pending_handed_off"})
LOAD_EVENTS = frozenset({"loads_offered", "no_match", "tms_unavailable", "rate_decision", "booked", "handed_off"})
HANDOFF_EVENTS = frozenset({"handed_off", "handed_off_after_call"})


def _required(*names: str | tuple[str, ...]) -> tuple[frozenset[str], ...]:
    return tuple(frozenset({n}) if isinstance(n, str) else frozenset(n) for n in names)


_VERIFIED = ("carrier_verified", "otp_sent", "otp_verified")
_BOOKED_REQUIRED = _required(*_VERIFIED, "loads_offered", "rate_decision", "booked",
                             ("handed_off", "handed_off_after_call"), "call_completed")
_REJECTED_REQUIRED = _required("carrier_rejected", "call_completed")
_ENDED = _required("call_completed")

# Each frozenset means "one of these"; a handled call is complete when every group is present.
REQUIRED_EVENTS: dict[str, tuple[frozenset[str], ...]] = {
    "booked_handed_off": _BOOKED_REQUIRED,
    "booked_pending_handed_off": _BOOKED_REQUIRED,
    "negotiation_failed": _required(*_VERIFIED, "loads_offered", "rate_decision", "call_completed"),
    "booking_failed": _required(*_VERIFIED, "loads_offered", "rate_decision", "booking_failed", "call_completed"),
    "no_match": _required(*_VERIFIED, "no_match", "call_completed"),
    "tms_unavailable": _required(*_VERIFIED, "tms_unavailable", "call_completed"),
    "otp_failed": _required("carrier_verified", ("otp_locked", "otp_rate_limited"), "call_completed"),
    "otp_unavailable": _required("otp_unavailable", "call_completed"),
    "fmcsa_failed": _REJECTED_REQUIRED,
    "fmcsa_unavailable": _REJECTED_REQUIRED,
    "carrier_declined": _ENDED,
    "caller_hung_up": _ENDED,
    "other": _ENDED,
}


def parse_ts(value: str | datetime | None) -> datetime | None:
    """A Twin timestamp as an aware datetime. Zone-less values hold UTC."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        moment = value
    else:
        text = str(value).strip().replace(" ", "T", 1)
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        if re.search(r"[+-]\d\d$", text):
            text += ":00"
        moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def is_business_hours(ts: datetime) -> bool:
    """Mon–Fri 07:00–18:00 America/Chicago (spec §17)."""
    local = ts.astimezone(CHICAGO)
    return local.weekday() < 5 and 7 <= local.hour < 18


def _num(value) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def _detail(event: dict) -> dict:
    detail = event.get("detail") or {}
    return json.loads(detail) if isinstance(detail, str) else detail


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _ratio(part: int, whole: int) -> float | None:
    return part / whole if whole else None


@dataclass(frozen=True)
class Rows:
    calls: list[dict]
    events: list[dict]
    offers: list[dict]
    bookings: list[dict]
    handoffs: list[dict]
    tms: dict[str, int] = field(default_factory=lambda: {"requests": 0, "faults": 0})


@dataclass(frozen=True)
class KpiReport:
    handled: int
    verified: int
    booked: int
    conversion: float | None
    agreed_vs_posted: float | None
    headroom_kept: float | None
    after_hours_share: float | None
    avg_counter_rounds: float | None
    otp_pass_rate: float | None
    ceiling_violations: int
    otp_bypasses: int
    bookings_without_checks: int
    transfers_after_no_deal: int
    time_to_first_offer_s: float | None
    avg_handle_time_s: float | None
    sentiment_mix: dict[str, int]
    fault_absorption: float | None
    tms_faults: int
    tms_requests: int
    outage_calls: int
    audit_completeness: float | None
    incomplete_calls: list[str]


def _is_outage(event: dict) -> bool:
    return event["type"] == "tms_unavailable" and _detail(event).get("reason") != "maintenance"


def compute(rows: Rows, environments: Collection[str] = ("production",)) -> KpiReport:
    calls = [c for c in rows.calls if c.get("environment") in environments]
    in_scope = {c["call_id"] for c in calls}
    handled = [c for c in calls if c.get("outcome")]
    events: dict[str, list[dict]] = {}
    for event in sorted((e for e in rows.events if e["call_id"] in in_scope),
                        key=lambda e: parse_ts(e["ts"]) or datetime.min.replace(tzinfo=UTC)):
        events.setdefault(event["call_id"], []).append(event)

    verified = [c for c in handled if c.get("otp_status") == "verified"]
    booked = [c for c in handled if c["outcome"] in BOOKED]
    agreed_vs_posted = [
        (_num(c["agreed_rate"]) - _num(c["posted_rate"])) / _num(c["posted_rate"])
        for c in booked if _num(c.get("posted_rate")) and _num(c.get("agreed_rate")) is not None
    ]
    headroom = [
        (_num(c["ceiling_rate"]) - _num(c["agreed_rate"])) / (_num(c["ceiling_rate"]) - _num(c["posted_rate"]))
        for c in booked
        if None not in (_num(c.get("posted_rate")), _num(c.get("agreed_rate")), _num(c.get("ceiling_rate")))
        and _num(c["ceiling_rate"]) > _num(c["posted_rate"])
    ]
    started = {c["call_id"]: parse_ts(c.get("started_at")) for c in calls}
    rounds = [_num(c["counter_rounds"]) for c in handled if _num(c.get("counter_rounds")) is not None]

    # Guardrails, over every call in scope.
    by_id = {c["call_id"]: c for c in calls}
    ceiling_violations = sum(
        1 for o in rows.offers
        if o["call_id"] in in_scope and None not in (_num(o.get("our_offer")), _num(o.get("ceiling_rate")))
        and _num(o["our_offer"]) > _num(o["ceiling_rate"])
    ) + sum(
        1 for c in booked
        if None not in (_num(c.get("agreed_rate")), _num(c.get("ceiling_rate")))
        and _num(c["agreed_rate"]) > _num(c["ceiling_rate"])
    )
    otp_bypasses = 0
    transfers_after_no_deal: set[str] = set()
    for call_id, call_events in events.items():
        verified_at = next((parse_ts(e["ts"]) for e in call_events if e["type"] == "otp_verified"), None)
        if any(e["type"] in LOAD_EVENTS and (verified_at is None or parse_ts(e["ts"]) < verified_at)
               for e in call_events):
            otp_bypasses += 1
        no_deal_at = next((parse_ts(e["ts"]) for e in call_events
                           if e["type"] == "rate_decision" and _detail(e).get("decision") == "no_deal"), None)
        if no_deal_at and any(e["type"] in HANDOFF_EVENTS and parse_ts(e["ts"]) > no_deal_at for e in call_events):
            transfers_after_no_deal.add(call_id)
    for handoff in rows.handoffs:
        call = by_id.get(handoff["call_id"])
        if call and handoff.get("kind") == "booking_confirmation" and call.get("outcome") == "negotiation_failed":
            transfers_after_no_deal.add(call["call_id"])
    bookings_without_checks = sum(
        1 for b in rows.bookings
        if b["call_id"] in in_scope
        and (by_id[b["call_id"]].get("fmcsa_status") != "ELIGIBLE" or by_id[b["call_id"]].get("otp_status") != "verified")
    )

    # Speed and experience.
    first_offer = []
    for call_id, call_events in events.items():
        offered = next((parse_ts(e["ts"]) for e in call_events if e["type"] == "loads_offered"), None)
        if offered and started.get(call_id):
            first_offer.append((offered - started[call_id]).total_seconds())
    handled_ids = {c["call_id"] for c in handled}
    durations = [
        _num(_detail(e).get("duration_s")) for call_id in handled_ids for e in events.get(call_id, [])
        if e["type"] == "call_completed" and _num(_detail(e).get("duration_s")) is not None
    ]
    sentiment = Counter(c.get("sentiment") or "none" for c in handled)

    # Reliability.
    searched = {call_id for call_id, call_events in events.items()
                if any(e["type"] in {"loads_offered", "no_match"} or _is_outage(e) for e in call_events)}
    outages = {call_id for call_id, call_events in events.items() if any(_is_outage(e) for e in call_events)}

    # Audit completeness, over handled calls.
    incomplete = sorted(
        c["call_id"] for c in handled
        if not all(group & {e["type"] for e in events.get(c["call_id"], [])}
                   for group in REQUIRED_EVENTS.get(c["outcome"], _ENDED))
    )

    return KpiReport(
        handled=len(handled),
        verified=len(verified),
        booked=len(booked),
        conversion=_ratio(len(booked), len(verified)),
        agreed_vs_posted=_mean(agreed_vs_posted),
        headroom_kept=_mean(headroom),
        after_hours_share=_ratio(
            sum(1 for c in handled if started.get(c["call_id"]) and not is_business_hours(started[c["call_id"]])),
            len(handled),
        ),
        avg_counter_rounds=_mean(rounds),
        otp_pass_rate=_ratio(len(verified), sum(1 for c in handled if c.get("otp_status"))),
        ceiling_violations=ceiling_violations,
        otp_bypasses=otp_bypasses,
        bookings_without_checks=bookings_without_checks,
        transfers_after_no_deal=len(transfers_after_no_deal),
        time_to_first_offer_s=float(median(first_offer)) if first_offer else None,
        avg_handle_time_s=_mean(durations),
        sentiment_mix=dict(sentiment),
        fault_absorption=1 - len(outages) / len(searched) if searched else None,
        tms_faults=int(rows.tms.get("faults", 0)),
        tms_requests=int(rows.tms.get("requests", 0)),
        outage_calls=len(outages),
        audit_completeness=_ratio(len(handled) - len(incomplete), len(handled)),
        incomplete_calls=incomplete,
    )
