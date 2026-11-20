import { NextRequest, NextResponse } from "next/server";

import { BadRequest, guarded } from "@/lib/desk/route";
import { timeline } from "@/lib/desk/timeline";
import { twinSelect } from "@/lib/desk/twin";
import type { BookingRow, CallRow, EventRow, HandoffRow, OfferRow, SummaryRow } from "@/lib/desk/types";

export const dynamic = "force-dynamic";

/** The same rule the Carrier Sales API applies to call ids (HappyRobot run ids). */
const RUN_ID = /^[A-Za-z0-9_-]{1,64}$/;

export async function GET(_request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  return guarded(async () => {
    const { id } = await params;
    if (!RUN_ID.test(id)) throw new BadRequest("not a call id");
    const byCall = { call_id: `eq.${id}` };
    const [calls, events, offers, summaries, bookings, handoffs] = await Promise.all([
      twinSelect<CallRow>("calls", { ...byCall, limit: "1" }),
      twinSelect<EventRow>("call_events", { ...byCall, order: "ts.asc", limit: "500" }),
      twinSelect<OfferRow>("offers", { ...byCall, order: "ts.asc", limit: "100" }),
      twinSelect<SummaryRow>("call_summaries", { ...byCall, limit: "1" }),
      twinSelect<BookingRow>("bookings", { ...byCall, limit: "20" }),
      twinSelect<HandoffRow>("handoffs", { ...byCall, limit: "20" }),
    ]);
    if (calls.length === 0) return NextResponse.json({ error: "call not found" }, { status: 404 });
    const summary = summaries[0] ?? null;
    return NextResponse.json({ call: calls[0], timeline: timeline(events, offers, summary), summary, bookings, handoffs });
  });
}
