from datetime import date, datetime

import pytest

from carrier_api.tms.errors import (
    TmsAlreadyBooked,
    TmsAuthFailed,
    TmsClientError,
    TmsFault,
    TmsInvalidRate,
    TmsRetryable,
    TmsUnknownLoad,
)
from carrier_api.tms.models import CHICAGO, Load, LoadDetail, LoadQuery
from carrier_api.tms.protocol import encode_request, is_complete, parse_response
from carrier_api.tms.schema import FIELD_WIDTHS
from tests.unit.tms_wire_samples import (
    BAD_RATE,
    DUPLICATE,
    GET_LD01146_BLANK_NOTES,
    GET_LD01164,
    GET_NO_MAX_BUY,
    INJECTED,
    JUNK,
    QUERY_PARTIAL,
    QUERY_TWO,
    SHORT_WIDTH,
    UNKNOWN_KEY,
)


def test_field_widths_match_live_wire():
    assert FIELD_WIDTHS == {
        "LOAD_ID": 12, "ORIG_CITY": 30, "ORIG_STATE": 2, "ORIG_ZIP": 5, "DEST_CITY": 30,
        "DEST_STATE": 2, "DEST_ZIP": 5, "PICKUP_DT": 14, "DELIVERY_DT": 14, "EQTYPE": 10,
        "RATE": 8, "WEIGHT": 8, "COMMODITY": 30, "PIECES": 6, "MILES": 6, "DIMS": 30,
        "NOTES": 120, "STATUS": 8, "MAX_BUY": 8,
    }


def test_encode_request_exact_bytes():
    assert encode_request("LOAD_GET", "tok", {"LOAD_ID": "LD01146"}) == (
        b"CMD:LOAD_GET|AUTH:tok|LOAD_ID:LD01146\r\n"
    )


@pytest.mark.parametrize("bad", ["Dallas|X", "a\r\nb", "café"])
def test_encode_rejects_unsafe_values(bad):
    with pytest.raises(ValueError):
        encode_request("LOAD_QUERY", "tok", {"ORIG_CITY": bad})


def test_encode_rejects_overlong_line():
    with pytest.raises(ValueError):
        encode_request("LOAD_QUERY", "tok", {"ORIG_CITY": "x" * 5000})


def test_parse_query_real_lines():
    recs = parse_response("LOAD_QUERY", QUERY_TWO)
    assert len(recs) == 2
    assert recs[0]["RATE"] == "523"
    assert recs[0]["ORIG_CITY"] == "Baltimore"
    assert recs[1]["DEST_CITY"] == "Denver"


def test_parse_get_with_max_buy():
    (rec,) = parse_response("LOAD_GET", GET_LD01164)
    assert rec["MAX_BUY"] == "4072"
    assert rec["NOTES"] == "Lumper on receiver. Driver pays, will reimburse with receipt."
    assert rec["DIMS"] == "49ft x 8ft x 9ft"


def test_parse_get_blank_notes():
    (rec,) = parse_response("LOAD_GET", GET_LD01146_BLANK_NOTES)
    assert rec["NOTES"] == ""


def test_parse_get_without_max_buy():
    (rec,) = parse_response("LOAD_GET", GET_NO_MAX_BUY)
    assert "MAX_BUY" not in rec


def test_parse_missing_end_is_partial():
    with pytest.raises(TmsFault) as exc:
        parse_response("LOAD_QUERY", QUERY_PARTIAL)
    assert exc.value.kind == "partial"


def test_parse_junk_line_is_malformed():
    with pytest.raises(TmsFault) as exc:
        parse_response("LOAD_QUERY", JUNK)
    assert exc.value.kind == "malformed"


def test_parse_injected_token_is_malformed():
    with pytest.raises(TmsFault) as exc:
        parse_response("LOAD_QUERY", INJECTED)
    assert exc.value.kind == "malformed"


def test_parse_short_width_is_malformed():
    with pytest.raises(TmsFault) as exc:
        parse_response("LOAD_QUERY", SHORT_WIDTH)
    assert exc.value.kind == "malformed"


def test_parse_non_numeric_rate_is_malformed():
    with pytest.raises(TmsFault) as exc:
        parse_response("LOAD_QUERY", BAD_RATE)
    assert exc.value.kind == "malformed"


def test_parse_duplicate_load_id_is_malformed():
    with pytest.raises(TmsFault) as exc:
        parse_response("LOAD_QUERY", DUPLICATE)
    assert exc.value.kind == "malformed"


def test_parse_missing_required_field_is_malformed():
    with pytest.raises(TmsFault) as exc:
        parse_response("LOAD_GET", GET_LD01164.replace(b"|PIECES:21    ", b""))
    assert exc.value.kind == "malformed"


def test_unknown_well_formed_key_is_tolerated():
    (rec,) = parse_response("LOAD_QUERY", UNKNOWN_KEY)
    assert rec["FOO"] == "BAR"


def test_parse_empty_result():
    assert parse_response("LOAD_QUERY", b"END\r\n") == []


@pytest.mark.parametrize(
    "code,exc",
    [
        ("UNKNOWN_LOAD", TmsUnknownLoad),
        ("ALREADY_BOOKED", TmsAlreadyBooked),
        ("INVALID_RATE", TmsInvalidRate),
        ("AUTH_FAILED", TmsAuthFailed),
        ("MISSING_FIELD", TmsClientError),
        ("UNKNOWN_CMD", TmsClientError),
        ("MALFORMED", TmsClientError),
        ("SERVER_ERROR", TmsRetryable),
        ("SOMETHING_NEW", TmsRetryable),
    ],
)
def test_err_lines_map_to_exceptions(code, exc):
    with pytest.raises(exc) as raised:
        parse_response("LOAD_GET", f"ERR|CODE:{code}|MSG:load not found\r\n".encode())
    assert raised.value.code == code
    assert raised.value.message == "load not found"


def test_already_booked_defaults_after_fault_false():
    with pytest.raises(TmsAlreadyBooked) as raised:
        parse_response("LOAD_BOOK", b"ERR|CODE:ALREADY_BOOKED|MSG:load not available\r\n")
    assert raised.value.after_fault is False


def test_parse_book_success():
    raw = b"LOAD_ID:LD01164     |BOOKING_REF:BR00000000091277|STATUS:BOOKED |TIMESTAMP:20261118193122\r\nEND\r\n"
    (rec,) = parse_response("LOAD_BOOK", raw)
    assert rec["BOOKING_REF"] == "BR00000000091277"
    assert rec["STATUS"] == "BOOKED"


def test_parse_echo():
    assert parse_response("DEBUG_ECHO", b"ECHO|AUTH:OK|FIELDS_PARSED:3|MSG:HELLO\r\nEND\r\n") == [
        {"FIELDS_PARSED": "3", "MSG": "HELLO"}
    ]


def test_is_complete():
    assert is_complete(QUERY_TWO) is True
    assert is_complete(QUERY_TWO[:-5]) is False
    assert is_complete(b"ERR|CODE:X|MSG:y\r\n") is True
    assert is_complete(b"ERR|CODE:X|MSG:y") is False
    assert is_complete(b"") is False


def test_load_from_record_types():
    (rec, _) = parse_response("LOAD_QUERY", QUERY_TWO)
    load = Load.from_record(rec)
    assert load.pickup_at == datetime(2026, 11, 22, 18, 44, tzinfo=CHICAGO)
    assert load.rate == 523
    assert load.miles == 168
    assert load.equipment == "DRY_VAN"


def test_load_detail_from_record_types():
    (rec,) = parse_response("LOAD_GET", GET_LD01164)
    detail = LoadDetail.from_record(rec)
    assert detail.max_buy == 4072
    assert detail.weight == 29680
    assert detail.pieces == 21
    assert detail.delivery_at == datetime(2026, 11, 28, 15, 56, tzinfo=CHICAGO)
    (rec_no_max,) = parse_response("LOAD_GET", GET_NO_MAX_BUY)
    assert LoadDetail.from_record(rec_no_max).max_buy is None


def test_load_query_requires_a_filter():
    with pytest.raises(ValueError):
        LoadQuery().to_fields()
    assert LoadQuery(equipment="REEFER", pickup_date=date(2026, 11, 25)).to_fields() == {
        "EQTYPE": "REEFER",
        "PICKUP_DATE": "20261125",
        "MAX_RESULTS": "25",
    }
    assert LoadQuery(orig_state="GA", dest_state="TX", equipment="DRY_VAN", max_results=5).to_fields() == {
        "ORIG_STATE": "GA",
        "DEST_STATE": "TX",
        "EQTYPE": "DRY_VAN",
        "MAX_RESULTS": "5",
    }
