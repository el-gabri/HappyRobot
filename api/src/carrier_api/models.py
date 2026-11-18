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
