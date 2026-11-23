import { NextRequest, NextResponse } from "next/server";

import { audit } from "@/lib/desk/audit";
import { DEFAULT_POLICY, type Policy, validatePolicy } from "@/lib/desk/policy";
import { BadRequest, guarded } from "@/lib/desk/route";
import { twinInsert, twinSelect, twinUpdate } from "@/lib/desk/twin";
import type { PolicyRow } from "@/lib/desk/types";

export const dynamic = "force-dynamic";

const DEFAULT_ROW = { policy_id: "eq.default" };

type StoredPolicy = Policy & { updated_by: string | null; updated_at: string | null };

const values = (policy: Policy): Policy => ({
  round1_pct: policy.round1_pct,
  round2_pct: policy.round2_pct,
  round3_pct: policy.round3_pct,
  round_to: policy.round_to,
});

/** The stored policy, or the API's defaults when there's no row (the API falls back to them too). */
async function currentPolicy(): Promise<StoredPolicy> {
  const [row] = await twinSelect<PolicyRow>("negotiation_policy", { ...DEFAULT_ROW, limit: "1" });
  if (!row) return { ...DEFAULT_POLICY, updated_by: null, updated_at: null };
  return {
    round1_pct: Number(row.round1_pct),
    round2_pct: Number(row.round2_pct),
    round3_pct: Number(row.round3_pct),
    round_to: Number(row.round_to),
    updated_by: row.updated_by,
    updated_at: row.updated_at,
  };
}

const stale = () =>
  NextResponse.json({ error: "Someone else changed the policy. Reload to see it before saving." }, { status: 409 });

export async function GET(_request: NextRequest) {
  return guarded(async () => NextResponse.json({ policy: await currentPolicy() }));
}

/**
 * Replace the negotiation policy. The API re-reads it at most 30 s later; the 3-round cap and the
 * ceiling stay fixed in the API's code whatever is stored here.
 */
export async function PUT(request: NextRequest) {
  return guarded(async (user) => {
    const input = await request.json().catch(() => null);
    const checked = validatePolicy(input);
    if (!checked.ok) throw new BadRequest(checked.errors.join("; "));
    const policy = checked.value;
    // The page sends the updated_at it showed (null for the API's defaults). Saving over a newer
    // policy would undo someone else's change, so a mismatch, here or at the conditional update, is a 409.
    const expected = (input as { expected_updated_at?: unknown }).expected_updated_at;
    const before = await currentPolicy();
    if (expected !== before.updated_at) return stale();
    const stamp = { updated_by: user.email, updated_at: new Date() };
    if (before.updated_at === null) {
      await twinInsert("negotiation_policy", { policy_id: "default", ...policy, ...stamp });
    } else {
      const changed = await twinUpdate(
        "negotiation_policy", { ...DEFAULT_ROW, updated_at: `eq.${before.updated_at}` }, { ...policy, ...stamp }
      );
      if (changed === 0) return stale();
    }
    await audit(user.email, "policy.update", "default", { before: values(before), after: policy });
    return NextResponse.json({ policy: { ...policy, updated_by: user.email, updated_at: stamp.updated_at.toISOString() } });
  });
}
