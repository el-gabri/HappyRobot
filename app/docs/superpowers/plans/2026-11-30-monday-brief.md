# Monday brief: implementation plan

> **For agentic workers:** you must implement this plan task by task, with superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** add a "Monday brief" page to the Carrier Desk. It shows one Chicago week against the week before, in five cards. Each card has a status (Act, Watch or Good), a sentence, an action and the calls behind it.

**Architecture:**

- A pure `brief()` in `src/lib/desk/brief.ts` turns Twin rows into the cards. It reuses the Overview's formulas from `kpis.ts` and `laneDemand()`.
- `GET /api/brief` reads one two-week window from Twin and returns `brief()`'s result.
- A client view, `brief-view.tsx`, polls that route like every other page.

**Tech stack:**

- Next.js 16 App Router
- React 19
- TypeScript
- Vitest
- Tailwind 4 with the existing shadcn/base-ui components

**Spec:** `docs/superpowers/specs/2026-11-30-monday-brief-design.md`

## Global constraints

- A week runs from Monday 00:00 to the next Monday 00:00, Chicago time.
- The brief opens on the last complete week by default. `?week=` must be a Monday no later than the current week's Monday; anything else answers 400.
- A call counts when it has an outcome and is in the chosen environments (production by default), exactly as on the Overview.
- The headline uses `tiles()` itself, never a copy of its formulas.
- The small-sample note shows when the week has fewer than 20 handled calls.
- No ceiling value leaves the server. Ceiling-derived numbers go out only as aggregates (headroom kept, a count of offers over the ceiling).
- An empty value shows as a dash, never as 0 or NaN. Use `pct`, `value` and `money` from `format.ts`.
- The brief only reads. There are no writes, and no change to Riley, the API or Twin.
- The existing pages keep their look and behavior. The one exception: Calls reads its filters from the URL when it opens.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Nothing is pushed. A push to this repository's `main` deploys the App, and that needs Gabriel's OK.

## Review focus

1. **An empty week**, with no calls or offers. Every card is Good, and every rate is null, so it shows as a dash. Covered in Task 2.
2. **Twin numbers sent as strings** (`our_offer`, `carrier_ask`, `ceiling_rate`, `counter_rounds`). Every number is read through `num()`. Covered in Task 2.
3. **A week that crosses a change of daylight time.** The window's bounds are the correct UTC instants (2026-10-26 starts at 05:00Z, and 2026-11-02 starts at 06:00Z). Covered in Tasks 1 and 3.
4. **Rows from another environment or outside the window.** Searches and offers whose call isn't in the chosen environments are left out. Open handoffs follow the Queue's rule. Covered in Tasks 2 and 3.
5. **A ceiling leaking into the response.** The brief's JSON never contains a ceiling value. Covered in Task 2.

---

### Task 1: Week helpers

**Files:**

- Modify: `src/lib/desk/time.ts`
- Test: `tests/time.test.ts`

**Interfaces:**

Produces:

- `addDays(day: string, days: number): string`: calendar arithmetic on `YYYY-MM-DD`.
- `chicagoWeekStart(day: string): string`: the Monday on or before `day`.

- [ ] **Step 1: Write the failing tests.** Add them to `tests/time.test.ts`, and import `addDays` and `chicagoWeekStart`.

```ts
describe("weeks (Monday to Sunday)", () => {
  it("addDays steps calendar days across months and years", () => {
    expect(addDays("2026-11-23", 7)).toBe("2026-11-30");
    expect(addDays("2026-03-02", -7)).toBe("2026-02-23");
    expect(addDays("2026-12-28", 7)).toBe("2027-01-04");
  });

  it("chicagoWeekStart is the Monday on or before the day", () => {
    expect(chicagoWeekStart("2026-11-23")).toBe("2026-11-23"); // a Monday
    expect(chicagoWeekStart("2026-11-29")).toBe("2026-11-23"); // a Sunday
    expect(chicagoWeekStart("2026-11-01")).toBe("2026-10-26"); // the Sunday daylight time ends
    expect(chicagoWeekStart("2027-01-03")).toBe("2026-12-28"); // across the new year
  });
});
```

- [ ] **Step 2: Run the tests and watch them fail.**
  - Run: `npx vitest run tests/time.test.ts`
  - Expected: FAIL. `addDays` and `chicagoWeekStart` aren't exported.

- [ ] **Step 3: Implement both functions in `time.ts`.**
  - Work in `Date.UTC` calendar days, like `nextDay`.
  - The weekday comes from `getUTCDay()`. The offset back to Monday is `(weekday + 6) % 7`.
  - Have `nextDay` call `addDays(day, 1)`.

- [ ] **Step 4: Run the tests and watch them pass.**
  - Run: `npx vitest run tests/time.test.ts`
  - Expected: PASS.

- [ ] **Step 5: Commit** the change as `feat: week helpers for the Monday brief`.

### Task 2: The brief's rules

**Files:**

- Modify: `src/lib/desk/kpis.ts`. Export the helpers listed below, and have `overview()` use `funnel()`.
- Create: `src/lib/desk/brief.ts`
- Test: `tests/brief.test.ts`. The existing `tests/kpis.test.ts` must stay green.

**Interfaces:**

Consumes:

- `addDays` and `chicagoWeekStart` from Task 1.
- `chicagoDay` and `parseTwinTime` from `time.ts`.
- `laneDemand` and `LaneDemand` from `lanes.ts`.
- `pct` and `money` from `format.ts`.

Produces, from `kpis.ts`:

- `num(value: unknown): number | null`
- `isBooked(call: CallRow): boolean`
- `tiles(calls: CallRow[]): Tiles`
- `type FunnelStep = { stage: "handled" | "verified" | "offered" | "agreed" | "booked"; count: number }`
- `funnel(calls: CallRow[]): FunnelStep[]`
- `outageCallsIn(calls: CallRow[], outages: EventRow[]): number`

Produces, from `brief.ts`:

```ts
export type BriefWeek = { start: string; end: string; previous: string; current: string; complete: boolean };
export function resolveWeek(now: Date, requested: string | null): BriefWeek | null; // "" counts as null
export type Status = "act" | "watch" | "good";
export type CallRef = { callId: string; startedAt: string | null; carrier: string | null; outcome: string | null };
export type LossKind = "fixable" | "watch" | "expected";
export type Loss = { outcome: string; kind: LossKind; reason: string; action: string | null; count: number; calls: CallRef[] }; // calls: at most 5
export type BriefInput = {
  week: BriefWeek;
  envs: Env[];
  calls: CallRow[];           // started from week.previous to week.end, any outcome
  searches: EventRow[];       // no_match and tms_unavailable events timed in the week
  offers: OfferRow[];         // offers timed in the week
  openHandoffs: HandoffRow[]; // waiting or accepted, already in the chosen environments
};
export type Brief = {
  week: BriefWeek;
  envs: Env[];
  headline: { week: Tiles; previous: Tiles; smallSample: boolean; act: number; watch: number };
  queue: { status: Status; waiting: number; withRep: number; oldestWaitingAt: string | null; text: string };
  lost: { status: Status; funnel: FunnelStep[]; losses: Loss[]; text: string };
  lanes: { status: Status; lanes: LaneDemand[]; total: number; text: string }; // lanes: the top 5
  rates: {
    status: Status;
    deals: number;
    firstOffer: number;
    afterCounter: number;
    agreedVsPosted: number | null;
    previousAgreedVsPosted: number | null;
    headroomKept: number | null;
    failed: number;
    avgGap: number | null;
    text: string;
    action: string | null;
    calls: CallRef[];
  };
  guardrails: {
    status: Status;
    offers: number;
    overCeiling: number;
    bookings: number;
    unverifiedBookings: number;
    tmsChecked: number;
    outageCalls: number;
    text: string;
    action: string | null;
    calls: CallRef[];
  };
};
export function brief(input: BriefInput): Brief;
```

The rules `brief()` applies:

- **Which calls count.** A call is in the chosen environments, has an outcome and has a readable `started_at`. Its week is decided by `chicagoDay(started)`, compared as a string: the selected week is `[start, end)` and the week before is `[previous, start)`.
- **Which searches and offers count.** Only those whose `call_id` belongs to an environment-filtered call, in either week, at any outcome.
- **Order.** Every evidence list is in `started_at` order. Ties keep the input order.
- **Loss table.** In key order, with `kind`, `reason` and `action`:

| Outcome | Kind | Reason | Action |
|---|---|---|---|
| `no_match` | fixable | "No load on the lane the carrier wanted" | "Send the lanes below to the load team." |
| `negotiation_failed` | fixable | "No deal on the rate" | "See the rates card." |
| `carrier_declined` | fixable | "The carrier chose not to book" | "Read the calls for why." |
| `otp_failed` | fixable | "The carrier couldn't confirm the code" | "Check the carrier's contact on file." |
| `otp_unavailable` | fixable | "The code couldn't be sent" | "Check the carrier's contact on file." |
| `tms_unavailable` | fixable | "The TMS was down during the call" | "Raise it with the TMS vendor." |
| `booking_failed` | fixable | "The TMS refused the booking" | "Raise it with the TMS vendor." |
| `fmcsa_unavailable` | watch | "FMCSA didn't answer" | null |
| `caller_hung_up` | watch | "The caller hung up" | null |
| `fmcsa_failed` | expected | "Not eligible under FMCSA: Riley turned them away, as it should" | null |
| `other` | expected | "The call ended early" | null |

- An unknown outcome is kind watch, with `label(outcome)` as its reason and no action.
- **Sorting the losses.** By kind (fixable, then watch, then expected), then by count from largest, then by table order.
- **Statuses.**
  - The queue:
    - Act: any handoff is `waiting`.
    - Watch: any handoff is `accepted`.
    - Good: otherwise.
  - Lost:
    - Act: any fixable loss.
    - Watch: any watch loss.
    - Good: otherwise.
  - Lanes:
    - Act: any lane.
    - Good: otherwise.
  - Rates, first match wins:
    - Act: `failed >= 2`.
    - Watch: agreed vs posted is up 0.02 or more on the week before (both not null).
    - Watch: headroom is below 0.5.
    - Watch: `failed === 1`.
    - Good: otherwise.
  - Guardrails:
    - Act: an offer over the ceiling, or a booking without `otp_status === "verified"`.
    - Act: otherwise, a `reserved_pending` booking or an outage call.
    - Good: otherwise.
- **`avgGap`.** For each failed negotiation, take its last offer by round, with `carrier_ask` and `our_offer` both present. The gap is `carrier_ask − our_offer`. `avgGap` is the mean of those gaps.

- [ ] **Step 1: Export the kpis helpers and extract `funnel()`.**
  - The steps and counts don't change.
  - Run: `npx vitest run tests/kpis.test.ts`
  - Expected: PASS, 8 tests, unchanged.

- [ ] **Step 2: Write the failing tests in `tests/brief.test.ts`.**
  - Fixture helpers:
    - `call()`, with the same defaults as `kpis.test.ts`, but `started_at: "2026-11-24T15:00:00.000Z"`;
    - `offer()`, `search()` and `handoff()`, each with minimal rows;
    - `input(overrides)`, which defaults to `{ week: WEEK, envs: ["production"], calls: [], searches: [], offers: [], openHandoffs: [] }`.
  - Set `NOW = new Date("2026-12-01T21:00:00.000Z")` and `WEEK = resolveWeek(NOW, null)!`.
  - The tests and their exact expectations:
    - **`resolveWeek`**
      - The default is `{ start: "2026-11-23", end: "2026-11-30", previous: "2026-11-16", current: "2026-11-30", complete: true }`.
      - On Sunday night, at `2026-11-30T05:30:00Z`, the start is `"2026-11-16"`.
      - `"2026-11-30"` gives `complete: false`.
      - Each of `"2026-11-24"`, `"2026-12-07"`, `"2026-02-30"`, `"monday"` and `"2026-11-23T00:00"` gives `null`.
      - `""` gives the default.
    - **Headline**
      - `headline.week` equals `tiles(thisWeek)`, and `headline.previous` equals `tiles(before)`.
      - These are left out:
        - a call from 2026-11-15;
        - a call with no outcome;
        - a development call.
      - `smallSample` is true at 19 handled calls and false at 20.
      - With one `no_match` call and its search, `act` is 2 and `watch` is 0.
    - **Queue**
      - Handoffs waiting at 14:00Z and 13:00Z, plus one accepted, give:
        - `status: "act"`;
        - `waiting: 2`;
        - `withRep: 1`;
        - `oldestWaitingAt: "2026-12-01T13:00:00.000Z"`.
      - Only accepted handoffs give `"watch"`.
      - No open handoffs give `"good"`, with text `"Nothing is waiting for a rep."`.
    - **Lost**
      - The calls are booked ×1, `no_match` ×2, `negotiation_failed`, `fmcsa_failed` and `other`. The losses are `[["no_match","fixable",2],["negotiation_failed","fixable",1],["fmcsa_failed","expected",1],["other","expected",1]]`.
      - The status is `"act"`, and the text is `"5 of 6 calls didn't book. Biggest fixable reason: no load on the lane the carrier wanted (2)."`.
      - One booked call and one `fmcsa_failed` call give `"good"`, with `"1 of 2 calls didn't book, none for a reason you can fix."`.
      - A lone `caller_hung_up` call gives `"watch"`, with `"1 of 1 call didn't book. Watch: the caller hung up (1)."`.
      - An empty week gives `"No calls this week."`.
      - The funnel's stages are `["handled","verified","offered","agreed","booked"]`.
    - **Lanes**
      - A Buffalo, NY `DRY_VAN` search from a production `no_match` call is listed.
      - These are left out:
        - a search from a development call;
        - a search whose call isn't in the input.
      - The result is `{ status: "act", total: 1, text: "Carriers asked for 1 lane we couldn't fill." }`.
      - Six distinct lanes give 5 lanes and `total: 6`.
      - No searches give `"good"`, with `"Every lane a carrier asked for had a load."`.
    - **Rates**
      - Two deals this week:
        - posted 1000, agreed 1100, 1 round, `booked_pending_handed_off`;
        - posted 2000, agreed 2000, 0 rounds.
      - One deal the week before: posted 1000, agreed 1000.
      - This gives:
        - `status: "watch"`;
        - `deals: 2`;
        - `firstOffer: 1`;
        - `afterCounter: 1`;
        - `agreedVsPosted` ≈ 0.05;
        - `previousAgreedVsPosted: 0`;
        - text `"We paid 5% over posted on average, up from 0% the week before."`;
        - evidence `["d1","d2"]`.
      - Two `negotiation_failed` calls, with last-round offers (ask 1900, ours 1750) and (ask "1300", ours "1250"), the second pair as Twin strings, give:
        - `status: "act"`;
        - `failed: 2`;
        - `avgGap: 100`;
        - text `"2 carriers walked away over the rate. At our final offer they were $100 apart on average."`;
        - action `"If that gap is small, raise the last round's share in Settings."`.
      - One deal (posted 1000, agreed 1150, ceiling 1250) with no week before gives `"watch"`, with `"We kept 40% of the room up to the ceiling."`.
      - A deal at posted, with the week before at posted, gives `"good"`, with `"1 deal, 0% over posted on average."`.
      - No deals give `"good"`, with `"No deals this week."` and action `null`.
    - **Guardrails**
      - A booked call with `otp_status: "failed"`, and an offer of 1300 over a ceiling of 1234 next to one of 1200, give:
        - `status: "act"`;
        - `offers: 2`;
        - `overCeiling: 1`;
        - `unverifiedBookings: 1`;
        - text `"1 offer went over the ceiling. 1 booking had no verified carrier."`;
        - action `"Open these calls now."`.
      - One `reserved_pending` booking, one `reserved` booking, and a `tms_unavailable` call with a `faults` event give:
        - `status: "act"`;
        - `tmsChecked: 1`;
        - `bookings: 2`;
        - `outageCalls: 1`;
        - text `"1 of 2 bookings needed a TMS check after a fault. 1 call hit a TMS outage."`;
        - action `"Raise it with the TMS vendor."`.
      - A clean week gives `"good"`, with `"Every guardrail held: no offer over the ceiling, no booking without a verified carrier, no TMS fault reached a carrier."`.
      - With a ceiling of 1357 on a call and its offer, `JSON.stringify(brief(...))` doesn't contain `"1357"`.
    - **Empty week**
      - `headline.week.conversion` is null.
      - All five statuses are `"good"`.
      - The rates text is `"No deals this week."`.

- [ ] **Step 3: Run the tests and watch them fail.**
  - Run: `npx vitest run tests/brief.test.ts`
  - Expected: FAIL, because `@/lib/desk/brief` doesn't exist.

- [ ] **Step 4: Implement `brief.ts`.** Write the sentences to the exact copy in Step 2. Format with `pct` and `money`. Plurals are "1 call" and "2 calls". When a reason is used mid-sentence, lower its first letter.

- [ ] **Step 5: Run the whole suite and watch it pass.**
  - Run: `npm test`
  - Expected: every test passes, the 144 from before plus the new ones.

- [ ] **Step 6: Commit** the change as `feat: the Monday brief's rules`.

### Task 3: `GET /api/brief`

**Files:**

- Create: `src/app/api/brief/route.ts`
- Test: `tests/brief-route.test.ts`

**Interfaces:**

Consumes:

- `resolveWeek` and `brief` from Task 2.
- `chicagoMidnight` from `time.ts`.
- `guarded` and `BadRequest` from `route.ts`.
- `parseEnvs` from `envs.ts`.
- `twinSelectAll` from `twin.ts`.

Produces: a JSON body of `Brief & { generatedAt: string }`.

The route works like this:

- **Environments:** `envs = parseEnvs(query.getAll("env"))`.
- **Week:** `resolveWeek(new Date(), query.get("week"))`. When it returns null, the route throws `BadRequest("week must be a Monday (YYYY-MM-DD), no later than this week")`.
- **Four Twin reads**, run in parallel. The bounds are `chicagoMidnight(...).toISOString()`.
  - calls: `environment in envs`, `started_at` from `week.previous` up to (but not including) `week.end`. Order `started_at.desc,call_id.asc`.
  - call_events: `type in (no_match, tms_unavailable)`, `ts` from `week.start` up to `week.end`. Order `ts.desc,event_id.asc`.
  - offers: `ts` from `week.start` up to `week.end`. Order `ts.asc,offer_id.asc`.
  - handoffs: `status in (waiting, accepted)`. Order `created_at.asc,handoff_id.asc`.
- **Open handoffs:** filtered by environment exactly as in `src/app/api/queue/route.ts`. Look up their calls' environments, and count a handoff with no call on record as production.

- [ ] **Step 1: Write the failing tests.** Follow the pattern in `tests/overview-route.test.ts`. Pin the time with `vi.setSystemTime(new Date("2026-12-01T21:00:00Z"))`. The tests:
  - **No sign-in:** the route answers 401 and sends no Twin request.
  - **Twin down (503):** the route answers 503 with `{ error: "data unavailable" }`.
  - **A Tuesday:** `?week=2026-11-24` answers 400 with `{ error: "week must be a Monday (YYYY-MM-DD), no later than this week" }`.
  - **The default week:**
    - The calls SQL contains:
      - `environment in ('production')`;
      - `started_at >= '2026-11-16T06:00:00.000Z'`;
      - `started_at < '2026-11-30T06:00:00.000Z'`.
    - The `call_events` SQL contains `ts >= '2026-11-23T06:00:00.000Z'`.
    - The body has `week.start === "2026-11-23"`.
  - **Across daylight time:** `?week=2026-10-26` gives a calls window from `started_at >= '2026-10-19T05:00:00.000Z'` to `started_at < '2026-11-02T06:00:00.000Z'`.
  - **With development:** `?env=production&env=development` gives `environment in ('production', 'development')`.
  - **A development handoff:** a waiting handoff whose call is in development makes `queue.waiting` 0 with production only, and 1 with development added.

- [ ] **Step 2: Run the tests and watch them fail.**
  - Run: `npx vitest run tests/brief-route.test.ts`
  - Expected: FAIL, because the module isn't found.

- [ ] **Step 3: Implement the route.** It is `export const dynamic = "force-dynamic"`, and `GET` runs inside `guarded`.

- [ ] **Step 4: Run the whole suite and watch it pass.**
  - Run: `npm test`
  - Expected: every test passes.

- [ ] **Step 5: Commit** the change as `feat: the Monday brief's route`.

### Task 4: The page, the nav and Calls filters from the URL

**Files:**

- Create: `src/components/desk/brief-view.tsx`. This is the client view.
- Create: `src/app/brief/page.tsx`. It follows `src/app/page.tsx`, with title "Monday brief".
- Modify: `src/components/app-sidebar.tsx`. Add `{ href: "/brief", label: "Monday brief", icon: IconCalendarWeek }` after Overview.
- Modify: `src/components/desk/calls-view.tsx`. The filters start from the URL's `outcome`, `mc`, `from` and `to`:
  - `outcome` is kept only when it is in `OUTCOMES`;
  - `mc` is kept only when it has 1 to 8 digits;
  - the dates are kept only when they match `YYYY-MM-DD`.
- Modify: `README.md`. Add the page to the Pages list.

**Interfaces:**

Consumes:

- `Brief` and `Status` from Task 2, and `addDays` from Task 1.
- `usePoll`, `useEnvs`, `EnvToggle` and `DataBanner`.
- `pct`, `value`, `money`, `chicagoTime` and `label` from `format.ts`.

**What the view shows:**

- **The top row.** On the left are the week controls:
  - a ‹ button that goes to `week.previous`;
  - the label "Week of Nov 23", with "Mon–Sun, Chicago time" under it, or "so far" for the current week;
  - a › button that goes to `addDays(week.start, 7)` and is disabled when that is later than `week.current`.

  Each button calls `router.replace` with `?week=…`, and keeps the environment parameters. Then come `EnvToggle` and the "Updated … CT" time.
- **The headline.** Four stats:
  - Calls handled;
  - Booked;
  - Conversion, as "2 of 3 verified (67%)";
  - Agreed vs posted.

  Each stat also shows "Week before: …". Under the stats go the small-sample note and "N to act on · M to watch".
- **The cards, in spec order.** Right now spans the full width. The four week cards sit in a 2×2 grid at `lg`.
  - Each card has a status badge, with its own colors for Act, Watch and Good, in both light and dark themes.
  - Then come the title, the `text` sentence and the card's own details:
    - the funnel bars and the loss rows (each loss row links to `/calls?outcome=…&from={week.start}&to={addDays(week.end,-1)}` plus the environment parameters);
    - the lane rows;
    - the rate figures;
    - the guardrail counts.
  - Then the action, with its link:
    - Queue → `/queue`;
    - Lanes → `/lanes`;
    - Rates, when Settings is named → `/settings`;
    - Guardrails → the evidence calls.
  - Up to 3 evidence calls link to `/calls/{id}`, each showing its time (CT) and carrier.

- [ ] **Step 1: Write the view, the page, the sidebar entry, the Calls change and the README line.**

- [ ] **Step 2: Run the static checks.**
  - Run: `npm run typecheck && npm run lint && npm test && npm run build`
  - Expected: all four pass, and the build lists the `/brief` route.

- [ ] **Step 3: Commit** the change as `feat: the Monday brief page`.

### Task 5: Check it against production data

- [ ] **Step 1: Run the real route against production Twin, for the weeks of 2026-11-23 and 2026-11-16.**
  - Use a scratch harness kept outside the repo: Vitest, with `.env.local` loaded and the user mocked.
  - Compare the result with independent SQL:

| Number | Week of 23 Nov | Week of 16 Nov |
|---|---|---|
| Calls handled | 4 | 11 |
| Verified | 3 | 9 |
| Booked | 2 | 4 |
| Agreed vs posted | 6.9% | 0% |
| Headroom kept | 61.9% | 100% |
| Offers | 4 | 9 |
| Offers over the ceiling | 0 | 0 |
| Bookings without a verified carrier | 0 | 0 |
| `reserved_pending` bookings | 2 | 1 or more |
| Unmet lanes | Buffalo, NY · `DRY_VAN` | (none listed) |

- [ ] **Step 2: Run `npm run dev` and look at `/brief` in the browser pane** for both weeks, in production and with development added, in light and dark. Then open a loss link and check that Calls opens already filtered.
