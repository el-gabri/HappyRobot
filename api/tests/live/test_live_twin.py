"""Contract tests against the real Twin REST API, staging schema. Opt-in:

    LIVE_TWIN=1 uv run pytest -m live tests/live/test_live_twin.py -v

They pin what Twin accepts, as first observed on 2026-11-19: every value is sent as a string,
null is refused on insert (so it is left out) but clears a column on update, and SQL reads
come back typed. Rows are created under a random id and deleted afterwards.
"""

import os
import uuid
from datetime import UTC, datetime

import httpx
import pytest

from carrier_api.config import Settings
from carrier_api.twin.client import TwinClient, TwinError

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("LIVE_TWIN") != "1", reason="set LIVE_TWIN=1 to hit the real Twin"),
]


@pytest.fixture
async def twin():
    settings = Settings()
    async with httpx.AsyncClient() as http:
        yield TwinClient(
            settings.happyrobot_api_base, settings.happyrobot_api_key.get_secret_value(), http,
            environment="staging", timeout_s=20.0,
        )


async def test_typed_values_round_trip_through_the_rest_api(twin):
    call_id = f"live-{uuid.uuid4().hex[:12]}"  # generated here, so safe to inline in SQL
    try:
        await twin.insert("calls", {
            "call_id": call_id, "environment": "development", "status": "NEW", "counter_rounds": 2,
            "tms_degraded": False, "offered_load_ids": ["LD1"], "run_url": None,
            "started_at": datetime(2026, 11, 19, 20, 0, tzinfo=UTC),
        })
        await twin.insert("call_events", {
            "event_id": str(uuid.uuid4()), "call_id": call_id, "ts": datetime.now(UTC), "type": "live_probe",
            "amount": 2150, "load_id": None, "detail": {"a": 1, "b": None},
        })
        await twin.update("calls", {"call_id": call_id}, {"counter_rounds": 3, "tms_degraded": True, "outcome": None})

        [call] = await twin.sql(
            f"select counter_rounds, tms_degraded, offered_load_ids, outcome, run_url from calls where call_id = '{call_id}'"
        )
        assert call == {
            "counter_rounds": 3, "tms_degraded": True, "offered_load_ids": ["LD1"], "outcome": None, "run_url": None,
        }
        [event] = await twin.sql(f"select amount, detail, load_id from call_events where call_id = '{call_id}'")
        assert event == {"amount": 2150, "detail": {"a": 1, "b": None}, "load_id": None}
    finally:
        await twin.sql(f"delete from call_events where call_id = '{call_id}'")
        await twin.sql(f"delete from calls where call_id = '{call_id}'")


async def test_update_of_a_missing_row_is_404(twin):
    with pytest.raises(TwinError) as caught:
        await twin.update("calls", {"call_id": "live-missing-row"}, {"outcome": "other"})
    assert caught.value.status == 404
