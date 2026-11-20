import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/auth", () => ({ getCurrentUser: vi.fn() }));

import { GET } from "@/app/api/overview/route";
import { getCurrentUser } from "@/lib/auth";
import { sqlOf, stubFetchBy } from "./helpers/fetch";

const PLATFORM = "https://platform.example.test";
const API = "https://carrier-api.example.test";

function get(query = "") {
  return GET(new NextRequest(`http://localhost/api/overview${query}`));
}

beforeEach(() => {
  vi.stubEnv("HR_PLATFORM_URL", PLATFORM);
  vi.stubEnv("TWIN_API_KEY", "twin-key");
  vi.stubEnv("CARRIER_API_URL", API);
  vi.stubEnv("CARRIER_ADMIN_KEY", "admin-key");
  vi.mocked(getCurrentUser).mockResolvedValue({ sub: "u1", email: "ops@example.com" });
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.mocked(getCurrentUser).mockReset();
});

function twinAndApi(twinStatus = 200, apiStatus = 200) {
  return stubFetchBy((url) => {
    if (url.startsWith(PLATFORM)) return { status: twinStatus, body: twinStatus === 200 ? { rows: [] } : { error: "x" } };
    return {
      status: apiStatus,
      body: { ok: true, tms: { circuit: "closed", forced_reason: null, board_size: 50, board_age_s: 9 } },
    };
  });
}

it("answers 401 without touching Twin when no one is signed in", async () => {
  vi.mocked(getCurrentUser).mockResolvedValue(null);
  const sent = twinAndApi();
  const response = await get();
  expect(response.status).toBe(401);
  expect(sent).toHaveLength(0);
});

it("answers 503 'data unavailable' when Twin is down", async () => {
  twinAndApi(503);
  const response = await get();
  expect(response.status).toBe(503);
  expect(await response.json()).toEqual({ error: "data unavailable" });
});

describe("environment filter", () => {
  it("defaults to production, ignoring values it doesn't know", async () => {
    const sent = twinAndApi();
    expect((await get("?env=staging&env=x")).status).toBe(200);
    const callsQuery = sent.filter((request) => request.url.startsWith(PLATFORM)).map(sqlOf).find((sql) => sql.includes("from calls"));
    expect(callsQuery).toContain("environment in ('production')");
  });

  it("adds development when asked", async () => {
    const sent = twinAndApi();
    await get("?env=production&env=development");
    const callsQuery = sent.filter((request) => request.url.startsWith(PLATFORM)).map(sqlOf).find((sql) => sql.includes("from calls"));
    expect(callsQuery).toContain("environment in ('production', 'development')");
  });
});

it("still answers when the Carrier Sales API is down, with no API health", async () => {
  twinAndApi(200, 500);
  const response = await get();
  expect(response.status).toBe(200);
  const body = await response.json();
  expect(body.api).toBeNull();
  expect(body.today.handled).toBe(0);
});

it("passes on the API's TMS state when it answers", async () => {
  twinAndApi();
  const body = await (await get()).json();
  expect(body.api).toEqual({ circuit: "closed", maintenance: null, boardSize: 50, boardAgeS: 9 });
});
