"""Apply twin/schema.sql to one Twin environment through the REST SQL endpoint.

    uv run python -m carrier_api.twin.apply --environment production|staging [--check]

Statements go one per request, in file order. Output is only counts and table
names: nothing from .env is ever printed.
"""

import argparse
import asyncio
from collections.abc import Iterable
from pathlib import Path

import httpx

from carrier_api.config import Settings
from carrier_api.twin.client import TwinClient, TwinError
from carrier_api.twin.columns import APP_TABLES, TABLES

SCHEMA_PATH = Path(__file__).resolve().parents[4] / "twin" / "schema.sql"
# Every table twin/schema.sql creates: the API's own and the ops App's.
EXPECTED_TABLES = (*TABLES, *APP_TABLES)
_TABLES_SQL = "select table_name from information_schema.tables where table_schema = current_schema()"


def split_statements(sql: str) -> list[str]:
    """Split a SQL script on ';', dropping '--' comments; quotes ('', with '' escapes) are respected."""
    statements: list[str] = []
    current: list[str] = []
    in_quote = False
    i = 0
    while i < len(sql):
        ch = sql[i]
        if in_quote:
            current.append(ch)
            if ch == "'":
                if sql[i + 1 : i + 2] == "'":
                    current.append("'")
                    i += 2
                    continue
                in_quote = False
        elif ch == "'":
            in_quote = True
            current.append(ch)
        elif ch == "-" and sql[i + 1 : i + 2] == "-":
            end = sql.find("\n", i)
            i = len(sql) if end == -1 else end
            continue
        elif ch == ";":
            statement = "".join(current).strip()
            if statement:
                statements.append(statement)
            current = []
        else:
            current.append(ch)
        i += 1
    tail = "".join(current).strip()
    if tail:
        statements.append(tail)
    return statements


async def apply_schema(client: TwinClient, sql: str) -> int:
    statements = split_statements(sql)
    for statement in statements:
        await client.sql(statement)
    return len(statements)


async def missing_tables(client: TwinClient, expected: Iterable[str]) -> list[str]:
    present = {row.get("table_name") for row in await client.sql(_TABLES_SQL)}
    return [name for name in expected if name not in present]


async def _run(environment: str, check_only: bool, schema: Path) -> int:
    settings = Settings()
    async with httpx.AsyncClient() as http:
        client = TwinClient(
            settings.happyrobot_api_base, settings.happyrobot_api_key.get_secret_value(), http,
            environment=environment, timeout_s=20.0,
        )
        try:
            if not check_only:
                count = await apply_schema(client, schema.read_text())
                print(f"{environment}: applied {count} statements")
            missing = await missing_tables(client, EXPECTED_TABLES)
        except TwinError as exc:
            print(f"{environment}: Twin refused the request (HTTP {exc.status})")
            return 2
    print(f"{environment}: missing: {', '.join(missing) if missing else 'none'}")
    return 1 if missing else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply the Twin schema to one environment.")
    parser.add_argument("--environment", choices=("production", "staging"), required=True)
    parser.add_argument("--check", action="store_true", help="only report missing tables")
    parser.add_argument("--schema", type=Path, default=SCHEMA_PATH)
    args = parser.parse_args(argv)
    return asyncio.run(_run(args.environment, args.check, args.schema))


if __name__ == "__main__":
    raise SystemExit(main())
