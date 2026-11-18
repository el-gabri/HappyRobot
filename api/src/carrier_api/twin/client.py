"""Thin client for the Twin REST API (https://platform.happyrobot.ai/api/v2)."""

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
                method, f"{self._base}{path}", json=_jsonable(payload), headers=self._headers, timeout=self._timeout
            )
        except httpx.HTTPError as exc:
            raise TwinError(0, type(exc).__name__) from exc
        if response.status_code >= 300:
            raise TwinError(response.status_code, response.text)
        return response

    async def insert(self, table: str, values: dict) -> None:
        await self._request("POST", f"/twin/tables/{self._table(table)}/rows", {"values": values})

    async def update(self, table: str, primary_key: dict, updates: dict) -> None:
        await self._request(
            "PATCH", f"/twin/tables/{self._table(table)}/rows", {"primaryKey": primary_key, "updates": updates}
        )

    async def sql(self, statement: str) -> list[dict]:
        response = await self._request("POST", "/twin/sql", {"sql": statement})
        return response.json().get("rows", [])
