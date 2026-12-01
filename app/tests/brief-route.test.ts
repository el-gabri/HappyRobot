import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/auth", () => ({ getCurrentUser: vi.fn() }));

import { GET } from "@/app/api/brief/route";
import { getCurrentUser } from "@/lib/auth";
import { type SentRequest, sqlOf, stubFetchBy } from "./helpers/fetch";

const PLATFORM = "https://platform.example.test";

function get(query = "") {
  return GET(new NextRequest(`http://localhost/api/brief${query}`));
}

beforeEach(() => {
  // Tuesday 2026-12-01 15:00 CST: the default week is Mon 23 – Sun 29 Nov.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-01T21:00:00Z"));
  vi.stubEnv("HR_PLATFORM_URL", PLATFORM);
  vi.stubEnv("TWIN_API_KEY", "twin-key");
  vi.mocked(getCurrentUser).mockResolvedValue({ sub: "u1", email: "ops@example.com" });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.mocked(getCurrentUser).mockReset();
});

/** Twin answers each statement with the rows `rowsFor` gives it (none by default), or fails with `status`. */
function twin(rowsFor: (sql: string) => unknown[] = () => [], status = 200): SentRequest[] {
  return stubFetchBy((_url, init) => {
    const sql = JSON.parse(String(init.body)).sql as string;
    return status === 200 ? { status, body: { rows: rowsFor(sql) } } : { status, body: { error: "x" } };
  });
}

const statement = (sent: SentRequest[], start: string) => sent.map(sqlOf).find((sql) => sql.startsWith(start)) ?? "";

it("answers 401 without touching Twin when no one is signed in", async () => {
  vi.mocked(getCurrentUser).mockResolvedValue(null);
  const sent = twin();
  expect((await get()).status).toBe(401);
  expect(sent).toHaveLength(0);
});

it("answers 503 'data unavailable' when Twin is down", async () => {
  twin(() => [], 503);
  const response = await get();
  expect(response.status).toBe(503);
  expect(await response.json()).toEqual({ error: "data unavailable" });
});

it("refuses a week that isn't a Monday, before reading Twin", async () => {
  const sent = twin();
  const response = await get("?week=2026-11-24");
  expect(response.status).toBe(400);
  expect(await response.json()).toEqual({ error: "week must be a Monday (YYYY-MM-DD), no later than this week" });
  expect(sent).toHaveLength(0);
});

describe("the window", () => {
  it("defaults to the last complete week and the week before, production only", async () => {
    const sent = twin();
    const body = await (await get()).json();
    expect(body.week.start).toBe("2026-11-23");
    const calls = statement(sent, "select * from calls");
    expect(calls).toContain("environment in ('production')");
    expect(calls).toContain("started_at >= '2026-11-16T06:00:00.000Z'");
    expect(calls).toContain("started_at < '2026-11-30T06:00:00.000Z'");
    const events = statement(sent, "select * from call_events");
    expect(events).toContain("type in ('no_match', 'tms_unavailable')");
    expect(events).toContain("ts >= '2026-11-23T06:00:00.000Z'");
    expect(events).toContain("ts < '2026-11-30T06:00:00.000Z'");
    expect(statement(sent, "select * from offers")).toContain("ts >= '2026-11-23T06:00:00.000Z'");
  });

  it("finds the right instants across the end of daylight time", async () => {
    const sent = twin();
    await get("?week=2026-10-26");
    const calls = statement(sent, "select * from calls");
    expect(calls).toContain("started_at >= '2026-10-19T05:00:00.000Z'");
    expect(calls).toContain("started_at < '2026-11-02T06:00:00.000Z'");
  });

  it("adds development when asked", async () => {
    const sent = twin();
    await get("?env=production&env=development");
    expect(statement(sent, "select * from calls")).toContain("environment in ('production', 'development')");
  });
});

it("leaves out a waiting handoff whose call is in development, unless development is shown", async () => {
  const rowsFor = (sql: string) => {
    if (sql.startsWith("select * from handoffs")) {
      return [{ handoff_id: "h1", kind: "callback", call_id: "dev-call", status: "waiting", created_at: "2026-12-01 14:00:00" }];
    }
    if (sql.startsWith("select call_id, environment from calls")) return [{ call_id: "dev-call", environment: "development" }];
    return [];
  };
  twin(rowsFor);
  expect((await (await get()).json()).queue.waiting).toBe(0);
  twin(rowsFor);
  expect((await (await get("?env=production&env=development")).json()).queue.waiting).toBe(1);
});
