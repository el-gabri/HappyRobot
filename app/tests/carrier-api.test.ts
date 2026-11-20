import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CarrierApiUnavailable, getHealth } from "@/lib/desk/carrier-api";
import { stubFetch } from "./helpers/fetch";

const API = "https://carrier-api.example.test";
const HEALTH = {
  ok: true,
  tms: { circuit: "closed", forced_reason: null, board_size: 50, board_age_s: 12, totals: { requests: 10 } },
  twin: { queue_depth: 0, dropped: 0 },
  fmcsa: { cache_entries: 1 },
};

beforeEach(() => {
  vi.stubEnv("CARRIER_API_URL", `${API}/`);
  vi.stubEnv("CARRIER_ADMIN_KEY", "admin-key");
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

it("reads the API's health with the app's admin key", async () => {
  const sent = stubFetch(200, HEALTH);
  await expect(getHealth()).resolves.toEqual(HEALTH);
  expect(sent[0].url).toBe(`${API}/v1/admin/health`);
  expect(new Headers(sent[0].init.headers).get("authorization")).toBe("Bearer admin-key");
});

it("reports the API as unavailable on an error answer", async () => {
  stubFetch(500, { error: "boom" });
  await expect(getHealth()).rejects.toBeInstanceOf(CarrierApiUnavailable);
});

it("reports it as unavailable, without calling out, when the app isn't configured", async () => {
  vi.stubEnv("CARRIER_ADMIN_KEY", "");
  const sent = stubFetch(200, HEALTH);
  await expect(getHealth()).rejects.toBeInstanceOf(CarrierApiUnavailable);
  expect(sent).toHaveLength(0);
});
