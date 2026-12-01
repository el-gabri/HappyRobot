# Carrier Desk

The operations App for HappyRobot Logistics' inbound carrier sales. It's a HappyRobot App built from the Next.js Full-Stack template (Next.js 16 App Router, React 19, Tailwind 4, shadcn/base-ui). The voice agent, the Carrier Sales API and the full design live in the project's main repository; this repo holds only the App.

## Pages

- **Overview:** KPI tiles for today and the last 7 days (Chicago time), the funnel, calls by hour, the outcome mix and TMS health.
- **Monday brief:** one Chicago week (Monday to Sunday) against the week before, in five cards: the queue right now, where loads were lost, lanes we couldn't fill, rates, and guardrails and the TMS. Each card says Act, Watch or Good, what happened and what to do, and links to the calls behind it. It opens on the last complete week. The rules are in `src/lib/desk/brief.ts`.
- **Calls:** a filterable list. Each call opens on its timeline and AI summary.
- **Senior Rep Queue:** accept, mark confirmed, or release (with a reason) the handoffs the voice agent creates.
- **Carriers:** search, a profile, block or unblock, and set the verified contact that codes go to.
- **Lanes:** searches the agent couldn't fill in the last 30 days.
- **Settings:** the negotiation policy and the TMS maintenance switch.

Pages refresh every 7 seconds and show production calls; a toggle adds development test calls.

## Local development

Save the App's *Download .env.local* (App ⋯ → Develop locally) at the repo root. The download carries only the platform's own variables, so add `TWIN_API_KEY`, `CARRIER_API_URL` and `CARRIER_ADMIN_KEY` (below) to that file yourself. Then:

```bash
npm install
npm test
npm run dev
```

`npm run typecheck` and `npm run build` are the other checks. The tests stub Twin and the Carrier Sales API, so they need no keys.

## Environment variables

Set in the App's *Environment variables* panel. The platform provides `HR_PLATFORM_URL` and the `NEXT_PUBLIC_*` values.

| Variable | Purpose |
|---|---|
| `TWIN_API_KEY` | An org API key used only by this App, for Twin's REST SQL endpoint. Server-side only |
| `CARRIER_API_URL` | The Carrier Sales API's base URL |
| `CARRIER_ADMIN_KEY` | The App's own key for the API's `/v1/admin` routes |
| `HR_TWIN_ENVIRONMENT` | Optional: `production` or `staging`. Defaults to staging on Vercel previews, production otherwise |
| `ALLOWED_ORIGINS` | Optional: other sites whose pages may POST to the App with the user's session |

## How it reads and writes data

- **Twin.** Server routes call Twin's REST SQL endpoint (`POST {HR_PLATFORM_URL}/api/v2/twin/sql`) with `TWIN_API_KEY`, and send the Twin environment in `x-twin-environment`. The org's Twin API gateway, the template's usual path, can't be deployed in this workspace. Every statement is built in `src/lib/desk/twin.ts`: tables come from an allowlist, column names are checked, and every value is a quoted literal. The template's gateway client (`src/lib/twin.ts`) stays for a later switch, which would change only `src/lib/desk/twin.ts`.
- **Carrier Sales API.** `src/lib/desk/carrier-api.ts` calls `/v1/admin/health` and `/v1/admin/tms/maintenance` with `CARRIER_ADMIN_KEY`.
- **The browser** calls only this App's own `/api` routes.
- **Every ops write** records the signed-in user and adds a row to the `ops_audit` table in Twin.

## Auth flow

- `/login` redirects to `HR_PLATFORM_URL/api/apps/auth`.
- `/callback` receives the app token and stores it in an `HttpOnly` cookie.
- Pages redirect to `/login` without a session, and every `/api` route answers 401.
- A token for the other Twin environment counts as signed out, so changing `HR_TWIN_ENVIRONMENT` means signing in again. `/api/health` reports `twinEnvironment`, which the platform reads to hand the embedded App a token for the same environment.
