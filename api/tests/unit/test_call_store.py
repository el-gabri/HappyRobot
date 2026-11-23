import asyncio

import pytest

from carrier_api.calls.outcomes import Outcome
from carrier_api.calls.state import CallStatus, CallStore
from carrier_api.errors import DomainError, ErrorCode
from carrier_api.fmcsa.models import ContactOption
from tests.fakes import FakeClock, RecordingWriter


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def writer():
    return RecordingWriter()


@pytest.fixture
def store(writer, clock):
    return CallStore(writer, clock)


def test_outcome_values_are_exact():
    assert [o.value for o in Outcome] == [
        "booked_handed_off", "booked_pending_handed_off", "negotiation_failed", "fmcsa_failed",
        "fmcsa_unavailable", "otp_failed", "otp_unavailable", "no_match", "tms_unavailable",
        "booking_failed", "carrier_declined", "caller_hung_up", "other",
    ]
    assert Outcome.fmcsa_failed == "fmcsa_failed"


def test_get_or_create_is_idempotent_and_writes_calls_row_once(store, writer):
    first = store.get_or_create("r1", "development", "https://run/r1")
    second = store.get_or_create("r1", "production", None)
    assert first is second
    assert first.environment == "development"
    inserts = writer.rows("calls")
    assert len(inserts) == 1
    assert inserts[0]["call_id"] == "r1"
    assert inserts[0]["status"] == "NEW"
    assert inserts[0]["run_url"] == "https://run/r1"


def test_require_raises_expected_codes(store):
    state = store.get_or_create("r1", "production", None)
    with pytest.raises(DomainError) as exc:
        store.require(state, CallStatus.CARRIER_VERIFIED)
    assert exc.value.code == ErrorCode.CARRIER_NOT_VERIFIED
    state.status = CallStatus.CARRIER_VERIFIED
    with pytest.raises(DomainError) as exc:
        store.require(state, CallStatus.OTP_VERIFIED)
    assert exc.value.code == ErrorCode.OTP_REQUIRED
    state.otp_status = "locked"
    with pytest.raises(DomainError) as exc:
        store.require(state, CallStatus.OTP_VERIFIED)
    assert exc.value.code == ErrorCode.OTP_LOCKED
    state.status = CallStatus.OTP_VERIFIED
    state.otp_status = "verified"
    store.require(state, CallStatus.OTP_VERIFIED)
    with pytest.raises(DomainError) as exc:
        store.require(state, CallStatus.AGREED)
    assert exc.value.code == ErrorCode.NOT_AGREED


def test_closed_call_fails_every_guard(store):
    state = store.get_or_create("r1", "production", None)
    state.status = CallStatus.CLOSED
    for minimum in (CallStatus.CARRIER_VERIFIED, CallStatus.OTP_VERIFIED, CallStatus.BOOKED):
        with pytest.raises(DomainError):
            store.require(state, minimum)


def test_recall_within_window_and_expiry(store, clock):
    store.remember("r1", "rate", {"load_id": "LD1", "carrier_rate": "3600"}, {"ok": True, "round": 1})
    assert store.recall("r1", "rate", {"carrier_rate": "3600", "load_id": "LD1"}) == {"ok": True, "round": 1}
    clock.advance(5.1)
    assert store.recall("r1", "rate", {"load_id": "LD1", "carrier_rate": "3600"}) is None


def test_recall_distinguishes_payloads(store):
    store.remember("r1", "rate", {"carrier_rate": "3600"}, {"round": 1})
    assert store.recall("r1", "rate", {"carrier_rate": "3700"}) is None
    assert store.recall("r1", "book", {"carrier_rate": "3600"}) is None
    assert store.recall("r2", "rate", {"carrier_rate": "3600"}) is None


def test_forget_drops_replays_for_call(store):
    store.remember("r1", "loads/search", {"origin_state": "IL"}, {"ok": True})
    store.remember("r2", "loads/search", {"origin_state": "IL"}, {"ok": True})
    store.forget("r1")
    assert store.recall("r1", "loads/search", {"origin_state": "IL"}) is None
    assert store.recall("r2", "loads/search", {"origin_state": "IL"}) == {"ok": True}


async def test_lock_serializes_concurrent_handlers(store):
    order: list[str] = []

    async def handler(name: str, pause: float) -> None:
        async with store.lock("r1"):
            order.append(f"{name}-start")
            await asyncio.sleep(pause)
            order.append(f"{name}-end")

    await asyncio.gather(handler("a", 0.05), handler("b", 0.0))
    assert order == ["a-start", "a-end", "b-start", "b-end"]


async def test_record_writes_event_and_call_update(store, writer):
    state = store.get_or_create("r1", "production", None)
    writer.ops.clear()
    await store.record(state, "loads_offered", detail={"load_ids": ["LD1"]}, call_updates={"loads_offered": 1})
    assert [(op[0], op[1]) for op in writer.ops] == [("insert", "call_events"), ("update", "calls")]
    event = writer.ops[0][2]
    assert event["call_id"] == "r1"
    assert event["type"] == "loads_offered"
    assert event["actor"] == "system"
    assert event["detail"] == {"load_ids": ["LD1"]}
    update = writer.ops[1][3]
    assert update["loads_offered"] == 1
    assert update["status"] == "NEW"
    assert "updated_at" in update


async def test_record_critical_uses_write_now(store, writer):
    state = store.get_or_create("r1", "production", None)
    await store.record(state, "agreed", amount=3600, call_updates={"agreed_rate": 3600}, critical=True)
    kinds = [(op[0], op[1]) for op in writer.critical]
    assert kinds == [("update", "calls"), ("insert", "call_events")]


def test_reset_for_new_mc_clears_verification_but_keeps_rounds(store):
    state = store.get_or_create("r1", "production", None)
    state.status = CallStatus.OTP_VERIFIED
    state.mc_number = "765432"
    state.carrier_name = "ACME"
    state.otp_status = "verified"
    state.contacts = [ContactOption("email", "a@b.c", "a***@b.c", "fmcsa_census")]
    state.offered_load_ids = ["LD1"]
    state.negotiation.rounds_used = 2
    store.reset_for_new_mc(state)
    assert state.status == CallStatus.NEW
    assert (state.mc_number, state.carrier_name, state.otp_status) == (None, None, "not_started")
    assert state.contacts == [] and state.offered_load_ids == []
    assert state.negotiation.rounds_used == 2  # counter rounds are per call (spec §11), not per MC
    assert state.call_id == "r1"


def test_reset_for_new_mc_keeps_a_failed_negotiation(store):
    state = store.get_or_create("r1", "production", None)
    state.status = CallStatus.OTP_VERIFIED
    state.mc_number = "765432"
    state.negotiation.rounds_used = 3
    state.negotiation.closed = True
    state.outcome = Outcome.negotiation_failed
    store.reset_for_new_mc(state)
    assert state.negotiation.closed is True
    assert state.outcome == Outcome.negotiation_failed


@pytest.mark.parametrize("outcome", [Outcome.fmcsa_failed, Outcome.fmcsa_unavailable, Outcome.otp_unavailable])
def test_reset_for_new_mc_clears_outcomes_of_the_previous_mc(store, outcome):
    state = store.get_or_create("r1", "production", None)
    state.mc_number = "765432"
    state.outcome = outcome
    store.reset_for_new_mc(state)
    assert state.outcome is None


async def test_get_or_load_rehydrates_from_twin_row(writer, clock):
    async def loader(call_id: str):
        return {
            "call_id": "r9", "environment": "production", "status": "OTP_VERIFIED", "mc_number": "133655",
            "dot_number": 264184, "carrier_name": "SCHNEIDER", "fmcsa_status": "ELIGIBLE",
            "otp_status": "verified", "counter_rounds": 2, "offered_load_ids": '["LD01164"]',
            "load_id": None, "agreed_rate": None, "booking_status": None, "booking_ref": None, "outcome": None,
        }

    store = CallStore(writer, clock, loader=loader)
    state = await store.get_or_load("r9", "production", None)
    assert state.status == CallStatus.OTP_VERIFIED
    assert state.negotiation.rounds_used == 2
    assert state.offered_load_ids == ["LD01164"]
    assert (state.mc_number, state.dot_number, state.otp_status) == ("133655", 264184, "verified")
    assert writer.rows("calls") == []
    assert await store.get_or_load("r9", "production", None) is state


async def test_get_or_load_restores_agreement_and_outcome(writer, clock):
    async def loader(call_id: str):
        return {
            "call_id": call_id, "status": "BOOKED", "counter_rounds": 3, "offered_load_ids": ["LD1"],
            "load_id": "LD1", "agreed_rate": 3600, "booking_status": "reserved", "booking_ref": "BR1",
            "outcome": "negotiation_failed",
        }

    state = await CallStore(writer, clock, loader=loader).get_or_load("r8", "production", None)
    assert (state.agreed_load_id, state.agreed_rate) == ("LD1", 3600)
    assert (state.booking_status, state.booking_ref) == ("reserved", "BR1")
    assert state.outcome == Outcome.negotiation_failed
    assert state.negotiation.closed is True


async def test_get_or_load_unknown_call_creates_new(writer, clock):
    async def loader(call_id: str):
        return None

    state = await CallStore(writer, clock, loader=loader).get_or_load("r10", "development", None)
    assert state.status == CallStatus.NEW
    assert len(writer.rows("calls")) == 1


async def test_get_or_load_survives_loader_failure(writer, clock):
    async def loader(call_id: str):
        raise RuntimeError("twin down")

    state = await CallStore(writer, clock, loader=loader).get_or_load("r11", "production", None)
    assert state.status == CallStatus.NEW
