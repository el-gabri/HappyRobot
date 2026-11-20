import "server-only";

import { twinInsert } from "@/lib/desk/twin";

/** One ops_audit row per ops write: who, what, on which record. */
export async function audit(actor: string, action: string, target: string, detail: object): Promise<void> {
  await twinInsert("ops_audit", {
    audit_id: crypto.randomUUID(),
    ts: new Date(),
    actor,
    action,
    target,
    detail,
  });
}

/** An ops action on a call, so it shows on that call's timeline. */
export async function callEvent(callId: string, type: string, by: string, detail: object): Promise<void> {
  await twinInsert("call_events", {
    event_id: crypto.randomUUID(),
    call_id: callId,
    ts: new Date(),
    type,
    actor: "ops",
    detail: { ...detail, by },
  });
}
