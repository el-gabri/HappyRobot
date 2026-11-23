"""Shared test doubles."""

from datetime import UTC, datetime, timedelta

from carrier_api.fmcsa.models import ContactOption, Eligibility, VerifiedCarrier
from carrier_api.negotiation.policy import Policy
from carrier_api.otp.sender import DeliveryFailed
from carrier_api.twin.writer import _check_columns

CARRIER_NAME = "ACME FREIGHT LLC"
EMAIL = ContactOption("email", "ops@example.com", "o***@example.com", "fmcsa_census")
SMS = ContactOption("sms", "8005550123", "ending in 0123", "fmcsa_census")


class RecordingWriter:
    """Stands in for TwinWriter: same column validation, records instead of sending."""

    def __init__(self) -> None:
        self.ops: list[tuple] = []
        self.critical: list[tuple] = []

    def enqueue_insert(self, table: str, values: dict) -> None:
        _check_columns(table, values)
        self.ops.append(("insert", table, values))

    def enqueue_update(self, table: str, pk: dict, updates: dict) -> None:
        _check_columns(table, pk, updates)
        self.ops.append(("update", table, pk, updates))

    async def write_now(self, kind, table, values=None, pk=None, updates=None, timeout_s=1.5) -> bool:
        _check_columns(table, values, pk, updates)
        self.critical.append((kind, table, values if kind == "insert" else (pk, updates)))
        return True

    def rows(self, table: str, kind: str = "insert") -> list[dict]:
        """Every row inserted (or update dict applied) to a table, queued or critical."""
        out = [op[2] if kind == "insert" else op[3] for op in self.ops if op[0] == kind and op[1] == table]
        out += [op[2] if kind == "insert" else op[2][1] for op in self.critical if op[0] == kind and op[1] == table]
        return out

    def events(self) -> list[str]:
        return [row["type"] for row in self.rows("call_events")]

    def queue_depth(self) -> int:
        return 0

    def dropped(self) -> int:
        return 0


class FakeClock:
    """A controllable Clock: time only moves when a test calls advance()."""

    def __init__(self, start: datetime = datetime(2026, 11, 18, 15, 0, tzinfo=UTC)) -> None:
        self._start = start
        self._elapsed = 0.0

    def now(self) -> datetime:
        return self._start + timedelta(seconds=self._elapsed)

    def monotonic(self) -> float:
        return self._elapsed

    def advance(self, seconds: float) -> None:
        self._elapsed += seconds


class FakeSender:
    """Records delivered codes instead of calling the HappyRobot OTP Sender workflow."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.fail_next = False

    async def deliver(self, channel, to, code, carrier_name, ttl_minutes) -> None:
        if self.fail_next:
            self.fail_next = False
            raise DeliveryFailed("hook down")
        self.calls.append(dict(channel=channel, to=to, code=code, carrier_name=carrier_name, ttl_minutes=ttl_minutes))

    @property
    def last_code(self) -> str:
        return self.calls[-1]["code"]


def eligible_carrier(contacts=(EMAIL, SMS), name: str = CARRIER_NAME) -> VerifiedCarrier:
    snapshot = {"legalName": name, "dotNumber": 1234567, "allowedToOperate": "Y"}
    return VerifiedCarrier(Eligibility(True, "ELIGIBLE", name, 1234567, snapshot), list(contacts), None)


def ineligible_carrier(reason: str) -> VerifiedCarrier:
    snapshot = None if reason in ("NOT_FOUND", "FMCSA_UNAVAILABLE") else {"legalName": CARRIER_NAME}
    name = None if snapshot is None else CARRIER_NAME
    return VerifiedCarrier(Eligibility(False, reason, name, None, snapshot), [], None)


class FakeVerifier:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.results: dict[str, VerifiedCarrier] = {}
        self.default = eligible_carrier()

    async def verify(self, mc: str) -> VerifiedCarrier:
        self.calls.append(mc)
        return self.results.get(mc, self.default)

    def cache_entries(self) -> int:
        return 0


class StaticPolicyRepo:
    def __init__(self, policy: Policy | None = None) -> None:
        self.policy = policy or Policy()

    async def get(self) -> Policy:
        return self.policy
