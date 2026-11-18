import json
from datetime import UTC, datetime

import httpx
import pytest

from carrier_api.twin.client import TwinClient, TwinError

BASE = "https://platform.happyrobot.ai/api/v2"


@pytest.fixture
async def twin():
    async with httpx.AsyncClient() as http:
        yield TwinClient(BASE, "k", http)


async def test_insert_posts_values_with_bearer_and_env_header(respx_mock, twin):
    route = respx_mock.post(f"{BASE}/twin/tables/calls/rows").mock(return_value=httpx.Response(201))
    started = datetime(2026, 11, 18, 15, 0, tzinfo=UTC)
    await twin.insert("calls", {"call_id": "r1", "started_at": started, "offered_load_ids": ["LD1"]})
    request = route.calls.last.request
    assert json.loads(request.content) == {
        "values": {"call_id": "r1", "started_at": "2026-11-18T15:00:00", "offered_load_ids": ["LD1"]}
    }
    assert request.headers["Authorization"] == "Bearer k"
    assert request.headers["x-twin-environment"] == "production"


async def test_update_patches_primary_key(respx_mock, twin):
    route = respx_mock.patch(f"{BASE}/twin/tables/calls/rows").mock(return_value=httpx.Response(200, json={}))
    await twin.update("calls", {"call_id": "r1"}, {"outcome": "no_match"})
    assert json.loads(route.calls.last.request.content) == {
        "primaryKey": {"call_id": "r1"},
        "updates": {"outcome": "no_match"},
    }


async def test_sql_returns_rows(respx_mock, twin):
    route = respx_mock.post(f"{BASE}/twin/sql").mock(
        return_value=httpx.Response(200, json={"command": "SELECT", "rows": [{"x": 1}], "rowCount": 1})
    )
    assert await twin.sql("select 1 as x") == [{"x": 1}]
    assert json.loads(route.calls.last.request.content) == {"sql": "select 1 as x"}


async def test_twin_error_raises_on_400(respx_mock, twin):
    respx_mock.post(f"{BASE}/twin/tables/calls/rows").mock(
        return_value=httpx.Response(400, json={"error": "Bad Request", "message": "unknown column"})
    )
    with pytest.raises(TwinError) as exc:
        await twin.insert("calls", {"call_id": "r1"})
    assert exc.value.status == 400


async def test_network_error_raises_twin_error(respx_mock, twin):
    respx_mock.post(f"{BASE}/twin/sql").mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(TwinError) as exc:
        await twin.sql("select 1")
    assert exc.value.status == 0


async def test_rejects_unsafe_table_name(twin):
    with pytest.raises(ValueError):
        await twin.insert("calls/../x", {"a": 1})
