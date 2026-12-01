# Monday brief: design

Approved by Gabriel on 2026-11-30.

## Why

The review of the build said the Carrier Desk didn't look professional and gave no actionable insights. Its Overview shows numbers for today and the last 7 days, and the reader has to work out what they mean.

An ops manager opens the desk on Monday morning to decide what to do this week. The Monday brief answers that question. Every card says what happened, why it matters and what to do, and it links to the calls behind each number.

## Goals

- One new page, `/brief`, titled "Monday brief".
- It shows one week, Monday to Sunday in Chicago time, compared with the week before. By default it opens on the last complete week.
- It has five cards:
  1. Right now: the queue.
  2. Where loads were lost.
  3. Lanes we couldn't fill.
  4. Rates.
  5. Guardrails and the TMS.
- Each card has:
  - a status: Act, Watch or Good;
  - one sentence on what happened;
  - the action, with a link;
  - the calls that prove it.
- The headline numbers use the Overview's own formulas, so no number on the brief disagrees with another page.
- Few calls: counts are shown with every percentage ("2 of 3"). When the week has fewer than 20 handled calls, the page says the sample is small.

## Non-goals

- The Monday email at 7 AM. That is a pilot step.
- Recommendations written by AI. The rules are fixed and readable in code, so each one can be explained.
- Any change to Riley, the Carrier Sales API, the workflow or the Twin schema.
- Any write. The brief only reads.

## Anti-goals

The page fails, even if it works, if:

- a number on it disagrees with the Overview, Calls or Lanes for the same calls;
- it shows one load's ceiling (ceiling-derived numbers appear only as aggregates);
- it gives a recommendation that no call backs up;
- it changes how the existing pages look or behave. The one exception is that Calls now reads its filters from the URL.

## Approaches

- **Chosen: a new page computed on the server from Twin.** It has its own route, `/api/brief`, and a pure function `brief()` that reuses `tiles()`, `laneDemand()` and the Chicago time helpers. The status rules are plain code with unit tests.
- **Rejected: extending the Overview.** That would change the page the reviewers saw, and it would mix a live "today" view with a weekly review.
- **Rejected: a summary written by AI.** Its numbers can't be traced to calls, and it adds a model call and a workflow the day before the review.

## Decided

### Weeks

- A week runs from Monday 00:00 to the next Monday 00:00, Chicago time. The window is computed with `chicagoMidnight`, so it is DST-safe.
- `?week=YYYY-MM-DD` must be a Monday no later than the current week's Monday. Any other value answers 400.
- The current week is allowed and is labelled "so far".
- A call belongs to the week its `started_at` falls in. A call counts when it has an outcome, exactly as on the Overview.

### Environments

The page uses the same environment toggle as the other pages: production by default, with development added on request.

### Headline

- The headline shows calls handled, booked, conversion (booked ÷ verified) and agreed vs posted, for the week and the week before.
- These come from `tiles()`.
- The headline also counts the cards: how many say Act and how many say Watch.

### Card rules

**Right now (the queue)**

- Act: any handoff is waiting for a rep.
- Watch: handoffs are with a rep and none is waiting.
- Good: nothing is open.
- It links to the Queue.

**Where loads were lost**

- The funnel uses the Overview's stages.
- Every call that didn't book is grouped by outcome. Each outcome has a plain reason and an action:

| Kind | Outcome | Action |
|---|---|---|
| Fixable | `no_match` | send the lanes to the load team |
| Fixable | `negotiation_failed` | see the rates card |
| Fixable | `carrier_declined` | read the calls |
| Fixable | `otp_failed`, `otp_unavailable` | check the carrier's contact on file |
| Fixable | `tms_unavailable`, `booking_failed` | raise it with the TMS vendor |
| Watch | `fmcsa_unavailable`, `caller_hung_up` | none |
| Expected | `fmcsa_failed` | none: Riley turned the carrier away, as it should |
| Expected | `other` | none |

- Act: any loss is fixable. The headline names the biggest fixable reason.
- Watch: the only losses are of the Watch kind.
- Good: otherwise.
- Each reason links to Calls, filtered by that outcome and the week.

**Lanes we couldn't fill**

- It uses `laneDemand()` on the week's `no_match` and `tms_unavailable` searches whose call is in the chosen environments, and shows the top five lanes.
- Act: there is any lane.
- Good: there is none.
- It links to Lanes.

**Rates**

- It shows:
  - deals, split into those at the first offer (0 counter rounds) and those after a counter;
  - agreed vs posted, against the week before;
  - headroom kept;
  - failed negotiations, with the average gap between the carrier's last ask and our final offer.
- Act: 2 or more negotiations failed. The action is "if that gap is small, raise the last round's share in Settings".
- Watch, the first rule that matches:
  - agreed vs posted rose by 2 points or more against the week before;
  - headroom kept is below 50%;
  - 1 negotiation failed.
- Good: otherwise.

**Guardrails and the TMS**

- It counts:
  - offers over the ceiling, as an aggregate count;
  - bookings without a verified carrier;
  - bookings that needed a TMS check (`reserved_pending`);
  - calls that hit a TMS outage (maintenance aside, as on the Overview).
- Act, in this order: a guardrail broke ("open the calls now"), then a TMS fault reached a booking or a caller ("raise it with the TMS vendor").
- Good: otherwise.

### The Calls page

Calls reads `outcome`, `mc`, `from` and `to` from the URL when it opens, so the brief's links land on a filtered list. The filters still change in place, as before.

### Navigation

"Monday brief" goes second in the sidebar, after Overview. The desk still opens on the Overview.

## Left to the builder

- The visual design, within the existing components (Card, Badge, Button) and the desk's spacing.
- The exact wording of each sentence.
- Tests:
  - `brief()` and the week helpers, as unit tests;
  - the route: sign-in, Twin down, environments and week validation.
