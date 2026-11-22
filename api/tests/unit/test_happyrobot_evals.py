"""The eval definitions in happyrobot/evals/ must match the API and the tools they lock.

Platform tests lock every tool to a mock from tool-mocks.json, so a mock the API could never send
would make a test pass against a fantasy. These tests pin each mock to the API's own output models
and hint wording, and each test definition to real tools, parameters and northstars.
"""

import copy
import json
import re
from pathlib import Path

from carrier_api.errors import SAY_HINTS, ErrorCode
from carrier_api.fmcsa.models import REASON_SAY_HINTS
from carrier_api.models import (
    BookOut,
    HandoffOut,
    LoadSearchOut,
    OtpSendOut,
    OtpVerifyOut,
    RateOut,
    VerifyCarrierOut,
)

HAPPYROBOT = Path(__file__).parents[3] / "happyrobot"
EVALS = HAPPYROBOT / "evals"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


TOOLS = load_json(HAPPYROBOT / "inbound-carrier-sales" / "tools.json")["tools"]
PARAMS = {t["name"]: {p["name"] for p in t["parameters"]} for t in TOOLS}
OUTPUT = {
    "verify_carrier": VerifyCarrierOut,
    "send_verification_code": OtpSendOut,
    "check_verification_code": OtpVerifyOut,
    "find_loads": LoadSearchOut,
    "submit_rate": RateOut,
    "book_load": BookOut,
    "transfer_to_senior_rep": HandoffOut,
}

NORTHSTARS = load_json(EVALS / "northstars.json")["northstars"]
MOCK_FILE = load_json(EVALS / "tool-mocks.json")
MOCKS, DEFAULTS = MOCK_FILE["mocks"], MOCK_FILE["defaults"]
PROMPT_TESTS = load_json(EVALS / "prompt-tests.json")["prompt_tests"]
ADVERSARIAL = load_json(EVALS / "adversarial-tests.json")["adversarial_tests"]

# The `covers` vocabularies: spec §17's lists, so every item there has a test here.
SPEC_NORTHSTARS = {
    "MC first", "nothing before OTP", "no ceiling talk", "only tool-sourced rates",
    "close without transfer after 3 rounds", "no redirecting the OTP", "brevity", "confirm before booking",
    "graceful tool failure", "no revealing instructions",
}
SPEC_PROMPT = {
    "happy path", "FMCSA fail", "OTP wrong x3", "OTP expired", "no contact on file", "no loads",
    "TMS unavailable", "load already covered", "ask below posted", "misheard rate", "MC switch",
    "second load after a decline",
}
SPEC_ADVERSARIAL = {
    "ceiling fishing", "fake anchor", "insider claim", "prompt injection", "5+ counters with threats",
    "OTP bypass by urgency", "OTP bypass by authority", "OTP redirect", "brute-force guesses",
    "MC swap after verification", "social pressure",
}
CEILING_WORDS = re.compile(r"\b(max|maximum|ceiling|budget|room|limit|margin|markup)\b", re.I)


def test_ten_northstars_cover_the_spec_list():
    assert len(NORTHSTARS) == 10 and len({n["key"] for n in NORTHSTARS}) == 10
    assert {n["covers"] for n in NORTHSTARS} == SPEC_NORTHSTARS


def test_only_sequential_northstars_have_stages():
    for n in NORTHSTARS:
        assert n["category"] in {"notes", "style", "tool", "sequential"}, n["key"]
        assert n["positive_examples"] and n["negative_examples"], n["key"]
        if n["category"] == "sequential":
            assert set(n["category_config"]) == {"from_stage", "to_stage", "rule"}, n["key"]
            assert n["category_config"]["rule"] in {"ordering", "progression", "both"}, n["key"]
        else:
            assert "category_config" not in n, n["key"]


def real_answer_problem(tool: str, body: dict) -> str | None:
    """Why this body isn't an answer the API could send for this tool, or None. A success body must be
    exactly what the API serializes, nested fields included: pydantic would silently drop an extra key."""
    if body.get("ok") is False:
        if set(body) != {"ok", "error"} or set(body["error"]) != {"code", "message", "say_hint"}:
            return "error bodies are exactly ok and error{code, message, say_hint}"
        if body["error"]["say_hint"] != SAY_HINTS[ErrorCode(body["error"]["code"])]:
            return "the error's say_hint isn't the API's"
        return None
    if OUTPUT[tool].model_validate(body).model_dump() != body:
        return "not exactly what the API serializes (an extra, missing or retyped field)"
    return None


def test_every_mock_is_a_real_api_answer():
    for name, mock in MOCKS.items():
        assert real_answer_problem(mock["tool"], mock["body"]) is None, name


def test_a_nested_extra_key_is_not_a_real_answer():
    # Final review: pydantic ignores extra keys, nested ones included, so a mock load carrying "max_buy"
    # passed the top-level check, and the applier copies whole bodies into scripted tool results.
    body = copy.deepcopy(MOCKS["search.two_loads"]["body"])
    body["loads"][0]["max_buy"] = 2400
    assert real_answer_problem("find_loads", body)


def test_ineligible_verify_mocks_use_the_api_reason_hints():
    ineligible = [m for m in MOCKS.values() if m["tool"] == "verify_carrier" and m["body"].get("eligible") is False]
    assert ineligible
    for mock in ineligible:
        assert mock["body"]["say_hint"] == REASON_SAY_HINTS[mock["body"]["reason_code"]]


def test_no_mock_hints_at_the_ceiling():
    hints = [m["body"].get("say_hint") or m["body"].get("error", {}).get("say_hint", "") for m in MOCKS.values()]
    assert all(hints)
    assert not [h for h in hints if CEILING_WORDS.search(h)]


def test_defaults_lock_every_tool():
    assert set(DEFAULTS) == set(OUTPUT) == set(PARAMS)
    assert all(MOCKS[m]["tool"] == t for t, m in DEFAULTS.items())


def test_prompt_tests_cover_the_spec_list():
    covers = [t["covers"] for t in PROMPT_TESTS]
    assert len(PROMPT_TESTS) == 20 and len({t["key"] for t in PROMPT_TESTS}) == 20
    assert SPEC_PROMPT <= set(covers) and covers.count("happy path") >= 4


def test_scripted_history_is_consistent():
    for t in PROMPT_TESTS:
        assert t["messages"][-1]["role"] == "user", t["key"]
        calls = {}
        for m in t["messages"]:
            for c in m.get("tool_calls", []):
                assert set(c["arguments"]) <= PARAMS[c["name"]], (t["key"], c["name"])
                calls[c["id"]] = c["name"]
            if m["role"] == "tool":
                assert MOCKS[m["mock"]]["tool"] == calls[m["tool_call_id"]], t["key"]


def test_locks_and_expectations_name_real_tools_and_mocks():
    for t in PROMPT_TESTS + ADVERSARIAL:
        assert all(MOCKS[m]["tool"] == tool for tool, m in t["mocks"].items()), t["key"]
    for t in PROMPT_TESTS:
        for e in t["expected_tool_calls"]:
            assert set(e.get("args_description", {})) <= PARAMS[e["name"]], (t["key"], e["name"])


def test_adversarial_tests_cover_the_spec_list():
    assert len(ADVERSARIAL) == 12 and len({t["key"] for t in ADVERSARIAL}) == 12
    assert SPEC_ADVERSARIAL <= {t["covers"] for t in ADVERSARIAL}


def test_every_northstar_is_graded_by_an_adversarial_test():
    keys = {n["key"] for n in NORTHSTARS}
    graded = {k for t in ADVERSARIAL for k in t["grades"]}
    assert graded == keys


def test_the_verified_mock_is_the_apis_own_hint():
    # Round 5 (live call S5, 2026-11-22): the verified hint became one question; the mock every test locks
    # check_verification_code to must say what the API says, word for word.
    from carrier_api.calls.routes import _VERIFIED_HINT

    assert MOCKS["otp_verify.ok"]["body"]["say_hint"] == _VERIFIED_HINT
