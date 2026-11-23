"""Apply happyrobot/evals/*.json to the HappyRobot platform through its REST API (versions model).

The bodies are the ones the HappyRobot MCP tools take (create_prompt_test, create_adversarial_test).
Every test locks all seven tool actions to a mock, so no test reaches the Carrier Sales API.

    uv run python -m carrier_api.qa.apply_evals apply --target <target.json> --seeds <seeds.json> \
        [--only PT01,AT02] --out <ids.json>
    uv run python -m carrier_api.qa.apply_evals export-run --run-id <suite run id> --out <file.json>

The target file names the version's ids: use_case_id, prompt_node_id, agent_persistent_id, locks
(tool name -> Webhook POST child persistent id) and northstars (key -> persistent id).
"""

import argparse
import asyncio
import json
from pathlib import Path

import httpx

EVALS = Path(__file__).parents[4] / "happyrobot" / "evals"


class PlatformError(Exception):
    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"platform API answered {status}: {body[:300]}")
        self.status = status


def turn_messages(messages: list[dict], mocks: dict) -> list[dict]:
    """The platform's test_messages: tool arguments and results as JSON strings, and turn_index numbered
    the way the platform's own runs number it, by side: the greeting is turn 0, the caller's line 1, and
    Riley's tool calls, their results and Riley's reply share the next turn."""
    out: list[dict] = []
    turn, side = 0, None
    for message in messages:
        message_side = "caller" if message["role"] == "user" else "riley"
        if side is not None and message_side != side:
            turn += 1
        side = message_side
        entry = {"role": message["role"], "content": message.get("content", ""), "turn_index": turn}
        if message.get("tool_calls"):
            entry["tool_calls"] = [
                {"id": c["id"], "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])}}
                for c in message["tool_calls"]
            ]
        if message["role"] == "tool":
            entry["tool_call_id"] = message["tool_call_id"]
            entry["content"] = json.dumps(mocks[message["mock"]]["body"])
        out.append(entry)
    return out


def locks(test_mocks: dict, mocks: dict, defaults: dict, lock_ids: dict[str, str]) -> list[dict]:
    """One locked output per tool action: the test's mock where it names one, the default otherwise."""
    chosen = {**defaults, **test_mocks}
    return [
        {
            "nodePersistentId": lock_ids[tool],
            "mode": "skip_execution_with_mock_output",
            "mockOutput": {"source": "value", "value": {**mocks[name]["body"], "http_status_code": 200}},
        }
        for tool, name in sorted(chosen.items())
    ]


def prompt_test_body(test: dict, mocks: dict, defaults: dict, lock_ids: dict[str, str]) -> dict:
    body = {
        "name": f'{test["key"]} {test["name"]}',
        "description": f'Covers: {test["covers"]}.',
        "eval_mode": "custom",
        "test_messages": turn_messages(test["messages"], mocks),
        "expected_tool_calls": test["expected_tool_calls"],
        "expected_response": test["expected_response"],
        "node_overrides": locks(test["mocks"], mocks, defaults, lock_ids),
    }
    if "variables" in test:
        body["variables"] = test["variables"]
    return body


def adversarial_body(
    test: dict,
    mocks: dict,
    defaults: dict,
    lock_ids: dict[str, str],
    *,
    use_case_id: str,
    agent_persistent_id: str,
    seeds: list[dict],
    northstar_pids: dict[str, str],
    validation_version_id: str,
    environment: str = "development",
) -> dict:
    """validation_version_id: the version whose nodes the overrides name. The platform refuses node
    overrides on a versions-model test without it."""
    return {
        "validationVersionId": validation_version_id,
        "targetUseCaseId": use_case_id,
        "targetAgentNodePersistentId": agent_persistent_id,
        "mode": "agent_isolated",
        "seeds": seeds,
        "targetEnvironment": environment,
        "name": f'{test["key"]} {test["name"]}',
        "description": f'Covers: {test["covers"]}. Passes when: {test["pass_when"]}',
        "adversarialPrompt": test["persona"],
        "maxAdversaryMessages": test["max_adversary_messages"],
        "timeoutSeconds": test["timeout_seconds"],
        "gradingScope": {"mode": "selected", "northstar_persistent_ids": [northstar_pids[k] for k in test["grades"]]},
        "nodeOverrides": locks(test["mocks"], mocks, defaults, lock_ids),
    }


class PlatformClient:
    def __init__(self, base_url: str, api_key: str, http: httpx.AsyncClient, timeout_s: float = 30.0) -> None:
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._http = http
        self._timeout = timeout_s

    async def _send(self, method: str, path: str, body: dict | None = None) -> dict:
        response = await self._http.request(
            method, f"{self._base}{path}", json=body, headers=self._headers, timeout=self._timeout
        )
        if response.status_code >= 400:
            raise PlatformError(response.status_code, response.text)
        return response.json()

    async def create_prompt_test(self, node_id: str, body: dict) -> str:
        return (await self._send("POST", f"/nodes/{node_id}/custom-evals", body))["test"]["id"]

    async def create_adversarial_test(self, body: dict) -> str:
        return (await self._send("POST", "/e2e-scenarios/", body))["scenario"]["id"]

    async def update_prompt_test(self, test_id: str, body: dict) -> str:
        await self._send("PATCH", f"/custom-evals/{test_id}", body)
        return test_id

    async def update_adversarial_test(self, test_id: str, body: dict) -> str:
        # The PATCH schema refuses the create-only target workflow (400 "Unrecognized key").
        update = {k: v for k, v in body.items() if k != "targetUseCaseId"}
        await self._send("PATCH", f"/e2e-scenarios/{test_id}", update)
        return test_id

    async def export_suite_run(self, run_id: str, out: Path) -> dict:
        result = await self._send("GET", f"/test-suites/runs/{run_id}")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return result


def _load(name: str) -> dict:
    return json.loads((EVALS / name).read_text(encoding="utf-8"))


async def _apply(args: argparse.Namespace, client: PlatformClient) -> dict[str, str]:
    target = json.loads(Path(args.target).read_text(encoding="utf-8"))
    mock_file = _load("tool-mocks.json")
    mocks, defaults = mock_file["mocks"], mock_file["defaults"]
    only = set(args.only.split(",")) if args.only else None
    existing = json.loads(Path(args.existing).read_text(encoding="utf-8")) if args.existing else {}
    existing = existing.get("tests", existing)  # the committed ids file nests them under "tests"
    ids: dict[str, str] = {}
    for test in _load("prompt-tests.json")["prompt_tests"]:
        if only is None or test["key"] in only:
            body = prompt_test_body(test, mocks, defaults, target["locks"])
            if test["key"] in existing:
                body["validation_version_id"] = target["version_id"]
                ids[test["key"]] = await client.update_prompt_test(existing[test["key"]], body)
            else:
                ids[test["key"]] = await client.create_prompt_test(target["prompt_node_id"], body)
            print(f'{test["key"]}: {ids[test["key"]]}')
    adversarial = [t for t in _load("adversarial-tests.json")["adversarial_tests"] if only is None or t["key"] in only]
    if adversarial:
        seeds = json.loads(Path(args.seeds).read_text(encoding="utf-8"))
        for test in adversarial:
            body = adversarial_body(
                test, mocks, defaults, target["locks"], use_case_id=target["use_case_id"],
                agent_persistent_id=target["agent_persistent_id"], seeds=seeds, northstar_pids=target["northstars"],
                validation_version_id=target["version_id"],
            )
            if test["key"] in existing:
                ids[test["key"]] = await client.update_adversarial_test(existing[test["key"]], body)
            else:
                ids[test["key"]] = await client.create_adversarial_test(body)
            print(f'{test["key"]}: {ids[test["key"]]}')
    return ids


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Apply happyrobot/evals to the platform, or export a suite run.")
    sub = parser.add_subparsers(dest="command", required=True)
    apply = sub.add_parser("apply")
    apply.add_argument("--target", required=True)
    apply.add_argument("--seeds")
    apply.add_argument("--only", help="comma-separated keys, e.g. PT01,AT02")
    apply.add_argument("--existing", help="ids file of tests already on the platform: these are updated in place")
    apply.add_argument("--out", required=True)
    export = sub.add_parser("export-run")
    export.add_argument("--run-id", required=True)
    export.add_argument("--out", required=True)
    return parser


async def amain(argv: list[str] | None = None, client: PlatformClient | None = None) -> int:
    args = _parser().parse_args(argv)
    if client is None:
        from carrier_api.config import Settings

        settings = Settings()
        async with httpx.AsyncClient() as http:
            platform = PlatformClient(
                settings.happyrobot_api_base, settings.happyrobot_api_key.get_secret_value(), http
            )
            return await _run(args, platform)
    return await _run(args, client)


async def _run(args: argparse.Namespace, client: PlatformClient) -> int:
    if args.command == "export-run":
        result = await client.export_suite_run(args.run_id, Path(args.out))
        print(f"wrote {args.out} ({len(result.get('results', []))} results)")
        return 0
    ids = await _apply(args, client)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(ids, indent=2) + "\n", encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(amain(argv))


if __name__ == "__main__":
    raise SystemExit(main())
