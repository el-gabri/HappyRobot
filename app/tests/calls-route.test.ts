import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/auth", () => ({ getCurrentUser: vi.fn() }));

import { GET as listCalls } from "@/app/api/calls/route";
import { GET as callDetail } from "@/app/api/calls/[id]/route";
import { getCurrentUser } from "@/lib/auth";
import { sqlOf, stubFetchBy } from "./helpers/fetch";

const PLATFORM = "https://platform.example.test";

beforeEach(() => {
  vi.stubEnv("HR_PLATFORM_URL", PLATFORM);
  vi.stubEnv("TWIN_API_KEY", "twin-key");
  vi.mocked(getCurrentUser).mockResolvedValue({ sub: "u1", email: "ops@example.com" });
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.mocked(getCurrentUser).mockReset();
});

const list = (query: string) => listCalls(new NextRequest(`http://localhost/api/calls${query}`));
const detail = (id: string) =>
  callDetail(new NextRequest(`http://localhost/api/calls/${id}`), { params: Promise.resolve({ id }) });

describe("GET /api/calls", () => {
  it("maps the page's filters to one calls query", async () => {
    const sent = stubFetchBy(() => ({ status: 200, body: { rows: [] } }));
    const response = await list("?outcome=booked_handed_off&mc=133655&env=production");
    expect(response.status).toBe(200);
    expect(sqlOf(sent[0])).toBe(
      "select * from calls where environment in ('production') and outcome = 'booked_handed_off'" +
        " and mc_number = '133655' order by started_at desc limit 201"
    );
  });

  it("turns a Chicago date range into the matching UTC instants", async () => {
    const sent = stubFetchBy(() => ({ status: 200, body: { rows: [] } }));
    await list("?from=2026-11-19&to=2026-11-20");
    // 19 Nov 00:00 CST = 06:00Z; the range ends at 21 Nov 00:00 CST (the whole of the 20th).
    expect(sqlOf(sent[0])).toContain(
      "started_at >= '2026-11-19T06:00:00.000Z' and started_at < '2026-11-21T06:00:00.000Z'"
    );
  });

  it("ignores parameters it doesn't know", async () => {
    const sent = stubFetchBy(() => ({ status: 200, body: { rows: [] } }));
    await list("?table=otp_challenges&select=code_hash&otp=1&order=x");
    expect(sqlOf(sent[0])).toBe(
      "select * from calls where environment in ('production') order by started_at desc limit 201"
    );
  });

  it("returns at most 200 calls and says when there are more", async () => {
    const rows = (n: number) => Array.from({ length: n }, (_, i) => ({ call_id: `c${i}` }));
    stubFetchBy(() => ({ status: 200, body: { rows: rows(201) } }));
    const capped = await (await list("")).json();
    expect(capped.calls).toHaveLength(200);
    expect(capped.truncated).toBe(true);
    stubFetchBy(() => ({ status: 200, body: { rows: rows(200) } }));
    expect((await (await list("")).json()).truncated).toBe(false);
  });

  it("refuses an MC or a date that isn't well formed", async () => {
    stubFetchBy(() => ({ status: 200, body: { rows: [] } }));
    expect((await list("?mc=13x")).status).toBe(400);
    expect((await list("?from=yesterday")).status).toBe(400);
    expect((await list("?to=2026-02-30")).status).toBe(400);
  });

  it("answers 401 when no one is signed in", async () => {
    vi.mocked(getCurrentUser).mockResolvedValue(null);
    const sent = stubFetchBy(() => ({ status: 200, body: { rows: [] } }));
    expect((await list("")).status).toBe(401);
    expect(sent).toHaveLength(0);
  });
});

describe("GET /api/calls/[id]", () => {
  it("refuses an id that can't be a run id", async () => {
    const sent = stubFetchBy(() => ({ status: 200, body: { rows: [] } }));
    expect((await detail("x'; drop")).status).toBe(400);
    expect(sent).toHaveLength(0);
  });

  it("answers 404 for an unknown call", async () => {
    stubFetchBy(() => ({ status: 200, body: { rows: [] } }));
    expect((await detail("run-unknown")).status).toBe(404);
  });

  it("returns the call with its timeline, bookings and handoffs", async () => {
    stubFetchBy((_, init) => {
      const sql = JSON.parse(String(init.body)).sql as string;
      if (sql.includes("from calls")) return { status: 200, body: { rows: [{ call_id: "run-1", outcome: "booked_handed_off" }] } };
      if (sql.includes("from call_events"))
        return {
          status: 200,
          body: { rows: [{ event_id: "e1", call_id: "run-1", ts: "2026-11-20T15:00:00.000Z", type: "booked", actor: "system", load_id: null, amount: null, detail: { booking_status: "reserved" } }] },
        };
      if (sql.includes("from bookings")) return { status: 200, body: { rows: [{ booking_id: "b1", load_id: "LD1" }] } };
      return { status: 200, body: { rows: [] } };
    });
    const body = await (await detail("run-1")).json();
    expect(body.call.call_id).toBe("run-1");
    expect(body.timeline.map((item: { kind: string }) => item.kind)).toEqual(["booked"]);
    expect(body.bookings).toEqual([{ booking_id: "b1", load_id: "LD1" }]);
    expect(body.handoffs).toEqual([]);
  });

  it("returns the AI summary on its own, not as a timeline step", async () => {
    // Plan 3 review: the summary was pinned last on the timeline, after ops actions taken hours later.
    stubFetchBy((_, init) => {
      const sql = JSON.parse(String(init.body)).sql as string;
      if (sql.includes("from calls")) return { status: 200, body: { rows: [{ call_id: "run-1", outcome: "booked_handed_off" }] } };
      if (sql.includes("from call_events")) {
        return { status: 200, body: { rows: [{ event_id: "e1", call_id: "run-1", ts: "2026-11-20T15:00:00.000Z", type: "booked", actor: "system", load_id: "LD1", amount: 2200, detail: {} }] } };
      }
      if (sql.includes("from call_summaries")) {
        return { status: 200, body: { rows: [{ call_id: "run-1", summary: "Booked LD1 at $2,200.", sentiment: "positive", objections: "none", classified_outcome: "booked_handed_off", completed_at: "2026-11-20T15:05:00.000Z" }] } };
      }
      return { status: 200, body: { rows: [] } };
    });
    const body = await (await detail("run-1")).json();
    expect(body.summary.summary).toBe("Booked LD1 at $2,200.");
    expect(body.timeline.map((item: { kind: string }) => item.kind)).toEqual(["booked"]);
  });
});
