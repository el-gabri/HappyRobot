"""TMS resilience run (spec §17): N read-only operations against a TMS through the production adapter,
reporting the raw per-attempt fault rate against the share of operations that got an answer.

    uv run python -m carrier_api.qa.resilience --operations 200 --out ../docs/qa/resilience-run.json

It only queries and reads loads. It never books: LOAD_BOOK is permanent for our token.
"""

import argparse
import asyncio
import json
import math
import random
import statistics
import time
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from carrier_api.clock import SystemClock
from carrier_api.tms.circuit import CircuitBreaker
from carrier_api.tms.client import TmsClient
from carrier_api.tms.errors import TmsError, TmsUnknownLoad
from carrier_api.tms.metrics import TmsMetrics
from carrier_api.tms.models import LoadQuery
from carrier_api.tms.schema import EQUIPMENT_TYPES

FAULT_KEYS = ("timeouts", "partials", "malformed", "server_errors")


@dataclass(frozen=True)
class ResilienceReport:
    operations: int
    answered: int
    failed: int
    failures: dict[str, int]
    attempts: int
    faults: dict[str, int]
    raw_fault_rate: float
    success_rate: float
    p50_ms: int
    p95_ms: int
    circuit_opens: int
    started_at: str
    finished_at: str

    def to_dict(self) -> dict:
        return asdict(self)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


async def run_resilience(
    client: TmsClient,
    operations: int = 200,
    *,
    seed: int = 7,
    pause_s: float = 0.1,
    query_deadline_s: float = 6.0,
    get_deadline_s: float = 5.0,
) -> ResilienceReport:
    """Even operations query one equipment type (cycling through all five); odd ones read a load from
    the latest successful query. A failed operation is counted, never raised."""
    rng = random.Random(seed)
    started_at = _now()
    before = client.metrics.totals()
    latencies: list[float] = []
    failures: Counter[str] = Counter()
    answered = 0
    circuit_opens = 0
    load_ids: list[str] = []
    state = client.circuit.state
    for i in range(operations):
        began = time.perf_counter()
        try:
            if i % 2 == 0 or not load_ids:
                equipment = EQUIPMENT_TYPES[(i // 2) % len(EQUIPMENT_TYPES)]
                loads = await client.query(LoadQuery(equipment=equipment), deadline_s=query_deadline_s)
                if loads:
                    load_ids = [load.load_id for load in loads]
            else:
                await client.get(rng.choice(load_ids), deadline_s=get_deadline_s)
            answered += 1
        except TmsUnknownLoad:
            answered += 1  # a final answer from the TMS: the adapter did its job
        except TmsError as exc:
            failures[type(exc).__name__] += 1
        latencies.append((time.perf_counter() - began) * 1000)
        if client.circuit.state == "open" and state != "open":
            circuit_opens += 1
        state = client.circuit.state
        if pause_s:
            await asyncio.sleep(pause_s)

    after = client.metrics.totals()
    delta = {key: after[key] - before.get(key, 0) for key in after}
    attempts = delta["requests"]
    ordered = sorted(latencies)
    return ResilienceReport(
        operations=operations,
        answered=answered,
        failed=operations - answered,
        failures=dict(failures),
        attempts=attempts,
        faults={key: delta[key] for key in (*FAULT_KEYS, "errors")},
        raw_fault_rate=sum(delta[key] for key in FAULT_KEYS) / attempts if attempts else 0.0,
        success_rate=answered / operations if operations else 0.0,
        p50_ms=int(statistics.median(ordered)) if ordered else 0,
        p95_ms=int(ordered[math.ceil(0.95 * len(ordered)) - 1]) if ordered else 0,
        circuit_opens=circuit_opens,
        started_at=started_at,
        finished_at=_now(),
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only TMS resilience run through the production adapter.")
    parser.add_argument("--operations", type=int, default=200)
    parser.add_argument("--out", required=True)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--pause", type=float, default=0.1, help="seconds between operations")
    return parser


async def amain(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    from carrier_api.config import Settings

    settings = Settings()
    client = TmsClient(
        settings.tms_host,
        settings.tms_port,
        settings.tms_token.get_secret_value(),
        metrics=TmsMetrics(),
        circuit=CircuitBreaker(SystemClock()),
    )
    report = await run_resilience(client, args.operations, seed=args.seed, pause_s=args.pause)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    print(f"operations      {report.operations}")
    print(f"answered        {report.answered}  ({report.success_rate:.1%})")
    print(f"attempts        {report.attempts}")
    print(f"raw fault rate  {report.raw_fault_rate:.1%}  {report.faults}")
    print(f"latency p50/p95 {report.p50_ms} ms / {report.p95_ms} ms")
    print(f"circuit opens   {report.circuit_opens}")
    print(f"wrote {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(amain(argv))


if __name__ == "__main__":
    raise SystemExit(main())
