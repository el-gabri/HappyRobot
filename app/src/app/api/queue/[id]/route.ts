import { NextRequest, NextResponse } from "next/server";

import { audit, callEvent } from "@/lib/desk/audit";
import { QUEUE_ACTIONS, type QueueAction, transition } from "@/lib/desk/queue";
import { BadRequest, Conflict, guarded } from "@/lib/desk/route";
import { twinSelect, twinUpdate } from "@/lib/desk/twin";
import type { HandoffRow } from "@/lib/desk/types";

export const dynamic = "force-dynamic";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const EVENT: Record<QueueAction, string> = {
  accept: "handoff_accepted",
  confirm: "handoff_confirmed",
  release: "handoff_released",
};

/** Accept, confirm or release one handoff. The update only applies if the handoff is still where the page saw it. */
export async function POST(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  return guarded(async (user) => {
    const { id } = await params;
    if (!UUID.test(id)) throw new BadRequest("not a handoff id");
    const body = (await request.json().catch(() => null)) as { action?: string; reason?: string } | null;
    const action = body?.action as QueueAction;
    if (!QUEUE_ACTIONS.includes(action)) throw new BadRequest("action must be accept, confirm or release");
    const reason = (body?.reason ?? "").trim().slice(0, 300);
    if (action === "release" && !reason) throw new BadRequest("a release needs a reason");

    const [handoff] = await twinSelect<HandoffRow>("handoffs", { handoff_id: `eq.${id}`, limit: "1" });
    if (!handoff) return NextResponse.json({ error: "handoff not found" }, { status: 404 });
    const next = transition(handoff.status, action);
    if (!next) throw new Conflict(`This handoff is already ${handoff.status}.`);

    const now = new Date();
    const patch: Record<string, unknown> = { status: next };
    if (action === "accept") Object.assign(patch, { accepted_at: now, rep_name: user.name });
    if (action === "confirm") Object.assign(patch, { completed_at: now }, handoff.rep_name ? {} : { rep_name: user.name });
    if (action === "release") {
      Object.assign(patch, { completed_at: now, notes: `${handoff.notes ? `${handoff.notes} · ` : ""}Released: ${reason}` });
    }

    const changed = await twinUpdate("handoffs", { handoff_id: `eq.${id}`, status: `eq.${handoff.status}` }, patch);
    if (changed === 0) throw new Conflict("Someone else just changed this handoff. Refresh and try again.");

    if (action === "confirm" && handoff.kind === "booking_confirmation" && handoff.booking_ref) {
      await twinUpdate(
        "bookings",
        { booking_ref: `eq.${handoff.booking_ref}` },
        { confirmed_at: now, confirmed_by: user.email }
      );
    }
    const detail = { handoff_id: id, kind: handoff.kind, ...(reason ? { reason } : {}) };
    if (handoff.call_id) await callEvent(handoff.call_id, EVENT[action], user.email, detail);
    await audit(user.email, `handoff.${action}`, id, { ...detail, call_id: handoff.call_id });

    return NextResponse.json({ handoff: { ...handoff, ...patch } });
  });
}
