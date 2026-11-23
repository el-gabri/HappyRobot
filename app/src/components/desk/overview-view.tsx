"use client";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { DataBanner } from "@/components/desk/data-banner";
import { EnvToggle, useEnvs } from "@/components/desk/env-toggle";
import { usePoll } from "@/components/desk/use-poll";
import { chicagoTime, label, pct, value } from "@/lib/desk/format";
import type { Overview, Tiles } from "@/lib/desk/kpis";

type OverviewResponse = Overview & {
  api: { circuit: string; maintenance: string | null; boardSize: number; boardAgeS: number | null } | null;
  generatedAt: string;
};

type Tile = { title: string; hint?: string; show: (tiles: Tiles) => string; star?: boolean };

const TILES: Tile[] = [
  { title: "Calls handled", show: (t) => value(t.handled) },
  { title: "Verified", hint: "Passed FMCSA and the code", show: (t) => value(t.verified) },
  { title: "Booked & handed off", show: (t) => value(t.booked) },
  { title: "Conversion", hint: "Booked ÷ verified", show: (t) => pct(t.conversion), star: true },
  { title: "Agreed vs posted", hint: "Mean (agreed − posted) ÷ posted", show: (t) => pct(t.agreedVsPosted) },
  { title: "Headroom kept", hint: "Share of the room up to the ceiling we kept", show: (t) => pct(t.headroomKept) },
  { title: "Avg counter rounds", show: (t) => value(t.avgRounds) },
  { title: "OTP pass rate", show: (t) => pct(t.otpPassRate) },
  { title: "After-hours share", hint: "Outside Mon–Fri 7–18 CT", show: (t) => pct(t.afterHoursShare) },
];

function Bar({ share, className = "bg-primary" }: { share: number; className?: string }) {
  return (
    <div className="h-2 w-full rounded bg-muted">
      <div className={`h-2 rounded ${className}`} style={{ width: `${Math.round(Math.min(1, share) * 100)}%` }} />
    </div>
  );
}

export function OverviewView() {
  const { query } = useEnvs();
  const { data, error } = usePoll<OverviewResponse>(`/api/overview?${query}`);

  const rejects = data ? Object.entries(data.last7.fmcsaRejects) : [];
  const maxHour = data ? Math.max(1, ...data.byHour) : 1;
  const handled = data?.funnel[0]?.count || 1;
  const maxOutcome = data ? Math.max(1, ...data.outcomeMix.map((o) => o.count)) : 1;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <EnvToggle />
        <span className="text-xs text-muted-foreground">
          {data ? `Updated ${chicagoTime(data.generatedAt)} CT · refreshes every 7 s` : "Loading…"}
        </span>
      </div>
      <DataBanner error={error} hasData={Boolean(data)} />

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {TILES.map((tile) => (
          <Card key={tile.title}>
            <CardHeader>
              <CardDescription className="flex items-center gap-2">
                {tile.title}
                {tile.star && <Badge variant="secondary">north star</Badge>}
              </CardDescription>
              <CardTitle className="text-3xl tabular-nums">{data ? tile.show(data.today) : "—"}</CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              Today · last 7 days: <span className="tabular-nums">{data ? tile.show(data.last7) : "—"}</span>
              {tile.hint && <div className="mt-1">{tile.hint}</div>}
            </CardContent>
          </Card>
        ))}
        <Card>
          <CardHeader>
            <CardDescription>FMCSA rejects (7 days)</CardDescription>
            <CardTitle className="text-3xl tabular-nums">
              {data ? rejects.reduce((sum, [, count]) => sum + count, 0) : "—"}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            {rejects.length ? rejects.map(([reason, count]) => `${label(reason)}: ${count}`).join(" · ") : "None"}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardDescription>TMS health</CardDescription>
            <CardTitle className="flex items-center gap-2 text-2xl">
              {data?.api?.maintenance ? (
                <Badge variant="destructive">maintenance</Badge>
              ) : (
                label(data?.api?.circuit ?? data?.tms.circuit)
              )}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-1 text-xs text-muted-foreground">
            <div>Faults retried by the adapter (last hour): {pct(data?.tms.faultRate)}</div>
            <div>Calls that hit an outage (7 days): {value(data?.tms.outageCalls)}</div>
            <div>
              Board: {value(data?.api?.boardSize ?? data?.tms.boardSize)} loads, {value(data?.api?.boardAgeS ?? data?.tms.boardAgeS)} s old
            </div>
            {data?.api?.maintenance && <div>Reason: {data.api.maintenance}</div>}
            {!data?.api && data && <div>The Carrier Sales API isn&apos;t answering; showing Twin snapshots.</div>}
          </CardContent>
        </Card>
      </section>

      <section className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Funnel (7 days)</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {data?.funnel.map((step) => (
              <div key={step.stage} className="space-y-1">
                <div className="flex justify-between text-sm">
                  <span className="capitalize">{step.stage}</span>
                  <span className="tabular-nums">{step.count}</span>
                </div>
                <Bar share={step.count / handled} />
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Calls by hour (7 days, CT)</CardTitle>
            <CardDescription>Shaded: business hours</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="flex h-32 items-end gap-0.5">
              {data?.byHour.map((count, hour) => (
                <div
                  key={hour}
                  title={`${hour}:00 – ${count} call${count === 1 ? "" : "s"}`}
                  className={`flex h-full flex-1 items-end rounded-sm ${hour >= 7 && hour < 18 ? "bg-muted" : ""}`}
                >
                  <div className="w-full rounded-sm bg-primary" style={{ height: `${(count / maxHour) * 100}%` }} />
                </div>
              ))}
            </div>
            <div className="mt-1 flex justify-between text-[10px] text-muted-foreground">
              <span>0</span>
              <span>6</span>
              <span>12</span>
              <span>18</span>
              <span>23</span>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Outcome mix (7 days)</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {data && data.outcomeMix.length === 0 && <p className="text-sm text-muted-foreground">No calls yet.</p>}
            {data?.outcomeMix.map((entry) => (
              <div key={entry.outcome} className="space-y-1">
                <div className="flex justify-between text-sm">
                  <span>{label(entry.outcome)}</span>
                  <span className="tabular-nums">{entry.count}</span>
                </div>
                <Bar share={entry.count / maxOutcome} />
              </div>
            ))}
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
