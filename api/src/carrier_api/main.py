"""App factory, production wiring and lifespan.

Serve with `uvicorn carrier_api.main:app`. `app` is built lazily on first
access, so importing this module (as tests do) never reads the environment.
Interactive docs are disabled: every route must be authenticated.
"""

import asyncio
import logging
import re
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from carrier_api.admin.routes import health_snapshot_once
from carrier_api.admin.routes import router as admin_router
from carrier_api.booking.handoff import HandoffService
from carrier_api.booking.service import BookingService
from carrier_api.calls.routes import router as calls_router
from carrier_api.calls.state import CallStore, Loader
from carrier_api.clock import Clock, SystemClock
from carrier_api.config import Settings
from carrier_api.deps import Deps
from carrier_api.errors import install_error_handlers
from carrier_api.fmcsa.census import CensusClient
from carrier_api.fmcsa.qcmobile import QCMobileClient
from carrier_api.fmcsa.service import CarrierVerifier
from carrier_api.logging_setup import configure_logging
from carrier_api.negotiation.policy import jitter_key
from carrier_api.otp.sender import OtpSender
from carrier_api.otp.service import OtpService
from carrier_api.samples import router as samples_router
from carrier_api.tms.board import BoardMirror
from carrier_api.tms.circuit import CircuitBreaker
from carrier_api.tms.client import TmsClient
from carrier_api.tms.metrics import TmsMetrics
from carrier_api.twin.client import TwinClient
from carrier_api.twin.repos import TwinCarrierRepo, TwinLedgerRepo, TwinPolicyRepo
from carrier_api.twin.writer import TwinWriter

log = logging.getLogger(__name__)

HEALTH_SNAPSHOT_INTERVAL_S = 60.0
_CALL_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def create_app(settings: Settings, deps: Deps, lifespan=None) -> FastAPI:
    app = FastAPI(
        title="HappyRobot Logistics Carrier Sales API",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.deps = deps
    install_error_handlers(app)
    app.include_router(calls_router)
    app.include_router(admin_router)
    app.include_router(samples_router)
    return app


def _twin_client(settings: Settings, http: httpx.AsyncClient) -> TwinClient:
    return TwinClient(
        settings.happyrobot_api_base,
        settings.happyrobot_api_key.get_secret_value(),
        http,
        environment=settings.twin_environment,
    )


def make_call_loader(twin: TwinClient) -> Loader:
    """Reload a call's row after a restart. Only well-formed run ids reach SQL."""

    async def load(call_id: str) -> dict | None:
        if not _CALL_ID.fullmatch(call_id):
            return None
        rows = await twin.sql(f"select * from calls where call_id = '{call_id}'")
        return rows[0] if rows else None

    return load


def build_deps(settings: Settings, http: httpx.AsyncClient, clock: Clock | None = None) -> Deps:
    clock = clock or SystemClock()
    twin = _twin_client(settings, http)
    writer = TwinWriter(twin, clock)
    tms = TmsClient(
        settings.tms_host,
        settings.tms_port,
        settings.tms_token.get_secret_value(),
        metrics=TmsMetrics(),
        circuit=CircuitBreaker(clock),
    )
    verifier = CarrierVerifier(
        QCMobileClient(settings.qcmobile_base, settings.fmcsa_web_key.get_secret_value(), http),
        CensusClient(settings.census_base, http, app_token=settings.socrata_app_token),
        TwinCarrierRepo(twin),
        clock,
    )
    sender = OtpSender(settings.otp_sender_hook_url, settings.otp_sender_hook_key.get_secret_value(), http)
    return Deps(
        settings=settings,
        clock=clock,
        store=CallStore(writer, clock, loader=make_call_loader(twin)),
        verifier=verifier,
        otp=OtpService(settings.otp_secret.get_secret_value().encode(), sender, clock),
        board=BoardMirror(tms, clock),
        tms=tms,
        policy_repo=TwinPolicyRepo(twin, clock),
        booking=BookingService(tms, writer, clock),
        handoffs=HandoffService(writer, clock, settings.senior_rep_roster),
        writer=writer,
        jitter_key=jitter_key(settings.otp_secret.get_secret_value()),
    )


async def _health_loop(deps: Deps) -> None:
    while True:
        await asyncio.sleep(HEALTH_SNAPSHOT_INTERVAL_S)
        try:
            await health_snapshot_once(deps)
        except Exception:
            log.exception("health snapshot failed")


def make_lifespan(settings: Settings, deps: Deps, http: httpx.AsyncClient):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            ledger = await TwinLedgerRepo(_twin_client(settings, http)).load()
            deps.booking.ledger.update(ledger)
            log.info("loaded %d active bookings into the ledger", len(ledger))
        except Exception as exc:
            log.warning("starting with an empty booking ledger: %s", exc)
        tasks = [
            asyncio.create_task(deps.board.run(), name="board-mirror"),
            asyncio.create_task(deps.writer.run(), name="twin-writer"),
            asyncio.create_task(_health_loop(deps), name="health-snapshots"),
        ]
        try:
            yield
        finally:
            await deps.writer.drain(3.0)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await http.aclose()

    return lifespan


def create_app_from_env() -> FastAPI:
    settings = Settings()
    configure_logging(settings)
    http = httpx.AsyncClient(timeout=10.0)
    deps = build_deps(settings, http)
    return create_app(settings, deps, lifespan=make_lifespan(settings, deps, http))


def __getattr__(name: str):
    # PEP 562: `uvicorn carrier_api.main:app` builds the app on first access only.
    if name == "app":
        built = create_app_from_env()
        globals()["app"] = built
        return built
    raise AttributeError(name)
