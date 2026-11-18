"""Verification results and the agent-facing copy for each outcome."""

from dataclasses import dataclass
from typing import Literal, Protocol

ReasonCode = Literal[
    "ELIGIBLE",
    "NOT_FOUND",
    "NOT_AUTHORIZED",
    "NO_ACTIVE_AUTHORITY",
    "INACTIVE",
    "OUT_OF_SERVICE",
    "BLOCKED",
    "FMCSA_UNAVAILABLE",
]

_NO_AUTHORITY = (
    "FMCSA doesn't show active operating authority for that MC, so I can't book you on a load today. "
    "Once that's updated, give us a call back."
)

REASON_SAY_HINTS: dict[str, str] = {
    "ELIGIBLE": "Thanks, I've got {legal_name}.",
    "NOT_FOUND": "I couldn't find that MC number with FMCSA. Could you read it to me again?",
    "NOT_AUTHORIZED": _NO_AUTHORITY,
    "NO_ACTIVE_AUTHORITY": _NO_AUTHORITY,
    "INACTIVE": _NO_AUTHORITY,
    "OUT_OF_SERVICE": "FMCSA shows that MC as out of service, so I can't book you on a load today.",
    "BLOCKED": "I'm not able to book loads with that MC. Someone from our team can follow up with you.",
    "FMCSA_UNAVAILABLE": "I can't reach FMCSA to verify right now. I'll have a rep call you back shortly.",
}


@dataclass(frozen=True)
class Eligibility:
    eligible: bool
    reason_code: str
    legal_name: str | None
    dot_number: int | None
    snapshot: dict | None


@dataclass(frozen=True)
class ContactOption:
    channel: Literal["email", "sms"]
    destination: str  # server-side only; the agent only ever sees `masked`
    masked: str
    source: Literal["ops_verified", "fmcsa_census"]


@dataclass(frozen=True)
class CarrierRecord:
    """A row of the brokerage's own carrier master (Twin `carriers`)."""

    mc_number: str
    dot_number: int | None
    legal_name: str | None
    contact_email: str | None
    contact_phone: str | None
    contact_source: str | None
    status: str
    block_reason: str | None


@dataclass(frozen=True)
class VerifiedCarrier:
    eligibility: Eligibility
    contacts: list[ContactOption]
    existing_record: CarrierRecord | None


class CarrierRepo(Protocol):
    async def get(self, mc: str) -> CarrierRecord | None: ...


class FmcsaUnavailable(Exception):
    """QCMobile could not be reached or answered with an error after retries."""
