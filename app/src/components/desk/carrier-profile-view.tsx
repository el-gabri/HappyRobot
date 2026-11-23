"use client";

import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { sendJson } from "@/components/desk/send";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { outcomeBadge } from "@/components/desk/calls-view";
import { Badge } from "@/components/ui/badge";
import { statusBadge } from "@/components/desk/carriers-view";
import { DataBanner } from "@/components/desk/data-banner";
import { FetchError, usePoll } from "@/components/desk/use-poll";
import { maskEmail, maskPhone } from "@/lib/desk/contacts";
import { chicagoTime, label, money } from "@/lib/desk/format";
import type { BookingRow, CallRow, CarrierRow } from "@/lib/desk/types";

type Profile = { carrier: CarrierRow; calls: CallRow[]; bookings: BookingRow[] };

const SNAPSHOT_FIELDS: [string, string][] = [
  ["legalName", "Legal name"],
  ["dotNumber", "DOT"],
  ["allowedToOperate", "Allowed to operate"],
  ["statusCode", "Status"],
  ["bipdInsuranceOnFile", "BIPD insurance on file"],
];

export function CarrierProfileView({ mc }: { mc: string }) {
  const { data, error, mutate } = usePoll<Profile>(`/api/carriers/${mc}`);
  const [showContacts, setShowContacts] = useState(false);
  const [reason, setReason] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false);

  async function act(body: Record<string, string>, success: string) {
    setBusy(true);
    try {
      const result = await sendJson(`/api/carriers/${mc}`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body),
      });
      if (result.ok) {
        toast.success(success);
        setReason("");
        setEmail("");
        setPhone("");
      } else {
        toast.error(result.error);
      }
    } finally {
      setBusy(false);
    }
    void mutate();
  }

  // Block / unblock and the verified contact; also offered for an MC that hasn't called yet.
  const controls = (blocked: boolean) => (
    <>
      <div className="flex flex-wrap items-center gap-2 border-t pt-4">
        {blocked ? (
          <Button size="sm" variant="outline" disabled={busy} onClick={() => act({ action: "unblock" }, "Unblocked.")}>
            Unblock
          </Button>
        ) : (
          <>
            <Input
              className="h-7 w-64"
              placeholder="Reason to block (required)"
              value={reason}
              maxLength={200}
              onChange={(event) => setReason(event.target.value)}
            />
            <Button
              size="sm"
              variant="destructive"
              disabled={busy || !reason.trim()}
              onClick={() => act({ action: "block", reason }, "Blocked: the next call from this MC is refused.")}
            >
              Block
            </Button>
          </>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Input className="h-7 w-60" placeholder="Verified email" value={email} onChange={(event) => setEmail(event.target.value)} />
        <Input className="h-7 w-44" placeholder="Phone, e.g. +13125550123" value={phone} onChange={(event) => setPhone(event.target.value)} />
        <Button
          size="sm"
          disabled={busy || (!email.trim() && !phone.trim())}
          onClick={() =>
            act(
              { action: "set_contact", ...(email.trim() ? { email: email.trim() } : {}), ...(phone.trim() ? { phone: phone.trim() } : {}) },
              "Verified contact saved. Codes for this MC now go only to it."
            )
          }
        >
          Set verified contact
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        Setting a verified contact replaces it whole: a field left empty is cleared, and codes go only to what you set.
      </p>
    </>
  );

  if (error instanceof FetchError && error.status === 404) {
    return (
      <div className="flex flex-col gap-6">
        <Link href="/carriers" className="text-sm text-muted-foreground underline-offset-4 hover:underline">
          ← All carriers
        </Link>
        <Card>
          <CardHeader>
            <CardTitle>MC {mc}</CardTitle>
            <CardDescription>
              This MC hasn&apos;t called yet, so it isn&apos;t in the carrier table. You can still block it or set its
              verified contact: its first call follows them, and the API fills in the FMCSA details then.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-4 text-sm">{controls(false)}</CardContent>
        </Card>
      </div>
    );
  }
  const carrier = data?.carrier;
  const snapshot = carrier?.fmcsa_snapshot ?? {};
  const snapshotName = typeof snapshot.legalName === "string" ? snapshot.legalName : null;

  return (
    <div className="flex flex-col gap-6">
      <Link href="/carriers" className="text-sm text-muted-foreground underline-offset-4 hover:underline">
        ← All carriers
      </Link>
      <DataBanner error={error} hasData={Boolean(data)} />
      {carrier && (
        <Card>
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center gap-2">
              {carrier.legal_name ?? snapshotName ?? "Not verified yet"} {statusBadge(carrier.status)}
            </CardTitle>
            <CardDescription>
              MC {carrier.mc_number} · DOT {carrier.dot_number ?? "—"} · last change {chicagoTime(carrier.updated_at)}
              {carrier.updated_by ? ` by ${carrier.updated_by}` : ""}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-4 text-sm">
            {carrier.status === "blocked" && <p className="text-destructive">Blocked: {carrier.block_reason}</p>}
            <div className="flex flex-wrap items-center gap-x-6 gap-y-1">
              <span>
                Email:{" "}
                {carrier.contact_email ? (showContacts ? carrier.contact_email : maskEmail(carrier.contact_email)) : "—"}
              </span>
              <span>
                Phone:{" "}
                {carrier.contact_phone ? (showContacts ? carrier.contact_phone : maskPhone(carrier.contact_phone)) : "—"}
              </span>
              <span>Source: {label(carrier.contact_source)}</span>
              <Button size="xs" variant="ghost" onClick={() => setShowContacts(!showContacts)}>
                {showContacts ? "Hide" : "Show"}
              </Button>
            </div>
            <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
              {SNAPSHOT_FIELDS.map(([key, name]) => (
                <div key={key} className="flex flex-col">
                  <span className="text-xs text-muted-foreground">{name} (FMCSA)</span>
                  <span>{snapshot[key] === undefined || snapshot[key] === null ? "—" : String(snapshot[key])}</span>
                </div>
              ))}
            </div>

            {controls(carrier.status === "blocked")}
          </CardContent>
        </Card>
      )}

      {data && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Calls ({data.calls.length})</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2 text-sm">
            {data.calls.length === 0 && <p className="text-muted-foreground">No calls yet.</p>}
            {data.calls.map((call) => (
              <Link key={call.call_id} href={`/calls/${call.call_id}`} className="flex flex-wrap items-center gap-2 hover:underline">
                {chicagoTime(call.started_at)} · {call.lane_origin ?? "—"} → {call.lane_destination ?? "any"} ·{" "}
                {money(call.agreed_rate ?? call.posted_rate)} {outcomeBadge(call.outcome)}{" "}
                {call.environment === "development" && <Badge variant="outline">development</Badge>}
              </Link>
            ))}
          </CardContent>
        </Card>
      )}

      {data && data.bookings.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Bookings ({data.bookings.length})</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-1 text-sm">
            {data.bookings.map((booking) => (
              <div key={booking.booking_id}>
                {chicagoTime(booking.created_at)} · {booking.load_id} at {money(booking.agreed_rate)} · {label(booking.status)}
                {booking.confirmed_by ? ` · confirmed by ${booking.confirmed_by}` : ""}
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
