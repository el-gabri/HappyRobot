from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from carrier_api.errors import SAY_HINTS, ErrorCode
from carrier_api.negotiation.engine import MAX_ROUNDS, NegotiationState, evaluate, targets
from carrier_api.negotiation.policy import Policy

P, C = 3477, 4072
BANNED = {"max", "maximum", "ceiling", "budget", "room", "limit", "margin", "markup", "cap"}


def run(state, response, ask=None, load_id="LD1", posted=P, ceiling=C):
    return evaluate(state, load_id, posted, ceiling, response, ask, Policy())


def test_targets_exact():
    assert targets(3477, 4072, Policy()) == (3715, 3890, 4010)
    assert targets(1000, None, Policy()) == (1000, 1000, 1000)
    assert targets(1000, 900, Policy()) == (1000, 1000, 1000)


def test_policy_validation():
    assert Policy.from_values(0.3, 0.6, 0.8, 10).round_pcts == (Decimal("0.3"), Decimal("0.6"), Decimal("0.8"))
    for bad in [(0.5, 0.4, 0.8, 5), (0.0, 0.5, 0.8, 5), (0.3, 0.6, 1.0, 5), (0.3, 0.6, 0.8, 7)]:
        with pytest.raises(ValueError):
            Policy.from_values(*bad)


def test_accept_pitch():
    d = run(NegotiationState(), "accept")
    assert (d.decision, d.rate, d.round, d.rounds_left) == ("agreed", 3477, 0, 3)
    assert d.say_hint == "Great, we're agreed at $3,477."


def test_accept_with_a_higher_rate_is_a_counter():
    # "I'll take it at 4,200" must not lock the carrier in at our number.
    d = run(NegotiationState(), "accept", 4200)
    assert (d.decision, d.rate, d.round) == ("counter", 3715, 1)


def test_accept_with_a_lower_rate_agrees_at_that_rate():
    d = run(NegotiationState(), "accept", 3400)
    assert (d.decision, d.rate) == ("agreed", 3400)


def test_accept_restating_the_final_offer_agrees():
    state = NegotiationState()
    for ask in (4200, 4150, 4100):
        run(state, "counter", ask)
    d = run(state, "accept", 4010)
    assert (d.decision, d.rate) == ("agreed", 4010)


def test_ask_below_offer_is_accepted_as_asked():
    d = run(NegotiationState(), "counter", 3400)
    assert (d.decision, d.rate, d.round) == ("agreed", 3400, 1)


def test_ask_within_round_target():
    d = run(NegotiationState(), "counter", 3700)
    assert (d.decision, d.rate) == ("agreed", 3700)


def test_three_round_path_to_agreement_under_ceiling():
    state = NegotiationState()
    first = run(state, "counter", 4200)
    assert (first.decision, first.rate, first.round, first.rounds_left) == ("counter", 3715, 1, 2)
    assert first.say_hint == "I can do $3,715 on this one."
    second = run(state, "counter", 4100)
    assert (second.decision, second.rate) == ("counter", 3890)
    third = run(state, "counter", 4050)
    assert (third.decision, third.rate, third.round, third.rounds_left) == ("agreed", 4050, 3, 0)


def test_final_offer_then_accept():
    state = NegotiationState()
    run(state, "counter", 4200)
    run(state, "counter", 4150)
    final = run(state, "counter", 4100)
    assert (final.decision, final.rate) == ("final_offer", 4010)
    assert final.say_hint == "Best I can do on this one is $4,010."
    accepted = run(state, "accept")
    assert (accepted.decision, accepted.rate) == ("agreed", 4010)


def test_fourth_counter_is_no_deal_and_closes_call():
    state = NegotiationState()
    for ask in (4200, 4150, 4100):
        run(state, "counter", ask)
    d = run(state, "counter", 4080)
    assert d.decision == "no_deal"
    assert d.say_hint == SAY_HINTS[ErrorCode.ROUND_LIMIT]
    assert state.closed is True
    assert run(state, "accept").decision == "no_deal"
    assert run(state, "counter", 3500, load_id="LD2", posted=3000, ceiling=3400).decision == "no_deal"


def test_implausible_ask_requests_confirmation_without_round():
    state = NegotiationState()
    high = run(state, "counter", 34770)
    assert (high.decision, high.rounds_left) == ("confirm_rate", 3)
    assert high.say_hint == "Just to confirm, what rate did you say?"
    low = run(state, "counter", 1500)
    assert (low.decision, low.rounds_left) == ("confirm_rate", 3)
    assert state.rounds_used == 0


def test_counter_without_number_asks_for_it():
    d = run(NegotiationState(), "counter", None)
    assert (d.decision, d.rounds_left) == ("ask_for_number", 3)


def test_decline_asks_for_number_then_no_deal_after_final():
    state = NegotiationState()
    first = run(state, "decline")
    assert (first.decision, first.rounds_left) == ("ask_for_number", 3)
    assert first.say_hint == "What number would work for you?"
    for ask in (4200, 4150, 4100):
        run(state, "counter", ask)
    assert run(state, "decline").decision == "no_deal"
    assert state.closed is True


def test_rounds_are_shared_across_loads():
    state = NegotiationState()
    run(state, "counter", 4200, load_id="LD1")
    run(state, "counter", 4150, load_id="LD1")
    d = run(state, "counter", 3300, load_id="LD2", posted=3000, ceiling=3400)
    assert (d.decision, d.rate, d.round, d.rounds_left) == ("agreed", 3300, 3, 0)


def test_missing_ceiling_holds_at_posted():
    state = NegotiationState()
    first = run(state, "counter", 1100, posted=1000, ceiling=None)
    assert (first.decision, first.rate) == ("counter", 1000)
    assert first.say_hint == "I'm still at $1,000 on this one."
    run(state, "counter", 1100, posted=1000, ceiling=None)
    third = run(state, "counter", 1100, posted=1000, ceiling=None)
    assert (third.decision, third.rate) == ("final_offer", 1000)


def test_say_hints_never_leak_pricing_words():
    hints: dict[str, str] = {}
    scripts = [
        [("accept", None)],
        [("counter", 4200), ("counter", 4150), ("counter", 4100), ("counter", 4080)],
        [("counter", 34770), ("decline", None)],
        [("counter", 1100), ("counter", 1100)],
    ]
    for index, script in enumerate(scripts):
        state = NegotiationState()
        posted, ceiling = (1000, None) if index == 3 else (P, C)
        for response, ask in script:
            d = evaluate(state, "LD1", posted, ceiling, response, ask, Policy())
            hints[f"{d.decision}:{d.say_hint}"] = d.say_hint
    kinds = {key.split(":", 1)[0] for key in hints}
    assert kinds == {"agreed", "counter", "final_offer", "no_deal", "confirm_rate", "ask_for_number"}
    for hint in hints.values():
        words = set(hint.lower().replace(",", " ").replace(".", " ").split())
        assert not (words & BANNED), hint


KEY = b"jitter-test-key"


def test_jitter_is_deterministic_per_load():
    # Replays, restarts and repeat calls about the same load must hear the same numbers.
    assert Policy().for_load(KEY, "LD1") == Policy().for_load(KEY, "LD1")


def test_jitter_differs_between_loads_and_keys():
    jittered = Policy().for_load(KEY, "LD1")
    assert jittered != Policy().for_load(KEY, "LD2")
    assert jittered != Policy().for_load(b"another-key", "LD1")


def test_no_key_means_no_jitter():
    assert Policy().for_load(b"", "LD1") == Policy()


valid_hundredths = st.lists(st.integers(1, 99), min_size=3, max_size=3, unique=True).map(sorted)


@settings(max_examples=300, deadline=None)
@given(load_id=st.text(min_size=1, max_size=12), hundredths=valid_hundredths)
def test_jitter_keeps_rounds_ordered_and_within_eight_points(load_id, hundredths):
    policy = Policy(tuple(Decimal(h) / 100 for h in hundredths), 5)
    jittered = policy.for_load(KEY, load_id).round_pcts
    assert Decimal(0) < jittered[0] < jittered[1] < jittered[2] < Decimal(1)
    for before, after in zip(policy.round_pcts, jittered, strict=True):
        assert abs(after - before) <= Decimal("0.08")


def test_first_counters_no_longer_pin_the_ceiling():
    # 60 loads with the same posted rate and ceiling: with fixed 40% steps every first counter is
    # identical, and anyone who knows the step can compute the ceiling from it.
    firsts = {targets(2000, 2400, Policy().for_load(KEY, f"LD{i}"))[0] for i in range(60)}
    assert len(firsts) >= 8
    assert max(firsts) - min(firsts) >= 40


actions = st.lists(
    st.tuples(st.sampled_from(["LD1", "LD2"]), st.sampled_from(["accept", "counter", "decline"]), st.floats(0.4, 2.4)),
    max_size=6,
)


@settings(max_examples=300, deadline=None)
@given(
    posted=st.integers(200, 8000), extra=st.one_of(st.none(), st.floats(0, 0.3)), steps=actions,
    jitter=st.booleans(),
)
def test_engine_invariants(posted, extra, steps, jitter):
    ceilings = {}
    posts = {"LD1": posted, "LD2": posted + 137}
    for load_id, base in posts.items():
        ceilings[load_id] = None if extra is None else int(base * (1 + extra))
    state = NegotiationState()
    last_offer: dict[str, int] = {}
    for load_id, response, factor in steps:
        base, ceiling = posts[load_id], ceilings[load_id]
        cap = ceiling if ceiling and ceiling > base else base
        ask = int(base * factor)
        d = evaluate(state, load_id, base, ceiling, response, ask, Policy().for_load(KEY if jitter else b"", load_id))
        assert state.rounds_used <= MAX_ROUNDS
        assert d.rounds_left == MAX_ROUNDS - state.rounds_used
        if d.decision == "agreed":
            assert d.rate <= cap
        if d.decision in ("counter", "final_offer"):
            assert d.rate <= cap
            assert d.rate < ask
        offer = state.loads[load_id].current_offer if load_id in state.loads else None
        if offer is not None:
            assert offer >= last_offer.get(load_id, offer)
            last_offer[load_id] = offer
        assert not (set(d.say_hint.lower().split()) & BANNED)
