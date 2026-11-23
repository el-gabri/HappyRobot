"""A background mirror of the open board, ranked search, and a detail cache.

Searching a mirror refreshed every minute keeps calls fast and lets a call
continue (flagged as degraded) when the TMS is failing; the pitch itself is
always re-checked with a live LOAD_GET before it is offered.
"""

import asyncio
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time

from carrier_api.clock import Clock
from carrier_api.text import city_match_score
from carrier_api.tms.client import TmsClient
from carrier_api.tms.errors import TmsError, TmsUnavailable
from carrier_api.tms.models import CHICAGO, Load, LoadDetail, LoadQuery
from carrier_api.tms.schema import EQUIPMENT_TYPES

log = logging.getLogger(__name__)

MAX_PITCHES = 3


@dataclass(frozen=True)
class SearchQuery:
    origin_state: str
    equipment: str
    origin_city: str | None = None
    dest_state: str | None = None
    dest_city: str | None = None
    pickup_date: date | None = None


@dataclass(frozen=True)
class SearchResult:
    loads: list[Load]
    degraded: bool


def rank(loads: Iterable[Load], q: SearchQuery, now: datetime) -> list[Load]:
    """Filter to pickable loads for the lane, then best match first; at most 3."""
    target = datetime.combine(q.pickup_date, time(0, 0), tzinfo=CHICAGO) if q.pickup_date else now

    def sort_key(load: Load) -> tuple:
        origin_score = city_match_score(q.origin_city, load.orig_city) if q.origin_city else 0
        dest_score = 0
        if q.dest_state and load.dest_state == q.dest_state:
            city_hit = bool(q.dest_city) and city_match_score(q.dest_city, load.dest_city) > 0
            dest_score = 2 if city_hit else 1
        proximity = abs((load.pickup_at - target).total_seconds())
        return (-origin_score, -dest_score, proximity, -load.rate)

    candidates = [
        load for load in loads
        if load.equipment == q.equipment
        and load.orig_state == q.origin_state
        and load.status == "OPEN"
        and load.pickup_at > now
    ]
    return sorted(candidates, key=sort_key)[:MAX_PITCHES]


class BoardMirror:
    def __init__(
        self,
        client: TmsClient,
        clock: Clock,
        *,
        refresh_s: float = 60.0,
        fresh_s: float = 60.0,
        stale_max_s: float = 900.0,
        detail_ttl_s: float = 300.0,
        search_deadline_s: float = 6.0,
        detail_deadline_s: float = 5.0,
        refresh_deadline_s: float = 6.0,
    ) -> None:
        self.client = client
        self._clock = clock
        self.refresh_s = refresh_s
        self.fresh_s = fresh_s
        self.stale_max_s = stale_max_s
        self.detail_ttl_s = detail_ttl_s
        self.search_deadline_s = search_deadline_s
        self.detail_deadline_s = detail_deadline_s
        self.refresh_deadline_s = refresh_deadline_s
        self._by_type: dict[str, list[Load]] = {}
        self._refreshed_at: float | None = None
        self._details: dict[str, tuple[LoadDetail, float]] = {}

    # --- mirror -----------------------------------------------------------
    async def refresh_once(self) -> bool:
        all_ok = True
        for equipment in EQUIPMENT_TYPES:
            try:
                self._by_type[equipment] = await self.client.query(
                    LoadQuery(equipment=equipment, max_results=200), deadline_s=self.refresh_deadline_s
                )
            except TmsError as exc:
                all_ok = False
                log.warning("board refresh for %s failed: %s", equipment, exc)
        if all_ok:
            self._refreshed_at = self._clock.monotonic()
        return all_ok

    async def run(self) -> None:
        while True:
            try:
                await self.refresh_once()
            except Exception:  # never let the background loop die
                log.exception("board refresh crashed")
            await asyncio.sleep(self.refresh_s)

    def age_s(self) -> float | None:
        if self._refreshed_at is None:
            return None
        return self._clock.monotonic() - self._refreshed_at

    def size(self) -> int:
        return sum(len(loads) for loads in self._by_type.values())

    def _mirrored(self) -> list[Load]:
        return [load for loads in self._by_type.values() for load in loads]

    # --- reads ------------------------------------------------------------
    async def search(self, q: SearchQuery) -> SearchResult:
        if self.client.circuit.forced_reason is not None:
            raise TmsUnavailable("maintenance")
        now = self._clock.now()
        age = self.age_s()
        if age is not None and age <= self.fresh_s:
            return SearchResult(rank(self._mirrored(), q, now), degraded=False)
        try:
            live = await self.client.query(
                LoadQuery(orig_state=q.origin_state, equipment=q.equipment, max_results=50),
                deadline_s=self.search_deadline_s,
            )
        except TmsError as exc:
            if age is not None and age <= self.stale_max_s:
                log.warning("live search failed (%s); serving %.0fs-old mirror", exc, age)
                return SearchResult(rank(self._mirrored(), q, now), degraded=True)
            raise TmsUnavailable("faults") from exc
        return SearchResult(rank(live, q, now), degraded=False)

    async def detail(self, load_id: str) -> LoadDetail:
        try:
            detail = await self.client.get(load_id, deadline_s=self.detail_deadline_s)
        except TmsUnavailable:
            cached = self._details.get(load_id)
            if cached is not None and self._clock.monotonic() - cached[1] <= self.detail_ttl_s:
                return cached[0]
            raise
        self._details[load_id] = (detail, self._clock.monotonic())
        return detail
