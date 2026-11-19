import asyncio

import httpx

from carrier_api.admin.routes import health_snapshot_once
from tests.conftest import ADMIN_KEY, WORKFLOW_KEY, get, make_test_app, post
from tests.twin_columns import TMS_HEALTH_COLUMNS

CALL = "run-0100"
BASE = f"/v1/calls/{CALL}"
CHICAGO_VAN = {"origin_city": "Chicago", "origin_state": "IL", "equipment_type": "van"}


async def otp_verified(app, fakes):
    await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"})
    await post(app, f"{BASE}/otp/send", {"channel": "email"})
    await post(app, f"{BASE}/otp/verify", {"code": fakes.sender.last_code})


async def test_health_requires_admin_key(fake_tms):
    app, _, _ = make_test_app(tms_port=fake_tms.port)
    assert (await get(app, "/v1/admin/health", key=WORKFLOW_KEY)).status_code == 403
    assert (await get(app, "/v1/admin/health", key=None)).status_code == 401


async def test_health_reports_circuit_board_and_queue(fake_tms):
    app, deps, _ = make_test_app(tms_port=fake_tms.port)
    await deps.board.refresh_once()
    body = (await get(app, "/v1/admin/health", key=ADMIN_KEY)).json()
    assert body["ok"] is True
    assert body["tms"]["circuit"] == "closed"
    assert body["tms"]["forced_reason"] is None
    assert body["tms"]["board_size"] == 12
    assert body["tms"]["board_age_s"] == 0
    assert body["tms"]["totals"]["ok"] == 5
    assert body["twin"] == {"queue_depth": 0, "dropped": 0}
    assert body["fmcsa"] == {"cache_entries": 0}


async def test_maintenance_toggle_forces_search_unavailable_then_restores(fake_tms):
    app, deps, fakes = make_test_app(tms_port=fake_tms.port)
    await otp_verified(app, fakes)

    on = (await post(app, "/v1/admin/tms/maintenance", {"enabled": True, "reason": "TMS patch window"}, key=ADMIN_KEY)).json()
    assert on["tms"]["circuit"] == "forced_open"
    assert on["tms"]["forced_reason"] == "TMS patch window"
    search = (await post(app, f"{BASE}/loads/search", CHICAGO_VAN)).json()
    assert search["error"]["code"] == "TMS_UNAVAILABLE"

    off = (await post(app, "/v1/admin/tms/maintenance", {"enabled": False}, key=ADMIN_KEY)).json()
    assert off["tms"]["circuit"] == "closed"
    fakes.clock.advance(6)  # outside the replay window
    again = (await post(app, f"{BASE}/loads/search", CHICAGO_VAN)).json()
    assert again["ok"] is True and again["loads"]


async def test_maintenance_requires_admin_key(fake_tms):
    app, _, _ = make_test_app(tms_port=fake_tms.port)
    r = await post(app, "/v1/admin/tms/maintenance", {"enabled": True}, key=WORKFLOW_KEY)
    assert r.status_code == 403


async def test_health_snapshot_enqueues_tms_health_row(fake_tms):
    app, deps, fakes = make_test_app(tms_port=fake_tms.port)
    await deps.board.refresh_once()
    await health_snapshot_once(deps)
    (row,) = fakes.writer.rows("tms_health")
    assert set(row) == set(TMS_HEALTH_COLUMNS)
    assert row["requests"] == 5 and row["board_size"] == 12 and row["circuit_state"] == "closed"


async def test_create_app_from_env_starts_against_fake_tms(fake_tms, monkeypatch, respx_mock):
    twin_base = "https://twin.test/api/v2"
    env = {
        "TMS_HOST": "127.0.0.1", "TMS_PORT": str(fake_tms.port), "TMS_TOKEN": "test-token",
        "FMCSA_WEB_KEY": "fmcsa-test", "HAPPYROBOT_API_KEY": "hr-test", "HAPPYROBOT_API_BASE": twin_base,
        "OTP_SECRET": "otp-test", "WORKFLOW_API_KEYS": WORKFLOW_KEY, "ADMIN_API_KEYS": ADMIN_KEY,
        "OTP_SENDER_HOOK_URL": "https://hooks.test/otp", "OTP_SENDER_HOOK_KEY": "hook-test",
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    ledger = respx_mock.post(f"{twin_base}/twin/sql").mock(
        return_value=httpx.Response(200, json={"rows": [{"load_id": "LD09003", "call_id": "old-call"}]})
    )
    respx_mock.route(host="127.0.0.1").pass_through()

    from carrier_api.main import create_app_from_env

    app = create_app_from_env()
    async with app.router.lifespan_context(app):
        for _ in range(50):
            if app.state.deps.board.size():
                break
            await asyncio.sleep(0.05)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            health = (await client.get("/v1/admin/health", headers={"Authorization": f"Bearer {ADMIN_KEY}"})).json()
        assert health["tms"]["board_size"] == 12
        assert app.state.deps.booking.ledger == {"LD09003": "old-call"}
        jitter_key = app.state.deps.jitter_key  # production always jitters, with a key derived from OTP_SECRET
        assert len(jitter_key) == 32 and jitter_key != b"otp-test"
        assert app.state.deps.otp._sender._api_key == "hook-test"  # the trigger's key, not the org key
    assert ledger.called


def test_lazy_module_app_does_not_build_on_import():
    import carrier_api.main as main_module

    assert "app" not in vars(main_module)
