"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { IconAlertTriangle, IconChevronLeft, IconChevronRight, IconCircleCheck } from "@tabler/icons-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { DataBanner } from "@/components/desk/data-banner";
import { EnvToggle, useEnvs } from "@/components/desk/env-toggle";
import { FetchError, usePoll } from "@/components/desk/use-poll";
import type { Brief, CallRef, LossKind, Status } from "@/lib/desk/brief";
import { chicagoTime, label, money, pct, value } from "@/lib/desk/format";
import type { UnmetReason } from "@/lib/desk/lanes";
import { addDays } from "@/lib/desk/time";

type BriefResponse = Brief & { generatedAt: string };

const STATUS: Record<Status, { label: string; chip: string; dot: string }> = {
  act: { label: "Act", chip: "bg-destructive/10 text-destructive dark:bg-destructive/20", dot: "bg-destructive" },
  watch: { label: "Watch", chip: "bg-amber-500/15 text-amber-700 dark:text-amber-300", dot: "bg-amber-500" },
  good: {
    label: "Good",
    chip: "bg-success/10 text-success dark:bg-emerald-400/10 dark:text-emerald-300",
    dot: "bg-success dark:bg-emerald-400",
  },
};

const KIND_DOT: Record<LossKind, string> = {
  fixable: "bg-destructive",
  watch: "bg-amber-500",
  expected: "bg-muted-foreground/40",
};

const WHY: Record<UnmetReason, string> = {
  no_match: "no load on the board",
  tms_unavailable: "TMS unavailable",
};

const dayLabel = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", timeZone: "UTC" });

/** "Nov 23" for a YYYY-MM-DD day. */
function shortDay(day: string): string {
  return dayLabel.format(new Date(`${day}T00:00:00Z`));
}

function plural(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

function StatusChip({ status }: { status: Status }) {
  const style = STATUS[status];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${style.chip}`}>
      <span className={`size-1.5 rounded-full ${style.dot}`} />
      {style.label}
    </span>
  );
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return <h2 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{children}</h2>;
}

function BriefCard({
  title,
  status,
  text,
  action,
  link,
  children,
}: {
  title: string;
  status: Status | undefined;
  text: string | undefined;
  action?: string | null;
  link?: { href: string; label: string } | null;
  children?: React.ReactNode;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardAction>{status && <StatusChip status={status} />}</CardAction>
        <CardDescription className="text-base leading-snug text-foreground">{text ?? "—"}</CardDescription>
      </CardHeader>
      {children && <CardContent className="flex flex-col gap-4">{children}</CardContent>}
      {(action || link) && (
        <CardFooter className="mt-auto flex flex-wrap items-center justify-between gap-3 border-t">
          {action ? (
            <p className="text-sm">
              <span className="font-medium">What to do: </span>
              {action}
            </p>
          ) : (
            <span />
          )}
          {link && (
            <Link href={link.href} className={buttonVariants({ variant: "outline", size: "sm" })}>
              {link.label}
              <IconChevronRight />
            </Link>
          )}
        </CardFooter>
      )}
    </Card>
  );
}

function Stat({ title, shown, detail, before }: { title: string; shown: string; detail?: string; before: string }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-sm text-muted-foreground">{title}</span>
      <span className="text-3xl font-semibold tabular-nums">{shown}</span>
      {detail && <span className="text-xs text-muted-foreground">{detail}</span>}
      <span className="text-xs text-muted-foreground">Week before: {before}</span>
    </div>
  );
}

function Figure({ title, shown, detail }: { title: string; shown: string; detail: string }) {
  return (
    <div className="flex flex-col gap-0.5 rounded-xl bg-muted/60 p-3">
      <span className="text-xs text-muted-foreground">{title}</span>
      <span className="text-xl font-semibold tabular-nums">{shown}</span>
      <span className="text-xs text-muted-foreground">{detail}</span>
    </div>
  );
}

function Evidence({ calls }: { calls: CallRef[] }) {
  if (calls.length === 0) return null;
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-xs font-medium text-muted-foreground">The calls behind it</span>
      <ul className="flex flex-col gap-1 text-sm">
        {calls.slice(0, 3).map((call) => (
          <li key={call.callId} className="truncate">
            <Link className="underline-offset-4 hover:underline" href={`/calls/${call.callId}`}>
              {chicagoTime(call.startedAt)} CT
            </Link>
            <span className="text-muted-foreground">
              {" · "}
              {call.carrier ?? "Unknown carrier"} · {label(call.outcome)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Check({ title, count, of }: { title: string; count: number; of?: number }) {
  const ok = count === 0;
  return (
    <li className="flex items-center justify-between gap-3 py-2">
      <span className="flex items-center gap-2 text-sm">
        {ok ? (
          <IconCircleCheck className="size-4 text-success dark:text-emerald-400" />
        ) : (
          <IconAlertTriangle className="size-4 text-destructive" />
        )}
        {title}
      </span>
      <span className="text-sm tabular-nums">{of === undefined ? count : `${count} of ${of}`}</span>
    </li>
  );
}

export function BriefView() {
  const router = useRouter();
  const params = useSearchParams();
  const { query } = useEnvs();
  const requested = params.get("week");
  const { data, error } = usePoll<BriefResponse>(
    `/api/brief?${query}${requested ? `&week=${encodeURIComponent(requested)}` : ""}`
  );

  function goTo(week: string) {
    const next = new URLSearchParams(params);
    next.set("week", week);
    router.replace(`/brief?${next.toString()}`);
  }

  const week = data?.week;
  const nextWeek = week ? addDays(week.start, 7) : null;
  const lastDay = week ? addDays(week.end, -1) : null;
  const callsLink = (outcome: string) =>
    week && lastDay ? `/calls?outcome=${outcome}&from=${week.start}&to=${lastDay}&${query}` : "/calls";
  const w = data?.headline.week;
  const p = data?.headline.previous;
  // A week before with no calls says so once, instead of a row of zeros and dashes.
  const before = (shown: string) => (p && p.handled === 0 ? "no calls" : shown);
  const handledMax = data?.lost.funnel[0]?.count || 1;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="icon"
            aria-label="Previous week"
            disabled={!week}
            onClick={() => week && goTo(week.previous)}
          >
            <IconChevronLeft />
          </Button>
          <div className="min-w-44 px-1">
            <div className="text-lg font-semibold">{week ? `Week of ${shortDay(week.start)}` : "Loading…"}</div>
            <div className="text-xs text-muted-foreground">
              {week && lastDay
                ? `Mon ${shortDay(week.start)} – Sun ${shortDay(lastDay)}, Chicago time${week.complete ? "" : " · so far"}`
                : " "}
            </div>
          </div>
          <Button
            variant="outline"
            size="icon"
            aria-label="Next week"
            disabled={!week || !nextWeek || nextWeek > week.current}
            onClick={() => nextWeek && goTo(nextWeek)}
          >
            <IconChevronRight />
          </Button>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <EnvToggle />
          <span className="text-xs text-muted-foreground">
            {data ? `Updated ${chicagoTime(data.generatedAt)} CT` : "Loading…"}
          </span>
        </div>
      </div>
      {error instanceof FetchError && error.status === 400 ? (
        // Only a hand-edited ?week= gets here: the route takes Mondays up to this week.
        <Alert>
          <AlertTitle>That week can&apos;t be shown</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center gap-3">
            Weeks start on a Monday, up to this week.
            <Button variant="outline" size="sm" onClick={() => router.replace(`/brief?${query}`)}>
              Open the last complete week
            </Button>
          </AlertDescription>
        </Alert>
      ) : (
        <DataBanner error={error} hasData={Boolean(data)} />
      )}

      <Card>
        <CardContent className="grid grid-cols-2 gap-6 lg:grid-cols-4">
          <Stat title="Calls handled" shown={value(w?.handled)} before={before(value(p?.handled))} />
          <Stat title="Booked" shown={value(w?.booked)} before={before(value(p?.booked))} />
          <Stat
            title="Conversion"
            shown={pct(w?.conversion)}
            detail={w ? `${w.booked} of ${w.verified} verified carriers` : undefined}
            before={before(p ? `${pct(p.conversion)} (${p.booked} of ${p.verified})` : "—")}
          />
          <Stat
            title="Agreed vs posted"
            shown={pct(w?.agreedVsPosted)}
            detail="Mean (agreed − posted) ÷ posted"
            before={before(pct(p?.agreedVsPosted))}
          />
        </CardContent>
        {data && (
          <CardFooter className="flex flex-wrap items-center justify-between gap-3 border-t text-sm">
            <span className="text-muted-foreground">
              {data.headline.smallSample
                ? `Small sample (${plural(data.headline.week.handled, "call")}): read the counts, not the percentages.`
                : "Counts and percentages use the Overview's formulas."}
            </span>
            <span className="flex items-center gap-2">
              <StatusChip status="act" /> {data.headline.act}
              <StatusChip status="watch" /> {data.headline.watch}
            </span>
          </CardFooter>
        )}
      </Card>

      <section className="flex flex-col gap-3">
        <SectionLabel>Right now</SectionLabel>
        <BriefCard
          title="Senior Rep Queue"
          status={data?.queue.status}
          text={data?.queue.text}
          action={
            data?.queue.oldestWaitingAt
              ? `Work the oldest first: it has waited since ${chicagoTime(data.queue.oldestWaitingAt)} CT.`
              : null
          }
          link={{ href: `/queue?${query}`, label: "Open the queue" }}
        />
      </section>

      <section className="flex flex-col gap-3">
        <SectionLabel>{week && !week.complete ? "This week so far" : "Last week"}</SectionLabel>
        <div className="grid gap-4 lg:grid-cols-2">
          <BriefCard title="Where loads were lost" status={data?.lost.status} text={data?.lost.text} action={data?.lost.action}>
            {data && data.lost.funnel[0].count > 0 && (
              <div className="grid grid-cols-5 gap-2">
                {data.lost.funnel.map((step) => (
                  <div key={step.stage} className="flex flex-col gap-1">
                    <div className="h-1.5 w-full rounded bg-muted">
                      <div className="h-1.5 rounded bg-primary" style={{ width: `${Math.round((step.count / handledMax) * 100)}%` }} />
                    </div>
                    <span className="text-xs text-muted-foreground capitalize">{step.stage}</span>
                    <span className="text-sm font-medium tabular-nums">{step.count}</span>
                  </div>
                ))}
              </div>
            )}
            {data && data.lost.losses.length > 0 && (
              <ul className="divide-y">
                {data.lost.losses.map((loss) => (
                  <li key={loss.key} className="flex items-start justify-between gap-3 py-2">
                    <span className="flex items-start gap-2">
                      <span className={`mt-1.5 size-2 shrink-0 rounded-full ${KIND_DOT[loss.kind]}`} />
                      <span className="flex flex-col">
                        <span className="text-sm">{loss.reason}</span>
                        {loss.action && <span className="text-xs text-muted-foreground">{loss.action}</span>}
                      </span>
                    </span>
                    <Link
                      href={callsLink(loss.outcome)}
                      className="shrink-0 text-sm tabular-nums underline-offset-4 hover:underline"
                    >
                      {plural(loss.count, "call")} →
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </BriefCard>

          <BriefCard
            title="Lanes we couldn't fill"
            status={data?.lanes.status}
            text={data?.lanes.text}
            action={data?.lanes.action}
            link={{ href: `/lanes?${query}`, label: "Open Lanes" }}
          >
            {data && data.lanes.lanes.length > 0 && (
              <ul className="divide-y">
                {data.lanes.lanes.map((lane) => (
                  <li
                    key={[lane.origin, lane.destination, lane.equipment, lane.reason].join("|")}
                    className="flex items-center justify-between gap-3 py-2 text-sm"
                  >
                    <span className="flex flex-col">
                      <span>
                        {lane.origin} → {lane.destination ?? "any"}
                      </span>
                      <span className="text-xs text-muted-foreground">
                        {label(lane.equipment)} · {WHY[lane.reason]}
                      </span>
                    </span>
                    <span className="shrink-0 tabular-nums">{plural(lane.searches, "search")}</span>
                  </li>
                ))}
                {data.lanes.total > data.lanes.lanes.length && (
                  <li className="py-2 text-xs text-muted-foreground">
                    {`And ${plural(data.lanes.total - data.lanes.lanes.length, "more lane")} on the Lanes page.`}
                  </li>
                )}
              </ul>
            )}
          </BriefCard>

          <BriefCard
            title="Rates"
            status={data?.rates.status}
            text={data?.rates.text}
            action={data?.rates.action}
            link={data?.rates.action?.includes("Settings") ? { href: `/settings?${query}`, label: "Open Settings" } : null}
          >
            {data && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <Figure
                    title="Deals"
                    shown={value(data.rates.deals)}
                    detail={`${data.rates.firstOffer} at the first offer · ${data.rates.afterCounter} after a counter`}
                  />
                  <Figure
                    title="Agreed vs posted"
                    shown={pct(data.rates.agreedVsPosted)}
                    detail={`Week before: ${pct(data.rates.previousAgreedVsPosted)}`}
                  />
                  <Figure title="Headroom kept" shown={pct(data.rates.headroomKept)} detail="Of the room up to the ceiling" />
                  <Figure
                    title="Walked away over the rate"
                    shown={value(data.rates.failed)}
                    detail={data.rates.avgGap === null ? "No gap to report" : `${money(data.rates.avgGap)} apart at our final offer, on average`}
                  />
                </div>
                <Evidence calls={data.rates.calls} />
              </>
            )}
          </BriefCard>

          <BriefCard
            title="Guardrails and the TMS"
            status={data?.guardrails.status}
            text={data?.guardrails.text}
            action={data?.guardrails.action}
          >
            {data && (
              <>
                <ul className="divide-y">
                  <Check title="Offers over the ceiling" count={data.guardrails.overCeiling} of={data.guardrails.offers} />
                  <Check
                    title="Bookings without a verified carrier"
                    count={data.guardrails.unverifiedBookings}
                    of={data.guardrails.bookings}
                  />
                  <Check title="Bookings that needed a TMS check" count={data.guardrails.tmsChecked} of={data.guardrails.bookings} />
                  <Check title="Calls that hit a TMS outage" count={data.guardrails.outageCalls} />
                </ul>
                <Evidence calls={data.guardrails.calls} />
              </>
            )}
          </BriefCard>
        </div>
      </section>
    </div>
  );
}
