import { NextRequest, NextResponse } from "next/server";

import { brief, resolveWeek } from "@/lib/desk/brief";
import { parseEnvs } from "@/lib/desk/envs";
import { BadRequest, guarded } from "@/lib/desk/route";
import { chicagoMidnight } from "@/lib/desk/time";
import { twinSelectAll } from "@/lib/desk/twin";
import type { CallRow, Env, EventRow, HandoffRow, OfferRow } from "@/lib/desk/types";

export const dynamic = "force-dynamic";

/**
 * The Monday brief: one Chicago week (?week=its Monday; by default the last complete week) against the
 * week before, in the chosen environments. Reads only; brief() keeps every ceiling on the server.
 */
export async function GET(request: NextRequest) {
  return guarded(async () => {
    const query = request.nextUrl.searchParams;
    const envs = parseEnvs(query.getAll("env"));
    const now = new Date();
    const week = resolveWeek(now, query.get("week"));
    if (!week) throw new BadRequest("week must be a Monday (YYYY-MM-DD), no later than this week");

    const from = chicagoMidnight(week.previous).toISOString();
    const weekFrom = chicagoMidnight(week.start).toISOString();
    const to = chicagoMidnight(week.end).toISOString();
    const [calls, searches, offers, open] = await Promise.all([
      twinSelectAll<CallRow>("calls", {
        environment: `in.(${envs.join(",")})`,
        started_at: [`gte.${from}`, `lt.${to}`],
        order: "started_at.desc,call_id.asc",
      }),
      twinSelectAll<EventRow>("call_events", {
        type: "in.(no_match,tms_unavailable)",
        ts: [`gte.${weekFrom}`, `lt.${to}`],
        order: "ts.desc,event_id.asc",
      }),
      twinSelectAll<OfferRow>("offers", { ts: [`gte.${weekFrom}`, `lt.${to}`], order: "ts.asc,offer_id.asc" }),
      twinSelectAll<HandoffRow>("handoffs", { status: "in.(waiting,accepted)", order: "created_at.asc,handoff_id.asc" }),
    ]);

    // The queue's rule: an open handoff follows its call's environment, and one with no call on record counts as production.
    const callIds = [...new Set(open.map((row) => row.call_id).filter((id): id is string => Boolean(id)))];
    const environments = callIds.length
      ? await twinSelectAll<{ call_id: string; environment: Env }>("calls", {
          call_id: `in.(${callIds.join(",")})`,
          select: "call_id,environment",
          order: "call_id.asc",
        })
      : [];
    const environmentOf = new Map(environments.map((call) => [call.call_id, call.environment]));
    const openHandoffs = open.filter((row) => envs.includes(environmentOf.get(row.call_id ?? "") ?? "production"));

    return NextResponse.json({
      ...brief({ week, envs, calls, searches, offers, openHandoffs }),
      generatedAt: now.toISOString(),
    });
  });
}
