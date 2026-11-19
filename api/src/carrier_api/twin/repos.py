"""Reads from Twin. Only digits- or uuid-validated literals are ever put into SQL."""

import logging

from carrier_api.clock import Clock
from carrier_api.fmcsa.models import CarrierRecord
from carrier_api.negotiation.policy import Policy
from carrier_api.text import normalize_mc
from carrier_api.twin.client import TwinClient, TwinError

log = logging.getLogger(__name__)


class TwinCarrierRepo:
    def __init__(self, client: TwinClient) -> None:
        self._client = client

    async def get(self, mc: str) -> CarrierRecord | None:
        digits = normalize_mc(mc)  # raises ValueError before any SQL is built
        rows = await self._client.sql(f"select * from carriers where mc_number = '{digits}'")
        if not rows:
            return None
        row = rows[0]
        dot = row.get("dot_number")
        return CarrierRecord(
            mc_number=row["mc_number"],
            dot_number=int(dot) if dot not in (None, "") else None,
            legal_name=row.get("legal_name"),
            contact_email=row.get("contact_email"),
            contact_phone=row.get("contact_phone"),
            contact_source=row.get("contact_source"),
            status=row.get("status") or "active",
            block_reason=row.get("block_reason"),
        )


class TwinPolicyRepo:
    def __init__(self, client: TwinClient, clock: Clock, ttl_s: float = 30) -> None:
        self._client = client
        self._clock = clock
        self._ttl = ttl_s
        self._cached: tuple[Policy, float] | None = None

    async def get(self) -> Policy:
        now = self._clock.monotonic()
        if self._cached is not None and now - self._cached[1] < self._ttl:
            return self._cached[0]
        try:
            rows = await self._client.sql(
                "select round1_pct, round2_pct, round3_pct, round_to from negotiation_policy "
                "where policy_id = 'default'"
            )
            row = rows[0]
            policy = Policy.from_values(row["round1_pct"], row["round2_pct"], row["round3_pct"], row["round_to"])
        except Exception as exc:  # any unreadable policy row falls back to the default (spec §11)
            log.warning("using default negotiation policy: %s", exc)
            policy = Policy()
        self._cached = (policy, now)
        return policy


class TwinLedgerRepo:
    def __init__(self, client: TwinClient) -> None:
        self._client = client

    async def load(self) -> dict[str, str]:
        rows = await self._client.sql(
            "select load_id, call_id from bookings "
            "where status in ('reserved', 'reserved_pending', 'confirmed')"
        )
        return {row["load_id"]: row["call_id"] for row in rows}
