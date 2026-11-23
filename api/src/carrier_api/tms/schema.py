"""Field layout of the legacy TMS, as observed on the live wire (2026-11-18).

Widths come from the live server, not the handbook samples (which differ).
Change a width here and every parser follows.
"""

import re
from collections.abc import Callable
from datetime import datetime

EQUIPMENT_TYPES: tuple[str, ...] = ("DRY_VAN", "REEFER", "FLATBED", "STEP_DECK", "POWER_ONLY")

FIELD_WIDTHS: dict[str, int] = {
    "LOAD_ID": 12,
    "ORIG_CITY": 30,
    "ORIG_STATE": 2,
    "ORIG_ZIP": 5,
    "DEST_CITY": 30,
    "DEST_STATE": 2,
    "DEST_ZIP": 5,
    "PICKUP_DT": 14,
    "DELIVERY_DT": 14,
    "EQTYPE": 10,
    "RATE": 8,
    "WEIGHT": 8,
    "COMMODITY": 30,
    "PIECES": 6,
    "MILES": 6,
    "DIMS": 30,
    "NOTES": 120,
    "STATUS": 8,
    "MAX_BUY": 8,
}

QUERY_FIELDS: tuple[str, ...] = (
    "LOAD_ID", "ORIG_CITY", "ORIG_STATE", "ORIG_ZIP", "DEST_CITY", "DEST_STATE", "DEST_ZIP",
    "PICKUP_DT", "EQTYPE", "RATE", "MILES", "STATUS",
)
GET_FIELDS: tuple[str, ...] = (
    "LOAD_ID", "ORIG_CITY", "ORIG_STATE", "ORIG_ZIP", "DEST_CITY", "DEST_STATE", "DEST_ZIP",
    "PICKUP_DT", "DELIVERY_DT", "EQTYPE", "RATE", "WEIGHT", "COMMODITY", "PIECES", "MILES",
    "DIMS", "NOTES", "STATUS",
)
GET_OPTIONAL_FIELDS: tuple[str, ...] = ("MAX_BUY",)
# Booking-response widths are not yet known, so LOAD_BOOK records are not width-checked.
BOOK_FIELDS: tuple[str, ...] = ("LOAD_ID", "BOOKING_REF", "STATUS", "TIMESTAMP")

REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "LOAD_QUERY": QUERY_FIELDS,
    "LOAD_GET": GET_FIELDS,
    "LOAD_BOOK": BOOK_FIELDS,
}
OPTIONAL_FIELDS: dict[str, tuple[str, ...]] = {"LOAD_GET": GET_OPTIONAL_FIELDS}
WIDTH_CHECKED_COMMANDS = frozenset({"LOAD_QUERY", "LOAD_GET"})


def _pattern(regex: str) -> Callable[[str], bool]:
    compiled = re.compile(regex)
    return lambda value: compiled.fullmatch(value) is not None


def _tms_datetime(value: str) -> bool:
    if not re.fullmatch(r"\d{14}", value):
        return False
    try:
        datetime.strptime(value, "%Y%m%d%H%M%S")
    except ValueError:
        return False
    return True


def _printable(value: str) -> bool:
    return all(32 <= ord(ch) <= 126 for ch in value)


_digits = _pattern(r"\d+")
_upper_ident = _pattern(r"[A-Z_]+")

VALIDATORS: dict[str, Callable[[str], bool]] = {
    "LOAD_ID": _pattern(r"LD\d+"),
    "ORIG_STATE": _pattern(r"[A-Z]{2}"),
    "DEST_STATE": _pattern(r"[A-Z]{2}"),
    "ORIG_ZIP": _pattern(r"\d{5}"),
    "DEST_ZIP": _pattern(r"\d{5}"),
    "PICKUP_DT": _tms_datetime,
    "DELIVERY_DT": _tms_datetime,
    "RATE": _digits,
    "MILES": _digits,
    "WEIGHT": _digits,
    "PIECES": _digits,
    "MAX_BUY": _digits,
    "EQTYPE": _upper_ident,
    "STATUS": _upper_ident,
    "ORIG_CITY": _printable,
    "DEST_CITY": _printable,
    "COMMODITY": _printable,
    "DIMS": _printable,
    "NOTES": _printable,
    "BOOKING_REF": _pattern(r"[ -~]+"),
    "TIMESTAMP": _digits,
}
