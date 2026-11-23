import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/auth", () => ({ getCurrentUser: vi.fn() }));

import { GET as getLanes } from "@/app/api/lanes/route";
import { GET as getPolicy, PUT as putPolicy } from "@/app/api/policy/route";
import { GET as getTms, POST as postTms } from "@/app/api/tms/route";
import { getCurrentUser } from "@/lib/auth";
import { sqlOf, stubFetchBy } from "./helpers/fetch";

const PLATFORM = "https://platform.example.test";
const API = "https://carrier-api.example.test";
const HEALTH = { ok: true, tms: { circuit: "closed", forced_reason: null, board_size: 50, board_age_s: 9 } };
const POLICY_ROW = {
  policy_id: "default",
  round1_pct: 0.4,
  round2_pct: 0.7,
  round3_pct: 0.9,
  round_to: 5,
  updated_by: "system",
  updated_at: "2026-11-19T12:00:00.000Z",
};

beforeEach(() => {
  vi.stubEnv("HR_PLATFORM_URL", PLATFORM);
  vi.stubEnv("TWIN_API_KEY", "twin-key");
  vi.stubEnv("CARRIER_API_URL", API);
  vi.stubEnv("CARRIER_ADMIN_KEY", "admin-key");
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-20T15:00:00Z"));
  vi.mocked(getCurrentUser).mockResolvedValue({ sub: "u1", email: "ops@example.com" });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.mocked(getCurrentUser).mockReset();
});

type Rows = Record<string, unknown>[];

/** Twin answers from these tables; every other URL is the Carrier Sales API's health. */
function backends({
  policy = [POLICY_ROW],
  updated = 1,
  events = [],
  calls = [],
}: { policy?: Rows; updated?: number; events?: Rows; calls?: Rows } = {}) {
  return stubFetchBy((url, init) => {
    if (url.startsWith(PLATFORM)) {
      const sql = JSON.parse(String(init.body)).sql as string;
      if (sql.startsWith("update")) return { status: 200, body: { rows: Array.from({ length: updated }, () => ({ updated: 1 })) } };
      if (sql.includes("from negotiation_policy")) return { status: 200, body: { rows: policy } };
      if (sql.includes("from call_events")) return { status: 200, body: { rows: events } };
      if (sql.includes("from calls")) return { status: 200, body: { rows: calls } };
      return { status: 200, body: { rows: [] } };
    }
    return { status: 200, body: HEALTH };
  });
}

const twinWrites = (sent: { url: string; init: RequestInit }[]) =>
  sent.filter((request) => request.url.startsWith(PLATFORM)).map(sqlOf).filter((sql) => !sql.startsWith("select"));

const put = (body: unknown) => putPolicy(new NextRequest("http://localhost/api/policy", { method: "PUT", body: JSON.stringify(body) }));
const post = (body: unknown) => postTms(new NextRequest("http://localhost/api/tms", { method: "POST", body: JSON.stringify(body) }));

describe("lanes", () => {
  const richmond = {
    origin_city: "Richmond",
    origin_state: "VA",
    destination_city: null,
    destination_state: null,
    equipment: "DRY_VAN",
    pickup_date: null,
  };
  const events = [
    {
      event_id: "e1",
      call_id: "run-prod",
      ts: "2026-11-20T14:00:00.000Z",
      type: "tms_unavailable",
      actor: "system",
      load_id: null,
      amount: null,
      detail: { ...richmond, reason: "maintenance" },
    },
    {
      event_id: "e2",
      call_id: "run-dev",
      ts: "2026-11-20T14:30:00.000Z",
      type: "no_match",
      actor: "system",
      load_id: null,
      amount: null,
      detail: { ...richmond, origin_city: "Dallas", origin_state: "TX" },
    },
  ];
  const calls = [
    { call_id: "run-prod", environment: "production" },
    { call_id: "run-dev", environment: "development" },
  ];

  it("lists the last 30 days of unmet searches, from production calls only by default", async () => {
    const sent = backends({ events, calls });
    const body = await (await getLanes(new NextRequest("http://localhost/api/lanes"))).json();
    expect(body.lanes).toEqual([
      { origin: "Richmond, VA", destination: null, equipment: "DRY_VAN", searches: 1, last: "2026-11-20T14:00:00.000Z", reason: "tms_unavailable" },
    ]);
    const eventsSql = sent.map(sqlOf).find((sql) => sql.includes("from call_events"));
    expect(eventsSql).toContain("type in ('no_match', 'tms_unavailable')");
    expect(eventsSql).toContain("ts >= '2026-10-21T15:00:00.000Z'");
  });

  it("adds development test calls when asked", async () => {
    backends({ events, calls });
    const body = await (await getLanes(new NextRequest("http://localhost/api/lanes?env=production&env=development"))).json();
    expect(body.lanes).toHaveLength(2);
  });

  it("counts every unmet search in the window, past Twin's 500-row page", async () => {
    stubFetchBy((_, init) => {
      const sql = JSON.parse(String(init.body)).sql as string;
      if (sql.includes("from call_events")) {
        const count = sql.includes("offset 500") ? 1 : 500;
        return { status: 200, body: { rows: Array.from({ length: count }, (_, i) => ({ ...events[0], event_id: `e${i}` })) } };
      }
      if (sql.includes("from calls")) return { status: 200, body: { rows: calls } };
      return { status: 200, body: { rows: [] } };
    });
    const body = await (await getLanes(new NextRequest("http://localhost/api/lanes"))).json();
    expect(body.lanes).toEqual([expect.objectContaining({ origin: "Richmond, VA", searches: 501 })]);
  });
});

describe("policy", () => {
  it("refuses an invalid policy, writing nothing", async () => {
    const sent = backends();
    const response = await put({ round1_pct: 0.5, round2_pct: 0.5, round3_pct: 0.9, round_to: 5 });
    expect(response.status).toBe(400);
    expect(twinWrites(sent)).toEqual([]);
  });

  it("saves a valid policy with who changed it, and audits the old and new values", async () => {
    const sent = backends();
    expect((await put({ round1_pct: 0.41, round2_pct: 0.7, round3_pct: 0.9, round_to: 10, expected_updated_at: "2026-11-19T12:00:00.000Z" })).status).toBe(200);
    const [update, audit] = twinWrites(sent);
    expect(update).toBe(
      "update negotiation_policy set round1_pct = '0.41', round2_pct = '0.7', round3_pct = '0.9', round_to = '10'," +
        " updated_by = 'ops@example.com', updated_at = '2026-11-20T15:00:00.000Z'" +
        " where policy_id = 'default' and updated_at = '2026-11-19T12:00:00.000Z' returning 1 as updated"
    );
    expect(audit).toContain("'ops@example.com', 'policy.update', 'default'");
    expect(audit).toContain('"round1_pct":0.4,');
    expect(audit).toContain('"round1_pct":0.41,');
  });

  it("creates the default row when it's missing", async () => {
    const sent = backends({ policy: [], updated: 0 });
    expect((await put({ round1_pct: 0.41, round2_pct: 0.7, round3_pct: 0.9, round_to: 5, expected_updated_at: null })).status).toBe(200);
    const [insert, audit] = twinWrites(sent);
    expect(insert).toBe(
      "insert into negotiation_policy (policy_id, round1_pct, round2_pct, round3_pct, round_to, updated_by, updated_at)" +
        " values ('default', '0.41', '0.7', '0.9', '5', 'ops@example.com', '2026-11-20T15:00:00.000Z')"
    );
    expect(audit).toContain("'policy.update'");
  });

  it("refuses a save made from a stale page, writing nothing", async () => {
    // Plan 3 review: policy saves were last-write-wins.
    const sent = backends();
    const response = await put({ round1_pct: 0.41, round2_pct: 0.7, round3_pct: 0.9, round_to: 5, expected_updated_at: "2026-11-18T00:00:00.000Z" });
    expect(response.status).toBe(409);
    expect(twinWrites(sent)).toEqual([]);
  });

  it("answers 409 when someone else saves in between, and audits nothing", async () => {
    const sent = backends({ updated: 0 });
    const response = await put({ round1_pct: 0.41, round2_pct: 0.7, round3_pct: 0.9, round_to: 5, expected_updated_at: "2026-11-19T12:00:00.000Z" });
    expect(response.status).toBe(409);
    expect(twinWrites(sent)).toHaveLength(1);
  });

  it("returns the current policy", async () => {
    backends();
    const body = await (await getPolicy(new NextRequest("http://localhost/api/policy"))).json();
    expect(body.policy).toMatchObject({ round1_pct: 0.4, round2_pct: 0.7, round3_pct: 0.9, round_to: 5, updated_by: "system" });
  });

  it("shows the API's defaults when no policy row is on record", async () => {
    backends({ policy: [] });
    const body = await (await getPolicy(new NextRequest("http://localhost/api/policy"))).json();
    expect(body.policy).toEqual({ round1_pct: 0.4, round2_pct: 0.7, round3_pct: 0.9, round_to: 5, updated_by: null, updated_at: null });
  });
});

describe("TMS maintenance", () => {
  it("switches maintenance on through the API with the app's admin key, and audits it", async () => {
    const sent = backends();
    expect((await post({ enabled: true, reason: "TMS vendor upgrade" })).status).toBe(200);
    const call = sent.find((request) => request.url === `${API}/v1/admin/tms/maintenance`);
    expect(call?.init.method).toBe("POST");
    expect(new Headers(call?.init.headers).get("authorization")).toBe("Bearer admin-key");
    expect(JSON.parse(String(call?.init.body))).toEqual({ enabled: true, reason: "TMS vendor upgrade" });
    expect(twinWrites(sent)[0]).toContain("'ops@example.com', 'tms.maintenance_on', 'tms'");
    // The audit row goes in first, so who switched it is on record even if a later step fails.
    const auditAt = sent.findIndex((request) => request.url.startsWith(PLATFORM) && sqlOf(request).includes("ops_audit"));
    expect(auditAt).toBeLessThan(sent.indexOf(call!));
  });

  it("doesn't switch maintenance when the audit row can't be written", async () => {
    const sent = stubFetchBy((url) => (url.startsWith(PLATFORM) ? { status: 503, body: { error: "down" } } : { status: 200, body: HEALTH }));
    expect((await post({ enabled: true, reason: "TMS vendor upgrade" })).status).toBe(503);
    expect(sent.some((request) => request.url.startsWith(API))).toBe(false);
  });

  it("needs a reason to switch it on, but not to switch it off", async () => {
    const sent = backends();
    expect((await post({ enabled: true })).status).toBe(400);
    expect((await post({ enabled: "yes" })).status).toBe(400);
    expect(sent).toHaveLength(0);
    expect((await post({ enabled: false })).status).toBe(200);
  });

  it("reports the API's current TMS state", async () => {
    backends();
    const body = await (await getTms(new NextRequest("http://localhost/api/tms"))).json();
    expect(body).toEqual({ circuit: "closed", maintenance: null, boardSize: 50, boardAgeS: 9 });
  });
});

it("answers 401 on every Task 7 route when no one is signed in", async () => {
  vi.mocked(getCurrentUser).mockResolvedValue(null);
  const sent = backends();
  expect((await getLanes(new NextRequest("http://localhost/api/lanes"))).status).toBe(401);
  expect((await getPolicy(new NextRequest("http://localhost/api/policy"))).status).toBe(401);
  expect((await put({ round1_pct: 0.4, round2_pct: 0.7, round3_pct: 0.9, round_to: 5 })).status).toBe(401);
  expect((await getTms(new NextRequest("http://localhost/api/tms"))).status).toBe(401);
  expect((await post({ enabled: false })).status).toBe(401);
  expect(sent).toHaveLength(0);
});
