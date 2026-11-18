"""FMCSA QCMobile client: carrier authority by MC (docket) number."""

import logging

import httpx

from carrier_api.fmcsa.models import FmcsaUnavailable

log = logging.getLogger(__name__)


class QCMobileClient:
    def __init__(
        self, base_url: str, web_key: str, http: httpx.AsyncClient, retries: int = 2, timeout_s: float = 4.0
    ) -> None:
        self._base = base_url.rstrip("/")
        self._key = web_key
        self._http = http
        self._attempts = retries + 1
        self._timeout = timeout_s

    async def by_mc(self, mc: str) -> dict | None:
        """The carrier record, or None when FMCSA has no carrier for this MC."""
        url = f"{self._base}/carriers/docket-number/{mc}"
        last_problem = "no attempt made"
        for attempt in range(1, self._attempts + 1):
            try:
                response = await self._http.get(url, params={"webKey": self._key}, timeout=self._timeout)
            except httpx.HTTPError as exc:
                last_problem = f"{type(exc).__name__}"
                log.warning("QCMobile attempt %d failed: %s", attempt, last_problem)
                continue
            if response.status_code == 429 or response.status_code >= 500:
                last_problem = f"HTTP {response.status_code}"
                log.warning("QCMobile attempt %d returned %s", attempt, last_problem)
                continue
            if response.status_code != 200:
                raise FmcsaUnavailable(f"QCMobile returned HTTP {response.status_code}")
            try:
                content = response.json().get("content") or []
            except ValueError:
                last_problem = "unparseable body"
                continue
            if not content:
                return None
            return content[0].get("carrier")
        raise FmcsaUnavailable(f"QCMobile unavailable after {self._attempts} attempts: {last_problem}")
