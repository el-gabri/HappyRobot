from datetime import datetime

import pytest

from carrier_api.tms.models import CHICAGO
from fake_tms.server import FakeTms, FaultPlan, load_default_board

FAKE_NOW = datetime(2026, 11, 18, 9, 0, tzinfo=CHICAGO)
FAKE_TOKEN = "test-token"


@pytest.fixture
async def fake_tms(request):
    """A running fake TMS. Script faults with @pytest.mark.faults([...])."""
    marker = request.node.get_closest_marker("faults")
    plan = FaultPlan.script(list(marker.args[0])) if marker else FaultPlan.none()
    server = FakeTms(
        load_default_board(),
        token=FAKE_TOKEN,
        faults=plan,
        now=FAKE_NOW,
        hang_seconds=5.0,
        delayed_close_seconds=5.0,
    )
    await server.start()
    yield server
    await server.stop()
