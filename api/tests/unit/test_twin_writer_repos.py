import asyncio
import re
from collections import deque
from decimal import Decimal
from pathlib import Path

import pytest

from carrier_api.negotiation.policy import Policy
from carrier_api.twin.client import TwinError
from carrier_api.twin.columns import APP_TABLES, TABLES
from carrier_api.twin.repos import TwinCarrierRepo, TwinLedgerRepo, TwinPolicyRepo
from carrier_api.twin.writer import TwinWriter
from tests.fakes import FakeClock

SCHEMA = Path(__file__).parents[3] / "twin" / "schema.sql"


class FakeTwinClient:
    def __init__(self, failures=(), delay: float = 0.0) -> None:
        self.ops: list[tuple] = []
        self.failures = deque(failures)
        self.delay = delay
        self.sql_calls: list[str] = []
        self.sql_rows: list[dict] = []
        self.sql_error: Exception | None = None

    async def _gate(self) -> None:
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.failures:
            status = self.failures.popleft()
            if status:
                raise TwinError(status, "boom")

    async def insert(self, table, values):
        await self._gate()
        self.ops.append(("insert", table, values))

    async def update(self, table, primary_key, updates):
        await self._gate()
        self.ops.append(("update", table, primary_key, updates))

    async def sql(self, statement):
        self.sql_calls.append(statement)
        if self.sql_error:
            raise self.sql_error
        return self.sql_rows


async def run_until_drained(writer: TwinWriter) -> None:
    task = asyncio.create_task(writer.run())
    try:
        await writer.drain(2.0)
    finally:
        task.cancel()


async def test_critical_write_waits_behind_queued_writes():
    # A call's queued INSERT (or an older update) must land before its critical update.
    client = FakeTwinClient()
    writer = TwinWriter(client, FakeClock(), backoff_s=(0.01,))
    writer.enqueue_insert("calls", {"call_id": "r1", "status": "NEW"})
    task = asyncio.create_task(writer.run())
    try:
        ok = await writer.write_now("update", "calls", pk={"call_id": "r1"}, updates={"status": "AGREED"})
    finally:
        task.cancel()
    assert ok is True
    assert [(op[0], op[1]) for op in client.ops] == [("insert", "calls"), ("update", "calls")]


async def test_critical_write_that_times_out_keeps_its_place_in_the_queue():
    client = FakeTwinClient(delay=0.2)
    writer = TwinWriter(client, FakeClock(), backoff_s=(0.01,))
    writer.enqueue_insert("calls", {"call_id": "r1", "status": "NEW"})
    task = asyncio.create_task(writer.run())
    try:
        ok = await writer.write_now(
            "update", "calls", pk={"call_id": "r1"}, updates={"status": "AGREED"}, timeout_s=0.05
        )
        assert ok is False
        assert await writer.drain(2.0)
    finally:
        task.cancel()
    assert [(op[0], op[1]) for op in client.ops] == [("insert", "calls"), ("update", "calls")]


async def test_writer_preserves_order_and_retries_head():
    client = FakeTwinClient(failures=[500, 500])
    writer = TwinWriter(client, FakeClock(), backoff_s=(0.0,))
    writer.enqueue_insert("calls", {"call_id": "r1"})
    writer.enqueue_update("calls", {"call_id": "r1"}, {"outcome": "no_match"})
    await run_until_drained(writer)
    assert [(op[0], op[1]) for op in client.ops] == [("insert", "calls"), ("update", "calls")]
    assert writer.queue_depth() == 0


async def test_writer_drops_permanent_client_errors_after_retries():
    client = FakeTwinClient(failures=[400, 400, 400, 400])
    writer = TwinWriter(client, FakeClock(), backoff_s=(0.0,))
    writer.enqueue_insert("call_events", {"event_id": "e1"})
    writer.enqueue_insert("call_events", {"event_id": "e2"})
    await run_until_drained(writer)
    assert [op[2]["event_id"] for op in client.ops] == ["e2"]
    assert writer.dropped() == 1


async def test_write_now_success_returns_true():
    client = FakeTwinClient()
    writer = TwinWriter(client, FakeClock())
    assert await writer.write_now("insert", "bookings", values={"booking_id": "b1"}) is True
    assert client.ops == [("insert", "bookings", {"booking_id": "b1"})]


async def test_write_now_times_out_then_queues():
    client = FakeTwinClient(delay=0.5)
    writer = TwinWriter(client, FakeClock())
    ok = await writer.write_now("insert", "bookings", values={"booking_id": "b1"}, timeout_s=0.05)
    assert ok is False
    assert writer.queue_depth() == 1


async def test_writer_drops_oldest_when_full():
    writer = TwinWriter(FakeTwinClient(), FakeClock(), max_queue=2)
    for event_id in ("e1", "e2", "e3"):
        writer.enqueue_insert("call_events", {"event_id": event_id})
    assert writer.dropped() == 1
    assert writer.queue_depth() == 2


def test_writer_rejects_unknown_column():
    writer = TwinWriter(FakeTwinClient(), FakeClock())
    with pytest.raises(ValueError):
        writer.enqueue_insert("calls", {"bogus": 1})
    with pytest.raises(ValueError):
        writer.enqueue_update("calls", {"call_id": "r1"}, {"bogus": 1})
    with pytest.raises(ValueError):
        writer.enqueue_insert("no_such_table", {"a": 1})


async def test_carrier_repo_rejects_non_digit_mc_without_sql():
    client = FakeTwinClient()
    with pytest.raises(ValueError):
        await TwinCarrierRepo(client).get("133655' or '1'='1")
    assert client.sql_calls == []


async def test_carrier_repo_maps_row():
    client = FakeTwinClient()
    client.sql_rows = [{
        "mc_number": "765432", "dot_number": "1234567", "legal_name": "ACME FREIGHT LLC",
        "contact_email": "dispatch@acme.test", "contact_phone": "3125550199",
        "contact_source": "ops_verified", "status": "blocked", "block_reason": "fraud review",
    }]
    record = await TwinCarrierRepo(client).get("MC-765432")
    assert client.sql_calls == ["select * from carriers where mc_number = '765432'"]
    assert record.dot_number == 1234567
    assert record.status == "blocked"
    client.sql_rows = []
    assert await TwinCarrierRepo(client).get("765432") is None


async def test_policy_repo_validates_and_caches():
    clock = FakeClock()
    client = FakeTwinClient()
    client.sql_rows = [{"round1_pct": 0.5, "round2_pct": 0.4, "round3_pct": 0.9, "round_to": 5}]
    repo = TwinPolicyRepo(client, clock)
    assert await repo.get() == Policy()

    clock.advance(31)
    client.sql_rows = [{"round1_pct": 0.3, "round2_pct": 0.6, "round3_pct": 0.8, "round_to": 10}]
    expected = Policy((Decimal("0.3"), Decimal("0.6"), Decimal("0.8")), 10)
    assert await repo.get() == expected
    assert await repo.get() == expected
    assert len(client.sql_calls) == 2


async def test_policy_repo_defaults_on_error_or_missing_row():
    client = FakeTwinClient()
    client.sql_error = TwinError(503, "down")
    assert await TwinPolicyRepo(client, FakeClock()).get() == Policy()
    client.sql_error = None
    client.sql_rows = []
    assert await TwinPolicyRepo(client, FakeClock()).get() == Policy()


@pytest.mark.parametrize("row", [
    {"round1_pct": "NaN", "round2_pct": 0.7, "round3_pct": 0.9, "round_to": 5},
    {"round1_pct": [0.4], "round2_pct": 0.7, "round3_pct": 0.9, "round_to": 5},
])
async def test_policy_repo_defaults_on_unexpected_values(row):
    client = FakeTwinClient()
    client.sql_rows = [row]
    assert await TwinPolicyRepo(client, FakeClock()).get() == Policy()


async def test_ledger_repo_loads_active_bookings():
    client = FakeTwinClient()
    client.sql_rows = [{"load_id": "LD1", "call_id": "r1"}, {"load_id": "LD2", "call_id": "r2"}]
    assert await TwinLedgerRepo(client).load() == {"LD1": "r1", "LD2": "r2"}
    assert "status in ('reserved', 'reserved_pending', 'confirmed')" in client.sql_calls[0]


def test_schema_sql_matches_columns_registry():
    text = SCHEMA.read_text()
    tables = {}
    for name, body in re.findall(r"create table if not exists (\w+) \((.*?)\n\);", text, flags=re.S):
        columns = []
        for line in body.strip().splitlines():
            token = line.strip().split()[0]
            if token.lower() not in {"primary", "constraint", "unique"}:
                columns.append(token)
        tables[name] = tuple(columns)
    assert tables == {**TABLES, **APP_TABLES}
    assert "insert into negotiation_policy" in text
