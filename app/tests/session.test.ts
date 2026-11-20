import { afterEach, describe, expect, it, vi } from "vitest";

// The real helper asks the HappyRobot platform who the cookie's owner is: an external call.
vi.mock("@/lib/auth", () => ({ getCurrentUser: vi.fn() }));

import { getCurrentUser } from "@/lib/auth";
import { Unauthorized, requireUser, unauthorized } from "@/lib/desk/session";

afterEach(() => {
  vi.mocked(getCurrentUser).mockReset();
});

describe("requireUser", () => {
  it("throws Unauthorized when no one is signed in", async () => {
    vi.mocked(getCurrentUser).mockResolvedValue(null);
    await expect(requireUser()).rejects.toBeInstanceOf(Unauthorized);
  });

  it("returns the signed-in email and display name", async () => {
    vi.mocked(getCurrentUser).mockResolvedValue({
      sub: "u1",
      email: "dana@example.com",
      first_name: "Dana",
      last_name: "Whitfield",
    });
    await expect(requireUser()).resolves.toEqual({ email: "dana@example.com", name: "Dana Whitfield" });
  });

  it("falls back to the email when the user has no name", async () => {
    vi.mocked(getCurrentUser).mockResolvedValue({ sub: "u2", email: "ops@example.com" });
    await expect(requireUser()).resolves.toEqual({ email: "ops@example.com", name: "ops@example.com" });
  });
});

it("answers 401 with the same body the middleware uses", async () => {
  const response = unauthorized();
  expect(response.status).toBe(401);
  expect(await response.json()).toEqual({ error: "Unauthorized" });
});
