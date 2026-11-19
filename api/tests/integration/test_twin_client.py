import json
from datetime import UTC, datetime
from decimal import Decimal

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
        "values": {"call_id": "r1", "started_at": "2026-11-18T15:00:00", "offered_load_ids": '["LD1"]'}
    }
    assert request.headers["Authorization"] == "Bearer k"
    assert request.headers["x-twin-environment"] == "production"


async def test_insert_sends_every_value_as_a_string_and_leaves_out_nulls(respx_mock, twin):
    # Twin's REST API (checked live 2026-11-19) rejects any non-string value, including null, on insert;
    # it converts strings to the column type itself.
    route = respx_mock.post(f"{BASE}/twin/tables/call_events/rows").mock(return_value=httpx.Response(201))
    await twin.insert("call_events", {
        "event_id": "e1", "amount": 2150, "load_id": None, "detail": {"a": 1, "b": None},
        "pct": Decimal("0.40"), "ratio": 0.7, "flag": True, "off": False, "dot_number": 264184,
    })
    assert json.loads(route.calls.last.request.content)["values"] == {
        "event_id": "e1", "amount": "2150", "detail": '{"a": 1, "b": null}', "pct": "0.40", "ratio": "0.7",
        "flag": "true", "off": "false", "dot_number": "264184",
    }


async def test_update_patches_primary_key(respx_mock, twin):
    route = respx_mock.patch(f"{BASE}/twin/tables/calls/rows").mock(return_value=httpx.Response(200, json={}))
    await twin.update("calls", {"call_id": "r1"}, {"outcome": "no_match"})
    assert json.loads(route.calls.last.request.content) == {
        "primaryKey": {"call_id": "r1"},
        "updates": {"outcome": "no_match"},
    }


async def test_update_sends_strings_and_keeps_null_to_clear_a_column(respx_mock, twin):
    # On updates Twin accepts null (it clears the column), and every other value as a string.
    route = respx_mock.patch(f"{BASE}/twin/tables/calls/rows").mock(return_value=httpx.Response(200, json={}))
    await twin.update("calls", {"call_id": "r1"}, {"outcome": None, "counter_rounds": 3, "tms_degraded": True})
    assert json.loads(route.calls.last.request.content)["updates"] == {
        "outcome": None, "counter_rounds": "3", "tms_degraded": "true",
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
