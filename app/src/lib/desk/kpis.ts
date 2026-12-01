// The Overview numbers (spec §15 tiles, §17 formulas). Pure: rows in, numbers out.

import { chicagoDay, chicagoHour, isBusinessHours, lastChicagoDays, parseTwinTime } from "@/lib/desk/time";
import type { CallRow, Env, EventRow, TmsHealthRow } from "@/lib/desk/types";

export type Tiles = {
  handled: number;
  verified: number;
  booked: number;
  conversion: number | null;
  agreedVsPosted: number | null;
  headroomKept: number | null;
  avgRounds: number | null;
  otpPassRate: number | null;
  fmcsaRejects: Record<string, number>;
  afterHoursShare: number | null;
};

export type TmsSummary = {
  faultRate: number | null;
  circuit: string | null;
  boardSize: number | null;
  boardAgeS: number | null;
  lastAt: string | null;
  /** Calls in the window and environments that hit a TMS outage (maintenance aside): faults that reached a caller. */
  outageCalls: number;
};

export type FunnelStep = { stage: "handled" | "verified" | "offered" | "agreed" | "booked"; count: number };

export type Overview = {
  today: Tiles;
  last7: Tiles;
  funnel: FunnelStep[];
  byHour: number[];
  outcomeMix: { outcome: string; count: number }[];
  tms: TmsSummary;
};

const BOOKED = new Set(["booked_handed_off", "booked_pending_handed_off"]);

/** Twin sends int8 as strings and may send any number that way; null stays null. */
export function num(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function mean(values: number[]): number | null {
  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
}

function ratio(part: number, whole: number): number | null {
  return whole ? part / whole : null;
}

export const isBooked = (call: CallRow) => call.outcome !== null && BOOKED.has(call.outcome);

/** The tiles for a set of handled calls (spec §17 formulas); the Overview and the Monday brief share them. */
export function tiles(calls: CallRow[]): Tiles {
  const verified = calls.filter((call) => call.otp_status === "verified").length;
  const booked = calls.filter(isBooked);
  const agreedVsPosted = mean(
    booked.flatMap((call) => {
      const posted = num(call.posted_rate);
      const agreed = num(call.agreed_rate);
      return posted && agreed !== null ? [(agreed - posted) / posted] : [];
    })
  );
  const headroomKept = mean(
    booked.flatMap((call) => {
      const posted = num(call.posted_rate);
      const agreed = num(call.agreed_rate);
      const ceiling = num(call.ceiling_rate);
      return posted !== null && agreed !== null && ceiling !== null && ceiling > posted
        ? [(ceiling - agreed) / (ceiling - posted)]
        : [];
    })
  );
  const rounds = calls.map((call) => num(call.counter_rounds)).filter((value): value is number => value !== null);
  const otpAttempted = calls.filter((call) => call.otp_status !== null).length;
  const fmcsaRejects: Record<string, number> = {};
  for (const call of calls) {
    if (call.fmcsa_status && call.fmcsa_status !== "ELIGIBLE") {
      fmcsaRejects[call.fmcsa_status] = (fmcsaRejects[call.fmcsa_status] ?? 0) + 1;
    }
  }
  const afterHours = calls.filter((call) => {
    const started = parseTwinTime(call.started_at);
    return started !== null && !isBusinessHours(started);
  }).length;
  return {
    handled: calls.length,
    verified,
    booked: booked.length,
    conversion: ratio(booked.length, verified),
    agreedVsPosted,
    headroomKept,
    avgRounds: mean(rounds),
    otpPassRate: ratio(verified, otpAttempted),
    fmcsaRejects,
    afterHoursShare: ratio(afterHours, calls.length),
  };
}

function tmsSummary(rows: TmsHealthRow[]): Omit<TmsSummary, "outageCalls"> {
  if (rows.length === 0) return { faultRate: null, circuit: null, boardSize: null, boardAgeS: null, lastAt: null };
  const newest = [...rows].sort((a, b) => (a.ts < b.ts ? 1 : -1))[0];
  let requests = 0;
  let faults = 0;
  for (const row of rows) {
    requests += num(row.requests) ?? 0;
    faults += (num(row.timeouts) ?? 0) + (num(row.partials) ?? 0) + (num(row.malformed) ?? 0) + (num(row.server_errors) ?? 0);
  }
  return {
    faultRate: ratio(faults, requests),
    circuit: newest.circuit_state,
    boardSize: num(newest.board_size),
    boardAgeS: num(newest.board_age_s),
    lastAt: newest.ts,
  };
}

/** Handled calls (with an outcome) in the chosen environments, split into today and the last 7 Chicago days. */
export function overview(
  calls: CallRow[], health: TmsHealthRow[], now: Date, envs: Env[], outages: EventRow[] = []
): Overview {
  const week = new Set(lastChicagoDays(now, 7));
  const today = chicagoDay(now);
  const handled = calls.flatMap((call) => {
    const started = parseTwinTime(call.started_at);
    if (call.outcome === null || !envs.includes(call.environment) || started === null) return [];
    return [{ call, day: chicagoDay(started), hour: chicagoHour(started) }];
  });
  const last7 = handled.filter((entry) => week.has(entry.day));
  const weekCalls = last7.map((entry) => entry.call);

  const byHour = Array.from({ length: 24 }, () => 0);
  for (const entry of last7) byHour[entry.hour] += 1;

  const mix = new Map<string, number>();
  for (const call of weekCalls) mix.set(call.outcome as string, (mix.get(call.outcome as string) ?? 0) + 1);

  return {
    today: tiles(handled.filter((entry) => entry.day === today).map((entry) => entry.call)),
    last7: tiles(weekCalls),
    funnel: funnel(weekCalls),
    byHour,
    outcomeMix: [...mix.entries()]
      .map(([outcome, count]) => ({ outcome, count }))
      .sort((a, b) => b.count - a.count || a.outcome.localeCompare(b.outcome)),
    tms: { ...tmsSummary(health), outageCalls: outageCallsIn(weekCalls, outages) },
  };
}

/** How far handled calls got: handled, verified, offered a load, agreed a rate, booked. */
export function funnel(calls: CallRow[]): FunnelStep[] {
  return [
    { stage: "handled", count: calls.length },
    { stage: "verified", count: calls.filter((call) => call.otp_status === "verified").length },
    {
      stage: "offered",
      count: calls.filter((call) => (num(call.loads_offered) ?? 0) > 0 || (call.offered_load_ids?.length ?? 0) > 0).length,
    },
    { stage: "agreed", count: calls.filter((call) => num(call.agreed_rate) !== null).length },
    { stage: "booked", count: calls.filter(isBooked).length },
  ];
}

/** The calls among `calls` with a tms_unavailable event that wasn't maintenance mode (spec §17). */
export function outageCallIds(calls: CallRow[], outages: EventRow[]): Set<string> {
  const ids = new Set(calls.map((call) => call.call_id));
  return new Set(
    outages
      .filter((event) => event.type === "tms_unavailable" && event.detail?.reason !== "maintenance" && ids.has(event.call_id))
      .map((event) => event.call_id)
  );
}

/** How many distinct calls among `calls` hit a TMS outage (maintenance aside). */
export function outageCallsIn(calls: CallRow[], outages: EventRow[]): number {
  return outageCallIds(calls, outages).size;
}
