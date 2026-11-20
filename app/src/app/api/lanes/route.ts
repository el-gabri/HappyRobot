import { NextRequest, NextResponse } from "next/server";

import { parseEnvs } from "@/lib/desk/envs";
import { laneDemand } from "@/lib/desk/lanes";
import { guarded } from "@/lib/desk/route";
import { twinSelect } from "@/lib/desk/twin";
import type { Env, EventRow } from "@/lib/desk/types";

export const dynamic = "force-dynamic";

const WINDOW_DAYS = 30;
const DAY_MS = 86_400_000;

/** Unmet lane demand over the last 30 days, from calls in the chosen environments. */
export async function GET(request: NextRequest) {
  return guarded(async () => {
    const envs = parseEnvs(request.nextUrl.searchParams.getAll("env"));
    const since = new Date(Date.now() - WINDOW_DAYS * DAY_MS).toISOString();
    const events = await twinSelect<EventRow>("call_events", {
      type: "in.(no_match,tms_unavailable)",
      ts: `gte.${since}`,
      order: "ts.desc",
      limit: "1000",
    });
    const callIds = [...new Set(events.map((event) => event.call_id))];
    const calls = callIds.length
      ? await twinSelect<{ call_id: string; environment: Env }>("calls", {
          call_id: `in.(${callIds.join(",")})`,
          select: "call_id,environment",
          limit: "1000",
        })
      : [];
    const environmentOf = new Map(calls.map((call) => [call.call_id, call.environment]));
    // Same rule as the queue: an event whose call isn't on record counts as production.
    const shown = events.filter((event) => envs.includes(environmentOf.get(event.call_id) ?? "production"));
    return NextResponse.json({ lanes: laneDemand(shown), envs, days: WINDOW_DAYS });
  });
}
