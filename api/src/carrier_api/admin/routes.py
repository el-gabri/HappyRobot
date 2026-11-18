"""GET /v1/admin/health and POST /v1/admin/tms/maintenance (admin keys only)."""

import logging

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from carrier_api.auth import require_admin
from carrier_api.deps import Deps
from carrier_api.text import clean_text

log = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/admin", dependencies=[Depends(require_admin)])


class MaintenanceIn(BaseModel):
    enabled: bool
    reason: str | None = None


def health_block(deps: Deps) -> dict:
    age = deps.board.age_s() if deps.board else None
    return {
        "ok": True,
        "tms": {
            "circuit": deps.tms.circuit.state if deps.tms else "unconfigured",
            "forced_reason": deps.tms.circuit.forced_reason if deps.tms else None,
            "board_size": deps.board.size() if deps.board else 0,
            "board_age_s": int(age) if age is not None else None,
            "totals": deps.tms.metrics.totals() if deps.tms else {},
        },
        "twin": {"queue_depth": deps.writer.queue_depth(), "dropped": deps.writer.dropped()},
        "fmcsa": {"cache_entries": deps.verifier.cache_entries()},
    }


@router.get("/health")
async def health(request: Request) -> dict:
    return health_block(request.app.state.deps)


@router.post("/tms/maintenance")
async def maintenance(body: MaintenanceIn, request: Request) -> dict:
    deps: Deps = request.app.state.deps
    if body.enabled:
        reason = clean_text(body.reason, 120) or "maintenance"
        deps.tms.circuit.force_open(reason)
        log.warning("TMS maintenance mode ON: %s", reason)
    else:
        deps.tms.circuit.clear_force()
        log.warning("TMS maintenance mode OFF")
    return health_block(deps)


async def health_snapshot_once(deps: Deps) -> None:
    """Queue one `tms_health` row for the window since the previous snapshot."""
    age = deps.board.age_s()
    row = deps.tms.metrics.snapshot_and_reset(
        deps.clock.now(), deps.tms.circuit.state, deps.board.size(), int(age) if age is not None else None
    )
    deps.writer.enqueue_insert("tms_health", row)
