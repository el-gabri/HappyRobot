"""Fake legacy TMS speaking the same line protocol as the real one.

It reproduces the fault categories observed on the live server so the adapter
can be tested deterministically: hang, partial, malformed, delayed close and
SERVER_ERROR. On LOAD_BOOK every fault is applied *after* the booking is
committed, which is the worst case for an integration (an ambiguous success).
"""

import asyncio
import json
import random
from collections import deque
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from importlib import resources

from carrier_api.tms.models import CHICAGO
from carrier_api.tms.schema import FIELD_WIDTHS, GET_FIELDS, QUERY_FIELDS

FAULT_KINDS: tuple[str, ...] = ("hang", "partial", "malformed", "delayed_close", "server_error")
OPERATIONAL_COMMANDS = frozenset({"LOAD_QUERY", "LOAD_GET", "LOAD_BOOK"})
FILTER_KEYS: tuple[str, ...] = (
    "ORIG_CITY", "ORIG_STATE", "ORIG_ZIP", "DEST_CITY", "DEST_STATE", "DEST_ZIP", "EQTYPE", "PICKUP_DATE",
)
SERVER_MAX_RESULTS = 50

ERR_AUTH = "ERR|CODE:AUTH_FAILED|MSG:Invalid or missing auth token\r\n"
ERR_NO_FILTER = "ERR|CODE:MISSING_FIELD|MSG:At least one filter required\r\n"
ERR_MISSING = "ERR|CODE:MISSING_FIELD|MSG:missing required field\r\n"
ERR_UNKNOWN_LOAD = "ERR|CODE:UNKNOWN_LOAD|MSG:load not found\r\n"
ERR_BOOKED = "ERR|CODE:ALREADY_BOOKED|MSG:load not available\r\n"
ERR_RATE = "ERR|CODE:INVALID_RATE|MSG:rate rejected\r\n"
ERR_UNKNOWN_CMD = "ERR|CODE:UNKNOWN_CMD|MSG:unknown command\r\n"
ERR_SERVER = "ERR|CODE:SERVER_ERROR|MSG:internal error\r\n"


class FaultPlan:
    """Decides the fault (or "ok") for each operational request."""

    def __init__(self, script: Iterable[str] = (), rate: float = 0.0, seed: int | None = None) -> None:
        self._script = deque(script)
        self._rate = rate
        self._rng = random.Random(seed) if rate > 0 else None

    @classmethod
    def none(cls) -> "FaultPlan":
        return cls()

    @classmethod
    def script(cls, kinds: list[str]) -> "FaultPlan":
        unknown = set(kinds) - set(FAULT_KINDS) - {"ok"}
        if unknown:
            raise ValueError(f"unknown fault kinds: {sorted(unknown)}")
        return cls(script=kinds)

    @classmethod
    def random(cls, rate: float, seed: int) -> "FaultPlan":
        return cls(rate=rate, seed=seed)

    def next(self) -> str:
        if self._script:
            return self._script.popleft()
        if self._rng is not None and self._rng.random() < self._rate:
            return self._rng.choice(FAULT_KINDS)
        return "ok"


def load_default_board() -> list[dict]:
    return json.loads(resources.files("fake_tms").joinpath("board.json").read_text(encoding="utf-8"))


def _tms_time(value: datetime) -> str:
    return value.astimezone(CHICAGO).strftime("%Y%m%d%H%M%S")


class FakeTms:
    def __init__(
        self,
        loads: list[dict],
        token: str,
        faults: FaultPlan | None = None,
        now: datetime | None = None,
        hang_seconds: float = 30.0,
        delayed_close_seconds: float = 10.0,
        idle_timeout: float = 30.0,
    ) -> None:
        self.token = token
        self.faults = faults or FaultPlan.none()
        self.now = now or datetime.now(CHICAGO)
        self.hang_seconds = hang_seconds
        self.delayed_close_seconds = delayed_close_seconds
        self.idle_timeout = idle_timeout
        self.requests: list[str] = []
        self.bookings: dict[str, tuple[str, int]] = {}
        self.invalid_rate_rule: Callable[[int, int, int], bool] = lambda rate, posted, max_buy: rate <= 0
        self.port: int | None = None
        self._loads = {load["load_id"]: self._materialize(load) for load in loads}
        self._booking_seq = 91000
        self._server: asyncio.Server | None = None
        self._tasks: set[asyncio.Task] = set()

    # --- lifecycle -------------------------------------------------------
    async def start(self, host: str = "127.0.0.1", port: int = 0) -> int:
        self._server = await asyncio.start_server(self._handle, host, port)
        self.port = self._server.sockets[0].getsockname()[1]
        return self.port

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._server is not None:
            await self._server.wait_closed()

    # --- data ------------------------------------------------------------
    def _materialize(self, load: dict) -> dict:
        pickup = self.now + timedelta(hours=load["pickup_in_hours"])
        return {**load, "pickup": pickup, "delivery": pickup + timedelta(hours=load["transit_hours"])}

    def _value(self, load: dict, key: str) -> str:
        values = {
            "LOAD_ID": load["load_id"],
            "ORIG_CITY": load["orig_city"],
            "ORIG_STATE": load["orig_state"],
            "ORIG_ZIP": load["orig_zip"],
            "DEST_CITY": load["dest_city"],
            "DEST_STATE": load["dest_state"],
            "DEST_ZIP": load["dest_zip"],
            "PICKUP_DT": _tms_time(load["pickup"]),
            "DELIVERY_DT": _tms_time(load["delivery"]),
            "EQTYPE": load["equipment"],
            "RATE": load["rate"],
            "WEIGHT": load["weight"],
            "COMMODITY": load["commodity"],
            "PIECES": load["pieces"],
            "MILES": load["miles"],
            "DIMS": load["dims"],
            "NOTES": load["notes"],
            "STATUS": "BOOKED" if load["load_id"] in self.bookings else "OPEN",
            "MAX_BUY": load["max_buy"],
        }
        width = FIELD_WIDTHS[key]
        return str(values[key]).ljust(width)[:width]

    def _record(self, load: dict, fields: Iterable[str]) -> str:
        return "|".join(f"{key}:{self._value(load, key)}" for key in fields)

    @staticmethod
    def _matches(load: dict, filters: dict[str, str]) -> bool:
        for key, wanted in filters.items():
            if key == "EQTYPE" and load["equipment"] != wanted:
                return False
            if key == "PICKUP_DATE" and load["pickup"].strftime("%Y%m%d") != wanted:
                return False
            if key.endswith("_CITY"):
                city = load["orig_city"] if key.startswith("ORIG") else load["dest_city"]
                if not city.casefold().startswith(wanted.casefold()):
                    return False
            if key.endswith(("_STATE", "_ZIP")):
                field = key.split("_", 1)[0].lower() + "_" + key.split("_", 1)[1].lower()
                if load[field] != wanted:
                    return False
        return True

    # --- commands --------------------------------------------------------
    def _query(self, fields: dict[str, str]) -> str:
        filters = {key: fields[key] for key in FILTER_KEYS if fields.get(key)}
        if not filters:
            return ERR_NO_FILTER
        try:
            requested = int(fields.get("MAX_RESULTS", "25"))
        except ValueError:
            requested = 25
        limit = max(0, min(requested, SERVER_MAX_RESULTS))
        matches = [
            load for load in sorted(self._loads.values(), key=lambda item: item["load_id"])
            if load["load_id"] not in self.bookings and self._matches(load, filters)
        ][:limit]
        return "".join(self._record(load, QUERY_FIELDS) + "\r\n" for load in matches) + "END\r\n"

    def _get(self, fields: dict[str, str]) -> str:
        load_id = fields.get("LOAD_ID")
        if not load_id:
            return ERR_MISSING
        load = self._loads.get(load_id)
        if load is None:
            return ERR_UNKNOWN_LOAD
        return self._record(load, (*GET_FIELDS, "MAX_BUY")) + "\r\nEND\r\n"

    def _book(self, fields: dict[str, str]) -> str:
        if not all(fields.get(key) for key in ("LOAD_ID", "MC_NUM", "AGREED_RATE")):
            return ERR_MISSING
        load = self._loads.get(fields["LOAD_ID"])
        if load is None:
            return ERR_UNKNOWN_LOAD
        if load["load_id"] in self.bookings:
            return ERR_BOOKED
        try:
            rate = int(fields["AGREED_RATE"])
        except ValueError:
            return ERR_RATE
        if self.invalid_rate_rule(rate, load["rate"], load["max_buy"]):
            return ERR_RATE
        self.bookings[load["load_id"]] = (fields["MC_NUM"], rate)
        self._booking_seq += 1
        stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        load_id = load["load_id"].ljust(FIELD_WIDTHS["LOAD_ID"])
        return f"LOAD_ID:{load_id}|BOOKING_REF:BR{self._booking_seq:014d}|STATUS:BOOKED|TIMESTAMP:{stamp}\r\nEND\r\n"

    # --- connection handling ---------------------------------------------
    @staticmethod
    def _parse_request(text: str) -> tuple[dict[str, str], int]:
        fields: dict[str, str] = {}
        parsed = 0
        for token in text.split("|"):
            key, sep, value = token.partition(":")
            if sep and key:
                fields[key] = value
                parsed += 1
        return fields, parsed

    @staticmethod
    async def _send(writer: asyncio.StreamWriter, data: str) -> None:
        writer.write(data.encode("ascii", errors="replace"))
        await writer.drain()

    async def _respond(self, writer: asyncio.StreamWriter, response: str, fault: str) -> None:
        if fault == "hang":
            await asyncio.sleep(self.hang_seconds)
            return
        if fault == "server_error":
            await self._send(writer, ERR_SERVER)
            return
        if fault == "partial":
            lines = response.split("\r\n")
            data = lines[0] + "\r\n" if len(lines) > 2 else response[: max(1, len(response) // 2)]
            await self._send(writer, data)
            return
        if fault == "malformed":
            first = response.split("\r\n", 1)[0]
            if first and first != "END" and not first.startswith("ERR|"):
                data = response.replace(first, first.replace("|", "|XX        |", 1), 1)
            else:
                data = "EN|XD\r\n"
            await self._send(writer, data)
            return
        await self._send(writer, response)
        if fault == "delayed_close":
            await asyncio.sleep(self.delayed_close_seconds)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        if task is not None:
            self._tasks.add(task)
        try:
            try:
                line = await asyncio.wait_for(reader.readuntil(b"\r\n"), timeout=self.idle_timeout)
            except (TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
                return
            text = line.decode("ascii", errors="replace").rstrip("\r\n")
            fields, parsed = self._parse_request(text)
            self.requests.append(
                "|".join("AUTH:***" if token.startswith("AUTH:") else token for token in text.split("|"))
            )
            if fields.get("AUTH") != self.token:
                await self._send(writer, ERR_AUTH)
                return
            command = fields.get("CMD", "")
            if command == "DEBUG_ECHO":
                await self._send(writer, f"ECHO|AUTH:OK|FIELDS_PARSED:{parsed}|MSG:{fields.get('MSG', '')}\r\nEND\r\n")
                return
            if command not in OPERATIONAL_COMMANDS:
                await self._send(writer, ERR_UNKNOWN_CMD)
                return
            fault = self.faults.next()
            if command == "LOAD_BOOK":
                response = self._book(fields)  # committed before any fault is applied
            elif command == "LOAD_QUERY":
                response = self._query(fields)
            else:
                response = self._get(fields)
            await self._respond(writer, response, fault)
        except (ConnectionError, asyncio.CancelledError):
            pass
        finally:
            if task is not None:
                self._tasks.discard(task)
            writer.close()
