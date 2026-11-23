"""Typed TMS failures. Transport faults are retryable; server answers are final."""

from typing import Literal

FaultKind = Literal["timeout", "partial", "malformed"]


class TmsError(Exception):
    pass


class TmsFault(TmsError):
    """The wire broke its contract: no reply, a truncated reply, or a malformed reply."""

    def __init__(self, kind: FaultKind, detail: str = "") -> None:
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


class TmsServerError(TmsError):
    """The server answered with ERR|CODE:...|MSG:..."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class TmsUnknownLoad(TmsServerError):
    pass


class TmsAlreadyBooked(TmsServerError):
    def __init__(self, code: str, message: str, after_fault: bool = False) -> None:
        super().__init__(code, message)
        # True when an earlier attempt of the same operation faulted, so the
        # booking may have been ours.
        self.after_fault = after_fault


class TmsInvalidRate(TmsServerError):
    pass


class TmsAuthFailed(TmsServerError):
    pass


class TmsClientError(TmsServerError):
    """MISSING_FIELD / UNKNOWN_CMD / MALFORMED: our request was wrong; never retried."""


class TmsRetryable(TmsServerError):
    """SERVER_ERROR and any code we don't know yet."""


_BY_CODE: dict[str, type[TmsServerError]] = {
    "UNKNOWN_LOAD": TmsUnknownLoad,
    "ALREADY_BOOKED": TmsAlreadyBooked,
    "INVALID_RATE": TmsInvalidRate,
    "AUTH_FAILED": TmsAuthFailed,
    "MISSING_FIELD": TmsClientError,
    "UNKNOWN_CMD": TmsClientError,
    "MALFORMED": TmsClientError,
    "SERVER_ERROR": TmsRetryable,
}


def server_error_for(code: str, message: str) -> TmsServerError:
    return _BY_CODE.get(code, TmsRetryable)(code, message)


class TmsUnavailable(TmsError):
    """The operation could not be completed within its deadline (or the TMS is switched off)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class TmsBookingAmbiguous(TmsError):
    """Every LOAD_BOOK attempt faulted: the booking may or may not have been committed."""


class CeilingGuardError(ValueError):
    """Refused to send a booking above the rate ceiling."""
