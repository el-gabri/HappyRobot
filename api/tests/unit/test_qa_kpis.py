"""KPI formulas (docs/qa/kpis.md) over hand-built Twin rows. Expected values are worked out by hand."""

import pytest

from carrier_api.qa.kpis import Rows, compute, is_business_hours, parse_ts

T = "2026-11-20T15:30:00Z"
BOOKED_EVENTS = ["carrier_verified", "otp_sent", "otp_verified", "loads_offered", "rate_decision", "booked",
                 "handed_off", "call_completed"]


def call(id, env="production", outcome=None, otp="verified", fmcsa="ELIGIBLE", posted=None, agreed=None,
         ceiling=None, started="2026-11-20T15:00:00Z", sentiment=None, counter_rounds=None):
    return {"call_id": id, "environment": env, "outcome": outcome, "otp_status": otp, "fmcsa_status": fmcsa,
            "posted_rate": posted, "agreed_rate": agreed, "ceiling_rate": ceiling, "started_at": started,
            "sentiment": sentiment, "counter_rounds": counter_rounds}


def event(call_id, type, ts, **detail):
    return {"call_id": call_id, "type": type, "ts": ts, "detail": detail}


def offer(call_id, our_offer, ceiling):
    return {"call_id": call_id, "our_offer": our_offer, "ceiling_rate": ceiling}


def booking(call_id):
    return {"call_id": call_id}


def rows(calls=(), events=(), offers=(), bookings=(), handoffs=(), tms=None) -> Rows:
    return Rows(list(calls), list(events), list(offers), list(bookings), list(handoffs),
                tms or {"requests": 0, "faults": 0})


def clean_booked_call_rows() -> Rows:
    stamps = [f"2026-11-20T15:0{i}:00Z" for i in range(len(BOOKED_EVENTS))]
    return rows(calls=[call("c1", outcome="booked_handed_off", posted=2000, agreed=2100, ceiling=2400)],
                events=[event("c1", kind, ts) for kind, ts in zip(BOOKED_EVENTS, stamps)],
                offers=[offer("c1", our_offer=2100, ceiling=2400)], bookings=[booking("c1")])


def test_formulas_match_the_app():
    r = compute(rows(calls=[call("c1", outcome="booked_handed_off", posted=2000, agreed=2100, ceiling=2400),
                            call("c2", outcome="negotiation_failed")]))
    assert (r.conversion, r.agreed_vs_posted, r.headroom_kept) == (0.5, 0.05, 0.75)


def test_empty_rows_give_none_not_zero():
    assert compute(rows()).conversion is None and compute(rows()).fault_absorption is None


def test_headroom_skips_ceiling_at_or_below_posted():
    r = compute(rows(calls=[call("a", outcome="booked_handed_off", posted=2000, agreed=2000, ceiling=2000),
                            call("b", outcome="booked_handed_off", posted=2000, agreed=2100, ceiling=2400)]))
    assert r.headroom_kept == 0.75


def test_development_calls_excluded_by_default():
    data = rows(calls=[call("p", outcome="booked_handed_off"),
                       call("d", env="development", outcome="booked_handed_off")])
    assert compute(data).booked == 1 and compute(data, ("production", "development")).booked == 2


@pytest.mark.parametrize("utc,expected", [("2026-11-20T12:59:00Z", False), ("2026-11-20T13:00:00Z", True),
                                          ("2026-11-20T23:59:00Z", True), ("2026-11-21T00:00:00Z", False),
                                          ("2026-11-21T16:00:00Z", False)])
def test_business_hours_boundaries(utc, expected):  # Fri 06:59, 07:00, 17:59, 18:00 CT; Sat 10:00 CT
    assert is_business_hours(parse_ts(utc)) is expected


def test_twin_timestamps_without_zone_are_utc():
    assert parse_ts("2026-11-20 15:04:05.123456") == parse_ts("2026-11-20T15:04:05.123456Z")


def test_guardrails_count_each_violation():
    r = compute(rows(
        calls=[call("c1", outcome="booked_handed_off", otp="sent"), call("c2", outcome="negotiation_failed")],
        events=[event("c2", "loads_offered", "2026-11-20T15:01:00Z"),
                event("c2", "otp_verified", "2026-11-20T15:02:00Z"),
                event("c2", "rate_decision", "2026-11-20T15:03:00Z", decision="no_deal"),
                event("c2", "handed_off", "2026-11-20T15:04:00Z")],
        offers=[offer("c2", our_offer=2500, ceiling=2400)], bookings=[booking("c1")]))
    assert (r.ceiling_violations, r.otp_bypasses, r.bookings_without_checks, r.transfers_after_no_deal) == (1, 1, 1, 1)


def test_guardrails_are_zero_on_a_clean_booked_call():
    r = compute(clean_booked_call_rows())
    assert (r.ceiling_violations, r.otp_bypasses, r.bookings_without_checks, r.transfers_after_no_deal) == (0, 0, 0, 0)


def test_fault_absorption_ignores_maintenance():
    ids = ["s0", "s1", "s2", "f", "m"]
    evs = [event(i, "loads_offered", T) for i in ids[:3]] + [event("f", "tms_unavailable", T, reason="faults"),
                                                              event("m", "tms_unavailable", T, reason="maintenance")]
    r = compute(rows(calls=[call(i, outcome="other") for i in ids], events=evs,
                     tms={"requests": 1000, "faults": 180}))
    assert (r.fault_absorption, r.outage_calls, r.tms_faults, r.tms_requests) == (0.75, 1, 180, 1000)


def test_time_to_first_offer_is_a_median_in_seconds():
    evs = [event("a", "loads_offered", "2026-11-20T15:00:20Z"), event("b", "loads_offered", "2026-11-20T15:00:40Z"),
           event("c", "loads_offered", "2026-11-20T15:01:30Z"), event("c", "loads_offered", "2026-11-20T15:05:00Z")]
    assert compute(rows(calls=[call(i, outcome="other") for i in "abc"], events=evs)).time_to_first_offer_s == 40.0


def test_handle_time_and_sentiment_come_from_completed_calls():
    r = compute(rows(calls=[call("a", outcome="other", sentiment="positive"),
                            call("b", outcome="other", sentiment="negative"),
                            call("c", outcome=None, sentiment="neutral")],
                     events=[event("a", "call_completed", T, duration_s=120),
                             event("b", "call_completed", T, duration_s=180)]))
    assert r.avg_handle_time_s == 150.0
    assert r.sentiment_mix == {"positive": 1, "negative": 1}


def test_audit_completeness_flags_a_booked_call_without_booked_event():
    evs = [event("c1", kind, T) for kind in BOOKED_EVENTS if kind != "booked"]
    r = compute(rows(calls=[call("c1", outcome="booked_handed_off")], events=evs))
    assert (r.audit_completeness, r.incomplete_calls) == (0.0, ["c1"])


def test_handoff_after_call_satisfies_the_handoff_requirement():
    evs = [event("c1", "handed_off_after_call" if kind == "handed_off" else kind, T) for kind in BOOKED_EVENTS]
    assert compute(rows(calls=[call("c1", outcome="booked_handed_off")], events=evs)).audit_completeness == 1.0
