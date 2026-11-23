import json
import re
from dataclasses import asdict

import httpx
import pytest

from carrier_api.fmcsa.models import ContactOption
from carrier_api.otp.codes import generate_code, hash_code
from carrier_api.otp.sender import DeliveryFailed, OtpSender
from carrier_api.otp.service import McRateLimited, NoActiveChallenge, OtpLocked, OtpService, ResendLimit
from tests.fakes import FakeClock, FakeSender

HOOK = "https://platform.happyrobot.ai/hooks/otp-sender"
EMAIL = ContactOption("email", "ops@example.com", "o***@example.com", "fmcsa_census")
SMS = ContactOption("sms", "8005550123", "ending in 0123", "fmcsa_census")


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def sender():
    return FakeSender()


@pytest.fixture
def otp(sender, clock):
    return OtpService(b"secret", sender, clock)


def wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


def test_generate_code_is_six_digits():
    assert all(re.fullmatch(r"\d{6}", generate_code()) for _ in range(1000))


def test_hash_differs_by_call_and_is_stable():
    a = hash_code(b"secret", "run-1", "765432", "123456")
    assert a == hash_code(b"secret", "run-1", "765432", "123456")
    assert a != hash_code(b"secret", "run-2", "765432", "123456")
    assert a != hash_code(b"secret", "run-1", "765433", "123456")
    assert a != hash_code(b"other", "run-1", "765432", "123456")
    assert "123456" not in a


async def test_send_then_verify_success(otp, sender):
    result = await otp.send("run-1", "765432", EMAIL, "ACME FREIGHT LLC")
    assert (result.sent, result.channel, result.masked_destination, result.resends_left) == (
        True, "email", "o***@example.com", 1,
    )
    assert sender.calls[0]["to"] == "ops@example.com"
    assert sender.calls[0]["ttl_minutes"] == 10
    verified = otp.verify("run-1", "765432", sender.last_code)
    assert (verified.verified, verified.attempts_left, verified.locked, verified.expired) == (True, 3, False, False)


async def test_three_wrong_codes_lock_the_call(otp, sender):
    await otp.send("run-1", "765432", EMAIL, "ACME")
    code = sender.last_code
    first = otp.verify("run-1", "765432", wrong(code))
    second = otp.verify("run-1", "765432", wrong(code))
    third = otp.verify("run-1", "765432", wrong(code))
    assert (first.attempts_left, first.locked) == (2, False)
    assert (second.attempts_left, second.locked) == (1, False)
    assert (third.attempts_left, third.locked) == (0, True)
    after = otp.verify("run-1", "765432", code)
    assert (after.verified, after.locked) == (False, True)
    with pytest.raises(OtpLocked):
        await otp.send("run-1", "765432", EMAIL, "ACME")


async def test_expired_code(otp, sender, clock):
    await otp.send("run-1", "765432", EMAIL, "ACME")
    clock.advance(601)
    result = otp.verify("run-1", "765432", sender.last_code)
    assert (result.verified, result.expired, result.attempts_left) == (False, True, 3)


async def test_resend_supersedes_previous_code(otp, sender):
    await otp.send("run-1", "765432", EMAIL, "ACME")
    old = sender.last_code
    second = await otp.send("run-1", "765432", SMS, "ACME")
    new = sender.last_code
    assert second.resends_left == 0
    assert second.channel == "sms"
    if old != new:
        assert otp.verify("run-1", "765432", old).verified is False
    assert otp.verify("run-1", "765432", new).verified is True


async def test_third_send_raises_resend_limit(otp):
    await otp.send("run-1", "765432", EMAIL, "ACME")
    await otp.send("run-1", "765432", EMAIL, "ACME")
    with pytest.raises(ResendLimit):
        await otp.send("run-1", "765432", EMAIL, "ACME")


async def test_mc_hourly_limit_across_calls(otp, clock):
    for call_id, sends in (("run-a", 2), ("run-b", 2), ("run-c", 1)):
        for _ in range(sends):
            await otp.send(call_id, "765432", EMAIL, "ACME")
    with pytest.raises(McRateLimited):
        await otp.send("run-c", "765432", EMAIL, "ACME")
    clock.advance(3601)
    assert (await otp.send("run-c", "765432", EMAIL, "ACME")).sent is True


async def test_failed_delivery_does_not_count(otp, sender):
    sender.fail_next = True
    with pytest.raises(DeliveryFailed):
        await otp.send("run-1", "765432", EMAIL, "ACME")
    first = await otp.send("run-1", "765432", EMAIL, "ACME")
    assert first.resends_left == 1
    with pytest.raises(NoActiveChallenge):
        otp.verify("run-2", "765432", "123456")


async def test_concurrent_sends_cannot_exceed_mc_limit(clock):
    import asyncio

    class SlowSender(FakeSender):
        async def deliver(self, *args, **kwargs):
            await asyncio.sleep(0.01)
            await super().deliver(*args, **kwargs)

    otp = OtpService(b"secret", SlowSender(), clock, max_sends_per_mc_per_hour=2)
    results = await asyncio.gather(
        *(otp.send(f"run-{i}", "765432", EMAIL, "ACME") for i in range(4)), return_exceptions=True
    )
    assert sum(1 for r in results if not isinstance(r, Exception)) == 2
    assert sum(1 for r in results if isinstance(r, McRateLimited)) == 2


async def test_send_result_never_contains_code(otp, sender):
    result = await otp.send("run-1", "765432", EMAIL, "ACME")
    assert sender.last_code not in json.dumps(asdict(result))


async def test_verify_without_send_raises(otp):
    with pytest.raises(NoActiveChallenge):
        otp.verify("run-1", "765432", "123456")


async def test_reset_drops_the_challenge_but_keeps_per_call_limits(otp, sender):
    # Spec §10: 2 sends and 3 wrong attempts per *call*; an MC change resets verification only.
    await otp.send("run-1", "765432", EMAIL, "ACME")
    otp.verify("run-1", "765432", wrong(sender.last_code))
    otp.reset("run-1")
    with pytest.raises(NoActiveChallenge):
        otp.verify("run-1", "765432", sender.last_code)
    again = await otp.send("run-1", "999999", EMAIL, "OTHER CARRIER")
    assert again.resends_left == 0
    assert otp.verify("run-1", "999999", wrong(sender.last_code)).attempts_left == 1
    with pytest.raises(ResendLimit):
        await otp.send("run-1", "999999", EMAIL, "OTHER CARRIER")


async def test_reset_keeps_a_lock(otp, sender):
    await otp.send("run-1", "765432", EMAIL, "ACME")
    for _ in range(3):
        otp.verify("run-1", "765432", wrong(sender.last_code))
    otp.reset("run-1")
    with pytest.raises(OtpLocked):
        await otp.send("run-1", "111111", EMAIL, "ACME")


async def test_challenge_row_has_hash_not_code(otp, sender, clock):
    await otp.send("run-1", "765432", EMAIL, "ACME")
    row = otp.challenge_row("run-1")
    assert set(row) == {
        "challenge_id", "call_id", "mc_number", "channel", "destination_masked",
        "code_hash", "expires_at", "attempts", "status",
    }
    assert row["status"] == "sent"
    assert row["destination_masked"] == "o***@example.com"
    assert sender.last_code not in json.dumps(row, default=str)
    otp.verify("run-1", "765432", sender.last_code)
    assert otp.challenge_row("run-1")["status"] == "verified"


async def test_sender_posts_expected_payload(respx_mock):
    route = respx_mock.post(HOOK).mock(return_value=httpx.Response(200, json={"ok": True}))
    async with httpx.AsyncClient() as http:
        await OtpSender(HOOK, "hr-key", http).deliver("email", "ops@example.com", "123456", "ACME FREIGHT LLC", 10)
    request = route.calls.last.request
    assert json.loads(request.content) == {
        "channel": "email", "to": "ops@example.com", "code": "123456",
        "carrier_name": "ACME FREIGHT LLC", "ttl_minutes": 10,
    }
    assert request.headers["x-api-key"] == "hr-key"


async def test_sender_authenticates_with_the_trigger_key_only(respx_mock):
    # The OTP Sender trigger's enhanced security checks its own key in x-api-key; the org API
    # key never needs to leave the API for this call.
    route = respx_mock.post(HOOK).respond(200)
    async with httpx.AsyncClient() as http:
        await OtpSender(HOOK, "trigger-key", http).deliver("email", "ops@example.com", "123456", "ACME", 10)
    headers = route.calls[0].request.headers
    assert headers["x-api-key"] == "trigger-key"
    assert "authorization" not in headers


async def test_sender_formats_sms_as_e164(respx_mock):
    route = respx_mock.post(HOOK).mock(return_value=httpx.Response(200))
    async with httpx.AsyncClient() as http:
        await OtpSender(HOOK, "hr-key", http).deliver("sms", "(800) 555-0123", "123456", "ACME", 10)
    assert json.loads(route.calls.last.request.content)["to"] == "+18005550123"


async def test_sender_raises_on_500(respx_mock):
    respx_mock.post(HOOK).mock(return_value=httpx.Response(500))
    async with httpx.AsyncClient() as http:
        with pytest.raises(DeliveryFailed):
            await OtpSender(HOOK, "hr-key", http).deliver("email", "ops@example.com", "123456", "ACME", 10)


async def test_sender_without_hook_url_fails():
    async with httpx.AsyncClient() as http:
        with pytest.raises(DeliveryFailed):
            await OtpSender("", "hr-key", http).deliver("email", "ops@example.com", "123456", "ACME", 10)
