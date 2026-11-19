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
| Inbound Carrier Sales: workflow id / slug | *(Task 6)* |
| Inbound Carrier Sales: published version | *(Task 6)* |
| Web call (development) | *(Task 6)* |
| Web call (production) | *(Task 7)* |
| Voice model and why | *(Task 6)* |
| Tool Call Result path notation for list fields | *(Task 6)* |
