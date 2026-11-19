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
   - `sync_tool_call_result`, then `set_tool_call_result_visibility` with the tool's `exposed_fields`, mapped to the platform's path notation (see *As built*).
4. Create the workflow variables `CARRIER_API_URL` and `CARRIER_API_KEY` (`create_variable`), with one value per environment.
5. `validate_workflow_completeness`, then `publish_workflow_version`.

The two variables must hold real values in the platform. They are never written here.

## As built

| Item | Value |
|---|---|
| OTP Sender: workflow id / slug | `01a1f49c-ab67-7dcd-af86-acdb7562a5f5` / `yzpmw50oo9db`, version `w6d8p40rd6rm` (live in production since 2026-11-19) |
| OTP Sender: hook URL (production) | `https://workflows.platform.happyrobot.ai/hooks/yzpmw50oo9db`. The docs' `platform.happyrobot.ai/hooks/…` returns 404. |
| OTP Sender: trigger key | Set from `.env` (`OTP_SENDER_HOOK_KEY`) by a script, never pasted. Checked live: no key → 401, wrong key → 401, right key → run started. |
| Inbound Carrier Sales: workflow id / slug | `01a1f577-a3d0-71d6-bbf8-fbd06cbfdb3c` / `vb0ad2bv5gz6`, draft version `agwnobs8ht55` |
| Inbound Carrier Sales: published version | *(after the API is live: Task 6, steps 8–10)* |
| Web call (development) | `https://platform.happyrobot.ai/deployments/development/vb0ad2bv5gz6` *(once published)* |
| Web call (production) | `https://platform.happyrobot.ai/deployments/vb0ad2bv5gz6` *(Task 7)* |
| Agent | Riley: voice "Kate HR" (US English), recording on, real-time sentiment on, built-in hang-up on, numerals on, freight key terms for transcription. Enhanced security (sign-in) on in all three environments. |
| Voice model and why | `gpt-4.1`. HappyRobot recommends it for most scenarios. As a non-reasoning model it answers quickly, which matters on a voice call, and its tool calling is reliable. Every pricing and verification rule is enforced by the API, so the model doesn't need deep reasoning. |
| Variable syntax | Prompt, URL and headers use `{{ index . "group.var" }}` or variable nodes. Webhook JSON bodies use `{{$var:group.var}}`. Workflow variables are in group `use_case_variables`; run context (`run_id`, `execution_environment`, `run_url`) is in group `current`. |
| UI-only settings | "End call after execution" and "Protect message from interruptions" on `transfer_to_senior_rep` are set in the editor; MCP doesn't expose them. |
| Tool Call Result path notation for list fields | *(Task 6, step 9)* |
