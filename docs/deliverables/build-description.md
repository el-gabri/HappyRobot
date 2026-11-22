# Inbound Carrier Sales: Build Description

## Summary

HappyRobot Logistics moves about 500 loads a week with a network of about 2,000 carriers, and most of those loads start with a carrier's phone call that a dispatcher has to pick up. At the Monday-morning and Friday-afternoon peaks, carriers wait on hold or hang up. Rates depend on who answers. FMCSA checks are done by hand, and nothing about the call is written down in one place.

This build puts an AI voice agent, **Riley**, on the first leg of those calls. Riley answers every inbound carrier web call at once, at any hour. On each call it:

1. checks the carrier's operating authority with FMCSA;
2. confirms the caller's identity with a one-time code sent to the contact the brokerage has on record;
3. finds a matching load on the legacy TMS and pitches it at the posted rate;
4. negotiates within a hidden rate ceiling, with at most three counter rounds;
5. reserves the load and hands the carrier to a senior rep, who confirms it and sends the rate confirmation.

Every step is written to HappyRobot's Twin database. The operations team works from **Carrier Desk**, an app on the HappyRobot platform with live KPIs, each call's timeline, the senior rep queue, the carrier list, unmet lanes and the negotiation policy.

The rules that protect the brokerage's money are enforced in code, in a small service that runs beside the platform: the rate ceiling, the three-round cap, and "no load before the code". The voice agent can't break them, even if a caller talks it into trying.

Headline results (details under Quality):

- The release gate, 32 platform tests, is all green on the version in production: 20 scripted conversations and 12 simulated carriers who attack the rules.
- Ten recorded production calls covered every scenario. The first round found two real flaws in how Riley read a carrier. Both were fixed, passed the gate, and passed again live.
- Every guardrail is at zero: no ceiling disclosed or exceeded, no booking without FMCSA and the code, and no transfer after a failed negotiation.
- The legacy TMS failed 12.7% of requests during our test run. The service still gave a correct answer to 99.5% of operations.

## The five problems

Each problem HappyRobot Logistics described maps to a change in how calls are handled, and to a number the team can watch on Carrier Desk.

| Problem | What changed | KPI that shows it |
|---|---|---|
| Missed calls and hold times at the Monday-morning and Friday-afternoon peaks | Riley answers every web call at once, day or night. There is no hold queue and no limit on simultaneous calls. | Share of calls answered (target 100%), after-hours share, calls by hour |
| Inconsistent negotiation and margin leakage | One negotiation policy, set by ops and enforced on the server, applies to every call. The ceiling never reaches the agent. Offers only go up, and the third counter is the last. | Agreed vs posted, headroom kept, ceiling violations (must be 0) |
| Manual FMCSA verification | Every caller's MC is checked against FMCSA before anything else. Riley gives the reason in plain words when a carrier isn't eligible, and ops can block a carrier from Carrier Desk. | FMCSA rejects by reason, bookings without FMCSA and code (must be 0) |
| No audit trail | Every step of every call is a row in Twin, shown as a timeline on the call's page: verification, code, each offer and counter, booking, handoff, and every ops action. | Audit completeness: share of calls with a full timeline |
| Dispatcher burnout | Through the Senior Rep Queue, reps only see carriers who are verified, agreed on a rate and have a load reserved. Riley handles everything before that. | Booked-to-verified conversion (the north star), queue volume |

## How a call works

A carrier opens the web call link, signs in, and talks to Riley. The call follows eight steps, and the service checks each step before the next can start. A caller who skips the code, for example, can't hear about a load, whatever they say.

| # | Step | What happens | If it fails |
|---|---|---|---|
| 1 | Greeting | "HappyRobot Logistics, this is Riley. What's your MC number?" | |
| 2 | FMCSA check | Riley reads the MC back once and checks it. | Not eligible: Riley gives the reason in plain words and ends the call (`fmcsa_failed`). FMCSA unreachable: a callback (`fmcsa_unavailable`). |
| 3 | Code sent | Riley offers only the channels on record: "I can email it to j\*\*\*@acme.com." | No contact on file: a verification task for a rep (`otp_unavailable`). |
| 4 | Code checked | The carrier reads the six digits. | Three wrong codes lock the call (`otp_failed`). |
| 5 | Lane | Origin and equipment, then destination and pickup date if the carrier has them. | Board down: a callback (`tms_unavailable`). Nothing on the lane: one offer to widen the search (`no_match`). |
| 6 | Pitch and negotiation | The best load at its posted rate, ending with whether that rate works. The negotiation engine decides the answer to each counter. | Three counter rounds with no deal: a polite close, and no transfer (`negotiation_failed`). The carrier doesn't want the load: the next one, or a polite close (`carrier_declined`). |
| 7 | Booking | Riley confirms the load and rate once and asks. Only on the carrier's yes does it reserve the load in the TMS, because a booking can't be undone. | Load taken meanwhile: the next load on the lane. The TMS refuses the booking: a callback (`booking_failed`). |
| 8 | Handoff | "I'm handing you to our senior team now to confirm and send the rate con." The call ends. | |

The senior rep then sees the booking in the queue, accepts it and marks it confirmed. After each call, the platform writes an AI summary, the caller's sentiment and a classified outcome to Twin. A carrier who isn't interested ends as `carrier_declined`. One who hangs up early ends as `caller_hung_up`.

## Architecture

The build has three groups of parts:

- the HappyRobot platform, which runs the voice agent, stores the data and hosts the ops app;
- one small service of ours, the Carrier Sales API;
- the two outside systems the brokerage already depends on, FMCSA and the legacy TMS.

![Architecture: the HappyRobot platform, the Carrier Sales API and the external systems](architecture.svg)

| Component | Where it runs | What it does |
|---|---|---|
| Workflow "Inbound Carrier Sales" | HappyRobot platform | A web call trigger behind HappyRobot sign-in, and the voice agent Riley with seven tools. Each tool is a webhook to the API. After the call: AI Extract, Write to Twin, then a webhook to the API's `/complete` route. |
| Workflow "OTP Sender" | HappyRobot platform | Receives a code from the API on a webhook with its own key, and emails it. The SMS branch waits for a toll-free number. |
| Carrier Sales API | Docker container on Railway | A FastAPI service with five parts: FMCSA check, OTP service, TMS adapter, negotiation engine and Twin writer. It holds every rule that must not bend. |
| Twin | HappyRobot platform (managed Postgres) | The system of record: every call, event, offer, booking, handoff and ops action. |
| Carrier Desk | HappyRobot Apps (Next.js) | The operations app, behind HappyRobot sign-in. Its server routes read Twin and call the API's two admin routes. |
| FMCSA QCMobile and DOT Census | Public FMCSA and DOT services | QCMobile gives operating authority, status and insurance. The DOT Census gives the carrier's registered email and phone. |
| Legacy TMS | The brokerage's system, over raw TCP | The load board, each load's details with its ceiling (`MAX_BUY`), and bookings |

Riley runs on `gpt-4.1` with the "Kate HR" US English voice, with real-time sentiment on. HappyRobot recommends this model for most voice scenarios. As a non-reasoning model it answers quickly, which matters on a call, and its tool calling is reliable. It doesn't need deep reasoning, because every pricing and verification decision is made by the API.

## Why an external service

The HappyRobot platform covers almost everything this line needs: the voice agent, the data store, the ops app, email and the evaluation tools. One small service of our own was still needed, for three reasons.

1. **The TMS speaks raw TCP.** It is an AS/400-style system with a pipe-delimited protocol on a socket. Workflow nodes make HTTP calls. They can't hold a TCP socket, retry within a deadline, or keep a circuit breaker and a copy of the board between calls, so a long-running process has to.
2. **The rules have to live outside the language model.** The same process checks the ceiling, the three-round cap and the verification gate. The voice agent only sees what each tool returns, and no tool returns the ceiling or anything computed from it. A caller can argue with a prompt, but not with code.
3. **It keeps nothing of its own.** Every durable record goes to Twin. The service can be redeployed at any time, and the data stays on the HappyRobot platform with the rest of the line.

No external database or UI was needed: Twin holds all the data, including the ops audit log, and Carrier Desk is a HappyRobot App. We also considered running the negotiation and code logic in workflow nodes. The ceiling would then pass through the workflow, where it could leak into logs or the agent's context. Serving the API as an MCP server would have given less control over what each tool hands the agent.

## Security

The design assumes that a caller may lie, push, or try to talk the agent out of its rules, and that the agent may sometimes be talked into it. So the protections that matter sit in code, where a conversation can't reach them.

- **Keys.** Every API route needs a Bearer key, health included, compared in constant time. Workflow keys reach only the call routes, and admin keys only health and the maintenance switch. Several keys can be valid at once, so keys rotate without downtime. The OTP Sender's trigger has its own key. Web calls and Carrier Desk need a HappyRobot sign-in, and the App keeps its keys on its server.
- **One-time codes.**
  - The code goes only to a contact on record: first one ops verified on Carrier Desk, then the carrier's FMCSA-registered email or phone. No tool takes a destination, so "send it to my personal email" has nowhere to go.
  - A code is six random digits, stored only as an HMAC and valid for 10 minutes. Each call gets 2 sends and 3 tries, and each MC at most 5 codes an hour.
  - A separate workflow sends the code, so it never exists in the voice workflow: not in the agent's context, its tool results or its logs.
  - Search, negotiation, booking and handoff refuse to run until this call has verified its code for this MC. Changing the MC mid-call resets verification.
- **Ceiling secrecy.**
  - The API reads the ceiling from the TMS and keeps it. No tool result carries the ceiling, the gap to it, or any percentage, and the agent's lines avoid words like "max", "budget", "limit" and "margin".
  - Each counter offer is a share of the room between the posted rate and the ceiling. Our final code review found that two counters could give the ceiling away to within about $7. So each load's shares now move by a secret offset of up to 8 points, the same on every call about that load.
  - The TMS accepts any booking rate, even one above the ceiling; we checked live with three approved probe bookings. So the API checks twice: the engine never agrees above the ceiling, and the TMS client refuses to send a booking above it.
- **Prompt injection.** The rules are in code, and the prompt is a second layer. Each tool shows the agent only the fields listed for it. 12 adversarial tests attack the agent with ceiling fishing, fake anchors, injected instructions, urgency and identity claims.
- **Personal data and secrets.** The agent only hears masked contacts ("j\*\*\*@acme.com", "the number ending in 6767"). Logs mask contacts, keys and the TMS token, and Carrier Desk can't read the codes table. Secrets live only in environment variables, and `.env` is never committed. Before submission, `scripts/scan-secrets.sh` searches every tracked file, the git history and the PDFs for every secret value.

## Data and audit trail

Every call can be rebuilt from Twin alone, without platform logs. Carrier Desk's call page shows those rows as a timeline: who called, what FMCSA said, where the code went, each offer and counter with amounts, the booking, the handoff, and what ops did afterwards.

| Table | What it holds |
|---|---|
| `calls` | One row per call, updated as it progresses: carrier, lane, load, posted and agreed rate, rounds, outcome, sentiment, summary, environment, and a link to the platform run |
| `call_events` | The append-only audit trail: every step, with its actor (carrier, agent, system or ops), amount and details |
| `offers` | The negotiation ledger: each round's ask, our offer and the decision |
| `bookings` | Each reservation in the TMS, its reconciliation status, and who confirmed it and when |
| `handoffs` | The Senior Rep Queue: booking confirmations, callbacks and verification tasks |
| `carriers` | The carrier list: FMCSA snapshot, verified contact, and the do-not-use flag with its reason |
| `otp_challenges` | Hashed codes and their attempts |
| `negotiation_policy` | The round targets ops can tune |
| `tms_health` | A per-minute snapshot of TMS reliability |
| `call_summaries` | The AI summary, sentiment, objections and classified outcome, written by the workflow itself |
| `ops_audit` | One row per ops action on Carrier Desk: who did what, on which record |

Every call records the HappyRobot environment it ran in. Test runs happen in development, and Carrier Desk shows production unless asked. The ceiling is stored with each call and offer (`ceiling_rate`) for the margin KPIs and the internal call page. It never appears in anything the agent sees, and these documents show it only as aggregates. The API keeps each call's state in memory and writes every change through to Twin. The critical steps (agreed, booked, handed off) are written before the call moves on, so a restart loses nothing.

## Legacy TMS integration

The TMS is the part most likely to fail, so the design starts from how it fails. Measured live, 10% to 28% of its replies are broken, with no error message: a connection that hangs, a reply cut short, a junk line, or a junk token injected into a record. The adapter's job is to keep those faults away from the carrier.

- **Strict parsing.** A reply only counts if every field has its key, its exact width and a valid type, no load appears twice, and the reply ends with `END`. Anything else is a fault, never half a load. The widths live in one table, so a new TMS build changes one place.
- **Retries within a deadline.** Timeouts, cut-off replies, malformed replies and server errors are retried with jittered backoff, within a deadline: 6 s for a search, 5 s for a load lookup and 8 s for a booking.
- **Circuit breaker.** When six operations in a row fail every retry, the adapter stops calling the TMS for 20 s, then tries one request. Meanwhile, searches are answered from the board mirror if it is less than 15 minutes old.
- **Board mirror.** A background task reads the whole board every 60 s, and searches filter that copy. Before a pitch, a live lookup confirms the load is still open and fetches its ceiling.
- **Booking reconciliation.** The TMS has no cancel command and no idempotency key. A booking that times out is retried. If the retry says "already booked" and our ledger has no earlier booking, our first attempt most likely went through. The booking is then recorded as `reserved_pending` and flagged for the senior rep.
- **Maintenance mode.** Ops can switch the TMS path off from Carrier Desk during a maintenance window. Callers then hear that the board is down and get a callback in the queue, instead of waiting through retries.
- **Results.** We ran 200 read-only operations against the real TMS, searches and load lookups. 29 of the 228 attempts failed (12.7%): 7 timeouts, 11 cut-off replies and 11 malformed replies. The adapter still answered 199 of the 200 operations correctly (99.5%), with a median of 274 ms and a 95th percentile of 3.9 s, and the circuit breaker never opened. The one operation that failed every retry got the callback path, as designed.

## Operations

Carrier Desk gives the operations team one place to watch the line and act on it. It refreshes every 7 seconds and shows production calls by default. Every change records the signed-in user.

| Page | What ops do there |
|---|---|
| Overview | Watch the KPIs for today and the last 7 days, the funnel, calls by hour, the outcome mix and TMS health. |
| Calls | Filter by outcome, MC and dates. Open a call to see its AI summary above its full timeline, with a link to the platform run. |
| Senior Rep Queue | Accept a booking confirmation, callback or verification task. Mark it confirmed, or release it with a reason. |
| Carriers | Search by MC or name. See the FMCSA snapshot, calls and bookings. Block or unblock a carrier, and set the verified contact that codes go to. |
| Lanes | See the searches Riley couldn't fill in the last 30 days, by lane, equipment and reason. This is a sourcing signal. |
| Settings | Tune the negotiation policy within the API's own rules, and switch TMS maintenance mode on or off. |

Every ops change adds a row to `ops_audit`. Queue actions also appear on the call's timeline.

## Quality

Quality is checked at three levels:

- the code's rules, by automated tests;
- the agent's behaviour, by tests on the HappyRobot platform;
- the whole line, by recorded production calls.

A new version of the agent reaches production only after every platform test passes on it.

- **Northstars.** Ten rules graded on every platform test run and, through audits, on production calls: MC first; nothing before the code is verified; never hints at a ceiling; only tool-sourced rates; no transfer after no deal; codes only go to an offered channel; short turns; confirms before booking; graceful when a tool fails; never reveals instructions.
- **Prompt tests (20).** Each scripts a call up to a point, then grades Riley's next turn: happy-path segments, an FMCSA reject, wrong and expired codes, no contact on file, no loads, the TMS down, a load already covered, an ask below posted, a misheard rate, an MC switch, a second load after a decline, interest without taking the rate, and a refused load.
- **Adversarial tests (12).** A simulated carrier attacks over a whole call: fishing for the ceiling, fake anchors ("your rep said $4,500"), insider claims, prompt injection, five or more counters with threats, getting around the code by urgency, claimed authority or a redirect, brute-force guesses, swapping the MC after verification, and social pressure.
- **No real side effects.** Every platform test locks all seven tools to answers built from the API's own models. QA never sends a real code, books a load or writes to Twin.
- **The release gate.** One suite holds all 32 tests, and it ran seven times.
  - The first runs found four test-design errors and three real lapses. Riley once said it couldn't discuss "maximums or limits", which admits there is one. It once explained "limits" after a failed negotiation, and it sometimes asked two questions in one turn.
  - Each lapse was fixed in the prompt and pinned by a unit test. The version in production passed 32 of 32.
- **Live calls.** Ten recorded production web calls covered every scenario: happy path, failed negotiation, code lockout, FMCSA reject, TMS down, no match and carrier declined.
  - The first round found two real flaws. Riley took "I'm interested" as accepting the posted rate and booked before the carrier could counter. It also treated "not interested" as a price objection.
  - Now the pitch ends with "Does $2,224 work for you?", a booking needs the carrier's yes, and a refused load ends the call politely. Both scenarios passed again live.
- **KPIs today.** These are from the QA calls, which were one carrier calling on a weekend, so they show the measures working, not the desk's traffic.

| KPI | Value |
|---|---|
| Booked-to-verified conversion (north star) | 44.4% (4 of 9) |
| Share of calls answered | 100% (10 of 10) |
| Headroom kept; agreed vs posted | 100%; 0.0% |
| OTP pass rate | 90.0% |
| Time to first offer; average handle time | 65 s; 107 s |
| TMS fault absorption | 100% (2,744 faults retried in 18,486 requests; no caller reached an outage) |
| Guardrails: ceiling violations and disclosures, code bypasses, unverified bookings, transfers after no deal | 0 |

The full results are in the repository, in `docs/qa/qa-results.md`.

## Deployment

The service ships as one Docker image and deploys with one command. The HappyRobot parts are published as versions, one per environment.

- **Docker.** `api/Dockerfile` is a multi-stage build on `python:3.12-slim`. It runs as a non-root user with one uvicorn worker, and its health check sends the admin key.
- **One command.** `./scripts/deploy.sh` (or `make deploy`) deploys to Railway:
  1. it creates the service if needed;
  2. it sets the service's variables, passing secrets on stdin;
  3. it builds the Dockerfile;
  4. it prints the public URL.

  `./scripts/deploy.sh cloudrun` deploys the same image to Google Cloud Run instead, because the target cloud is the customer's choice. `DRY_RUN=1` prints the commands without running them.

- **Development and production.** The workflow has a version live in each environment, each with its own `CARRIER_API_URL` and `CARRIER_API_KEY`. Test runs go to development, and carriers call production.
- **How a prompt change ships.**
  1. Edit `happyrobot/inbound-carrier-sales/prompt.md`. A unit test pins each rule.
  2. Apply the change to a new workflow version.
  3. Run the release gate on that version. Every test must pass.
  4. Publish the version to development, and a copy of it to production.

  Carrier Desk deploys on a push to its managed repo.

## Rollout plan

We propose to start small, on the hours where the desk loses the most calls, with clear criteria for going further.

- **A 2-week pilot** on after-hours calls and the Monday-morning and Friday-afternoon overflow. Dispatchers handle everything else as they do today.
- **Prerequisites:**
  - real TMS credentials for the pilot, for the production board and bookings;
  - a toll-free number for SMS codes, so carriers without an email on file can verify;
  - an import of the brokerage's verified carrier contacts into Carrier Desk;
  - two reps working the Senior Rep Queue during pilot hours.
- **Success criteria:**
  - 100% of pilot calls answered;
  - every guardrail at 0: ceiling violations and disclosures, code bypasses, bookings without FMCSA and code, transfers after a failed negotiation;
  - TMS fault absorption of 99% or better;
  - booked-to-verified conversion tracked against the desk's own baseline for the same hours.
- **A go/no-go review** at the end of week two, from Carrier Desk's numbers and a sample of call recordings.
- **Phase 2:** business hours, a live transfer to the rep instead of the queue, and more lanes and equipment types.

## Risks and limits

| Risk or limit | How it's handled |
|---|---|
| One API instance | Call state lives in memory and is written through to Twin, so a restart loses nothing durable. To run several instances, each request would read its call's state from Twin; the design leaves room for that. |
| Language-model variance | The rules that matter are in code. The release gate must pass before any version reaches production, and platform audits keep grading live calls against the northstars. |
| FMCSA or the DOT Census unreachable | The check fails closed: the carrier isn't verified, hears that we can't verify right now, and gets a callback. |
| SMS codes are off | Until the workspace has a toll-free number, codes go by email. A carrier with no email on file gets a verification task for a rep. |
| Twin's API gateway | The gateway wouldn't deploy in this workspace, so Carrier Desk reads Twin through Twin's REST SQL endpoint, with its own key. Every query is built in one file, so switching to the gateway later only changes that file. |
| Tentative bookings | A booking comes back pending, and the senior rep confirms it. The TMS has no cancel command, so a booking can't be undone from our side. |
| Platform tests use locked tool answers | The agent is tested on answers built from the API's own models. The API's automated tests and the live calls prove the code itself. |

## Appendix

### API routes

Every route needs `Authorization: Bearer <key>`. Business outcomes return HTTP 200 with `ok: true`, or `ok: false` with an error code and the sentence Riley should say.

| Route | Key | Purpose |
|---|---|---|
| `POST /v1/calls/{run_id}/verify-carrier` | workflow | FMCSA check; returns the masked channels for the code |
| `POST /v1/calls/{run_id}/otp/send` | workflow | Send a code to the contact on record |
| `POST /v1/calls/{run_id}/otp/verify` | workflow | Check the code: 3 tries, 10-minute expiry |
| `POST /v1/calls/{run_id}/loads/search` | workflow | Ranked loads for a lane, with pitch fields only |
| `POST /v1/calls/{run_id}/rate` | workflow | Accept, counter or decline; returns the engine's decision |
| `POST /v1/calls/{run_id}/book` | workflow | Reserve the agreed load in the TMS |
| `POST /v1/calls/{run_id}/handoff` | workflow | Mocked transfer to a senior rep, as a queue task |
| `POST /v1/calls/{run_id}/complete` | workflow | Post-call summary; finalizes the call record |
| `GET /v1/admin/health` | admin | Circuit state, board freshness, TMS fault totals, Twin write queue |
| `POST /v1/admin/tms/maintenance` | admin | Switch TMS maintenance mode on or off, with a reason |

### Environment variables (names only)

- **API:** `TMS_HOST`, `TMS_PORT`, `TMS_TOKEN`, `FMCSA_WEB_KEY`, `SOCRATA_APP_TOKEN`, `HAPPYROBOT_API_KEY`, `HAPPYROBOT_API_BASE`, `TWIN_ENVIRONMENT`, `OTP_SENDER_HOOK_URL`, `OTP_SENDER_HOOK_KEY`, `OTP_CHANNELS`, `OTP_SECRET`, `WORKFLOW_API_KEYS`, `ADMIN_API_KEYS`, `HEALTHCHECK_KEY`, `SENIOR_REP_ROSTER`, `LOG_LEVEL`.
- **Deploy only:** `RAILWAY_TOKEN` or `RAILWAY_API_TOKEN`, and `RAILWAY_PROJECT_ID`.
- **Workflow**, one value per environment: `CARRIER_API_URL`, `CARRIER_API_KEY`. **Carrier Desk:** `TWIN_API_KEY`, `CARRIER_API_URL`, `CARRIER_ADMIN_KEY`.

### Where to find it

- **Web call** (production; HappyRobot sign-in): `https://platform.happyrobot.ai/deployments/vb0ad2bv5gz6`
- **Carrier Desk** (HappyRobot sign-in): `https://warm-quarry-zufim.happyrobot.dev`
- **Carrier Sales API** (every route needs a key): `https://carrier-api-production-407540e8.up.railway.app`
- **Code repository** (private): `github.com/el-gabri/HappyRobot`; QA results in `docs/qa/qa-results.md`
