import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { audit, callEvent } from "@/lib/desk/audit";
import { sqlOf, stubFetch } from "./helpers/fetch";

const UUID = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}";

beforeEach(() => {
  vi.stubEnv("HR_PLATFORM_URL", "https://platform.example.test");
  vi.stubEnv("TWIN_API_KEY", "test-key");
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-11-20T14:05:00Z"));
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

it("records an ops action with who did it and when", async () => {
  const sent = stubFetch(200, { rows: [] });
  await audit("dana@example.com", "carrier.block", "133655", { reason: "fraud report" });
  expect(sqlOf(sent[0])).toMatch(
    new RegExp(
      `^insert into ops_audit \\(audit_id, ts, actor, action, target, detail\\) values \\('${UUID}', ` +
        `'2026-11-20T14:05:00\\.000Z', 'dana@example\\.com', 'carrier\\.block', '133655', ` +
        `'\\{"reason":"fraud report"\\}'\\)$`
    )
  );
});

it("puts an ops action on the call's timeline, marked as ops and signed by the user", async () => {
  const sent = stubFetch(200, { rows: [] });
  await callEvent("run-1", "handoff_confirmed", "dana@example.com", { handoff_id: "h1" });
  expect(sqlOf(sent[0])).toMatch(
    new RegExp(
      `^insert into call_events \\(event_id, call_id, ts, type, actor, detail\\) values \\('${UUID}', ` +
        `'run-1', '2026-11-20T14:05:00\\.000Z', 'handoff_confirmed', 'ops', ` +
        `'\\{"handoff_id":"h1","by":"dana@example\\.com"\\}'\\)$`
    )
  );
});
