import json

from carrier_api.calls.outcomes import Outcome
from carrier_api.calls.state import CallStatus
from carrier_api.errors import SAY_HINTS, ErrorCode
from carrier_api.negotiation.engine import targets
from carrier_api.negotiation.policy import Policy
from tests.conftest import make_test_app, post

CALL = "run-0002"
BASE = f"/v1/calls/{CALL}"
CHICAGO_VAN = {"origin_city": "Chicago", "origin_state": "IL", "equipment_type": "dry van"}
PITCH_KEYS = {
    "load_id", "origin", "destination", "pickup", "delivery", "equipment_type", "posted_rate", "miles",
    "weight_lbs", "commodity", "pieces", "dimensions", "notes",
}
CEILINGS = {"LD09001": 2450, "LD09002": 2090}


async def otp_verified(fake_tms):
    app, deps, fakes = make_test_app(tms_port=fake_tms.port)
    await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"})
    await post(app, f"{BASE}/otp/send", {"channel": "email"})
    body = (await post(app, f"{BASE}/otp/verify", {"code": fakes.sender.last_code})).json()
    assert body["verified"] is True
    return app, deps, fakes


async def searched(fake_tms):
    app, deps, fakes = await otp_verified(fake_tms)
    body = (await post(app, f"{BASE}/loads/search", CHICAGO_VAN)).json()
    assert [load["load_id"] for load in body["loads"]] == ["LD09001", "LD09002"]
    return app, deps, fakes


def state_of(deps):
    return deps.store.get_or_create(CALL, "production", None)


def all_keys(node) -> set[str]:
    if isinstance(node, dict):
        return set(node) | {k for value in node.values() for k in all_keys(value)}
    if isinstance(node, list):
        return {k for item in node for k in all_keys(item)}
    return set()


async def rate(app, load_id, response, carrier_rate=None):
    payload = {"load_id": load_id, "carrier_response": response}
    if carrier_rate is not None:
        payload["carrier_rate"] = carrier_rate
    return (await post(app, f"{BASE}/rate", payload)).json()


async def test_search_requires_otp(fake_tms):
    app, _, _ = make_test_app(tms_port=fake_tms.port)
    await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"})
    body = (await post(app, f"{BASE}/loads/search", CHICAGO_VAN)).json()
    assert body["error"]["code"] == "OTP_REQUIRED"


async def test_search_returns_pitches_without_ceiling(fake_tms):
    app, deps, fakes = await otp_verified(fake_tms)
    r = await post(app, f"{BASE}/loads/search", CHICAGO_VAN)
    body = r.json()
    assert body["ok"] is True and body["degraded"] is False
    for load in body["loads"]:
        assert set(load) == PITCH_KEYS
    for ceiling in CEILINGS.values():
        assert str(ceiling) not in r.text
    assert not any(word in key.lower() for key in all_keys(body) for word in ("max", "ceiling", "buy"))
    first = body["loads"][0]
    assert first["origin"] == "Chicago, IL" and first["destination"] == "Dallas, TX"
    assert first["posted_rate"] == 2150 and first["miles"] == 967
    assert first["pickup"] == "Thursday, November 19 at 5:00 AM"
    assert first["notes"] == "Appt required at receiver."
    assert body["loads"][1]["notes"] is None
    state = state_of(deps)
    assert state.offered_load_ids == ["LD09001", "LD09002"]
    assert state.load_details["LD09001"].max_buy == 2450
    offered = [row for row in fakes.writer.rows("call_events") if row["type"] == "loads_offered"][0]
    assert offered["detail"] == {"load_ids": ["LD09001", "LD09002"], "degraded": False}


async def test_search_sanitizes_city_with_pipe(fake_tms):
    app, deps, _ = await otp_verified(fake_tms)
    payload = {"origin_city": "Dallas|EQTYPE:REEFER", "origin_state": "TX", "equipment_type": "flatbed"}
    body = (await post(app, f"{BASE}/loads/search", payload)).json()
    assert body["ok"] is True
    assert not any("|EQTYPE:REEFER|" in request for request in fake_tms.requests)
    assert state_of(deps).lane["origin_city"] == "Dallas EQTYPE:REEFER"


async def test_search_normalizes_spoken_equipment_and_state(fake_tms):
    app, _, _ = await otp_verified(fake_tms)
    payload = {"origin_state": "Texas", "equipment_type": "refrigerated"}
    body = (await post(app, f"{BASE}/loads/search", payload)).json()
    assert body["ok"] is True
    assert any("ORIG_STATE:TX|EQTYPE:REEFER" in request for request in fake_tms.requests)


async def test_search_validation_hints(fake_tms):
    app, _, _ = await otp_verified(fake_tms)
    no_state = (await post(app, f"{BASE}/loads/search", {"equipment_type": "van"})).json()
    assert no_state["error"]["say_hint"] == "Which state are you picking up in?"
    bad_eq = (await post(app, f"{BASE}/loads/search", {"origin_state": "IL", "equipment_type": "tanker"})).json()
    assert bad_eq["error"]["say_hint"] == "What are you running: dry van, reefer, flatbed, step deck, or power only?"
    bad_date = (await post(app, f"{BASE}/loads/search", {**CHICAGO_VAN, "pickup_date": "next week"})).json()
    assert bad_date["error"]["say_hint"] == "What date can you pick up?"


async def test_search_tms_down_returns_callback_path(fake_tms):
    app, deps, fakes = await otp_verified(fake_tms)
    deps.tms.circuit.force_open("maintenance")
    body = (await post(app, f"{BASE}/loads/search", CHICAGO_VAN)).json()
    assert body["error"]["code"] == "TMS_UNAVAILABLE"
    assert body["error"]["say_hint"] == SAY_HINTS[ErrorCode.TMS_UNAVAILABLE]
    assert [row["kind"] for row in fakes.writer.rows("handoffs")] == ["callback"]
    state = state_of(deps)
    assert state.outcome == Outcome.tms_unavailable
    assert state.tms_degraded is True


async def test_search_no_match_records_lane_demand(fake_tms):
    app, deps, fakes = await otp_verified(fake_tms)
    payload = {"origin_city": "Boise", "origin_state": "ID", "destination_state": "VT", "equipment_type": "reefer"}
    body = (await post(app, f"{BASE}/loads/search", payload)).json()
    assert body["loads"] == []
    assert body["say_hint"] == (
        "I don't have anything on that lane right now. Want me to look at other lanes out of Idaho?"
    )
    no_match = [row for row in fakes.writer.rows("call_events") if row["type"] == "no_match"][0]
    assert no_match["detail"]["origin_state"] == "ID"
    assert no_match["detail"]["destination_state"] == "VT"
    assert state_of(deps).outcome == Outcome.no_match


async def test_rate_counter_flow_and_round_cap(fake_tms):
    app, deps, fakes = await searched(fake_tms)
    first = await rate(app, "LD09001", "counter", 2600)
    assert (first["decision"], first["rate"], first["round"], first["rounds_left"]) == ("counter", 2270, 1, 2)
    second = await rate(app, "LD09001", "counter", 2550)
    assert (second["decision"], second["rate"]) == ("counter", 2360)
    third = await rate(app, "LD09001", "counter", 2500)
    assert (third["decision"], third["rate"]) == ("final_offer", 2420)
    fourth = await rate(app, "LD09001", "counter", 2480)
    assert fourth["decision"] == "no_deal"
    assert fourth["say_hint"] == SAY_HINTS[ErrorCode.ROUND_LIMIT]
    state = state_of(deps)
    assert state.outcome == Outcome.negotiation_failed
    assert state.negotiation.closed is True
    offers = fakes.writer.rows("offers")
    assert [o["decision"] for o in offers] == ["counter", "counter", "final_offer", "no_deal"]
    assert offers[0]["ceiling_rate"] == 2450 and offers[0]["carrier_ask"] == 2600
    for response in (first, second, third, fourth):
        assert "2450" not in json.dumps(response)


async def test_counter_offers_use_the_per_load_jitter(fake_tms):
    app, deps, _ = await searched(fake_tms)
    deps.jitter_key = b"route-test-key"
    expected = targets(2150, 2450, Policy().for_load(b"route-test-key", "LD09001"))[0]
    assert expected != 2270  # the unjittered 40% step
    body = await rate(app, "LD09001", "counter", 2600)
    assert (body["decision"], body["rate"]) == ("counter", expected)
    assert "2450" not in json.dumps(body)


async def test_rate_accepts_dollar_formatted_ask(fake_tms):
    app, deps, _ = await searched(fake_tms)
    body = await rate(app, "LD09001", "counter", "$2,250")
    assert (body["decision"], body["rate"]) == ("agreed", 2250)
    state = state_of(deps)
    assert (state.status, state.agreed_load_id, state.agreed_rate) == (CallStatus.AGREED, "LD09001", 2250)


async def test_rate_unparseable_amount_is_validation(fake_tms):
    app, _, _ = await searched(fake_tms)
    body = await rate(app, "LD09001", "counter", "a lot")
    assert body["error"]["say_hint"] == "Sorry, what rate was that?"


async def test_rate_absurd_amount_is_validation_not_a_crash(fake_tms):
    app, _, _ = await searched(fake_tms)
    body = await rate(app, "LD09001", "counter", "1e30")
    assert body["error"]["code"] == "VALIDATION"


async def test_accept_with_a_higher_rate_is_negotiated_as_a_counter(fake_tms):
    app, deps, _ = await searched(fake_tms)
    body = await rate(app, "LD09001", "accept", 2600)
    assert (body["decision"], body["rate"], body["round"]) == ("counter", 2270, 1)
    assert state_of(deps).status == CallStatus.OTP_VERIFIED


async def test_duplicate_counter_within_window_consumes_one_round(fake_tms):
    app, deps, _ = await searched(fake_tms)
    first = await rate(app, "LD09001", "counter", 2600)
    second = await rate(app, "LD09001", "counter", 2600)
    assert first == second
    assert first["round"] == 1
    assert state_of(deps).negotiation.rounds_used == 1


async def test_rate_unknown_load_is_validation(fake_tms):
    app, _, _ = await searched(fake_tms)
    body = await rate(app, "LD09007", "accept")
    assert body["error"]["say_hint"] == "Which load are we talking about?"


async def test_book_requires_agreement(fake_tms):
    app, _, _ = await searched(fake_tms)
    body = (await post(app, f"{BASE}/book", {"load_id": "LD09001"})).json()
    assert body["error"]["code"] == "NOT_AGREED"


async def test_book_then_handoff_happy_path(fake_tms):
    app, deps, fakes = await searched(fake_tms)
    agreed = await rate(app, "LD09001", "yes")
    assert (agreed["decision"], agreed["rate"]) == ("agreed", 2150)
    booked = (await post(app, f"{BASE}/book", {"load_id": "LD09001"})).json()
    assert (booked["status"], booked["agreed_rate"]) == ("reserved", 2150)
    assert booked["booking_ref"].startswith("BR")
    assert booked["say_hint"] == (
        "You're all set on that load at $2,150. Let me get you over to a senior rep to confirm."
    )
    assert fake_tms.bookings["LD09001"] == ("765432", 2150)
    handed = (await post(app, f"{BASE}/handoff", {"notes": "carrier prefers email rate con"})).json()
    assert handed["rep_name"] == "Dana Whitfield"
    assert handed["say_hint"] == (
        "I'm transferring you to Dana Whitfield on our senior team to confirm the load and send the rate "
        "confirmation. Thanks for calling!"
    )
    state = state_of(deps)
    assert state.status == CallStatus.HANDED_OFF
    assert state.outcome == Outcome.booked_handed_off
    again = (await post(app, f"{BASE}/handoff", {"notes": "again"})).json()
    assert again["handoff_id"] == handed["handoff_id"]
    assert len(fakes.writer.rows("handoffs")) == 1


async def test_handoff_after_negotiation_failed_is_refused(fake_tms):
    app, _, _ = await searched(fake_tms)
    for ask in (2600, 2550, 2500, 2480):
        await rate(app, "LD09001", "counter", ask)
    body = (await post(app, f"{BASE}/handoff", {})).json()
    assert body["error"]["code"] == "NOT_AGREED"


async def test_book_covered_returns_to_search_with_rounds_kept(fake_tms):
    app, deps, _ = await searched(fake_tms)
    agreed = await rate(app, "LD09001", "counter", 2200)
    assert agreed["decision"] == "agreed"
    fake_tms.bookings["LD09001"] = ("999999", 2150)
    body = (await post(app, f"{BASE}/book", {"load_id": "LD09001"})).json()
    assert body["error"]["code"] == "LOAD_NOT_AVAILABLE"
    state = state_of(deps)
    assert state.status == CallStatus.OTP_VERIFIED
    assert (state.agreed_load_id, state.agreed_rate) == (None, None)
    assert state.negotiation.rounds_used == 1
    assert "LD09001" not in state.offered_load_ids
    retry = await rate(app, "LD09001", "accept")
    assert retry["error"]["code"] == "VALIDATION"


async def test_booking_rejected_creates_callback(fake_tms):
    app, deps, fakes = await searched(fake_tms)
    fake_tms.invalid_rate_rule = lambda rate_, posted, max_buy: True
    await rate(app, "LD09001", "accept")
    body = (await post(app, f"{BASE}/book", {"load_id": "LD09001"})).json()
    assert body["error"]["code"] == "BOOKING_FAILED"
    assert [row["kind"] for row in fakes.writer.rows("handoffs")] == ["callback"]
    assert state_of(deps).outcome == Outcome.booking_failed


async def test_no_second_load_after_a_booking(fake_tms):
    app, _, fakes = await searched(fake_tms)
    await rate(app, "LD09001", "accept")
    assert (await post(app, f"{BASE}/book", {"load_id": "LD09001"})).json()["status"] == "reserved"
    assert (await rate(app, "LD09002", "accept"))["error"]["code"] == "ALREADY_BOOKED"
    assert (await post(app, f"{BASE}/book", {"load_id": "LD09002"})).json()["error"]["code"] == "ALREADY_BOOKED"
    fakes.clock.advance(6)
    assert (await post(app, f"{BASE}/loads/search", CHICAGO_VAN)).json()["error"]["code"] == "ALREADY_BOOKED"
    assert set(fake_tms.bookings) == {"LD09001"}


async def test_complete_after_a_booking_without_transfer_queues_the_confirmation(fake_tms):
    app, deps, fakes = await searched(fake_tms)
    await rate(app, "LD09001", "accept")
    await post(app, f"{BASE}/book", {"load_id": "LD09001"})
    await post(app, f"{BASE}/complete", {"summary": "s", "classified_outcome": "caller_hung_up"})
    assert [row["kind"] for row in fakes.writer.rows("handoffs")] == ["booking_confirmation"]
    state = state_of(deps)
    assert state.outcome == Outcome.booked_handed_off
    assert state.handoff_id is not None


async def reverify_as(app, fakes, mc: str) -> dict:
    """Switch the call to another MC and pass its code (past the 5 s replay window)."""
    fakes.clock.advance(6)
    verified = (await post(app, f"{BASE}/verify-carrier", {"mc_number": mc})).json()
    if not verified.get("ok"):
        return verified
    await post(app, f"{BASE}/otp/send", {"channel": "email"})
    await post(app, f"{BASE}/otp/verify", {"code": fakes.sender.last_code})
    return (await post(app, f"{BASE}/loads/search", CHICAGO_VAN)).json()


async def test_mc_switch_keeps_the_per_call_round_count(fake_tms):
    app, deps, fakes = await searched(fake_tms)
    await rate(app, "LD09001", "counter", 2600)
    await rate(app, "LD09001", "counter", 2550)
    assert (await reverify_as(app, fakes, "111222"))["ok"] is True
    body = await rate(app, "LD09001", "counter", 2500)
    assert (body["round"], body["rounds_left"]) == (3, 0)
    assert state_of(deps).negotiation.rounds_used == 3


async def test_mc_switch_after_a_failed_negotiation_is_refused(fake_tms):
    app, deps, fakes = await searched(fake_tms)
    for ask in (2600, 2550, 2500, 2480):
        await rate(app, "LD09001", "counter", ask)
    body = await reverify_as(app, fakes, "111222")
    assert body["error"]["code"] == "ROUND_LIMIT"
    state = state_of(deps)
    assert state.mc_number == "765432"
    assert state.negotiation.closed is True
    assert state.outcome == Outcome.negotiation_failed


async def test_mc_switch_after_agreement_is_refused(fake_tms):
    app, deps, fakes = await searched(fake_tms)
    await rate(app, "LD09001", "accept")
    body = await reverify_as(app, fakes, "111222")
    assert body["error"]["code"] == "VALIDATION"
    assert "can't switch" in body["error"]["say_hint"]
    state = state_of(deps)
    assert (state.mc_number, state.status, state.agreed_load_id) == ("765432", CallStatus.AGREED, "LD09001")


async def test_complete_keeps_api_outcome_and_sets_summary(fake_tms):
    app, deps, fakes = await searched(fake_tms)
    for ask in (2600, 2550, 2500, 2480):
        await rate(app, "LD09001", "counter", ask)
    body = (await post(app, f"{BASE}/complete", {
        "summary": "Carrier wanted more than we could pay.", "sentiment": "neutral",
        "classified_outcome": "carrier_declined", "duration_s": 212,
    })).json()
    assert body == {"ok": True}
    state = state_of(deps)
    assert state.outcome == Outcome.negotiation_failed
    assert state.status == CallStatus.CLOSED
    final = fakes.writer.rows("calls", kind="update")[-1]
    assert final["summary"] == "Carrier wanted more than we could pay."
    assert final["outcome"] == "negotiation_failed"
    assert "ended_at" in final
    after = (await post(app, f"{BASE}/loads/search", CHICAGO_VAN)).json()
    assert after["error"]["code"] == "VALIDATION"


async def test_a_late_second_complete_records_nothing(fake_tms):
    # Review Focus 5: one call_completed per call. A retried or late /complete (past the 5 s replay
    # window, or with a different body) must not log a second completion or rewrite the summary.
    app, deps, fakes = make_test_app(tms_port=fake_tms.port)
    first = await post(app, "/v1/calls/run-0005/complete", {"summary": "first", "classified_outcome": "caller_hung_up"})
    fakes.clock.advance(30)
    second = await post(app, "/v1/calls/run-0005/complete", {"summary": "second", "classified_outcome": "other"})
    assert first.json() == second.json() == {"ok": True}
    assert fakes.writer.events().count("call_completed") == 1
    assert [u["summary"] for u in fakes.writer.rows("calls", kind="update") if "summary" in u] == ["first"]
    assert deps.store.get_or_create("run-0005", "production", None).outcome == Outcome.caller_hung_up


async def test_a_pitched_carrier_who_walks_away_declined_the_load(fake_tms):
    # Live S7 (2026-11-22): "not interested" after the pitch went to the engine as a decline, the engine
    # asked for a number, and the carrier hung up. The classifier said negotiation_failed, which only the
    # engine decides (no_deal), so the call ended as "other". A carrier who was pitched a load and left
    # without a no_deal declined it.
    app, deps, _ = await searched(fake_tms)
    assert (await rate(app, "LD09001", "decline"))["decision"] == "ask_for_number"
    await post(app, f"{BASE}/complete", {"classified_outcome": "negotiation_failed"})
    assert state_of(deps).outcome == Outcome.carrier_declined


async def test_a_classified_failed_negotiation_without_a_pitch_stays_other(fake_tms):
    app, deps, _ = make_test_app(tms_port=fake_tms.port)
    await post(app, "/v1/calls/run-0006/complete", {"classified_outcome": "negotiation_failed"})
    assert deps.store.get_or_create("run-0006", "production", None).outcome == Outcome.other


async def test_complete_uses_classification_when_api_has_no_outcome(fake_tms):
    app, deps, _ = make_test_app(tms_port=fake_tms.port)
    await post(app, "/v1/calls/run-0003/complete", {"classified_outcome": "caller_hung_up"})
    assert deps.store.get_or_create("run-0003", "production", None).outcome == Outcome.caller_hung_up
    await post(app, "/v1/calls/run-0004/complete", {"classified_outcome": "space aliens"})
    assert deps.store.get_or_create("run-0004", "production", None).outcome == Outcome.other
