To: HappyRobot Logistics, Carrier Sales and Operations
Subject: Your AI carrier sales line is built and tested: proposing a 2-week pilot

Hi team,

Thank you for the Deployment Strategy session. Since then we've built Riley, an AI carrier sales agent on the HappyRobot platform: it answers inbound carrier calls, verifies the carrier, pitches a load from your TMS, negotiates within your ceiling and hands a booked carrier to your senior reps.

**What changes for your desk**

- **Missed calls and hold times at peaks.** Riley answers every call at once, at any hour, with no hold queue: 10 of 10 production test calls answered. Even when your TMS failed 12.7% of requests, 99.5% of operations went through.
- **Inconsistent negotiation and margin leakage.** One policy, enforced in code, applies to every call. Riley never reveals or exceeds the ceiling: 0 violations across 32 platform tests and our production calls.
- **Manual FMCSA verification.** Every carrier's authority is checked automatically before anything else, on all 10 calls, and an ineligible carrier hears the reason.
- **No audit trail.** Every step of every call is recorded, from verification through each offer to the booking: 100% of calls have a complete timeline in your ops dashboard.
- **Dispatcher burnout.** Riley handled all 10 test calls without a dispatcher, and your reps only receive carriers who are verified, agreed on a rate and have a load reserved.

**See it**

- The workflow: https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/editor/kcnzn6uvb7x7
- Carrier Desk, the operations dashboard: https://warm-quarry-zufim.happyrobot.dev
- The 8-minute walkthrough video, in one take: 0:20 the live call, 2:44 its audit trail, 3:34 the rep queue, 4:31 the scorecard, 4:59 QA, 7:22 the pilot
- The attached build description (PDF)

**Proposed next step: a 2-week pilot**

We'd run Riley on your after-hours calls and the Monday-morning and Friday-afternoon overflow, with real TMS credentials. From you we'd need:

- TMS credentials for the pilot;
- your verified carrier contacts, so codes reach the right people;
- two reps to work the Senior Rep Queue during pilot hours;
- a decision on a toll-free number, so carriers without email can get their code by text.

We'd call the pilot a success if every call is answered, every guardrail stays at zero (no ceiling disclosed, no unverified booking, no transfer after a failed negotiation), TMS faults stay invisible to carriers, and conversion holds up against your desk's own numbers for the same hours.

Could we take 30 minutes this week to agree the pilot's scope and dates?

Best,
Gabriel
Forward Deployed Engineer, HappyRobot
