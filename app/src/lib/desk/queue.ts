// The Senior Rep Queue's rules (spec §15): which action moves a handoff where.

import type { HandoffRow, HandoffStatus } from "@/lib/desk/types";

export type QueueAction = "accept" | "confirm" | "release";

export const QUEUE_ACTIONS: readonly QueueAction[] = ["accept", "confirm", "release"];

const MOVES: Record<QueueAction, Partial<Record<HandoffStatus, HandoffStatus>>> = {
  accept: { waiting: "accepted" },
  confirm: { waiting: "completed", accepted: "completed" },
  release: { waiting: "cancelled", accepted: "cancelled" },
};

/** The status an action leads to, or null when it doesn't apply to the current status. */
export function transition(current: HandoffStatus, action: QueueAction): HandoffStatus | null {
  return MOVES[action][current] ?? null;
}

const KIND_ORDER: Record<HandoffRow["kind"], number> = {
  booking_confirmation: 0,
  callback: 1,
  verification_needed: 2,
};

/** Booking confirmations first, then callbacks, then verification tasks; oldest first within each. */
export function queueOrder(handoffs: HandoffRow[]): HandoffRow[] {
  return [...handoffs].sort(
    (a, b) => KIND_ORDER[a.kind] - KIND_ORDER[b.kind] || (a.created_at ?? "").localeCompare(b.created_at ?? "")
  );
}
