import { describe, expect, it } from "vitest";
import { timeline } from "@/lib/desk/timeline";
import type { EventRow, OfferRow, SummaryRow } from "@/lib/desk/types";

// The development happy-path call of 2026-11-19 (run bdd10d9d-…), as Twin stored it.
const CALL = "bdd10d9d-f679-4f1c-a722-ce330840a0c7";

function event(ts: string, type: string, detail: Record<string, unknown>, actor = "system"): EventRow {
  return { event_id: `${type}-${ts}`, call_id: CALL, ts, type, actor, load_id: null, amount: null, detail };
}

const EVENTS: EventRow[] = [
  event("2026-11-19T23:57:58.000Z", "call_completed", { duration_s: 125, classified_outcome: "booked_handed_off" }),
  event("2026-11-19T23:56:06.000Z", "carrier_verified", { channels: ["email"], mc_number: "133655" }),
  event("2026-11-19T23:56:20.000Z", "otp_sent", { masked: "g***@gmail.com", channel: "email" }),
  event("2026-11-19T23:56:41.000Z", "otp_verified", {}),
  event("2026-11-19T23:57:12.000Z", "loads_offered", { degraded: false, load_ids: ["LD01207", "LD01164"] }),
  event("2026-11-19T23:57:33.000Z", "rate_decision", { round: 0, decision: "agreed", response: "accept", carrier_ask: null }),
  event("2026-11-19T23:57:43.000Z", "booked", { booking_status: "reserved" }),
  event("2026-11-19T23:57:51.000Z", "handed_off", { rep_name: "Dana Whitfield" }),
];

const OFFERS: OfferRow[] = [
  {
    offer_id: "o1",
    call_id: CALL,
    load_id: "LD01207",
    round: 0,
    carrier_ask: null,
    our_offer: 1613,
    decision: "agreed",
    posted_rate: 1613,
    ceiling_rate: 1928,
    ts: "2026-11-19T23:57:33.100Z",
  },
];

const SUMMARY: SummaryRow = {
  call_id: CALL,
  summary: "SCHNEIDER NATIONAL CARRIERS INC accepted $1,613 and was handed off.",
  sentiment: "positive",
  objections: "none",
  classified_outcome: "booked_handed_off",
  completed_at: "2026-11-19T23:58:05.000Z",
};

describe("timeline", () => {
  it("orders the call's events in time", () => {
    expect(timeline(EVENTS, OFFERS, null).map((item) => item.kind)).toEqual([
      "carrier_verified",
      "otp_sent",
      "otp_verified",
      "loads_offered",
      "rate_decision",
      "booked",
      "handed_off",
      "call_completed",
    ]);
  });

  it("shows each negotiation step with the carrier's ask and our offer", () => {
    const counters: EventRow[] = [
      event("2026-11-20T13:50:27.000Z", "rate_decision", { round: 1, decision: "counter", response: "counter", carrier_ask: 4500 }),
      event("2026-11-20T13:50:51.000Z", "rate_decision", { round: 3, decision: "final_offer", response: "counter", carrier_ask: 4500 }),
    ];
    const offers: OfferRow[] = [
      { ...OFFERS[0], offer_id: "a", round: 1, carrier_ask: 4500, our_offer: 3110, decision: "counter", ts: "2026-11-20T13:50:27.100Z" },
      { ...OFFERS[0], offer_id: "b", round: 3, carrier_ask: 4500, our_offer: 3235, decision: "final_offer", ts: "2026-11-20T13:50:51.100Z" },
    ];
    const items = timeline(counters, offers, null);
    expect(items.map((item) => item.amounts)).toEqual([
      { ask: 4500, offer: 3110 },
      { ask: 4500, offer: 3235 },
    ]);
    expect(items[1].title).toContain("Round 3");
  });

  it("names the ops user on an ops event", () => {
    const ops = event("2026-11-20T15:00:00.000Z", "handoff_confirmed", { handoff_id: "h1", by: "dana@example.com" }, "ops");
    const [item] = timeline([ops], [], null);
    expect(item.by).toBe("dana@example.com");
  });

  it("puts the AI summary last", () => {
    const items = timeline(EVENTS, OFFERS, SUMMARY);
    expect(items).toHaveLength(9);
    expect(items[8]).toMatchObject({ kind: "summary", detail: SUMMARY.summary });
  });
});
