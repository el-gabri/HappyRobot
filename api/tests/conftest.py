"""Builds the real app over fakes: real CallStore, OtpService, HandoffService and routes;
fake verifier, OTP sender and Twin writer; the fake TMS when a test needs loads."""

from dataclasses import dataclass

import httpx
from fastapi import FastAPI

from carrier_api.booking.handoff import HandoffService
from carrier_api.booking.service import BookingService
from carrier_api.calls.state import CallStore
from carrier_api.config import Settings
from carrier_api.deps import Deps
from carrier_api.main import create_app
from carrier_api.otp.service import OtpService
from carrier_api.tms.board import BoardMirror
from carrier_api.tms.circuit import CircuitBreaker
from carrier_api.tms.client import TmsClient
from carrier_api.tms.metrics import TmsMetrics
from tests.fakes import FakeClock, FakeSender, FakeVerifier, RecordingWriter, StaticPolicyRepo

WORKFLOW_KEY = "wf-key"
ADMIN_KEY = "admin-key"
TEST_TMS_TOKEN = "test-token"


def make_settings(**overrides) -> Settings:
    values = dict(
        _env_file=None,
        tms_token=TEST_TMS_TOKEN,
        fmcsa_web_key="fmcsa-test-key",
        happyrobot_api_key="hr-test-key",
        otp_secret="test-otp-secret",
        workflow_api_keys=WORKFLOW_KEY,
        admin_api_keys=ADMIN_KEY,
    )
    values.update(overrides)
    return Settings(**values)


@dataclass
class Fakes:
    clock: FakeClock
    writer: RecordingWriter
    verifier: FakeVerifier
    sender: FakeSender


def make_test_app(*, tms_port: int | None = None, **overrides) -> tuple[FastAPI, Deps, Fakes]:
    settings = make_settings()
    clock, writer, verifier, sender = FakeClock(), RecordingWriter(), FakeVerifier(), FakeSender()
    tms = board = booking = None
    if tms_port is not None:
        tms = TmsClient(
            "127.0.0.1", tms_port, TEST_TMS_TOKEN, metrics=TmsMetrics(), circuit=CircuitBreaker(clock),
            connect_timeout_s=0.5, attempt_timeout_s=0.3, backoff_s=(0.01,),
        )
        board = BoardMirror(tms, clock, search_deadline_s=0.8, detail_deadline_s=0.8, refresh_deadline_s=0.8)
        booking = BookingService(tms, writer, clock, deadline_s=1.0)
    deps = Deps(
        settings=settings,
        clock=clock,
        store=CallStore(writer, clock),
        verifier=verifier,
        otp=OtpService(b"test-otp-secret", sender, clock),
        board=board,
        tms=tms,
        policy_repo=StaticPolicyRepo(),
        booking=booking,
        handoffs=HandoffService(writer, clock, settings.senior_rep_roster),
        writer=writer,
    )
    for name, value in overrides.items():
        setattr(deps, name, value)
    return create_app(settings, deps), deps, Fakes(clock, writer, verifier, sender)


async def post(app: FastAPI, path: str, json: dict | None = None, *, key: str | None = WORKFLOW_KEY,
               headers: dict | None = None) -> httpx.Response:
    all_headers = {"Authorization": f"Bearer {key}"} if key else {}
    all_headers.update(headers or {})
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.post(path, json=json if json is not None else {}, headers=all_headers)


async def get(app: FastAPI, path: str, *, key: str | None = ADMIN_KEY) -> httpx.Response:
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path, headers=headers)
