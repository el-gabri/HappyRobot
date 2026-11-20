import { NextRequest, NextResponse } from "next/server";

import { audit } from "@/lib/desk/audit";
import { getHealth, setMaintenance, tmsState } from "@/lib/desk/carrier-api";
import { BadRequest, guarded } from "@/lib/desk/route";

export const dynamic = "force-dynamic";

/** The API keeps the first 120 characters of a maintenance reason. */
const REASON_MAX = 120;

/** The TMS as the Carrier Sales API sees it now: circuit, maintenance reason, board size and age. */
export async function GET(_request: NextRequest) {
  return guarded(async () => NextResponse.json(tmsState(await getHealth())));
}

/** Switch TMS maintenance on (a reason is required) or off, through the API's admin route. */
export async function POST(request: NextRequest) {
  return guarded(async (user) => {
    const body = (await request.json().catch(() => null)) as { enabled?: unknown; reason?: unknown } | null;
    const enabled = body?.enabled;
    if (typeof enabled !== "boolean") throw new BadRequest("enabled must be true or false");
    const reason = typeof body?.reason === "string" ? body.reason.trim().slice(0, REASON_MAX) : "";
    if (enabled && !reason) throw new BadRequest("switching maintenance on needs a reason");
    // The audit row goes in first: the switch has no Twin row of its own, so if a later step fails,
    // who asked for it is still on record (and if Twin is down, nothing is switched).
    await audit(user.email, enabled ? "tms.maintenance_on" : "tms.maintenance_off", "tms", enabled ? { reason } : {});
    const health = await setMaintenance(enabled, reason);
    return NextResponse.json(tmsState(health));
  });
}
