# custom-app-template-nextjs

Minimal HappyRobot custom app template built with Next.js App Router.

## Env vars

```bash
HR_PLATFORM_URL=https://preview.app.happyrobot.ai
NEXT_PUBLIC_ORG_ID=org_123
NEXT_PUBLIC_APP_SLUG=my-custom-app
NEXT_PUBLIC_APP_NAME="My Custom App"
NEXT_PUBLIC_APP_DESCRIPTION="A custom app for my HappyRobot workspace."
NEXT_PUBLIC_TWIN_GATEWAY=https://twin.example.com
# Optional: production or staging; defaults to staging on Vercel previews, production otherwise
HR_TWIN_ENVIRONMENT=staging
# Optional: other sites whose pages may POST to the app with the user's session
ALLOWED_ORIGINS=https://portal.example.com,https://ops.example.com
```

## Local development

```bash
npm install
npm run dev
```

The sandbox runtime writes both `.env` and `.env.local`, so this template works in the existing dev sandbox without extra setup.

## Auth flow

- `/login` redirects to `HR_PLATFORM_URL/api/apps/auth`
- `/callback` receives the app token and stores it in an `HttpOnly` cookie
- server components, route handlers, and server actions read the cookie server-side

## Twin environments

Each deployment reads and writes one Twin environment: `production` (schema `public`) or `staging` (schema `staging`, same table names, independent rows). The environment travels with the login (`twin_environment`) and is signed into the token, and Twin requests send matching `Accept-Profile` / `Content-Profile` headers. A token for the other environment is treated as signed out, so changing `HR_TWIN_ENVIRONMENT` requires signing in again. `/api/health` reports `twinEnvironment`, which the platform reads to hand the embedded app a token for the same environment. Staging tables must first be copied in Twin → Staging → Copy from production; a missing staging table fails instead of falling back to production.

## What this template includes

- HappyRobot auth broker integration
- client -> route handler -> external API demo
- Twin-compatible server fetch helper using `Authorization`, `x-org-id` and the environment's profile headers
- no Supabase and no separate backend service
