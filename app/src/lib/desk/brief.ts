// The Monday brief: one Chicago week (Monday to Sunday) against the week before, as five cards an ops
// manager can act on. Pure: rows in, cards out. The rules are the design's
// (docs/superpowers/specs/2026-11-30-monday-brief-design.md); the headline is the Overview's own tiles().
// No ceiling value leaves this module: ceilings only feed counts and the headroom share.

import { label, money, pct } from "@/lib/desk/format";
import { type FunnelStep, type Tiles, funnel, isBooked, num, outageCallIds, tiles } from "@/lib/desk/kpis";
import { type LaneDemand, laneDemand } from "@/lib/desk/lanes";
import { addDays, chicagoDay, chicagoWeekStart, isRealDay, parseTwinTime } from "@/lib/desk/time";
import type { CallRow, Env, EventRow, HandoffRow, OfferRow } from "@/lib/desk/types";

export type BriefWeek = {
  /** The week's Monday (YYYY-MM-DD, Chicago). */
  start: string;
  /** The next Monday: the week ends where it starts. */
  end: string;
  /** The Monday of the week before, the comparison. */
  previous: string;
  /** This week's Monday. */
  current: string;
  /** False for the week still running ("so far"). */
  complete: boolean;
};

export type Status = "act" | "watch" | "good";

export type CallRef = { callId: string; startedAt: string | null; carrier: string | null; outcome: string | null };

export type LossKind = "fixable" | "watch" | "expected";

export type Loss = {
  /** The group: the outcome, or tms_maintenance for a tms_unavailable call during planned maintenance. */
  key: string;
  /** The calls' outcome, for the Calls filter. */
  outcome: string;
  kind: LossKind;
  reason: string;
  action: string | null;
  count: number;
  /** The first few calls, oldest first. */
  calls: CallRef[];
};

export type BriefInput = {
  week: BriefWeek;
  envs: Env[];
  /** Calls started from week.previous to week.end, any outcome. */
  calls: CallRow[];
  /** no_match and tms_unavailable events timed in the week. */
  searches: EventRow[];
  /** Offers timed in the week. */
  offers: OfferRow[];
  /** Waiting or accepted handoffs, already in the chosen environments. */
  openHandoffs: HandoffRow[];
};

export type Brief = {
  week: BriefWeek;
  envs: Env[];
  headline: { week: Tiles; previous: Tiles; smallSample: boolean; act: number; watch: number };
  queue: { status: Status; waiting: number; withRep: number; oldestWaitingAt: string | null; text: string };
  lost: { status: Status; funnel: FunnelStep[]; losses: Loss[]; text: string; action: string | null };
  lanes: { status: Status; lanes: LaneDemand[]; total: number; text: string; action: string | null };
  rates: {
    status: Status;
    deals: number;
    firstOffer: number;
    afterCounter: number;
    agreedVsPosted: number | null;
    previousAgreedVsPosted: number | null;
    headroomKept: number | null;
    failed: number;
    avgGap: number | null;
    text: string;
    action: string | null;
    calls: CallRef[];
  };
  guardrails: {
    status: Status;
    offers: number;
    overCeiling: number;
    bookings: number;
    unverifiedBookings: number;
    tmsChecked: number;
    outageCalls: number;
    text: string;
    action: string | null;
    calls: CallRef[];
  };
};

/** Below this many handled calls the page says to read the counts, not the percentages. */
const SMALL_SAMPLE = 20;
/** Evidence calls kept per card or loss. */
const EVIDENCE = 5;
const TOP_LANES = 5;
/** Agreed vs posted up this much on the week before is worth a look. */
const RATE_RISE = 0.02;
/** Keeping less than this share of the room up to the ceiling is worth a look. */
const LOW_HEADROOM = 0.5;

const LOSSES = new Map<string, { kind: LossKind; reason: string; action: string | null }>([
  ["no_match", { kind: "fixable", reason: "No load on the lane the carrier wanted", action: "Send the lanes below to the load team." }],
  ["negotiation_failed", { kind: "fixable", reason: "No deal on the rate", action: "See the rates card." }],
  ["carrier_declined", { kind: "fixable", reason: "The carrier chose not to book", action: "Read the calls for why." }],
  ["otp_failed", { kind: "fixable", reason: "The carrier couldn't confirm the code", action: "Check the carrier's contact on file." }],
  ["otp_unavailable", { kind: "fixable", reason: "The code couldn't be sent", action: "Check the carrier's contact on file." }],
  ["tms_unavailable", { kind: "fixable", reason: "The TMS was down during the call", action: "Raise it with the TMS vendor." }],
  ["booking_failed", { kind: "fixable", reason: "The TMS refused the booking", action: "Raise it with the TMS vendor." }],
  ["fmcsa_unavailable", { kind: "watch", reason: "FMCSA didn't answer", action: null }],
  ["caller_hung_up", { kind: "watch", reason: "The caller hung up", action: null }],
  // Ops switch maintenance on in Settings: a planned window, not a vendor fault.
  ["tms_maintenance", { kind: "watch", reason: "The TMS was in maintenance mode", action: "Plan maintenance outside the busiest hours." }],
  ["fmcsa_failed", { kind: "expected", reason: "Not eligible under FMCSA: Riley turned them away, as it should", action: null }],
  ["other", { kind: "expected", reason: "The call ended early", action: null }],
]);
const LOSS_ORDER = [...LOSSES.keys()];
const KIND_ORDER: Record<LossKind, number> = { fixable: 0, watch: 1, expected: 2 };

function plural(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

function lowerFirst(text: string): string {
  return text.charAt(0).toLowerCase() + text.slice(1);
}

function ref(call: CallRow): CallRef {
  return { callId: call.call_id, startedAt: call.started_at, carrier: call.carrier_name, outcome: call.outcome };
}

/** The week to show: the requested Monday, or by default the last complete week. Null for anything else. */
export function resolveWeek(now: Date, requested: string | null): BriefWeek | null {
  const current = chicagoWeekStart(chicagoDay(now));
  let start = addDays(current, -7);
  if (requested) {
    if (!isRealDay(requested) || chicagoWeekStart(requested) !== requested || requested > current) return null;
    start = requested;
  }
  return { start, end: addDays(start, 7), previous: addDays(start, -7), current, complete: start < current };
}

export function brief(input: BriefInput): Brief {
  const { week, envs } = input;
  // The chosen environments' calls with a readable start, oldest first (ties keep the input order).
  const calls = input.calls
    .flatMap((call, index) => {
      const started = parseTwinTime(call.started_at);
      if (!envs.includes(call.environment) || started === null) return [];
      return [{ call, index, at: started.getTime(), day: chicagoDay(started) }];
    })
    .sort((a, b) => a.at - b.at || a.index - b.index);
  const handled = calls.filter((entry) => entry.call.outcome !== null);
  const thisWeek = handled.filter((entry) => entry.day >= week.start && entry.day < week.end).map((entry) => entry.call);
  const weekBefore = handled.filter((entry) => entry.day >= week.previous && entry.day < week.start).map((entry) => entry.call);
  const ordered = calls.map((entry) => entry.call);

  // Searches and offers count only when their call is one of the chosen environments' calls.
  const known = new Set(ordered.map((call) => call.call_id));
  const searches = input.searches.filter((event) => known.has(event.call_id));
  const offers = input.offers.filter((row) => known.has(row.call_id));

  const weekTiles = tiles(thisWeek);
  const previousTiles = tiles(weekBefore);
  const queue = queueCard(input.openHandoffs);
  const maintenance = new Set(
    searches
      .filter((event) => event.type === "tms_unavailable" && event.detail?.reason === "maintenance")
      .map((event) => event.call_id)
  );
  const lost = lostCard(thisWeek, maintenance);
  const lanes = lanesCard(searches);
  const rates = ratesCard(thisWeek, weekTiles, previousTiles, offers);
  const guardrails = guardrailsCard(thisWeek, ordered, offers, searches);
  const statuses = [queue, lost, lanes, rates, guardrails].map((card) => card.status);

  return {
    week,
    envs,
    headline: {
      week: weekTiles,
      previous: previousTiles,
      smallSample: thisWeek.length < SMALL_SAMPLE,
      act: statuses.filter((status) => status === "act").length,
      watch: statuses.filter((status) => status === "watch").length,
    },
    queue,
    lost,
    lanes,
    rates,
    guardrails,
  };
}

function queueCard(handoffs: HandoffRow[]): Brief["queue"] {
  const waiting = handoffs.filter((row) => row.status === "waiting");
  const withRep = handoffs.filter((row) => row.status === "accepted").length;
  if (waiting.length) {
    const oldest = waiting
      .map((row) => ({ row, at: parseTwinTime(row.created_at)?.getTime() ?? Number.POSITIVE_INFINITY }))
      .sort((a, b) => a.at - b.at)[0].row.created_at;
    const rep = withRep ? `, ${withRep} with a rep` : "";
    return {
      status: "act",
      waiting: waiting.length,
      withRep,
      oldestWaitingAt: oldest,
      text: `${plural(waiting.length, "handoff")} waiting for a rep${rep}.`,
    };
  }
  if (withRep) {
    return { status: "watch", waiting: 0, withRep, oldestWaitingAt: null, text: `${plural(withRep, "handoff")} with a rep, none waiting.` };
  }
  return { status: "good", waiting: 0, withRep: 0, oldestWaitingAt: null, text: "Nothing is waiting for a rep." };
}

function lossOrder(outcome: string): number {
  const index = LOSS_ORDER.indexOf(outcome);
  return index < 0 ? LOSS_ORDER.length : index;
}

function lostCard(calls: CallRow[], maintenance: Set<string>): Brief["lost"] {
  const groups = new Map<string, CallRow[]>();
  for (const call of calls) {
    if (isBooked(call)) continue;
    const outcome = call.outcome as string;
    const key = outcome === "tms_unavailable" && maintenance.has(call.call_id) ? "tms_maintenance" : outcome;
    groups.set(key, [...(groups.get(key) ?? []), call]);
  }
  const losses: Loss[] = [...groups.entries()]
    .map(([key, rows]) => {
      const known = LOSSES.get(key) ?? { kind: "watch" as const, reason: label(key), action: null };
      const outcome = key === "tms_maintenance" ? "tms_unavailable" : key;
      return { key, outcome, ...known, count: rows.length, calls: rows.slice(0, EVIDENCE).map(ref) };
    })
    .sort(
      (a, b) =>
        KIND_ORDER[a.kind] - KIND_ORDER[b.kind] ||
        b.count - a.count ||
        lossOrder(a.key) - lossOrder(b.key) ||
        a.key.localeCompare(b.key)
    );

  const notBooked = losses.reduce((sum, loss) => sum + loss.count, 0);
  const fixables = losses.filter((loss) => loss.kind === "fixable");
  const fixable = fixables[0];
  const watch = losses.find((loss) => loss.kind === "watch");
  const status: Status = fixable ? "act" : watch ? "watch" : "good";
  const ofAll = `${notBooked} of ${plural(calls.length, "call")} didn't book`;
  const tied = fixable !== undefined && fixables[1]?.count === fixable.count;
  let text: string;
  if (calls.length === 0) text = "No calls this week.";
  else if (notBooked === 0) text = calls.length === 1 ? "The one call booked." : `All ${calls.length} calls booked.`;
  else if (tied) {
    // A tie has no biggest reason: say how many losses were fixable instead.
    const count = fixables.reduce((sum, loss) => sum + loss.count, 0);
    text = `${ofAll}: ${count} for reasons you can fix, spread across ${fixables.length} reasons.`;
  } else if (fixable) text = `${ofAll}. Biggest fixable reason: ${lowerFirst(fixable.reason)} (${fixable.count}).`;
  else if (watch) text = `${ofAll}. Watch: ${lowerFirst(watch.reason)} (${watch.count}).`;
  else text = `${ofAll}, none for a reason you can fix.`;
  const action = tied
    ? "Start with the fixable reasons above: each has its own action."
    : (fixable?.action ?? watch?.action ?? null);
  return { status, funnel: funnel(calls), losses, text, action };
}

function lanesCard(searches: EventRow[]): Brief["lanes"] {
  const lanes = laneDemand(searches);
  if (lanes.length === 0) {
    return { status: "good", lanes: [], total: 0, text: "Every lane a carrier asked for had a load.", action: null };
  }
  // A search that hit a TMS outage says nothing about the board: only no_match lanes are sourcing gaps.
  const noLoad = lanes.some((lane) => lane.reason === "no_match");
  const tmsDown = lanes.some((lane) => lane.reason === "tms_unavailable");
  let action = "Send these lanes to the load team: carriers asked, and the board had nothing.";
  if (noLoad && tmsDown) {
    action = "Send the lanes with no load to the load team. The others couldn't be searched while the TMS was down.";
  } else if (!noLoad) {
    action = "No sourcing gap: the TMS was down when carriers asked.";
  }
  return {
    status: noLoad ? "act" : "watch",
    lanes: lanes.slice(0, TOP_LANES),
    total: lanes.length,
    text: `Carriers asked for ${plural(lanes.length, "lane")} we couldn't fill.`,
    action,
  };
}

/** Carrier's last ask minus our final offer, for a failed negotiation's last offer that has both. */
function finalGap(callId: string, offers: OfferRow[]): number | null {
  const last = offers
    .filter((row) => row.call_id === callId && num(row.carrier_ask) !== null && num(row.our_offer) !== null)
    .sort(
      (a, b) =>
        (num(b.round) ?? 0) - (num(a.round) ?? 0) ||
        (parseTwinTime(b.ts)?.getTime() ?? 0) - (parseTwinTime(a.ts)?.getTime() ?? 0)
    )[0];
  return last ? (num(last.carrier_ask) as number) - (num(last.our_offer) as number) : null;
}

function ratesCard(thisWeek: CallRow[], week: Tiles, previous: Tiles, offers: OfferRow[]): Brief["rates"] {
  const deals = thisWeek.filter(isBooked);
  const firstOffer = deals.filter((call) => (num(call.counter_rounds) ?? 0) === 0).length;
  const failedCalls = thisWeek.filter((call) => call.outcome === "negotiation_failed");
  const gaps = failedCalls.map((call) => finalGap(call.call_id, offers)).filter((gap): gap is number => gap !== null);
  const avgGap = gaps.length ? gaps.reduce((sum, gap) => sum + gap, 0) / gaps.length : null;
  const failed = failedCalls.length;
  const { agreedVsPosted, headroomKept } = week;
  const previousAgreedVsPosted = previous.agreedVsPosted;
  const card = {
    deals: deals.length,
    firstOffer,
    afterCounter: deals.length - firstOffer,
    agreedVsPosted,
    previousAgreedVsPosted,
    headroomKept,
    failed,
    avgGap,
    calls: thisWeek
      .filter((call) => isBooked(call) || call.outcome === "negotiation_failed")
      .slice(0, EVIDENCE)
      .map(ref),
  };

  if (failed >= 2) {
    const gap = avgGap === null ? "" : ` At our final offer they were ${money(avgGap)} apart on average.`;
    return {
      ...card,
      status: "act",
      text: `${failed} carriers walked away over the rate.${gap}`,
      action: "If that gap is small, raise the last round's share in Settings.",
    };
  }
  if (agreedVsPosted !== null && previousAgreedVsPosted !== null && agreedVsPosted - previousAgreedVsPosted >= RATE_RISE - 1e-9) {
    return {
      ...card,
      status: "watch",
      text: `We paid ${pct(agreedVsPosted)} over posted on average, up from ${pct(previousAgreedVsPosted)} the week before.`,
      action: "Read the deals to see why.",
    };
  }
  if (headroomKept !== null && headroomKept < LOW_HEADROOM) {
    return {
      ...card,
      status: "watch",
      text: `We kept ${pct(headroomKept)} of the room up to the ceiling.`,
      action: "If that keeps up, lower the round shares in Settings.",
    };
  }
  if (failed === 1) {
    const gap = avgGap === null ? "" : `, ${money(avgGap)} apart at our final offer`;
    return { ...card, status: "watch", text: `1 carrier walked away over the rate${gap}.`, action: "Read the call." };
  }
  if (deals.length === 0) return { ...card, status: "good", text: "No deals this week.", action: null };
  const over = agreedVsPosted === null ? "" : `, ${pct(agreedVsPosted)} over posted on average`;
  return { ...card, status: "good", text: `${plural(deals.length, "deal")}${over}.`, action: null };
}

function guardrailsCard(thisWeek: CallRow[], ordered: CallRow[], offers: OfferRow[], searches: EventRow[]): Brief["guardrails"] {
  const overCeiling = offers.filter((row) => {
    const ours = num(row.our_offer);
    const ceiling = num(row.ceiling_rate);
    return ours !== null && ceiling !== null && ours > ceiling;
  });
  const bookings = thisWeek.filter(isBooked);
  const unverified = bookings.filter((call) => call.otp_status !== "verified");
  const checked = bookings.filter((call) => call.booking_status === "reserved_pending");
  const outages = outageCallIds(thisWeek, searches);

  const breaches: string[] = [];
  if (overCeiling.length) breaches.push(`${plural(overCeiling.length, "offer")} went over the ceiling.`);
  if (unverified.length) breaches.push(`${plural(unverified.length, "booking")} had no verified carrier.`);
  const faults: string[] = [];
  if (checked.length) faults.push(`${checked.length} of ${plural(bookings.length, "booking")} needed a TMS check after a fault.`);
  if (outages.size) faults.push(`${plural(outages.size, "call")} hit a TMS outage.`);

  const counts = {
    offers: offers.length,
    overCeiling: overCeiling.length,
    bookings: bookings.length,
    unverifiedBookings: unverified.length,
    tmsChecked: checked.length,
    outageCalls: outages.size,
  };
  if (breaches.length === 0 && faults.length === 0) {
    return {
      ...counts,
      status: "good",
      text: "Every guardrail held: no offer over the ceiling, no booking without a verified carrier, no TMS fault reached a carrier.",
      action: null,
      calls: [],
    };
  }
  const flagged = new Set([
    ...unverified.map((call) => call.call_id),
    ...overCeiling.map((row) => row.call_id),
    ...checked.map((call) => call.call_id),
    ...outages,
  ]);
  return {
    ...counts,
    status: "act",
    text: [...breaches, ...faults].join(" "),
    action: breaches.length ? "Open these calls now." : "Raise it with the TMS vendor.",
    calls: ordered.filter((call) => flagged.has(call.call_id)).slice(0, EVIDENCE).map(ref),
  };
}
