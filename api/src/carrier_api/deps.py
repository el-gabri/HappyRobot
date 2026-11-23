"""The service container handed to routes (real services in prod, fakes in tests)."""

from dataclasses import dataclass

from carrier_api.booking.handoff import HandoffService
from carrier_api.booking.service import BookingService
from carrier_api.calls.state import CallStore
from carrier_api.clock import Clock
from carrier_api.config import Settings
from carrier_api.fmcsa.service import CarrierVerifier
from carrier_api.otp.service import OtpService
from carrier_api.tms.board import BoardMirror
from carrier_api.tms.client import TmsClient
from carrier_api.twin.repos import TwinPolicyRepo
from carrier_api.twin.writer import TwinWriter


@dataclass
class Deps:
    settings: Settings
    clock: Clock
    store: CallStore
    verifier: CarrierVerifier
    otp: OtpService
    board: BoardMirror | None
    tms: TmsClient | None
    policy_repo: TwinPolicyRepo
    booking: BookingService | None
    handoffs: HandoffService
    writer: TwinWriter
    carriers_writer_enabled: bool = True
    # Secret for the per-load negotiation jitter (Policy.for_load). Empty means no jitter,
    # which tests use for exact numbers; build_deps always sets it.
    jitter_key: bytes = b""
