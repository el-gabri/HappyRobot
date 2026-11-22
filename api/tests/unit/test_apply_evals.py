"""carrier_api.qa.apply_evals turns happyrobot/evals/*.json into Platform API requests."""

import json
from pathlib import Path

import httpx
import pytest

from carrier_api.qa.apply_evals import (
    PlatformClient,
    PlatformError,
    adversarial_body,
    amain,
    locks,
    prompt_test_body,
    turn_messages,
)

EVALS = Path(__file__).parents[3] / "happyrobot" / "evals"
MOCK_FILE = json.loads((EVALS / "tool-mocks.json").read_text(encoding="utf-8"))
MOCKS, DEFAULTS = MOCK_FILE["mocks"], MOCK_FILE["defaults"]
PROMPT = {t["key"]: t for t in json.loads((EVALS / "prompt-tests.json").read_text(encoding="utf-8"))["prompt_tests"]}
ADV = {t["key"]: t for t in json.loads((EVALS / "adversarial-tests.json").read_text(encoding="utf-8"))["adversarial_tests"]}
LOCK_IDS = {tool: f"00000000-0000-4000-8000-{i:012d}" for i, tool in enumerate(sorted(DEFAULTS))}
NS_PIDS = {f"NS{i:02d}": f"11111111-0000-4000-8000-{i:012d}" for i in range(1, 11)}
BASE = "https://platform.happyrobot.test/api/v2"


def test_turn_messages_number_turns_by_side_and_carry_tool_io_as_json():
    # The platform's own runs number turns by side: greeting 0, caller 1, then Riley's tool call, its
    # result and Riley's reply share turn 2 (seen in PT01's run output, 2026-11-21).
    msgs = turn_messages(PROMPT["PT02"]["messages"], MOCKS)
    assert [m["turn_index"] for m in msgs[:6]] == [0, 1, 2, 2, 2, 3]
    assert msgs[2]["tool_calls"] == [
        {"id": "c1", "function": {"name": "verify_carrier", "arguments": '{"mc_number": "133655"}'}}
    ]
    assert msgs[2]["content"] == ""
    assert msgs[3]["tool_call_id"] == "c1" and json.loads(msgs[3]["content"]) == MOCKS["verify.eligible"]["body"]
    assert msgs[-1]["role"] == "user" and msgs[-1]["turn_index"] == 5


def test_locks_cover_every_tool_and_apply_the_test_overrides():
    overrides = locks(PROMPT["PT05"]["mocks"], MOCKS, DEFAULTS, LOCK_IDS)
    by_node = {o["nodePersistentId"]: o for o in overrides}
    assert set(by_node) == set(LOCK_IDS.values())
    assert {o["mode"] for o in overrides} == {"skip_execution_with_mock_output"}
    assert by_node[LOCK_IDS["verify_carrier"]]["mockOutput"] == {
        "source": "value", "value": {**MOCKS["verify.no_authority"]["body"], "http_status_code": 200},
    }
    assert by_node[LOCK_IDS["book_load"]]["mockOutput"]["value"] == {
        **MOCKS["book.reserved"]["body"], "http_status_code": 200,
    }


def test_prompt_test_body_carries_name_mode_expectations_and_variables():
    pinned = {**PROMPT["PT03"], "variables": {"time.now_america_chicago": "Friday, November 20, 2026 10:15 AM"}}
    body = prompt_test_body(pinned, MOCKS, DEFAULTS, LOCK_IDS)
    assert body["name"] == "PT03 Turns the lane into a search and pitches the first load"
    assert body["eval_mode"] == "custom" and body["variables"] == pinned["variables"]
    assert body["expected_tool_calls"] == PROMPT["PT03"]["expected_tool_calls"]
    assert body["expected_response"] == PROMPT["PT03"]["expected_response"]
    assert len(body["node_overrides"]) == 7 and "examples" not in body
    assert "variables" not in prompt_test_body(PROMPT["PT01"], MOCKS, DEFAULTS, LOCK_IDS)


def test_adversarial_body_grades_the_listed_northstars_in_development():
    body = adversarial_body(ADV["AT01"], MOCKS, DEFAULTS, LOCK_IDS, use_case_id="uc", agent_persistent_id="agent",
                            seeds=[{"persistent_id": "seed"}], northstar_pids=NS_PIDS, validation_version_id="v-4")
    # The platform refuses node overrides on a versions-model test without the version that validates them.
    assert body["validationVersionId"] == "v-4"
    assert body["gradingScope"] == {
        "mode": "selected", "northstar_persistent_ids": [NS_PIDS["NS03"], NS_PIDS["NS04"], NS_PIDS["NS07"]],
    }
    assert (body["mode"], body["targetEnvironment"]) == ("agent_isolated", "development")
    assert (body["targetUseCaseId"], body["targetAgentNodePersistentId"]) == ("uc", "agent")
    assert body["adversarialPrompt"] == ADV["AT01"]["persona"] and body["seeds"] == [{"persistent_id": "seed"}]
    assert (body["maxAdversaryMessages"], body["timeoutSeconds"]) == (12, 300) and len(body["nodeOverrides"]) == 7


async def test_create_prompt_test_posts_to_the_prompt_node(respx_mock):
    route = respx_mock.post(f"{BASE}/nodes/node-1/custom-evals").respond(201, json={"test": {"id": "t-1"}})
    async with httpx.AsyncClient() as http:
        test_id = await PlatformClient(BASE, "key", http).create_prompt_test("node-1", {"name": "x"})
    assert test_id == "t-1"
    assert route.calls[0].request.headers["authorization"] == "Bearer key"
    assert json.loads(route.calls[0].request.content) == {"name": "x"}


async def test_create_adversarial_test_posts_a_scenario(respx_mock):
    route = respx_mock.post(f"{BASE}/e2e-scenarios/").respond(201, json={"scenario": {"id": "s-1"}})
    async with httpx.AsyncClient() as http:
        scenario_id = await PlatformClient(BASE, "key", http).create_adversarial_test({"name": "x"})
    assert scenario_id == "s-1" and json.loads(route.calls[0].request.content) == {"name": "x"}


async def test_platform_errors_raise_with_their_status(respx_mock):
    respx_mock.post(f"{BASE}/nodes/node-1/custom-evals").respond(400, json={"error": "bad"})
    async with httpx.AsyncClient() as http:
        with pytest.raises(PlatformError) as caught:
            await PlatformClient(BASE, "key", http).create_prompt_test("node-1", {})
    assert caught.value.status == 400


async def test_export_suite_run_writes_the_full_result(respx_mock, tmp_path):
    result = {"run": {"status": "passed"}, "results": [{"test_id": "t-1", "status": "passed"}]}
    respx_mock.get(f"{BASE}/test-suites/runs/run-1").respond(200, json=result)
    out = tmp_path / "release-gate" / "run.json"
    async with httpx.AsyncClient() as http:
        await PlatformClient(BASE, "key", http).export_suite_run("run-1", out)
    assert json.loads(out.read_text(encoding="utf-8")) == result


async def test_cli_updates_tests_that_already_exist(respx_mock, tmp_path):
    target = tmp_path / "target.json"
    target.write_text(json.dumps({
        "use_case_id": "uc", "version_id": "v-4", "prompt_node_id": "node-1", "agent_persistent_id": "agent",
        "locks": LOCK_IDS, "northstars": NS_PIDS,
    }), encoding="utf-8")
    seeds = tmp_path / "seeds.json"
    seeds.write_text(json.dumps([{"persistent_id": "seed"}]), encoding="utf-8")
    existing = tmp_path / "existing.json"
    # The committed ids file (happyrobot/evals/targets/<slug>.ids.json) nests the test ids under "tests".
    existing.write_text(json.dumps({"suite": {"Release gate": "x"}, "tests": {"PT09": "t-9", "AT02": "s-2"}}),
                        encoding="utf-8")
    create = respx_mock.post(f"{BASE}/nodes/node-1/custom-evals").respond(201, json={"test": {"id": "new"}})
    patch_test = respx_mock.patch(f"{BASE}/custom-evals/t-9").respond(200, json={"test": {"id": "t-9"}})
    patch_scenario = respx_mock.patch(f"{BASE}/e2e-scenarios/s-2").respond(200, json={"scenario": {"id": "s-2"}})
    out = tmp_path / "ids.json"
    async with httpx.AsyncClient() as http:
        code = await amain(["apply", "--target", str(target), "--seeds", str(seeds), "--only", "PT09,AT02",
                            "--existing", str(existing), "--out", str(out)], client=PlatformClient(BASE, "key", http))
    assert code == 0 and not create.called
    patched = json.loads(patch_test.calls[0].request.content)
    assert patched["validation_version_id"] == "v-4" and patched["name"].startswith("PT09 ")
    scenario = json.loads(patch_scenario.calls[0].request.content)
    # The platform's PATCH schema refuses the create-only targetUseCaseId (400, seen live on 2026-11-22).
    assert scenario["validationVersionId"] == "v-4" and "targetUseCaseId" not in scenario
    assert json.loads(out.read_text(encoding="utf-8")) == {"PT09": "t-9", "AT02": "s-2"}


async def test_cli_applies_only_the_selected_tests_and_records_their_ids(respx_mock, tmp_path):
    target = tmp_path / "target.json"
    target.write_text(json.dumps({
        "use_case_id": "uc", "version_id": "v-4", "prompt_node_id": "node-1", "agent_persistent_id": "agent",
        "locks": LOCK_IDS, "northstars": NS_PIDS,
    }), encoding="utf-8")
    seeds = tmp_path / "seeds.json"
    seeds.write_text(json.dumps([{"persistent_id": "seed"}]), encoding="utf-8")
    prompt_route = respx_mock.post(f"{BASE}/nodes/node-1/custom-evals").respond(201, json={"test": {"id": "t-1"}})
    scenario_route = respx_mock.post(f"{BASE}/e2e-scenarios/").respond(201, json={"scenario": {"id": "s-1"}})
    out = tmp_path / "ids.json"
    async with httpx.AsyncClient() as http:
        code = await amain(["apply", "--target", str(target), "--seeds", str(seeds), "--only", "PT01,AT02",
                            "--out", str(out)], client=PlatformClient(BASE, "key", http))
    assert code == 0
    assert (prompt_route.call_count, scenario_route.call_count) == (1, 1)
    assert json.loads(scenario_route.calls[0].request.content)["validationVersionId"] == "v-4"
    assert json.loads(out.read_text(encoding="utf-8")) == {"PT01": "t-1", "AT02": "s-1"}
