import asyncio
import time

import pytest

from carrier_api.tms.protocol import parse_response
from carrier_api.tms.schema import EQUIPMENT_TYPES
from fake_tms.server import load_default_board


async def raw_request(port: int, line: bytes, timeout: float = 2.0) -> bytes:
    """Send one request line and read until the server closes or the timeout passes."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(line)
    await writer.drain()
    buf = b""
    try:
        while True:
            chunk = await asyncio.wait_for(reader.read(65536), timeout=timeout)
            if not chunk:
                break
            buf += chunk
    except TimeoutError:
        pass
    finally:
        writer.close()
    return buf


def test_board_fixture_covers_every_equipment_type():
    board = load_default_board()
    assert len(board) == 12
    for equipment in EQUIPMENT_TYPES:
        assert sum(1 for load in board if load["equipment"] == equipment) >= 2
    assert sum(1 for load in board if load["pickup_in_hours"] < 0) == 2


async def test_query_frames_parse_with_production_parser(fake_tms):
    raw = await raw_request(fake_tms.port, b"CMD:LOAD_QUERY|AUTH:test-token|EQTYPE:REEFER|MAX_RESULTS:10\r\n")
    records = parse_response("LOAD_QUERY", raw)
    assert records
    assert all(rec["EQTYPE"] == "REEFER" for rec in records)


async def test_get_includes_max_buy(fake_tms):
    board = load_default_board()
    load_id = board[0]["load_id"]
    raw = await raw_request(fake_tms.port, f"CMD:LOAD_GET|AUTH:test-token|LOAD_ID:{load_id}\r\n".encode())
    (rec,) = parse_response("LOAD_GET", raw)
    assert int(rec["MAX_BUY"]) == board[0]["max_buy"]


async def test_book_twice_returns_already_booked(fake_tms):
    load_id = load_default_board()[0]["load_id"]
    line = f"CMD:LOAD_BOOK|AUTH:test-token|LOAD_ID:{load_id}|MC_NUM:133655|AGREED_RATE:1000\r\n".encode()
    first = await raw_request(fake_tms.port, line)
    (rec,) = parse_response("LOAD_BOOK", first)
    assert rec["BOOKING_REF"].startswith("BR")
    second = await raw_request(fake_tms.port, line)
    assert second.startswith(b"ERR|CODE:ALREADY_BOOKED")


@pytest.mark.faults(["partial"])
async def test_scripted_partial_on_book_commits_booking(fake_tms):
    load_id = load_default_board()[1]["load_id"]
    line = f"CMD:LOAD_BOOK|AUTH:test-token|LOAD_ID:{load_id}|MC_NUM:133655|AGREED_RATE:1000\r\n".encode()
    raw = await raw_request(fake_tms.port, line)
    assert b"END" not in raw
    assert fake_tms.bookings[load_id] == ("133655", 1000)


@pytest.mark.faults(["hang"])
async def test_echo_is_never_faulted(fake_tms):
    start = time.monotonic()
    raw = await raw_request(fake_tms.port, b"CMD:DEBUG_ECHO|AUTH:test-token|MSG:HELLO\r\n")
    assert time.monotonic() - start < 0.5
    assert parse_response("DEBUG_ECHO", raw) == [{"FIELDS_PARSED": "3", "MSG": "HELLO"}]


async def test_missing_filter_is_missing_field(fake_tms):
    raw = await raw_request(fake_tms.port, b"CMD:LOAD_QUERY|AUTH:test-token|PICKUP_DT:20261125\r\n")
    assert raw == b"ERR|CODE:MISSING_FIELD|MSG:At least one filter required\r\n"


async def test_bad_auth_is_auth_failed(fake_tms):
    raw = await raw_request(fake_tms.port, b"CMD:DEBUG_ECHO|AUTH:bogus|MSG:HELLO\r\n")
    assert raw == b"ERR|CODE:AUTH_FAILED|MSG:Invalid or missing auth token\r\n"


async def test_requests_are_recorded_with_auth_redacted(fake_tms):
    await raw_request(fake_tms.port, b"CMD:DEBUG_ECHO|AUTH:test-token|MSG:HELLO\r\n")
    assert fake_tms.requests == ["CMD:DEBUG_ECHO|AUTH:***|MSG:HELLO"]


@pytest.mark.faults(["malformed"])
async def test_scripted_malformed_is_detected_by_parser(fake_tms):
    from carrier_api.tms.errors import TmsFault

    raw = await raw_request(fake_tms.port, b"CMD:LOAD_QUERY|AUTH:test-token|EQTYPE:FLATBED\r\n")
    with pytest.raises(TmsFault) as exc:
        parse_response("LOAD_QUERY", raw)
    assert exc.value.kind == "malformed"
