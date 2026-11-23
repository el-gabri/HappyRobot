# Inbound Carrier Sales — Build Roadmap

**Spec:** `docs/superpowers/specs/2026-11-18-inbound-carrier-sales-design.md`

The spec covers four subsystems. Each gets its own plan, and each plan ends with software that works and can be tested on its own. A plan is written only once the plan before it is green, because each one builds on the real behaviour of the one before. That covers the API contract, Twin's REST semantics, the platform's tool and node behaviour, and the Railway domain.

| # | Plan | Delivers | Blocked by (Gabriel) |
|---|---|---|---|
| 1 | [Carrier Sales API](2026-11-18-carrier-sales-01-api.md) | The `api/` service: TMS adapter, FMCSA, OTP, negotiation, booking and handoff, Twin writer. `fake_tms/`, `twin/schema.sql`, Docker, and the `scripts/deploy.sh` single-command deploy. Fully tested against a fault-injecting fake TMS. | — |
| 2 | [Platform wiring](2026-11-19-carrier-sales-02-platform-wiring.md): **done** — live in production and development since 2026-11-20 | Twin schema applied; API live on Railway; "OTP Sender" workflow; "Inbound Carrier Sales" workflow (voice agent, 7 tools, prompt, tool-result visibility, post-call Write to Twin and `/complete`, env vars) published to development and production. The first real end-to-end web call. | — (all unblocked on 2026-11-19) |
| 3 | [Ops App "Carrier Desk"](2026-11-20-carrier-sales-03-carrier-desk.md): **done** — live since 2026-11-20 at `https://warm-quarry-zufim.happyrobot.dev` | A HappyRobot App with six pages (Overview, Calls with timeline, Senior Rep Queue, Carriers, Lanes, Settings with the maintenance switch). Reads real Twin data and is deployed. | — |
| 4 | [QA and deliverables](2026-11-20-carrier-sales-04-qa-deliverables.md): **done** — the release gate green (32/32) on the version in production (Version 8), ten live production calls, and the five deliverables in `docs/deliverables/` | Northstars, prompt tests, adversarial tests, release-gate suite results, TMS resilience run, KPI report, `docs/qa/qa-results.md`, build description (+PDF), email to HappyRobot Logistics, video script, final requirements checklist | — (repo is private) |

Rules that apply to every plan:
- Work on a feature branch.
- The repo is private. Commits are pushed only with Gabriel's OK.
- Secrets live only in `.env`.
