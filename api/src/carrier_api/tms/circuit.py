"""Circuit breaker over TMS *operations* (an operation = all retries of one call)."""

from typing import Literal

from carrier_api.clock import Clock

CircuitState = Literal["closed", "open", "half_open", "forced_open"]


class CircuitBreaker:
    def __init__(self, clock: Clock, failure_threshold: int = 6, open_seconds: float = 20.0) -> None:
        self._clock = clock
        self._threshold = failure_threshold
        self._open_seconds = open_seconds
        self._failures = 0
        self._opened_at: float | None = None
        self._trial_in_flight = False
        self.forced_reason: str | None = None

    @property
    def state(self) -> CircuitState:
        if self.forced_reason is not None:
            return "forced_open"
        if self._opened_at is None:
            return "closed"
        if self._clock.monotonic() - self._opened_at >= self._open_seconds:
            return "half_open"
        return "open"

    def allow(self) -> bool:
        state = self.state
        if state == "closed":
            return True
        if state == "half_open" and not self._trial_in_flight:
            self._trial_in_flight = True
            return True
        return False

    def release_trial(self) -> None:
        """A half-open probe ended without recording a result (cancelled, or never sent).

        Free the slot so the next operation can probe; a no-op once success or failure was recorded.
        """
        self._trial_in_flight = False

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None
        self._trial_in_flight = False

    def record_failure(self) -> None:
        if self._opened_at is not None:
            # A failed half-open trial re-opens the circuit for another full period.
            self._opened_at = self._clock.monotonic()
            self._trial_in_flight = False
            return
        self._failures += 1
        if self._failures >= self._threshold:
            self._opened_at = self._clock.monotonic()

    def force_open(self, reason: str) -> None:
        """Maintenance mode: every operation fails fast until clear_force()."""
        self.forced_reason = reason

    def clear_force(self) -> None:
        self.forced_reason = None
