import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  TwinRejected,
  TwinUnavailable,
  twinInsert,
  twinSelect,
  twinSelectAll,
  twinUpdate,
} from "@/lib/desk/twin";
import { sqlOf, stubFetch, stubFetchBy } from "./helpers/fetch";

const PLATFORM = "https://platform.example.test";

beforeEach(() => {
  vi.stubEnv("HR_PLATFORM_URL", PLATFORM);
  vi.stubEnv("TWIN_API_KEY", "test-key");
  vi.stubEnv("HR_TWIN_ENVIRONMENT", "production");
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("twinSelect", () => {
  it("sends one SQL select to the Twin REST API with the key and the environment", async () => {
    const sent = stubFetch(200, { rows: [{ call_id: "c1", outcome: "booked_handed_off" }] });
    const rows = await twinSelect("calls", {
      select: "call_id,outcome",
      outcome: "eq.booked_handed_off",
      order: "started_at.desc",
      limit: "5",
    });
    expect(rows).toEqual([{ call_id: "c1", outcome: "booked_handed_off" }]);
    expect(sent).toHaveLength(1);
    expect(sent[0].url).toBe(`${PLATFORM}/api/v2/twin/sql`);
    expect(sent[0].init.method).toBe("POST");
    const headers = new Headers(sent[0].init.headers);
    expect(headers.get("authorization")).toBe("Bearer test-key");
    expect(headers.get("x-twin-environment")).toBe("production");
    expect(sqlOf(sent[0])).toBe(
      "select call_id, outcome from calls where outcome = 'booked_handed_off' order by started_at desc limit 5"
    );
  });

  it("keeps a quote inside the literal and turns * into a wildcard", async () => {
    const sent = stubFetch(200, { rows: [] });
    await twinSelect("carriers", { legal_name: "ilike.*o'hara*" });
    expect(sqlOf(sent[0])).toBe("select * from carriers where legal_name ilike '%o''hara%' limit 500");
  });

  it("maps in., gte. and is.null filters", async () => {
    const sent = stubFetch(200, { rows: [] });
    await twinSelect("calls", {
      environment: "in.(production,development)",
      started_at: "gte.2026-11-19T06:00:00.000Z",
      outcome: "is.null",
    });
    expect(sqlOf(sent[0])).toBe(
      "select * from calls where environment in ('production', 'development')" +
        " and started_at >= '2026-11-19T06:00:00.000Z' and outcome is null limit 500"
    );
  });

  it("applies several filters on one column, like a repeated PostgREST parameter", async () => {
    const sent = stubFetch(200, { rows: [] });
    await twinSelect("calls", { started_at: ["gte.2026-11-19T06:00:00.000Z", "lt.2026-11-21T06:00:00.000Z"] });
    expect(sqlOf(sent[0])).toBe(
      "select * from calls where started_at >= '2026-11-19T06:00:00.000Z'" +
        " and started_at < '2026-11-21T06:00:00.000Z' limit 500"
    );
  });

  it("caps one request at the 500 rows Twin's REST API returns", async () => {
    const sent = stubFetch(200, { rows: [] });
    await twinSelect("calls", { limit: "100000" });
    expect(sqlOf(sent[0])).toBe("select * from calls limit 500");
  });

  it("fails loudly when Twin says it cut the answer short, instead of returning part of it", async () => {
    stubFetch(200, { rows: [{ call_id: "a" }], truncated: true, truncationReason: "maxResponseBytes" });
    await expect(twinSelect("calls", {})).rejects.toBeInstanceOf(TwinRejected);
  });

  it("refuses a table outside the list before any request", async () => {
    const sent = stubFetch(200, { rows: [] });
    await expect(twinSelect("otp_challenges" as never, {})).rejects.toThrow(/table/);
    expect(sent).toHaveLength(0);
  });

  it("refuses unsafe column names, filter operators and limits before any request", async () => {
    const sent = stubFetch(200, { rows: [] });
    await expect(twinSelect("calls", { "outcome;drop table calls": "eq.x" })).rejects.toThrow(/column/);
    await expect(twinSelect("calls", { select: "call_id,(select 1)" })).rejects.toThrow(/column/);
    await expect(twinSelect("calls", { order: "started_at;drop" })).rejects.toThrow(/column/);
    await expect(twinSelect("calls", { outcome: "regex.x" })).rejects.toThrow(/filter/);
    await expect(twinSelect("calls", { limit: "5 or 1=1" })).rejects.toThrow(/limit/);
    expect(sent).toHaveLength(0);
  });

  it("maps a 5xx and a network failure to TwinUnavailable, and a 4xx to TwinRejected", async () => {
    stubFetch(503, { error: "down" });
    await expect(twinSelect("calls", {})).rejects.toBeInstanceOf(TwinUnavailable);

    stubFetch(400, { error: "bad sql" });
    const rejected = await twinSelect("calls", {}).catch((error: unknown) => error);
    expect(rejected).toBeInstanceOf(TwinRejected);
    expect((rejected as TwinRejected).status).toBe(400);

    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("fetch failed");
      })
    );
    await expect(twinSelect("calls", {})).rejects.toBeInstanceOf(TwinUnavailable);
  });

  it("treats a missing key as unavailable without calling out", async () => {
    vi.stubEnv("TWIN_API_KEY", "");
    const sent = stubFetch(200, { rows: [] });
    await expect(twinSelect("calls", {})).rejects.toBeInstanceOf(TwinUnavailable);
    expect(sent).toHaveLength(0);
  });

  it("uses staging when the template says so", async () => {
    vi.stubEnv("HR_TWIN_ENVIRONMENT", "staging");
    const sent = stubFetch(200, { rows: [] });
    await twinSelect("calls", {});
    expect(new Headers(sent[0].init.headers).get("x-twin-environment")).toBe("staging");
  });
});

describe("twinInsert", () => {
  it("inserts every non-null value as a quoted literal and leaves nulls out", async () => {
    const sent = stubFetch(200, { rows: [] });
    await twinInsert("ops_audit", {
      audit_id: "a1",
      ts: new Date("2026-11-20T14:00:00Z"),
      actor: "ops@example.com",
      action: "carrier.block",
      target: "133655",
      detail: { reason: "it's late", rounds: 3, urgent: true },
      notes: null,
    });
    expect(sqlOf(sent[0])).toBe(
      "insert into ops_audit (audit_id, ts, actor, action, target, detail) values" +
        " ('a1', '2026-11-20T14:00:00.000Z', 'ops@example.com', 'carrier.block', '133655'," +
        " '{\"reason\":\"it''s late\",\"rounds\":3,\"urgent\":true}')"
    );
  });

  it("writes numbers and booleans as literals Postgres converts to the column type", async () => {
    const sent = stubFetch(200, { rows: [] });
    await twinInsert("call_events", { event_id: "e1", amount: 2150, flagged: false });
    expect(sqlOf(sent[0])).toBe("insert into call_events (event_id, amount, flagged) values ('e1', '2150', 'false')");
  });
});

describe("twinUpdate", () => {
  it("changes only the matched rows and reports how many changed", async () => {
    const sent = stubFetch(200, { rows: [{ updated: 1 }] });
    const changed = await twinUpdate(
      "handoffs",
      { handoff_id: "eq.h1", status: "eq.waiting" },
      { status: "accepted", rep_name: "Dana Whitfield", accepted_at: new Date("2026-11-20T14:00:00Z"), notes: null }
    );
    expect(changed).toBe(1);
    expect(sqlOf(sent[0])).toBe(
      "update handoffs set status = 'accepted', rep_name = 'Dana Whitfield'," +
        " accepted_at = '2026-11-20T14:00:00.000Z', notes = null" +
        " where handoff_id = 'h1' and status = 'waiting' returning 1 as updated"
    );
  });

  it("reports 0 when nothing matched", async () => {
    stubFetch(200, { rows: [] });
    await expect(twinUpdate("handoffs", { handoff_id: "eq.h1" }, { status: "completed" })).resolves.toBe(0);
  });

  it("refuses an update without a match, so it can never touch every row", async () => {
    const sent = stubFetch(200, { rows: [] });
    await expect(twinUpdate("handoffs", {}, { status: "completed" })).rejects.toThrow(/match/);
    expect(sent).toHaveLength(0);
  });
});

describe("twinSelectAll", () => {
  const rows = (count: number) => Array.from({ length: count }, (_, i) => ({ call_id: `c${i}` }));

  it("pages through Twin's 500-row cap until a short page", async () => {
    const sent = stubFetchBy((_, init) => {
      const sql = JSON.parse(String(init.body)).sql as string;
      return { status: 200, body: { rows: sql.includes("offset 500") ? rows(20) : rows(500) } };
    });
    const all = await twinSelectAll("calls", { order: "started_at.desc", limit: "3" });
    expect(all).toHaveLength(520);
    expect(sent.map(sqlOf)).toEqual([
      "select * from calls order by started_at desc limit 500",
      "select * from calls order by started_at desc limit 500 offset 500",
    ]);
  });

  it("needs an order, so pages can't overlap", async () => {
    const sent = stubFetch(200, { rows: [] });
    await expect(twinSelectAll("calls", {})).rejects.toThrow(/order/);
    expect(sent).toHaveLength(0);
  });

  it("refuses a view of 5000 rows or more instead of looping on", async () => {
    const sent = stubFetch(200, { rows: rows(500) });
    await expect(twinSelectAll("calls", { order: "started_at.desc" })).rejects.toBeInstanceOf(TwinRejected);
    expect(sent).toHaveLength(10);
  });
});
