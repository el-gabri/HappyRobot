"""Run the fake TMS: python -m fake_tms --port 17159 --token dev-token --fault-rate 0.2 --seed 7"""

import argparse
import asyncio
from datetime import datetime

from carrier_api.tms.models import CHICAGO
from fake_tms.server import FakeTms, FaultPlan, load_default_board


def main() -> None:
    parser = argparse.ArgumentParser(description="Fault-injecting fake legacy TMS")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=17159)
    parser.add_argument("--token", default="dev-token")
    parser.add_argument("--fault-rate", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--hang-seconds", type=float, default=30.0)
    args = parser.parse_args()

    async def run() -> None:
        plan = FaultPlan.random(args.fault_rate, args.seed) if args.fault_rate > 0 else FaultPlan.none()
        server = FakeTms(
            load_default_board(),
            token=args.token,
            faults=plan,
            now=datetime.now(CHICAGO),
            hang_seconds=args.hang_seconds,
        )
        port = await server.start(args.host, args.port)
        print(f"fake TMS listening on {args.host}:{port} (fault rate {args.fault_rate})", flush=True)
        await asyncio.Event().wait()

    asyncio.run(run())


if __name__ == "__main__":
    main()
