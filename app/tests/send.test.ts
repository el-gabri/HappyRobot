import { afterEach, describe, expect, it, vi } from "vitest";

import { NETWORK_ERROR, sendJson } from "@/components/desk/send";
import { stubFetch } from "./helpers/fetch";

afterEach(() => vi.unstubAllGlobals());

// Plan 3 review: a network error left the action buttons disabled.
describe("sendJson", () => {
  it("turns a network failure into an error instead of throwing", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    await expect(sendJson("/api/queue/h1", { method: "POST" })).resolves.toEqual({ ok: false, status: null, error: NETWORK_ERROR });
  });

  it("passes on the route's own error message", async () => {
    stubFetch(409, { error: "Someone else changed it." });
    await expect(sendJson("/api/policy", { method: "PUT" })).resolves.toEqual({ ok: false, status: 409, error: "Someone else changed it." });
  });

  it("returns the body of a success", async () => {
    stubFetch(200, { policy: { round_to: 5 } });
    await expect(sendJson("/api/policy", { method: "PUT" })).resolves.toEqual({ ok: true, body: { policy: { round_to: 5 } } });
  });
});
