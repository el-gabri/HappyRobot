import { NextRequest, NextResponse } from "next/server";

import { audit, callEvent } from "@/lib/desk/audit";
import { QUEUE_ACTIONS, type QueueAction, transition } from "@/lib/desk/queue";
import { BadRequest, Conflict, guarded } from "@/lib/desk/route";
import { twinSelect, twinUpdate } from "@/lib/desk/twin";
import type { HandoffRow, HandoffStatus } from "@/lib/desk/types";

export const dynamic = "force-dynamic";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const STATUSES: readonly string[] = ["waiting", "accepted", "completed", "cancelled"] satisfies HandoffStatus[];
const EVENT: Record<QueueAction, string> = {
  accept: "handoff_accepted",
  confirm: "handoff_confirmed",
  release: "handoff_released",
};

const withNote = (notes: string | null, note: string) => (notes ? `${notes} · ${note}` : note);

/**
 * Accept, confirm or release one handoff. The page sends the status it showed (`from`): if Twin has moved
 * on since, the answer is 409 and nothing is written. Each change records who made it on the handoff row
 * itself (rep_name, or a note), so it stays on record even if a later write fails: Twin's REST API has no
 * way to make writes to several tables all-or-nothing.
 */
export async function POST(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  return guarded(async (user) => {
    const { id } = await params;
    if (!UUID.test(id)) throw new BadRequest("not a handoff id");
    const body = (await request.json().catch(() => null)) as { action?: unknown; reason?: unknown; from?: unknown } | null;
    const action = body?.action as QueueAction;
    if (!QUEUE_ACTIONS.includes(action)) throw new BadRequest("action must be accept, confirm or release");
    if (typeof body?.from !== "string" || !STATUSES.includes(body.from)) {
      throw new BadRequest("send the status the page showed (from)");
    }
    const from = body.from as HandoffStatus;
    const reason = typeof body.reason === "string" ? body.reason.trim().slice(0, 300) : "";
    if (action === "release" && !reason) throw new BadRequest("a release needs a reason");

    const [handoff] = await twinSelect<HandoffRow>("handoffs", { handoff_id: `eq.${id}`, limit: "1" });
    if (!handoff) return NextResponse.json({ error: "handoff not found" }, { status: 404 });
    if (handoff.status !== from) {
      throw new Conflict(`This handoff changed since your page loaded: it is now ${handoff.status}. Refresh and try again.`);
    }
    const next = transition(from, action);
    if (!next) throw new Conflict(`This handoff is already ${handoff.status}.`);

    const now = new Date();
    const patch: Record<string, unknown> = { status: next };
    if (action === "accept") Object.assign(patch, { accepted_at: now, rep_name: user.name });
    if (action === "confirm") {
      Object.assign(patch, { completed_at: now }, handoff.rep_name ? {} : { rep_name: user.name });
      patch.notes = withNote(handoff.notes, `Confirmed by ${user.email}`);
    }
    if (action === "release") {
      Object.assign(patch, { completed_at: now, notes: withNote(handoff.notes, `Released by ${user.email}: ${reason}`) });
    }

    // The booking stamp goes first and only fills an empty confirmed_by, so a confirm that fails after it
    // can simply be retried, and a rep who loses a race to confirm can't overwrite the winner's stamp.
    if (action === "confirm" && handoff.kind === "booking_confirmation" && handoff.booking_ref) {
      await twinUpdate(
        "bookings",
        { booking_ref: `eq.${handoff.booking_ref}`, confirmed_at: "is.null" },
        { confirmed_at: now, confirmed_by: user.email }
      );
    }
    const changed = await twinUpdate("handoffs", { handoff_id: `eq.${id}`, status: `eq.${from}` }, patch);
    if (changed === 0) throw new Conflict("Someone else just changed this handoff. Refresh and try again.");

    const detail = { handoff_id: id, kind: handoff.kind, ...(reason ? { reason } : {}) };
    if (handoff.call_id) await callEvent(handoff.call_id, EVENT[action], user.email, detail);
    await audit(user.email, `handoff.${action}`, id, { ...detail, call_id: handoff.call_id });

    return NextResponse.json({ handoff: { ...handoff, ...patch } });
  });
}
