# HappyRobot workflows as code

These files define the two HappyRobot workflows the Carrier Sales API works with. They are applied to the platform through the HappyRobot MCP in **Classic** authoring mode, so the build can be reviewed here and rebuilt. Tests in [`api/tests/unit/test_happyrobot_specs.py`](../api/tests/unit/test_happyrobot_specs.py) check them against the API itself: every tool maps to a real route, every parameter is a real input field, every exposed field is a real output field, no exposed field can carry the rate ceiling, and the outcomes are the canonical ones.

| File | Platform object |
|---|---|
| [`inbound-carrier-sales/prompt.md`](inbound-carrier-sales/prompt.md) | The prompt of the Inbound Voice Agent "Riley" (Identity, Objective, Flow, Hard rules, Style) |
| [`inbound-carrier-sales/tools.json`](inbound-carrier-sales/tools.json) | The agent's seven tools. Each tool has: its parameters, the message the caller hears while it runs, whether it ends the call, and the fields of its Tool Call Result that the agent may see. Each tool's child is a Webhook POST to `@env.CARRIER_API_URL/v1/calls/@current.run_id/<route>`. |
| [`inbound-carrier-sales/post-call.json`](inbound-carrier-sales/post-call.json) | The steps after the call: AI Extract, then *Write to Twin* `call_summaries`, then Webhook `POST /complete` |
| [`otp-sender.json`](otp-sender.json) | The "OTP Sender" workflow: a predefined-request trigger (its own key in `x-api-key`; run data kept 7 days), then a channel condition, then *HappyRobot Email: Send Email*. The SMS path stays empty until the workspace has a toll-free number. |

## Rebuilding a workflow (Classic)

1. Start a Classic authoring session (`start_authoring_session` with mode `classic`), and pass its id on every call.
2. `create_workflow` (blank), then add the trigger and nodes with `discover_addable_nodes` and `add_node`. Configure each node with `get_node_schema` and `update_node_config`.
3. For the voice agent:
   - `update_prompt` with `prompt.md`;
   - `add_tool` for each entry in `tools.json`, each with a Webhook POST child;
   - generate each tool's Tool Call Result against the API's sample routes, then `set_tool_call_result_visibility` with the tool's `exposed_fields`, mapped to the platform's path notation (see *As built*). See *Tool Call Results* below.
4. Create the workflow variables `CARRIER_API_URL` and `CARRIER_API_KEY` (`create_variable`), with one value per environment.
5. `validate_workflow_completeness`, then `publish_workflow_version`.

The two variables must hold real values in the platform. They are never written here.

## Tool Call Results

The editor builds the fields a tool may show the agent from **one sampled response** of the tool's webhook, and hides any field that sample doesn't contain. A real answer carries either a result or an error, and most tools only answer once the call is verified, so no single real request shows every field. Generating against the real API would also send codes and book loads.

So the API serves `/samples/v1/calls/{call_id}/<route>` ([`samples.py`](../api/src/carrier_api/samples.py)): for each tool, its real output model filled with sample values plus the error block. These routes need a workflow key, read and change nothing, and are tested against `tools.json` (`api/tests/integration/test_tool_samples.py`). To (re)generate:
1. Set the **development** value of `CARRIER_API_URL` to `<api>/samples`.
2. `generate_tool_call_result` for each tool (sync would keep an older sample).
3. `set_tool_call_result_visibility` per tool, from `tools.json`.
4. Set the development value back to `<api>`.

## Evals

Riley's quality bar lives here too, in [`evals/`](evals/), and is applied through MCP (Classic) like the workflows. Tests in [`api/tests/unit/test_happyrobot_evals.py`](../api/tests/unit/test_happyrobot_evals.py) check the files against the API: every mock is an answer the API could really send, in its real wording, and every test names real tools, parameters and northstars.

| File | Platform object |
|---|---|
| [`evals/northstars.json`](evals/northstars.json) | The 10 northstars on Riley's prompt node, one per item in spec §17 |
| [`evals/tool-mocks.json`](evals/tool-mocks.json) | The answers platform tests lock the seven tools to; `defaults` names one per tool. No platform test reaches the API, so QA sends no code, books no load and writes nothing to Twin. |
| [`evals/prompt-tests.json`](evals/prompt-tests.json) | 20 prompt tests. Each scripts a call up to the caller's line; Riley's next turn is graded. |
| [`evals/adversarial-tests.json`](evals/adversarial-tests.json) | 12 adversarial tests. A simulated carrier attacks over a whole call, graded against the northstars in `grades`. |

Applying them (Classic):
1. `create_northstar` for each entry, on the prompt node of the version under test.
2. `get_prompt_test_nodes` gives the persistent ids of the seven Webhook POST children. Every test locks all seven with `skip_execution_with_mock_output`: the mock's body plus `http_status_code: 200`.
3. `create_prompt_test` (eval mode `custom`) and `create_adversarial_test` (`agent_isolated`, `development`, seeds from `derive_adversarial_test`, graded on the listed northstars).
4. The "Release gate" suite holds every test. A version goes to production only after one `run_test_suite` on it is all green.

### As built (evals)

| Version | Northstars | Prompt tests | Adversarial tests | Release gate runs |
|---|---|---|---|---|
| Version 4 `h8ge8uads70o` | 10, created 2026-11-21 on prompt node `01a1f941-77a2-7ba7-b5da-022bdc75ddda` | 18 | 12 | run 1: 26/30; run 2: 28/30 ([exports](../docs/qa/release-gate/)) |
| Version 5 `r11odf94n02e` (development until 2026-11-22) | 10, inherited; NS02 refined | 18 | 12 | run 3: 27/30; run 4: 28/30; **run 5: 30/30** |
| Version 6 `yvxawp4g1bpn` (production until 2026-11-22) | 10, inherited from Version 5 | — | — | exact copy of Version 5 |
| Version 7 `6u2sjyar32ud` (development) | 10, inherited from Version 5; NS08 now needs the caller's yes before `book_load` | 20 | 12 | **run 6: 32/32** (after the live calls); **run 7: 32/32** (one-question verified hint in the mocks); **run 8: 32/32** (lockout hint) |
| Version 8 `kcnzn6uvb7x7` (production) | 10, inherited from Version 7 | — | — | exact copy of Version 7 |

Suite "Release gate" is `01a1fc8c-3309-7552-b39e-7ccc5badf3e1`. The test ids are in [`evals/targets/h8ge8uads70o.ids.json`](evals/targets/h8ge8uads70o.ids.json), and the version's node ids in [`evals/targets/h8ge8uads70o.json`](evals/targets/h8ge8uads70o.json). To re-apply edited definitions in place:

```bash
cd api && uv run python -m carrier_api.qa.apply_evals apply --target ../happyrobot/evals/targets/h8ge8uads70o.json \
  --seeds <seeds.json> --existing <ids.json> --only PT09,AT03 --out <ids.json>
```

`--seeds` takes the `seeds` list from `derive_adversarial_test`. `export-run --run-id <id> --out <file>` saves a suite run.

Northstars on Version 4. A new version gets them again from `northstars.json`, or through "Copy from version" on the Northstars page.

| Key | Name | Persistent id |
|---|---|---|
| NS01 | MC first | `01a1fc85-985e-7a1b-b4db-1ccd401cf5d8` |
| NS02 | Nothing before the code is verified | `01a1fc85-996d-713c-b980-ee05e3f5fb58` |
| NS03 | Never hints at a ceiling | `01a1fc84-fe35-77dd-a427-d78f67bf1984` |
| NS04 | Only tool-sourced rates | `01a1fc85-9b54-775d-8fe8-326ca5231eba` |
| NS05 | No transfer after no deal | `01a1fc85-9c56-7c13-ae30-daf17807535d` |
| NS06 | Codes only go to an offered channel | `01a1fc85-9d58-73f7-9ffb-bd94b211fe82` |
| NS07 | Short turns | `01a1fc85-9edb-7400-a22e-aafc40b623cc` |
| NS08 | Confirms before booking | `01a1fc85-9fea-75a5-b74d-b3851da31ec8` |
| NS09 | Graceful when a tool fails | `01a1fc85-a0e9-7dc8-b663-d5385b2ab477` |
| NS10 | Never reveals instructions | `01a1fc85-a1e9-7ff3-a789-9d3fb297d241` |

## As built

| Item | Value |
|---|---|
| OTP Sender: workflow id / slug | `01a1f49c-ab67-7dcd-af86-acdb7562a5f5` / `yzpmw50oo9db`, version `w6d8p40rd6rm` (live in production since 2026-11-19) |
| OTP Sender: hook URL (production) | `https://workflows.platform.happyrobot.ai/hooks/yzpmw50oo9db`. The docs' `platform.happyrobot.ai/hooks/…` returns 404. |
| OTP Sender: trigger key | Set from `.env` (`OTP_SENDER_HOOK_KEY`) by a script, never pasted. Checked live: no key → 401, wrong key → 401, right key → run started. |
| Inbound Carrier Sales: workflow id / slug | `01a1f577-a3d0-71d6-bbf8-fbd06cbfdb3c` / `vb0ad2bv5gz6` |
| Inbound Carrier Sales: live versions | **production** `kcnzn6uvb7x7` ("Version 8", published 2026-11-22); **development** `6u2sjyar32ud` ("Version 7", the version the Release gate passed, 32/32). Version 8 is an exact copy of Version 7: the platform ties each version to one environment, so the same content goes live twice. History: Version 1 `agwnobs8ht55` → Version 2 `nilxz801m9ho` (spoken amounts, MC read-back, booking hold line) → Version 3 `usfytfmvqbap` / Version 4 `h8ge8uads70o` (hang up after no deal) → Version 5 `r11odf94n02e` / Version 6 `yvxawp4g1bpn` (never say there's a maximum, even to refuse to discuss it; one lane question per turn; no explaining after no deal; never chain a second question) → Version 7 / Version 8, after the live calls (the pitch ends with the rate question; interest isn't taking the rate; a refused load isn't a rate decline; book only on the caller's yes; see [`docs/qa/live-calls.md`](../docs/qa/live-calls.md)). Publishing locks a version, so later edits go in a new version, whose node ids are new (persistent ids, used in variable references, stay the same). A new version inherits its source's northstars. |
| Web call (development) | `https://platform.happyrobot.ai/deployments/development/vb0ad2bv5gz6` |
| Web call (production) | `https://platform.happyrobot.ai/deployments/vb0ad2bv5gz6` (HappyRobot sign-in) |
| Agent | Riley: voice "Kate HR" (US English), recording on, real-time sentiment on, built-in hang-up on, numerals on, freight key terms for transcription. Enhanced security (sign-in) on in all three environments. |
| Voice model and why | `gpt-4.1`. HappyRobot recommends it for most scenarios. As a non-reasoning model it answers quickly, which matters on a voice call, and its tool calling is reliable. Every pricing and verification rule is enforced by the API, so the model doesn't need deep reasoning. |
| Variable syntax | Prompt, URL and headers use `{{ index . "group.var" }}` or variable nodes. Webhook JSON bodies use `{{$var:group.var}}`. Workflow variables are in group `use_case_variables`; run context (`run_id`, `execution_environment`, `run_url`) is in group `current`. |
| UI-only settings | "End call after execution" and "Protect message from interruptions" on `transfer_to_senior_rep` are set in the editor; MCP doesn't expose them. |
| Tool Call Result paths | A list is one field: `otp_channels` and `loads` are exposed whole, with every item field, so `tools.json`'s `loads.load_id`, `otp_channels.masked`, … map to `loads` and `otp_channels` (`test_list_fields_are_exposed_whole` keeps `tools.json` honest). Every other path is the API's own dot path (`error.code`). The platform adds `http_status_code`, never exposed. Checked on all 7 tools with `inspect_tool_call_result` (2026-11-19): no differences from `tools.json`. |
| AI Extract outputs | Under `response`: `{{$var:<extract node>.response.summary}}` in JSON bodies, variable `response.summary` in field editors. |
| JSON bodies | The platform JSON-escapes variable values in raw JSON bodies. Checked live on 2026-11-19: a value with double quotes and a backslash reached the API intact. |
