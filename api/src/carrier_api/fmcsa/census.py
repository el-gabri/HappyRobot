"""DOT open-data Company Census: the carrier's FMCSA-registered email and phone."""

import logging
import re

import httpx

log = logging.getLogger(__name__)


class CensusUnavailable(Exception):
    """The census couldn't be reached or answered garbage: an outage, not 'no contact on file'."""


class CensusClient:
    def __init__(self, base_url: str, http: httpx.AsyncClient, timeout_s: float = 4.0, app_token: str = "") -> None:
        self._base = base_url
        self._http = http
        self._timeout = timeout_s
        self._headers = {"X-App-Token": app_token} if app_token else {}

    async def contact(self, dot_number: int) -> tuple[str | None, str | None]:
        """(email, phone) registered with FMCSA; (None, None) if the census has none.

        Raises CensusUnavailable when the lookup itself fails.
        """
        try:
            response = await self._http.get(
                self._base, params={"dot_number": str(dot_number)}, headers=self._headers, timeout=self._timeout
            )
            response.raise_for_status()
            rows = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("census lookup for DOT %s failed: %s", dot_number, type(exc).__name__)
            raise CensusUnavailable(type(exc).__name__) from exc
        if not isinstance(rows, list):
            raise CensusUnavailable("unexpected census response")
        if not rows:
            return None, None
        row = rows[0]
        email = (row.get("email_address") or "").strip() or None
        phone = re.sub(r"\D", "", row.get("phone") or "") or None
        return email, phone
