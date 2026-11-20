import { NextRequest, NextResponse } from "next/server";

import { getHealth } from "@/lib/desk/carrier-api";
import { parseEnvs } from "@/lib/desk/envs";
import { overview } from "@/lib/desk/kpis";
import { Unauthorized, requireUser, unauthorized } from "@/lib/desk/session";
import { TwinRejected, TwinUnavailable, twinSelect } from "@/lib/desk/twin";
import type { CallRow, TmsHealthRow } from "@/lib/desk/types";

export const dynamic = "force-dynamic";

const DAY_MS = 86_400_000;

export async function GET(request: NextRequest) {
  try {
    await requireUser();
  } catch (error) {
    if (error instanceof Unauthorized) return unauthorized();
    throw error;
  }

  const envs = parseEnvs(request.nextUrl.searchParams.getAll("env"));
  const now = new Date();
  // Nine days back covers the 7 Chicago days with room for time zones; overview() picks the exact days.
  const since = new Date(now.getTime() - 9 * DAY_MS).toISOString();

  let calls: CallRow[];
  let health: TmsHealthRow[];
  try {
    [calls, health] = await Promise.all([
      twinSelect<CallRow>("calls", {
        environment: `in.(${envs.join(",")})`,
        started_at: `gte.${since}`,
        order: "started_at.desc",
        limit: "1000",
      }),
      twinSelect<TmsHealthRow>("tms_health", { order: "ts.desc", limit: "60" }),
    ]);
  } catch (error) {
    if (error instanceof TwinUnavailable || error instanceof TwinRejected) {
      console.error("overview: Twin", error.message);
      return NextResponse.json({ error: "data unavailable" }, { status: 503 });
    }
    throw error;
  }

  // The API's own view of the TMS (circuit, maintenance). If the API is down, the tile stays empty.
  const api = await getHealth()
    .then((health) => ({
      circuit: health.tms.circuit,
      maintenance: health.tms.forced_reason,
      boardSize: health.tms.board_size,
      boardAgeS: health.tms.board_age_s,
    }))
    .catch(() => null);

  return NextResponse.json({ ...overview(calls, health, now, envs), envs, api, generatedAt: now.toISOString() });
}
