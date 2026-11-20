"use client";

import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { DataBanner } from "@/components/desk/data-banner";
import { EnvToggle, useEnvs } from "@/components/desk/env-toggle";
import { usePoll } from "@/components/desk/use-poll";
import { chicagoTime, label, money } from "@/lib/desk/format";
import type { HandoffRow } from "@/lib/desk/types";

type Action = "accept" | "confirm" | "release";

/** `from` is the status the card shows: if Twin has moved on since, the route answers 409 and changes nothing. */
async function send(id: string, action: Action, from: HandoffRow["status"], reason?: string): Promise<string | null> {
  const response = await fetch(`/api/queue/${id}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ action, reason, from }),
  });
  if (response.ok) return null;
  const body = (await response.json().catch(() => ({}))) as { error?: string };
  return body.error ?? `Request failed (${response.status}).`;
}

function HandoffCard({ handoff, onDone }: { handoff: HandoffRow; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [releasing, setReleasing] = useState(false);
  const [reason, setReason] = useState("");

  async function run(action: Action) {
    setBusy(true);
    const error = await send(handoff.handoff_id, action, handoff.status, action === "release" ? reason : undefined);
    setBusy(false);
    if (error) {
      toast.error(error);
    } else {
      toast.success(`${label(handoff.kind)}: ${action === "confirm" ? "confirmed" : action === "accept" ? "accepted" : "released"}`);
      setReleasing(false);
      setReason("");
    }
    onDone();
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          <Badge variant={handoff.kind === "booking_confirmation" ? "default" : "secondary"}>{label(handoff.kind)}</Badge>
          {handoff.carrier_name ?? "Unknown carrier"}
          <Badge variant="outline">{handoff.status}</Badge>
        </CardTitle>
        <CardDescription>
          MC {handoff.mc_number ?? "—"} · created {chicagoTime(handoff.created_at)} CT · rep {handoff.rep_name ?? "unassigned"}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        <div className="flex flex-wrap gap-x-6 gap-y-1">
          <span>Load {handoff.load_id ?? "—"}</span>
          <span>Agreed {money(handoff.agreed_rate)}</span>
          <span>Booking ref {handoff.booking_ref ?? "—"}</span>
          {handoff.call_id && (
            <Link className="underline-offset-4 hover:underline" href={`/calls/${handoff.call_id}`}>
              Call timeline
            </Link>
          )}
        </div>
        {handoff.notes && <p className="text-muted-foreground">{handoff.notes}</p>}
        <div className="flex flex-wrap items-center gap-2">
          {handoff.status === "waiting" && (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => run("accept")}>
              Accept
            </Button>
          )}
          <Button size="sm" disabled={busy} onClick={() => run("confirm")}>
            Mark confirmed
          </Button>
          {!releasing ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setReleasing(true)}>
              Release…
            </Button>
          ) : (
            <>
              <Input
                className="h-7 w-64"
                placeholder="Reason (required)"
                value={reason}
                maxLength={300}
                onChange={(event) => setReason(event.target.value)}
              />
              <Button size="sm" variant="destructive" disabled={busy || !reason.trim()} onClick={() => run("release")}>
                Release
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setReleasing(false)}>
                Cancel
              </Button>
            </>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

export function QueueView() {
  const { query } = useEnvs();
  const { data, error, mutate } = usePoll<{ handoffs: HandoffRow[] }>(`/api/queue?${query}`);
  return (
    <div className="flex flex-col gap-4">
      <EnvToggle />
      <DataBanner error={error} hasData={Boolean(data)} />
      {data?.handoffs.length === 0 && <p className="text-sm text-muted-foreground">Nothing waiting.</p>}
      {data?.handoffs.map((handoff) => (
        <HandoffCard key={handoff.handoff_id} handoff={handoff} onDone={() => void mutate()} />
      ))}
    </div>
  );
}
