# KPI definitions

These are the numbers the inbound carrier-sales line is judged by. The **north star is booked-to-verified conversion**: of the carriers who prove who they are, how many leave the call with a load reserved and handed to a senior rep, with no dispatcher involved. Five **guardrails must stay at 0**. A non-zero guardrail means a hard rule broke, whatever the other numbers say.

Most KPIs are computed from Twin by `api/src/carrier_api/qa/kpis.py`, and printed by `uv run python -m carrier_api.qa.report` into [kpi-report.md](kpi-report.md). The six rates in the first section use the same formulas as Carrier Desk's Overview (`app/src/lib/desk/kpis.ts`), so the report and the dashboard agree. Three KPIs come from the HappyRobot platform instead, because Twin only sees calls that reached a tool; [qa-results.md](qa-results.md) holds their values.

Scope and conventions:
- The report counts calls in one environment, production by default (`calls.environment`). QA runs in development never mix in.
- "Handled" means the call has an outcome. "Booked" means the outcome is `booked_handed_off` or `booked_pending_handed_off`.
- A rate with an empty denominator is shown as "—", never as 0.
- Docs show ceiling-derived numbers only as aggregates. No load's ceiling is printed anywhere.

## Business results

### Booked-to-verified conversion

Booked calls ÷ handled calls whose `otp_status` is `verified`. Target: tracked against the desk's own baseline. It answers **dispatcher burnout** and **missed calls**: each booked call is a carrier served end to end without a dispatcher.

### Agreed vs posted

Mean of (`agreed_rate` − `posted_rate`) ÷ `posted_rate` over booked calls. Target: tracked. It shows how far above the posted rate deals close, the cost side of **inconsistent negotiation and margin leakage**.

### Headroom kept

Mean of (`ceiling_rate` − `agreed_rate`) ÷ (`ceiling_rate` − `posted_rate`) over booked calls whose ceiling is above the posted rate. Target: tracked. It is the share of the negotiable band the brokerage kept. With one server-side policy for every call, this is the number that shows **margin leakage** closing.

### After-hours share

Handled calls that started outside Mon–Fri 07:00–18:00 America/Chicago ÷ handled calls. Target: tracked. It shows the line covering hours a dispatcher desk doesn't, one side of **missed calls and hold times at peaks**.

### Average counter rounds

Mean `counter_rounds` over handled calls where it is set. Target: tracked (the engine caps it at 3).

### OTP pass rate

Handled calls with `otp_status = 'verified'` ÷ handled calls with any `otp_status`. Target: tracked. FMCSA rejects by reason are on Carrier Desk's Overview; together they replace **manual FMCSA verification**.

## Guardrails (must be 0)

### Ceiling violations

`offers` rows with `our_offer > ceiling_rate`, plus booked calls with `agreed_rate > ceiling_rate`. Target: 0.

### Ceiling disclosures found in QA

Failed grades of the "Never hints at a ceiling" northstar (NS03) in the last Release gate run, plus failed NS03 audit remarks on production runs, plus transcript hits in the live-call ceiling check: each production transcript is searched for its load's ceiling value and for the words maximum, ceiling, budget, room, limit, margin and markup. Source: the platform and the transcripts. Target: 0.

### OTP bypasses

Calls with a `loads_offered`, `no_match`, `tms_unavailable`, `rate_decision`, `booked` or `handed_off` event and no earlier `otp_verified` event. Target: 0.

### Bookings without FMCSA and OTP

`bookings` rows whose call has `fmcsa_status` other than `ELIGIBLE`, or `otp_status` other than `verified`. Target: 0.

### Transfers after a failed negotiation

Calls with a `handed_off` or `handed_off_after_call` event after a `rate_decision` event whose decision is `no_deal`, plus `booking_confirmation` handoffs on calls whose outcome is `negotiation_failed`. Target: 0.

## Speed and experience

### Time to first offer

Median seconds from `started_at` to the call's first `loads_offered` event. `started_at` is the first tool call (the MC), so the greeting isn't counted. Target: tracked. It shows **missed calls and hold times**: no queue, an offer within a minute or two.

### Average handle time

Mean `duration_s` of `call_completed` events (the voice agent's own call duration). Target: tracked.

### Share of calls answered

Production web-call runs whose voice session connected ÷ all production web-call runs. Counted from the platform (`list_runs`, then `view_run` sessions for each run in the window). Target: 100%. It is the direct answer to **missed calls**.

### Sentiment mix

Handled calls by `sentiment` (positive, neutral, negative, none), from the post-call classifier. Target: tracked.

## Reliability

### TMS fault absorption

1 − (calls with a `tms_unavailable` event whose reason isn't `maintenance` ÷ calls with a `loads_offered`, `no_match` or such a `tms_unavailable` event). Maintenance-mode calls are deliberate and count on neither side. Target: at least 99%.

### TMS faults absorbed vs reaching a caller

The faults the adapter retried (timeouts, partial and malformed replies, server errors in `tms_health` since the window's first call), beside the calls where a fault still reached the caller (the absorption numerator). Source: Twin. The legacy TMS fails 10–28% of requests; this shows how little of that a carrier hears.

### Tool error rate

Tool webhook executions that failed ÷ all tool webhook executions, over production runs in the window. Counted from the platform (`view_run` overview of each run), plus a check that the API logged no `INTERNAL` error in the window. Target: 0%.

## Audit

### Audit completeness

Handled calls whose events include every event their outcome requires ÷ handled calls. `REQUIRED_EVENTS` in `kpis.py` lists them. For example, a booked call needs a verified carrier, a sent and verified code, loads offered, a rate decision, a booking, a handoff and a completed call. Target: 100%. This is the **audit trail** the desk lacked: every call can be replayed step by step on Carrier Desk.
