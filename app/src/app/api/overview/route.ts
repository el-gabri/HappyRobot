import { NextRequest, NextResponse } from "next/server";

import { getHealth, tmsState } from "@/lib/desk/carrier-api";
import { parseEnvs } from "@/lib/desk/envs";
import { overview } from "@/lib/desk/kpis";
import { guarded } from "@/lib/desk/route";
import { twinSelect, twinSelectAll } from "@/lib/desk/twin";
import type { CallRow, EventRow, TmsHealthRow } from "@/lib/desk/types";

export const dynamic = "force-dynamic";

const DAY_MS = 86_400_000;

export async function GET(request: NextRequest) {
  return guarded(async () => {
    const envs = parseEnvs(request.nextUrl.searchParams.getAll("env"));
    const now = new Date();
    // Nine days back covers the 7 Chicago days with room for time zones; overview() picks the exact days.
    const since = new Date(now.getTime() - 9 * DAY_MS).toISOString();

    const [calls, health, outages] = await Promise.all([
      twinSelectAll<CallRow>("calls", {
        environment: `in.(${envs.join(",")})`,
        started_at: `gte.${since}`,
        order: "started_at.desc",
      }),
      twinSelect<TmsHealthRow>("tms_health", { order: "ts.desc", limit: "60" }),
      // Outages that reached a caller, for the TMS tile (overview() leaves maintenance mode out).
      twinSelectAll<EventRow>("call_events", { type: "eq.tms_unavailable", ts: `gte.${since}`, order: "ts.desc" }),
    ]);

    // The API's own view of the TMS (circuit, maintenance). If the API is down, the tile stays empty.
    const api = await getHealth()
      .then(tmsState)
      .catch(() => null);

    return NextResponse.json({ ...overview(calls, health, now, envs, outages), envs, api, generatedAt: now.toISOString() });
  });
}
