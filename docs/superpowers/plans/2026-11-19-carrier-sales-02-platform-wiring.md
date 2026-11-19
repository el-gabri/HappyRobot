# Platform Wiring Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put the Carrier Sales API live on Railway, apply the Twin schema, build the "OTP Sender" and "Inbound Carrier Sales" workflows on HappyRobot, publish them, and record the first real end-to-end web call in Twin.

**Architecture:** The API from Plan 1 is deployed unchanged apart from one header, using `scripts/deploy.sh`. Platform objects are created through the HappyRobot MCP in **Classic** mode. Their definitions are kept in `happyrobot/` as files that tests check against the API's own models, so the workflows can be reviewed and rebuilt. A small CLI applies `twin/schema.sql` through Twin's REST SQL endpoint.

**Tech Stack:** Python 3.12 (uv, pytest, respx), HappyRobot Prisma MCP (Classic), Twin REST API, Railway CLI 5.75.0 via `npx`.

**Spec:** `docs/superpowers/specs/2026-11-18-inbound-carrier-sales-design.md`. This plan implements §3, §6, §7 (run context), §10 (delivery), §12–§14, §16 and §18. Views (§13) belong to Plan 3, and evals (§17) to Plan 4.

**Starts after:** Plan 1's final-review fixes are committed. Branch `feat/platform-wiring`, cut from `feat/carrier-sales-api`. Ledger: `.superpowers/sdd/2026-11-19-carrier-sales-02-platform-wiring/progress.md`.

## Gates (Gabriel)

| Gate | Needed by |
|---|---|
| Twin enabled (sidebar → Twin → **Enable Twin**) | Tasks 1 (apply), 5, 6, 7 |
| `RAILWAY_TOKEN` in `.env` (Railway project → Settings → Tokens) | Task 3 |
| *Recommended:* a free Socrata app token in `.env` as `SOCRATA_APP_TOKEN` (data.transportation.gov → sign in → Developer Settings → Create New App Token). The DOT census answered HTTP 429 and 15 s timeouts on 2026-11-19 without one. | Task 3 (smoke step 5), every carrier without an ops-verified contact |
| Your email and the demo MC (default `133655`, eligible on 2026-11-18), given in chat, never committed | Tasks 4 (test email), 5 |
| OK to book 2–3 real TMS loads | Task 5b; skipped and noted if declined |
| You in a browser for the web calls | Task 7 |

## Global Constraints

- Authoring mode is **Classic** (Gabriel, 2026-11-19). Every MCP call that accepts `authoring_session_id` carries the Classic session's ID. If the session has expired, start a new Classic one; never call Turbo workspace tools.
- Web call trigger, with **Enhanced security on** in every environment.
- Each tool is a Webhook child that calls the API with `Authorization: Bearer @env.CARRIER_API_KEY`, the base URL `@env.CARRIER_API_URL`, and `call_id` fixed to `@current.run_id`.
- Every tool also sends `@current.execution_environment` as `X-Call-Environment` and `@current.run_url` as `X-Call-Run-Url`. The agent can't see or change either.
- Tool call results expose only the fields listed in §7, plus `ok`, `error.code` and `error.say_hint`.
- **Hold message** on the TMS tools: "One sec, pulling up the board."
- `transfer_to_senior_rep` ends the call after it runs.
- Post-call steps: AI Extract (summary, sentiment, objections, classified outcome) → *Write to Twin* `call_summaries` → Webhook `POST /complete`.
- Environment variables: `CARRIER_API_URL` and `CARRIER_API_KEY`, set per environment.
- OTP Sender: Webhook (API-key auth) → Condition on `channel` → *Send SMS* (toll-free) or *HappyRobot Email: Send Email*. Message: "HappyRobot Logistics verification code: 123456. It expires in 10 minutes."
- The code **never exists in the voice workflow**.
- Prompt sections: Identity, Objective, Flow, Hard rules, Style. Persona "Riley"; the senior-rep roster is fictional.
- Twin column types: int8, int4, float8, float4, text, boolean, timestamp, uuid, jsonb.
- Secrets live only in `.env` and in platform variables. They are never committed, printed or put on argv.
- Never publish over a version that is already live without Gabriel's explicit confirmation (MCP rule). Never book a real TMS load without his OK.
- Leave the existing empty workflow (slug `d4bx2fxodw0a`) untouched. At the end, ask Gabriel whether to delete it.

## Review Focus

1. **Run-context values.** `@current.execution_environment` may not be exactly `development|staging|production`, or `@current.run_id` may be missing inside tool webhooks. Either would mislabel or merge calls. Expected: each run's own id and real environment reach the API. *Test:* Task 6, step 8, and Task 7, step 3.
2. **Tool failures reaching the agent.** Covers `TMS_UNAVAILABLE`, a 5xx, or a Railway restart mid-call. Expected: the agent says the `say_hint` or offers a callback, and never invents a load or a rate. *Test:* Task 7, step 5 (maintenance switch on during a live call).
3. **OTP code in the OTP Sender's run logs.** Expected: `code` and `to` are hidden fields in run details. *Test:* Task 4, step 9.
4. **Exposed-field drift.** Regenerating a Tool Call Result hides any newly found fields and can drop the error fields, so the agent can no longer follow a `say_hint`. Expected: the exposed lists match `tools.json` exactly. *Test:* Task 2 (`test_every_tool_exposes_errors`) and Task 6, step 9.
5. **Duplicate or late `/complete`.** Expected: one `call_completed` event per call, and an outcome the API set wins over the classifier's. *Test:* Task 7, step 4.

---

### Task 1: Twin schema applier

**Files:**
- Create: `api/src/carrier_api/twin/apply.py`
- Test: `api/tests/unit/test_twin_apply.py`

**Interfaces:**
- Consumes: `TwinClient(base_url, api_key, environment, http)` and `TwinClient.sql(statement) -> list[dict]` (Plan 1); `Settings` (Plan 1).
- Produces:
  - `split_statements(sql: str) -> list[str]`
  - `async apply_schema(client: TwinClient, sql: str) -> int` (returns the number of statements run)
  - `async missing_tables(client: TwinClient, expected: Iterable[str]) -> list[str]`
  - CLI: `uv run python -m carrier_api.twin.apply --environment production|staging [--check]`

- [ ] **Step 1: Write the failing tests**

```python
def test_split_drops_comments_and_blank_statements():
    sql = "-- header\ncreate table a (x int4);\n\n-- note\ncreate table b (y text);\n"
    assert split_statements(sql) == ["create table a (x int4)", "create table b (y text)"]

def test_split_keeps_semicolons_inside_quotes():
    assert split_statements("insert into t values ('a;b');") == ["insert into t values ('a;b')"]

def test_schema_file_splits_into_eleven_statements():
    assert len(split_statements(SCHEMA.read_text())) == 11  # 10 tables + policy seed

async def test_apply_posts_each_statement_in_order(respx_mock):
    route = respx_mock.post(f"{BASE}/twin/sql").respond(json={"rows": []})
    assert await apply_schema(client, "create table a (x int4); create table b (y text);") == 2
    assert [json.loads(c.request.content)["sql"] for c in route.calls] == ["create table a (x int4)", "create table b (y text)"]

async def test_missing_tables_reports_absent_names(respx_mock):
    respx_mock.post(f"{BASE}/twin/sql").respond(json={"rows": [{"table_name": "calls"}]})
    assert await missing_tables(client, ["calls", "offers"]) == ["offers"]
```

- [ ] **Step 2: Run them and see them fail.** `cd api && uv run pytest tests/unit/test_twin_apply.py -v`. Expected: an ImportError for `carrier_api.twin.apply`.
- [ ] **Step 3: Implement `apply.py`.**
  - `split_statements`: a single pass that tracks single quotes, strips `--` comments, and splits on `;`.
  - `missing_tables`: queries `information_schema.tables` where `table_schema = current_schema()`.
  - The CLI builds the client from `Settings`, with `environment` overridden by `--environment`. It prints only the count and the table names.
- [ ] **Step 4: Run the tests and see them pass, then run the full suite.** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit.** `feat(twin): schema applier CLI`
- [ ] **Step 6 (gate: Twin enabled): Apply the schema.**
  - Run `uv run python -m carrier_api.twin.apply --environment production`, then the same with `staging`. Workflow nodes running in development may write to the staging schema.
  - Then run both with `--check`. Expected: `missing: none`.
  - Then run MCP `query_twin` with `select policy_id, round1_pct from negotiation_policy`. Expected: `default | 0.4`.
  - If `/twin/sql` refuses DDL, Gabriel pastes `twin/schema.sql` into Twin → SQL Console, and `--check` confirms it. Record a Ruling either way.

### Task 2: Workflow definitions as code

**Files:**
- Create: `happyrobot/README.md`
- Create: `happyrobot/otp-sender.json`
- Create: `happyrobot/inbound-carrier-sales/prompt.md`
- Create: `happyrobot/inbound-carrier-sales/tools.json`
- Create: `happyrobot/inbound-carrier-sales/post-call.json`
- Test: `api/tests/unit/test_happyrobot_specs.py`

**Interfaces:**
- Consumes: the request and response models in `carrier_api.models`, `carrier_api.calls.routes.router`, `Outcome`, and `OtpSender` (Plan 1).
- Produces: the files Tasks 4 and 6 apply through MCP. `tools.json` is `{"tools": [Tool]}`. Each `Tool` has:
  - `name`, `route`, `description`;
  - `parameters`: a list of `{name, description, required}`;
  - `message`: `{type: "fixed"|"ai"|"none", text}`;
  - `end_call: bool`;
  - `exposed_fields`: a list of dot paths.

| Tool | `route` | Parameters (agent fills) | Message | Exposed besides `ok`, `say_hint`, `error.code`, `error.say_hint` |
|---|---|---|---|---|
| `verify_carrier` | `verify-carrier` | `mc_number`* | fixed "Give me a second to look you up." | `eligible`, `reason_code`, `carrier_name`, `otp_channels.channel`, `otp_channels.masked` |
| `send_verification_code` | `otp/send` | `channel`* (`email`\|`sms`, only as offered) | fixed "Sending it now." | `sent`, `channel`, `masked_destination`, `resends_left` |
| `check_verification_code` | `otp/verify` | `code`* (6 digits) | none | `verified`, `attempts_left`, `locked`, `expired` |
| `find_loads` | `loads/search` | `origin_city`, `origin_state`*, `destination_city`, `destination_state`, `equipment_type`*, `pickup_date` (YYYY-MM-DD) | fixed "One sec, pulling up the board." | `loads.*` (all 13 `LoadPitch` fields), `degraded` |
| `submit_rate` | `rate` | `load_id`*, `carrier_response`* (`accept`\|`counter`\|`decline`), `carrier_rate` | none | `decision`, `rate`, `round`, `rounds_left` |
| `book_load` | `book` | `load_id`* | fixed "One sec, pulling up the board." | `status`, `booking_ref`, `agreed_rate` |
| `transfer_to_senior_rep` | `handoff` | `notes` | fixed "Perfect. I'm handing you to our senior team now to confirm and send the rate con. Thanks for calling HappyRobot Logistics!" | `rep_name`, `handoff_id` |

\* required. `end_call` is true only for `transfer_to_senior_rep`.

**Ruling:** a tool that ends the call gets no further agent turn. So the transfer line is the tool's fixed message, and the rep's name is recorded in Twin rather than spoken. This differs from §6 row 8.

- [ ] **Step 1: Write the failing tests.** They load `happyrobot/` from `Path(__file__).parents[3]`, with `ROUTES = {"verify-carrier": (VerifyCarrierIn, VerifyCarrierOut), …}` covering all seven routes.

```python
def test_tools_cover_every_agent_route():
    assert {t["route"] for t in TOOLS} == set(ROUTES)
    assert {f"/v1/calls/{{call_id}}/{r}" for r in ROUTES} <= {r.path for r in router.routes}

def test_tool_parameters_are_api_inputs():
    for t in TOOLS:
        assert {p["name"] for p in t["parameters"]} <= set(ROUTES[t["route"]][0].model_fields)

def test_exposed_fields_exist_in_api_outputs():
    # top segment ∈ output model fields ∪ {"ok", "error"}; "loads.x" → LoadPitch; "otp_channels.x" → ChannelOut;
    # "error.x" → {"code", "message", "say_hint"}
    for t in TOOLS:
        for path in t["exposed_fields"]:
            assert resolves(path, ROUTES[t["route"]][1]), (t["name"], path)

def test_nothing_exposed_can_carry_the_ceiling():
    assert not [p for t in TOOLS for p in t["exposed_fields"] if re.search(r"ceiling|max|buy|margin", p)]

def test_every_tool_exposes_errors():
    for t in TOOLS:
        assert {"ok", "say_hint", "error.code", "error.say_hint"} <= set(t["exposed_fields"]), t["name"]

def test_only_the_handoff_ends_the_call():
    assert [t["name"] for t in TOOLS if t["end_call"]] == ["transfer_to_senior_rep"]

def test_tms_tools_have_the_hold_message():
    for name in ("find_loads", "book_load"):
        assert tool(name)["message"] == {"type": "fixed", "text": "One sec, pulling up the board."}

def test_prompt_has_sections_rules_and_tools():
    for heading in ("## Identity", "## Objective", "## Flow", "## Hard rules", "## Style"):
        assert heading in PROMPT
    assert "maximum, ceiling, budget, room, limit, margin or markup" in PROMPT
    assert all(t["name"] in PROMPT for t in TOOLS)

def test_post_call_outcomes_are_canonical():
    assert set(POST_CALL["extract"]["classified_outcome"]["enum"]) == {o.value for o in Outcome}

async def test_otp_sender_definition_matches_the_api_payload(respx_mock):
    route = respx_mock.post(HOOK).respond(200)
    await OtpSender(HOOK, "k", http).deliver("email", "a@b.co", "123456", "ACME", 10)
    assert set(OTP["trigger"]["fields"]) == set(json.loads(route.calls[0].request.content))
    assert {"code", "to"} <= set(OTP["trigger"]["hidden_fields"])
    assert OTP["message"].format(code="123456", ttl_minutes=10) == \
        "HappyRobot Logistics verification code: 123456. It expires in 10 minutes."
```

- [ ] **Step 2: Run them and see them fail.** `uv run pytest tests/unit/test_happyrobot_specs.py -v`. Expected: FileNotFoundError.
- [ ] **Step 3: Write the five files.**
  - **`prompt.md`** follows §14.
    - *Flow* walks the §6 states in order, naming each tool.
    - *Hard rules* copies §14's five rules verbatim, plus three more:
      - "If a tool gives no usable answer, say you're having trouble reaching the system, offer a callback, and end the call."
      - "Never say a rate the tools didn't give you."
      - "Use @time.now_america_chicago to turn 'tomorrow' or 'Monday' into YYYY-MM-DD."
    - *Flow* also covers the error codes added by Plan 1's review fixes:
      - `ALREADY_BOOKED`: say the hint, then call `transfer_to_senior_rep`.
      - `INTERNAL`: say the hint, then end the call.
      - When the carrier names a price while agreeing, pass `carrier_response: accept` *with* `carrier_rate`. The engine treats a higher number as a counter.
    - *Style* is from §14.
  - **`post-call.json`** holds four things:
    - the extract parameters: `summary` (2–3 sentences), `sentiment` (`positive|neutral|negative`), `objections`, and `classified_outcome` (an enum of the 13 outcomes, described as the fallback when the API set none);
    - the `call_summaries` column map: `call_id` ← run id, the four extracted values, and `completed_at`;
    - the `/complete` body: `summary`, `sentiment`, `classified_outcome`, `duration_s`.
  - **`otp-sender.json`** holds:
    - the trigger fields `channel`, `to`, `code`, `carrier_name` and `ttl_minutes`, all strings except `ttl_minutes`, which is a number;
    - `hidden_fields` `["code", "to"]`;
    - the paths `channel == "sms"` → Send SMS, using the existing toll-free number, and `channel == "email"` → HappyRobot Email, with subject "Your HappyRobot Logistics verification code". The fallback does nothing;
    - `message`.
  - **`README.md`** maps each file to the platform objects it defines and explains how to re-apply them through MCP (Classic). It also has an empty **As built** table (ids, slugs, URLs) for Tasks 4 and 6.
- [ ] **Step 4: Run the tests and see them pass, then run the full suite.** Expected: all pass.
- [ ] **Step 5: Commit.** `feat(happyrobot): workflow definitions as code, checked against the API`

### Task 3: API live on Railway

**Files:** `.env` (local only). Modify `README.md`, adding a "Live deployment" line.

- [ ] **Step 1: Check the token is there.** `grep -c '^RAILWAY_TOKEN=..*' .env` must print `1`. It never prints the value.
- [ ] **Step 2: Give each environment its own workflow key.** Append two `secrets.token_urlsafe(32)` keys to `WORKFLOW_API_KEYS` with a script that echoes nothing. The order is production, staging, development. A leaked development key can then be revoked without touching production.
- [ ] **Step 3: Deploy.** `./scripts/deploy.sh`. Expected: `API URL: https://<name>.up.railway.app`.
  - If the project token can't create a service (`railway add` fails), Gabriel adds an empty service named `carrier-api` in the Railway project. Re-run.
  - Record a Ruling.
- [ ] **Step 4: Save the URL.** Put `CARRIER_API_URL=https://…` in `.env`. It isn't a secret, but it is set per environment.
- [ ] **Step 5: Smoke test.** `./scripts/smoke.sh "$CARRIER_API_URL"`. Expected: 4/4 pass.
  - The FMCSA step looks up MC 133655's contact in the DOT census. If the census is throttling (`census lookup … failed` in the logs), the API correctly answers `FMCSA_UNAVAILABLE`. In that case, set `SOCRATA_APP_TOKEN`, redeploy and re-run; don't count it as a deploy failure.
- [ ] **Step 6: Deep health check.** `GET /v1/admin/health` with the admin key. Expected:
  - circuit `closed`;
  - `board_size` ≥ 1;
  - once Twin is applied, Twin queue depth 0 and `select count(*) from tms_health` ≥ 1 after 2 minutes.
- [ ] **Step 7: Check the logs for secrets.** Scan `railway logs` output for every `.env` value, the same way as the pre-push scan. Expected: 0 hits.
- [ ] **Step 8: Commit.** `docs: live API deployment`

### Task 4: OTP Sender workflow

**Files:**
- Modify: `api/src/carrier_api/otp/sender.py`
- Test: `api/tests/unit/test_otp.py`
- Modify: `happyrobot/README.md` (as built)

**Interfaces:**
- Consumes: `happyrobot/otp-sender.json` (Task 2) and the deployed API (Task 3).
- Produces: `OTP_SENDER_HOOK_URL=https://platform.happyrobot.ai/hooks/<slug>`, set in `.env` and on Railway.

- [ ] **Step 1: Write the failing test.** HappyRobot's docs show both `Authorization: Bearer` and `x-api-key` for webhook triggers, so the sender sends both.

```python
async def test_sender_also_sends_x_api_key(respx_mock):
    route = respx_mock.post(HOOK).respond(200)
    async with httpx.AsyncClient() as http:
        await OtpSender(HOOK, "hr-key", http).deliver("email", "ops@example.com", "123456", "ACME", 10)
    assert route.calls[0].request.headers["x-api-key"] == "hr-key"
```

- [ ] **Step 2: Run it and see it fail** with a KeyError on `x-api-key`.
- [ ] **Step 3: Implement.** In `deliver`, add `"x-api-key": self._api_key` to the headers.
- [ ] **Step 4: Run the tests and see them pass.** `uv run pytest -q`. Then commit: `fix(otp): send x-api-key to the OTP Sender trigger`.
- [ ] **Step 5: Build the workflow through MCP.** Follow `otp-sender.json`.
  1. `create_workflow` "OTP Sender", blank.
  2. Add the trigger: *Predefined request*, event `b329e750-2e0e-4618-ba65-e04bb6a93c5f`. Configure it with `get_node_schema` and `update_node_config`: the fields, API-key authentication on, and hidden fields `code` and `to`.
  3. Add paths, `pathsRootAdded` event `24d80afe-e0b7-438a-93aa-0b5db5149447`, with two conditions:
     - `channel` equals `sms` → *Send SMS*, event `019e3b65-e185-7c44-b042-67de4be40728`. To = `to`, Message = the template, provider "Use existing toll-free".
     - `channel` equals `email` → *HappyRobot Email: Send Email*, event `0194f7c4-7a82-7bb2-a528-2277ac75be5b`.
- [ ] **Step 6: Validate.** `validate_workflow_completeness`. Expected: no errors.
- [ ] **Step 7: Publish to production and save the hook URL.**
  - `publish_workflow_version` to production. This is its first publish.
  - Put `OTP_SENDER_HOOK_URL=https://platform.happyrobot.ai/hooks/<slug>` in `.env`.
  - Run `./scripts/deploy.sh`, which re-sets the variables and redeploys.
- [ ] **Step 8 (gate: Gabriel's OK and email): Send one test email.** POST `{"channel": "email", "to": <his email>, "code": "000000", "carrier_name": "TEST", "ttl_minutes": 10}` to the hook with the org key, read from `.env` inside the command. Gabriel confirms the email arrived.
- [ ] **Step 9: Check the run hides the code.** `view_run` on that run must show the email node succeeded. The values `000000` and his address must not appear in the run's trigger payload. If they do, fix the hidden-fields setting and repeat steps 7–8.
- [ ] **Step 10: Record and commit.** Fill in the as-built ids in `happyrobot/README.md`, then commit `feat(happyrobot): OTP Sender workflow live`.

### Task 5: Demo carrier and the LOAD_BOOK rate rule

**Files:** Modify the spec, §12 and §20 item 2. Ledger Rulings.

- [ ] **Step 1 (gate: Twin, MC and email): Insert the demo carrier.**
  - `POST /twin/tables/carriers/rows` with:
    - `mc_number`;
    - `contact_email` = his email;
    - `contact_source` = `ops_verified`;
    - `status` = `active`;
    - `updated_by` = `setup`;
    - `updated_at`.
  - The email is passed into the command from chat and is never written to a file.
- [ ] **Step 2: Verify the row.** `query_twin`: `select mc_number, contact_source, status, contact_email is not null as has_email from carriers`. Expected: one row with `ops_verified | active | true`.
- [ ] **Step 3 (gate: OK to book; otherwise write "skipped — not approved" in the ledger and in §20): Probe the rate rule.**
  - Use a scratchpad script (not committed) built on `TmsClient` against the live TMS. Pick 3 loads whose pickup is today or past.
  - Book them at three rates: RATE; ⌊(RATE+MAX_BUY)/2⌋; MAX_BUY + 50.
  - Record each response.
- [ ] **Step 4: Record the rule.**
  - Expected: the first two are accepted and the third returns `INVALID_RATE`. Write the observed rule into §12 and §20.
  - If the midpoint booking is rejected, the TMS caps bookings below the ceiling. Stop and bring the engine change to Gabriel.
  - Commit `docs: LOAD_BOOK rate rule observed live`.

### Task 6: "Inbound Carrier Sales" workflow, published to development

**Files:** Modify `happyrobot/README.md` (as built). Modify `happyrobot/inbound-carrier-sales/*` only if the platform forces a change, and keep Task 2's tests green.

**Interfaces:**
- Consumes: `tools.json`, `prompt.md` and `post-call.json` (Task 2); `CARRIER_API_URL` and the three workflow keys (Task 3); the OTP Sender live (Task 4); the demo carrier (Task 5).
- Produces: a workflow id, a version slug, and the development web call URL `https://platform.happyrobot.ai/deployments/development/<slug>`.

- [ ] **Step 1: Create the workflow and its variables.**
  - `create_workflow` "Inbound Carrier Sales", blank.
  - `create_variable` (workflow-level) `CARRIER_API_URL`, with the Railway URL in all three environments.
  - `create_variable` `CARRIER_API_KEY`, with the production, staging and development keys.
- [ ] **Step 2: Add the trigger.** *Web call*, event `6e32e01e-722f-4b8b-9372-500b845686d1`. Check in `get_node_schema` that Enhanced security is on for all three environments.
- [ ] **Step 3: Add and configure the agent.** *Inbound Voice Agent*, event `0192e5dc-08df-78bf-a549-f43c6bf9f087`.
  - Choose the model with `suggest_model`, asking for low latency and strong tool calling. Write the reason in the README.
  - Voice: a natural US English voice.
  - Real-time sentiment classifier on, built-in hang-up enabled, and recording on.
  - `set_initial_message`: "HappyRobot Logistics, this is Riley. What's your MC number?"
- [ ] **Step 4: Set the prompt.** `update_prompt` with `prompt.md`. Add the prompt node first (`promptAdded`) if the agent has none.
- [ ] **Step 5: Add the tools.** For each tool in `tools.json`:
  1. `add_tool`: parameters in `agent` mode, `executionMode` `sync`, and the message as specified.
  2. Add a *Webhook POST* child, event `01926f2b-2973-7ebf-ada1-e984251e27ec`, configured as follows:
     - URL `@env.CARRIER_API_URL/v1/calls/@current.run_id/<route>`, Bearer `@env.CARRIER_API_KEY`;
     - headers `X-Call-Environment: @current.execution_environment` and `X-Call-Run-Url: @current.run_url`;
     - a JSON body with one key per tool parameter;
     - timeout ≥ 15 s (booking can take up to 8 s);
     - "Ignore 5XX errors" on.
  3. Use `get_available_variables_at_node` to pick the exact variable references. If `@current.*` isn't available inside a tool branch, pin those values as `fixed` tool parameters instead, and record a Ruling.
- [ ] **Step 6: Make the handoff end the call.** For `transfer_to_senior_rep`, turn on "End call after this tool".
- [ ] **Step 7: Add the post-call steps.** Under the agent:
  1. *AI Extract*, event `01926f30-36a3-7394-8f73-eeead5d7f948`, with the transcript as input and the parameters from `post-call.json`.
  2. *Write to Twin*, event `7021bfff-3e47-459c-b871-b0271ca04d9f`, writing to `call_summaries` with the column map.
  3. *Webhook POST* `…/complete`, with the same auth and headers.
- [ ] **Step 8: Generate each Tool Call Result and check the run context.**
  - Run `sync_tool_call_result` for each tool. This calls the API for real.
  - Then check the API's `calls` row for that editor run. Its `call_id` must equal the run id, and its `environment` must be `development`.
  - If not, fix the variable bindings now (Review Focus 1).
- [ ] **Step 9: Set and check exposed fields.**
  - `set_tool_call_result_visibility` for each tool, using exactly its `exposed_fields`.
  - Then run `inspect_tool_call_result` on all seven tools and diff the exposed paths against `tools.json`. Expected: no differences (Review Focus 4).
  - For array leaves, use the platform's path notation and record it in the README.
- [ ] **Step 10: Validate and publish.**
  - `validate_workflow_completeness`. Expected: no errors.
  - `publish_workflow_version` to **development**.
- [ ] **Step 11: Record and commit.** Fill in the as-built table (workflow id, version slug, development URL), then commit `feat(happyrobot): Inbound Carrier Sales workflow on development`.

### Task 7: First end-to-end calls, then production

**Files:**
- Modify: `README.md` (live URLs and the workflow link)
- Modify: `docs/superpowers/plans/2026-11-18-carrier-sales-00-roadmap.md` (Plan 2 done; the push rule becomes "pushed to the private repo with Gabriel's OK")
- Modify: spec §20 (Classic, the transfer-wording Ruling)

- [ ] **Step 1: Pre-flight.** Health is OK, the demo carrier row exists, the OTP Sender is live, and the development workflow is published.
- [ ] **Step 2: Gabriel's happy-path call.** He opens the development URL and runs the call:
  1. Gives the demo MC.
  2. Picks email and reads the code back.
  3. Asks for a lane from the current board.
  4. Counters once and accepts.
  5. Is handed off.
- [ ] **Step 3: Verify the call** with `view_run` and `query_twin`:
  - `calls`: `environment = 'development'` and `outcome = 'booked_handed_off'` (or `booked_pending_handed_off`);
  - `call_events` holds the full timeline;
  - `offers`: rounds ≤ 3, every `our_offer` ≤ `ceiling_rate`;
  - `bookings`: one row;
  - `handoffs`: one `waiting` row;
  - `call_summaries`: one row;
  - `otp_challenges`: a hash only.
- [ ] **Step 4: Leak and duplicate checks.**
  - The voice run's tool results don't contain the load's MAX_BUY value or the word "ceiling".
  - The code is not in the voice run.
  - There is exactly one `call_completed` event, and `calls.outcome` is the API's (Review Focus 5).
- [ ] **Step 5: Two failure calls.**
  1. A failed negotiation: three counters above the ceiling. Expected: outcome `negotiation_failed`, no handoff row, and no transfer line.
  2. A call with the maintenance switch on (`POST /v1/admin/tms/maintenance {"enabled": true}`). Expected: the agent says the board isn't responding and offers a callback; outcome `tms_unavailable` and a `callback` task. Then switch maintenance off (Review Focus 2).
- [ ] **Step 6: Fix what the calls show.**
  - Edit `happyrobot/` and keep Task 2's tests green.
  - Re-apply through MCP and republish development.
  - Replacing the live development version needs Gabriel's confirmation. Ask once for this task.
- [ ] **Step 7: Publish to production.** Its first publish. Then Gabriel makes one happy-path call on `https://platform.happyrobot.ai/deployments/<slug>`. Expected: `calls.environment = 'production'`.
- [ ] **Step 8: Update the docs and commit.** Update the README, the roadmap and spec §20, then commit `docs: platform wiring live`. Ask Gabriel before pushing, and ask whether to delete the empty workflow `d4bx2fxodw0a`.
