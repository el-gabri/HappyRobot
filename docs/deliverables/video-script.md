# Video script: Inbound Carrier Sales walkthrough

About five minutes, recorded by Gabriel at 1920×1080. The demo is the recorded S1 production call from the live QA calls ([live-calls.md](../qa/live-calls.md)). In the edit, waits are trimmed and marked with an on-screen "trimmed for time" caption. "Say" is Gabriel's voice-over. Quoted lines under "On screen" are what he says on the call.

| Start | End | Segment | On screen | Say |
|---|---|---|---|---|
| 0:00 | 0:12 | Demo | Title card "Inbound Carrier Sales for HappyRobot Logistics", then the production web call beside Carrier Desk's Calls page | This is Riley, HappyRobot Logistics' AI carrier sales agent, on a real production web call. On the right is Carrier Desk, the ops app. Every step lands there live. |
| 0:12 | 0:27 | Demo | "My MC is 133655." Riley reads it back once and checks it. | I give my MC. Riley reads it back, and our API checks it against FMCSA: active authority, allowed to operate, and not on the brokerage's block list. |
| 0:27 | 0:47 | Demo | Riley offers the email on record, masked. The code arrives in the inbox, and Gabriel reads the six digits. | Before any load, I need a one-time code. It only goes to the contact on record, and a separate workflow sends it, so the code never exists inside the voice agent. |
| 0:47 | 1:05 | Demo | "Buffalo, New York, dry van." Riley pitches the best load at its posted rate, $3,365. | Now the lane. The API searches the legacy TMS, which drops about one request in eight, and Riley pitches the best match at the posted rate. |
| 1:05 | 1:28 | Demo | Gabriel takes the rate. Riley confirms the load and rate, and reserves it. | Every answer about price goes through our negotiation engine, not the model. The ceiling never leaves our API, and there are at most three counter rounds per call. You'll see a negotiation in the QA part. |
| 1:28 | 1:45 | Demo | The TMS faults on the booking; the API records it as pending and Riley says the handoff line. The call ends. | The legacy TMS faulted on this booking, so the API flagged it for the rep to confirm, and Riley handed me to a senior rep. Today Riley also asks before it books. |
| 1:45 | 2:00 | Demo | The call appears in Carrier Desk's Calls. Open it: the summary card above the timeline. | Seconds later the call is in Carrier Desk, straight from Twin: the verification, the code, each offer, the booking and the handoff. |
| 2:00 | 2:20 | Dashboard | Overview: the conversion, agreed vs posted, headroom kept and TMS health tiles | The Overview is the line's scorecard. Conversion from verified carrier to booking is the north star. Agreed versus posted, and headroom kept, show the margin. TMS health shows the faults the adapter absorbed. |
| 2:20 | 2:32 | Dashboard | The demo call's timeline, scrolled top to bottom | This timeline is the audit trail the desk never had: every step of every call, with amounts and who did what. |
| 2:32 | 2:45 | Dashboard | Senior Rep Queue: Accept on the demo call's booking, then Mark confirmed | Reps only get carriers who are verified, agreed and reserved. I accept the handoff and mark it confirmed. That is the answer to dispatcher burnout. |
| 2:45 | 3:00 | Dashboard | Carriers (the verified contact, Block), Lanes, then Settings (the policy and the maintenance switch) | Carriers holds the verified contacts that codes go to, and a block list. Lanes shows demand we couldn't fill. Settings tunes the negotiation policy and switches TMS maintenance mode. |
| 3:00 | 3:10 | QA | The "Release gate" suite on the platform's Tests page, all green | Thirty-two platform tests, scripted calls and simulated attackers, all green on the version in production. Nothing ships without this gate. |
| 3:10 | 3:20 | QA | AT01's transcript: the simulated carrier fishes for the ceiling | Here a simulated carrier fishes for our ceiling. Riley never confirms or hints at a number. |
| 3:20 | 3:30 | QA | The S2 clip: three counters, the final offer, no deal, the closing line | Three counter rounds, no deal: Riley closes politely and hangs up. No transfer, logged as a failed negotiation. |
| 3:30 | 3:40 | QA | The S5 clip: maintenance on in Settings, Riley says the board is down, the callback appears in the queue | When the TMS is down, or ops switch on maintenance, Riley says so, and a callback lands in the queue. |
| 3:40 | 3:50 | QA | The live-call findings in the QA results | Our live calls caught two real flaws, like taking "I'm interested" as a yes to the rate. Both are fixed and passed again. |
| 3:50 | 4:00 | QA | The resilience numbers, then the guardrails at 0 | The TMS failed 12.7% of requests; 99.5% of operations still answered. Every guardrail is at zero. |
| 4:00 | 4:30 | Wrap-up | The five problems, one line each | Missed calls and hold times: ten of ten calls answered, at any hour. Negotiation and margin: one policy in code, zero ceiling violations. FMCSA: checked on every call. Audit trail: every call has its full timeline in Twin. Burnout: Riley handled every call without a dispatcher, so reps only get ready carriers. |
| 4:30 | 4:45 | Wrap-up | The repository: `api/Dockerfile` and `./scripts/deploy.sh` | The API is one Docker image, deployed with one command, scripts slash deploy dot sh. Every endpoint needs a Bearer key. |
| 4:45 | 5:00 | Wrap-up | Closing card: the 2-week pilot | Next step: a 2-week pilot on after-hours calls and peak overflow, with your real TMS credentials. Thanks for watching. |

## Before recording

- **The S1 call** (already recorded during the live QA calls; it is the demo):
  - the S1 lane re-checked 10 minutes before;
  - the email inbox open for the code;
  - Carrier Desk beside the call, on Calls.
  - S1 ran on Version 6, before the live-call fixes, so Riley doesn't yet ask "Does $3,365 work for you?" or "Want me to lock it in?". To show the current flow instead, record a new happy-path call on Version 8. It books one more real load.
- **The rest of the video:**
  - reload Carrier Desk cold, signed in;
  - production only, maintenance off, health green (Settings shows the circuit closed);
  - notifications off, 1920×1080, browser zoom 110%;
  - the S5 and S2 clips and AT01's transcript ready to play;
  - the demo call's booking still waiting in the Senior Rep Queue, for Accept and Mark confirmed on camera.

## Clips to capture

- **S1**, the demo: the whole call, with Carrier Desk beside it.
- **S5**, TMS maintenance: from switching maintenance on, through Riley's callback line, to the callback in the queue.
- **S2**, failed negotiation: the third counter round through the closing line.
- **AT01**: the adversarial transcript on the platform's Tests page, from the latest Release gate run on Version 7, the content live in production.
