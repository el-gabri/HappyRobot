"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { DataBanner } from "@/components/desk/data-banner";
import { EnvToggle, useEnvs } from "@/components/desk/env-toggle";
import { usePoll } from "@/components/desk/use-poll";
import { chicagoTime, label, money, value } from "@/lib/desk/format";
import type { CallRow } from "@/lib/desk/types";

const OUTCOMES = [
  "booked_handed_off",
  "booked_pending_handed_off",
  "negotiation_failed",
  "carrier_declined",
  "no_match",
  "fmcsa_failed",
  "fmcsa_unavailable",
  "otp_failed",
  "otp_unavailable",
  "tms_unavailable",
  "booking_failed",
  "caller_hung_up",
  "other",
];

export function outcomeBadge(outcome: string | null) {
  if (!outcome) return <Badge variant="outline">in progress</Badge>;
  const booked = outcome.startsWith("booked_handed_off") || outcome.startsWith("booked_pending");
  return <Badge variant={booked ? "default" : outcome === "other" ? "outline" : "secondary"}>{label(outcome)}</Badge>;
}

/** A filter from the URL (?outcome=…&mc=…&from=…&to=…), kept only when it's one the page offers. */
function fromUrl(params: URLSearchParams, name: string, valid: (text: string) => boolean): string {
  const text = params.get(name) ?? "";
  return valid(text) ? text : "";
}

const isDay = (text: string) => /^\d{4}-\d{2}-\d{2}$/.test(text);

export function CallsView() {
  const { query } = useEnvs();
  // Links such as the Monday brief's open the list already filtered; the filters still change in place.
  const params = new URLSearchParams(useSearchParams().toString());
  const [outcome, setOutcome] = useState(() => fromUrl(params, "outcome", (text) => OUTCOMES.includes(text)));
  const [mc, setMc] = useState(() => fromUrl(params, "mc", (text) => /^\d{1,8}$/.test(text)));
  const [from, setFrom] = useState(() => fromUrl(params, "from", isDay));
  const [to, setTo] = useState(() => fromUrl(params, "to", isDay));

  const filters = new URLSearchParams(query);
  if (outcome) filters.set("outcome", outcome);
  if (/^\d{1,8}$/.test(mc)) filters.set("mc", mc);
  if (from) filters.set("from", from);
  if (to) filters.set("to", to);
  const { data, error } = usePoll<{ calls: CallRow[]; truncated?: boolean }>(`/api/calls?${filters.toString()}`);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-3">
        <EnvToggle />
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Outcome
          <select
            className="h-8 rounded-md border bg-background px-2 text-sm text-foreground"
            value={outcome}
            onChange={(event) => setOutcome(event.target.value)}
          >
            <option value="">All</option>
            {OUTCOMES.map((name) => (
              <option key={name} value={name}>
                {label(name)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          MC
          <Input className="h-8 w-28" inputMode="numeric" value={mc} onChange={(event) => setMc(event.target.value.trim())} />
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          From
          <Input className="h-8" type="date" value={from} onChange={(event) => setFrom(event.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          To
          <Input className="h-8" type="date" value={to} onChange={(event) => setTo(event.target.value)} />
        </label>
      </div>
      <DataBanner error={error} hasData={Boolean(data)} />
      {data?.truncated && (
        <p className="text-xs text-muted-foreground">Showing the latest 200 calls. Narrow the dates to see older ones.</p>
      )}
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Time (CT)</TableHead>
            <TableHead>Carrier</TableHead>
            <TableHead>MC</TableHead>
            <TableHead>Lane</TableHead>
            <TableHead>Load</TableHead>
            <TableHead className="text-right">Posted</TableHead>
            <TableHead className="text-right">Agreed</TableHead>
            <TableHead className="text-right">Rounds</TableHead>
            <TableHead>Outcome</TableHead>
            <TableHead>Sentiment</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {data?.calls.length === 0 && (
            <TableRow>
              <TableCell colSpan={10} className="text-center text-muted-foreground">
                No calls match.
              </TableCell>
            </TableRow>
          )}
          {data?.calls.map((call) => (
            <TableRow key={call.call_id}>
              <TableCell>
                <Link className="underline-offset-4 hover:underline" href={`/calls/${call.call_id}`}>
                  {chicagoTime(call.started_at)}
                </Link>
                {call.environment !== "production" && (
                  <Badge variant="outline" className="ml-2">
                    {call.environment}
                  </Badge>
                )}
              </TableCell>
              <TableCell>{call.carrier_name ?? "—"}</TableCell>
              <TableCell className="tabular-nums">{call.mc_number ?? "—"}</TableCell>
              <TableCell>
                {call.lane_origin ?? "—"} → {call.lane_destination ?? "any"}
              </TableCell>
              <TableCell>{call.load_id ?? "—"}</TableCell>
              <TableCell className="text-right tabular-nums">{money(call.posted_rate)}</TableCell>
              <TableCell className="text-right tabular-nums">{money(call.agreed_rate)}</TableCell>
              <TableCell className="text-right tabular-nums">{value(call.counter_rounds)}</TableCell>
              <TableCell>{outcomeBadge(call.outcome)}</TableCell>
              <TableCell>{call.sentiment ?? "—"}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
