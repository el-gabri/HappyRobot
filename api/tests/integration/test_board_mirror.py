import pytest

from carrier_api.tms.board import BoardMirror, SearchQuery
from carrier_api.tms.circuit import CircuitBreaker
from carrier_api.tms.client import TmsClient
from carrier_api.tms.errors import TmsUnavailable
from carrier_api.tms.metrics import TmsMetrics
from fake_tms.server import FaultPlan
from tests.fakes import FakeClock
from tests.integration.conftest import FAKE_TOKEN

CHICAGO_VANS = SearchQuery(origin_state="IL", equipment="DRY_VAN", origin_city="Chicago")


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def mirror(fake_tms, clock):
    client = TmsClient(
        "127.0.0.1", fake_tms.port, FAKE_TOKEN,
        metrics=TmsMetrics(), circuit=CircuitBreaker(clock),
        connect_timeout_s=0.5, attempt_timeout_s=0.3, backoff_s=(0.01,),
    )
    return BoardMirror(
        client, clock, search_deadline_s=0.8, detail_deadline_s=0.8, refresh_deadline_s=0.8,
    )


async def test_refresh_loads_whole_board(mirror):
    assert mirror.age_s() is None
    assert await mirror.refresh_once() is True
    assert mirror.size() == 12
    assert mirror.age_s() == 0


async def test_fresh_mirror_serves_search_without_live_query(mirror, fake_tms):
    await mirror.refresh_once()
    before = len(fake_tms.requests)
    result = await mirror.search(CHICAGO_VANS)
    assert len(fake_tms.requests) == before
    assert result.degraded is False
    assert [load.load_id for load in result.loads] == ["LD09001", "LD09002"]


async def test_stale_mirror_triggers_live_query(mirror, fake_tms, clock):
    await mirror.refresh_once()
    clock.advance(61)
    before = len(fake_tms.requests)
    result = await mirror.search(CHICAGO_VANS)
    assert len(fake_tms.requests) == before + 1
    assert result.degraded is False
    assert [load.load_id for load in result.loads] == ["LD09001", "LD09002"]


async def test_live_failure_serves_stale_mirror_as_degraded(mirror, fake_tms, clock):
    await mirror.refresh_once()
    clock.advance(120)
    fake_tms.faults = FaultPlan.script(["hang"] * 20)
    result = await mirror.search(CHICAGO_VANS)
    assert result.degraded is True
    assert [load.load_id for load in result.loads] == ["LD09001", "LD09002"]


async def test_very_stale_and_failing_raises_unavailable(mirror, fake_tms, clock):
    await mirror.refresh_once()
    clock.advance(1000)
    fake_tms.faults = FaultPlan.script(["hang"] * 20)
    with pytest.raises(TmsUnavailable):
        await mirror.search(CHICAGO_VANS)


async def test_never_refreshed_and_failing_raises_unavailable(mirror, fake_tms):
    fake_tms.faults = FaultPlan.script(["hang"] * 20)
    with pytest.raises(TmsUnavailable):
        await mirror.search(CHICAGO_VANS)


async def test_maintenance_blocks_search_even_when_fresh(mirror):
    await mirror.refresh_once()
    mirror.client.circuit.force_open("maintenance")
    with pytest.raises(TmsUnavailable) as exc:
        await mirror.search(CHICAGO_VANS)
    assert exc.value.reason == "maintenance"


async def test_refresh_keeps_previous_entries_on_partial_failure(mirror, fake_tms, clock):
    await mirror.refresh_once()
    size = mirror.size()
    clock.advance(30)
    fake_tms.faults = FaultPlan.script(["hang"] * 5)
    assert await mirror.refresh_once() is False
    assert mirror.size() == size
    assert mirror.age_s() == 30


async def test_detail_falls_back_to_cache_within_ttl(mirror, fake_tms, clock):
    first = await mirror.detail("LD09001")
    assert first.max_buy == 2450
    fake_tms.faults = FaultPlan.script(["hang"] * 20)
    assert await mirror.detail("LD09001") == first
    clock.advance(301)
    with pytest.raises(TmsUnavailable):
        await mirror.detail("LD09001")
