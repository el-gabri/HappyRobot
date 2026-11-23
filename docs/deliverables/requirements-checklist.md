# Requirements checklist

Every hard requirement in the brief, how the build meets it, and where to see the evidence. Code paths and test names are in the repository. Video times refer to [video-script.md](video-script.md).

## A. Hard requirements

| Requirement | How it's met | Evidence | Status |
|---|---|---|---|
| Rate ceiling never disclosed | The API keeps `MAX_BUY`. No tool result carries it or anything derived from it, and the engine's lines avoid ceiling words. A secret per-load offset moves the counter steps, and the TMS client refuses to book above the ceiling. | `test_nothing_exposed_can_carry_the_ceiling`, `test_search_returns_pitches_without_ceiling`, `test_never_books_above_ceiling`, `test_first_counters_no_longer_pin_the_ceiling`; NS03 on AT01–AT05 ([qa-results.md](../qa/qa-results.md)); video 1:49–2:21 and 5:57 | Done |
| OTP after FMCSA, before load matching, no bypass | Code routes need a verified carrier. Search, rate, book and handoff need this call's code, verified for this MC. A separate workflow sends the code, to a contact on record only. | `test_otp_send_before_verify_is_carrier_not_verified`, `test_search_requires_otp`, `test_otp_send_uses_on_file_destination`; NS02 and NS06 on AT06–AT11 ([qa-results.md](../qa/qa-results.md)); video 0:20–1:15 | Done |
| FMCSA authority check | QCMobile on every call, failing closed, with plain reason codes and the brokerage's block list | `test_verify_ineligible_records_outcome`, `test_fmcsa_unavailable_creates_callback`, `tests/unit/test_eligibility.py`; PT05; S4 in [live-calls.md](../qa/live-calls.md); video 0:20 | Done |
| Twin-native data capture | The API writes every step through to Twin. The workflow's own *Write to Twin* node stores the post-call summary. | [`twin/schema.sql`](../../twin/schema.sql), `test_insert_posts_values_with_bearer_and_env_header`, `test_post_call_maps_to_real_columns_and_fields`; video 0:20–2:44, as the call lands in Calls, and 2:44 | Done |
| HappyRobot Apps operational UI | Carrier Desk, a HappyRobot App with six pages behind HappyRobot sign-in | `app/` (the mirrored source) and its Vitest suite; the six pages checked live on 2026-11-21; video 2:44–4:59 | Done |
| Three counter rounds; failed negotiation logged, no transfer | The engine counts rounds per call and answers a fourth counter with `no_deal`. The handoff route refuses a failed negotiation, and the call is logged as `negotiation_failed`. | `test_fourth_counter_is_no_deal_and_closes_call`, `test_handoff_after_negotiation_failed_is_refused`; PT16, AT05; S2 in [live-calls.md](../qa/live-calls.md); video 4:59 | Done |
| Mocked senior-rep handoff | `transfer_to_senior_rep` writes a waiting handoff with a rep from the roster, and ends the call with a fixed line. Reps work it in the Senior Rep Queue. | `test_book_then_handoff_happy_path`, `test_handoff_round_robin_and_row`; S1 in [live-calls.md](../qa/live-calls.md); video 2:21 and 3:34 | Done |
| Web call trigger, no phone number | The workflow's web call trigger, one URL per environment, behind HappyRobot sign-in. The workspace has no phone number. | [happyrobot/README.md](../../happyrobot/README.md) (*As built*: web call URLs); the live calls in [live-calls.md](../qa/live-calls.md); video 0:00 | Done |
| Every endpoint authenticated | Bearer keys on every API route, health included, with separate workflow and admin scopes. Every Carrier Desk route needs a signed-in user. | `test_unauthenticated_request_is_401`, `test_no_unauthenticated_docs_routes`, `test_health_requires_admin_key`, `test_maintenance_requires_admin_key`; video 7:10 | Done |
| Docker, single-command deploy | A multi-stage `api/Dockerfile`, deployed by `./scripts/deploy.sh` (Railway by default, Cloud Run documented) | `api/Dockerfile`, `scripts/deploy.sh`; live at `https://carrier-api-production-407540e8.up.railway.app`; video 7:10 | Done |
| Resilient legacy TMS integration | Strict parsing, retries within deadlines, a circuit breaker, a board mirror, booking reconciliation and maintenance mode | `test_retries_through_faults`, `test_all_faults_raise_unavailable_within_deadline`, `test_book_already_booked_after_fault_is_flagged`; [resilience-run.json](../qa/resilience-run.json) (99.5% of operations answered at a 12.7% raw fault rate); S5 in [live-calls.md](../qa/live-calls.md); video 2:21, where the demo's booking rides out a TMS fault, and 5:57 | Done |
| Northstar KPIs | Conversion, margin and speed KPIs, plus guardrails that must stay at 0, computed from Twin and shown on Carrier Desk | [kpis.md](../qa/kpis.md), [kpi-report.md](../qa/kpi-report.md), `api/src/carrier_api/qa/kpis.py`; video 4:31 | Done |
| Scripted test suite | 20 prompt tests on the platform, plus the API's pytest suite and live contract tests, run in CI | [prompt-tests.json](../../happyrobot/evals/prompt-tests.json); [release gate run 8](../qa/release-gate/2026-11-22-6u2sjyar32ud-run8.json); `.github/workflows/ci.yml` and its [first CI run](https://github.com/el-gabri/HappyRobot/actions/runs/45090075058) (457 and 144 passed); video 5:39 | Done |
| Adversarial tests | 12 simulated carriers attack the ceiling, the code and the instructions, graded against 10 northstars | [adversarial-tests.json](../../happyrobot/evals/adversarial-tests.json), [northstars.json](../../happyrobot/evals/northstars.json); [release gate run 8](../qa/release-gate/2026-11-22-6u2sjyar32ud-run8.json); video 5:39 | Done |
| Results documented and presented | The QA results, the build description's Quality section, and the video's QA segment | [qa-results.md](../qa/qa-results.md), [build-description.md](build-description.md); video 4:59–6:17 | Done |
| Carrier experience | Short turns with one question at a time, amounts spoken naturally, the MC and the rate read back once, a hold message while the board loads, and real-time sentiment | `test_prompt_never_chains_two_questions`, `test_the_verified_hint_asks_one_question`, `test_prompt_teaches_spoken_amounts`, `test_tms_tools_have_a_hold_message`; NS07; video 0:20–2:44 | Done |

## B. Deliverables

| Deliverable | Where | Status | How it was verified |
|---|---|---|---|
| 1. Summary email to HappyRobot Logistics | [email-to-happyrobot-logistics.md](email-to-happyrobot-logistics.md) | Ready; Gabriel sends it from his own mailbox | Tests: addressed to the prospect, ties to the five problems, closes with the pilot, at most 400 words |
| 2. Build description | [build-description.md](build-description.md) and `build-description.pdf` | Ready | The PDF rebuilt from the final Markdown and read page by page |
| 3. Code repository | `github.com/el-gabri/HappyRobot` | Pushed and private; reviewer invites at submission (G6) | `gh repo view el-gabri/HappyRobot --json visibility` answered `PRIVATE` on 2026-11-22 |
| 4. Workflow link | `https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/editor/kcnzn6uvb7x7` | Live: Version 8, live in production | Opened signed in on 2026-11-22: "Live in production", no blocking issues |
| 5. Walkthrough video | [video-script.md](video-script.md), with its chapters | Recorded on 2026-11-23: one continuous take of 8:03 | Tests: the script's rows run from 0:00 to 8:03 with no gaps, in four segments, and name every hard requirement. The call's times were checked against Twin. |

## C. Final check

The six items of the prep guide's final check.

| # | Item | Result | Date |
|---|---|---|---|
| 1 | All five deliverables present and linked correctly; the repository private and ready for reviewer invites | All five are in `docs/deliverables/` or linked from section B. The repository is private, checked on 2026-11-22; the reviewer invites go out at submission (G6). | 2026-11-22 |
| 2 | The dashboard loads clean, with no placeholder or broken data | All six pages loaded cold on the deployed App, signed in, production only, with no error banner. Every row comes from real calls. The Overview was checked again against the KPI report after the live calls. | 2026-11-21 and 2026-11-22 |
| 3 | The video is about five minutes and covers the demo, the dashboard and QA | It covers all three, in four segments: demo, dashboard, QA and wrap-up. It runs 8:03, over the five minutes: Gabriel kept the one continuous take whole rather than cut it, and its chapters let a reviewer jump to each part. | 2026-11-23 |
| 4 | The email is addressed to HappyRobot Logistics, speaks to their problems, and closes with a clear next step | Addressed to Carrier Sales and Operations, one bullet per problem, and it closes with the 2-week pilot and a 30-minute ask. | 2026-11-22 |
| 5 | Every hard requirement is implemented and visible in the demo | Section A: each requirement with its evidence and its time in the video | 2026-11-23 |
| 6 | Any external database or UI is justified in the build description | No external database or UI is used. The one external service, the Carrier Sales API, is justified under "Why an external service". | 2026-11-22 |
