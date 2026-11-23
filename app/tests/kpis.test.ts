import { describe, expect, it } from "vitest";
import { overview } from "@/lib/desk/kpis";
import type { CallRow, EventRow, TmsHealthRow } from "@/lib/desk/types";

// Now: Friday 2026-11-20 14:00 CST. "Today" is 20 Nov; the last 7 days are 14–20 Nov.
const NOW = new Date("2026-11-20T20:00:00.000Z");

function call(overrides: Partial<CallRow>): CallRow {
  return {
    call_id: "c",
    environment: "production",
    status: "CLOSED",
    started_at: "2026-11-20T15:00:00.000Z",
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

const ROWS: CallRow[] = [
  // A: today 09:00 CST, booked: agreed 1100 on posted 1000, ceiling 1200, 1 round.
  call({ call_id: "A", outcome: "booked_handed_off", posted_rate: 1000, agreed_rate: 1100, ceiling_rate: 1200, counter_rounds: 1, loads_offered: 2 }),
  // B: today 07:30 CST, negotiation failed after 3 rounds.
  call({ call_id: "B", started_at: "2026-11-20T13:30:00.000Z", outcome: "negotiation_failed", posted_rate: 2000, ceiling_rate: 2300, counter_rounds: 3, loads_offered: 1 }),
  // C: yesterday 17:30 CST, FMCSA reject, never reached OTP.
  call({ call_id: "C", started_at: "2026-11-19T23:30:00.000Z", outcome: "fmcsa_failed", fmcsa_status: "NOT_AUTHORIZED", otp_status: null }),
  // D: Sat 14 Nov 21:00 CST (after hours), booked at posted; ceiling equals posted (no headroom).
  call({ call_id: "D", started_at: "2026-11-15T03:00:00.000Z", outcome: "booked_handed_off", posted_rate: 3000, agreed_rate: 3000, ceiling_rate: 3000, counter_rounds: 0, offered_load_ids: ["LD1"] }),
  // E: 13 Nov, outside the 7 days.
  call({ call_id: "E", started_at: "2026-11-13T15:00:00.000Z", outcome: "otp_failed", otp_status: "failed" }),
  // F: development test call today.
  call({ call_id: "F", environment: "development", outcome: "booked_handed_off", posted_rate: 900, agreed_rate: 900, ceiling_rate: 1000, counter_rounds: 0, loads_offered: 1 }),
  // G: still in progress (no outcome).
  call({ call_id: "G", outcome: null, otp_status: null }),
];

describe("overview, production only", () => {
  const result = overview(ROWS, [], NOW, ["production"]);

  it("today: A and B", () => {
    expect(result.today).toEqual({
      handled: 2,
      verified: 2,
      booked: 1,
      conversion: 0.5,
      agreedVsPosted: 0.1,
      headroomKept: 0.5,
      avgRounds: 2,
      otpPassRate: 1,
      fmcsaRejects: {},
      afterHoursShare: 0,
    });
  });

  it("last 7 days: A, B, C and D; E is too old, F is development, G is not handled yet", () => {
    expect(result.last7.handled).toBe(4);
    expect(result.last7.verified).toBe(3);
    expect(result.last7.booked).toBe(2);
    expect(result.last7.conversion).toBeCloseTo(2 / 3);
    expect(result.last7.agreedVsPosted).toBeCloseTo(0.05);
    expect(result.last7.headroomKept).toBeCloseTo(0.5); // D is skipped: its ceiling isn't above posted
    expect(result.last7.avgRounds).toBeCloseTo(4 / 3);
    expect(result.last7.otpPassRate).toBe(1);
    expect(result.last7.fmcsaRejects).toEqual({ NOT_AUTHORIZED: 1 });
    expect(result.last7.afterHoursShare).toBe(0.25);
  });

  it("funnel, calls by Chicago hour and outcome mix cover the last 7 days", () => {
    expect(result.funnel).toEqual([
      { stage: "handled", count: 4 },
      { stage: "verified", count: 3 },
      { stage: "offered", count: 3 },
      { stage: "agreed", count: 2 },
      { stage: "booked", count: 2 },
    ]);
    const hours = Object.fromEntries(result.byHour.map((count, hour) => [hour, count]).filter(([, count]) => count));
    expect(hours).toEqual({ 7: 1, 9: 1, 17: 1, 21: 1 });
    expect(result.outcomeMix).toEqual([
      { outcome: "booked_handed_off", count: 2 },
      { outcome: "fmcsa_failed", count: 1 },
      { outcome: "negotiation_failed", count: 1 },
    ]);
  });
});

it("counts development calls only when that environment is included", () => {
  expect(overview(ROWS, [], NOW, ["production", "development"]).today.handled).toBe(3);
});

it("gives null rates, not zeros, when there is nothing to divide", () => {
  const empty = overview([], [], NOW, ["production"]);
  expect(empty.today).toEqual({
    handled: 0,
    verified: 0,
    booked: 0,
    conversion: null,
    agreedVsPosted: null,
    headroomKept: null,
    avgRounds: null,
    otpPassRate: null,
    fmcsaRejects: {},
    afterHoursShare: null,
  });
  expect(empty.tms).toEqual({ faultRate: null, circuit: null, boardSize: null, boardAgeS: null, lastAt: null, outageCalls: 0 });
});

it("reads numbers that Twin sends as strings", () => {
  const stringly = call({
    outcome: "booked_handed_off",
    posted_rate: "1000" as unknown as number,
    agreed_rate: "1050" as unknown as number,
    ceiling_rate: "1100" as unknown as number,
    counter_rounds: "2" as unknown as number,
  });
  const today = overview([stringly], [], NOW, ["production"]).today;
  expect(today.agreedVsPosted).toBeCloseTo(0.05);
  expect(today.headroomKept).toBeCloseTo(0.5);
  expect(today.avgRounds).toBe(2);
});

it("summarizes TMS health from the newest snapshot and the faults across all snapshots", () => {
  const health: TmsHealthRow[] = [
    { ts: "2026-11-20T19:59:00.000Z", requests: 100, ok: 90, timeouts: 5, partials: 3, malformed: 2, server_errors: 0, p50_ms: 120, p95_ms: 900, circuit_state: "closed", board_size: 50, board_age_s: 30 },
    { ts: "2026-11-20T19:58:00.000Z", requests: 50, ok: 50, timeouts: 0, partials: 0, malformed: 0, server_errors: 0, p50_ms: 110, p95_ms: 400, circuit_state: "open", board_size: 49, board_age_s: 90 },
  ];
  expect(overview([], health, NOW, ["production"]).tms).toEqual({
    faultRate: 10 / 150,
    circuit: "closed",
    boardSize: 50,
    boardAgeS: 30,
    lastAt: "2026-11-20T19:59:00.000Z",
    outageCalls: 0,
  });
});

it("counts calls that hit a TMS outage in the window, leaving out maintenance and other environments", () => {
  // Spec §17: the TMS panel shows faults absorbed against faults that reached a caller.
  const outage = (id: string, reason: string): EventRow => ({
    event_id: `e-${id}`, call_id: id, ts: "2026-11-20T15:01:00.000Z", type: "tms_unavailable",
    actor: "system", load_id: null, amount: null, detail: { reason },
  });
  const calls = [
    call({ call_id: "p1", outcome: "tms_unavailable" }),
    call({ call_id: "p2", outcome: "tms_unavailable" }),
    call({ call_id: "d1", outcome: "tms_unavailable", environment: "development" }),
  ];
  const result = overview(calls, [], NOW, ["production"], [outage("p1", "faults"), outage("p2", "maintenance"), outage("d1", "faults")]);
  expect(result.tms.outageCalls).toBe(1);
});
