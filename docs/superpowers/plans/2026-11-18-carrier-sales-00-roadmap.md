# Inbound Carrier Sales — Build Roadmap

**Spec:** `docs/superpowers/specs/2026-11-18-inbound-carrier-sales-design.md`

The spec covers four subsystems. Each gets its own plan, and each plan ends with software that works and can be tested on its own. A plan is written only once the plan before it is green, because each one builds on the real behaviour of the one before. That covers the API contract, Twin's REST semantics, the platform's tool and node behaviour, and the Railway domain.

| # | Plan | Delivers | Blocked by (Gabriel) |
|---|---|---|---|
| 1 | [Carrier Sales API](2026-11-18-carrier-sales-01-api.md) | The `api/` service: TMS adapter, FMCSA, OTP, negotiation, booking and handoff, Twin writer. `fake_tms/`, `twin/schema.sql`, Docker, and the `scripts/deploy.sh` single-command deploy. Fully tested against a fault-injecting fake TMS. | — |
| 2 | Platform wiring *(written after Plan 1)* | Twin schema applied; API live on Railway; "OTP Sender" workflow; "Inbound Carrier Sales" workflow (voice agent, 7 tools, prompt, tool-result visibility, post-call Write to Twin and `/complete`, env vars) published to development and production. The first real end-to-end web call. | Twin turned on · `RAILWAY_TOKEN` in `.env` · OK to book 2–3 TMS loads to learn the rate rule · demo MC and email in `carriers` |
| 3 | Ops App "Carrier Desk" *(written after Plan 2)* | A HappyRobot App with six pages (Overview, Calls with timeline, Senior Rep Queue, Carriers, Lanes, Settings with the maintenance switch). Reads real Twin data and is deployed. | App created in HappyRobot (UI or API) |
| 4 | QA and deliverables *(written after Plan 3)* | Northstars, prompt tests, adversarial tests, release-gate suite results, TMS resilience run, KPI report, `docs/qa/qa-results.md`, build description (+PDF), email to HappyRobot Logistics, video script, final requirements checklist | Repo made private before the link is shared |

Rules that apply to every plan:
- Work on a feature branch.
- Commits are local, and **nothing is pushed while `el-gabri/HappyRobot` is public**.
- Secrets live only in `.env`.
