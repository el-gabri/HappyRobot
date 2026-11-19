"""Reserve an agreed load in the TMS and reconcile ambiguous results.

Bookings are keyed to our TMS token, so ALREADY_BOOKED can mean "someone else
(an earlier call) got it" or "our own previous attempt went through but its
reply was lost". The ledger (mirrored in Twin `bookings`) tells them apart.
"""

import logging
import uuid
from dataclasses import dataclass
from typing import Literal

from carrier_api.clock import Clock
from carrier_api.tms.client import TmsClient
from carrier_api.tms.errors import (
    CeilingGuardError,
    TmsAlreadyBooked,
    TmsBookingAmbiguous,
    TmsError,
    TmsInvalidRate,
    TmsServerError,
    TmsUnavailable,
    TmsUnknownLoad,
)
from carrier_api.tms.models import LoadDetail

log = logging.getLogger(__name__)

BookingStatus = Literal["reserved", "reserved_pending", "covered", "failed"]


@dataclass(frozen=True)
class BookingOutcome:
    status: BookingStatus
    booking_ref: str | None
    tms_error: str | None


class BookingService:
    def __init__(
        self,
        client: TmsClient,
        writer,
        clock: Clock,
        ledger: dict[str, str] | None = None,
        deadline_s: float = 8.0,
    ) -> None:
        self._client = client
        self._writer = writer
        self._clock = clock
        self.ledger: dict[str, str] = dict(ledger or {})  # load_id -> call_id that reserved it
        self._deadline = deadline_s
        self._outcomes: dict[tuple[str, str], BookingOutcome] = {}

    async def book(self, call_id: str, mc: str, detail: LoadDetail, agreed_rate: int) -> BookingOutcome:
        key = (call_id, detail.load_id)
        if key in self._outcomes:
            return self._outcomes[key]
        owner = self.ledger.get(detail.load_id)
        if owner is not None and owner != call_id:
            return await self._finish(key, mc, detail, agreed_rate, BookingOutcome("covered", None, None))

        outcome = await self._attempt(call_id, mc, detail, agreed_rate)
        if outcome.status in ("reserved", "reserved_pending"):
            self.ledger[detail.load_id] = call_id
        return await self._finish(key, mc, detail, agreed_rate, outcome)

    async def _attempt(self, call_id: str, mc: str, detail: LoadDetail, agreed_rate: int) -> BookingOutcome:
        # Same ceiling as the engine (spec §11): MAX_BUY, or the posted rate when MAX_BUY is missing or below it.
        ceiling = max(detail.rate, detail.max_buy or 0)
        try:
            confirmation = await self._client.book(
                detail.load_id, mc, agreed_rate, max_allowed=ceiling, deadline_s=self._deadline
            )
        except CeilingGuardError:
            log.error("refused to book %s for call %s above the ceiling", detail.load_id, call_id)
            return BookingOutcome("failed", None, "CEILING_GUARD")
        except TmsAlreadyBooked as exc:
            if exc.after_fault and detail.load_id not in self.ledger:
                return BookingOutcome("reserved_pending", None, "ALREADY_BOOKED_AFTER_FAULT")
            return BookingOutcome("covered", None, None)
        except TmsUnknownLoad:
            return BookingOutcome("covered", None, None)
        except TmsBookingAmbiguous:
            return BookingOutcome("reserved_pending", None, "AMBIGUOUS")
        except TmsInvalidRate:
            return BookingOutcome("failed", None, "INVALID_RATE")
        except TmsUnavailable:
            return BookingOutcome("failed", None, "TMS_UNAVAILABLE")
        except TmsServerError as exc:
            return BookingOutcome("failed", None, exc.code)
        except TmsError as exc:
            return BookingOutcome("failed", None, type(exc).__name__)
        return BookingOutcome("reserved", confirmation.booking_ref, None)

    async def _finish(
        self, key: tuple[str, str], mc: str, detail: LoadDetail, agreed_rate: int, outcome: BookingOutcome
    ) -> BookingOutcome:
        # Failed attempts are not cached, so a retry (e.g. after maintenance) can still succeed.
        if outcome.status != "failed":
            self._outcomes[key] = outcome
        await self._writer.write_now(
            "insert",
            "bookings",
            values={
                "booking_id": str(uuid.uuid4()),
                "booking_ref": outcome.booking_ref,
                "call_id": key[0],
                "load_id": detail.load_id,
                "mc_number": mc,
                "agreed_rate": agreed_rate,
                "posted_rate": detail.rate,
                "status": outcome.status,
                "tms_error": outcome.tms_error,
                "created_at": self._clock.now(),
            },
        )
        return outcome
