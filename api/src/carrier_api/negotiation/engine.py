"""The negotiation engine. Pure and deterministic.

Hard guarantees (checked by property tests):
- never agrees above the ceiling, and never offers above it;
- never offers more than the carrier asked for;
- offers on a load never go down;
- at most three counter rounds per call, across all loads.
The ceiling never appears in a Decision or its say_hint.
"""

from dataclasses import dataclass, field
from decimal import ROUND_FLOOR, Decimal
from typing import Literal

from carrier_api.errors import SAY_HINTS, ErrorCode
from carrier_api.negotiation.policy import Policy
from carrier_api.text import spoken_money

MAX_ROUNDS = 3

Response = Literal["accept", "counter", "decline"]
DecisionKind = Literal["agreed", "counter", "final_offer", "no_deal", "confirm_rate", "ask_for_number"]


@dataclass
class LoadNegotiation:
    posted: int
    ceiling: int
    current_offer: int
    status: Literal["open", "final_offer", "agreed", "no_deal"] = "open"
    agreed_rate: int | None = None


@dataclass
class NegotiationState:
    rounds_used: int = 0
    closed: bool = False
    loads: dict[str, LoadNegotiation] = field(default_factory=dict)


@dataclass(frozen=True)
class Decision:
    decision: DecisionKind
    rate: int | None
    round: int
    rounds_left: int
    say_hint: str


def _cap(posted: int, ceiling: int | None) -> int:
    """The effective ceiling: a missing or non-positive headroom means 'hold at posted'."""
    return ceiling if ceiling is not None and ceiling > posted else posted


def targets(posted: int, ceiling: int | None, policy: Policy) -> tuple[int, int, int]:
    cap = _cap(posted, ceiling)
    headroom = Decimal(cap - posted)
    step = Decimal(policy.round_to)
    out = []
    for pct in policy.round_pcts:
        raw = Decimal(posted) + pct * headroom
        rounded = int((raw / step).to_integral_value(rounding=ROUND_FLOOR) * step)
        out.append(min(cap, max(posted, rounded)))
    return out[0], out[1], out[2]


def _decision(state: NegotiationState, kind: DecisionKind, rate: int | None, hint: str) -> Decision:
    return Decision(kind, rate, state.rounds_used, MAX_ROUNDS - state.rounds_used, hint)


def _agree(state: NegotiationState, load: LoadNegotiation, rate: int) -> Decision:
    load.status = "agreed"
    load.agreed_rate = rate
    return _decision(state, "agreed", rate, f"Great, we're agreed at {spoken_money(rate)}.")


def _no_deal(state: NegotiationState, load: LoadNegotiation) -> Decision:
    load.status = "no_deal"
    if state.rounds_used >= MAX_ROUNDS:
        state.closed = True
    return _decision(state, "no_deal", None, SAY_HINTS[ErrorCode.ROUND_LIMIT])


def evaluate(
    state: NegotiationState,
    load_id: str,
    posted: int,
    ceiling: int | None,
    response: Response,
    ask: int | None,
    policy: Policy,
) -> Decision:
    cap = _cap(posted, ceiling)
    load = state.loads.get(load_id)
    if load is None:
        load = LoadNegotiation(posted=posted, ceiling=cap, current_offer=posted)
        state.loads[load_id] = load

    if state.closed or load.status == "no_deal":
        return _no_deal(state, load)
    if load.status == "agreed":
        return _agree(state, load, load.agreed_rate)

    if response == "accept":
        if ask is None or ask <= load.current_offer:
            return _agree(state, load, load.current_offer if ask is None else ask)
        response = "counter"  # "I'll take it at <a higher number>" is a counter, not an acceptance

    if response == "decline":
        if load.status == "final_offer" or state.rounds_used >= MAX_ROUNDS:
            return _no_deal(state, load)
        return _decision(state, "ask_for_number", None, "What number would work for you?")

    # counter
    if ask is None:
        return _decision(state, "ask_for_number", None, "What number would work for you?")
    if ask * 2 < posted or ask > 2 * cap:
        # Almost certainly misheard; confirm without spending a round.
        return _decision(state, "confirm_rate", None, "Just to confirm, what rate did you say?")
    if state.rounds_used >= MAX_ROUNDS:
        return _no_deal(state, load)

    state.rounds_used += 1
    k = state.rounds_used
    if ask <= load.current_offer:
        return _agree(state, load, ask)  # never pay more than the carrier asked for
    round_targets = targets(posted, ceiling, policy)
    if k == MAX_ROUNDS:
        if ask <= cap:
            return _agree(state, load, ask)  # last round: hold the line at the ceiling
        load.current_offer = max(load.current_offer, round_targets[2])
        load.status = "final_offer"
        return _decision(
            state, "final_offer", load.current_offer, f"Best I can do on this one is {spoken_money(load.current_offer)}."
        )
    if ask <= round_targets[k - 1]:
        return _agree(state, load, ask)
    previous = load.current_offer
    load.current_offer = max(previous, round_targets[k - 1])
    if load.current_offer == previous:
        hint = f"I'm still at {spoken_money(load.current_offer)} on this one."
    else:
        hint = f"I can do {spoken_money(load.current_offer)} on this one."
    return _decision(state, "counter", load.current_offer, hint)
