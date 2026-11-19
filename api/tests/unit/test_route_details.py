"""The live LOAD_GET re-check behind search, rate and book (routes._pitches and routes._detail)."""

import asyncio
import time
from dataclasses import asdict
from datetime import datetime
from types import SimpleNamespace

import pytest

from carrier_api.calls import routes
from carrier_api.calls.state import CallState
from carrier_api.errors import DomainError, ErrorCode
from carrier_api.tms.board import BoardMirror
from carrier_api.tms.errors import TmsAuthFailed
from carrier_api.tms.models import CHICAGO, Load, LoadDetail

PICKUP = datetime(2026, 11, 25, 15, 56, tzinfo=CHICAGO)


def board_load(load_id: str) -> Load:
    return Load(
        load_id=load_id, orig_city="Chicago", orig_state="IL", orig_zip="60601", dest_city="Dallas",
        dest_state="TX", dest_zip="75201", pickup_at=PICKUP, equipment="DRY_VAN", rate=2000, miles=967,
        status="OPEN",
    )


def live_detail(load_id: str, status: str = "OPEN") -> LoadDetail:
    return LoadDetail(
        **{**asdict(board_load(load_id)), "status": status}, delivery_at=PICKUP, weight=40000,
        commodity="Paper", pieces=20, dims="48x40", notes="", max_buy=2400,
    )


class FakeBoard:
    detail_deadline_s = 0.05

    def __init__(self, slow=(), status: str = "OPEN", error: Exception | None = None) -> None:
        self.slow = set(slow)
        self.status = status
        self.error = error

    async def detail(self, load_id: str) -> LoadDetail:
        if self.error:
            raise self.error
        if load_id in self.slow:
            await asyncio.sleep(2.0)  # hangs far past its own deadline
        return live_detail(load_id, self.status)


def new_state() -> CallState:
    return CallState(call_id="r1", environment="production", run_url=None, started_at=PICKUP)


async def test_one_slow_detail_does_not_discard_the_others():
    deps = SimpleNamespace(board=FakeBoard(slow={"LD2"}))
    started = time.monotonic()
    pitches, details = await routes._pitches(deps, [board_load("LD1"), board_load("LD2")])
    assert time.monotonic() - started < 1.5
    assert [p.load_id for p in pitches] == ["LD1", "LD2"]
    assert pitches[0].weight_lbs == 40000  # LD1 kept its live detail
    assert pitches[1].weight_lbs is None  # LD2 is pitched from the board row
    assert [d.load_id for d in details] == ["LD1"]


def test_detail_budget_outlasts_the_board_deadline():
    # Otherwise the board's cached-detail fallback (spec §8) can never answer in time.
    board = BoardMirror(client=None, clock=None)
    assert routes.detail_budget(board) > board.detail_deadline_s


async def test_rate_detail_refuses_a_load_that_is_no_longer_open():
    deps = SimpleNamespace(board=FakeBoard(status="COVERED"))
    with pytest.raises(DomainError) as caught:
        await routes._detail(deps, new_state(), "LD1")
    assert caught.value.code == ErrorCode.LOAD_NOT_AVAILABLE


async def test_any_tms_failure_on_detail_is_tms_unavailable():
    deps = SimpleNamespace(board=FakeBoard(error=TmsAuthFailed("AUTH_FAILED", "bad token")))
    with pytest.raises(DomainError) as caught:
        await routes._detail(deps, new_state(), "LD1")
    assert caught.value.code == ErrorCode.TMS_UNAVAILABLE
