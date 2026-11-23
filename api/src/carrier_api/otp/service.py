"""OTP lifecycle with hard limits that no conversation can talk its way around."""

import hmac
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from carrier_api.clock import Clock
from carrier_api.fmcsa.models import ContactOption
from carrier_api.otp.codes import generate_code, hash_code
from carrier_api.otp.sender import OtpSender

MC_WINDOW_S = 3600.0


class OtpError(Exception):
    pass


class OtpLocked(OtpError):
    pass


class ResendLimit(OtpError):
    pass


class McRateLimited(OtpError):
    pass


class NoActiveChallenge(OtpError):
    pass


@dataclass(frozen=True)
class SendResult:
    sent: bool
    channel: str
    masked_destination: str
    resends_left: int


@dataclass(frozen=True)
class VerifyResult:
    verified: bool
    attempts_left: int
    locked: bool
    expired: bool


@dataclass
class _Challenge:
    challenge_id: str
    mc: str
    channel: str
    masked: str
    code_hash: str
    expires_mono: float
    expires_at: datetime
    verified: bool = False


@dataclass
class _CallOtp:
    sends: int = 0
    wrong: int = 0
    locked: bool = False
    challenge: _Challenge | None = None


@dataclass
class _Limits:
    ttl_s: int
    max_sends_per_call: int
    max_attempts_per_call: int
    max_sends_per_mc_per_hour: int


class OtpService:
    def __init__(
        self,
        secret: bytes,
        sender: OtpSender,
        clock: Clock,
        ttl_s: int = 600,
        max_sends_per_call: int = 2,
        max_attempts_per_call: int = 3,
        max_sends_per_mc_per_hour: int = 5,
    ) -> None:
        self._secret = secret
        self._sender = sender
        self._clock = clock
        self._limits = _Limits(ttl_s, max_sends_per_call, max_attempts_per_call, max_sends_per_mc_per_hour)
        self._calls: dict[str, _CallOtp] = {}
        self._mc_sends: dict[str, deque[float]] = defaultdict(deque)

    async def send(self, call_id: str, mc: str, contact: ContactOption, carrier_name: str) -> SendResult:
        call = self._calls.setdefault(call_id, _CallOtp())
        if call.locked:
            raise OtpLocked(call_id)
        if call.sends >= self._limits.max_sends_per_call:
            raise ResendLimit(call_id)
        now = self._clock.monotonic()
        window = self._mc_sends[mc]
        while window and now - window[0] > MC_WINDOW_S:
            window.popleft()
        if len(window) >= self._limits.max_sends_per_mc_per_hour:
            raise McRateLimited(mc)

        code = generate_code()
        # Reserve the slots before awaiting, so concurrent sends can't both slip
        # under a limit; release them if delivery fails (a failed send never counts).
        call.sends += 1
        window.append(now)
        try:
            await self._sender.deliver(
                contact.channel, contact.destination, code, carrier_name, ttl_minutes=self._limits.ttl_s // 60
            )
        except Exception:
            call.sends -= 1
            window.remove(now)
            raise
        call.challenge = _Challenge(
            challenge_id=str(uuid.uuid4()),
            mc=mc,
            channel=contact.channel,
            masked=contact.masked,
            code_hash=hash_code(self._secret, call_id, mc, code),
            expires_mono=now + self._limits.ttl_s,
            expires_at=self._clock.now() + timedelta(seconds=self._limits.ttl_s),
        )
        return SendResult(
            sent=True,
            channel=contact.channel,
            masked_destination=contact.masked,
            resends_left=self._limits.max_sends_per_call - call.sends,
        )

    def verify(self, call_id: str, mc: str, code: str) -> VerifyResult:
        call = self._calls.get(call_id)
        if call is None or call.challenge is None or call.challenge.mc != mc:
            raise NoActiveChallenge(call_id)
        if call.locked:
            return VerifyResult(False, 0, True, False)
        challenge = call.challenge
        attempts_left = self._limits.max_attempts_per_call - call.wrong
        if self._clock.monotonic() > challenge.expires_mono:
            return VerifyResult(False, attempts_left, False, True)
        if hmac.compare_digest(hash_code(self._secret, call_id, mc, code), challenge.code_hash):
            challenge.verified = True
            return VerifyResult(True, attempts_left, False, False)
        call.wrong += 1
        if call.wrong >= self._limits.max_attempts_per_call:
            call.locked = True
            return VerifyResult(False, 0, True, False)
        return VerifyResult(False, self._limits.max_attempts_per_call - call.wrong, False, False)

    def attempts_left(self, call_id: str) -> int:
        call = self._calls.get(call_id)
        return self._limits.max_attempts_per_call - (call.wrong if call else 0)

    def reset(self, call_id: str) -> None:
        """MC changed mid-call: drop the challenge. Sends, wrong attempts and a lock are per call, so they stay."""
        call = self._calls.get(call_id)
        if call is not None:
            call.challenge = None

    def challenge_row(self, call_id: str) -> dict:
        """The `otp_challenges` row for the call's current challenge (hash only)."""
        call = self._calls[call_id]
        challenge = call.challenge
        if challenge is None:
            raise NoActiveChallenge(call_id)
        if call.locked:
            status = "locked"
        elif challenge.verified:
            status = "verified"
        elif self._clock.monotonic() > challenge.expires_mono:
            status = "expired"
        else:
            status = "sent"
        return {
            "challenge_id": challenge.challenge_id,
            "call_id": call_id,
            "mc_number": challenge.mc,
            "channel": challenge.channel,
            "destination_masked": challenge.masked,
            "code_hash": challenge.code_hash,
            "expires_at": challenge.expires_at,
            "attempts": call.wrong,
            "status": status,
        }
