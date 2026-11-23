import { expect, it } from "vitest";
import { targetsBeforeJitter, validatePolicy } from "@/lib/desk/policy";

const GOOD = { round1_pct: 0.4, round2_pct: 0.7, round3_pct: 0.9, round_to: 5 };

it("accepts the default policy", () => {
  expect(validatePolicy(GOOD)).toEqual({ ok: true, value: GOOD });
});

it.each([
  ["rounds that don't increase", { ...GOOD, round2_pct: 0.4 }],
  ["a first round at 0", { ...GOOD, round1_pct: 0 }],
  ["a last round at 100%", { ...GOOD, round3_pct: 1 }],
  ["a round above 100%", { ...GOOD, round3_pct: 1.2 }],
  ["a percentage sent as text", { ...GOOD, round1_pct: "0.4" }],
  ["rounding the API doesn't allow", { ...GOOD, round_to: 3 }],
  ["missing fields", { round1_pct: 0.4 }],
  ["not an object", null],
])("rejects %s, the same as the API would", (_, input) => {
  const result = validatePolicy(input);
  expect(result.ok).toBe(false);
  if (!result.ok) expect(result.errors.length).toBeGreaterThan(0);
});

it("works out each round's offer the way the API's engine does, rounding down to the step", () => {
  expect(targetsBeforeJitter({ round1_pct: 0.4, round2_pct: 0.7, round3_pct: 0.9, round_to: 5 }, 2000, 2400)).toEqual([2160, 2280, 2360]);
  expect(targetsBeforeJitter({ round1_pct: 0.41, round2_pct: 0.7, round3_pct: 0.9, round_to: 50 }, 2000, 2400)).toEqual([2150, 2250, 2350]);
});

it("holds every round at the posted rate when there's no headroom", () => {
  expect(targetsBeforeJitter({ round1_pct: 0.4, round2_pct: 0.7, round3_pct: 0.9, round_to: 5 }, 2000, 1900)).toEqual([2000, 2000, 2000]);
});
