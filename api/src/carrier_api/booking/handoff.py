"""The mocked Senior Rep Queue: transfers become queued tasks (web calls can't transfer)."""

import uuid
from dataclasses import dataclass
from typing import Literal

from carrier_api.clock import Clock

HandoffKind = Literal["booking_confirmation", "callback", "verification_needed"]


@dataclass(frozen=True)
class Handoff:
    handoff_id: str
    kind: str
    rep_name: str | None


class HandoffService:
    def __init__(self, writer, clock: Clock, roster: list[str]) -> None:
        self._writer = writer
        self._clock = clock
        self._roster = list(roster) or ["our senior team"]
        self._next = 0

    async def create(self, state, kind: HandoffKind, notes: str | None) -> Handoff:
        rep_name = None
        if kind == "booking_confirmation":
            rep_name = self._roster[self._next % len(self._roster)]
            self._next += 1
        handoff = Handoff(str(uuid.uuid4()), kind, rep_name)
        await self._writer.write_now(
            "insert",
            "handoffs",
            values={
                "handoff_id": handoff.handoff_id,
                "kind": kind,
                "call_id": state.call_id,
                "load_id": state.agreed_load_id,
                "mc_number": state.mc_number,
                "carrier_name": state.carrier_name,
                "agreed_rate": state.agreed_rate,
                "booking_ref": state.booking_ref,
                "status": "waiting",
                "rep_name": rep_name,
                "notes": notes,
                "created_at": self._clock.now(),
            },
        )
        return handoff
