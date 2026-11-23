"use client";

import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { outcomeBadge } from "@/components/desk/calls-view";
import { DataBanner } from "@/components/desk/data-banner";
import { FetchError, usePoll } from "@/components/desk/use-poll";
import { chicagoTime, label, money, value } from "@/lib/desk/format";
import type { TimelineItem } from "@/lib/desk/timeline";
import type { BookingRow, CallRow, HandoffRow, SummaryRow } from "@/lib/desk/types";

type CallDetail = {
  call: CallRow;
  timeline: TimelineItem[];
  summary: SummaryRow | null;
  bookings: BookingRow[];
  handoffs: HandoffRow[];
};

function Fact({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs text-muted-foreground">{name}</span>
      <span className="text-sm">{children}</span>
    </div>
  );
}

export function CallDetailView({ id }: { id: string }) {
  const { data, error } = usePoll<CallDetail>(`/api/calls/${encodeURIComponent(id)}`);
  if (error instanceof FetchError && error.status === 404) {
    return <p className="text-sm text-muted-foreground">This call isn&apos;t in Twin.</p>;
  }
  const call = data?.call;

  return (
    <div className="flex flex-col gap-6">
      <Link href="/calls" className="text-sm text-muted-foreground underline-offset-4 hover:underline">
        ← All calls
      </Link>
      <DataBanner error={error} hasData={Boolean(data)} />
      {call && (
        <Card>
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center gap-2">
              {call.carrier_name ?? "Unknown carrier"} {outcomeBadge(call.outcome)}
              {call.environment !== "production" && <Badge variant="outline">{call.environment}</Badge>}
            </CardTitle>
            <CardDescription>
              {chicagoTime(call.started_at)} CT · MC {call.mc_number ?? "—"} · call {call.call_id}
            </CardDescription>
          </CardHeader>
          <CardContent className="grid grid-cols-2 gap-4 md:grid-cols-4">
            <Fact name="Lane">
              {call.lane_origin ?? "—"} → {call.lane_destination ?? "any"} · {label(call.equipment_type)}
            </Fact>
            <Fact name="Load">{call.load_id ?? "—"}</Fact>
            <Fact name="Posted / agreed">
              {money(call.posted_rate)} / {money(call.agreed_rate)}
            </Fact>
            <Fact name="Ceiling (internal)">{money(call.ceiling_rate)}</Fact>
            <Fact name="Counter rounds">{value(call.counter_rounds)}</Fact>
            <Fact name="Verification">
              FMCSA {label(call.fmcsa_status)} · code {label(call.otp_status)}
            </Fact>
            <Fact name="Booking">
              {call.booking_ref ?? "—"} {call.booking_status ? `(${label(call.booking_status)})` : ""}
            </Fact>
            <Fact name="Sentiment">{call.sentiment ?? "—"}</Fact>
            {call.run_url && (
              <Fact name="HappyRobot run">
                <a className="underline-offset-4 hover:underline" href={call.run_url} target="_blank" rel="noreferrer">
                  Open the run
                </a>
              </Fact>
            )}
          </CardContent>
        </Card>
      )}

      {data && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Timeline</CardTitle>
            <CardDescription>Every step the call took, from Twin (no platform logs needed).</CardDescription>
          </CardHeader>
          <CardContent>
            {data.summary?.summary && (
              <div className="mb-5 rounded-md border bg-muted/40 p-3">
                <p className="text-xs font-medium text-muted-foreground">AI summary</p>
                <p className="text-sm">{data.summary.summary}</p>
                {data.summary.objections && data.summary.objections !== "none" && (
                  <p className="mt-1 text-sm text-muted-foreground">Objections: {data.summary.objections}</p>
                )}
              </div>
            )}
            <ol className="relative flex flex-col gap-4 border-l pl-6">
              {data.timeline.map((item, index) => (
                <li key={`${item.kind}-${index}`} className="flex flex-col gap-0.5">
                  <span className="absolute -left-1.5 mt-1.5 size-3 rounded-full bg-primary" />
                  <span className="text-xs text-muted-foreground">{chicagoTime(item.at)}</span>
                  <span className="text-sm font-medium">{item.title}</span>
                  {item.amounts && (
                    <span className="text-sm tabular-nums">
                      Carrier asked {money(item.amounts.ask)} · we offered {money(item.amounts.offer)}
                    </span>
                  )}
                  {item.detail && <span className="text-sm text-muted-foreground">{item.detail}</span>}
                  {item.by && <span className="text-xs text-muted-foreground">by {item.by}</span>}
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>
      )}

      {data && (data.bookings.length > 0 || data.handoffs.length > 0) && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Booking and handoff</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2 text-sm">
            {data.bookings.map((booking) => (
              <div key={booking.booking_id}>
                Booking {booking.booking_ref ?? "(no ref)"} · {booking.load_id} at {money(booking.agreed_rate)} ·{" "}
                {label(booking.status)}
                {booking.confirmed_by ? ` · confirmed by ${booking.confirmed_by}` : ""}
              </div>
            ))}
            {data.handoffs.map((handoff) => (
              <div key={handoff.handoff_id}>
                {label(handoff.kind)} · {label(handoff.status)} · {handoff.rep_name ?? "unassigned"}
                {handoff.notes ? ` · ${handoff.notes}` : ""}
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
