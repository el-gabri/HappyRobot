"""Delivers a code through the HappyRobot "OTP Sender" workflow (Send SMS / HappyRobot Email).

The code goes straight from this service to that workflow's webhook, so it never
exists in the voice workflow, its tool results, or the agent's context.
"""

import logging
import re

import httpx

log = logging.getLogger(__name__)


class DeliveryFailed(Exception):
    pass


def to_e164(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 10:
        return f"+1{digits}"
    return f"+{digits}"


class OtpSender:
    def __init__(self, hook_url: str, api_key: str, http: httpx.AsyncClient, timeout_s: float = 5.0) -> None:
        self._hook_url = hook_url
        self._api_key = api_key
        self._http = http
        self._timeout = timeout_s

    async def deliver(self, channel: str, to: str, code: str, carrier_name: str, ttl_minutes: int) -> None:
        if not self._hook_url:
            raise DeliveryFailed("OTP sender hook URL is not configured")
        payload = {
            "channel": channel,
            "to": to_e164(to) if channel == "sms" else to,
            "code": code,
            "carrier_name": carrier_name,
            "ttl_minutes": ttl_minutes,
        }
        try:
            response = await self._http.post(
                self._hook_url,
                json=payload,
                # The trigger's enhanced security checks its own key in x-api-key; the org API key
                # is never sent on this call.
                headers={"x-api-key": self._api_key},
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise DeliveryFailed(f"OTP sender unreachable: {type(exc).__name__}") from exc
        if response.status_code >= 300:
            raise DeliveryFailed(f"OTP sender returned HTTP {response.status_code}")
        log.info("verification code handed to the OTP sender via %s", channel)
