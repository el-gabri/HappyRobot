# Carrier Desk (Ops App) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A HappyRobot App, "Carrier Desk", where ops watch the inbound carrier-sales line live and act on it: KPIs, the audit trail of every call, the senior-rep queue, carrier controls, unmet lane demand, the negotiation policy and the TMS maintenance switch.

**Architecture:** A Next.js (App Router) app in the HappyRobot-managed repo, started from the Next.js Full-Stack template, behind HappyRobot sign-in. Server route handlers read and write Twin through the org's Twin gateway (never from the browser), and call the Carrier Sales API's admin routes with an app-only admin key. All logic sits in pure TypeScript modules (KPIs, timeline, queue transitions, policy rules, lane demand), unit-tested with vitest. Pages poll their own route every 7 s. A copy of the app is mirrored into `app/` in this repo for reviewers.

**Tech Stack:** Next.js (the template's version), TypeScript, the template's HappyRobot sign-in helper, SWR, vitest, the Twin gateway (PostgREST-style REST), the Carrier Sales API admin routes (`/v1/admin/health`, `/v1/admin/tms/maintenance`).

**Spec:** `docs/superpowers/specs/2026-11-18-inbound-carrier-sales-design.md` (§13 data model, §15 App, §16 security, §17 KPIs, §20 decisions).

## Gates (Gabriel)

| Gate | Needed by | How |
|---|---|---|
| G1 Twin API gateway **Running** | Task 2 | Twin → Settings → *API gateway* shows **Failed** (checked 2026-11-20) → *Retry deploy*. If it fails again: HappyRobot support, and Task 2 rules on the fallback (the Twin REST API with an app-only key). |
| G2 App created | Task 1 | Apps → *Create App*: name "Carrier Desk", template **Next.js Full-Stack**. After G1, so the first build carries `NEXT_PUBLIC_TWIN_GATEWAY` (otherwise one redeploy picks it up). |
| G3 Local clone | Task 1 | App ⋯ → *Develop locally*: run the clone command inside `C:\Users\gabri\PycharmProjects` (folder `carrier-desk`), save *Download .env.local* at its root, run the two `git config --local` commands. |
| G4 App environment variables | Task 7 | In the app's *Environment variables* panel: `CARRIER_API_URL` and `CARRIER_ADMIN_KEY`. The key is `APP_ADMIN_KEY` from `.env` (Task 7 generates it); it never goes through chat. |

## Global Constraints

- Twin is reached only from server code: `lib/twin.ts` starts with `import "server-only"`, and no `"use client"` file imports it (docs: the gateway trusts `x-org-id` alone).
- Every route under `app/api/` requires the signed-in HappyRobot user. Without one: HTTP 401 `{"error":"unauthorized"}`.
- Every ops write records the signed-in user: `carriers.updated_by` / `negotiation_policy.updated_by` where the table has it, plus one `ops_audit` row (`actor` email, `action`, `target`, `detail`). Queue actions also append a `call_events` row (`actor` `ops`, `detail.by` = email), so they show on the call's timeline.
- Routes touch only these tables: `calls`, `call_events`, `offers`, `bookings`, `handoffs`, `carriers`, `tms_health`, `negotiation_policy`, `call_summaries`, `ops_audit`. `otp_challenges` is never read.
- Pages poll every 7 s (SWR `refreshInterval: 7000`), inside the spec's 5–10 s.
- Environment filter: **production** by default; a toggle adds development (spec §20 item 10). Calls with no outcome yet are "in progress" and are not counted as handled.
- Times are shown and bucketed in **America/Chicago**. "Today" is the Chicago calendar day. Business hours: Mon–Fri 07:00–18:00 CT (spec §17).
- Policy rules equal the API's (`negotiation/policy.py`): `0 < round1 < round2 < round3 < 1` strictly, `round_to ∈ {1, 5, 10, 25, 50}`. The page states that the 3-round cap and the ceiling are fixed in code, and that each load's targets carry a secret jitter.
- No seeded or placeholder rows: every number comes from real calls (spec §17).
- Secrets: `CARRIER_ADMIN_KEY` exists only as an App environment variable and in `.env`. `.env.local` is never committed or mirrored.
- KPI formulas (spec §17), over handled calls in the window and environment filter:

  | KPI | Formula |
  |---|---|
  | calls handled | count of calls with an outcome |
  | verified | `otp_status = 'verified'` |
  | booked & handed off | `outcome ∈ {booked_handed_off, booked_pending_handed_off}` |
  | conversion (north star) | booked ÷ verified |
  | agreed vs posted % | mean((`agreed_rate` − `posted_rate`) ÷ `posted_rate`) over booked |
  | headroom kept % | mean((`ceiling_rate` − `agreed_rate`) ÷ (`ceiling_rate` − `posted_rate`)) over booked with `ceiling_rate > posted_rate` |
  | average counter rounds | mean(`counter_rounds`) over calls where it is not null |
  | OTP pass rate | verified ÷ calls with `otp_status` not null |
  | FMCSA rejects by reason | count by `fmcsa_status` where it is not `ELIGIBLE` |
  | after-hours share | share of calls whose `started_at` is outside business hours |

  An empty denominator gives `null`, shown as "—", never 0 or NaN.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Over-broad Twin access.** A route that passes caller-supplied table names or raw query strings to the gateway would let any signed-in user read any table, `otp_challenges` included. Expected: gateway queries are built only from whitelisted parameters. *Tests:* Task 2 (`twinSelect` refuses tables outside the list), Task 4 (the calls route ignores unknown parameters).
2. **Queue races.** Two reps act on one handoff, or a stale page posts an old action. Expected: the server checks the transition. An invalid one returns HTTP 409 and writes nothing. *Test:* Task 5.
3. **Chicago day boundaries.** A call at 23:30 CT and one at 00:30 CT land on different days, whatever the UTC date; 06:59, 07:00 and 18:00 CT classify correctly. *Test:* Task 3.
4. **Development calls in production numbers.** Expected: the default filter is production only. *Test:* Task 3.
5. **Gateway down or slow.** Expected: the route answers 503 with a short message, and the page keeps the last data with a "data unavailable" banner, never zeros presented as real. *Tests:* Task 2 (error mapping), Task 3 (overview route).

## File structure

Managed repo, cloned at `C:\Users\gabri\PycharmProjects\carrier-desk` and mirrored into `app/` here:

| Path | Responsibility |
|---|---|
| `lib/types.ts` | Row types for the Twin tables above |
| `lib/twin.ts` | Server-only gateway client: whitelisted reads, inserts, updates |
| `lib/session.ts` | `requireUser()` on top of the template's sign-in helper |
| `lib/audit.ts` | `ops_audit` and `call_events` writes |
| `lib/carrier-api.ts` | Server-only client for the API's admin routes |
| `lib/time.ts` | Chicago day and business-hours helpers |
| `lib/kpis.ts` | Overview numbers from call and health rows |
| `lib/timeline.ts` | A call's timeline from its events, offers and summary |
| `lib/queue.ts` | Handoff transitions |
| `lib/policy.ts` | Policy validation |
| `lib/lanes.ts` | Unmet lane demand from `no_match` / `tms_unavailable` events |
| `app/api/**/route.ts` | One route per page (below) |
| `app/(desk)/**` | Layout with navigation and environment toggle, and the six pages |
| `tests/*.test.ts` | vitest |

This repo: `twin/schema.sql` (gains `ops_audit`), `scripts/mirror-app.sh`, `app/` (mirror), `README.md`, spec §15 and §20, roadmap.

---

### Task 1: Gates and the template

**Files:** the clone (`carrier-desk/`); `scripts/mirror-app.sh`, `app/` here.

**Interfaces:**
- Produces: the clone path; the template's sign-in helper (name and import path); its UI kit and test runner; a passing `npm run build`.

- [ ] **Step 1: Check the gates.** G1 shows *Running* on Twin → Settings. G2: the app is listed under Apps with a live URL. G3: `git -C ../carrier-desk status` is clean and `.env.local` exists (never printed). Expected: all three true.
- [ ] **Step 2: Read the template.** Record in the ledger: Next.js version, the sign-in helper (docs show `getCurrentUser` from `@/lib/auth`), the middleware that guards pages, the UI kit, and whether a test runner exists. `.env.local` must define `NEXT_PUBLIC_TWIN_GATEWAY` and `NEXT_PUBLIC_ORG_ID` (check names only).
- [ ] **Step 3: Baseline.** `npm install && npm run build`. Expected: build succeeds on the untouched template.
- [ ] **Step 4: Tooling.** Add `vitest` (and `server-only` if absent) with a `test` script, plus one smoke test (`tests/smoke.test.ts`: `expect(1 + 1).toBe(2)`). Run `npm test`. Expected: 1 passed.
- [ ] **Step 5: Mirror script.** `scripts/mirror-app.sh <clone>` copies the clone's tracked files (`git ls-files`) into `app/`, excluding `.env*`, and deletes files no longer tracked. Run it. Expected: `app/package.json` exists and `git status` here shows no `.env*` under `app/`.
- [ ] **Step 6: Commit** in the clone (`chore: test runner`) and here (`chore(app): mirror script and template baseline`). Do not push the clone yet.

### Task 2: Twin access, session and audit

**Files:** `lib/types.ts`, `lib/twin.ts`, `lib/session.ts`, `lib/audit.ts`, `tests/twin.test.ts`, `tests/session.test.ts`; here: `twin/schema.sql`.

**Interfaces:**
- Produces:
  - `twinSelect<T>(table: Table, params: Record<string, string>): Promise<T[]>`: GET `{gateway}/{table}?{params}` with `x-org-id` and `x-statement-timeout-ms: 8000`.
  - `twinInsert(table: Table, row: object): Promise<void>` and `twinUpdate(table: Table, match: Record<string, string>, patch: object): Promise<number>` (rows changed, via `Prefer: return=representation`).
  - `class TwinUnavailable extends Error` (network error, 5xx, timeout) and `class TwinRejected extends Error` (4xx, with status).
  - `requireUser(): Promise<{ email: string; name: string }>`, throwing `Unauthorized`; `unauthorized(): Response` (401 body above).
  - `audit(actor: string, action: string, target: string, detail: object): Promise<void>` and `callEvent(callId: string, type: string, by: string, detail: object): Promise<void>`.

- [ ] **Step 1: Tests first** (`tests/twin.test.ts`, fetch mocked):
  - `twinSelect("calls", {limit: "5"})` requests `{gateway}/calls?limit=5` with both headers;
  - `twinSelect("otp_challenges", {})` throws before any fetch;
  - a 503 or a rejected fetch → `TwinUnavailable`; a 400 → `TwinRejected` with status 400;
  - `twinUpdate` sends `PATCH {gateway}/handoffs?handoff_id=eq.<id>` and returns the number of rows in the response.

  `tests/session.test.ts`: with the sign-in helper mocked to return no user, `requireUser()` throws `Unauthorized`.
- [ ] **Step 2: Run.** `npm test`. Expected: the new tests fail (modules missing).
- [ ] **Step 3: Implement** the three modules and `lib/types.ts`. `Table` is the union of the ten tables in Global Constraints.
- [ ] **Step 4: Run.** `npm test`. Expected: all pass.
- [ ] **Step 5: `ops_audit` table.** Append to `twin/schema.sql`: `ops_audit(audit_id uuid pk, ts timestamp not null, actor text not null, action text not null, target text, detail jsonb)`. Apply: `cd api && uv run python -m carrier_api.twin.apply --environment production` (then `staging`). Expected: "missing: none". `query_twin`: the table exists in production.
- [ ] **Step 6: Live probe.** `npm run dev`, sign in on localhost, open a temporary route that returns `twinSelect("calls", {limit: "1", select: "call_id"})`. Expected: one row. Record the gateway's real filter and order syntax (`eq.`, `order=started_at.desc`) and whether a JWT is needed. If the gateway can't be used, record a Ruling and implement the four functions on the Twin REST API instead, with a dedicated `TWIN_API_KEY` App variable; the interfaces don't change. Remove the temporary route.
- [ ] **Step 7: Commit** (`feat: Twin access, session and audit`) in the clone, mirror, commit here (`feat(app): Twin access layer; ops_audit table`).

### Task 3: Overview

**Files:** `lib/time.ts`, `lib/kpis.ts`, `lib/carrier-api.ts`, `app/api/overview/route.ts`, `app/(desk)/page.tsx`, components; tests `tests/time.test.ts`, `tests/kpis.test.ts`, `tests/overview-route.test.ts`.

**Interfaces:**
- Consumes: Task 2.
- Produces:
  - `chicagoDay(d: Date): string` (`YYYY-MM-DD`) and `isBusinessHours(d: Date): boolean`;
  - `overview(calls: CallRow[], health: TmsHealthRow[], now: Date, envs: Env[]): Overview`, with tiles for today and the last 7 days, `funnel` (handled → verified → offered → agreed → booked), `byHour` (24 Chicago buckets), `outcomeMix`;
  - `getHealth(): Promise<ApiHealth>` (GET `/v1/admin/health` with `CARRIER_ADMIN_KEY`).

- [ ] **Step 1: Tests first.**
  - `time.test.ts` (Review Focus 3): `2026-11-20T05:30:00Z` → `2026-11-19` (23:30 CT) and `2026-11-20T06:30:00Z` → `2026-11-20`. `isBusinessHours` is false at Fri 06:59 CT, true at 07:00 and 17:59, false at 18:00 and on Saturday 10:00.
  - `kpis.test.ts`, with hand-built rows:
    - each formula in Global Constraints;
    - an empty set → every rate `null`;
    - a development call is excluded under `["production"]` and included under `["production", "development"]` (Review Focus 4);
    - a call with `outcome` null isn't handled;
    - headroom skips a booked call with `ceiling_rate <= posted_rate`.
  - `overview-route.test.ts`: no user → 401; `twinSelect` throwing `TwinUnavailable` → 503 with `{"error":"data unavailable"}` (Review Focus 5); `env` query values other than `production`/`development` are ignored.
- [ ] **Step 2: Run.** Expected: they fail.
- [ ] **Step 3: Implement.** The route fetches the last 8 Chicago days of calls (`started_at=gte.<iso>`) and the latest 60 `tms_health` rows. It calls `getHealth()` (an API failure leaves the TMS tile empty rather than failing the page), and returns `overview(...)` plus the API health.
- [ ] **Step 4: Run.** Expected: all pass.
- [ ] **Step 5: Page.**
  - Tiles: the spec §15 list, today and 7 days, and TMS health (fault rate, circuit, board age, maintenance flag).
  - Charts: funnel, calls by hour, outcome mix.
  - Environment toggle; 7 s polling; the "data unavailable" banner keeps the last data.
  - Check on localhost, signed in: the numbers match a `query_twin` count of production calls.
- [ ] **Step 6: Commit** in the clone, mirror, commit here.

### Task 4: Calls and the timeline

**Files:** `lib/timeline.ts`, `app/api/calls/route.ts`, `app/api/calls/[id]/route.ts`, `app/(desk)/calls/page.tsx`, `app/(desk)/calls/[id]/page.tsx`; tests `tests/timeline.test.ts`, `tests/calls-route.test.ts`.

**Interfaces:**
- Produces: `timeline(events: EventRow[], offers: OfferRow[], summary: SummaryRow | null): TimelineItem[]` (ordered by time; each item has `at`, `kind`, `title`, `amounts?`, `by?`).

- [ ] **Step 1: Tests first.**
  - `timeline.test.ts`:
    - the happy-path events from run `bdd10d9d-…` (carrier_verified → otp_sent → otp_verified → loads_offered → rate_decision → booked → handed_off → call_completed) give 8 items in order;
    - a `rate_decision` shows the carrier's ask and our offer;
    - an ops `call_events` row shows `by`;
    - the summary is attached last.
  - `calls-route.test.ts`:
    - `?outcome=booked_handed_off&mc=133655&env=production` maps to `outcome=eq.…&mc_number=eq.…&environment=in.(production)`;
    - unknown parameters (`table`, `select`, `otp`) are ignored (Review Focus 1);
    - no user → 401.
- [ ] **Step 2: Run.** Expected: fail.
- [ ] **Step 3: Implement.**
  - List: time, carrier, MC, lane, load, posted, agreed, rounds, outcome, sentiment. Filters: outcome, MC, date range, environment.
  - Detail: the call row, its events, offers and `call_summaries` row, and a link to `run_url`.
- [ ] **Step 4: Run.** Expected: pass.
- [ ] **Step 5: Pages, and check on localhost:** call `bdd10d9d-…` (development) and the production call `911f2f4e-…` show their full timelines.
- [ ] **Step 6: Commit**, mirror, commit here.

### Task 5: Senior Rep Queue

**Files:** `lib/queue.ts`, `app/api/queue/route.ts`, `app/api/queue/[id]/route.ts`, `app/(desk)/queue/page.tsx`; tests `tests/queue.test.ts`, `tests/queue-route.test.ts`.

**Interfaces:**
- Produces: `transition(current: HandoffStatus, action: "accept" | "confirm" | "release"): HandoffStatus | null`. The allowed moves are `waiting→accepted` (accept), `waiting|accepted→completed` (confirm) and `waiting|accepted→cancelled` (release); anything else gives `null`.

- [ ] **Step 1: Tests first.**
  - `queue.test.ts`: the full transition table, including `completed` + confirm → `null`.
  - `queue-route.test.ts`:
    - release without a reason → 400;
    - an invalid transition → 409, with no writes (Review Focus 2);
    - confirm on a `booking_confirmation` sets `handoffs.status=completed` and `completed_at`, sets `bookings.confirmed_at` and `confirmed_by` for its `booking_ref`, appends one `call_events` row (`handoff_confirmed`, `by`) and one `ops_audit` row;
    - accept sets `rep_name` to the user's name;
    - the update is conditional on the status read (`status=eq.<current>`), so a concurrent change gives 0 rows → 409.
- [ ] **Step 2: Run.** Expected: fail.
- [ ] **Step 3: Implement.** The list shows `waiting` and `accepted` handoffs (booking confirmations first, then callbacks and verification tasks) with carrier, load, rate, booking ref, age and notes.
- [ ] **Step 4: Run.** Expected: pass.
- [ ] **Step 5: Page, and check on localhost:** the waiting handoffs from the test calls are listed. Accept and then confirm the production one (LD01195). Check in Twin with `query_twin`: the handoff is `completed`, the booking has `confirmed_by`, and there is one `ops_audit` row.
- [ ] **Step 6: Commit**, mirror, commit here.

### Task 6: Carriers

**Files:** `app/api/carriers/route.ts`, `app/api/carriers/[mc]/route.ts`, `app/(desk)/carriers/page.tsx`, `app/(desk)/carriers/[mc]/page.tsx`; test `tests/carriers-route.test.ts`.

- [ ] **Step 1: Tests first** (`carriers-route.test.ts`):
  - search `?q=133655` matches `mc_number`; `?q=schneider` matches `legal_name` case-insensitively (`ilike`);
  - block without a reason → 400;
  - block sets `status=blocked`, `block_reason`, `updated_by`, `updated_at`, and appends one `ops_audit` row;
  - set-contact rejects an invalid email or a phone that isn't E.164, and on success sets `contact_source=ops_verified`;
  - no user → 401.
- [ ] **Step 2: Run.** Expected: fail.
- [ ] **Step 3: Implement.** The profile shows the FMCSA snapshot, contacts (masked by default, shown on click), status, and the calls and bookings for that MC. Actions: Block, Unblock, Set verified contact.
- [ ] **Step 4: Run.** Expected: pass.
- [ ] **Step 5: Check on localhost:** MC 133655 shows its calls and bookings. Block it with reason "test" and check with `query_twin`, then unblock. A smoke call isn't needed: the API reads `carriers` fresh on every verify (spec §7).
- [ ] **Step 6: Commit**, mirror, commit here.

### Task 7: Lanes and Settings

**Files:** `lib/lanes.ts`, `lib/policy.ts`, `app/api/lanes/route.ts`, `app/api/policy/route.ts`, `app/api/tms/route.ts`, `app/(desk)/lanes/page.tsx`, `app/(desk)/settings/page.tsx`; tests `tests/lanes.test.ts`, `tests/policy.test.ts`, `tests/settings-routes.test.ts`; here: `.env` (`APP_ADMIN_KEY`).

**Interfaces:**
- Produces:
  - `laneDemand(events: EventRow[]): { origin: string; destination: string | null; equipment: string; searches: number; last: string; reason: "no_match" | "tms_unavailable" }[]`;
  - `validatePolicy(input: unknown): { ok: true; value: Policy } | { ok: false; errors: string[] }`;
  - `setMaintenance(enabled: boolean, reason: string): Promise<ApiHealth>`.

- [ ] **Step 1: Admin key (G4).** A script appends a fresh `secrets.token_urlsafe(32)` to `ADMIN_API_KEYS` in `.env` and writes it as `APP_ADMIN_KEY`, echoing nothing. Run `./scripts/deploy.sh`, then `smoke.sh`. Expected: 4/4. Gabriel then sets `CARRIER_API_URL` and `CARRIER_ADMIN_KEY` in the App's panel and downloads `.env.local` again.
- [ ] **Step 2: Tests first.**
  - `lanes.test.ts`: two `no_match` events for the same Chicago → Dallas reefer lane and one `tms_unavailable` give two rows with the right counts, ordered by searches.
  - `policy.test.ts`: accepts 0.4/0.7/0.9/5; rejects non-increasing values, 0, 1, 1.2, a string, and `round_to` 3.
  - `settings-routes.test.ts`:
    - PUT `/api/policy` with invalid values → 400, nothing written;
    - a valid PUT writes the `default` row with `updated_by` and one `ops_audit` row;
    - POST `/api/tms` `{enabled:true, reason}` calls the API with `Bearer CARRIER_ADMIN_KEY` and writes `ops_audit`, and a reason is required to switch it on;
    - no user → 401 on every route.
- [ ] **Step 3: Run.** Expected: fail.
- [ ] **Step 4: Implement** both pages. Settings shows the jitter and fixed-rules copy (Global Constraints) and the current TMS state from `/api/tms`.
- [ ] **Step 5: Run.** Expected: pass.
- [ ] **Step 6: Check on localhost:**
  - Lanes lists the Richmond, VA dry van search from the maintenance test call.
  - Switch maintenance on, check the API health shows `forced_open`, then switch it off.
  - Change round 1 to 0.41, check the API's policy within 30 s (`/v1/admin/health` or a `query_twin` read), then put it back to 0.40.
- [ ] **Step 7: Commit**, mirror, commit here.

### Task 8: Deploy, verify live, document

**Files:** the clone (push); here: `app/`, `README.md`, spec §15 and §20, roadmap.

- [ ] **Step 1: Suite and build.** `npm test && npm run build` in the clone. Expected: all green.
- [ ] **Step 2: Deploy.** `git push` from the clone (this deploys; Gabriel's OK covers it as part of this plan). Wait for the build in the app's build history. Expected: *Ready*, with the commit matching HEAD.
- [ ] **Step 3: Live check, signed in, in Chrome:**
  - all six pages load real data;
  - the environment toggle changes the Overview numbers;
  - a page left open updates within 10 s after a `query_twin`-visible change (for example, accept a handoff from a second tab);
  - signed out, the app redirects to sign-in, and `curl` on `/api/overview` gives 401.
- [ ] **Step 4: Security check.** Search the deployed JS bundle (the page's `_next/static` scripts) for the gateway host. Expected: the host may appear (it is a `NEXT_PUBLIC_` variable), but no client code calls it, which is confirmed by the browser's network log while using every page.
- [ ] **Step 5: Mirror and document.**
  - Run the mirror.
  - README: the app's URL and how to run it locally.
  - Spec §15: "as built" notes, including any rulings from Tasks 1–7.
  - §20: the KPI-in-TypeScript decision below.
  - Roadmap: Plan 3 done.
  - Commit `docs: Carrier Desk live`.

## Decision recorded by this plan

The spec lists Twin views (`v_kpi_daily`, `v_funnel`, `v_calls_by_hour`, `v_lane_demand`). This plan computes the same numbers in `lib/kpis.ts` and `lib/lanes.ts` instead. With TypeScript, each definition lives in one unit-tested place; SQL views can't be tested here without a database. Volumes are small (hundreds of calls a week). If Plan 4's KPI report needs SQL, it can add views then, from the same formulas.
