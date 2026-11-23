import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import Depends, FastAPI

from carrier_api.auth import require_admin, require_workflow
from carrier_api.config import Settings
from carrier_api.errors import SAY_HINTS, DomainError, ErrorCode, install_error_handlers
from carrier_api.logging_setup import configure_logging
from tests.fakes import FakeClock


def make_settings(**overrides) -> Settings:
    values = dict(
        _env_file=None,
        tms_token="tms-secret-token",
        fmcsa_web_key="fmcsa-secret-key",
        happyrobot_api_key="sk_live_secret",
        otp_secret="otp-secret-value",
        workflow_api_keys="wf-key",
        admin_api_keys="admin-key",
    )
    values.update(overrides)
    return Settings(**values)


def make_app() -> FastAPI:
    app = FastAPI()
    app.state.settings = make_settings()
    install_error_handlers(app)

    @app.get("/v1/calls/ping", dependencies=[Depends(require_workflow)])
    async def calls_ping():
        return {"ok": True}

    @app.get("/v1/admin/ping", dependencies=[Depends(require_admin)])
    async def admin_ping():
        return {"ok": True}

    @app.get("/v1/calls/boom", dependencies=[Depends(require_workflow)])
    async def boom():
        raise DomainError(ErrorCode.OTP_REQUIRED, "x")

    return app


async def get(path: str, key: str | None = None) -> httpx.Response:
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    transport = httpx.ASGITransport(app=make_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path, headers=headers)


def test_settings_parse_comma_separated_keys():
    s = make_settings(workflow_api_keys="a, b,,")
    assert s.workflow_api_keys == ["a", "b"]
    assert s.senior_rep_roster == ["Dana Whitfield", "Marcus Lee", "Priya Patel"]
    assert s.tms_host == "tramway.proxy.rlwy.net"
    assert s.tms_port == 17159


async def test_missing_bearer_is_401():
    r = await get("/v1/calls/ping")
    assert r.status_code == 401
    assert r.json()["ok"] is False
    assert r.json()["error"]["code"] == "UNAUTHORIZED"


async def test_unknown_key_is_401():
    r = await get("/v1/calls/ping", key="nope")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHORIZED"


async def test_workflow_key_on_admin_route_is_403():
    r = await get("/v1/admin/ping", key="wf-key")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "FORBIDDEN"


async def test_admin_key_on_admin_route_is_200():
    r = await get("/v1/admin/ping", key="admin-key")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


async def test_workflow_key_on_calls_route_is_200():
    r = await get("/v1/calls/ping", key="wf-key")
    assert r.status_code == 200


async def test_domain_error_renders_200_with_say_hint():
    r = await get("/v1/calls/boom", key="wf-key")
    assert r.status_code == 200
    assert r.json() == {
        "ok": False,
        "error": {
            "code": "OTP_REQUIRED",
            "message": "x",
            "say_hint": SAY_HINTS[ErrorCode.OTP_REQUIRED],
        },
    }


def test_say_hints_exact_copy():
    assert SAY_HINTS[ErrorCode.TMS_UNAVAILABLE] == (
        "Our load board isn't responding right now. I'll have a rep call you back shortly."
    )
    assert SAY_HINTS[ErrorCode.ROUND_LIMIT] == (
        "I can't make that number work on this load. Thanks for calling HappyRobot Logistics."
    )
    assert set(SAY_HINTS) == set(ErrorCode)


@pytest.fixture
def restore_record_factory():
    original = logging.getLogRecordFactory()
    yield
    logging.setLogRecordFactory(original)


def test_redacting_filter_masks_secrets(caplog, restore_record_factory):
    configure_logging(make_settings(tms_token="hr-secret"))
    with caplog.at_level(logging.INFO):
        logging.getLogger("carrier_api.test").warning("token=%s", "hr-secret")
    assert "[REDACTED]" in caplog.text
    assert "hr-secret" not in caplog.text


def test_redaction_covers_tracebacks(caplog, restore_record_factory):
    configure_logging(make_settings(tms_token="hr-secret"))
    with caplog.at_level(logging.INFO):
        try:
            raise RuntimeError("connect failed for token=hr-secret")
        except RuntimeError:
            logging.getLogger("carrier_api.test").exception("TMS call failed")
    assert "hr-secret" not in caplog.text
    assert "[REDACTED]" in caplog.text


def test_redaction_never_raises_on_a_malformed_log_call(restore_record_factory):
    # The record factory runs inside the caller's logging line, so it must not raise;
    # the bad format is left for the handler to report (stdlib handlers print it and carry on).
    configure_logging(make_settings())
    factory = logging.getLogRecordFactory()
    record = factory("carrier_api.test", logging.WARNING, __file__, 1, "%d rounds", ("three",), None)
    assert record.msg == "%d rounds"


def test_socrata_token_is_redacted():
    assert "socrata-token" in make_settings(socrata_app_token="socrata-token").secret_values()


def test_otp_channels_default_to_both_and_reject_unknown_values():
    assert make_settings().otp_channels == ["email", "sms"]
    assert make_settings(otp_channels=" Email ").otp_channels == ["email"]
    with pytest.raises(ValueError):
        make_settings(otp_channels="email,fax")


def test_otp_sender_hook_key_is_a_secret():
    settings = make_settings(otp_sender_hook_key="hook-key-123")
    assert "hook-key-123" in settings.secret_values()
    assert "hook-key-123" not in repr(settings)


def test_fake_clock_advances():
    start = datetime(2026, 11, 18, 15, 0, tzinfo=UTC)
    c = FakeClock()
    assert c.now() == start
    c.advance(5)
    assert c.monotonic() == 5.0
    assert c.now() == start + timedelta(seconds=5)
