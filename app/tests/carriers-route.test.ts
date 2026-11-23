import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/auth", () => ({ getCurrentUser: vi.fn() }));

import { GET as search } from "@/app/api/carriers/route";
import { GET as profile, POST as act } from "@/app/api/carriers/[mc]/route";
import { getCurrentUser } from "@/lib/auth";
import { sqlOf, stubFetchBy } from "./helpers/fetch";

beforeEach(() => {
  vi.stubEnv("HR_PLATFORM_URL", "https://platform.example.test");
  vi.stubEnv("TWIN_API_KEY", "twin-key");
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-20T15:00:00Z"));
  vi.mocked(getCurrentUser).mockResolvedValue({ sub: "u1", email: "ops@example.com", first_name: "Olive" });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.mocked(getCurrentUser).mockReset();
});

/** Twin: selects return `rows`; updates report `updated` rows changed. */
function twin(rows: unknown[] = [], updated = 1) {
  return stubFetchBy((_, init) => {
    const sql = JSON.parse(String(init.body)).sql as string;
    if (sql.startsWith("update")) return { status: 200, body: { rows: Array.from({ length: updated }, () => ({ updated: 1 })) } };
    return { status: 200, body: { rows: sql.startsWith("select") ? rows : [] } };
  });
}

const writes = (sent: { init: RequestInit }[]) =>
  sent.map((request) => sqlOf(request as never)).filter((sql) => !sql.startsWith("select"));

const post = (mc: string, body: unknown) =>
  act(new NextRequest(`http://localhost/api/carriers/${mc}`, { method: "POST", body: JSON.stringify(body) }), {
    params: Promise.resolve({ mc }),
  });

describe("GET /api/carriers", () => {
  it("searches by MC prefix when the query is digits", async () => {
    const sent = twin();
    await search(new NextRequest("http://localhost/api/carriers?q=133655"));
    expect(sqlOf(sent[0])).toBe("select * from carriers where mc_number like '133655%' order by updated_at desc limit 50");
  });

  it("searches the legal name, ignoring case, otherwise", async () => {
    const sent = twin();
    await search(new NextRequest("http://localhost/api/carriers?q=Schneider"));
    expect(sqlOf(sent[0])).toBe(
      "select * from carriers where legal_name ilike '%Schneider%' order by updated_at desc limit 50"
    );
  });

  it("takes wildcards in the query as plain text", async () => {
    const sent = twin();
    await search(new NextRequest("http://localhost/api/carriers?q=a*b%25c"));
    expect(sqlOf(sent[0])).toContain("legal_name ilike '%abc%'");
  });
});

describe("POST /api/carriers/[mc]", () => {
  it("refuses to block without a reason, writing nothing", async () => {
    const sent = twin();
    expect((await post("133655", { action: "block" })).status).toBe(400);
    expect(writes(sent)).toEqual([]);
  });

  it("blocks a carrier with the reason and who did it, and audits it", async () => {
    const sent = twin();
    expect((await post("133655", { action: "block", reason: "Double-brokering report" })).status).toBe(200);
    const [update, audit] = writes(sent);
    expect(update).toBe(
      "update carriers set status = 'blocked', block_reason = 'Double-brokering report'," +
        " updated_by = 'ops@example.com', updated_at = '2026-11-20T15:00:00.000Z'" +
        " where mc_number = '133655' returning 1 as updated"
    );
    expect(audit).toContain("'ops@example.com', 'carrier.block', '133655'");
  });

  it("unblocks a carrier and clears the reason", async () => {
    const sent = twin();
    expect((await post("133655", { action: "unblock" })).status).toBe(200);
    expect(writes(sent)[0]).toBe(
      "update carriers set status = 'active', block_reason = null, updated_by = 'ops@example.com'," +
        " updated_at = '2026-11-20T15:00:00.000Z' where mc_number = '133655' returning 1 as updated"
    );
  });

  it("sets the verified contact as a pair: a field left empty is cleared, never kept from the census", async () => {
    const sent = twin();
    expect((await post("133655", { action: "set_contact", email: "dispatch@carrier.example" })).status).toBe(200);
    expect(writes(sent)[0]).toBe(
      "update carriers set contact_email = 'dispatch@carrier.example', contact_phone = null, contact_source = 'ops_verified'," +
        " updated_by = 'ops@example.com', updated_at = '2026-11-20T15:00:00.000Z'" +
        " where mc_number = '133655' returning 1 as updated"
    );
    // The audit keeps a masked contact, not the full address.
    expect(writes(sent)[1]).toContain('"email":"d***@carrier.example"');
  });

  it("rejects a malformed email or a phone that isn't E.164", async () => {
    const sent = twin();
    expect((await post("133655", { action: "set_contact", email: "not-an-email" })).status).toBe(400);
    expect((await post("133655", { action: "set_contact", phone: "312-555-0123" })).status).toBe(400);
    expect((await post("133655", { action: "set_contact" })).status).toBe(400);
    expect(writes(sent)).toEqual([]);
  });

  it("creates the row to block an MC that hasn't called yet", async () => {
    const sent = twin([], 0);
    expect((await post("999999", { action: "block", reason: "fraud alert" })).status).toBe(200);
    const [update, insert, audit] = writes(sent);
    expect(update).toContain("where mc_number = '999999'");
    expect(insert).toBe(
      "insert into carriers (mc_number, status, block_reason, updated_by, updated_at)" +
        " values ('999999', 'blocked', 'fraud alert', 'ops@example.com', '2026-11-20T15:00:00.000Z')"
    );
    expect(audit).toContain("'carrier.block', '999999'");
    expect(audit).toContain('"created":true');
  });

  it("creates the row to set the verified contact of an MC that hasn't called yet", async () => {
    const sent = twin([], 0);
    expect((await post("999999", { action: "set_contact", phone: "+13125550123" })).status).toBe(200);
    expect(writes(sent)[1]).toBe(
      "insert into carriers (mc_number, contact_phone, contact_source, updated_by, updated_at)" +
        " values ('999999', '+13125550123', 'ops_verified', 'ops@example.com', '2026-11-20T15:00:00.000Z')"
    );
  });

  it("keys a new row the way the API looks MCs up: leading zeros dropped", async () => {
    const sent = twin([], 0);
    expect((await post("0999999", { action: "block", reason: "fraud alert" })).status).toBe(200);
    expect(writes(sent)[1]).toContain("values ('999999', 'blocked'");
    expect((await post("000", { action: "block", reason: "x" })).status).toBe(400);
  });

  it("answers 404 for a carrier that isn't on record", async () => {
    const sent = twin([], 0);
    expect((await post("999999", { action: "unblock" })).status).toBe(404);
    expect(writes(sent)).toHaveLength(1); // the update that matched nothing; no audit row
  });

  it("refuses a malformed MC, an unknown action and a signed-out user", async () => {
    twin();
    expect((await post("13x", { action: "unblock" })).status).toBe(400);
    expect((await post("133655", { action: "delete" })).status).toBe(400);
    vi.mocked(getCurrentUser).mockResolvedValue(null);
    expect((await post("133655", { action: "unblock" })).status).toBe(401);
  });
});

describe("GET /api/carriers/[mc]", () => {
  it("answers 404 when the carrier isn't on record", async () => {
    twin([]);
    const response = await profile(new NextRequest("http://localhost/api/carriers/999999"), {
      params: Promise.resolve({ mc: "999999" }),
    });
    expect(response.status).toBe(404);
  });

  it("returns the carrier with its calls and bookings", async () => {
    stubFetchBy((_, init) => {
      const sql = JSON.parse(String(init.body)).sql as string;
      if (sql.includes("from carriers")) return { status: 200, body: { rows: [{ mc_number: "133655", status: "active" }] } };
      if (sql.includes("from calls")) return { status: 200, body: { rows: [{ call_id: "run-1" }] } };
      return { status: 200, body: { rows: [{ booking_id: "b1" }] } };
    });
    const body = await (
      await profile(new NextRequest("http://localhost/api/carriers/133655"), { params: Promise.resolve({ mc: "133655" }) })
    ).json();
    expect(body).toEqual({
      carrier: { mc_number: "133655", status: "active" },
      calls: [{ call_id: "run-1" }],
      bookings: [{ booking_id: "b1" }],
    });
  });
});
