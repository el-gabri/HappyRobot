"""Resilient client for the legacy TMS.

One request per TCP connection. Each operation retries transport faults until
its deadline, stops reading at END/ERR (so a server that holds the socket open
cannot stall us), and reports to a circuit breaker so a dead TMS fails fast.
"""

import asyncio
import logging
import time
from collections.abc import Mapping

from carrier_api.tms.circuit import CircuitBreaker
from carrier_api.tms.errors import (
    CeilingGuardError,
    TmsAlreadyBooked,
    TmsAuthFailed,
    TmsBookingAmbiguous,
    TmsFault,
    TmsRetryable,
    TmsServerError,
    TmsUnavailable,
)
from carrier_api.tms.metrics import TmsMetrics
from carrier_api.tms.models import BookingConfirmation, Load, LoadDetail, LoadQuery
from carrier_api.tms.protocol import Command, encode_request, is_complete, parse_response

log = logging.getLogger(__name__)


class _AttemptFault(TmsFault):
    """A transport fault that also records whether the request reached the server."""

    def __init__(self, kind, detail: str, sent: bool) -> None:
        super().__init__(kind, detail)
        self.sent = sent


class TmsClient:
    def __init__(
        self,
        host: str,
        port: int,
        token: str,
        *,
        metrics: TmsMetrics,
        circuit: CircuitBreaker,
        connect_timeout_s: float = 2.0,
        attempt_timeout_s: float = 3.5,
        backoff_s: tuple[float, ...] = (0.1, 0.25, 0.5),
        max_response_bytes: int = 65536,
    ) -> None:
        self.host = host
        self.port = port
        self._token = token
        self.metrics = metrics
        self.circuit = circuit
        self.connect_timeout_s = connect_timeout_s
        self.attempt_timeout_s = attempt_timeout_s
        self.backoff_s = backoff_s
        self.max_response_bytes = max_response_bytes

    # --- public operations ----------------------------------------------
    async def query(self, q: LoadQuery, deadline_s: float = 6.0) -> list[Load]:
        records = await self._operation("LOAD_QUERY", q.to_fields(), deadline_s)
        return [Load.from_record(record) for record in records]

    async def get(self, load_id: str, deadline_s: float = 5.0) -> LoadDetail:
        records = await self._operation("LOAD_GET", {"LOAD_ID": load_id}, deadline_s, expect_one=True)
        return LoadDetail.from_record(records[0])

    async def book(
        self, load_id: str, mc_number: str, rate: int, *, max_allowed: int, deadline_s: float = 8.0
    ) -> BookingConfirmation:
        if rate > max_allowed:
            raise CeilingGuardError(f"refusing to book {load_id} at {rate}: above the ceiling")
        fields = {"LOAD_ID": load_id, "MC_NUM": mc_number, "AGREED_RATE": str(rate)}
        records = await self._operation("LOAD_BOOK", fields, deadline_s, expect_one=True, booking=True)
        return BookingConfirmation.from_record(records[0])

    async def echo(self, msg: str, deadline_s: float = 3.0) -> int:
        records = await self._operation("DEBUG_ECHO", {"MSG": msg}, deadline_s, expect_one=True)
        return int(records[0]["FIELDS_PARSED"])

    # --- machinery --------------------------------------------------------
    async def _operation(
        self,
        command: Command,
        fields: Mapping[str, str],
        deadline_s: float,
        *,
        expect_one: bool = False,
        booking: bool = False,
    ) -> list[dict[str, str]]:
        if self.circuit.forced_reason is not None:
            raise TmsUnavailable("maintenance")
        trial = self.circuit.state == "half_open"
        if not self.circuit.allow():
            raise TmsUnavailable("circuit_open")
        try:
            return await self._attempts(
                command, fields, deadline_s, expect_one=expect_one, booking=booking, trial=trial
            )
        finally:
            if trial:
                # A probe that was cancelled (or never sent) must not hold the half-open slot forever.
                self.circuit.release_trial()

    async def _attempts(
        self,
        command: Command,
        fields: Mapping[str, str],
        deadline_s: float,
        *,
        expect_one: bool,
        booking: bool,
        trial: bool,
    ) -> list[dict[str, str]]:
        line = encode_request(command, self._token, fields)
        deadline = time.monotonic() + deadline_s
        attempt = 0
        # True once an attempt reached the server and then faulted: for LOAD_BOOK
        # that booking may have been committed.
        sent_and_faulted = False
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            started = time.monotonic()
            try:
                raw, sent = await self._exchange(line, min(self.attempt_timeout_s, remaining))
                try:
                    records = parse_response(command, raw)
                except TmsFault as fault:
                    raise _AttemptFault(fault.kind, fault.detail, sent=sent) from fault
                if expect_one and len(records) != 1:
                    raise _AttemptFault("malformed", f"expected 1 record, got {len(records)}", sent=True)
            except _AttemptFault as fault:
                self.metrics.record(command, fault.kind, _ms(started))
                sent_and_faulted = sent_and_faulted or fault.sent
                log.info("TMS %s attempt %d faulted: %s", command, attempt + 1, fault)
            except TmsRetryable as exc:
                self.metrics.record(command, "server_error", _ms(started))
                sent_and_faulted = True
                log.info("TMS %s attempt %d server error: %s", command, attempt + 1, exc)
            except TmsAlreadyBooked as exc:
                self.metrics.record(command, "error", _ms(started))
                self.circuit.record_success()
                exc.after_fault = sent_and_faulted
                raise
            except TmsAuthFailed:
                self.metrics.record(command, "error", _ms(started))
                self.circuit.record_failure()
                log.error("TMS rejected our auth token")
                raise
            except TmsServerError:
                self.metrics.record(command, "error", _ms(started))
                self.circuit.record_success()
                raise
            else:
                self.metrics.record(command, "ok", _ms(started))
                self.circuit.record_success()
                return records

            attempt += 1
            if trial:
                break  # a half-open probe gets exactly one attempt
            pause = self.backoff_s[min(attempt - 1, len(self.backoff_s) - 1)]
            await asyncio.sleep(max(0.0, min(pause, deadline - time.monotonic())))

        self.circuit.record_failure()
        if booking and sent_and_faulted:
            raise TmsBookingAmbiguous(f"{command} outcome unknown after {attempt} faulted attempts")
        raise TmsUnavailable("faults")

    async def _exchange(self, line: bytes, timeout: float) -> tuple[bytes, bool]:
        """One connection, one request. Returns (raw reply, whether the request was sent)."""
        attempt_deadline = time.monotonic() + timeout
        buf = b""
        sent = False
        writer = None
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port),
                timeout=min(self.connect_timeout_s, timeout),
            )
            writer.write(line)
            await writer.drain()
            sent = True
            while not is_complete(buf):
                remaining = attempt_deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                chunk = await asyncio.wait_for(reader.read(65536), timeout=remaining)
                if not chunk:
                    break  # server closed early; the parser will call it partial
                buf += chunk
                if len(buf) > self.max_response_bytes:
                    raise _AttemptFault("malformed", "reply exceeds size cap", sent=True)
            return buf, sent
        except TimeoutError as exc:
            kind = "partial" if buf else "timeout"
            raise _AttemptFault(kind, "attempt timed out", sent=sent) from exc
        except OSError as exc:
            raise _AttemptFault("timeout", f"connection error: {exc}", sent=sent) from exc
        finally:
            if writer is not None:
                writer.close()
                try:
                    await asyncio.wait_for(writer.wait_closed(), timeout=0.2)
                except (TimeoutError, OSError):
                    pass


def _ms(started: float) -> float:
    return (time.monotonic() - started) * 1000.0
