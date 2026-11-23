import { NextRequest, NextResponse } from "next/server";

import { parseEnvs } from "@/lib/desk/envs";
import { BadRequest, guarded } from "@/lib/desk/route";
import { chicagoMidnight, nextDay } from "@/lib/desk/time";
import { type Params, twinSelect } from "@/lib/desk/twin";
import type { CallRow } from "@/lib/desk/types";

export const dynamic = "force-dynamic";

const OUTCOME = /^[a-z_]{1,40}$/;
const MC = /^\d{1,8}$/;
const DAY = /^\d{4}-\d{2}-\d{2}$/;

/** YYYY-MM-DD and a real calendar day (2026-02-30 doesn't roll over into March). */
function isRealDay(day: string): boolean {
  if (!DAY.test(day)) return false;
  const [year, month, date] = day.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, date)).toISOString().slice(0, 10) === day;
}

/** Calls for the Calls page: only these filters are read (outcome, mc, from, to, env); everything else is ignored. */
export async function GET(request: NextRequest) {
  return guarded(async () => {
    const query = request.nextUrl.searchParams;
    const params: Params = { environment: `in.(${parseEnvs(query.getAll("env")).join(",")})` };

    const outcome = query.get("outcome");
    if (outcome) {
      if (!OUTCOME.test(outcome)) throw new BadRequest("unknown outcome");
      params.outcome = `eq.${outcome}`;
    }
    const mc = query.get("mc");
    if (mc) {
      if (!MC.test(mc)) throw new BadRequest("MC numbers are 1 to 8 digits");
      params.mc_number = `eq.${mc}`;
    }
    const range: string[] = [];
    for (const [name, bound] of [["from", "gte"], ["to", "lt"]] as const) {
      const day = query.get(name);
      if (!day) continue;
      if (!isRealDay(day)) throw new BadRequest(`${name} must be a date (YYYY-MM-DD)`);
      // "to" includes the whole day: the range ends where the next Chicago day starts.
      range.push(`${bound}.${chicagoMidnight(name === "to" ? nextDay(day) : day).toISOString()}`);
    }
    if (range.length) params.started_at = range;

    // One more than the page shows, so the page can say when there are more.
    const calls = await twinSelect<CallRow>("calls", { ...params, order: "started_at.desc", limit: "201" });
    return NextResponse.json({ calls: calls.slice(0, 200), truncated: calls.length > 200 });
  });
}
