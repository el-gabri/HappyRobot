"use client";

import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { DataBanner } from "@/components/desk/data-banner";
import { EnvToggle, useEnvs } from "@/components/desk/env-toggle";
import { usePoll } from "@/components/desk/use-poll";
import { chicagoTime, label } from "@/lib/desk/format";
import type { LaneDemand, UnmetReason } from "@/lib/desk/lanes";

const WHY: Record<UnmetReason, string> = {
  no_match: "no load on the board",
  tms_unavailable: "TMS unavailable",
};

export function LanesView() {
  const { query } = useEnvs();
  const { data, error } = usePoll<{ lanes: LaneDemand[]; days: number }>(`/api/lanes?${query}`);
  const searches = data?.lanes.reduce((sum, lane) => sum + lane.searches, 0);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <EnvToggle />
        <p className="text-sm text-muted-foreground">
          Searches Riley couldn&apos;t fill in the last {data?.days ?? 30} days
          {searches === undefined ? "" : `: ${searches}`}. Lanes that keep coming back are worth sourcing capacity for.
        </p>
      </div>
      <DataBanner error={error} hasData={Boolean(data)} />
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Origin</TableHead>
            <TableHead>Destination</TableHead>
            <TableHead>Equipment</TableHead>
            <TableHead className="text-right">Searches</TableHead>
            <TableHead>Last search (CT)</TableHead>
            <TableHead>Why unmet</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {data?.lanes.length === 0 && (
            <TableRow>
              <TableCell colSpan={6} className="text-center text-muted-foreground">
                No unmet searches in this period.
              </TableCell>
            </TableRow>
          )}
          {data?.lanes.map((lane) => (
            <TableRow key={[lane.origin, lane.destination, lane.equipment, lane.reason].join("|")}>
              <TableCell>{lane.origin}</TableCell>
              <TableCell>{lane.destination ?? "any"}</TableCell>
              <TableCell>{label(lane.equipment)}</TableCell>
              <TableCell className="text-right tabular-nums">{lane.searches}</TableCell>
              <TableCell>{chicagoTime(lane.last)}</TableCell>
              <TableCell>
                <Badge variant={lane.reason === "tms_unavailable" ? "destructive" : "secondary"}>{WHY[lane.reason]}</Badge>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
