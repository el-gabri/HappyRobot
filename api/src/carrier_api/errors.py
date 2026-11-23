"""Error codes, the agent-facing say_hint copy, and how errors render.

Business outcomes on /v1/calls/* are always HTTP 200 with `ok: false` so a
HappyRobot webhook node never fails on a business "no"; only auth problems
use 401/403.
"""

from enum import StrEnum

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class ErrorCode(StrEnum):
    CARRIER_NOT_VERIFIED = "CARRIER_NOT_VERIFIED"
    OTP_REQUIRED = "OTP_REQUIRED"
    OTP_LOCKED = "OTP_LOCKED"
    NO_CONTACT_ON_FILE = "NO_CONTACT_ON_FILE"
    RESEND_LIMIT = "RESEND_LIMIT"
    MC_RATE_LIMITED = "MC_RATE_LIMITED"
    DELIVERY_FAILED = "DELIVERY_FAILED"
    TMS_UNAVAILABLE = "TMS_UNAVAILABLE"
    LOAD_NOT_AVAILABLE = "LOAD_NOT_AVAILABLE"
    ROUND_LIMIT = "ROUND_LIMIT"
    NOT_AGREED = "NOT_AGREED"
    BOOKING_FAILED = "BOOKING_FAILED"
    ALREADY_BOOKED = "ALREADY_BOOKED"
    VALIDATION = "VALIDATION"
    INTERNAL = "INTERNAL"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"


SAY_HINTS: dict[ErrorCode, str] = {
    ErrorCode.CARRIER_NOT_VERIFIED: "I need to verify your MC number first. What's your MC number?",
    ErrorCode.OTP_REQUIRED: "I need to finish verifying your account before we look at loads.",
    ErrorCode.OTP_LOCKED: (
        "I wasn't able to verify the account, so I can't continue on this call. "
        "Call back anytime and we'll send a new code."
    ),
    ErrorCode.NO_CONTACT_ON_FILE: (
        "I don't have a contact on file to send a verification code to, so I can't continue "
        "by phone. Our carrier team will reach out."
    ),
    ErrorCode.RESEND_LIMIT: (
        "I've already resent the code. Please read me the most recent code you received."
    ),
    ErrorCode.MC_RATE_LIMITED: (
        "Too many codes have gone to that account recently, so I can't send another right now. "
        "Please call back in an hour."
    ),
    ErrorCode.DELIVERY_FAILED: "I couldn't send the code just now. Want me to try the other option?",
    ErrorCode.TMS_UNAVAILABLE: (
        "Our load board isn't responding right now. I'll have a rep call you back shortly."
    ),
    ErrorCode.LOAD_NOT_AVAILABLE: (
        "Looks like that load just got covered. Want me to check what else I have on your lane?"
    ),
    ErrorCode.ROUND_LIMIT: (
        "I can't make that number work on this load. Thanks for calling HappyRobot Logistics."
    ),
    ErrorCode.NOT_AGREED: "Let's lock in the rate first.",
    ErrorCode.BOOKING_FAILED: (
        "I wasn't able to lock that in on our system. A rep will call you back within the hour "
        "to finalize it."
    ),
    ErrorCode.ALREADY_BOOKED: (
        "You're already booked on a load on this call. Let me get you over to our senior team to confirm it."
    ),
    ErrorCode.VALIDATION: "Sorry, could you repeat that?",
    ErrorCode.INTERNAL: (
        "Sorry, I'm having trouble with our system right now. I'll have a rep call you back shortly."
    ),
    ErrorCode.UNAUTHORIZED: "",
    ErrorCode.FORBIDDEN: "",
}


class DomainError(Exception):
    """A business-rule outcome the agent must relay; rendered as HTTP 200, ok=false."""

    def __init__(self, code: ErrorCode, message: str, say_hint: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.say_hint = SAY_HINTS[code] if say_hint is None else say_hint

    def to_body(self) -> dict:
        return {
            "ok": False,
            "error": {"code": self.code.value, "message": self.message, "say_hint": self.say_hint},
        }


class AuthError(Exception):
    def __init__(self, code: ErrorCode, status_code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.message = message


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain_error(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(exc.to_body(), status_code=200)

    @app.exception_handler(AuthError)
    async def _auth_error(_: Request, exc: AuthError) -> JSONResponse:
        body = {"ok": False, "error": {"code": exc.code.value, "message": exc.message, "say_hint": ""}}
        return JSONResponse(body, status_code=exc.status_code)
