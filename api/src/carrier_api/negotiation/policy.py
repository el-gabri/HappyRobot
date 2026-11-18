"""Negotiation policy: how far toward the ceiling each counter round may go."""

from dataclasses import dataclass
from decimal import Decimal

ALLOWED_ROUNDING = frozenset({1, 5, 10, 25, 50})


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
