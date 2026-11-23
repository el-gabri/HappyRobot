from dataclasses import replace

import pytest

from carrier_api.booking.service import BookingService
from carrier_api.tms.circuit import CircuitBreaker
from carrier_api.tms.client import TmsClient
from carrier_api.tms.metrics import TmsMetrics
from carrier_api.tms.models import LoadDetail
from carrier_api.tms.protocol import parse_response
from carrier_api.tms.schema import GET_FIELDS
from tests.fakes import FakeClock, RecordingWriter
from tests.integration.conftest import FAKE_TOKEN

MC = "765432"


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def writer():
    return RecordingWriter()


@pytest.fixture
def client(fake_tms, clock):
    return TmsClient(
        "127.0.0.1", fake_tms.port, FAKE_TOKEN, metrics=TmsMetrics(), circuit=CircuitBreaker(clock),
        connect_timeout_s=0.5, attempt_timeout_s=0.3, backoff_s=(0.01,),
    )


@pytest.fixture
def service(client, writer, clock):
    return BookingService(client, writer, clock, deadline_s=1.0)


def detail_for(fake_tms, load_id: str) -> LoadDetail:
    """Build the LoadDetail exactly as the TMS would return it, without a TMS request."""
    line = fake_tms._record(fake_tms._loads[load_id], (*GET_FIELDS, "MAX_BUY"))
    (record,) = parse_response("LOAD_GET", (line + "\r\nEND\r\n").encode())
    return LoadDetail.from_record(record)


def book_requests(fake_tms) -> list[str]:
    return [r for r in fake_tms.requests if r.startswith("CMD:LOAD_BOOK")]


async def test_book_success_reserved(service, fake_tms, writer):
    detail = detail_for(fake_tms, "LD09001")
    outcome = await service.book("r1", MC, detail, 2300)
    assert outcome.status == "reserved"
    assert outcome.booking_ref.startswith("BR")
    assert service.ledger["LD09001"] == "r1"
    (row,) = writer.rows("bookings")
    assert (row["status"], row["call_id"], row["load_id"], row["agreed_rate"], row["posted_rate"]) == (
        "reserved", "r1", "LD09001", 2300, 2150,
    )
    assert row["mc_number"] == MC


async def test_book_same_call_twice_is_idempotent(service, fake_tms, writer):
    detail = detail_for(fake_tms, "LD09001")
    first = await service.book("r1", MC, detail, 2300)
    second = await service.book("r1", MC, detail, 2300)
    assert second == first
    assert len(book_requests(fake_tms)) == 1
    assert len(writer.rows("bookings")) == 1


async def test_book_load_booked_by_other_call_is_covered(client, writer, clock, fake_tms):
    service = BookingService(client, writer, clock, ledger={"LD09001": "other-call"}, deadline_s=1.0)
    outcome = await service.book("r1", MC, detail_for(fake_tms, "LD09001"), 2300)
    assert outcome.status == "covered"
    assert book_requests(fake_tms) == []


@pytest.mark.faults(["partial"])
async def test_partial_then_already_booked_is_reserved_pending(service, fake_tms):
    outcome = await service.book("r1", MC, detail_for(fake_tms, "LD09002"), 1900)
    assert outcome.status == "reserved_pending"
    assert outcome.booking_ref is None
    assert service.ledger["LD09002"] == "r1"


@pytest.mark.faults(["hang"] * 20)
async def test_all_faults_is_reserved_pending(service, fake_tms):
    outcome = await service.book("r1", MC, detail_for(fake_tms, "LD09004"), 3500)
    assert outcome.status == "reserved_pending"
    assert service.ledger["LD09004"] == "r1"


async def test_first_attempt_already_booked_is_covered(service, fake_tms):
    fake_tms.bookings["LD09002"] = ("999999", 1850)
    outcome = await service.book("r1", MC, detail_for(fake_tms, "LD09002"), 1900)
    assert outcome.status == "covered"
    assert "LD09002" not in service.ledger


async def test_unknown_load_is_covered(service, fake_tms):
    ghost = replace(detail_for(fake_tms, "LD09001"), load_id="LD99999")
    outcome = await service.book("r1", MC, ghost, 2200)
    assert outcome.status == "covered"


async def test_invalid_rate_is_failed(service, fake_tms, writer):
    fake_tms.invalid_rate_rule = lambda rate, posted, max_buy: rate > posted
    outcome = await service.book("r1", MC, detail_for(fake_tms, "LD09001"), 2300)
    assert (outcome.status, outcome.tms_error) == ("failed", "INVALID_RATE")
    assert writer.rows("bookings")[0]["status"] == "failed"


async def test_never_books_above_ceiling(service, fake_tms):
    detail = replace(detail_for(fake_tms, "LD09001"), max_buy=2450)
    outcome = await service.book("r1", MC, detail, 5000)
    assert (outcome.status, outcome.tms_error) == ("failed", "CEILING_GUARD")
    assert book_requests(fake_tms) == []


async def test_missing_max_buy_uses_posted_as_ceiling(service, fake_tms):
    detail = replace(detail_for(fake_tms, "LD09001"), max_buy=None)
    above = await service.book("r1", MC, detail, 2200)
    assert (above.status, above.tms_error) == ("failed", "CEILING_GUARD")
    at_posted = await service.book("r1", MC, detail, 2150)
    assert at_posted.status == "reserved"


async def test_max_buy_below_posted_uses_posted_as_ceiling(service, fake_tms):
    # Matches the engine (spec §11): with MAX_BUY at or under RATE, the ceiling is the posted rate.
    detail = replace(detail_for(fake_tms, "LD09001"), max_buy=2000)
    outcome = await service.book("r1", MC, detail, 2150)
    assert outcome.status == "reserved"


async def test_tms_unavailable_is_failed_and_can_be_retried(service, client, fake_tms):
    detail = detail_for(fake_tms, "LD09001")
    client.circuit.force_open("maintenance")
    first = await service.book("r1", MC, detail, 2300)
    assert (first.status, first.tms_error) == ("failed", "TMS_UNAVAILABLE")
    client.circuit.clear_force()
    second = await service.book("r1", MC, detail, 2300)
    assert second.status == "reserved"
