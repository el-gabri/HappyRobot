"""Negotiation policy: how far toward the ceiling each counter round may go."""

import hashlib
import hmac
from dataclasses import dataclass, replace
from decimal import Decimal

ALLOWED_ROUNDING = frozenset({1, 5, 10, 25, 50})

# Each round's percentage moves by a secret per-load offset of at most this much (Gabriel, 2026-11-19),
# and never more than 45% of the gap to its neighbours, so the rounds stay strictly increasing.
JITTER = Decimal("0.08")
_NEIGHBOUR_SHARE = Decimal("0.45")
_PCT_PLACES = Decimal("0.0001")
_JITTER_CONTEXT = b"carrier-api/negotiation-jitter/v1"


def jitter_key(secret: str) -> bytes:
    """The per-load jitter key, derived from the API's hashing secret (domain-separated from OTP hashes)."""
    return hmac.new(secret.encode(), _JITTER_CONTEXT, hashlib.sha256).digest()


@dataclass(frozen=True)
class Policy:
    # Fraction of the headroom (ceiling - posted) offered at rounds 1, 2 and 3.
    round_pcts: tuple[Decimal, Decimal, Decimal] = (Decimal("0.40"), Decimal("0.70"), Decimal("0.90"))
    round_to: int = 5

    @classmethod
    def from_values(cls, r1: float, r2: float, r3: float, round_to: int) -> "Policy":
        """Build a policy from stored values, rejecting anything unsafe."""
        pcts = tuple(Decimal(str(value)) for value in (r1, r2, r3))
        if not (Decimal(0) < pcts[0] < pcts[1] < pcts[2] < Decimal(1)):
            raise ValueError(f"round percentages must increase strictly within (0, 1): {pcts}")
        if int(round_to) != round_to or int(round_to) not in ALLOWED_ROUNDING:
            raise ValueError(f"round_to must be one of {sorted(ALLOWED_ROUNDING)}: {round_to}")
        return cls(pcts, int(round_to))

    def for_load(self, key: bytes, load_id: str) -> "Policy":
        """This load's targets: each percentage moved by a secret per-load offset.

        With fixed steps, a carrier who learns them can work the ceiling back out of two
        counter offers. The offset comes from HMAC(key, load_id), so the same load always
        gets the same numbers (replays, restarts, repeat callers), and it stays unknown
        to the caller. An empty key means no jitter.
        """
        if not key:
            return self
        bounds = (Decimal(0), *self.round_pcts, Decimal(1))
        moved = []
        for k, pct in enumerate(self.round_pcts, start=1):
            gap_below, gap_above = pct - bounds[k - 1], bounds[k + 1] - pct
            amplitude = min(JITTER, gap_below * _NEIGHBOUR_SHARE, gap_above * _NEIGHBOUR_SHARE)
            digest = hmac.new(key, f"{load_id}|{k}".encode(), hashlib.sha256).digest()
            unit = Decimal(int.from_bytes(digest[:8], "big")) / Decimal(2**64 - 1)  # uniform in [0, 1]
            moved.append((pct + amplitude * (2 * unit - 1)).quantize(_PCT_PLACES))
        return replace(self, round_pcts=(moved[0], moved[1], moved[2]))
