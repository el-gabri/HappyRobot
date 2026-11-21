"use client";

import { useState } from "react";
import { toast } from "sonner";

import { sendJson } from "@/components/desk/send";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { DataBanner } from "@/components/desk/data-banner";
import { usePoll } from "@/components/desk/use-poll";
import { chicagoTime, label, money, value } from "@/lib/desk/format";
import { type Policy, ROUNDING_STEPS, targetsBeforeJitter, validatePolicy } from "@/lib/desk/policy";
import type { TmsState } from "@/lib/desk/types";

type StoredPolicy = Policy & { updated_by: string | null; updated_at: string | null };
/** The form edits percentages ("40"); the API stores shares (0.4). */
type Draft = { round1: string; round2: string; round3: string; roundTo: string };

const ROUND_FIELDS = ["round1", "round2", "round3"] as const;
const EXAMPLE = { posted: 2000, ceiling: 2400 };

const toPercent = (share: number) => String(Number((share * 100).toFixed(2)));
/** Kept to 4 decimals, like the API's own offsets; an empty or unreadable field stays NaN for the validator. */
const toShare = (percent: string) => (percent.trim() === "" ? NaN : Number((Number(percent) / 100).toFixed(4)));

const draftOf = (policy: Policy): Draft => ({
  round1: toPercent(policy.round1_pct),
  round2: toPercent(policy.round2_pct),
  round3: toPercent(policy.round3_pct),
  roundTo: String(policy.round_to),
});

const policyOf = (draft: Draft): Policy => ({
  round1_pct: toShare(draft.round1),
  round2_pct: toShare(draft.round2),
  round3_pct: toShare(draft.round3),
  round_to: Number(draft.roundTo),
});

const samePolicy = (a: Policy, b: Policy) =>
  a.round1_pct === b.round1_pct && a.round2_pct === b.round2_pct && a.round3_pct === b.round3_pct && a.round_to === b.round_to;

function PolicyCard() {
  const { data, error, mutate } = usePoll<{ policy: StoredPolicy }>("/api/policy");
  // The page polls; the form keeps the user's edits until they save or discard them.
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);

  const stored = data?.policy;
  const shown = draft ?? (stored ? draftOf(stored) : null);
  const checked = shown ? validatePolicy(policyOf(shown)) : null;
  const changed = Boolean(draft && stored && !samePolicy(policyOf(draft), stored));
  const example = checked?.ok ? targetsBeforeJitter(checked.value, EXAMPLE.posted, EXAMPLE.ceiling) : null;

  function edit(field: keyof Draft, text: string) {
    if (shown) setDraft({ ...shown, [field]: text });
  }

  async function save() {
    if (!checked?.ok) return;
    setBusy(true);
    try {
      // The route saves only if the policy is still the one this page showed (409 otherwise).
      const result = await sendJson("/api/policy", {
        method: "PUT",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ ...checked.value, expected_updated_at: stored?.updated_at ?? null }),
      });
      if (!result.ok) {
        toast.error(result.error);
        if (result.status === 409) await mutate();
        return;
      }
      // Re-read from Twin, so the next save names updated_at exactly as Twin stores it.
      await mutate();
      setDraft(null);
      toast.success("Policy saved. Riley uses it within 30 seconds.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Negotiation policy</CardTitle>
        <CardDescription>
          How far Riley may go toward a load&apos;s ceiling in each counter round, as a share of the headroom between the
          posted rate and the ceiling.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 text-sm">
        <DataBanner error={error} hasData={Boolean(data)} />
        {shown && (
          <>
            <div className="flex flex-wrap items-end gap-3">
              {ROUND_FIELDS.map((field, index) => (
                <label key={field} className="flex flex-col gap-1 text-xs text-muted-foreground">
                  Round {index + 1} (% of headroom)
                  <Input
                    className="h-8 w-28"
                    inputMode="decimal"
                    value={shown[field]}
                    onChange={(event) => edit(field, event.target.value)}
                  />
                </label>
              ))}
              <label className="flex flex-col gap-1 text-xs text-muted-foreground">
                Round offers down to
                <select
                  className="h-8 rounded-md border bg-background px-2 text-sm text-foreground"
                  value={shown.roundTo}
                  onChange={(event) => edit("roundTo", event.target.value)}
                >
                  {ROUNDING_STEPS.map((step) => (
                    <option key={step} value={step}>
                      ${step}
                    </option>
                  ))}
                </select>
              </label>
              <Button size="sm" disabled={busy || !changed || !checked?.ok} onClick={save}>
                Save policy
              </Button>
              {draft && (
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => setDraft(null)}>
                  Discard changes
                </Button>
              )}
            </div>
            {checked && !checked.ok && <p className="text-destructive">{checked.errors.join(". ")}.</p>}
            {example && (
              <p className="text-muted-foreground">
                Example, before the per-load offset: on a load posted at {money(EXAMPLE.posted)} with a{" "}
                {money(EXAMPLE.ceiling)} ceiling, Riley goes up to {money(example[0])}, {money(example[1])} and{" "}
                {money(example[2])} in rounds 1, 2 and 3.
              </p>
            )}
            <p className="text-xs text-muted-foreground">
              {stored?.updated_at
                ? `Last changed ${chicagoTime(stored.updated_at)}${stored.updated_by ? ` by ${stored.updated_by}` : ""}.`
                : "No policy saved yet: these are the API's defaults."}
            </p>
          </>
        )}
        <div className="rounded-xl border bg-muted/40 p-3 text-xs text-muted-foreground">
          <p className="font-medium text-foreground">Fixed in the API&apos;s code, whatever is set here</p>
          <ul className="mt-1 list-disc space-y-1 pl-4">
            <li>
              At most 3 counter rounds per call, across every load discussed. Riley never offers above the ceiling and
              never says what it is.
            </li>
            <li>
              Each load&apos;s targets move by a small secret offset (up to 8 points, less when rounds are close
              together). It&apos;s the same on every call about that load, so carriers can&apos;t work the ceiling out
              from the offers.
            </li>
          </ul>
        </div>
      </CardContent>
    </Card>
  );
}

function TmsCard() {
  const { data, error, mutate } = usePoll<TmsState>("/api/tms");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const maintenance = data?.maintenance ?? null;

  async function switchMaintenance(enabled: boolean) {
    setBusy(true);
    try {
      const result = await sendJson("/api/tms", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(enabled ? { enabled, reason } : { enabled }),
      });
      if (!result.ok) {
        toast.error(result.error);
        return;
      }
      await mutate(result.body as TmsState, { revalidate: false });
      setReason("");
      toast.success(
        enabled ? "Maintenance on: load searches and bookings now end in a callback." : "Maintenance off: Riley searches and books loads again."
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          TMS
          {maintenance ? (
            <Badge variant="destructive">maintenance</Badge>
          ) : (
            data && <Badge variant={data.circuit === "closed" ? "secondary" : "destructive"}>circuit {label(data.circuit)}</Badge>
          )}
        </CardTitle>
        <CardDescription>
          The load board as the Carrier Sales API sees it now. Maintenance mode stops Riley from searching and booking
          loads: callers hear the board is down, and a callback lands in the Senior Rep Queue.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {error && (
          <p className="text-destructive">
            The Carrier Sales API isn&apos;t answering{data ? "; showing the last state it reported" : ""}. Retrying every
            few seconds.
          </p>
        )}
        {data && (
          <p className="text-muted-foreground">
            Board: {value(data.boardSize)} loads, refreshed {value(data.boardAgeS)} s ago.
          </p>
        )}
        {data &&
          (maintenance ? (
            <div className="flex flex-wrap items-center gap-3">
              <span>Maintenance is on: {maintenance}</span>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => switchMaintenance(false)}>
                Switch maintenance off
              </Button>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <Input
                className="h-8 w-72"
                placeholder="Reason (required), e.g. TMS vendor upgrade"
                value={reason}
                maxLength={120}
                onChange={(event) => setReason(event.target.value)}
              />
              <Button size="sm" variant="destructive" disabled={busy || !reason.trim()} onClick={() => switchMaintenance(true)}>
                Switch maintenance on
              </Button>
            </div>
          ))}
      </CardContent>
    </Card>
  );
}

export function SettingsView() {
  return (
    <div className="flex flex-col gap-6">
      <PolicyCard />
      <TmsCard />
    </div>
  );
}
