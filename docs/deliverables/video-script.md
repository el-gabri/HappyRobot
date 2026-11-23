# Video script: Inbound Carrier Sales walkthrough

One continuous take of 8:03, recorded by Gabriel with Zoom on 2026-11-23, with no cuts and no voice-over. The demo is a new production web call on Version 8, placed live on camera with Carrier Desk beside it. During the call, Gabriel speaks only to Riley. Everything else is said before and after it, over Carrier Desk, the platform's Tests page and the repository.

- **How the times were measured.** The call's times come from Twin's timestamps and the call's transcript ([live-calls.md](../qa/live-calls.md#recording-day-2026-11-23)). The other scene changes come from the video file's frame data, so they may be off by a few seconds.
- **"Say" is the script.** After the call, the take ran 5:19, against the 2:35 planned. Gabriel chose to keep the take whole rather than cut it.
- **Quoted lines under "On screen"** are what Gabriel says to Riley on the call.

| Start | End | Segment | On screen | Say |
|---|---|---|---|---|
| 0:00 | 0:20 | Demo | Gabriel on camera. On the left, the production web call; on the right, Carrier Desk's Calls page. | Hi, I'm Gabriel. This is Inbound Carrier Sales for HappyRobot Logistics, live in production, in one take. On the left, I call Riley, our AI carrier sales agent, from a web call, with no phone number. On the right is Carrier Desk, our HappyRobot App. It reads everything from Twin, so you'll see this call land live. |
| 0:20 | 0:46 | Demo | The call connects and Riley answers. "My MC is 133655." Riley checks it against FMCSA, reads it back once with the carrier's name, and offers to email a code to the contact on record, masked. "Yes, please." The call appears in Calls. | Nothing: during the call, Gabriel speaks only to Riley. |
| 0:46 | 1:15 | Demo | The code arrives in the inbox, with only that message on screen, and Gabriel reads it out. Riley checks it: "Thanks, you're verified. Where are you picking up?" | Nothing |
| 1:15 | 1:49 | Demo | One question at a time: "Jackson, Mississippi.", then "I'm flexible." for the destination, then "Dry van." Riley searches the board with a hold line. | Nothing |
| 1:49 | 2:21 | Demo | Riley pitches LD01218, Jackson, MS to Greenville, SC, at the posted $1,244, and asks whether the rate works. "Can you do fourteen hundred?" The engine counters: "Best I can do on this one is $1,365." "Okay, that works." | Nothing |
| 2:21 | 2:44 | Demo | Riley reads the deal back once and asks "Want me to lock it in?". "Yes, lock it in." Riley books the load in the TMS: the TMS faults, and the retry finds it booked (`reserved_pending`). Riley says the handoff line, and the call ends. | Nothing |
| 2:44 | 3:34 | Dashboard | The right window maximized, on the demo call's page in Carrier Desk: the summary card above the timeline, from the FMCSA check to the handoff | That was a real call. Here it is in Carrier Desk, straight from Twin. This timeline is the audit trail. First the FMCSA check. Then the one-time code, sent only to the contact on record, before any load was searched. Every price came from our negotiation engine in the API, so the ceiling never reaches Riley, and it was never said. Then the booking in the TMS, and the handoff. |
| 3:34 | 4:31 | Dashboard | Senior Rep Queue: the demo call's booking, which Gabriel marks confirmed | Web calls can't transfer, so the senior rep handoff is mocked: it lands here. Reps only get carriers who are verified, agreed and reserved. I mark it confirmed. That's our answer to dispatcher burnout. |
| 4:31 | 4:59 | Dashboard | Overview: conversion, agreed vs posted, TMS health | The Overview is the scorecard: conversion from verified carrier to booking, agreed versus posted to protect the margin, and TMS health, the faults our adapter absorbed. |
| 4:59 | 5:39 | QA | S2's call page in Carrier Desk: three counters, then no deal | This earlier call tested the cap: three counter rounds, no deal. Riley closed politely, there was no transfer, and it's logged as a failed negotiation. |
| 5:39 | 5:57 | QA | The "Release gate" suite on the platform's Tests page (Evals > Tests, Version 7 selected), its 32/32 run | Thirty-two platform tests, scripted calls and simulated attackers, are all green on Version 7, whose copy is live in production. Nothing ships without this gate. |
| 5:57 | 6:17 | QA | The guardrails in [qa-results.md](../qa/qa-results.md#guardrails), on GitHub | Every guardrail is at zero: no ceiling disclosed, no OTP bypass, no booking without FMCSA and the code, and no transfer after a failed negotiation. In our TMS run, 12.7% of requests failed, and 99.5% of operations still got an answer. |
| 6:17 | 7:10 | Wrap-up | Section A of [requirements-checklist.md](requirements-checklist.md#a-hard-requirements), on GitHub | Every hard requirement in the brief is implemented and visible in the demo: rate ceiling (never disclosed), OTP before load matching with no bypass, Twin-native logging, HappyRobot Apps UI, 3-round negotiation cap (logged as failed, no transfer), mocked senior-rep handoff, web call trigger (no phone number), authenticated endpoints, and single-command deployment. |
| 7:10 | 7:22 | Wrap-up | `scripts/deploy.sh` in the repository | Every API endpoint needs a Bearer key. The API is one Docker image, deployed with one command: scripts slash deploy dot sh. |
| 7:22 | 8:03 | Wrap-up | Gabriel on camera | So: no more missed calls or hold times, the negotiation margin protected, FMCSA checked on every call, a full audit trail, and less rep burnout. Next step: a 2-week pilot on after-hours calls and peak overflow, with your real TMS credentials. Thanks for watching. |

## Chapters

For the video's description and the email:

```
0:00 Intro
0:20 The live call, beside Carrier Desk
2:44 The call's audit trail in Carrier Desk
3:34 The senior rep queue
4:31 The Overview
4:59 S2: three counter rounds, no deal
5:39 The release gate, 32/32
5:57 The guardrails
6:17 The hard requirements
7:10 Bearer keys and the single-command deploy
7:22 Wrap-up and next step
```

## How the take was set up

- **The lane.** Each booking reserves a real load, and the TMS can't cancel one. The first take used Buffalo, NY, and booked its last open dry van, so the demo moved to Jackson, MS. A read-only check ran the negotiation engine on LD01218 first: an ask of $1,400 gets a counter.
- **Codes.** The API sends at most 5 codes per MC per hour. A restart was allowed only before the caller's yes, with at least 3 codes left.
- **No restart after the yes.** Every yes books another real load.
- **Zoom:**
  - "Record video during screen sharing" on, and the Alt+R shortcut global;
  - the entire screen shared, with "Share sound", so Riley's voice is in the recording.
- **The screen:**
  - do not disturb on, and wired headphones;
  - on the left half, the production web call at https://platform.happyrobot.ai/deployments/vb0ad2bv5gz6, signed in;
  - on the right half, one window with a tab per scene, in the order the video visits them:
    1. Carrier Desk's Calls page;
    2. the inbox, filtered to the code's subject;
    3. the Senior Rep Queue;
    4. the Overview;
    5. S2's call page;
    6. the platform's Tests page, on the Release gate's 32/32 run;
    7. the guardrails in `qa-results.md`;
    8. section A of `requirements-checklist.md`;
    9. `scripts/deploy.sh`.
- **Carrier Desk:** production only, maintenance off, health green, and an empty queue, so the demo's booking is its only item.
- **After the call:** Win+↑ maximizes the right window, and Ctrl+Tab moves to the next tab.

The day's other calls, a rehearsal, the first take and a retake, are in [live-calls.md](../qa/live-calls.md#recording-day-2026-11-23).
