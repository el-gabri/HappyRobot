// The negotiation policy's rules, the same as the API's (api negotiation/policy.py): the three rounds
// increase strictly inside (0, 1), and offers round to one of a few dollar steps. The API ignores a
// stored row that breaks them and falls back to its defaults, so the app never writes one.
// Shared by the route and the Settings page (no server-only imports).

export type Policy = { round1_pct: number; round2_pct: number; round3_pct: number; round_to: number };

export const ROUNDING_STEPS: readonly number[] = [1, 5, 10, 25, 50];

/** What the API uses when no valid policy row is on record. */
export const DEFAULT_POLICY: Policy = { round1_pct: 0.4, round2_pct: 0.7, round3_pct: 0.9, round_to: 5 };

const ROUNDS = ["round1_pct", "round2_pct", "round3_pct"] as const;

export function validatePolicy(input: unknown): { ok: true; value: Policy } | { ok: false; errors: string[] } {
  if (typeof input !== "object" || input === null || Array.isArray(input)) {
    return { ok: false, errors: ["send the policy as an object"] };
  }
  const fields = input as Record<string, unknown>;
  const errors: string[] = [];
  const rounds = ROUNDS.map((key, index) => {
    const value = fields[key];
    if (typeof value !== "number" || !Number.isFinite(value)) {
      errors.push(`round ${index + 1} must be a number`);
      return NaN;
    }
    if (value <= 0 || value >= 1) errors.push(`round ${index + 1} must be above 0% and below 100%`);
    return value;
  });
  if (errors.length === 0 && !(rounds[0] < rounds[1] && rounds[1] < rounds[2])) {
    errors.push("each round must go further toward the ceiling than the one before");
  }
  const roundTo = fields.round_to;
  if (typeof roundTo !== "number" || !ROUNDING_STEPS.includes(roundTo)) {
    errors.push(`offers round to $${ROUNDING_STEPS.join(", $")}`);
  }
  if (errors.length > 0) return { ok: false, errors };
  return {
    ok: true,
    value: { round1_pct: rounds[0], round2_pct: rounds[1], round3_pct: rounds[2], round_to: roundTo as number },
  };
}

/**
 * The most Riley offers in each round, as the API's engine works it out (negotiation/engine.py
 * `targets`): posted + share × headroom, rounded down to the step, kept between posted and ceiling.
 * The real numbers also move by each load's secret offset. Worked in 1/10,000 dollars so it's exact.
 */
export function targetsBeforeJitter(policy: Policy, posted: number, ceiling: number): [number, number, number] {
  const cap = ceiling > posted ? ceiling : posted;
  const headroom = cap - posted;
  const target = (share: number) => {
    const raw = posted * 10_000 + Math.round(share * 10_000) * headroom;
    const rounded = Math.floor(raw / (policy.round_to * 10_000)) * policy.round_to;
    return Math.min(cap, Math.max(posted, rounded));
  };
  return [target(policy.round1_pct), target(policy.round2_pct), target(policy.round3_pct)];
}
