"""Contract tests against the real legacy TMS. Opt-in: LIVE_TMS=1 uv run pytest -m live -v -s

They read TMS_HOST / TMS_PORT / TMS_TOKEN from the environment or the repo's .env,
and go through the production client, so injected faults are absorbed by retries.
"""

import os
from pathlib import Path

import pytest

from carrier_api.clock import SystemClock
from carrier_api.tms.circuit import CircuitBreaker
from carrier_api.tms.client import TmsClient
from carrier_api.tms.metrics import TmsMetrics
from carrier_api.tms.models import LoadQuery

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("LIVE_TMS") != "1", reason="set LIVE_TMS=1 to hit the real TMS"),
]

ENV_FILE = Path(__file__).parents[3] / ".env"


def _setting(name: str, default: str = "") -> str:
    if os.environ.get(name):
        return os.environ[name]
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == name:
                return value.strip().strip('"').strip("'")
    return default


@pytest.fixture
def client() -> TmsClient:
    tms = TmsClient(
        _setting("TMS_HOST", "tramway.proxy.rlwy.net"),
        int(_setting("TMS_PORT", "17159")),
        _setting("TMS_TOKEN"),
        metrics=TmsMetrics(),
        circuit=CircuitBreaker(SystemClock()),
    )
    yield tms
    print("TMS attempt totals:", tms.metrics.totals())


async def test_live_echo_fields_parsed(client):
    assert await client.echo("HELLO") == 3


async def test_live_query_parses_board(client):
    loads = await client.query(LoadQuery(equipment="DRY_VAN"), deadline_s=15.0)
    assert loads
    assert {load.equipment for load in loads} == {"DRY_VAN"}


async def test_live_get_has_max_buy(client):
    loads = await client.query(LoadQuery(equipment="DRY_VAN"), deadline_s=15.0)
    detail = await client.get(loads[0].load_id, deadline_s=15.0)
    assert detail.max_buy is not None
    assert detail.max_buy > detail.rate
