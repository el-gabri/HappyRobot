"""Typed views of TMS records, and the LOAD_QUERY filter builder."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

CHICAGO = ZoneInfo("America/Chicago")


def parse_tms_datetime(value: str) -> datetime:
    """TMS timestamps carry no zone; the brokerage's TMS runs on Chicago time."""
    return datetime.strptime(value, "%Y%m%d%H%M%S").replace(tzinfo=CHICAGO)


@dataclass(frozen=True)
class Load:
    load_id: str
    orig_city: str
    orig_state: str
    orig_zip: str
    dest_city: str
    dest_state: str
    dest_zip: str
    pickup_at: datetime
    equipment: str
    rate: int
    miles: int
    status: str

    @classmethod
    def _base_kwargs(cls, rec: dict[str, str]) -> dict:
        return dict(
            load_id=rec["LOAD_ID"],
            orig_city=rec["ORIG_CITY"],
            orig_state=rec["ORIG_STATE"],
            orig_zip=rec["ORIG_ZIP"],
            dest_city=rec["DEST_CITY"],
            dest_state=rec["DEST_STATE"],
            dest_zip=rec["DEST_ZIP"],
            pickup_at=parse_tms_datetime(rec["PICKUP_DT"]),
            equipment=rec["EQTYPE"],
            rate=int(rec["RATE"]),
            miles=int(rec["MILES"]),
            status=rec["STATUS"],
        )

    @classmethod
    def from_record(cls, rec: dict[str, str]) -> "Load":
        return cls(**cls._base_kwargs(rec))


@dataclass(frozen=True)
class LoadDetail(Load):
    delivery_at: datetime
    weight: int
    commodity: str
    pieces: int
    dims: str
    notes: str
    # The ceiling. Server-side only: never serialized to the agent.
    max_buy: int | None = None

    @classmethod
    def from_record(cls, rec: dict[str, str]) -> "LoadDetail":
        max_buy = rec.get("MAX_BUY")
        return cls(
            **cls._base_kwargs(rec),
            delivery_at=parse_tms_datetime(rec["DELIVERY_DT"]),
            weight=int(rec["WEIGHT"]),
            commodity=rec["COMMODITY"],
            pieces=int(rec["PIECES"]),
            dims=rec["DIMS"],
            notes=rec["NOTES"],
            max_buy=int(max_buy) if max_buy else None,
        )


@dataclass(frozen=True)
class BookingConfirmation:
    load_id: str
    booking_ref: str
    status: str
    booked_at: datetime | None

    @classmethod
    def from_record(cls, rec: dict[str, str]) -> "BookingConfirmation":
        stamp = rec.get("TIMESTAMP", "")
        booked_at = None
        if len(stamp) == 14:
            # The TMS documents booking timestamps as UTC.
            booked_at = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
        return cls(
            load_id=rec["LOAD_ID"],
            booking_ref=rec["BOOKING_REF"],
            status=rec["STATUS"],
            booked_at=booked_at,
        )


@dataclass(frozen=True)
class LoadQuery:
    orig_city: str | None = None
    orig_state: str | None = None
    orig_zip: str | None = None
    dest_city: str | None = None
    dest_state: str | None = None
    dest_zip: str | None = None
    equipment: str | None = None
    pickup_date: date | None = None
    max_results: int = 25

    def to_fields(self) -> dict[str, str]:
        candidates = {
            "ORIG_CITY": self.orig_city,
            "ORIG_STATE": self.orig_state,
            "ORIG_ZIP": self.orig_zip,
            "DEST_CITY": self.dest_city,
            "DEST_STATE": self.dest_state,
            "DEST_ZIP": self.dest_zip,
            "EQTYPE": self.equipment,
            "PICKUP_DATE": self.pickup_date.strftime("%Y%m%d") if self.pickup_date else None,
        }
        fields = {key: value for key, value in candidates.items() if value}
        if not fields:
            raise ValueError("LOAD_QUERY needs at least one filter")
        fields["MAX_RESULTS"] = str(self.max_results)
        return fields
