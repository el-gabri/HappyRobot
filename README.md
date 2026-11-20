# HappyRobot Logistics — Inbound Carrier Sales

Automates the first leg of HappyRobot Logistics' inbound carrier calls on the HappyRobot platform. A carrier calls in on a web call and the voice agent:
1. checks the carrier against FMCSA;
2. sends a one-time verification code to the carrier's contact on record;
3. pitches a matching load from the legacy TMS;
4. negotiates within a hidden rate ceiling (at most 3 counter rounds);
5. reserves the load and hands the carrier to a senior rep (mocked, since web calls can't transfer).

Every step is recorded in Twin and surfaced to operations in a HappyRobot App.

This repository contains the **Carrier Sales API**: the service that holds every rule which must never be bent (rate ceiling, round cap, verification gate) and wraps the unreliable legacy TMS. The voice agent only gathers answers and relays the API's decisions, so the ceiling and the verification code never reach it.

- Design: [`docs/superpowers/specs/2026-11-18-inbound-carrier-sales-design.md`](docs/superpowers/specs/2026-11-18-inbound-carrier-sales-design.md)
- Build plans: [`docs/superpowers/plans/`](docs/superpowers/plans/)
- Live: the API at `https://carrier-api-production-407540e8.up.railway.app`, and the voice agent's web calls (HappyRobot sign-in): production `https://platform.happyrobot.ai/deployments/vb0ad2bv5gz6`, development `https://platform.happyrobot.ai/deployments/development/vb0ad2bv5gz6`. Workflow ids and as-built notes: [`happyrobot/README.md`](happyrobot/README.md).

## Architecture

```
Carrier (browser) ──web call──▶ HappyRobot workflow "Inbound Carrier Sales"
                                  │  Inbound Voice Agent (prompt + tools)
                                  │    tool → Webhook ──Bearer──▶ Carrier Sales API (this repo, Docker)
                                  │                                ├─ FMCSA QCMobile + DOT Census (HTTPS)
                                  │                                ├─ Legacy TMS adapter (raw TCP)
                                  │                                ├─ OTP service ──▶ HappyRobot "OTP Sender" workflow ──▶ Email / SMS
                                  │                                ├─ Negotiation engine (ceiling never leaves)
                                  │                                └─ Twin writer (REST, write-through) ──▶ Twin (Postgres)
                                  └─ post-call: AI Extract ▶ Write to Twin ▶ Webhook /complete ──▶ API
Ops manager ──sign-in──▶ HappyRobot App "Carrier Desk" ──server routes──▶ Twin gateway
```

| Concern | Where |
|---|---|
| Legacy TMS wire protocol (strict fixed-width parser, fault detection) | `api/src/carrier_api/tms/protocol.py`, `schema.py` |
| Retries, deadlines, circuit breaker, maintenance mode | `api/src/carrier_api/tms/client.py`, `circuit.py` |
| Board mirror (60 s refresh, degraded fallback, ranked search) | `api/src/carrier_api/tms/board.py` |
| FMCSA authority + registered contact (DOT census) | `api/src/carrier_api/fmcsa/` |
| One-time codes (hashed, expiring, rate-limited) | `api/src/carrier_api/otp/` |
| Negotiation engine (property-tested ceiling invariants) | `api/src/carrier_api/negotiation/engine.py` |
| Booking reconciliation, mocked senior-rep queue | `api/src/carrier_api/booking/` |
| Call state machine, guards, idempotent replay | `api/src/carrier_api/calls/state.py` |
| HTTP routes for the agent's tools, and admin routes | `api/src/carrier_api/calls/routes.py`, `admin/routes.py` |
| Twin client, ordered writer, schema | `api/src/carrier_api/twin/`, [`twin/schema.sql`](twin/schema.sql) |
| Fault-injecting fake TMS (tests and offline runs) | `api/src/fake_tms/` |

## API

All routes need `Authorization: Bearer <key>`; there are no unauthenticated routes. Every business outcome returns HTTP 200 with `{"ok": true, …}` or `{"ok": false, "error": {"code", "message", "say_hint"}}`, so a HappyRobot webhook step never fails on a business "no". `say_hint` is the sentence the agent should say.

| Route (workflow key) | Purpose |
|---|---|
| `POST /v1/calls/{run_id}/verify-carrier` | FMCSA check; returns masked channels for the code |
| `POST /v1/calls/{run_id}/otp/send` | send a code to the contact on record (`email` or `sms`) |
| `POST /v1/calls/{run_id}/otp/verify` | check the code (3 attempts, 10-minute expiry) |
| `POST /v1/calls/{run_id}/loads/search` | ranked loads for a lane; pitch fields only |
| `POST /v1/calls/{run_id}/rate` | accept / counter / decline; the engine's decision |
| `POST /v1/calls/{run_id}/book` | reserve the agreed load in the TMS |
| `POST /v1/calls/{run_id}/handoff` | mocked transfer to a senior rep (queued task) |
| `POST /v1/calls/{run_id}/complete` | post-call summary; finalizes the call record |
| `POST /samples/v1/calls/{run_id}/<route>` | Tool Call Result samples for the HappyRobot editor: every field the tool may show; reads and changes nothing ([why](happyrobot/README.md#tool-call-results)) |

| Route (admin key) | Purpose |
|---|---|
| `GET /v1/admin/health` | circuit state, board freshness, TMS fault totals, Twin queue |
| `POST /v1/admin/tms/maintenance` | `{"enabled": true}` switches the TMS path into callback mode |

Headers: `X-Call-Environment` (`development`, `staging` or `production`; it tags the call so QA runs stay apart from production) and, optionally, `X-Call-Run-Url`.

## Run it

Prerequisites: [uv](https://docs.astral.sh/uv/), Docker, and a `.env` built from [`.env.example`](.env.example).

```bash
cd api && uv run pytest -q
```

```bash
cd api && LIVE_TMS=1 uv run pytest -m live -v -s
```

```bash
docker compose up --build -d
```

```bash
./scripts/smoke.sh http://localhost:8000
```

1. The unit and integration suite (`pytest -q`) runs against the fake TMS.
2. The contract tests (`-m live`) run against the real legacy TMS.
3. Docker Compose runs the API offline against the fake TMS, with 20% injected faults.
4. The smoke script checks auth, health, and a live FMCSA verification.

## Deploy (single command)

```bash
./scripts/deploy.sh
```

This deploys to Railway (the default). It runs the Railway CLI through `npx` and authenticates with a token kept in `.env`: either `RAILWAY_TOKEN`, a project token, or `RAILWAY_API_TOKEN`, an account token. With an account token, the first deploy creates the Railway project and saves its id in `.env` as `RAILWAY_PROJECT_ID`, so later deploys reuse it. It then:
1. creates the `carrier-api` service if needed;
2. sets the service variables, passing secrets on stdin;
3. builds `api/Dockerfile`;
4. prints the public URL.

**Live deployment:** `https://carrier-api-production-407540e8.up.railway.app`, in Railway project `carrier-sales`, service `carrier-api` (one instance). Every endpoint needs a bearer key; `./scripts/smoke.sh <url>` checks a deployment. The TMS token carries five test bookings from 2026-11-19: three rate-rule probes (spec §3) and two from the first development test calls (LD01207, LD01164).

`./scripts/deploy.sh cloudrun` deploys the same image to Google Cloud Run instead, because the target cloud is the customer's choice. `DRY_RUN=1` prints the commands without running them.

## Configuration

| Variable | Required | Purpose |
|---|---|---|
| `TMS_HOST`, `TMS_PORT`, `TMS_TOKEN` | token | Legacy TMS socket and credential |
| `FMCSA_WEB_KEY` | yes | FMCSA QCMobile key |
| `HAPPYROBOT_API_KEY` | yes | Twin REST API |
| `HAPPYROBOT_API_BASE`, `TWIN_ENVIRONMENT` | no | Default `https://platform.happyrobot.ai/api/v2`, `production` |
| `OTP_SENDER_HOOK_URL` | for codes | Webhook trigger URL of the "OTP Sender" workflow |
| `OTP_SENDER_HOOK_KEY` | for codes | That trigger's own key, sent as `x-api-key` (the org API key is never sent there) |
| `OTP_CHANNELS` | no | Channels callers are offered: `email`, `sms`, or both (default both). `email` until the workspace has a toll-free number for SMS |
| `OTP_SECRET` | yes | HMAC key for hashing codes; also derives the negotiation-jitter key |
| `WORKFLOW_API_KEYS`, `ADMIN_API_KEYS` | yes | Comma-separated bearer keys (rotation-friendly) |
| `HEALTHCHECK_KEY` | yes (Docker) | Key the container health check sends |
| `SENIOR_REP_ROSTER` | no | Mock senior reps, round-robin |
| `SOCRATA_APP_TOKEN` | no | Raises the DOT census API rate limit |
| `RAILWAY_TOKEN` or `RAILWAY_API_TOKEN` | deploy only | Railway project token, or account token (plus `RAILWAY_PROJECT_ID`, which the first deploy saves). Never sent to the service |

## Security notes

- **Hard rules live in code, not the prompt.**
  - Load search, negotiation and booking all refuse to run until this call has verified its code for this MC.
  - The engine never returns the ceiling, and it can neither agree above it nor offer above it.
  - Each load's counter steps carry a secret jitter, so the offers a carrier hears can't be worked back into the ceiling.
  - After 3 counter rounds the call is closed.
- **The code goes only to a contact on record:** an ops-verified contact first, then the carrier's FMCSA-registered contact. It is never sent to an address the caller dictates.
  - It is sent by a separate HappyRobot workflow, so it never enters the voice workflow.
  - It is stored only as an HMAC.
  - Limits: it expires after 10 minutes; at most 3 wrong attempts and 2 sends per call; at most 5 sends per MC per hour.
- **No unauthenticated routes.** Interactive API docs are disabled. Workflow and admin keys are separate scopes, compared in constant time.
- **Secrets come only from the environment.** Logs redact every secret, including the FMCSA key in request URLs, and OTP codes are never logged.
- **Free text is stripped of TMS protocol characters** before anything reaches the socket. The encoder also rejects anything unsafe.
