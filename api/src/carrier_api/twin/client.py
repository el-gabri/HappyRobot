"""Thin client for the Twin REST API (https://platform.happyrobot.ai/api/v2)."""

import json
import re
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import httpx

_TABLE = re.compile(r"[a-z_][a-z0-9_]{0,62}")


class TwinError(Exception):
    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"Twin HTTP {status}: {body[:300]}")
        self.status = status
        self.body = body


def _jsonable(value: Any) -> Any:
    """Plain JSON for a jsonb value (nested datetimes and Decimals included)."""
    if isinstance(value, datetime):
        # Twin timestamp columns are zone-less; we always store UTC.
        if value.tzinfo is not None:
            value = value.astimezone(UTC).replace(tzinfo=None)
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _cell(value: Any) -> str | None:
    """One column value the way Twin's REST API takes it: always a string.

    Checked live (2026-11-19): numbers, booleans, arrays, objects and (on insert) null are
    rejected; Twin converts the string to the column's type itself.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (datetime, date)):
        return _jsonable(value)
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(_jsonable(value))
    return str(value)


class TwinClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        http: httpx.AsyncClient,
        environment: str = "production",
        timeout_s: float = 5.0,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._http = http
        self._timeout = timeout_s
        self._headers = {"Authorization": f"Bearer {api_key}", "x-twin-environment": environment}

    @staticmethod
    def _table(table: str) -> str:
        if not _TABLE.fullmatch(table):
            raise ValueError(f"unsafe table name: {table!r}")
        return table

    async def _request(self, method: str, path: str, payload: dict) -> httpx.Response:
        try:
            response = await self._http.request(
                method, f"{self._base}{path}", json=payload, headers=self._headers, timeout=self._timeout
            )
        except httpx.HTTPError as exc:
            raise TwinError(0, type(exc).__name__) from exc
        if response.status_code >= 300:
            raise TwinError(response.status_code, response.text)
        return response

    async def insert(self, table: str, values: dict) -> None:
        # Null is refused on insert: an absent column is stored as NULL anyway.
        cells = {key: _cell(value) for key, value in values.items() if value is not None}
        await self._request("POST", f"/twin/tables/{self._table(table)}/rows", {"values": cells})

    async def update(self, table: str, primary_key: dict, updates: dict) -> None:
        # On update, null is accepted and clears the column.
        await self._request(
            "PATCH",
            f"/twin/tables/{self._table(table)}/rows",
            {
                "primaryKey": {key: _cell(value) for key, value in primary_key.items()},
                "updates": {key: _cell(value) for key, value in updates.items()},
            },
        )

    async def sql(self, statement: str) -> list[dict]:
        return (await self.sql_page(statement))[0]

    async def sql_page(self, statement: str) -> tuple[list[dict], bool]:
        """The rows, and whether Twin says it cut the answer short (row or size cap)."""
        response = await self._request("POST", "/twin/sql", {"sql": statement})
        body = response.json()
        return body.get("rows", []), bool(body.get("truncated"))
