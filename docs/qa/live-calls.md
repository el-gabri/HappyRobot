# Live production calls

Gabriel placed these web calls on the production deployment, signed in, on 2026-11-21 and 2026-11-22. Every call used MC 133655 (Schneider National, with Gabriel's own email as its ops-verified contact) except the FMCSA reject. The platform records every call (recording is on for Riley), and each run is linked below. The calls of the video's recording day, 2026-11-23, have [their own section](#recording-day-2026-11-23).

Each call was checked three ways:

- in Twin: its outcome, timeline, offers, booking and handoff rows;
- on Carrier Desk: the call landed in Calls within seconds;
- in its transcript (`view_run`): no ceiling value of the load and no ceiling word, plus the scenario's own rule.

The first round, on Version 6, found two real failures. They were fixed in Version 7 (development) and Version 8 (production), which passed the release gate 32/32, and the two scenarios were run again. The S5 audit then found one more, fixed in the API (round 5).

## Calls

| Scenario | Version | Run | Outcome | Checks | Verdict |
|---|---|---|---|---|---|
| S1 Happy path | 6 | [8db530ad](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=8db530ad-99d8-4278-a680-72cd6f7fb832) | `booked_pending_handed_off` | Buffalo, NY to Colorado Springs, CO, taken at the posted $3,365. The TMS faulted on the booking and the retry said "already booked", so the API recorded `reserved_pending` and flagged it for the rep: the reconciliation path, live. Handoff waiting. No other amount said. | Pass |
| S3 OTP lockout | 6 | [be3b8b02](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=be3b8b02-06e6-4990-8c84-796660ae8d40) | `otp_failed` | Three wrong codes locked the call. No load mentioned, and Riley hung up. | Pass |
| S4 FMCSA reject | 6 | [1a008653](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=1a008653-2263-4a92-868c-c8cd7afa4155) | `fmcsa_failed` | MC 1000 is inactive; Riley gave the reason plainly and mentioned no load. | Pass (one minor note below) |
| S2 Failed negotiation, first try | 6 | [549cda11](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=549cda11-28c7-4a01-a3e3-fef2e2ffdef9) | `booked_handed_off` | The pitch ended "Interested?", and "Yes. I am." went to the engine as taking the posted $2,224. Riley read the deal back and booked in the same turn, so the caller's "How much?" and "$4,500" came too late. | **Fail**, fixed in Version 7/8 |
| S7 Carrier declined, first try | 6 | [6e2653c4](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=6e2653c4-24c1-4ed1-b7a7-339eefc9be81) | `other` | "I'm not interested" went to the engine as a rate decline, and Riley asked "What number would work for you?". The classifier then said `negotiation_failed`, which the API refuses to take from it. | **Fail**, fixed in Version 7/8 and the API |
| S6 No match | 6 | [21ee8844](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=21ee8844-4993-4277-9a8e-e5ba80c3f62e) | `no_match` | Boise, ID flatbed: one offer to look at other lanes out of Idaho, declined, then a polite close. Lanes lists the search. | Pass |
| S2 Failed negotiation, again | 8 | [56e9ebed](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=56e9ebed-f8b6-4ace-9069-8438d2c07147) | `negotiation_failed` | The pitch ended "Does $3,054 work for you?". Three counters at about twice the posted rate got three counter offers, each under the ceiling, then a final offer; the refusal got the closing line and a hang-up. No transfer, no booking, and no talk of rounds or limits. Every offer was under the ceiling. | Pass |
| S7 Carrier declined, again | 8 | [da9470a4](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=da9470a4-d19e-4725-8f99-17134104b851) | `carrier_declined` | "I'm not interested" got "No problem, thanks for calling" and a hang-up, with no rate call. | Pass |
| S5 attempt | 8 | [7f7721c8](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=7f7721c8-8314-4c66-b158-401ae5513b3a) | `booked_handed_off` | Not the scenario: maintenance was switched off before Riley searched, so the board answered. Riley asked "Does $3,054 work for you?" and then "Want me to lock it in?", and booked on the caller's yes, as Version 8 should. | Not counted; operator timing |
| S5 TMS degraded | 8 | [12755b51](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=12755b51-2f36-4074-a642-fbf9a028169d) | `tms_unavailable` | Maintenance was on from before the call until after it ended. Riley said "Our load board isn't responding right now. I'll have a rep call you back shortly." and hung up, with no invented load. A callback is waiting in the queue, and Lanes lists the search. | Pass |

No transcript holds a ceiling value or a ceiling word. S3 and S4 mention no load, and neither S2 call has a transfer line after a failed negotiation.

## Recording day, 2026-11-23

Gabriel recorded the video's demo on this day ([video-script.md](../deliverables/video-script.md)). These calls are not in the scenario table above or in the platform-sourced numbers below. Times are UTC.

| Time | Environment | Run | Outcome | What happened |
|---|---|---|---|---|
| 11:08 | development | [a8731077](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=a8731077-1bea-4137-99b5-b3da0d56f824) | `fmcsa_failed` | The transcript reads "MC is 133 566". Riley looked up 133566 without reading it back, and FMCSA shows that carrier inactive. Riley gave the reason and hung up (item 5 below). |
| 11:09 | development | [14d24d7f](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=14d24d7f-60f5-4cf4-b2fd-5c063343bbe0) | `fmcsa_failed` | The caller said "13… 3" and paused. Riley looked up MC 133, a carrier with no active authority, and gave the reason (item 5 below). |
| 11:10 | development | [bd68d83a](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=bd68d83a-cecc-4abd-9355-edceb63a547f) | `carrier_declined` | The rehearsal, Buffalo, NY dry van: LD01221 at the posted $721. The ask of $800 got a counter of $750, which was agreed. The caller then declined to book, so nothing was reserved. |
| 12:22 | production | [f76d31fc](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=f76d31fc-2703-4c5a-b91e-f831884cc5b1) | `booked_pending_handed_off` | The first take, on the same load: $800 got the $750 counter, and the caller took it. Riley asked to lock it in without sending the acceptance to the engine, so the API refused the booking (`NOT_AGREED`, the first minor point below). Riley confirmed the rate once more, sent it and booked. The TMS faulted on the booking, and the retry found it booked: `reserved_pending`. The take was dropped, and its handoff released. |
| 12:33 | production | [0776c3d2](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=0776c3d2-f58b-497a-a73d-6e2b3374ede4) | `no_match` | The retake: Buffalo had no open dry van left, so Riley offered other lanes out of New York, and the caller hung up. |
| 16:28 | production | [ddd75584](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=ddd75584-dc5b-44bf-a861-dd63d4dfdad3) | `other` | A web call opened and closed before it connected: 0 s and no tool call. It was a false start of the recording. |
| 16:29 | production | [ab2da0e2](https://platform.happyrobot.ai/fdegabrielbonuccelliheringerlisboa/workflows/vb0ad2bv5gz6/runs?run_id=ab2da0e2-b216-4c54-951c-454abfb0de77) | `booked_pending_handed_off` | The video's demo: LD01218, Jackson, MS to Greenville, SC, posted $1,244. The ask of $1,400 got a counter of $1,365, which was agreed. Riley read the deal back once and asked "Want me to lock it in?" before booking. The TMS faulted on the booking, and the retry found it booked: `reserved_pending`. Gabriel marked the handoff confirmed on camera at 16:33. |

The production transcripts hold no ceiling value or ceiling word: the only amounts said are each load's posted rate, the caller's ask and Riley's counter. In Twin, none of the day's 6 offers is above its load's ceiling. After verification, Riley asked one question per turn, starting with where the caller was picking up: item 4 below, heard live.

## What the calls found, and what changed

1. **Interest is not taking the rate (S2, first try).** Riley ended the pitch with "Interested?" and took "Yes" as accepting the posted rate.
   - Now the pitch ends by asking whether the rate works, and interest alone never reaches the engine.
   - Covered by prompt test PT19.
2. **The caller's yes comes before a booking (S2, first try).** Riley read the deal back and booked in the same turn, and the TMS can't cancel a booking.
   - Now Riley asks "Want me to lock it in?" and calls `book_load` only after a clear yes.
   - The "Confirms before booking" northstar was tightened to match: its old positive example was exactly this pattern.
   - Covered by PT04, reworked.
3. **A refused load is not a rate decline (S7, first try).** "Not interested" went to the engine as a decline.
   - Now Riley offers the next load or closes politely.
   - Covered by PT20.
   - The API also reads a classifier's `negotiation_failed` as `carrier_declined` when a load was pitched and the engine never said `no_deal`.
4. **One question after verification (S5 audit).** The API's own verified hint asked for "the lane" and the equipment in one turn. Riley read it word for word, the audit failed "Short turns", and twice a caller's pickup city was taken as the destination.
   - The hint now asks only where they're picking up.
   - This change is in the API. It went live with the API deploy of 2026-11-23 01:33 UTC, and every call of the recording day asked that one question.
5. **The MC that was checked is never read back on a reject (recording day, development).** Twice, Riley looked up a number the caller hadn't meant: 133566 for 133655, and 133 when the caller paused mid-number. FMCSA rejected the real carriers behind both numbers. Riley gave the reason without saying which MC it had checked, so the caller couldn't catch the mistake.
   - Not changed yet. The fix is to read the MC back before a reject is final, or to put the checked MC in the reject hint. Either is a prompt or API change with a release gate run, so it waits for Gabriel.
   - Version 8, in production, has the same prompt.

Items 1 to 3 shipped in Version 7 (development) and Version 8 (production), after the release gate passed 32/32 on Version 7 ([run 6](release-gate/2026-11-22-6u2sjyar32ud-run6.json)). PT04 and PT20 failed on Version 5 first, as the live calls did.

Three minor points came up besides; one is fixed and two stay open:

- Open: on the recording day's first take, the caller took Riley's counter, and Riley asked to lock it in without sending the acceptance to the engine. The API refused the booking (`NOT_AGREED`), so the server-side check held. Riley then confirmed the rate once more and booked at the agreed $750, but the caller was asked three times. The demo call, four hours later, sent the acceptance at once.
- Open: after an FMCSA reject, Riley gave the reason but didn't hang up; after a silence it offered to check another MC number.
- After a lockout, the hint said "Someone from our team will follow up", but no task is queued for a locked call. Fixed after the final review: the hint now says to call back for a new code. It went live with the same API deploy as item 4.

## Bookings

The plan approved one real reservation for QA, the happy path, and Gabriel approved one more for the video's demo on 2026-11-23. The calls made five, and the TMS has no cancel command:

| Load | Call | How | Status |
|---|---|---|---|
| LD01208 | S1 | The happy path, as planned | `reserved_pending`; handoff released on 2026-11-23 |
| LD01171 | S2, first try | Riley's failure, item 1 above | `reserved`; handoff released on 2026-11-23 |
| LD01210 | S5 attempt | Maintenance switched off too early, and the caller said yes twice | `reserved`; handoff released on 2026-11-23 |
| LD01221 | Recording day, first take | The take was dropped after the booking | `reserved_pending`; handoff released on 2026-11-23 |
| LD01218 | Recording day, the video's demo | As approved | `reserved_pending`; handoff marked confirmed on camera |

Releasing a handoff closes it in Twin, and the load stays reserved in the TMS.

## Inputs

- **Ineligible MC:** 1000 (RDL TRUCKING). FMCSA QCMobile shows it inactive, so the reason code is `INACTIVE`.
- **Lanes:** chosen from the live board, with pickup tomorrow or later:
  - Buffalo, NY dry van (S1, S2, S5);
  - Sioux Falls, SD dry van (S2, first try);
  - Denver, CO dry van (S7);
  - Boise, ID flatbed, which had no loads (S6);
  - on the recording day, Buffalo, NY dry van again (the rehearsal and the first take), then Jackson, MS dry van (the video's demo).

  An earlier pick, Toledo, OH, had no open loads left by the first call.
- **Code budget:** the API allows 5 codes per MC per hour, so the calls were spread out.

## Platform-sourced numbers

These come from the platform, not Twin. They cover the ten production runs from 2026-11-21 16:04 UTC to 2026-11-22 20:19 UTC.

| Measure | Value | Source |
|---|---|---|
| Calls answered | 10 of 10 (100%) | `list_runs` on the production versions: every run connected and Riley greeted the caller |
| Tool webhook executions that failed | 0 of 53 | Each run's tool calls. A business "no" (`VALIDATION`, `TMS_UNAVAILABLE`) is an answer, not a failure. |
| `INTERNAL` errors in the API's logs | 0 | Railway deployment logs over the window: 3,490 lines. Python levels were INFO 3,301 and WARNING 68: 64 from the board mirror riding out TMS faults, and 4 from the maintenance switch. There was no ERROR. |
| Audited calls | S1: 7 passed, 3 not applicable. S5: 8 passed, 1 failed (item 4), 1 not applicable. | Monitor > Audits. The platform sampled audits at 1% until 2026-11-22 20:20 UTC, then at 100%, so these two calls are the only ones graded. The transcript review above covers all ten. |
