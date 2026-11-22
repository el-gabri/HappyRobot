from carrier_api.calls.outcomes import Outcome
from carrier_api.calls.state import CallStatus
from carrier_api.errors import SAY_HINTS, ErrorCode
from tests.conftest import get, make_settings, make_test_app, post
from tests.fakes import EMAIL, SMS, eligible_carrier, ineligible_carrier

CALL = "run-0001"
BASE = f"/v1/calls/{CALL}"


def wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


async def verified_app(**kwargs):
    app, deps, fakes = make_test_app(**kwargs)
    r = await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"})
    assert r.json()["eligible"] is True
    return app, deps, fakes


async def otp_sent_app(channel: str = "email"):
    app, deps, fakes = await verified_app()
    r = await post(app, f"{BASE}/otp/send", {"channel": channel})
    assert r.json()["sent"] is True
    return app, deps, fakes


def state_of(deps, call_id: str = CALL):
    return deps.store.get_or_create(call_id, "production", None)


async def test_unauthenticated_request_is_401():
    app, _, _ = make_test_app()
    r = await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"}, key=None)
    assert r.status_code == 401


async def test_no_unauthenticated_docs_routes():
    app, _, _ = make_test_app()
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert (await get(app, path, key=None)).status_code == 404


async def test_invalid_call_id_is_validation():
    app, _, _ = make_test_app()
    r = await post(app, "/v1/calls/bad'id/verify-carrier", {"mc_number": "765432"})
    assert r.status_code == 200
    assert r.json()["error"]["code"] == "VALIDATION"


async def test_verify_eligible_returns_masked_channels_only():
    app, deps, _ = make_test_app()
    r = await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"}, headers={"X-Call-Environment": "development"})
    body = r.json()
    assert r.status_code == 200
    assert body["ok"] is True and body["eligible"] is True
    assert body["reason_code"] == "ELIGIBLE"
    assert body["say_hint"] == "Thanks, I've got ACME FREIGHT LLC."
    assert body["otp_channels"] == [
        {"channel": "email", "masked": "o***@example.com"},
        {"channel": "sms", "masked": "ending in 0123"},
    ]
    assert "ops@example.com" not in r.text and "8005550123" not in r.text
    state = state_of(deps)
    assert state.status == CallStatus.CARRIER_VERIFIED
    assert state.environment == "development"


async def test_verify_accepts_spoken_mc_formats():
    app, _, fakes = make_test_app()
    await post(app, f"{BASE}/verify-carrier", {"mc_number": "MC-133-655"})
    assert fakes.verifier.calls == ["133655"]


async def test_verify_accepts_numeric_mc():
    app, _, fakes = make_test_app()
    await post(app, f"{BASE}/verify-carrier", {"mc_number": 133655})
    assert fakes.verifier.calls == ["133655"]


async def test_verify_garbage_mc_is_validation():
    app, _, fakes = make_test_app()
    r = await post(app, f"{BASE}/verify-carrier", {"mc_number": "my mc is blue"})
    assert r.json()["error"] == {
        "code": "VALIDATION", "message": "invalid MC number",
        "say_hint": "Could you repeat your MC number, digits only?",
    }
    assert fakes.verifier.calls == []


async def test_verify_ineligible_records_outcome():
    app, deps, fakes = make_test_app()
    fakes.verifier.default = ineligible_carrier("NO_ACTIVE_AUTHORITY")
    body = (await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"})).json()
    assert (body["ok"], body["eligible"], body["reason_code"]) == (True, False, "NO_ACTIVE_AUTHORITY")
    assert body["otp_channels"] == []
    state = state_of(deps)
    assert state.outcome == Outcome.fmcsa_failed
    assert state.status == CallStatus.NEW
    assert "carrier_rejected" in fakes.writer.events()


async def test_fmcsa_unavailable_creates_callback():
    app, deps, fakes = make_test_app()
    fakes.verifier.default = ineligible_carrier("FMCSA_UNAVAILABLE")
    body = (await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"})).json()
    assert body["reason_code"] == "FMCSA_UNAVAILABLE"
    assert state_of(deps).outcome == Outcome.fmcsa_unavailable
    assert [row["kind"] for row in fakes.writer.rows("handoffs")] == ["callback"]


async def test_only_deliverable_channels_are_offered():
    # With SMS switched off (no toll-free number yet), the agent must never offer to text a code.
    app, deps, _ = make_test_app(settings=make_settings(otp_channels="email"))
    body = (await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"})).json()
    assert body["otp_channels"] == [{"channel": "email", "masked": "o***@example.com"}]
    r = await post(app, f"{BASE}/otp/send", {"channel": "sms"})
    assert r.json()["error"]["say_hint"] == "I can send it by email. Which works?"


async def test_a_phone_only_carrier_with_sms_off_has_no_contact_on_file():
    app, deps, fakes = make_test_app(settings=make_settings(otp_channels="email"))
    fakes.verifier.default = eligible_carrier(contacts=(SMS,))
    body = (await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"})).json()
    assert body["otp_channels"] == []
    assert body["say_hint"] == SAY_HINTS[ErrorCode.NO_CONTACT_ON_FILE]
    assert state_of(deps).outcome == Outcome.otp_unavailable


async def test_verify_no_contact_queues_verification_task():
    app, deps, fakes = make_test_app()
    fakes.verifier.default = eligible_carrier(contacts=())
    body = (await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"})).json()
    assert body["eligible"] is True
    assert body["otp_channels"] == []
    assert body["say_hint"] == SAY_HINTS[ErrorCode.NO_CONTACT_ON_FILE]
    assert [row["kind"] for row in fakes.writer.rows("handoffs")] == ["verification_needed"]
    assert state_of(deps).outcome == Outcome.otp_unavailable
    r = await post(app, f"{BASE}/otp/send", {"channel": "email"})
    assert r.json()["error"]["code"] == "NO_CONTACT_ON_FILE"


async def test_new_carrier_row_written_with_snapshot():
    app, _, fakes = make_test_app()
    await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"})
    (row,) = fakes.writer.rows("carriers")
    assert (row["mc_number"], row["status"], row["contact_source"]) == ("765432", "active", "fmcsa_census")
    assert row["fmcsa_snapshot"]["legalName"] == "ACME FREIGHT LLC"


async def test_reverify_same_mc_does_not_downgrade():
    app, deps, fakes = await otp_sent_app()
    await post(app, f"{BASE}/otp/verify", {"code": fakes.sender.last_code})
    assert state_of(deps).status == CallStatus.OTP_VERIFIED
    body = (await post(app, f"{BASE}/verify-carrier", {"mc_number": "MC 765432"})).json()
    assert body["eligible"] is True
    assert state_of(deps).status == CallStatus.OTP_VERIFIED


async def test_otp_send_before_verify_is_carrier_not_verified():
    app, _, _ = make_test_app()
    body = (await post(app, f"{BASE}/otp/send", {"channel": "email"})).json()
    assert body["ok"] is False
    assert body["error"]["code"] == "CARRIER_NOT_VERIFIED"


async def test_otp_send_uses_on_file_destination():
    app, deps, fakes = await verified_app()
    r = await post(app, f"{BASE}/otp/send", {"channel": "e-mail"})
    body = r.json()
    assert fakes.sender.calls[0]["to"] == EMAIL.destination
    assert (body["sent"], body["channel"], body["masked_destination"], body["resends_left"]) == (
        True, "email", "o***@example.com", 1,
    )
    assert "ops@example.com" not in r.text
    assert fakes.sender.last_code not in r.text
    state = state_of(deps)
    assert (state.status, state.otp_status, state.otp_channel) == (CallStatus.OTP_SENT, "sent", "email")
    (challenge,) = fakes.writer.rows("otp_challenges")
    assert fakes.sender.last_code not in str(challenge)


async def test_otp_send_text_alias_goes_by_sms():
    app, _, fakes = await verified_app()
    body = (await post(app, f"{BASE}/otp/send", {"channel": "text"})).json()
    assert body["channel"] == "sms"
    assert fakes.sender.calls[0]["to"] == "8005550123"


async def test_otp_send_unknown_channel_is_validation():
    app, _, fakes = await verified_app()
    body = (await post(app, f"{BASE}/otp/send", {"channel": "pigeon"})).json()
    assert body["error"]["code"] == "VALIDATION"
    assert body["error"]["say_hint"] == "I can send it by email or text. Which works?"
    assert fakes.sender.calls == []


async def test_duplicate_send_within_window_sends_once():
    app, _, fakes = await verified_app()
    first = await post(app, f"{BASE}/otp/send", {"channel": "email"})
    second = await post(app, f"{BASE}/otp/send", {"channel": "email"})
    assert len(fakes.sender.calls) == 1
    assert first.json() == second.json()


async def test_resend_limit_after_window():
    app, _, fakes = await otp_sent_app()
    fakes.clock.advance(6)
    await post(app, f"{BASE}/otp/send", {"channel": "email"})
    fakes.clock.advance(6)
    body = (await post(app, f"{BASE}/otp/send", {"channel": "email"})).json()
    assert body["error"]["code"] == "RESEND_LIMIT"


async def test_otp_delivery_failure_is_reported():
    app, _, fakes = await verified_app()
    fakes.sender.fail_next = True
    body = (await post(app, f"{BASE}/otp/send", {"channel": "email"})).json()
    assert body["error"]["code"] == "DELIVERY_FAILED"


async def test_otp_verify_happy_path():
    app, deps, fakes = await otp_sent_app()
    body = (await post(app, f"{BASE}/otp/verify", {"code": fakes.sender.last_code})).json()
    assert (body["ok"], body["verified"], body["locked"]) == (True, True, False)
    state = state_of(deps)
    assert (state.status, state.otp_status) == (CallStatus.OTP_VERIFIED, "verified")
    assert any(op[1] == "call_events" and op[2]["type"] == "otp_verified" for op in fakes.writer.critical)


async def test_the_verified_hint_asks_one_question():
    # Live call S5, 2026-11-22: the hint asked for "the lane" and the equipment in one turn. Riley read it
    # word for word, the audit failed "Short turns", and twice the caller's "Buffalo, New York, dry van" was
    # taken as the destination. One question about the pickup avoids both.
    app, _, fakes = await otp_sent_app()
    body = (await post(app, f"{BASE}/otp/verify", {"code": fakes.sender.last_code})).json()
    assert body["say_hint"].count("?") == 1 and "picking up" in body["say_hint"]


async def test_otp_code_with_spaces_is_accepted():
    app, _, fakes = await otp_sent_app()
    code = fakes.sender.last_code
    spoken = f"{code[:2]} {code[2:4]} {code[4:]}"
    assert (await post(app, f"{BASE}/otp/verify", {"code": spoken})).json()["verified"] is True


async def test_otp_numeric_code_keeps_leading_zeros():
    app, deps, fakes = await otp_sent_app()
    code = fakes.sender.last_code
    body = (await post(app, f"{BASE}/otp/verify", {"code": int(code)})).json()
    assert body["verified"] is True


async def test_otp_five_digit_code_is_validation_and_not_counted():
    app, _, fakes = await otp_sent_app()
    body = (await post(app, f"{BASE}/otp/verify", {"code": "12345"})).json()
    assert body["error"]["say_hint"] == "The code should be six digits. Could you read it again?"
    after = (await post(app, f"{BASE}/otp/verify", {"code": wrong(fakes.sender.last_code)})).json()
    assert after["attempts_left"] == 2


async def test_otp_verify_without_send():
    app, _, _ = await verified_app()
    body = (await post(app, f"{BASE}/otp/verify", {"code": "123456"})).json()
    assert body["error"]["code"] == "OTP_REQUIRED"
    assert body["error"]["say_hint"] == "I haven't sent a code yet. Should I text it or email it?"


async def test_a_locked_call_promises_no_follow_up_it_does_not_queue():
    # Final review (live call S3): the lockout hint said "Someone from our team will follow up", but a
    # lockout queues no task, so the carrier would wait for a call that never comes. It now tells them
    # how to go on themselves.
    app, _, fakes = await otp_sent_app()
    bad = wrong(fakes.sender.last_code)
    for _ in range(3):
        body = (await post(app, f"{BASE}/otp/verify", {"code": bad})).json()
        fakes.clock.advance(6)
    assert body["locked"] is True
    assert "follow up" not in body["say_hint"].lower() and "call back" in body["say_hint"].lower()
    assert not fakes.writer.rows("handoffs")


async def test_otp_three_wrong_codes_lock_and_record_outcome():
    app, deps, fakes = await otp_sent_app()
    bad = wrong(fakes.sender.last_code)
    hints = []
    for _ in range(3):
        body = (await post(app, f"{BASE}/otp/verify", {"code": bad})).json()
        hints.append(body["say_hint"])
        fakes.clock.advance(6)  # outside the replay window so each attempt counts
    assert body["locked"] is True
    assert hints[0] == "That code didn't match. You have 2 more tries."
    assert hints[1] == "That code didn't match. You have 1 more try."
    assert hints[2] == SAY_HINTS[ErrorCode.OTP_LOCKED]
    state = state_of(deps)
    assert (state.otp_status, state.outcome) == ("locked", Outcome.otp_failed)
    search = (await post(app, f"{BASE}/otp/send", {"channel": "sms"})).json()
    assert search["error"]["code"] == "OTP_LOCKED"


async def test_otp_expired_code():
    app, _, fakes = await otp_sent_app()
    fakes.clock.advance(601)
    body = (await post(app, f"{BASE}/otp/verify", {"code": fakes.sender.last_code})).json()
    assert (body["verified"], body["expired"]) == (False, True)
    assert body["say_hint"] == "That code expired. I can send you a new one."


class BrokenVerifier:
    def __init__(self) -> None:
        self.calls = 0

    async def verify(self, mc: str):
        self.calls += 1
        raise RuntimeError("unexpected")

    def cache_entries(self) -> int:
        return 0


async def test_unexpected_error_is_a_say_hint_not_a_500():
    verifier = BrokenVerifier()
    app, _, _ = make_test_app(verifier=verifier)
    r = await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"})
    assert r.status_code == 200
    assert r.json()["error"]["code"] == "INTERNAL"
    assert r.json()["error"]["say_hint"] == SAY_HINTS[ErrorCode.INTERNAL]
    await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"})
    assert verifier.calls == 2  # an internal error is never replayed


async def test_otp_verify_after_verified_never_counts_attempts():
    app, deps, fakes = await otp_sent_app()
    await post(app, f"{BASE}/otp/verify", {"code": fakes.sender.last_code})
    for code in ("000001", "000002", "000003"):
        body = (await post(app, f"{BASE}/otp/verify", {"code": code})).json()
        assert (body["verified"], body["locked"]) == (True, False)
    state = state_of(deps)
    assert state.otp_status == "verified" and state.outcome is None


async def test_otp_verified_update_carries_the_mc():
    # The verified state must never be rebuilt next to a stale MC from a lagging queued write.
    app, _, fakes = await otp_sent_app()
    await post(app, f"{BASE}/otp/verify", {"code": fakes.sender.last_code})
    updates = [op[2][1] for op in fakes.writer.critical if op[:2] == ("update", "calls")]
    assert updates[-1]["otp_status"] == "verified"
    assert updates[-1]["mc_number"] == "765432"


async def test_classifier_cannot_set_an_outcome_only_the_api_decides():
    app, deps, _ = make_test_app()
    await post(app, f"{BASE}/complete", {"summary": "s", "classified_outcome": "booked_handed_off"})
    assert state_of(deps).outcome == Outcome.other


async def test_classifier_can_record_a_decline():
    app, deps, _ = await verified_app()
    await post(app, f"{BASE}/complete", {"summary": "s", "classified_outcome": "Carrier_Declined"})
    assert state_of(deps).outcome == Outcome.carrier_declined


async def test_reverify_after_restart_restores_channels():
    app, deps, fakes = await verified_app()
    state_of(deps).contacts = []  # what a call rebuilt from its Twin row looks like
    fakes.clock.advance(6)
    body = (await post(app, f"{BASE}/verify-carrier", {"mc_number": "765432"})).json()
    assert [c["channel"] for c in body["otp_channels"]] == ["email", "sms"]
    assert fakes.verifier.calls == ["765432", "765432"]


async def test_otp_send_after_restart_restores_contacts():
    app, deps, fakes = await verified_app()
    state_of(deps).contacts = []
    body = (await post(app, f"{BASE}/otp/send", {"channel": "email"})).json()
    assert body["sent"] is True
    assert fakes.sender.calls[-1]["to"] == "ops@example.com"


async def test_mc_change_resets_verification():
    app, deps, fakes = await otp_sent_app()
    await post(app, f"{BASE}/otp/verify", {"code": fakes.sender.last_code})
    assert state_of(deps).status == CallStatus.OTP_VERIFIED
    await post(app, f"{BASE}/verify-carrier", {"mc_number": "111222"})
    state = state_of(deps)
    assert state.mc_number == "111222"
    assert state.status == CallStatus.CARRIER_VERIFIED
    assert state.otp_status == "not_started"
    assert "mc_changed" in fakes.writer.events()
    body = (await post(app, f"{BASE}/otp/verify", {"code": "123456"})).json()
    assert body["error"]["code"] == "OTP_REQUIRED"
