"""Request and response bodies for /v1/calls.

Inputs are deliberately loose (strings or numbers, all optional): the agent
relays speech, and a malformed value must come back as a VALIDATION answer with
a say_hint, not as a 422 that would fail the HappyRobot webhook node.
Outputs are whitelists: nothing outside these fields is ever serialized.
"""

from pydantic import BaseModel, ConfigDict


class _In(BaseModel):
    model_config = ConfigDict(extra="ignore")


class VerifyCarrierIn(_In):
    mc_number: str | int | None = None


class OtpSendIn(_In):
    channel: str | None = None


class OtpVerifyIn(_In):
    code: str | int | None = None


class ChannelOut(BaseModel):
    channel: str
    masked: str


class VerifyCarrierOut(BaseModel):
    ok: bool = True
    eligible: bool
    reason_code: str
    say_hint: str
    carrier_name: str | None
    otp_channels: list[ChannelOut]


class OtpSendOut(BaseModel):
    ok: bool = True
    sent: bool
    channel: str
    masked_destination: str
    resends_left: int
    say_hint: str


class OtpVerifyOut(BaseModel):
    ok: bool = True
    verified: bool
    attempts_left: int
    locked: bool
    expired: bool
    say_hint: str


class LoadSearchIn(_In):
    origin_city: str | None = None
    origin_state: str | None = None
    destination_city: str | None = None
    destination_state: str | None = None
    equipment_type: str | None = None
    pickup_date: str | None = None


class LoadPitch(BaseModel):
    """Everything the agent may say about a load. Deliberately has no ceiling field."""

    load_id: str
    origin: str
    destination: str
    pickup: str
    delivery: str | None
    equipment_type: str
    posted_rate: int
    miles: int
    weight_lbs: int | None
    commodity: str | None
    pieces: int | None
    dimensions: str | None
    notes: str | None


class LoadSearchOut(BaseModel):
    ok: bool = True
    loads: list[LoadPitch]
    degraded: bool
    say_hint: str


class RateIn(_In):
    load_id: str | None = None
    carrier_response: str | None = None
    carrier_rate: str | int | float | None = None


class RateOut(BaseModel):
    ok: bool = True
    decision: str
    rate: int | None
    round: int
    rounds_left: int
    say_hint: str


class BookIn(_In):
    load_id: str | None = None


class BookOut(BaseModel):
    ok: bool = True
    status: str
    booking_ref: str | None
    agreed_rate: int
    say_hint: str


class HandoffIn(_In):
    notes: str | None = None


class HandoffOut(BaseModel):
    ok: bool = True
    rep_name: str
    handoff_id: str
    say_hint: str


class CompleteIn(_In):
    summary: str | None = None
    sentiment: str | None = None
    classified_outcome: str | None = None
    duration_s: int | float | str | None = None


class CompleteOut(BaseModel):
    ok: bool = True
