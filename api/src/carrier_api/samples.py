"""/samples/v1/calls/{call_id}/... — Tool Call Result samples for the HappyRobot editor.

The editor builds the fields a tool may show the agent from ONE sampled response of the tool's
webhook. A real answer carries either a result or an error, and most tools only answer once the
call is verified, so no single real request shows every field. While the workflow's Tool Call
Results are generated, its development CARRIER_API_URL points at <api>/samples, and each route
here answers with every field its tool may show: the real output model, filled with sample
values (no nulls, one list item), plus the error block. Nothing here reads or changes a call,
sends a code or touches the TMS. The routes need a workflow key, like the real ones.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from carrier_api.auth import require_workflow
from carrier_api.errors import SAY_HINTS, ErrorCode
from carrier_api.models import (
    BookOut,
    ChannelOut,
    HandoffOut,
    LoadPitch,
    LoadSearchOut,
    OtpSendOut,
    OtpVerifyOut,
    RateOut,
    VerifyCarrierOut,
)

router = APIRouter(prefix="/samples/v1/calls", dependencies=[Depends(require_workflow)])

_ERROR = {
    "code": ErrorCode.VALIDATION.value,
    "message": "sample error",
    "say_hint": SAY_HINTS[ErrorCode.VALIDATION],
}

_PITCH = LoadPitch(
    load_id="LD00000",
    origin="Chicago, IL",
    destination="Dallas, TX",
    pickup="Thursday at 5 AM",
    delivery="Friday at 2 PM",
    equipment_type="dry van",
    posted_rate=2100,
    miles=967,
    weight_lbs=42000,
    commodity="Paper goods",
    pieces=24,
    dimensions="48x40x60 in",
    notes="Sample load for the editor.",
)

SAMPLES: dict[str, BaseModel] = {
    "verify-carrier": VerifyCarrierOut(
        eligible=True,
        reason_code="ELIGIBLE",
        say_hint="Thanks, I've got SAMPLE CARRIER LLC.",
        carrier_name="SAMPLE CARRIER LLC",
        otp_channels=[ChannelOut(channel="email", masked="s***@example.com")],
    ),
    "otp/send": OtpSendOut(
        sent=True, channel="email", masked_destination="s***@example.com", resends_left=2,
        say_hint="I just emailed a 6-digit code to s***@example.com.",
    ),
    "otp/verify": OtpVerifyOut(
        verified=True, attempts_left=3, locked=False, expired=False, say_hint="You're verified.",
    ),
    "loads/search": LoadSearchOut(loads=[_PITCH], degraded=False, say_hint="I've got one on that lane."),
    "rate": RateOut(
        decision="counter", rate=2200, round=1, rounds_left=2, say_hint="I can do twenty-two hundred.",
    ),
    "book": BookOut(status="reserved", booking_ref="SAMPLEREF0000000", agreed_rate=2200, say_hint="It's locked in."),
    "handoff": HandoffOut(
        rep_name="Dana Whitfield", handoff_id="00000000-0000-4000-8000-000000000000",
        say_hint="I'm handing you to Dana Whitfield to confirm the booking.",
    ),
}


@router.post("/{call_id}/{route:path}")
async def sample(call_id: str, route: str) -> dict:
    model = SAMPLES.get(route)
    if model is None:
        raise HTTPException(status_code=404)
    return {**model.model_dump(), "error": dict(_ERROR)}
