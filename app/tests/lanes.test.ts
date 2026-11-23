import { expect, it } from "vitest";
import { laneDemand } from "@/lib/desk/lanes";
import type { EventRow } from "@/lib/desk/types";

function event(ts: string, type: string, detail: Record<string, unknown>): EventRow {
  return { event_id: ts, call_id: `run-${ts}`, ts, type, actor: "system", load_id: null, amount: null, detail };
}

const CHICAGO_DALLAS_REEFER = {
  origin_city: "Chicago",
  origin_state: "IL",
  destination_city: "Dallas",
  destination_state: "TX",
  equipment: "REEFER",
  pickup_date: null,
};

it("groups unmet searches by lane, equipment and reason, busiest first", () => {
  const rows = laneDemand([
    event("2026-11-20T15:00:00.000Z", "no_match", CHICAGO_DALLAS_REEFER),
    event("2026-11-20T16:00:00.000Z", "tms_unavailable", {
      reason: "maintenance",
      origin_city: "Richmond",
      origin_state: "VA",
      destination_city: null,
      destination_state: null,
      equipment: "DRY_VAN",
      pickup_date: null,
    }),
    event("2026-11-20T17:00:00.000Z", "no_match", CHICAGO_DALLAS_REEFER),
    event("2026-11-20T18:00:00.000Z", "loads_offered", { load_ids: ["LD1"] }),
  ]);
  expect(rows).toEqual([
    {
      origin: "Chicago, IL",
      destination: "Dallas, TX",
      equipment: "REEFER",
      searches: 2,
      last: "2026-11-20T17:00:00.000Z",
      reason: "no_match",
    },
    {
      origin: "Richmond, VA",
      destination: null,
      equipment: "DRY_VAN",
      searches: 1,
      last: "2026-11-20T16:00:00.000Z",
      reason: "tms_unavailable",
    },
  ]);
});

it("uses the state alone when the caller gave no city", () => {
  const [row] = laneDemand([event("2026-11-20T15:00:00.000Z", "no_match", { origin_state: "OH", equipment: "FLATBED" })]);
  expect(row.origin).toBe("OH");
});
