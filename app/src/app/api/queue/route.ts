import { NextRequest, NextResponse } from "next/server";

import { parseEnvs } from "@/lib/desk/envs";
import { queueOrder } from "@/lib/desk/queue";
import { guarded } from "@/lib/desk/route";
import { twinSelect } from "@/lib/desk/twin";
import type { Env, HandoffRow } from "@/lib/desk/types";

export const dynamic = "force-dynamic";

/** Open handoffs (waiting or accepted) whose call is in the chosen environments. */
export async function GET(request: NextRequest) {
  return guarded(async () => {
    const envs = parseEnvs(request.nextUrl.searchParams.getAll("env"));
    const open = await twinSelect<HandoffRow>("handoffs", {
      status: "in.(waiting,accepted)",
      order: "created_at.asc",
      limit: "200",
    });
    const callIds = [...new Set(open.map((row) => row.call_id).filter((id): id is string => Boolean(id)))];
    const calls = callIds.length
      ? await twinSelect<{ call_id: string; environment: Env }>("calls", {
          call_id: `in.(${callIds.join(",")})`,
          select: "call_id,environment",
          limit: "1000",
        })
      : [];
    const environmentOf = new Map(calls.map((call) => [call.call_id, call.environment]));
    // A handoff with no call on record counts as production: it still needs a rep.
    const shown = open.filter((row) => envs.includes(environmentOf.get(row.call_id ?? "") ?? "production"));
    return NextResponse.json({ handoffs: queueOrder(shown) });
  });
}
