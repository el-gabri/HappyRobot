"""/v1/calls/{call_id}/... — the tools the HappyRobot voice agent calls.

Each handler runs under the call's lock, replays an identical request made
within 5 s (webhook retries), and returns HTTP 200 with ok=true/false.
"""

import asyncio
import logging
import re
import uuid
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
    BookIn,
    BookOut,
    ChannelOut,
    CompleteIn,
    CompleteOut,
    HandoffIn,
    HandoffOut,
    LoadPitch,
    LoadSearchIn,
    LoadSearchOut,
    OtpSendIn,
    OtpSendOut,
    OtpVerifyIn,
    OtpVerifyOut,
    RateIn,
    RateOut,
    VerifyCarrierIn,
    VerifyCarrierOut,
)
from carrier_api.negotiation.engine import evaluate
from carrier_api.otp.sender import DeliveryFailed
from carrier_api.otp.service import McRateLimited, NoActiveChallenge, OtpLocked, ResendLimit
from carrier_api.text import (
    STATES,
    clean_text,
    normalize_city,
    normalize_equipment,
    normalize_mc,
    normalize_state,
    parse_money,
    parse_pickup_date,
    spoken_money,
    spoken_when,
)
from carrier_api.tms.board import SearchQuery
from carrier_api.tms.errors import TmsError, TmsUnavailable, TmsUnknownLoad
from carrier_api.tms.models import CHICAGO, Load, LoadDetail

log = logging.getLogger(__name__)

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
        except Exception:
            # Never a bare 500: the agent gets a say_hint it can relay. Not remembered, so a retry runs again.
            log.exception("unexpected error on %s for call %s", route, call_id)
            return JSONResponse(DomainError(ErrorCode.INTERNAL, "internal error").to_body())
        deps.store.remember(call_id, route, payload, body)
        return JSONResponse(body)


# --- verify-carrier ---------------------------------------------------------------
def _channels(state: CallState) -> list[ChannelOut]:
    return [ChannelOut(channel=c.channel, masked=c.masked) for c in state.contacts]


def _deliverable(deps: Deps, contacts) -> list:
    """Only the contacts the OTP Sender can deliver to (OTP_CHANNELS), so no undeliverable channel is offered."""
    return [c for c in contacts if c.channel in deps.settings.otp_channels]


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

    if (
        state.mc_number == mc and state.fmcsa_status == "ELIGIBLE" and state.status >= CallStatus.CARRIER_VERIFIED
        and state.contacts  # a call rebuilt from Twin after a restart has none: verify again (cached)
    ):
        # Asked again for the same carrier: answer from state, never downgrade progress.
        return VerifyCarrierOut(
            eligible=True, reason_code="ELIGIBLE", say_hint=_eligible_hint(state.carrier_name),
            carrier_name=state.carrier_name, otp_channels=_channels(state),
        ).model_dump()
    if state.mc_number is not None and state.mc_number != mc:
        previous = state.mc_number
        if state.status >= CallStatus.AGREED:
            raise DomainError(
                ErrorCode.VALIDATION, "MC change after agreement",
                say_hint=(
                    "We've already agreed on a load for the first MC, so I can't switch carriers on this call. "
                    "Our senior team can help with changes."
                ),
            )
        if state.negotiation.closed:
            raise DomainError(ErrorCode.ROUND_LIMIT, "negotiation already closed on this call")
        deps.otp.reset(state.call_id)
        deps.store.reset_for_new_mc(state)
        await deps.store.record(state, "mc_changed", actor="carrier", detail={"from": previous, "to": mc})

    verified = await deps.verifier.verify(mc)
    eligibility = verified.eligibility
    state.mc_number = mc
    state.dot_number = eligibility.dot_number
    state.carrier_name = eligibility.legal_name
    state.fmcsa_status = eligibility.reason_code
    state.contacts = _deliverable(deps, verified.contacts)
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
    if not state.contacts and state.mc_number and state.fmcsa_status == "ELIGIBLE":
        # Contacts live in memory only; after a restart, look them up again (the verifier caches FMCSA).
        verified = await deps.verifier.verify(state.mc_number)
        state.contacts = _deliverable(deps, verified.contacts) if verified.eligibility.eligible else []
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
_VERIFIED_HINT = "Thanks, you're verified. Where are you picking up?"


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
    if state.otp_status == "verified" and state.status >= CallStatus.OTP_VERIFIED:
        # Already verified on this call: a repeated check must not count attempts or lock the call.
        return OtpVerifyOut(
            verified=True, attempts_left=deps.otp.attempts_left(state.call_id), locked=False, expired=False,
            say_hint=_VERIFIED_HINT,
        ).model_dump()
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
            state, "otp_verified", actor="carrier",
            call_updates={"otp_status": "verified", "mc_number": state.mc_number}, critical=True,
        )
        hint = _VERIFIED_HINT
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


# --- loads/search -----------------------------------------------------------------
DETAIL_MARGIN_S = 0.5
_STATE_NAMES = {code: name.title().replace(" Of ", " of ") for name, code in STATES.items()}
_RESPONSE_ALIASES = {
    "accept": "accept", "accepted": "accept", "yes": "accept", "ok": "accept", "okay": "accept",
    "deal": "accept", "agree": "accept",
    "counter": "counter", "counteroffer": "counter", "counter offer": "counter", "counter-offer": "counter",
    "decline": "decline", "no": "decline", "reject": "decline", "pass": "decline",
}


def _place(city: str | None, state: str | None) -> str | None:
    if city and state:
        return f"{city}, {state}"
    return state or city


def _pitch(load: Load, detail: LoadDetail | None) -> LoadPitch:
    return LoadPitch(
        load_id=load.load_id,
        origin=f"{load.orig_city}, {load.orig_state}",
        destination=f"{load.dest_city}, {load.dest_state}",
        pickup=spoken_when(load.pickup_at),
        delivery=spoken_when(detail.delivery_at) if detail else None,
        equipment_type=load.equipment,
        posted_rate=detail.rate if detail else load.rate,
        miles=load.miles,
        weight_lbs=detail.weight if detail else None,
        commodity=(detail.commodity or None) if detail else None,
        pieces=detail.pieces if detail else None,
        dimensions=(detail.dims or None) if detail else None,
        notes=(detail.notes or None) if detail else None,
    )


def detail_budget(board) -> float:
    """How long a search waits for its LOAD_GETs: past the board's own deadline, so the
    board's cached-detail fallback (spec §8) still has time to answer."""
    return board.detail_deadline_s + DETAIL_MARGIN_S


async def _pitches(deps: Deps, loads: list[Load]) -> tuple[list[LoadPitch], list[LoadDetail]]:
    """Re-check every candidate with a live LOAD_GET (concurrently, within budget).

    A fetch that misses the budget only loses its own detail: that load is pitched
    from the board row, and every finished fetch is kept.
    """
    if not loads:
        return [], []
    tasks = [asyncio.ensure_future(deps.board.detail(load.load_id)) for load in loads]
    done, pending = await asyncio.wait(tasks, timeout=detail_budget(deps.board))
    for task in pending:
        task.cancel()
    results = [(task.exception() or task.result()) if task in done else None for task in tasks]
    pitches: list[LoadPitch] = []
    details: list[LoadDetail] = []
    for load, result in zip(loads, results, strict=True):
        if isinstance(result, TmsUnknownLoad):
            continue
        if isinstance(result, LoadDetail):
            if result.status != "OPEN":
                continue
            details.append(result)
            pitches.append(_pitch(load, result))
        else:
            pitches.append(_pitch(load, None))  # detail unavailable: pitch from the board row
    return pitches, details


def _refuse_after_booking(state: CallState) -> None:
    """One booking per call: a second load would be a TMS reservation no rep is told about."""
    if state.status >= CallStatus.BOOKED:
        raise DomainError(ErrorCode.ALREADY_BOOKED, "a load is already booked on this call")


async def _search(deps: Deps, state: CallState, body: LoadSearchIn) -> dict:
    deps.store.require(state, CallStatus.OTP_VERIFIED)
    _refuse_after_booking(state)
    try:
        origin_state = normalize_state(body.origin_state)
    except ValueError:
        origin_state = None
    if not origin_state:
        raise DomainError(ErrorCode.VALIDATION, "origin state required", say_hint="Which state are you picking up in?")
    try:
        equipment = normalize_equipment(body.equipment_type or "")
    except ValueError:
        raise DomainError(
            ErrorCode.VALIDATION, "unknown equipment type",
            say_hint="What are you running: dry van, reefer, flatbed, step deck, or power only?",
        ) from None
    try:
        dest_state = normalize_state(body.destination_state)
    except ValueError:
        raise DomainError(
            ErrorCode.VALIDATION, "unknown destination state", say_hint="Which state are you headed to?"
        ) from None
    today = deps.clock.now().astimezone(CHICAGO).date()
    try:
        pickup = parse_pickup_date(body.pickup_date, today)
    except ValueError:
        raise DomainError(ErrorCode.VALIDATION, "bad pickup date", say_hint="What date can you pick up?") from None
    origin_city = normalize_city(body.origin_city)
    dest_city = normalize_city(body.destination_city)

    state.lane = {
        "origin_city": origin_city, "origin_state": origin_state, "destination_city": dest_city,
        "destination_state": dest_state, "equipment": equipment,
        "pickup_date": pickup.isoformat() if pickup else None,
    }
    lane_updates = {
        "lane_origin": _place(origin_city, origin_state),
        "lane_destination": _place(dest_city, dest_state),
        "equipment_type": equipment,
        "pickup_date": state.lane["pickup_date"],
    }
    query = SearchQuery(
        origin_state=origin_state, equipment=equipment, origin_city=origin_city,
        dest_state=dest_state, dest_city=dest_city, pickup_date=pickup,
    )
    try:
        result = await deps.board.search(query)
    except TmsUnavailable as exc:
        state.outcome = Outcome.tms_unavailable
        state.tms_degraded = True
        lane_text = f"{_place(origin_city, origin_state)} {equipment}"
        await deps.handoffs.create(state, "callback", f"Load board unavailable ({exc.reason}) searching {lane_text}")
        await deps.store.record(
            state, "tms_unavailable", detail={**state.lane, "reason": exc.reason},
            call_updates={**lane_updates, "outcome": state.outcome.value, "tms_degraded": True}, critical=True,
        )
        raise DomainError(ErrorCode.TMS_UNAVAILABLE, f"load board unavailable: {exc.reason}") from None

    pitches, details = await _pitches(deps, result.loads)
    state.tms_degraded = state.tms_degraded or result.degraded
    if not pitches:
        state.outcome = Outcome.no_match
        await deps.store.record(
            state, "no_match", detail=state.lane,
            call_updates={**lane_updates, "outcome": state.outcome.value, "tms_degraded": state.tms_degraded},
        )
        state_name = _STATE_NAMES.get(origin_state, origin_state)
        return LoadSearchOut(
            loads=[], degraded=result.degraded,
            say_hint=f"I don't have anything on that lane right now. Want me to look at other lanes out of {state_name}?",
        ).model_dump()

    for detail in details:
        state.load_details[detail.load_id] = detail
    for pitch in pitches:
        if pitch.load_id not in state.offered_load_ids:
            state.offered_load_ids.append(pitch.load_id)
    if state.outcome in (Outcome.no_match, Outcome.tms_unavailable):
        state.outcome = None
    await deps.store.record(
        state, "loads_offered", detail={"load_ids": [p.load_id for p in pitches], "degraded": result.degraded},
        call_updates={
            **lane_updates,
            "loads_offered": len(state.offered_load_ids),
            "offered_load_ids": state.offered_load_ids,
            "tms_degraded": state.tms_degraded,
            "outcome": state.outcome.value if state.outcome else None,
        },
    )
    best = pitches[0]
    hint = (
        f"Best match: {best.origin} to {best.destination}, picking up {best.pickup}, {best.miles} miles, "
        f"paying {spoken_money(best.posted_rate)}."
    )
    if len(pitches) > 1:
        hint += f" I have {len(pitches) - 1} more if that one doesn't work."
    return LoadSearchOut(loads=pitches, degraded=result.degraded, say_hint=hint).model_dump()


@router.post("/{call_id}/loads/search")
async def loads_search(call_id: str, body: LoadSearchIn, request: Request) -> JSONResponse:
    return await _run(
        request, call_id, "loads/search", body.model_dump(), lambda deps, state: _search(deps, state, body)
    )


# --- rate -------------------------------------------------------------------------
async def _detail(deps: Deps, state: CallState, load_id: str, *, require_open: bool = True) -> LoadDetail:
    """The load's detail (with its ceiling), from this call's search or a live LOAD_GET.

    A live fetch also re-checks the load is still OPEN, so no rounds are spent on a covered
    load. Booking skips that check: the TMS itself answers for a covered load.
    """
    detail = state.load_details.get(load_id)
    if detail is not None:
        return detail
    try:
        detail = await deps.board.detail(load_id)
    except TmsUnknownLoad:
        raise DomainError(ErrorCode.LOAD_NOT_AVAILABLE, "load not found") from None
    except TmsError as exc:  # deadline, circuit open, auth or protocol trouble: the board is unavailable
        raise DomainError(ErrorCode.TMS_UNAVAILABLE, f"load details unavailable: {type(exc).__name__}") from None
    if require_open and detail.status != "OPEN":
        raise DomainError(ErrorCode.LOAD_NOT_AVAILABLE, "load no longer open")
    state.load_details[load_id] = detail
    return detail


async def _rate(deps: Deps, state: CallState, body: RateIn) -> dict:
    deps.store.require(state, CallStatus.OTP_VERIFIED)
    _refuse_after_booking(state)
    load_id = (body.load_id or "").strip().upper()
    if load_id not in state.offered_load_ids:
        raise DomainError(ErrorCode.VALIDATION, "load not offered on this call", say_hint="Which load are we talking about?")
    response = _RESPONSE_ALIASES.get((body.carrier_response or "").strip().lower())
    if response is None:
        raise DomainError(
            ErrorCode.VALIDATION, "unknown carrier response",
            say_hint="Sorry, are you taking the load, or do you have a number in mind?",
        )
    ask = None
    if response in ("counter", "accept") and body.carrier_rate not in (None, ""):
        try:
            ask = parse_money(body.carrier_rate)
        except ValueError:
            raise DomainError(ErrorCode.VALIDATION, "unparseable rate", say_hint="Sorry, what rate was that?") from None

    detail = await _detail(deps, state, load_id)
    policy = (await deps.policy_repo.get()).for_load(deps.jitter_key, load_id)
    decision = evaluate(state.negotiation, load_id, detail.rate, detail.max_buy, response, ask, policy)

    offer_row = {
        "offer_id": str(uuid.uuid4()),
        "call_id": state.call_id,
        "load_id": load_id,
        "round": decision.round,
        "carrier_ask": ask,
        "our_offer": decision.rate if decision.decision in ("counter", "final_offer", "agreed") else None,
        "decision": decision.decision,
        "posted_rate": detail.rate,
        "ceiling_rate": detail.max_buy,  # internal Twin only; never in a response
        "ts": deps.clock.now(),
    }
    updates: dict = {"counter_rounds": state.negotiation.rounds_used}
    critical = False
    if decision.decision == "agreed":
        if state.status < CallStatus.AGREED:
            state.status = CallStatus.AGREED
        state.agreed_load_id, state.agreed_rate = load_id, decision.rate
        updates.update(load_id=load_id, posted_rate=detail.rate, ceiling_rate=detail.max_buy, agreed_rate=decision.rate)
        critical = True
    elif decision.decision == "no_deal" and state.negotiation.closed:
        state.outcome = Outcome.negotiation_failed
        updates.update(
            outcome=state.outcome.value, load_id=load_id, posted_rate=detail.rate, ceiling_rate=detail.max_buy
        )
        critical = True
    if critical:
        await deps.writer.write_now("insert", "offers", values=offer_row)
    else:
        deps.writer.enqueue_insert("offers", offer_row)
    await deps.store.record(
        state, "rate_decision", actor="carrier", load_id=load_id, amount=decision.rate,
        detail={"decision": decision.decision, "round": decision.round, "carrier_ask": ask, "response": response},
        call_updates=updates, critical=critical,
    )
    return RateOut(
        decision=decision.decision, rate=decision.rate, round=decision.round,
        rounds_left=decision.rounds_left, say_hint=decision.say_hint,
    ).model_dump()


@router.post("/{call_id}/rate")
async def rate(call_id: str, body: RateIn, request: Request) -> JSONResponse:
    return await _run(request, call_id, "rate", body.model_dump(), lambda deps, state: _rate(deps, state, body))


# --- book -------------------------------------------------------------------------
async def _booking_failed(deps: Deps, state: CallState, load_id: str, reason: str) -> None:
    state.booking_status = "failed"
    state.outcome = Outcome.booking_failed
    await deps.handoffs.create(state, "callback", f"Booking {load_id} at {state.agreed_rate} failed: {reason}")
    await deps.store.record(
        state, "booking_failed", load_id=load_id, amount=state.agreed_rate, detail={"reason": reason},
        call_updates={"booking_status": "failed", "outcome": state.outcome.value}, critical=True,
    )
    raise DomainError(ErrorCode.BOOKING_FAILED, f"booking failed: {reason}")


def _booked_out(state: CallState) -> dict:
    return BookOut(
        status=state.booking_status, booking_ref=state.booking_ref, agreed_rate=state.agreed_rate,
        say_hint=(
            f"You're all set on that load at {spoken_money(state.agreed_rate)}. "
            "Let me get you over to a senior rep to confirm."
        ),
    ).model_dump()


async def _book(deps: Deps, state: CallState, body: BookIn) -> dict:
    deps.store.require(state, CallStatus.AGREED)
    load_id = (body.load_id or "").strip().upper() or state.agreed_load_id
    if state.status >= CallStatus.BOOKED:
        if load_id == state.agreed_load_id:
            return _booked_out(state)  # asked again for the same load: nothing new to reserve
        raise DomainError(ErrorCode.ALREADY_BOOKED, "a load is already booked on this call")
    if load_id != state.agreed_load_id:
        raise DomainError(ErrorCode.NOT_AGREED, "no agreed rate for this load")
    try:
        detail = await _detail(deps, state, load_id, require_open=False)
    except DomainError as exc:
        if exc.code == ErrorCode.TMS_UNAVAILABLE:
            await _booking_failed(deps, state, load_id, "TMS_UNAVAILABLE")
        raise
    outcome = await deps.booking.book(state.call_id, state.mc_number, detail, state.agreed_rate)

    if outcome.status in ("reserved", "reserved_pending"):
        if state.status < CallStatus.BOOKED:
            state.status = CallStatus.BOOKED
        state.booking_status = outcome.status
        state.booking_ref = outcome.booking_ref
        await deps.store.record(
            state, "booked", load_id=load_id, amount=state.agreed_rate, detail={"booking_status": outcome.status},
            call_updates={
                "booking_status": outcome.status, "booking_ref": outcome.booking_ref,
                "load_id": load_id, "agreed_rate": state.agreed_rate,
            },
            critical=True,
        )
        return _booked_out(state)

    if outcome.status == "covered":
        state.status = CallStatus.OTP_VERIFIED
        state.agreed_load_id = None
        state.agreed_rate = None
        state.offered_load_ids = [lid for lid in state.offered_load_ids if lid != load_id]
        state.load_details.pop(load_id, None)
        state.negotiation.loads.pop(load_id, None)  # rounds already spent stay spent
        await deps.store.record(
            state, "load_covered", load_id=load_id,
            call_updates={"offered_load_ids": state.offered_load_ids, "load_id": None, "agreed_rate": None},
        )
        raise DomainError(ErrorCode.LOAD_NOT_AVAILABLE, "load already covered")

    await _booking_failed(deps, state, load_id, outcome.tms_error or "UNKNOWN")
    raise AssertionError("unreachable")  # _booking_failed always raises


@router.post("/{call_id}/book")
async def book(call_id: str, body: BookIn, request: Request) -> JSONResponse:
    return await _run(request, call_id, "book", body.model_dump(), lambda deps, state: _book(deps, state, body))


# --- handoff ----------------------------------------------------------------------
def _transfer_hint(rep: str) -> str:
    return (
        f"I'm transferring you to {rep} on our senior team to confirm the load and send the rate confirmation. "
        "Thanks for calling!"
    )


async def _hand_off(deps: Deps, state: CallState, notes: str | None, event: str = "handed_off") -> None:
    """Queue the booking for a senior rep (the mocked transfer) and set the booked outcome."""
    handoff = await deps.handoffs.create(state, "booking_confirmation", notes)
    state.status = CallStatus.HANDED_OFF
    state.handoff_id = handoff.handoff_id
    state.handoff_rep = handoff.rep_name
    state.outcome = (
        Outcome.booked_handed_off if state.booking_status == "reserved" else Outcome.booked_pending_handed_off
    )
    await deps.store.record(
        state, event, detail={"rep_name": handoff.rep_name},
        call_updates={"handoff_id": handoff.handoff_id, "outcome": state.outcome.value}, critical=True,
    )


async def _handoff(deps: Deps, state: CallState, body: HandoffIn) -> dict:
    deps.store.require(state, CallStatus.BOOKED)
    if not (state.status >= CallStatus.HANDED_OFF and state.handoff_id):
        await _hand_off(deps, state, clean_text(body.notes, 500))
    rep = state.handoff_rep or "our senior team"
    return HandoffOut(rep_name=rep, handoff_id=state.handoff_id, say_hint=_transfer_hint(rep)).model_dump()


@router.post("/{call_id}/handoff")
async def handoff(call_id: str, body: HandoffIn, request: Request) -> JSONResponse:
    return await _run(request, call_id, "handoff", body.model_dump(), lambda deps, state: _handoff(deps, state, body))


# --- complete ---------------------------------------------------------------------
# The post-call classifier may only fill in outcomes the API can't observe; anything
# it claims beyond these (a booking, a failed negotiation...) is the API's to decide.
_CLASSIFIER_OUTCOMES = frozenset({Outcome.carrier_declined, Outcome.caller_hung_up, Outcome.other})


async def _complete(deps: Deps, state: CallState, body: CompleteIn) -> dict:
    if state.status == CallStatus.CLOSED:
        # Only /complete closes a call, so this one is finished: a retried or late /complete
        # (past the replay window, or with another body) must not log a second completion.
        return CompleteOut().model_dump()
    if state.status == CallStatus.BOOKED and not state.handoff_id:
        # The call ended between booking and transfer: the reservation still needs a rep.
        await _hand_off(deps, state, "Call ended before the transfer; confirm with the carrier.",
                        event="handed_off_after_call")
    if state.outcome is None:
        try:
            classified = Outcome((body.classified_outcome or "").strip().lower())
        except ValueError:
            classified = Outcome.other
        if classified == Outcome.negotiation_failed and state.offered_load_ids:
            # Only the engine fails a negotiation (no_deal), and it didn't: a carrier who was pitched a
            # load and walked away declined it.
            classified = Outcome.carrier_declined
        state.outcome = classified if classified in _CLASSIFIER_OUTCOMES else Outcome.other
    try:
        duration = int(float(body.duration_s)) if body.duration_s not in (None, "") else None
    except (TypeError, ValueError):
        duration = None
    state.status = CallStatus.CLOSED
    deps.store.forget(state.call_id)
    await deps.store.record(
        state, "call_completed",
        detail={"classified_outcome": clean_text(body.classified_outcome, 50), "duration_s": duration},
        call_updates={
            "summary": clean_text(body.summary, 2000),
            "sentiment": clean_text(body.sentiment, 30),
            "outcome": state.outcome.value,
            "ended_at": deps.clock.now(),
        },
        critical=True,
    )
    return CompleteOut().model_dump()


@router.post("/{call_id}/complete")
async def complete(call_id: str, body: CompleteIn, request: Request) -> JSONResponse:
    return await _run(
        request, call_id, "complete", body.model_dump(), lambda deps, state: _complete(deps, state, body)
    )
