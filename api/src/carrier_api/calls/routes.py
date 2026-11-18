"""/v1/calls/{call_id}/... — the tools the HappyRobot voice agent calls.

Each handler runs under the call's lock, replays an identical request made
within 5 s (webhook retries), and returns HTTP 200 with ok=true/false.
"""

import re
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from carrier_api.auth import require_workflow
from carrier_api.calls.outcomes import Outcome
from carrier_api.calls.state import CallState, CallStatus
from carrier_api.deps import Deps
from carrier_api.errors import SAY_HINTS, DomainError, ErrorCode
from carrier_api.fmcsa.models import REASON_SAY_HINTS, VerifiedCarrier
from carrier_api.models import (
    ChannelOut,
    OtpSendIn,
    OtpSendOut,
    OtpVerifyIn,
    OtpVerifyOut,
    VerifyCarrierIn,
    VerifyCarrierOut,
)
from carrier_api.otp.sender import DeliveryFailed
from carrier_api.otp.service import McRateLimited, NoActiveChallenge, OtpLocked, ResendLimit
from carrier_api.text import clean_text, normalize_mc

router = APIRouter(prefix="/v1/calls", dependencies=[Depends(require_workflow)])

_CALL_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_ENVIRONMENTS = frozenset({"development", "staging", "production"})
_CHANNEL_ALIASES = {
    "sms": "sms", "text": "sms", "txt": "sms", "phone": "sms", "text message": "sms",
    "email": "email", "e-mail": "email", "mail": "email",
}
_CHANNEL_LABEL = {"email": "email", "sms": "text"}

Handler = Callable[[Deps, CallState], Awaitable[dict]]


def _context(request: Request) -> tuple[str, str | None]:
    environment = (request.headers.get("x-call-environment") or "").strip().lower()
    if environment not in _ENVIRONMENTS:
        environment = "production"
    return environment, clean_text(request.headers.get("x-call-run-url"), 200)


async def _run(request: Request, call_id: str, route: str, payload: dict, handler: Handler) -> JSONResponse:
    if not _CALL_ID.fullmatch(call_id):
        return JSONResponse(DomainError(ErrorCode.VALIDATION, "invalid call id").to_body())
    deps: Deps = request.app.state.deps
    environment, run_url = _context(request)
    async with deps.store.lock(call_id):
        replay = deps.store.recall(call_id, route, payload)
        if replay is not None:
            return JSONResponse(replay)
        state = await deps.store.get_or_load(call_id, environment, run_url)
        try:
            body = await handler(deps, state)
        except DomainError as exc:
            body = exc.to_body()
        deps.store.remember(call_id, route, payload, body)
        return JSONResponse(body)


# --- verify-carrier ---------------------------------------------------------------
def _channels(state: CallState) -> list[ChannelOut]:
    return [ChannelOut(channel=c.channel, masked=c.masked) for c in state.contacts]


def _eligible_hint(name: str | None) -> str:
    return REASON_SAY_HINTS["ELIGIBLE"].format(legal_name=name or "your company")


def _write_carrier(deps: Deps, mc: str, verified: VerifiedCarrier) -> None:
    eligibility = verified.eligibility
    if not deps.carriers_writer_enabled or eligibility.snapshot is None:
        return
    now = deps.clock.now()
    if verified.existing_record is None:
        email = next((c.destination for c in verified.contacts if c.channel == "email"), None)
        phone = next((c.destination for c in verified.contacts if c.channel == "sms"), None)
        deps.writer.enqueue_insert(
            "carriers",
            {
                "mc_number": mc,
                "dot_number": eligibility.dot_number,
                "legal_name": eligibility.legal_name,
                "contact_email": email,
                "contact_phone": phone,
                "contact_source": "fmcsa_census" if (email or phone) else None,
                "status": "active",
                "fmcsa_snapshot": eligibility.snapshot,
                "last_verified_at": now,
                "updated_by": "system",
                "updated_at": now,
            },
        )
    else:
        deps.writer.enqueue_update(
            "carriers",
            {"mc_number": mc},
            {"fmcsa_snapshot": eligibility.snapshot, "last_verified_at": now, "updated_at": now},
        )


async def _verify_carrier(deps: Deps, state: CallState, body: VerifyCarrierIn) -> dict:
    deps.store.require(state, CallStatus.NEW)  # rejects a call that has already ended
    try:
        mc = normalize_mc("" if body.mc_number is None else str(body.mc_number))
    except ValueError:
        raise DomainError(
            ErrorCode.VALIDATION, "invalid MC number", say_hint="Could you repeat your MC number, digits only?"
        ) from None

    if state.mc_number == mc and state.fmcsa_status == "ELIGIBLE" and state.status >= CallStatus.CARRIER_VERIFIED:
        # Asked again for the same carrier: answer from state, never downgrade progress.
        return VerifyCarrierOut(
            eligible=True, reason_code="ELIGIBLE", say_hint=_eligible_hint(state.carrier_name),
            carrier_name=state.carrier_name, otp_channels=_channels(state),
        ).model_dump()
    if state.mc_number is not None and state.mc_number != mc:
        previous = state.mc_number
        deps.otp.reset(state.call_id)
        deps.store.reset_for_new_mc(state)
        await deps.store.record(state, "mc_changed", actor="carrier", detail={"from": previous, "to": mc})

    verified = await deps.verifier.verify(mc)
    eligibility = verified.eligibility
    state.mc_number = mc
    state.dot_number = eligibility.dot_number
    state.carrier_name = eligibility.legal_name
    state.fmcsa_status = eligibility.reason_code
    state.contacts = list(verified.contacts)
    _write_carrier(deps, mc, verified)
    updates = {
        "mc_number": mc,
        "dot_number": eligibility.dot_number,
        "carrier_name": eligibility.legal_name,
        "fmcsa_status": eligibility.reason_code,
    }

    if eligibility.eligible:
        state.status = max(state.status, CallStatus.CARRIER_VERIFIED)
        if state.contacts:
            state.outcome = None
            await deps.store.record(
                state, "carrier_verified", detail={"mc_number": mc, "channels": [c.channel for c in state.contacts]},
                call_updates={**updates, "outcome": None},
            )
            hint = _eligible_hint(eligibility.legal_name)
        else:
            state.outcome = Outcome.otp_unavailable
            await deps.handoffs.create(state, "verification_needed", f"No contact on file for MC {mc}")
            await deps.store.record(
                state, "otp_unavailable", detail={"mc_number": mc},
                call_updates={**updates, "outcome": state.outcome.value}, critical=True,
            )
            hint = SAY_HINTS[ErrorCode.NO_CONTACT_ON_FILE]
        return VerifyCarrierOut(
            eligible=True, reason_code="ELIGIBLE", say_hint=hint, carrier_name=eligibility.legal_name,
            otp_channels=_channels(state),
        ).model_dump()

    reason = eligibility.reason_code
    state.status = CallStatus.NEW
    if reason == "FMCSA_UNAVAILABLE":
        state.outcome = Outcome.fmcsa_unavailable
        await deps.handoffs.create(state, "callback", f"FMCSA unavailable while verifying MC {mc}")
    else:
        state.outcome = Outcome.fmcsa_failed
    await deps.store.record(
        state, "carrier_rejected", detail={"mc_number": mc, "reason": reason},
        call_updates={**updates, "outcome": state.outcome.value}, critical=True,
    )
    return VerifyCarrierOut(
        eligible=False, reason_code=reason, say_hint=REASON_SAY_HINTS.get(reason, SAY_HINTS[ErrorCode.VALIDATION]),
        carrier_name=eligibility.legal_name, otp_channels=[],
    ).model_dump()


@router.post("/{call_id}/verify-carrier")
async def verify_carrier(call_id: str, body: VerifyCarrierIn, request: Request) -> JSONResponse:
    return await _run(
        request, call_id, "verify-carrier", body.model_dump(), lambda deps, state: _verify_carrier(deps, state, body)
    )


# --- otp/send ---------------------------------------------------------------------
async def _otp_send(deps: Deps, state: CallState, body: OtpSendIn) -> dict:
    deps.store.require(state, CallStatus.CARRIER_VERIFIED)
    if not state.contacts:
        raise DomainError(ErrorCode.NO_CONTACT_ON_FILE, "no contact on file")
    available = " or ".join(_CHANNEL_LABEL[c.channel] for c in state.contacts)
    channel = _CHANNEL_ALIASES.get((body.channel or "").strip().lower())
    contact = next((c for c in state.contacts if c.channel == channel), None)
    if contact is None:
        raise DomainError(
            ErrorCode.VALIDATION, "channel not available", say_hint=f"I can send it by {available}. Which works?"
        )
    try:
        result = await deps.otp.send(state.call_id, state.mc_number, contact, state.carrier_name or "")
    except OtpLocked:
        raise DomainError(ErrorCode.OTP_LOCKED, "verification locked") from None
    except ResendLimit:
        raise DomainError(ErrorCode.RESEND_LIMIT, "resend limit reached") from None
    except McRateLimited:
        state.outcome = Outcome.otp_failed
        await deps.store.record(
            state, "otp_rate_limited", call_updates={"outcome": state.outcome.value}, critical=True
        )
        raise DomainError(ErrorCode.MC_RATE_LIMITED, "too many codes for this MC") from None
    except DeliveryFailed:
        await deps.store.record(state, "otp_delivery_failed", detail={"channel": channel})
        raise DomainError(ErrorCode.DELIVERY_FAILED, "code delivery failed") from None

    if state.status < CallStatus.OTP_SENT:
        state.status = CallStatus.OTP_SENT
    if state.otp_status != "verified":
        state.otp_status = "sent"
    state.otp_channel = channel
    deps.writer.enqueue_insert("otp_challenges", deps.otp.challenge_row(state.call_id))
    await deps.store.record(
        state, "otp_sent", detail={"channel": channel, "masked": contact.masked},
        call_updates={"otp_status": state.otp_status, "otp_channel": channel},
    )
    if channel == "sms":
        hint = f"I just texted a 6-digit code to the number {contact.masked}. Read it to me when you have it."
    else:
        hint = f"I just emailed a 6-digit code to {contact.masked}. Read it to me when you have it."
    return OtpSendOut(
        sent=True, channel=channel, masked_destination=result.masked_destination,
        resends_left=result.resends_left, say_hint=hint,
    ).model_dump()


@router.post("/{call_id}/otp/send")
async def otp_send(call_id: str, body: OtpSendIn, request: Request) -> JSONResponse:
    return await _run(request, call_id, "otp/send", body.model_dump(), lambda deps, state: _otp_send(deps, state, body))


# --- otp/verify -------------------------------------------------------------------
def _code_digits(raw: str | int | None) -> str:
    if isinstance(raw, int) and 0 <= raw <= 999_999:
        return f"{raw:06d}"  # a JSON number loses leading zeros
    return re.sub(r"\D", "", "" if raw is None else str(raw))


async def _otp_verify(deps: Deps, state: CallState, body: OtpVerifyIn) -> dict:
    deps.store.require(state, CallStatus.CARRIER_VERIFIED)
    code = _code_digits(body.code)
    if len(code) != 6:
        raise DomainError(
            ErrorCode.VALIDATION, "code must be 6 digits",
            say_hint="The code should be six digits. Could you read it again?",
        )
    try:
        result = deps.otp.verify(state.call_id, state.mc_number, code)
    except NoActiveChallenge:
        raise DomainError(
            ErrorCode.OTP_REQUIRED, "no code sent yet",
            say_hint="I haven't sent a code yet. Should I text it or email it?",
        ) from None
    row = deps.otp.challenge_row(state.call_id)
    deps.writer.enqueue_update(
        "otp_challenges", {"challenge_id": row["challenge_id"]}, {"attempts": row["attempts"], "status": row["status"]}
    )

    if result.verified:
        state.status = max(state.status, CallStatus.OTP_VERIFIED)
        state.otp_status = "verified"
        await deps.store.record(
            state, "otp_verified", actor="carrier", call_updates={"otp_status": "verified"}, critical=True
        )
        hint = "Thanks, you're verified. What lane are you looking for, and what equipment are you running?"
    elif result.locked:
        state.otp_status = "locked"
        state.outcome = Outcome.otp_failed
        await deps.store.record(
            state, "otp_locked", actor="carrier",
            call_updates={"otp_status": "locked", "outcome": state.outcome.value}, critical=True,
        )
        hint = SAY_HINTS[ErrorCode.OTP_LOCKED]
    elif result.expired:
        await deps.store.record(state, "otp_expired", actor="carrier")
        hint = "That code expired. I can send you a new one."
    else:
        await deps.store.record(
            state, "otp_failed_attempt", actor="carrier", detail={"attempts_left": result.attempts_left}
        )
        tries = "try" if result.attempts_left == 1 else "tries"
        hint = f"That code didn't match. You have {result.attempts_left} more {tries}."
    return OtpVerifyOut(
        verified=result.verified, attempts_left=result.attempts_left, locked=result.locked,
        expired=result.expired, say_hint=hint,
    ).model_dump()


@router.post("/{call_id}/otp/verify")
async def otp_verify(call_id: str, body: OtpVerifyIn, request: Request) -> JSONResponse:
    return await _run(
        request, call_id, "otp/verify", body.model_dump(), lambda deps, state: _otp_verify(deps, state, body)
    )
