import json
from pathlib import Path

import httpx
import pytest

from carrier_api.twin.apply import apply_schema, missing_tables, split_statements
from carrier_api.twin.client import TwinClient

SCHEMA = Path(__file__).parents[3] / "twin" / "schema.sql"
BASE = "https://twin.test/api/v2"


@pytest.fixture
async def client():
    async with httpx.AsyncClient() as http:
        yield TwinClient(BASE, "hr-key", http, environment="staging")


def test_split_drops_comments_and_blank_statements():
    sql = "-- header\ncreate table a (x int4);\n\n-- note\ncreate table b (y text);\n"
    assert split_statements(sql) == ["create table a (x int4)", "create table b (y text)"]


def test_split_keeps_semicolons_inside_quotes():
    assert split_statements("insert into t values ('a;b');") == ["insert into t values ('a;b')"]


def test_split_keeps_double_dashes_inside_quotes():
    assert split_statements("insert into t values ('a--b');") == ["insert into t values ('a--b')"]


def test_schema_file_splits_into_twelve_statements():
    assert len(split_statements(SCHEMA.read_text())) == 12  # 10 API tables + the App's ops_audit + policy seed


def test_schema_check_covers_the_app_tables():
    from carrier_api.twin.apply import EXPECTED_TABLES

    assert "ops_audit" in EXPECTED_TABLES
    assert "calls" in EXPECTED_TABLES


async def test_apply_posts_each_statement_in_order(respx_mock, client):
    route = respx_mock.post(f"{BASE}/twin/sql").respond(json={"rows": []})
    assert await apply_schema(client, "create table a (x int4); create table b (y text);") == 2
    assert [json.loads(c.request.content)["sql"] for c in route.calls] == [
        "create table a (x int4)", "create table b (y text)",
    ]
    assert route.calls[0].request.headers["x-twin-environment"] == "staging"


async def test_missing_tables_reports_absent_names(respx_mock, client):
    respx_mock.post(f"{BASE}/twin/sql").respond(json={"rows": [{"table_name": "calls"}]})
    assert await missing_tables(client, ["calls", "offers"]) == ["offers"]
