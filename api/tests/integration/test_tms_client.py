import time

import pytest

from carrier_api.tms.circuit import CircuitBreaker
from carrier_api.tms.client import TmsClient
from carrier_api.tms.errors import (
    CeilingGuardError,
    TmsAlreadyBooked,
    TmsBookingAmbiguous,
    TmsUnavailable,
    TmsUnknownLoad,
)
from carrier_api.tms.metrics import TmsMetrics
from carrier_api.tms.models import Load, LoadDetail, LoadQuery
from fake_tms.server import load_default_board
from tests.fakes import FakeClock
from tests.integration.conftest import FAKE_TOKEN

DEADLINE = 1.0
BOARD = load_default_board()


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def tms_client(fake_tms, clock):
    return TmsClient(
        "127.0.0.1",
        fake_tms.port,
        FAKE_TOKEN,
        metrics=TmsMetrics(),
        circuit=CircuitBreaker(clock),
        connect_timeout_s=0.5,
        attempt_timeout_s=0.3,
        backoff_s=(0.01,),
    )


async def test_query_returns_loads(tms_client):
    loads = await tms_client.query(LoadQuery(equipment="DRY_VAN"), deadline_s=DEADLINE)
    assert loads
    assert all(isinstance(load, Load) for load in loads)
    assert {load.equipment for load in loads} == {"DRY_VAN"}


async def test_get_returns_detail_with_ceiling(tms_client):
    detail = await tms_client.get(BOARD[0]["load_id"], deadline_s=DEADLINE)
    assert isinstance(detail, LoadDetail)
    assert detail.max_buy == BOARD[0]["max_buy"]


@pytest.mark.faults(["hang", "partial", "malformed", "ok"])
async def test_retries_through_faults(tms_client):
    loads = await tms_client.query(LoadQuery(equipment="REEFER"), deadline_s=3.0)
    assert loads
    totals = tms_client.metrics.totals()
    assert totals["timeouts"] == 1
    assert totals["partials"] == 1
    assert totals["malformed"] == 1
    assert totals["ok"] == 1


@pytest.mark.faults(["delayed_close"])
async def test_delayed_close_returns_without_waiting(tms_client):
    start = time.monotonic()
    await tms_client.query(LoadQuery(equipment="FLATBED"), deadline_s=DEADLINE)
    assert time.monotonic() - start < 0.3


@pytest.mark.faults(["hang"] * 20)
async def test_all_faults_raise_unavailable_within_deadline(tms_client):
    start = time.monotonic()
    with pytest.raises(TmsUnavailable) as exc:
        await tms_client.query(LoadQuery(equipment="REEFER"), deadline_s=DEADLINE)
    assert exc.value.reason == "faults"
    assert time.monotonic() - start <= DEADLINE + 0.2


async def test_unknown_load_not_retried(tms_client, fake_tms):
    with pytest.raises(TmsUnknownLoad):
        await tms_client.get("LD99999", deadline_s=DEADLINE)
    assert len(fake_tms.requests) == 1


async def test_book_success_returns_confirmation(tms_client, fake_tms):
    load = BOARD[0]
    confirmation = await tms_client.book(load["load_id"], "133655", 2200, max_allowed=load["max_buy"], deadline_s=DEADLINE)
    assert confirmation.booking_ref.startswith("BR")
    assert confirmation.load_id == load["load_id"]
    assert fake_tms.bookings[load["load_id"]] == ("133655", 2200)


@pytest.mark.faults(["partial"])
async def test_book_already_booked_after_fault_is_flagged(tms_client):
    load = BOARD[1]
    with pytest.raises(TmsAlreadyBooked) as exc:
        await tms_client.book(load["load_id"], "133655", 1900, max_allowed=load["max_buy"], deadline_s=DEADLINE)
    assert exc.value.after_fault is True


async def test_book_first_attempt_already_booked_not_flagged(tms_client, fake_tms):
    load = BOARD[1]
    fake_tms.bookings[load["load_id"]] = ("999999", 1850)
    with pytest.raises(TmsAlreadyBooked) as exc:
        await tms_client.book(load["load_id"], "133655", 1900, max_allowed=load["max_buy"], deadline_s=DEADLINE)
    assert exc.value.after_fault is False


@pytest.mark.faults(["hang"] * 20)
async def test_book_all_faults_is_ambiguous(tms_client):
    load = BOARD[3]
    with pytest.raises(TmsBookingAmbiguous):
        await tms_client.book(load["load_id"], "133655", 3500, max_allowed=load["max_buy"], deadline_s=DEADLINE)


async def test_book_refuses_rate_above_max_allowed(tms_client, fake_tms):
    load = BOARD[0]
    with pytest.raises(CeilingGuardError):
        await tms_client.book(load["load_id"], "133655", load["max_buy"] + 1, max_allowed=load["max_buy"])
    assert fake_tms.requests == []


async def test_book_unreachable_server_is_unavailable_not_ambiguous(clock):
    client = TmsClient(
        "127.0.0.1", 9, FAKE_TOKEN, metrics=TmsMetrics(), circuit=CircuitBreaker(clock),
        connect_timeout_s=0.2, attempt_timeout_s=0.2, backoff_s=(0.01,),
    )
    with pytest.raises(TmsUnavailable):
        await client.book("LD09001", "133655", 2000, max_allowed=2450, deadline_s=0.6)


@pytest.mark.faults(["hang"] * 60)
async def test_circuit_opens_after_six_failed_operations(tms_client, fake_tms, clock):
    for _ in range(6):
        with pytest.raises(TmsUnavailable):
            await tms_client.query(LoadQuery(equipment="REEFER"), deadline_s=0.35)
    before = len(fake_tms.requests)
    with pytest.raises(TmsUnavailable) as exc:
        await tms_client.query(LoadQuery(equipment="REEFER"), deadline_s=0.35)
    assert exc.value.reason == "circuit_open"
    assert len(fake_tms.requests) == before

    clock.advance(20)
    with pytest.raises(TmsUnavailable):
        await tms_client.query(LoadQuery(equipment="REEFER"), deadline_s=0.35)
    assert len(fake_tms.requests) == before + 1  # one half-open trial attempt
    assert tms_client.circuit.state == "open"


async def test_maintenance_forces_unavailable(tms_client, fake_tms):
    tms_client.circuit.force_open("maintenance")
    with pytest.raises(TmsUnavailable) as exc:
        await tms_client.query(LoadQuery(equipment="REEFER"), deadline_s=DEADLINE)
    assert exc.value.reason == "maintenance"
    assert fake_tms.requests == []
    tms_client.circuit.clear_force()
    assert await tms_client.query(LoadQuery(equipment="REEFER"), deadline_s=DEADLINE)


async def test_echo_counts_fields(tms_client):
    assert await tms_client.echo("HELLO") == 3
