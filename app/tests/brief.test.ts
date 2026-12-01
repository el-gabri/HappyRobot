import { describe, expect, it } from "vitest";

import { brief, type BriefInput, resolveWeek } from "@/lib/desk/brief";
import { tiles } from "@/lib/desk/kpis";
import type { CallRow, EventRow, HandoffRow, OfferRow } from "@/lib/desk/types";

// Tuesday 2026-12-01 15:00 CST: the last complete week is Mon 23 – Sun 29 Nov, the week before 16–22 Nov.
const NOW = new Date("2026-12-01T21:00:00.000Z");
const WEEK = resolveWeek(NOW, null)!;

function call(overrides: Partial<CallRow>): CallRow {
  return {
    call_id: "c",
    environment: "production",
    status: "CLOSED",
    started_at: "2026-11-24T15:00:00.000Z", // Tue 24 Nov 09:00 CST
    ended_at: null,
    mc_number: "133655",
    dot_number: "264184",
    carrier_name: "SCHNEIDER NATIONAL CARRIERS INC",
    fmcsa_status: "ELIGIBLE",
    otp_status: "verified",
    otp_channel: "email",
    lane_origin: "Chicago, IL",
    lane_destination: null,
    equipment_type: "DRY_VAN",
    pickup_date: null,
    loads_offered: null,
    offered_load_ids: null,
    load_id: null,
    posted_rate: null,
    agreed_rate: null,
    ceiling_rate: null,
    counter_rounds: null,
    outcome: "other",
    booking_ref: null,
    booking_status: null,
    handoff_id: null,
    sentiment: "neutral",
    summary: null,
    tms_degraded: false,
    run_url: null,
    updated_at: null,
    ...overrides,
  };
}

function offer(overrides: Partial<OfferRow>): OfferRow {
  return {
    offer_id: "o",
    call_id: "c",
    load_id: "LD1",
    round: 1,
    carrier_ask: null,
    our_offer: null,
    decision: "counter",
    posted_rate: 1000,
    ceiling_rate: null,
    ts: "2026-11-24T15:05:00.000Z",
    ...overrides,
  };
}

function search(overrides: Partial<EventRow>): EventRow {
  return {
    event_id: "e",
    call_id: "c",
    ts: "2026-11-24T15:02:00.000Z",
    type: "no_match",
    actor: "system",
    load_id: null,
    amount: null,
    detail: {},
    ...overrides,
  };
}

function handoff(overrides: Partial<HandoffRow>): HandoffRow {
  return {
    handoff_id: "h",
    kind: "booking_confirmation",
    call_id: null,
    load_id: null,
    mc_number: null,
    carrier_name: null,
    agreed_rate: null,
    booking_ref: null,
    status: "waiting",
    rep_name: null,
    notes: null,
    created_at: "2026-12-01T14:00:00.000Z",
    accepted_at: null,
    completed_at: null,
    ...overrides,
  };
}

function input(overrides: Partial<BriefInput> = {}): BriefInput {
  return { week: WEEK, envs: ["production"], calls: [], searches: [], offers: [], openHandoffs: [], ...overrides };
}

describe("resolveWeek", () => {
  it("opens on the last complete week", () => {
    expect(resolveWeek(NOW, null)).toEqual({
      start: "2026-11-23",
      end: "2026-11-30",
      previous: "2026-11-16",
      current: "2026-11-30",
      complete: true,
    });
    expect(resolveWeek(NOW, "")).toEqual(resolveWeek(NOW, null));
  });

  it("on Sunday night the running week is still the current one", () => {
    // Sun 29 Nov 23:30 CST
    expect(resolveWeek(new Date("2026-11-30T05:30:00.000Z"), null)?.start).toBe("2026-11-16");
  });

  it("takes this week, so far", () => {
    expect(resolveWeek(NOW, "2026-11-30")).toMatchObject({ start: "2026-11-30", end: "2026-12-07", complete: false });
  });

  it.each(["2026-11-24", "2026-12-07", "2026-02-30", "monday", "2026-11-23T00:00"])("refuses %j", (requested) => {
    expect(resolveWeek(NOW, requested)).toBeNull();
  });
});

describe("headline", () => {
  it("uses the Overview's tiles for the week and the week before", () => {
    const thisWeek = [
      call({ call_id: "a", outcome: "booked_handed_off", posted_rate: 1000, agreed_rate: 1100, counter_rounds: 1 }),
      call({ call_id: "b", outcome: "no_match" }),
    ];
    const before = [
      call({ call_id: "p", started_at: "2026-11-17T15:00:00.000Z", outcome: "booked_handed_off", posted_rate: 1000, agreed_rate: 1000, counter_rounds: 0 }),
    ];
    const ignored = [
      call({ call_id: "old", started_at: "2026-11-15T15:00:00.000Z" }),
      call({ call_id: "live", outcome: null }),
      call({ call_id: "dev", environment: "development", outcome: "booked_handed_off" }),
    ];
    const { headline } = brief(input({ calls: [...thisWeek, ...before, ...ignored] }));
    expect(headline.week).toEqual(tiles(thisWeek));
    expect(headline.previous).toEqual(tiles(before));
  });

  it("flags a small sample below 20 handled calls", () => {
    const twenty = Array.from({ length: 20 }, (_, i) => call({ call_id: `c${i}` }));
    expect(brief(input({ calls: twenty })).headline.smallSample).toBe(false);
    expect(brief(input({ calls: twenty.slice(1) })).headline.smallSample).toBe(true);
  });

  it("counts the cards to act on and to watch", () => {
    const calls = [call({ call_id: "n", outcome: "no_match" })];
    const searches = [search({ call_id: "n", detail: { origin_city: "Buffalo", origin_state: "NY", equipment: "DRY_VAN" } })];
    expect(brief(input({ calls, searches })).headline).toMatchObject({ act: 2, watch: 0 });
  });
});

describe("right now: the queue", () => {
  it("acts when a handoff is waiting, and names the oldest", () => {
    const openHandoffs = [
      handoff({ handoff_id: "h1", status: "waiting", created_at: "2026-12-01T14:00:00.000Z" }),
      handoff({ handoff_id: "h2", status: "waiting", created_at: "2026-12-01T13:00:00.000Z" }),
      handoff({ handoff_id: "h3", status: "accepted" }),
    ];
    expect(brief(input({ openHandoffs })).queue).toMatchObject({
      status: "act",
      waiting: 2,
      withRep: 1,
      oldestWaitingAt: "2026-12-01T13:00:00.000Z",
    });
  });

  it("watches when handoffs are with a rep and none is waiting", () => {
    expect(brief(input({ openHandoffs: [handoff({ status: "accepted" })] })).queue.status).toBe("watch");
  });

  it("is good when nothing is open", () => {
    expect(brief(input()).queue).toMatchObject({
      status: "good",
      waiting: 0,
      withRep: 0,
      oldestWaitingAt: null,
      text: "Nothing is waiting for a rep.",
    });
  });
});

describe("where loads were lost", () => {
  it("groups the calls that didn't book: fixable first, then by count", () => {
    const calls = [
      call({ call_id: "b", outcome: "booked_handed_off" }),
      call({ call_id: "n1", outcome: "no_match" }),
      call({ call_id: "n2", outcome: "no_match" }),
      call({ call_id: "nf", outcome: "negotiation_failed" }),
      call({ call_id: "f", outcome: "fmcsa_failed" }),
      call({ call_id: "o", outcome: "other" }),
    ];
    const lost = brief(input({ calls })).lost;
    expect(lost.losses.map((loss) => [loss.outcome, loss.kind, loss.count])).toEqual([
      ["no_match", "fixable", 2],
      ["negotiation_failed", "fixable", 1],
      ["fmcsa_failed", "expected", 1],
      ["other", "expected", 1],
    ]);
    expect(lost.losses[0].calls.map((ref) => ref.callId)).toEqual(["n1", "n2"]);
    expect(lost.losses[0].action).toBe("Send the lanes below to the load team.");
    expect(lost.status).toBe("act");
    expect(lost.text).toBe("5 of 6 calls didn't book. Biggest fixable reason: no load on the lane the carrier wanted (2).");
    expect(lost.action).toBe("Send the lanes below to the load team.");
  });

  it("tells planned TMS maintenance apart from an outage", () => {
    const calls = [call({ call_id: "m", outcome: "tms_unavailable" }), call({ call_id: "t", outcome: "tms_unavailable" })];
    const searches = [
      search({ call_id: "m", type: "tms_unavailable", detail: { reason: "maintenance", origin_state: "NY" } }),
      search({ event_id: "e2", call_id: "t", type: "tms_unavailable", detail: { reason: "faults", origin_state: "TX" } }),
    ];
    const lost = brief(input({ calls, searches })).lost;
    expect(lost.losses.map((loss) => [loss.key, loss.outcome, loss.kind, loss.count])).toEqual([
      ["tms_unavailable", "tms_unavailable", "fixable", 1],
      ["tms_maintenance", "tms_unavailable", "watch", 1],
    ]);
    expect(lost.losses[1].reason).toBe("The TMS was in maintenance mode");
    expect(lost.losses[1].action).toBe("Plan maintenance outside the busiest hours.");
  });

  it("names no biggest reason when the fixable ones are tied", () => {
    const calls = [
      call({ call_id: "b", outcome: "booked_handed_off" }),
      call({ call_id: "n", outcome: "no_match" }),
      call({ call_id: "nf", outcome: "negotiation_failed" }),
      call({ call_id: "o", outcome: "other" }),
    ];
    const lost = brief(input({ calls })).lost;
    expect(lost.status).toBe("act");
    expect(lost.text).toBe("3 of 4 calls didn't book: 2 for reasons you can fix, spread across 2 reasons.");
    expect(lost.action).toBe("Start with the fixable reasons above: each has its own action.");
  });

  it("is good when the only losses are expected ones", () => {
    const calls = [call({ call_id: "b", outcome: "booked_handed_off" }), call({ call_id: "f", outcome: "fmcsa_failed" })];
    const lost = brief(input({ calls })).lost;
    expect(lost.status).toBe("good");
    expect(lost.text).toBe("1 of 2 calls didn't book, none for a reason you can fix.");
  });

  it("watches hang-ups", () => {
    const lost = brief(input({ calls: [call({ outcome: "caller_hung_up" })] })).lost;
    expect(lost.status).toBe("watch");
    expect(lost.text).toBe("1 of 1 call didn't book. Watch: the caller hung up (1).");
  });

  it("says so when there were no calls, and keeps the Overview's funnel stages", () => {
    const lost = brief(input()).lost;
    expect(lost.text).toBe("No calls this week.");
    expect(lost.funnel.map((step) => step.stage)).toEqual(["handled", "verified", "offered", "agreed", "booked"]);
  });
});

describe("lanes we couldn't fill", () => {
  it("lists the week's unmet searches from calls in the chosen environments", () => {
    const calls = [
      call({ call_id: "n1", outcome: "no_match" }),
      call({ call_id: "d1", environment: "development", outcome: "no_match" }),
    ];
    const buffalo = search({ call_id: "n1", detail: { origin_city: "Buffalo", origin_state: "NY", equipment: "DRY_VAN" } });
    const searches = [
      buffalo,
      search({ event_id: "e2", call_id: "d1", detail: { origin_city: "Tacoma", origin_state: "WA", equipment: "REEFER" } }),
      search({ event_id: "e3", call_id: "elsewhere", detail: { origin_state: "TX" } }),
    ];
    const lanes = brief(input({ calls, searches })).lanes;
    expect(lanes.lanes).toEqual([
      { origin: "Buffalo, NY", destination: null, equipment: "DRY_VAN", searches: 1, last: buffalo.ts, reason: "no_match" },
    ]);
    expect(lanes).toMatchObject({
      status: "act",
      total: 1,
      text: "Carriers asked for 1 lane we couldn't fill.",
      action: "Send these lanes to the load team: carriers asked, and the board had nothing.",
    });
  });

  it("doesn't call a lane a sourcing gap when the TMS was down", () => {
    const calls = [call({ call_id: "n", outcome: "no_match" }), call({ call_id: "t", outcome: "tms_unavailable" })];
    const noLoad = search({ call_id: "n", detail: { origin_state: "NY", equipment: "DRY_VAN" } });
    const tmsDown = search({ event_id: "e2", call_id: "t", type: "tms_unavailable", detail: { reason: "faults", origin_state: "TX" } });
    expect(brief(input({ calls, searches: [noLoad, tmsDown] })).lanes).toMatchObject({
      status: "act",
      action: "Send the lanes with no load to the load team. The others couldn't be searched while the TMS was down.",
    });
    expect(brief(input({ calls, searches: [tmsDown] })).lanes).toMatchObject({
      status: "watch",
      action: "No sourcing gap: the TMS was down when carriers asked.",
    });
  });

  it("shows the top five lanes and counts them all", () => {
    const calls = [call({ call_id: "n", outcome: "no_match" })];
    const searches = ["AL", "AZ", "CA", "CO", "FL", "GA"].map((state, i) =>
      search({ event_id: `e${i}`, call_id: "n", detail: { origin_state: state } })
    );
    const lanes = brief(input({ calls, searches })).lanes;
    expect(lanes.lanes).toHaveLength(5);
    expect(lanes.total).toBe(6);
    expect(lanes.text).toBe("Carriers asked for 6 lanes we couldn't fill.");
  });

  it("is good when every lane had a load", () => {
    expect(brief(input()).lanes).toMatchObject({ status: "good", total: 0, text: "Every lane a carrier asked for had a load." });
  });
});

describe("rates", () => {
  const before = call({
    call_id: "p",
    started_at: "2026-11-17T15:00:00.000Z",
    outcome: "booked_handed_off",
    posted_rate: 1000,
    agreed_rate: 1000,
    counter_rounds: 0,
  });

  it("watches when we paid more over posted than the week before", () => {
    const d1 = call({ call_id: "d1", outcome: "booked_pending_handed_off", posted_rate: 1000, agreed_rate: 1100, counter_rounds: 1 });
    const d2 = call({
      call_id: "d2",
      started_at: "2026-11-25T15:00:00.000Z",
      outcome: "booked_handed_off",
      posted_rate: 2000,
      agreed_rate: 2000,
      counter_rounds: 0,
    });
    const rates = brief(input({ calls: [d2, d1, before] })).rates;
    expect(rates).toMatchObject({
      status: "watch",
      deals: 2,
      firstOffer: 1,
      afterCounter: 1,
      previousAgreedVsPosted: 0,
      failed: 0,
      avgGap: null,
    });
    expect(rates.agreedVsPosted).toBeCloseTo(0.05);
    expect(rates.text).toBe("We paid 5% over posted on average, up from 0% the week before.");
    expect(rates.calls.map((ref) => ref.callId)).toEqual(["d1", "d2"]);
  });

  it("acts when two carriers walked away over the rate, with the average gap at our final offer", () => {
    const calls = [
      call({ call_id: "f1", outcome: "negotiation_failed", counter_rounds: 3 }),
      call({ call_id: "f2", outcome: "negotiation_failed", counter_rounds: 3 }),
    ];
    const offers = [
      offer({ offer_id: "o1", call_id: "f1", round: 2, carrier_ask: 2000, our_offer: 1500 }),
      offer({ offer_id: "o2", call_id: "f1", round: 3, carrier_ask: 1900, our_offer: 1750 }),
      // Twin sends int8 as strings.
      offer({ offer_id: "o3", call_id: "f2", round: 3, carrier_ask: "1300" as unknown as number, our_offer: "1250" as unknown as number }),
    ];
    const rates = brief(input({ calls, offers })).rates;
    expect(rates).toMatchObject({ status: "act", failed: 2, avgGap: 100 });
    expect(rates.text).toBe("2 carriers walked away over the rate. At our final offer they were $100 apart on average.");
    expect(rates.action).toBe("If that gap is small, raise the last round's share in Settings.");
  });

  it("watches when we kept less than half the room up to the ceiling", () => {
    const deal = call({ outcome: "booked_handed_off", posted_rate: 1000, agreed_rate: 1150, ceiling_rate: 1250, counter_rounds: 2 });
    const rates = brief(input({ calls: [deal] })).rates;
    expect(rates.status).toBe("watch");
    expect(rates.text).toBe("We kept 40% of the room up to the ceiling.");
  });

  it("is good when nothing moved", () => {
    const deal = call({ call_id: "d", outcome: "booked_handed_off", posted_rate: 1000, agreed_rate: 1000, counter_rounds: 0 });
    expect(brief(input({ calls: [deal, before] })).rates).toMatchObject({
      status: "good",
      text: "1 deal, 0% over posted on average.",
      action: null,
    });
  });

  it("says so when there were no deals", () => {
    expect(brief(input()).rates).toMatchObject({ status: "good", deals: 0, text: "No deals this week.", action: null });
  });
});

describe("guardrails and the TMS", () => {
  it("acts at once when an offer went over the ceiling or a booking had no verified carrier", () => {
    const calls = [
      call({ call_id: "x", outcome: "booked_handed_off", otp_status: "failed" }),
      call({ call_id: "y", outcome: "negotiation_failed" }),
    ];
    const offers = [
      offer({ offer_id: "o1", call_id: "y", our_offer: 1300, ceiling_rate: 1234 }),
      offer({ offer_id: "o2", call_id: "y", our_offer: 1200, ceiling_rate: 1234 }),
    ];
    const guardrails = brief(input({ calls, offers })).guardrails;
    expect(guardrails).toMatchObject({ status: "act", offers: 2, overCeiling: 1, bookings: 1, unverifiedBookings: 1 });
    expect(guardrails.text).toBe("1 offer went over the ceiling. 1 booking had no verified carrier.");
    expect(guardrails.action).toBe("Open these calls now.");
    expect(guardrails.calls.map((ref) => ref.callId)).toEqual(["x", "y"]);
  });

  it("acts on TMS faults that reached a booking or a caller", () => {
    const calls = [
      call({ call_id: "r", outcome: "booked_pending_handed_off", booking_status: "reserved_pending" }),
      call({ call_id: "s", outcome: "booked_handed_off", booking_status: "reserved" }),
      call({ call_id: "t", outcome: "tms_unavailable" }),
    ];
    const searches = [search({ call_id: "t", type: "tms_unavailable", detail: { reason: "faults", origin_state: "TX" } })];
    const guardrails = brief(input({ calls, searches })).guardrails;
    expect(guardrails).toMatchObject({ status: "act", bookings: 2, tmsChecked: 1, outageCalls: 1 });
    expect(guardrails.text).toBe("1 of 2 bookings needed a TMS check after a fault. 1 call hit a TMS outage.");
    expect(guardrails.action).toBe("Raise it with the TMS vendor.");
  });

  it("is good when every guardrail held", () => {
    const guardrails = brief(input({ calls: [call({ outcome: "booked_handed_off", booking_status: "reserved" })] })).guardrails;
    expect(guardrails).toMatchObject({ status: "good", action: null, calls: [] });
    expect(guardrails.text).toBe(
      "Every guardrail held: no offer over the ceiling, no booking without a verified carrier, no TMS fault reached a carrier."
    );
  });

  it("never sends a ceiling out", () => {
    const calls = [call({ call_id: "d", outcome: "booked_handed_off", posted_rate: 1000, agreed_rate: 1100, ceiling_rate: 1357, counter_rounds: 1 })];
    const offers = [offer({ call_id: "d", carrier_ask: 1200, our_offer: 1100, ceiling_rate: 1357 })];
    expect(JSON.stringify(brief(input({ calls, offers })))).not.toContain("1357");
  });
});

it("an empty week is all good, with no zeros posing as rates", () => {
  const result = brief(input());
  expect(result.week).toEqual(WEEK);
  expect(result.headline.week.conversion).toBeNull();
  expect([result.queue, result.lost, result.lanes, result.rates, result.guardrails].map((card) => card.status)).toEqual([
    "good",
    "good",
    "good",
    "good",
    "good",
  ]);
  expect(result.rates.text).toBe("No deals this week.");
});
