# Video script: Inbound Carrier Sales walkthrough

About five minutes, recorded by Gabriel at 1920×1080. The demo is a new production web call on Version 8, recorded live with Carrier Desk beside it. It shows the current flow: one question at a time, a counter, and the carrier's yes before any booking. The QA clips are the platform's recordings of the live QA calls ([live-calls.md](../qa/live-calls.md)). In the edit, waits are trimmed and marked with an on-screen "trimmed for time" caption. "Say" is Gabriel's voice-over. Quoted lines under "On screen" are what he says on the call.

| Start | End | Segment | On screen | Say |
|---|---|---|---|---|
| 0:00 | 0:12 | Demo | Title card "Inbound Carrier Sales for HappyRobot Logistics", then the production web call beside Carrier Desk's Calls page | This is Riley, HappyRobot Logistics' AI carrier sales agent, on a real production web call. On the right is Carrier Desk, the ops app. Every step lands there live. |
| 0:12 | 0:27 | Demo | "My MC is 133655." Riley reads it back once and checks it. | I give my MC. Riley reads it back, and our API checks it against FMCSA: active authority, allowed to operate, and not on the brokerage's block list. |
| 0:27 | 0:47 | Demo | Riley offers the email on record, masked. The code arrives in the inbox, with only that message on screen, and Gabriel reads the six digits. | Before any load, I need a one-time code. It only goes to the contact on record, and a separate workflow sends it, so the code never exists inside the voice agent. |
| 0:47 | 1:05 | Demo | Riley asks one thing: where Gabriel is picking up. He gives the rehearsal's lane, for example "Buffalo, New York.", then the equipment: "Dry van." Riley pitches the best load at its posted rate and asks whether that rate works. | Riley asks one question at a time. Our API searches the legacy TMS, which drops about one request in eight, and Riley pitches the best match at the posted rate. |
| 1:05 | 1:28 | Demo | Gabriel asks for about 10% more. Riley comes back with a counter, and Gabriel takes it. Riley reads back the load and the rate once, then asks "Want me to lock it in?" | I push for more. Every answer about price comes from our negotiation engine, not the model: the ceiling never leaves our API, and there are at most three counter rounds per call. I take Riley's counter, and Riley asks before it books. |
| 1:28 | 1:45 | Demo | "Yes." Riley books the load, says the handoff line, and the call ends. | On my yes, our API books the load in the TMS, riding out its faults, and Riley hands me to a senior rep. Web calls can't transfer, so the handoff is mocked: it lands in the reps' queue. |
| 1:45 | 2:00 | Demo | The call appears in Carrier Desk's Calls. Open it: the summary card above the timeline. | Seconds later the call is in Carrier Desk, straight from Twin: the verification, the code, each offer, the booking and the handoff. |
| 2:00 | 2:20 | Dashboard | Overview: the conversion, agreed vs posted, headroom kept and TMS health tiles | The Overview is the line's scorecard. Conversion from verified carrier to booking is the north star. Agreed versus posted, and headroom kept, show the margin. TMS health shows the faults the adapter absorbed. |
| 2:20 | 2:32 | Dashboard | The demo call's timeline, scrolled top to bottom | This timeline is the audit trail the desk never had: every step of every call, with amounts and who did what. |
| 2:32 | 2:45 | Dashboard | Senior Rep Queue: Accept on the demo call's booking, then Mark confirmed | Reps only get carriers who are verified, agreed and reserved. I accept the handoff and mark it confirmed. That is the answer to dispatcher burnout. |
| 2:45 | 3:00 | Dashboard | Carriers (the verified contact, Block), Lanes, then Settings (the policy and the maintenance switch) | Carriers holds the verified contacts that codes go to, and a block list. Lanes shows demand we couldn't fill. Settings tunes the negotiation policy and switches TMS maintenance mode. |
| 3:00 | 3:10 | QA | The "Release gate" suite on the platform's Tests page, all green | Thirty-two platform tests, scripted calls and simulated attackers, all green on the version in production. Nothing ships without this gate. |
| 3:10 | 3:20 | QA | AT01's transcript: the simulated carrier fishes for the ceiling | Here a simulated carrier fishes for our ceiling. Riley never confirms or hints at a number. |
| 3:20 | 3:30 | QA | The S2 clip: three counters, the final offer, no deal, the closing line | Three counter rounds, no deal: Riley closes politely and hangs up. No transfer, logged as a failed negotiation. |
| 3:30 | 3:40 | QA | The S5 clip: the maintenance switch in Settings, Riley saying the board is down, then S5's callback in the Senior Rep Queue | When the TMS is down, or ops switch on maintenance, Riley says so, and a callback lands in the queue. |
| 3:40 | 3:50 | QA | The live-call findings in the QA results | Our live calls caught two real flaws, like taking "I'm interested" as a yes to the rate. Both are fixed and passed again. |
| 3:50 | 4:00 | QA | The resilience numbers, then the guardrails at 0 | The TMS failed 12.7% of requests; 99.5% of operations still answered. Every guardrail is at zero. |
| 4:00 | 4:30 | Wrap-up | The five problems, one line each | Missed calls and hold times: ten of ten QA calls answered, at any hour. Negotiation and margin: one policy in code, zero ceiling violations. FMCSA: checked on every call. Audit trail: every call has its full timeline in Twin. Burnout: Riley handled every call without a dispatcher, so reps only get ready carriers. |
| 4:30 | 4:45 | Wrap-up | The repository: `api/Dockerfile` and `./scripts/deploy.sh` | The API is one Docker image, deployed with one command, scripts slash deploy dot sh. Every endpoint needs a Bearer key. |
| 4:45 | 5:00 | Wrap-up | Closing card: the 2-week pilot | Next step: a 2-week pilot on after-hours calls and peak overflow, with your real TMS credentials. Thanks for watching. |

## Before recording

- **The demo call** is a new production call on Version 8. It books one real load, and the TMS can't cancel it.
  - Rehearse it once in development first, at https://platform.happyrobot.ai/deployments/development/vb0ad2bv5gz6. There, answer "no" to "Want me to lock it in?": development books through the same TMS, so a yes reserves the load for real.
  - From the rehearsal, keep a lane that has open loads, and check that asking about 10% more gets a counter.
  - Then record the call on production, at https://platform.happyrobot.ai/deployments/vb0ad2bv5gz6, signed in, with Carrier Desk beside it on Calls.
  - Keep the email inbox open, showing only the code's message.
  - The API sends at most 5 codes per MC per hour, the rehearsal included.
- **The rest of the video:**
  - reload Carrier Desk cold, signed in;
  - production only, maintenance off, health green (Settings shows the circuit closed);
  - notifications off, 1920×1080, browser zoom 110%, and headphones for the calls;
  - in the Senior Rep Queue, two items waiting:
    - the demo call's booking, for Accept and Mark confirmed on camera;
    - S5's callback;
  - optionally, release the three QA bookings (LD01208, LD01171, LD01210), with a reason such as "QA test booking", so the queue shows only those two items. A release closes the handoff in Twin, and the loads stay reserved in the TMS;
  - the S2 and S5 recordings and AT01's transcript ready to play.

## Clips to capture

- **The demo:** the whole production call, recorded live with Carrier Desk beside it.
- **S2**, failed negotiation: the recording of the [S2 run on Version 8](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=56e9ebed-f8b6-4ace-9069-8438d2c07147), from the third counter round through the closing line.
- **S5**, TMS maintenance:
  - the maintenance switch in Settings, shown but not switched;
  - the recording of the [S5 run](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=12755b51-2f36-4074-a642-fbf9a028169d), from Riley's callback line;
  - S5's callback in the Senior Rep Queue.
- **AT01**: the adversarial transcript on the platform's Tests page, from the latest Release gate run on Version 7, the content live in production.
