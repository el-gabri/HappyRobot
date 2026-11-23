"use client";

import Link from "next/link";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { DataBanner } from "@/components/desk/data-banner";
import { usePoll } from "@/components/desk/use-poll";
import { chicagoTime, label } from "@/lib/desk/format";
import type { CarrierRow } from "@/lib/desk/types";

export function statusBadge(status: CarrierRow["status"]) {
  return <Badge variant={status === "blocked" ? "destructive" : "secondary"}>{status}</Badge>;
}

export function CarriersView() {
  const [q, setQ] = useState("");
  const { data, error } = usePoll<{ carriers: CarrierRow[] }>(`/api/carriers?q=${encodeURIComponent(q)}`);
  return (
    <div className="flex flex-col gap-4">
      <Input
        className="max-w-sm"
        placeholder="Search by MC or legal name"
        value={q}
        onChange={(event) => setQ(event.target.value)}
      />
      <DataBanner error={error} hasData={Boolean(data)} />
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>MC</TableHead>
            <TableHead>Legal name</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Contact source</TableHead>
            <TableHead>Last change</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {data?.carriers.length === 0 && (
            <TableRow>
              <TableCell colSpan={5} className="text-center text-muted-foreground">
                No carriers match.
                {/^\d{1,8}$/.test(q.trim()) && (
                  <>
                    {" "}
                    MC {q.trim()} hasn&apos;t called yet:{" "}
                    <Link className="underline underline-offset-4" href={`/carriers/${q.trim()}`}>
                      open it
                    </Link>{" "}
                    to block it or set its verified contact before its first call.
                  </>
                )}
              </TableCell>
            </TableRow>
          )}
          {data?.carriers.map((carrier) => (
            <TableRow key={carrier.mc_number}>
              <TableCell className="tabular-nums">
                <Link className="underline-offset-4 hover:underline" href={`/carriers/${carrier.mc_number}`}>
                  {carrier.mc_number}
                </Link>
              </TableCell>
              <TableCell>{carrier.legal_name ?? "—"}</TableCell>
              <TableCell>{statusBadge(carrier.status)}</TableCell>
              <TableCell>{label(carrier.contact_source)}</TableCell>
              <TableCell>
                {chicagoTime(carrier.updated_at)} {carrier.updated_by ? `· ${carrier.updated_by}` : ""}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
