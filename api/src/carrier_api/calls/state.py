"""In-memory call state (authoritative), written through to Twin.

Guards here are what make the rules unskippable: no route past verification
runs unless this call, for this MC, has passed FMCSA and the one-time code.
"""

import asyncio
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import IntEnum

from carrier_api.calls.outcomes import Outcome
from carrier_api.clock import Clock
from carrier_api.errors import DomainError, ErrorCode
from carrier_api.fmcsa.models import ContactOption
from carrier_api.negotiation.engine import NegotiationState
from carrier_api.tms.models import LoadDetail

log = logging.getLogger(__name__)

Loader = Callable[[str], Awaitable[dict | None]]

# Outcomes that only describe the previous MC's verification; a new MC clears them.
_PREVIOUS_MC_OUTCOMES = frozenset({Outcome.fmcsa_failed, Outcome.fmcsa_unavailable, Outcome.otp_unavailable})


class CallStatus(IntEnum):
    NEW = 0
    CARRIER_VERIFIED = 1
    OTP_SENT = 2
    OTP_VERIFIED = 3
    AGREED = 4
    BOOKED = 5
    HANDED_OFF = 6
    CLOSED = 7


@dataclass
class CallState:
    call_id: str
    environment: str
    run_url: str | None
    started_at: datetime
    status: CallStatus = CallStatus.NEW
    # carrier
    mc_number: str | None = None
    dot_number: int | None = None
    carrier_name: str | None = None
    fmcsa_status: str | None = None
    contacts: list[ContactOption] = field(default_factory=list)
    # one-time code
    otp_status: str = "not_started"  # not_started | sent | verified | locked
    otp_channel: str | None = None
    # search (load_details hold the ceiling: server-side only)
    lane: dict = field(default_factory=dict)
    offered_load_ids: list[str] = field(default_factory=list)
    load_details: dict[str, LoadDetail] = field(default_factory=dict)
    # negotiation and booking
    negotiation: NegotiationState = field(default_factory=NegotiationState)
    agreed_load_id: str | None = None
    agreed_rate: int | None = None
    booking_status: str | None = None
    booking_ref: str | None = None
    handoff_id: str | None = None
    handoff_rep: str | None = None
    # result
    outcome: Outcome | None = None
    tms_degraded: bool = False


def _parse_time(value) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def _parse_list(value) -> list[str]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return [str(item) for item in value] if isinstance(value, list) else []


class CallStore:
    def __init__(
        self,
        writer,
        clock: Clock,
        loader: Loader | None = None,
        idempotency_window_s: float = 5.0,
    ) -> None:
        self._writer = writer
        self._clock = clock
        self._loader = loader
        self._window = idempotency_window_s
        self._calls: dict[str, CallState] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._replays: dict[tuple[str, str, str], tuple[dict, float]] = {}

    # --- state ------------------------------------------------------------------
    def get_or_create(self, call_id: str, environment: str, run_url: str | None) -> CallState:
        state = self._calls.get(call_id)
        if state is not None:
            return state
        now = self._clock.now()
        state = CallState(call_id=call_id, environment=environment, run_url=run_url, started_at=now)
        self._calls[call_id] = state
        self._writer.enqueue_insert(
            "calls",
            {
                "call_id": call_id,
                "environment": environment,
                "run_url": run_url,
                "started_at": now,
                "updated_at": now,
                "status": state.status.name,
            },
        )
        return state

    async def get_or_load(self, call_id: str, environment: str, run_url: str | None) -> CallState:
        """Memory first, then the Twin `calls` row (after a restart), else a new call."""
        state = self._calls.get(call_id)
        if state is not None:
            return state
        if self._loader is not None:
            try:
                row = await self._loader(call_id)
            except Exception as exc:
                log.warning("could not reload call %s from Twin: %s", call_id, exc)
                row = None
            if row:
                state = self._from_row(row, environment, run_url)
                self._calls[call_id] = state
                return state
        return self.get_or_create(call_id, environment, run_url)

    def _from_row(self, row: dict, environment: str, run_url: str | None) -> CallState:
        try:
            status = CallStatus[row.get("status") or "NEW"]
        except KeyError:
            status = CallStatus.NEW
        try:
            outcome = Outcome(row["outcome"]) if row.get("outcome") else None
        except ValueError:
            outcome = None
        dot = row.get("dot_number")
        state = CallState(
            call_id=row["call_id"],
            environment=row.get("environment") or environment,
            run_url=row.get("run_url") or run_url,
            started_at=_parse_time(row.get("started_at")) or self._clock.now(),
            status=status,
            mc_number=row.get("mc_number"),
            dot_number=int(dot) if dot not in (None, "") else None,
            carrier_name=row.get("carrier_name"),
            fmcsa_status=row.get("fmcsa_status"),
            otp_status=row.get("otp_status") or "not_started",
            otp_channel=row.get("otp_channel"),
            offered_load_ids=_parse_list(row.get("offered_load_ids")),
            booking_status=row.get("booking_status"),
            booking_ref=row.get("booking_ref"),
            outcome=outcome,
            tms_degraded=bool(row.get("tms_degraded")),
        )
        state.negotiation.rounds_used = int(row.get("counter_rounds") or 0)
        state.negotiation.closed = outcome == Outcome.negotiation_failed
        if status >= CallStatus.AGREED:
            state.agreed_load_id = row.get("load_id")
            agreed = row.get("agreed_rate")
            state.agreed_rate = int(agreed) if agreed not in (None, "") else None
        return state

    def lock(self, call_id: str) -> asyncio.Lock:
        lock = self._locks.get(call_id)
        if lock is None:
            lock = self._locks[call_id] = asyncio.Lock()
        return lock

    # --- idempotent replay -------------------------------------------------------
    @staticmethod
    def _key(call_id: str, route: str, payload: dict) -> tuple[str, str, str]:
        return call_id, route, json.dumps(payload, sort_keys=True, default=str)

    def recall(self, call_id: str, route: str, payload: dict) -> dict | None:
        key = self._key(call_id, route, payload)
        entry = self._replays.get(key)
        if entry is None:
            return None
        response, stamp = entry
        if self._clock.monotonic() - stamp > self._window:
            del self._replays[key]
            return None
        return response

    def forget(self, call_id: str) -> None:
        """Drop a call's cached replies (when it ends, nothing may replay a pre-close success)."""
        self._replays = {key: value for key, value in self._replays.items() if key[0] != call_id}

    def remember(self, call_id: str, route: str, payload: dict, response: dict) -> None:
        now = self._clock.monotonic()
        if len(self._replays) > 1000:
            self._replays = {k: v for k, v in self._replays.items() if now - v[1] <= self._window}
        self._replays[self._key(call_id, route, payload)] = (response, now)

    # --- persistence -------------------------------------------------------------
    async def record(
        self,
        state: CallState,
        event_type: str,
        *,
        actor: str = "system",
        load_id: str | None = None,
        amount: int | None = None,
        detail: dict | None = None,
        call_updates: dict | None = None,
        critical: bool = False,
    ) -> None:
        """Append to the audit trail and update the call row (status always included)."""
        now = self._clock.now()
        event = {
            "event_id": str(uuid.uuid4()),
            "call_id": state.call_id,
            "ts": now,
            "type": event_type,
            "actor": actor,
            "load_id": load_id,
            "amount": amount,
            "detail": detail or {},
        }
        updates = {**(call_updates or {}), "status": state.status.name, "updated_at": now}
        pk = {"call_id": state.call_id}
        if critical:
            await self._writer.write_now("update", "calls", pk=pk, updates=updates)
            await self._writer.write_now("insert", "call_events", values=event)
        else:
            self._writer.enqueue_insert("call_events", event)
            self._writer.enqueue_update("calls", pk, updates)

    # --- guards ------------------------------------------------------------------
    def require(self, state: CallState, minimum: CallStatus) -> None:
        if state.status == CallStatus.CLOSED:
            raise DomainError(ErrorCode.VALIDATION, "call has ended", say_hint="This call has already ended.")
        if state.status >= minimum:
            return
        if state.status < CallStatus.CARRIER_VERIFIED:
            raise DomainError(ErrorCode.CARRIER_NOT_VERIFIED, "carrier not verified")
        if state.status < CallStatus.OTP_VERIFIED:
            if state.otp_status == "locked":
                raise DomainError(ErrorCode.OTP_LOCKED, "verification locked")
            raise DomainError(ErrorCode.OTP_REQUIRED, "one-time code not verified")
        raise DomainError(ErrorCode.NOT_AGREED, "no agreed rate for this load")

    def reset_for_new_mc(self, state: CallState) -> None:
        """MC changed before any agreement: verification starts over for the new carrier.

        The negotiation is kept, because counter rounds are capped per call (spec §11):
        a second MC must not buy another three rounds or reopen a failed negotiation.
        """
        state.status = CallStatus.NEW
        state.mc_number = None
        state.dot_number = None
        state.carrier_name = None
        state.fmcsa_status = None
        state.contacts = []
        state.otp_status = "not_started"
        state.otp_channel = None
        state.lane = {}
        state.offered_load_ids = []
        state.load_details = {}
        state.agreed_load_id = None
        state.agreed_rate = None
        if state.outcome in _PREVIOUS_MC_OUTCOMES:
            state.outcome = None
