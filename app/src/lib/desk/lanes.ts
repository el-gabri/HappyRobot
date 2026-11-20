// Unmet lane demand: the searches Riley couldn't fill, from no_match and tms_unavailable call events.
// The API writes each search's lane into the event's detail (origin/destination city and state, equipment).

import { parseTwinTime } from "@/lib/desk/time";
import type { EventRow } from "@/lib/desk/types";

export type UnmetReason = "no_match" | "tms_unavailable";

export type LaneDemand = {
  origin: string;
  destination: string | null;
  equipment: string;
  searches: number;
  last: string;
  reason: UnmetReason;
};

const REASONS: readonly string[] = ["no_match", "tms_unavailable"] satisfies UnmetReason[];

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

/** "City, ST" when the caller gave both, otherwise whichever they gave (the API's lane format). */
function place(city: unknown, state: unknown): string | null {
  const [cityText, stateText] = [text(city), text(state)];
  if (cityText && stateText) return `${cityText}, ${stateText}`;
  return stateText ?? cityText;
}

/** Searches grouped by lane, equipment and why they went unmet: busiest first, then most recent. */
export function laneDemand(events: EventRow[]): LaneDemand[] {
  const groups = new Map<string, { row: LaneDemand; lastAt: number }>();
  for (const event of events) {
    if (!REASONS.includes(event.type)) continue;
    const detail = event.detail ?? {};
    const origin = place(detail.origin_city, detail.origin_state);
    // The API always records the origin state of a search; an event without one isn't a lane search.
    if (!origin) continue;
    const destination = place(detail.destination_city, detail.destination_state);
    const equipment = text(detail.equipment) ?? "any";
    const reason = event.type as UnmetReason;
    const at = parseTwinTime(event.ts)?.getTime() ?? 0;
    const key = [origin, destination ?? "", equipment, reason].join("|");
    const group = groups.get(key);
    if (!group) {
      groups.set(key, { row: { origin, destination, equipment, searches: 1, last: event.ts, reason }, lastAt: at });
      continue;
    }
    group.row.searches += 1;
    if (at > group.lastAt) {
      group.row.last = event.ts;
      group.lastAt = at;
    }
  }
  return [...groups.values()]
    .sort((a, b) => b.row.searches - a.row.searches || b.lastAt - a.lastAt || a.row.origin.localeCompare(b.row.origin))
    .map((group) => group.row);
}
