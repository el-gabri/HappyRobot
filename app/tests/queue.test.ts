import { expect, it } from "vitest";
import { queueOrder, transition } from "@/lib/desk/queue";
import type { HandoffRow } from "@/lib/desk/types";

it.each([
  ["waiting", "accept", "accepted"],
  ["waiting", "confirm", "completed"],
  ["accepted", "confirm", "completed"],
  ["waiting", "release", "cancelled"],
  ["accepted", "release", "cancelled"],
  ["accepted", "accept", null],
  ["completed", "confirm", null],
  ["completed", "release", null],
  ["cancelled", "accept", null],
] as const)("%s + %s -> %s", (current, action, next) => {
  expect(transition(current, action)).toBe(next);
});

it("puts booking confirmations first, then callbacks, then verification tasks, oldest first", () => {
  const handoff = (id: string, kind: HandoffRow["kind"], created_at: string) =>
    ({ handoff_id: id, kind, created_at }) as HandoffRow;
  const ordered = queueOrder([
    handoff("v", "verification_needed", "2026-11-20T10:00:00.000Z"),
    handoff("c2", "callback", "2026-11-20T12:00:00.000Z"),
    handoff("b2", "booking_confirmation", "2026-11-20T11:00:00.000Z"),
    handoff("c1", "callback", "2026-11-20T09:00:00.000Z"),
    handoff("b1", "booking_confirmation", "2026-11-20T08:00:00.000Z"),
  ]);
  expect(ordered.map((row) => row.handoff_id)).toEqual(["b1", "b2", "c1", "c2", "v"]);
});
