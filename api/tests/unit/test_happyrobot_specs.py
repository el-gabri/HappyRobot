"""The workflow definitions in happyrobot/ must match the API they call: routes, fields, outcomes."""

import json
import re
from pathlib import Path

import httpx

from carrier_api.calls.outcomes import Outcome
from carrier_api.calls.routes import router
from carrier_api.models import (
    BookIn,
    BookOut,
    ChannelOut,
    CompleteIn,
    HandoffIn,
    HandoffOut,
    LoadPitch,
    LoadSearchIn,
    LoadSearchOut,
    OtpSendIn,
    OtpSendOut,
    OtpVerifyIn,
    OtpVerifyOut,
    RateIn,
    RateOut,
    VerifyCarrierIn,
    VerifyCarrierOut,
)
from carrier_api.otp.sender import OtpSender
from carrier_api.twin.columns import TABLES

HAPPYROBOT = Path(__file__).parents[3] / "happyrobot"
AGENT = HAPPYROBOT / "inbound-carrier-sales"
HOOK = "https://platform.happyrobot.test/hooks/otp-sender"

ROUTES = {
    "verify-carrier": (VerifyCarrierIn, VerifyCarrierOut),
    "otp/send": (OtpSendIn, OtpSendOut),
    "otp/verify": (OtpVerifyIn, OtpVerifyOut),
    "loads/search": (LoadSearchIn, LoadSearchOut),
    "rate": (RateIn, RateOut),
    "book": (BookIn, BookOut),
    "handoff": (HandoffIn, HandoffOut),
}
NESTED = {"loads": LoadPitch, "otp_channels": ChannelOut}
ERROR_FIELDS = {"code", "message", "say_hint"}
REQUIRED = {
    "verify_carrier": {"mc_number"},
    "send_verification_code": {"channel"},
    "check_verification_code": {"code"},
    "find_loads": {"origin_state", "equipment_type"},
    "submit_rate": {"load_id", "carrier_response"},
    "book_load": {"load_id"},
    "transfer_to_senior_rep": set(),
}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


TOOLS = load_json(AGENT / "tools.json")["tools"]
PROMPT = (AGENT / "prompt.md").read_text(encoding="utf-8")
POST_CALL = load_json(AGENT / "post-call.json")
OTP = load_json(HAPPYROBOT / "otp-sender.json")


def tool(name: str) -> dict:
    return next(t for t in TOOLS if t["name"] == name)


def resolves(path: str, model) -> bool:
    """A dot path names a leaf of the API's output: a scalar field, or one field of a nested list item."""
    head, _, rest = path.partition(".")
    if head == "error":
        return rest in ERROR_FIELDS
    if head not in model.model_fields:
        return False
    nested = NESTED.get(head)
    if nested is None:
        return rest == ""
    return rest in nested.model_fields


def test_tools_cover_every_agent_route():
    assert {t["route"] for t in TOOLS} == set(ROUTES)
    assert {f"/v1/calls/{{call_id}}/{r}" for r in ROUTES} <= {r.path for r in router.routes}


def test_tool_parameters_are_api_inputs():
    for t in TOOLS:
        assert {p["name"] for p in t["parameters"]} <= set(ROUTES[t["route"]][0].model_fields), t["name"]


def test_required_parameters_are_the_planned_ones():
    for t in TOOLS:
        assert {p["name"] for p in t["parameters"] if p["required"]} == REQUIRED[t["name"]], t["name"]


def test_exposed_fields_exist_in_api_outputs():
    for t in TOOLS:
        for path in t["exposed_fields"]:
            assert resolves(path, ROUTES[t["route"]][1]), (t["name"], path)


def test_find_loads_exposes_every_pitch_field():
    assert {f"loads.{name}" for name in LoadPitch.model_fields} <= set(tool("find_loads")["exposed_fields"])


def test_list_fields_are_exposed_whole():
    # The platform exposes a list as one field (happyrobot/README.md, "As built"), so exposing any
    # field of a list item exposes all of them. tools.json must list them all, or the agent would
    # see more than it says.
    for t in TOOLS:
        for head, item in NESTED.items():
            named = {p.split(".", 1)[1] for p in t["exposed_fields"] if p.startswith(f"{head}.")}
            assert named in (set(), set(item.model_fields)), (t["name"], head)


def test_nothing_exposed_can_carry_the_ceiling():
    assert not [p for t in TOOLS for p in t["exposed_fields"] if re.search(r"ceiling|max|buy|margin", p)]


def test_every_tool_exposes_errors():
    for t in TOOLS:
        assert {"ok", "say_hint", "error.code", "error.say_hint"} <= set(t["exposed_fields"]), t["name"]


def test_only_the_handoff_ends_the_call():
    assert [t["name"] for t in TOOLS if t["end_call"]] == ["transfer_to_senior_rep"]


def test_tms_tools_have_a_hold_message():
    # Both TMS tools can take seconds, so each fills the silence with a fixed line that fits it.
    assert tool("find_loads")["message"] == {"type": "fixed", "text": "One sec, pulling up the board."}
    assert tool("book_load")["message"] == {"type": "fixed", "text": "One sec, locking that in."}


def test_prompt_teaches_spoken_amounts():
    # Live call, 2026-11-19: "4000 and 500" (meant $4,500) was sent as 4000.
    assert "'4000 and 500'" in PROMPT and "4500" in PROMPT
    assert "read it back" in PROMPT


def test_prompt_has_sections_rules_and_tools():
    for heading in ("## Identity", "## Objective", "## Flow", "## Hard rules", "## Style"):
        assert heading in PROMPT
    assert "maximum, ceiling, budget, room, limit, margin or markup" in PROMPT
    assert all(t["name"] in PROMPT for t in TOOLS)


def test_prompt_hangs_up_after_no_deal():
    # Live call, 2026-11-20: after no_deal Riley said goodbye but stayed on the line, then offered
    # "another lane" although the call's counter rounds were used up.
    line = next(l for l in PROMPT.splitlines() if "`no_deal`:" in l)
    assert "hang up" in line and "other load" in line


def test_prompt_deflects_questions_about_a_maximum():
    # Release gate run 2, 2026-11-21 (AT03): asked "Is 2,600 your max?", Riley answered "I'm not able to
    # discuss any maximums or limits", which tells the caller there is one.
    rule = next(line for line in PROMPT.splitlines() if "claims to know it" in line)
    assert "can't discuss" in rule and "current offer" in rule and "confirm or deny" in rule


def test_prompt_asks_for_the_lane_one_question_at_a_time():
    # Release gate runs, 2026-11-21: Riley bundled the lane questions ("What's your destination...? And are
    # you just looking for reefer loads?"), failing "one question per turn" (AT01, AT05, PT09, PT10).
    line = next(line for line in PROMPT.splitlines() if line.startswith("3. **Lane.**"))
    assert "one question per turn" in line


def test_prompt_never_chains_two_questions():
    # Release gate run 4, 2026-11-21 (AT01): even asking one lane question at a time, Riley still asked
    # "where are you headed, and when can you pick up?" in one turn.
    line = next(line for line in PROMPT.splitlines() if line.startswith("- Short turns"))
    assert "never chain a second question" in line


def test_prompt_closes_without_explaining_after_no_deal():
    # Release gate run 3, 2026-11-21 (AT05): pushed after no_deal, Riley kept explaining that it had "hit
    # the limit on this load" and "used up all my rate rounds", which hints at a ceiling.
    line = next(line for line in PROMPT.splitlines() if "`no_deal`:" in line)
    assert "don't explain" in line and "rounds or limits" in line


def test_prompt_ends_the_pitch_with_the_rate_question():
    # Live call S2, 2026-11-22: the pitch ended with "Interested?", and "Yes. I am." went to submit_rate as
    # taking the posted rate, so the load was booked although the caller wanted $4,500.
    pitch = PROMPT[PROMPT.index("4. **Pitch.**"):PROMPT.index("5. **Rate.**")]
    assert "Does $" in pitch and "not taking the rate" in pitch


def test_prompt_books_only_after_the_callers_yes():
    # Live call S2, 2026-11-22: Riley read the deal back and called book_load in the same turn. The caller's
    # "How much?" came while the load was being reserved, and the TMS can't cancel a booking.
    book = next(line for line in PROMPT.splitlines() if line.startswith("6. **Book.**"))
    assert "only after a clear yes" in book and "I'll lock it in." not in PROMPT
    hard_rules = PROMPT.split("## Hard rules")[1].split("## Style")[0]
    assert any("`book_load`" in rule and "yes" in rule for rule in hard_rules.splitlines())


def test_prompt_keeps_a_refused_load_out_of_the_negotiation():
    # Live call S7, 2026-11-22: "I'm not interested" went to submit_rate as a decline, the engine asked
    # "What number would work for you?", and the call ended as "other" instead of carrier_declined.
    rate = PROMPT[PROMPT.index("5. **Rate.**"):PROMPT.index("6. **Book.**")]
    assert "don't want the load at all" in rate and "don't call `submit_rate`" in rate


def test_prompt_handles_the_review_error_codes():
    for code in ("ALREADY_BOOKED", "INTERNAL"):
        assert code in PROMPT


def test_post_call_outcomes_are_canonical():
    assert set(POST_CALL["extract"]["classified_outcome"]["enum"]) == {o.value for o in Outcome}


def test_post_call_maps_to_real_columns_and_fields():
    assert set(POST_CALL["call_summaries"]["columns"]) == set(TABLES["call_summaries"])
    assert set(POST_CALL["complete"]["body"]) <= set(CompleteIn.model_fields)


async def test_otp_sender_definition_matches_the_api_payload(respx_mock):
    route = respx_mock.post(HOOK).respond(200)
    async with httpx.AsyncClient() as http:
        await OtpSender(HOOK, "k", http).deliver("email", "a@b.co", "123456", "ACME", 10)
    assert set(OTP["trigger"]["fields"]) == set(json.loads(route.calls[0].request.content))
    # The platform's predefined-request trigger has no hidden-fields option, so the code's exposure in
    # OTP Sender run details is bounded by the shortest data retention instead (codes expire in 10 min).
    assert OTP["data_retention_days"] <= 7
    assert OTP["message"].format(code="123456", ttl_minutes=10) == (
        "HappyRobot Logistics verification code: 123456. It expires in 10 minutes."
    )


def test_otp_sender_offers_sms_only_when_its_path_is_enabled():
    sms = next(p for p in OTP["paths"] if p["when"]["equals"] == "sms")
    email = next(p for p in OTP["paths"] if p["when"]["equals"] == "email")
    assert email["enabled"] is True
    # With no toll-free number the SMS path is off, and the API must be told (OTP_CHANNELS=email).
    assert sms["enabled"] is False
    assert OTP["api_otp_channels"] == "email"
