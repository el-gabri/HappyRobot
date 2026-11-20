// A call's audit trail (spec §15 "Calls"): its events in time order, with each negotiation step's
// amounts and the AI summary last. Pure: rows in, items out.

import { label } from "@/lib/desk/format";
import { parseTwinTime } from "@/lib/desk/time";
import type { EventRow, OfferRow, SummaryRow } from "@/lib/desk/types";

export type TimelineItem = {
  at: string;
  kind: string;
  title: string;
  detail?: string;
  amounts?: { ask: number | null; offer: number | null };
  by?: string;
};

const text = (value: unknown) => (value === null || value === undefined ? "" : String(value));
const numberOrNull = (value: unknown) => (value === null || value === undefined || value === "" ? null : Number(value));

function lane(detail: Record<string, unknown>): string {
  const origin = [detail.origin_city, detail.origin_state].filter(Boolean).join(", ");
  const destination = [detail.destination_city, detail.destination_state].filter(Boolean).join(", ");
  return `${origin || "?"} → ${destination || "anywhere"}${detail.equipment ? ` · ${label(text(detail.equipment))}` : ""}`;
}

function describe(event: EventRow, offers: OfferRow[]): TimelineItem {
  const detail = event.detail ?? {};
  const item: TimelineItem = { at: event.ts, kind: event.type, title: label(event.type) };
  if (typeof detail.by === "string") item.by = detail.by;
  switch (event.type) {
    case "carrier_verified":
      item.title = `Carrier verified · MC ${text(detail.mc_number)}`;
      break;
    case "otp_sent":
      item.title = `Code sent by ${text(detail.channel)} to ${text(detail.masked)}`;
      break;
    case "otp_verified":
      item.title = "Code accepted";
      break;
    case "loads_offered":
      item.title = `Offered ${(detail.load_ids as string[] | undefined)?.join(", ") ?? "loads"}`;
      if (detail.degraded) item.detail = "From the cached board (TMS degraded)";
      break;
    case "no_match":
      item.title = "No matching load";
      item.detail = lane(detail);
      break;
    case "tms_unavailable":
      item.title = `Load board unavailable${detail.reason ? ` (${text(detail.reason)})` : ""}`;
      item.detail = lane(detail);
      break;
    case "rate_decision": {
      // Pair the event with its offers row (same round and decision) for our side of the number.
      const index = offers.findIndex(
        (offer) => numberOrNull(offer.round) === numberOrNull(detail.round) && offer.decision === detail.decision
      );
      const offer = index >= 0 ? offers.splice(index, 1)[0] : null;
      item.title = `Round ${text(detail.round)}: ${label(text(detail.decision))}`;
      item.amounts = {
        ask: numberOrNull(detail.carrier_ask ?? offer?.carrier_ask),
        offer: numberOrNull(offer?.our_offer),
      };
      break;
    }
    case "booked":
      item.title = `Booked (${label(text(detail.booking_status))})`;
      break;
    case "handed_off":
    case "handed_off_after_call":
      item.title = `Handed off to ${text(detail.rep_name) || "a senior rep"}`;
      break;
    case "call_completed":
      item.title = "Call ended";
      if (detail.duration_s !== undefined && detail.duration_s !== null) item.detail = `${text(detail.duration_s)} s`;
      break;
  }
  return item;
}

const time = (timestamp: string | null) => parseTwinTime(timestamp)?.getTime() ?? 0;

export function timeline(events: EventRow[], offers: OfferRow[], summary: SummaryRow | null): TimelineItem[] {
  const unpaired = [...offers].sort((a, b) => time(a.ts) - time(b.ts));
  const items = [...events].sort((a, b) => time(a.ts) - time(b.ts)).map((event) => describe(event, unpaired));
  if (summary?.summary) {
    items.push({
      at: summary.completed_at ?? items.at(-1)?.at ?? "",
      kind: "summary",
      title: "AI summary",
      detail: summary.summary,
    });
  }
  return items;
}
