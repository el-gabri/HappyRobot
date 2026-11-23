# Carrier Sales API Implementation Plan (Plan 1 of 4)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Dockerized Carrier Sales API. It wraps the faulty legacy TMS and enforces the FMCSA, OTP, rate-ceiling, round-cap and booking rules for the HappyRobot voice agent. It is fully tested against a fault-injecting fake TMS.

**Architecture:**
- A FastAPI app holds one in-memory call store, with a lock per call and idempotent replays.
- Pure domain modules sit behind thin async adapters:
  - Pure modules: TMS wire protocol, negotiation engine, OTP codes, FMCSA eligibility, text normalization.
  - Adapters: the TMS socket client with board mirror, the FMCSA/Census, Twin and HappyRobot HTTP clients.
- Every change goes to Twin through one ordered async queue. Critical events are written synchronously with a timeout.

**Tech Stack:** Python 3.12, uv, FastAPI, uvicorn, pydantic v2 and pydantic-settings, httpx, pytest with pytest-asyncio, respx and hypothesis. Docker. The Railway CLI runs through `npx`.

**Spec:** `docs/superpowers/specs/2026-11-18-inbound-carrier-sales-design.md`. This plan implements §6–§12, §13 (tables), §16 and §18. The views (§13) are in Plan 3. Roadmap: `docs/superpowers/plans/2026-11-18-carrier-sales-00-roadmap.md`.

## Global Constraints

Every task's requirements implicitly include everything in this section.

### Workflow and stack
- Work on branch `feat/carrier-sales-api`. Commit after every task. **Never push** while `el-gabri/HappyRobot` is public.
- Python 3.12 managed by uv in `api/`. Run every command from `api/` as `uv run …`. pytest uses `asyncio_mode = "auto"`.
- One uvicorn worker. All call state lives in-process.

### Authentication and response contract
- Every route requires `Authorization: Bearer <key>`:
  - `/v1/calls/*` accepts `WORKFLOW_API_KEYS`.
  - `/v1/admin/*` accepts `ADMIN_API_KEYS`.
  - Keys are compared with `hmac.compare_digest`.
  - **There is no unauthenticated route, health included.**
- Status codes on `/v1/calls/*`:
  - **HTTP 200** for every business outcome, with body `{"ok": true, …}` or `{"ok": false, "error": {"code", "message", "say_hint"}}`.
  - 401 and 403 only for auth.
  - 422 only for JSON that can't be parsed.
- Call context:
  - Path `call_id` is the HappyRobot run id.
  - Header `X-Call-Environment` must be one of `development|staging|production`; anything else becomes `production`.
  - Header `X-Call-Run-Url` is optional.
- **No `/v1/calls/*` response may contain the ceiling (`MAX_BUY`), the headroom, the targets or any percentage, under any key.**

### TMS
- One request per TCP connection; ASCII; `\r\n` line endings.
- Timeouts:
  - connect 2.0 s; per attempt 3.5 s;
  - backoff 0.1 s, then 0.25 s, then 0.5 s;
  - deadlines: search 6 s, get 5 s, book 8 s;
  - responses capped at 65,536 bytes.
- Circuit breaker: opens after 6 consecutive failed operations and stays open for 20 s.
- Widths: `LOAD_ID` 12, `ORIG_CITY` 30, `ORIG_STATE` 2, `ORIG_ZIP` 5, `DEST_CITY` 30, `DEST_STATE` 2, `DEST_ZIP` 5, `PICKUP_DT` 14, `DELIVERY_DT` 14, `EQTYPE` 10, `RATE` 8, `WEIGHT` 8, `COMMODITY` 30, `PIECES` 6, `MILES` 6, `DIMS` 30, `NOTES` 120, `STATUS` 8, `MAX_BUY` 8.
- `EQUIPMENT_TYPES = ("DRY_VAN","REEFER","FLATBED","STEP_DECK","POWER_ONLY")`.
- TMS times are in `America/Chicago`.
- Board mirror: refreshes every 60 s; counts as fresh up to 60 s old; a stale mirror is served as `degraded` up to 900 s old; detail cache lasts 300 s.

### FMCSA
- QCMobile: `https://mobile.fmcsa.dot.gov/qc/services/carriers/docket-number/{mc}?webKey=…`.
- Census: `https://data.transportation.gov/resource/az4n-8mr2.json?dot_number={dot}`.
- Timeout 4 s, 2 retries.
- Cache: eligible results 43,200 s, failures 3,600 s.
- **Fail closed.**

### OTP
- Code: 6 digits from `secrets`.
- Stored only as the hex of `HMAC-SHA256(OTP_SECRET, f"{call_id}|{mc}|{code}")`.
- Valid for 600 s.
- Limits: ≤2 sends per call, ≤3 wrong attempts per call, ≤5 sends per MC per rolling 3,600 s.
- Delivery: `POST OTP_SENDER_HOOK_URL` with `Authorization: Bearer HAPPYROBOT_API_KEY`, JSON `{channel, to, code, carrier_name, ttl_minutes}`.

### Negotiation
- `MAX_ROUNDS = 3`, counted per call across loads.
- Default round targets are 0.40, 0.70 and 0.90 of the headroom, computed with `Decimal` and rounded down to 5.
- An implausible ask (`< 0.5·P` or `> 2·C`) returns `confirm_rate` and does not use up a round.

### Twin
- Base URL `https://platform.happyrobot.ai/api/v2`; `Authorization: Bearer HAPPYROBOT_API_KEY`; header `x-twin-environment: production`.
- Calls:
  - insert: `POST /twin/tables/{t}/rows` `{"values": {…}}`;
  - update: `PATCH /twin/tables/{t}/rows` `{"primaryKey": {…}, "updates": {…}}`;
  - read: `POST /twin/sql` `{"sql": …}`. Only literals already validated as digits or uuid may appear in this SQL.
- Writes go through one ordered queue. Critical writes are synchronous with a 1.5 s timeout, then queued.

### Fixed values
- Outcomes (exact): `booked_handed_off`, `booked_pending_handed_off`, `negotiation_failed`, `fmcsa_failed`, `fmcsa_unavailable`, `otp_failed`, `otp_unavailable`, `no_match`, `tms_unavailable`, `booking_failed`, `carrier_declined`, `caller_hung_up`, `other`.
- Secrets come only from env. Logs redact `TMS_TOKEN`, `FMCSA_WEB_KEY`, `HAPPYROBOT_API_KEY`, `OTP_SECRET` and every API key. OTP codes are never logged.
- Senior-rep roster default: `Dana Whitfield,Marcus Lee,Priya Patel`.

## Review Focus

Each of these failure modes has a test pinned to the task that owns the code.

1. **Spoken MC formats.** "MC 133655", "MC-133-655", "#133655" must normalize to digits. Garbage must return `VALIDATION` with a say_hint, not a crash. *(Task 2 `test_normalize_mc_spoken_forms`, Task 13 `test_verify_accepts_spoken_mc_formats`)*
2. **Spoken money formats.** "$3,600", "3,600.00" and `3600.0` must all become `3600`. Word forms are rejected with a say_hint. *(Task 2 `test_parse_money_variants`, Task 14 `test_rate_accepts_dollar_formatted_ask`)*
3. **Location and equipment variants.** "Texas" / " tx " → `TX`, "st louis" matches "St. Louis", "refrigerated" → `REEFER`. Unknown values return `VALIDATION`. *(Task 2, Task 14 `test_search_normalizes_spoken_equipment_and_state`)*
4. **Duplicate tool deliveries.** A webhook retried within 5 s must replay the same response. It must not use up a second round, send a second code or make a second booking. *(Task 11 `test_recall_*`, Task 13 `test_duplicate_send_within_window_sends_once`, Task 14 `test_duplicate_counter_within_window_consumes_one_round`)*
5. **Protocol injection through free text.** A city like `Dallas|EQTYPE:REEFER` or text with `\r\n` must be sanitized before encoding, and the encoder still refuses anything unsafe. *(Task 2 `test_clean_text_strips_protocol_characters`, Task 3 `test_encode_rejects_unsafe_values`, Task 14 `test_search_sanitizes_city_with_pipe`)*

---

## File structure

```
.env.example                      # every env var, placeholders only
.gitignore                        # + api/.venv, __pycache__, .pytest_cache, .hypothesis
Makefile                          # convenience: test, up, deploy (bash script is the real single command)
docker-compose.yml                # api + fake-tms (offline dev)
scripts/deploy.sh                 # single-command deploy: railway (default) | cloudrun
scripts/smoke.sh                  # curl smoke test against a base URL
twin/schema.sql                   # CREATE TABLE for the 10 Twin tables (applied in Plan 2)
api/pyproject.toml, api/uv.lock, api/Dockerfile, api/.dockerignore
api/src/carrier_api/
  config.py        Settings (env)                      clock.py      Clock, SystemClock
  errors.py        ErrorCode, SAY_HINTS, DomainError   auth.py       require_workflow / require_admin
  logging_setup.py redaction filter                    text.py       normalization + spoken formats
  deps.py          Deps container                      models.py     request/response models
  main.py          create_app, build_deps, lifespan, `app`
  tms/   schema.py protocol.py errors.py models.py client.py circuit.py metrics.py board.py
  fmcsa/ models.py qcmobile.py census.py eligibility.py service.py
  otp/   codes.py sender.py service.py
  negotiation/ policy.py engine.py
  twin/  columns.py client.py writer.py repos.py
  calls/ outcomes.py state.py routes.py
  booking/ service.py handoff.py
  admin/ routes.py
api/src/fake_tms/  server.py __main__.py board.json      # fault-injecting TMS double (tests + compose)
api/tests/ fakes.py conftest.py unit/ integration/ live/ fixtures/fmcsa/*.json
```

---

### Task 1: Skeleton — settings, clock, errors, auth, log redaction

**Files:**
- Create: `api/pyproject.toml`, `api/src/carrier_api/{__init__,config,clock,errors,auth,logging_setup}.py`, `api/tests/{__init__,fakes}.py`, `api/tests/unit/test_foundation.py`, `.env.example`
- Modify: `.gitignore`

**Interfaces:**
- Produces:
  - `Settings(BaseSettings)`:
    - Reads `env_file=(".env", "../.env")`.
    - Required: `tms_token: SecretStr`, `fmcsa_web_key: SecretStr`, `happyrobot_api_key: SecretStr`, `otp_secret: SecretStr`.
    - Lists, parsed from comma-separated text with blanks dropped: `workflow_api_keys: list[str]`, `admin_api_keys: list[str]`, `senior_rep_roster: list[str]`.
    - Defaults: `tms_host="tramway.proxy.rlwy.net"`, `tms_port=17159`, `happyrobot_api_base="https://platform.happyrobot.ai/api/v2"`, `otp_sender_hook_url=""`, `twin_environment="production"`, `qcmobile_base="https://mobile.fmcsa.dot.gov/qc/services"`, `census_base="https://data.transportation.gov/resource/az4n-8mr2.json"`, `log_level="INFO"`.
  - `Clock` Protocol: `now() -> datetime` (aware, UTC) and `monotonic() -> float`. `SystemClock` implements it.
  - `tests/fakes.py::FakeClock(start=datetime(2026,11,18,15,0,tzinfo=UTC))` with `.advance(seconds)`.
  - `ErrorCode(StrEnum)`: `CARRIER_NOT_VERIFIED, OTP_REQUIRED, OTP_LOCKED, NO_CONTACT_ON_FILE, RESEND_LIMIT, MC_RATE_LIMITED, DELIVERY_FAILED, TMS_UNAVAILABLE, LOAD_NOT_AVAILABLE, ROUND_LIMIT, NOT_AGREED, BOOKING_FAILED, VALIDATION, UNAUTHORIZED, FORBIDDEN`.
  - `SAY_HINTS: dict[ErrorCode, str]` with the exact copy below.
  - `DomainError(code, message, say_hint=None)` with `.to_body()`. `install_error_handlers(app)` renders `DomainError` as 200 with body `{"ok": False, "error": {...}}`.
  - `require_workflow`, `require_admin`: FastAPI dependencies. They read `request.app.state.settings`. A missing or unknown key is a 401 `UNAUTHORIZED`; a valid key of the other scope is a 403 `FORBIDDEN`.
  - `configure_logging(settings)`: installs `RedactingFilter(secrets)`, which replaces each secret with `[REDACTED]`.

`SAY_HINTS` (exact copy):

| Code | say_hint |
|---|---|
| CARRIER_NOT_VERIFIED | I need to verify your MC number first. What's your MC number? |
| OTP_REQUIRED | I need to finish verifying your account before we look at loads. |
| OTP_LOCKED | I wasn't able to verify the account, so I can't continue on this call. Someone from our team will follow up. |
| NO_CONTACT_ON_FILE | I don't have a contact on file to send a verification code to, so I can't continue by phone. Our carrier team will reach out. |
| RESEND_LIMIT | I've already resent the code. Please read me the most recent code you received. |
| MC_RATE_LIMITED | Too many codes have gone to that account recently, so I can't send another right now. Please call back in an hour. |
| DELIVERY_FAILED | I couldn't send the code just now. Want me to try the other option? |
| TMS_UNAVAILABLE | Our load board isn't responding right now. I'll have a rep call you back shortly. |
| LOAD_NOT_AVAILABLE | Looks like that load just got covered. Want me to check what else I have on your lane? |
| ROUND_LIMIT | I can't make that number work on this load. Thanks for calling HappyRobot Logistics. |
| NOT_AGREED | Let's lock in the rate first. |
| BOOKING_FAILED | I wasn't able to lock that in on our system. A rep will call you back within the hour to finalize it. |
| VALIDATION | Sorry, could you repeat that? |
| UNAUTHORIZED / FORBIDDEN | *(empty — never agent-facing)* |

- [ ] **Step 1: Create branch and project**

```bash
git switch -c feat/carrier-sales-api
mkdir -p api && cd api && uv init --package --name carrier-api --python 3.12 .
uv add fastapi "uvicorn[standard]" httpx pydantic pydantic-settings
uv add --dev pytest pytest-asyncio respx hypothesis
```
Then set `[tool.pytest.ini_options] asyncio_mode = "auto"`, `testpaths = ["tests"]`, `markers = ["live: hits real external systems"]`, and `addopts = "-m 'not live'"`. Rename the package dir to `src/carrier_api`.

- [ ] **Step 2: Write the failing tests** in `tests/unit/test_foundation.py`

```python
def test_settings_parse_comma_separated_keys(): Settings(_env_file=None, workflow_api_keys="a, b,,", ...).workflow_api_keys == ["a","b"]
async def test_missing_bearer_is_401(): r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHORIZED"
async def test_workflow_key_on_admin_route_is_403(): r.status_code == 403 and r.json()["error"]["code"] == "FORBIDDEN"
async def test_admin_key_on_admin_route_is_200()
async def test_domain_error_renders_200_with_say_hint():
    # route raises DomainError(ErrorCode.OTP_REQUIRED, "x")
    assert r.status_code == 200
    assert r.json() == {"ok": False, "error": {"code": "OTP_REQUIRED", "message": "x", "say_hint": SAY_HINTS[ErrorCode.OTP_REQUIRED]}}
def test_redacting_filter_masks_secrets(caplog): logging "token=hr-secret" -> "[REDACTED]" in caplog.text, "hr-secret" not in caplog.text
def test_fake_clock_advances(): c.advance(5); c.monotonic() == 5.0 and c.now() == start + 5s
```
The test app is a `FastAPI()` built in the test, with one route per dependency and `app.state.settings` set.

- [ ] **Step 3: Run to confirm failure.** `uv run pytest tests/unit/test_foundation.py -v` should FAIL with an import error.
- [ ] **Step 4: Implement the Interfaces above.** Also write `.env.example`, with every Settings key and `RAILWAY_TOKEN=`, `HEALTHCHECK_KEY=`, `SOCRATA_APP_TOKEN=` as placeholders and comments. Extend `.gitignore`.
- [ ] **Step 5: Run to confirm pass.** `uv run pytest tests/unit/test_foundation.py -v` should PASS (7).
- [ ] **Step 6: Commit.** First `git add docs/ api/ .env.example .gitignore`. This also commits the approved spec and the plans. Then `git commit -m "chore(api): project skeleton, settings, auth, errors"`, with the Co-Authored-By trailer.

---

### Task 2: Text normalization and spoken formats

**Files:** Create `api/src/carrier_api/text.py`. Test `api/tests/unit/test_text.py`.

**Interfaces:**
- Produces, in `carrier_api.text`:
  - `normalize_mc(raw: str) -> str`: strips a leading `MC`, `M.C.` or `#`, plus spaces, dashes and dots. Requires 1–8 digits, otherwise `ValueError`.
  - `parse_money(raw: str | int | float) -> int`: removes `$` and `,`, then rounds half up with `Decimal`. A value ≤ 0 or non-numeric raises `ValueError`.
  - `normalize_state(raw: str | None) -> str | None`: accepts 50 state codes or names plus DC, ignoring case and spaces. Blank returns `None`; unknown raises `ValueError`.
  - `normalize_equipment(raw: str) -> str`: uses the synonym table in spec §6, ignoring case and treating `-` as a space. Unknown raises `ValueError`.
  - `clean_text(raw: str | None, max_len: int) -> str | None`: turns `|`, `\r` and `\n` into spaces, collapses whitespace and trims. Empty returns `None`.
  - `normalize_city(raw) -> str | None`: `clean_text(raw, 30)`.
  - `city_match_score(query: str, city: str) -> int`: 2 for an exact match and 1 for a prefix match, after casefolding, removing `.` and `,`, and treating `saint` and `st` as the same. Otherwise 0.
  - `mask_email(e) -> str` gives `"d***@acme-freight.com"`. `mask_phone(p) -> str` gives `"ending in 6767"`.
  - `parse_pickup_date(raw: str | None, today: date) -> date | None`: accepts ISO `YYYY-MM-DD` only. A past date returns `None`; anything invalid raises `ValueError`.
  - `spoken_when(dt) -> str` gives `"Tuesday, November 25 at 3:56 PM"`. `spoken_money(n) -> str` gives `"$3,477"`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("raw,exp", [("133655","133655"),("MC133655","133655"),("MC-133-655","133655"),("mc 133 655","133655"),("#133655","133655"),("M.C. 133655","133655")])
def test_normalize_mc_spoken_forms(raw, exp)
@pytest.mark.parametrize("raw", ["", "MC", "abc", "123456789", "13a655"])
def test_normalize_mc_rejects(raw)            # ValueError
@pytest.mark.parametrize("raw,exp", [("$3,600",3600),("3600",3600),("3,600.00",3600),(3600,3600),(3600.4,3600),("3600.5",3601)])
def test_parse_money_variants(raw, exp)
@pytest.mark.parametrize("raw", ["", "abc", "-100", "0", "thirty six hundred"])
def test_parse_money_rejects(raw)
def test_normalize_state(): "Texas"->"TX", " tx "->"TX", "district of columbia"->"DC", None->None, "Narnia"->ValueError
def test_normalize_equipment(): {"van","dry van","Dry-Van"}->"DRY_VAN"; {"reefer","refrigerated"}->"REEFER"; {"flat","flatbed"}->"FLATBED"; {"step deck","drop deck","stepdeck"}->"STEP_DECK"; {"power only","power-only"}->"POWER_ONLY"; "tanker"->ValueError
def test_clean_text_strips_protocol_characters(): clean_text("Dallas|EQTYPE:REEFER\r\n", 30) == "Dallas EQTYPE:REEFER"
def test_city_match_score(): ("st louis","St. Louis")==2; ("Saint Louis","St. Louis")==2; ("miami","Miami Gardens")==1; ("dallas","Houston")==0
def test_masking(): mask_email("dispatch@acme-freight.com")=="d***@acme-freight.com"; mask_phone("(800) 555-0123")=="ending in 0123"
def test_parse_pickup_date(): ("2026-11-25", date(2026,11,18))->date(2026,11,25); "2026-11-17"->None; None->None; "next tuesday"->ValueError
def test_spoken_when(): spoken_when(datetime(2026,11,25,15,56,tzinfo=ZoneInfo("America/Chicago"))) == "Tuesday, November 25 at 3:56 PM"
def test_spoken_money(): spoken_money(3477) == "$3,477"
```
- [ ] **Step 2: Run to confirm failure.** `uv run pytest tests/unit/test_text.py -v` should FAIL.
- [ ] **Step 3: Implement `text.py`.** The state table is a literal dict of name → code.
- [ ] **Step 4: Run to confirm pass.**
- [ ] **Step 5: Commit.** `feat(api): text normalization for spoken input`

---

### Task 3: TMS wire protocol — encoder, strict parser, typed errors, models

**Files:**
- Create: `api/src/carrier_api/tms/{__init__,schema,errors,protocol,models}.py`
- Test: `api/tests/unit/test_tms_protocol.py`
- Test samples: `api/tests/unit/tms_wire_samples.py`

**Interfaces:**
- Produces:
  - `schema.py`:
    - `FIELD_WIDTHS` (the 19 widths in Global Constraints).
    - `QUERY_FIELDS` = `LOAD_ID, ORIG_CITY, ORIG_STATE, ORIG_ZIP, DEST_CITY, DEST_STATE, DEST_ZIP, PICKUP_DT, EQTYPE, RATE, MILES, STATUS`.
    - `GET_FIELDS` = `LOAD_ID, ORIG_CITY, ORIG_STATE, ORIG_ZIP, DEST_CITY, DEST_STATE, DEST_ZIP, PICKUP_DT, DELIVERY_DT, EQTYPE, RATE, WEIGHT, COMMODITY, PIECES, MILES, DIMS, NOTES, STATUS` (all required), with `MAX_BUY` optional.
    - `BOOK_FIELDS = (LOAD_ID, BOOKING_REF, STATUS, TIMESTAMP)`. These are not width-checked yet; their widths are learned in Plan 2.
    - `VALIDATORS` (by key):
      - `LOAD_ID`: `^LD\d+$`
      - `*_STATE`: `^[A-Z]{2}$`
      - `*_ZIP`: `^\d{5}$`
      - `*_DT`: `^\d{14}$`, and the value must parse
      - `RATE`, `MILES`, `WEIGHT`, `PIECES`, `MAX_BUY`: `^\d+$`
      - `EQTYPE`, `STATUS`: `^[A-Z_]+$`
      - free text: printable ASCII
  - `errors.py`:
    - `TmsError`.
    - `TmsFault(kind: Literal["timeout","partial","malformed"])`.
    - `TmsServerError(code, message)` and its subclasses `TmsUnknownLoad`, `TmsAlreadyBooked` (attribute `after_fault: bool = False`), `TmsInvalidRate`, `TmsAuthFailed`, `TmsClientError` (for `MISSING_FIELD`, `UNKNOWN_CMD` and `MALFORMED`), and `TmsRetryable` (for `SERVER_ERROR` and any unknown code).
    - `server_error_for(code, message) -> TmsServerError`.
    - `TmsUnavailable(reason: str)`, `TmsBookingAmbiguous`, `CeilingGuardError(ValueError)`.
  - `protocol.py`:
    - `encode_request(cmd: str, token: str, fields: Mapping[str, str]) -> bytes`. It produces `CMD:{cmd}|AUTH:{token}|K:V…\r\n` and raises `ValueError` for `|`, `\r`, `\n`, non-ASCII, or a line over 4,096 bytes.
    - `parse_response(cmd: Literal["LOAD_QUERY","LOAD_GET","LOAD_BOOK","DEBUG_ECHO"], raw: bytes) -> list[dict[str, str]]`. It applies the spec §8 strict rules, then right-strips padding, so a blank `NOTES` becomes `""`. A well-formed unknown `KEY:VALUE` is kept and logged as a warning. An `ERR|CODE:X|MSG:Y` first line raises `server_error_for`. The `DEBUG_ECHO` line `ECHO|AUTH:OK|FIELDS_PARSED:n|MSG:m` becomes `[{"FIELDS_PARSED": n, "MSG": m}]`.
    - `is_complete(buf: bytes) -> bool`: True once a `\r\n`-terminated line equals `END` or starts with `ERR|`.
  - `models.py`:
    - `CHICAGO = ZoneInfo("America/Chicago")` and `parse_tms_datetime(s) -> datetime`.
    - Frozen `Load(load_id, orig_city, orig_state, orig_zip, dest_city, dest_state, dest_zip, pickup_at, equipment, rate, miles, status)` with `.from_record(rec)`.
    - `LoadDetail(Load + delivery_at, weight, commodity, pieces, dims, notes, max_buy: int | None)` with `.from_record(rec)`.
    - `BookingConfirmation(load_id, booking_ref, status, booked_at: datetime | None)`.
    - `LoadQuery(orig_city=None, orig_state=None, orig_zip=None, dest_city=None, dest_state=None, dest_zip=None, equipment=None, pickup_date: date | None = None, max_results=25)` with `.to_fields() -> dict[str,str]`. `PICKUP_DATE` is formatted as `YYYYMMDD`, and the call raises `ValueError` when no filter is set.

`tms_wire_samples.py` holds the exact bytes captured from the live TMS on 2026-11-18 (keep the trailing spaces exactly):

```python
QUERY_TWO = (
 b"LOAD_ID:LD01146     |ORIG_CITY:Baltimore                     |ORIG_STATE:MD|ORIG_ZIP:21202|DEST_CITY:Jersey City                   |DEST_STATE:NJ|DEST_ZIP:07302|PICKUP_DT:20261122184400|EQTYPE:DRY_VAN   |RATE:523     |MILES:168   |STATUS:OPEN    \r\n"
 b"LOAD_ID:LD01164     |ORIG_CITY:Toledo                        |ORIG_STATE:OH|ORIG_ZIP:43604|DEST_CITY:Denver                        |DEST_STATE:CO|DEST_ZIP:80202|PICKUP_DT:20261125155600|EQTYPE:DRY_VAN   |RATE:3477    |MILES:1129  |STATUS:OPEN    \r\n"
 b"END\r\n")
GET_LD01164 = (
 b"LOAD_ID:LD01164     |ORIG_CITY:Toledo                        |ORIG_STATE:OH|ORIG_ZIP:43604|DEST_CITY:Denver                        |DEST_STATE:CO|DEST_ZIP:80202|PICKUP_DT:20261125155600|DELIVERY_DT:20261128155600|EQTYPE:DRY_VAN   |RATE:3477    |WEIGHT:29680   |COMMODITY:Auto Parts                    |PIECES:21    |MILES:1129  |DIMS:49ft x 8ft x 9ft              |NOTES:Lumper on receiver. Driver pays, will reimburse with receipt.                                                           |STATUS:OPEN    |MAX_BUY:4072    \r\n"
 b"END\r\n")
INJECTED = QUERY_TWO.replace(b"DEST_CITY:Jersey City                   |", b"DEST_CITY:Jersey City         |XX        |", 1)
```
Build the remaining samples from these with `bytes.replace`:
- `GET_LD01164` without `|MAX_BUY:4072    `;
- a blank-`NOTES` variant (120 spaces);
- `QUERY_TWO` with its `END` line removed;
- `b"EN|XD\r\n"`;
- a duplicate record;
- `RATE:52a     `.

- [ ] **Step 1: Write the failing tests**

```python
def test_encode_request_exact_bytes(): encode_request("LOAD_GET","tok",{"LOAD_ID":"LD01146"}) == b"CMD:LOAD_GET|AUTH:tok|LOAD_ID:LD01146\r\n"
@pytest.mark.parametrize("bad", ["Dallas|X", "a\r\nb", "café"]) def test_encode_rejects_unsafe_values(bad)
def test_parse_query_real_lines(): recs = parse_response("LOAD_QUERY", QUERY_TWO); len(recs)==2; recs[0]["RATE"]=="523"; recs[0]["ORIG_CITY"]=="Baltimore"
def test_parse_get_with_max_buy(): rec["MAX_BUY"]=="4072"; rec["NOTES"]=="Lumper on receiver. Driver pays, will reimburse with receipt."
def test_parse_get_blank_notes(): rec["NOTES"]==""
def test_parse_get_without_max_buy(): "MAX_BUY" not in rec
def test_parse_missing_end_is_partial(): exc.kind=="partial"
def test_parse_junk_line_is_malformed()          # b"EN|XD\r\n"
def test_parse_injected_token_is_malformed()     # INJECTED
def test_parse_short_width_is_malformed()        # DEST_CITY padded to 22
def test_parse_non_numeric_rate_is_malformed()
def test_parse_duplicate_load_id_is_malformed()
def test_unknown_well_formed_key_is_tolerated(): extra "|FOO:BAR" -> record has "FOO"
def test_parse_empty_result(): parse_response("LOAD_QUERY", b"END\r\n") == []
@pytest.mark.parametrize("code,exc", [("UNKNOWN_LOAD",TmsUnknownLoad),("ALREADY_BOOKED",TmsAlreadyBooked),("INVALID_RATE",TmsInvalidRate),("AUTH_FAILED",TmsAuthFailed),("MISSING_FIELD",TmsClientError),("SERVER_ERROR",TmsRetryable),("SOMETHING_NEW",TmsRetryable)])
def test_err_lines_map_to_exceptions(code, exc)
def test_parse_echo(): parse_response("DEBUG_ECHO", b"ECHO|AUTH:OK|FIELDS_PARSED:3|MSG:HELLO\r\nEND\r\n") == [{"FIELDS_PARSED":"3","MSG":"HELLO"}]
def test_is_complete(): is_complete(QUERY_TWO)==True; is_complete(QUERY_TWO[:-5])==False; is_complete(b"ERR|CODE:X|MSG:y\r\n")==True
def test_load_from_record_types(): Load.from_record(rec).pickup_at == datetime(2026,11,22,18,44,tzinfo=CHICAGO) and .rate == 523
def test_load_query_requires_a_filter(): LoadQuery().to_fields() raises ValueError; LoadQuery(equipment="REEFER", pickup_date=date(2026,11,25)).to_fields() == {"EQTYPE":"REEFER","PICKUP_DATE":"20261125","MAX_RESULTS":"25"}
```
- [ ] **Step 2: Run to confirm failure.**
- [ ] **Step 3: Implement the four modules.** The parser validates first and strips afterwards. A token without `:` is malformed.
- [ ] **Step 4: Run to confirm pass.**
- [ ] **Step 5: Commit.** `feat(api): strict TMS wire protocol from live captures`

---

### Task 4: Fake TMS server with fault injection

**Files:**
- Create: `api/src/fake_tms/{__init__,server,__main__}.py`, `api/src/fake_tms/board.json`
- Create: `api/tests/integration/{__init__,conftest}.py`
- Test: `api/tests/integration/test_fake_tms.py`

**Interfaces:**
- Consumes: `FIELD_WIDTHS`, `QUERY_FIELDS`, `GET_FIELDS` from Task 3, used to format records with `ljust`.
- Produces:
  - `FaultPlan` with `.none()`, `.script(kinds: list[str])` (used up one per operational request, then `"ok"`), and `.random(rate: float, seed: int)`. The kinds are `ok`, `hang`, `partial`, `malformed`, `delayed_close` and `server_error`.
  - `FakeTms(loads: list[dict], token: str, faults: FaultPlan, now: datetime, hang_seconds=30.0)` with:
    - `async start(host="127.0.0.1", port=0) -> int` and `async stop()`;
    - `.requests: list[str]` (the AUTH value is replaced with `***`);
    - `.bookings: dict[str, tuple[str, int]]`;
    - `.invalid_rate_rule: Callable[[int, int, int], bool]`, taking `(rate, posted, max_buy)`. The default rejects `rate <= 0`.
  - The board fixture `board.json` holds 12 loads, at least 2 of each equipment type, with fields `pickup_in_hours` and `transit_hours` relative to `now`. Two of them have `pickup_in_hours < 0`.
  - The CLI runs as `python -m fake_tms --port 17159 --token dev-token --fault-rate 0.2 --seed 7`.
  - The integration `conftest.py` fixture `fake_tms(request)` starts a `FakeTms` with `now=datetime(2026,11,18,9,0,tzinfo=CHICAGO)` and token `"test-token"`. A test can set `FaultPlan` through `@pytest.mark.faults([...])`. The fixture yields the server, whose `port` is set.

**Behaviour:**
- **Errors:**
  - An AUTH mismatch returns `ERR|CODE:AUTH_FAILED|MSG:Invalid or missing auth token`.
  - An unknown command returns `UNKNOWN_CMD`.
  - A `LOAD_QUERY` without a filter returns `MISSING_FIELD|MSG:At least one filter required`.
- **`LOAD_QUERY` filters:**
  - `ORIG_*` and `DEST_*`: city by case-insensitive prefix; state and ZIP must match exactly.
  - `EQTYPE`, `PICKUP_DATE` and `MAX_RESULTS`.
- **`LOAD_GET`:** adds `MAX_BUY`.
- **`LOAD_BOOK`:**
  - `MISSING_FIELD` when `LOAD_ID`, `MC_NUM` or `AGREED_RATE` is absent.
  - `UNKNOWN_LOAD` for an unknown load.
  - `ALREADY_BOOKED` for a load already booked.
  - `INVALID_RATE` when the rule says so.
  - Otherwise it returns `LOAD_ID:…|BOOKING_REF:BR{n:014d}|STATUS:BOOKED|TIMESTAMP:{YYYYMMDDHHMMSS}` and then `END`.
- **Faults** apply only to operational commands, never to `DEBUG_ECHO`:
  - `hang`: read, then sleep `hang_seconds` and close.
  - `partial`: write the first record line, then close.
  - `malformed`: inject `|XX        |` into the first record, or send `EN|XD` when there are no records.
  - `delayed_close`: write the full reply, then hold the connection open for 10 s.
  - `server_error`: `ERR|CODE:SERVER_ERROR|MSG:internal error`.
- **On `LOAD_BOOK`, every fault is applied after the booking is committed.** That simulates an ambiguous success.

- [ ] **Step 1: Write the failing tests**

```python
async def test_query_frames_parse_with_production_parser(fake_tms): raw query EQTYPE:REEFER over a socket -> parse_response OK, every rec["EQTYPE"]=="REEFER"
async def test_book_twice_returns_already_booked(fake_tms)
@pytest.mark.faults(["partial"])
async def test_scripted_partial_on_book_commits_booking(fake_tms): reply lacks END and fake_tms.bookings has the load
@pytest.mark.faults(["hang"])
async def test_echo_is_never_faulted(fake_tms): DEBUG_ECHO answers in < 0.5 s
async def test_missing_filter_is_missing_field(fake_tms)
```
- [ ] **Step 2: Run to confirm failure.** `uv run pytest tests/integration/test_fake_tms.py -v`
- [ ] **Step 3: Implement `server.py`** on `asyncio.start_server`, with one request per connection, and add `__main__.py`.
- [ ] **Step 4: Run to confirm pass.**
- [ ] **Step 5: Commit.** `test(api): fault-injecting fake TMS`

---

### Task 5: TMS client — retries, deadlines, circuit breaker, metrics, maintenance

**Files:**
- Create: `api/src/carrier_api/tms/{circuit,metrics,client}.py`
- Test: `api/tests/unit/test_circuit_metrics.py`, `api/tests/integration/test_tms_client.py`

**Interfaces:**
- Consumes: Task 3's `encode_request`, `parse_response`, `is_complete`, errors and models; Task 4's fixture.
- Produces:
  - `CircuitBreaker(clock, failure_threshold=6, open_seconds=20.0)`:
    - `allow() -> bool`, `record_success()`, `record_failure()`;
    - `state: Literal["closed","open","half_open","forced_open"]`;
    - `force_open(reason: str)`, `clear_force()`, `forced_reason: str | None`.
  - `TmsMetrics()`:
    - `record(command, outcome: Literal["ok","timeout","partial","malformed","server_error","error"], latency_ms)`;
    - `totals() -> dict[str, int]`, keyed `requests, ok, timeouts, partials, malformed, server_errors, errors`;
    - `snapshot_and_reset(now, circuit_state, board_size, board_age_s) -> dict`. The keys are exactly the `tms_health` columns: `ts, requests, ok, timeouts, partials, malformed, server_errors, p50_ms, p95_ms, circuit_state, board_size, board_age_s`. p50 is the median and p95 is nearest-rank; both are 0 when there are no samples.
  - `TmsClient(host, port, token, *, metrics, circuit, clock, connect_timeout_s=2.0, attempt_timeout_s=3.5, backoff_s=(0.1, 0.25, 0.5), max_response_bytes=65536)` with:
    - `async query(q: LoadQuery, deadline_s=6.0) -> list[Load]`
    - `async get(load_id: str, deadline_s=5.0) -> LoadDetail`
    - `async book(load_id: str, mc_number: str, rate: int, *, max_allowed: int, deadline_s=8.0) -> BookingConfirmation`
    - `async echo(msg: str) -> int` (returns `FIELDS_PARSED`)
    - attributes `.circuit` and `.metrics`

**Operation algorithm:**
1. Fast exits:
   - If `circuit.forced_reason` is set, raise `TmsUnavailable("maintenance")`.
   - If `not circuit.allow()`, raise `TmsUnavailable("circuit_open")` without connecting.
   - If `rate > max_allowed` on `book`, raise `CeilingGuardError` before connecting.
2. Retry until the deadline. Each attempt gets `min(attempt_timeout_s, remaining)`.
3. One exchange (one attempt):
   - Open the connection, write the line, and read until `is_complete`, EOF or `max_response_bytes`.
   - EOF before the reply is complete counts as `partial`. A timeout with no bytes is `timeout`; a timeout with some bytes is `partial`. `OSError` counts as `timeout`.
   - Close the socket with `wait_closed` bounded to 0.2 s.
4. How each result is handled:
   - `TmsFault` and `TmsRetryable` count as faults, and the loop retries after a backoff.
   - `TmsUnknownLoad`, `TmsAlreadyBooked`, `TmsInvalidRate` and `TmsClientError` record a success on the circuit, because the server answered. They are re-raised. On `TmsAlreadyBooked`, `after_fault` is set to whether any earlier attempt faulted.
   - `TmsAuthFailed` records a failure on the circuit and is re-raised.
5. When the deadline runs out: `circuit.record_failure()`. `book` raises `TmsBookingAmbiguous` if any attempt faulted. Everything else raises `TmsUnavailable("faults")`.

- [ ] **Step 1: Write the failing tests.** The integration tests use `connect_timeout_s=0.5`, `attempt_timeout_s=0.3`, `backoff_s=(0.01,)`, `FakeTms(hang_seconds=5)`, and a deadline of 1.0 s.

```python
# unit
def test_circuit_opens_after_six_failures_and_half_opens_after_20s(): 6x record_failure -> state "open", allow() False; advance(20) -> allow() True ("half_open"); record_failure -> "open"
def test_circuit_success_resets_failure_count()
def test_force_open_overrides(): force_open("maintenance") -> state "forced_open", allow() False; clear_force -> "closed"
def test_metrics_snapshot_percentiles_and_reset(): latencies 1..100 -> p50_ms 50 (median 50.5 -> int 50), p95_ms 95; second snapshot requests == 0
# integration (fake TMS)
async def test_query_returns_loads(): all isinstance(l, Load)
@pytest.mark.faults(["hang","partial","malformed","ok"]) async def test_retries_through_faults(): ok; totals timeouts==1, partials==1, malformed==1
@pytest.mark.faults(["delayed_close"]) async def test_delayed_close_returns_without_waiting(): elapsed < 0.3
@pytest.mark.faults(["hang"]*20) async def test_all_faults_raise_unavailable_within_deadline(): TmsUnavailable and elapsed <= 1.2
async def test_unknown_load_not_retried(): TmsUnknownLoad and len(fake.requests) == 1
async def test_book_success_returns_confirmation(): booking_ref.startswith("BR")
@pytest.mark.faults(["partial"]) async def test_book_already_booked_after_fault_is_flagged(): raises TmsAlreadyBooked with after_fault is True
async def test_book_first_attempt_already_booked_not_flagged(): pre-booked -> after_fault is False
@pytest.mark.faults(["hang"]*20) async def test_book_all_faults_is_ambiguous(): TmsBookingAmbiguous
async def test_book_refuses_rate_above_max_allowed(): CeilingGuardError and fake.requests == []
@pytest.mark.faults(["hang"]*60) async def test_circuit_opens_after_six_failed_operations(): 6 failing queries, 7th raises TmsUnavailable("circuit_open") with no new request; clock.advance(20) -> one request allowed
async def test_maintenance_forces_unavailable(): circuit.force_open("maintenance") -> TmsUnavailable with reason "maintenance"; clear_force -> query works
async def test_echo_counts_fields(): await client.echo("HELLO") == 3
```
- [ ] **Step 2: Run to confirm failure.**
- [ ] **Step 3: Implement** `circuit.py`, `metrics.py`, then `client.py`, following the algorithm above.
- [ ] **Step 4: Run to confirm pass.** `uv run pytest tests/unit/test_circuit_metrics.py tests/integration/test_tms_client.py -v`
- [ ] **Step 5: Commit.** `feat(api): resilient TMS client with circuit breaker and maintenance mode`

---

### Task 6: Board mirror — refresh, rank, search fallbacks, detail cache

**Files:**
- Create: `api/src/carrier_api/tms/board.py`
- Test: `api/tests/unit/test_board_rank.py`, `api/tests/integration/test_board_mirror.py`

**Interfaces:**
- Consumes: `TmsClient`, `Load`, `LoadDetail`, `LoadQuery`, `TmsUnavailable`, `TmsFault` and `city_match_score`.
- Produces:
  - `SearchQuery(origin_state: str, equipment: str, origin_city: str | None = None, dest_state: str | None = None, dest_city: str | None = None, pickup_date: date | None = None)`.
  - `SearchResult(loads: list[Load], degraded: bool)`.
  - `rank(loads: Iterable[Load], q: SearchQuery, now: datetime) -> list[Load]`.
    - **Filters:** `equipment ==`, `orig_state ==`, `status == "OPEN"`, `pickup_at > now`.
    - **Sort key:**
      1. `-city_match_score(origin)`;
      2. `-dest_score`, where `dest_score` is 2 when the state matches and the city score is above 0, 1 when only the state matches, else 0;
      3. `abs(pickup_at - target)`, where `target` is the requested date at 00:00 Chicago, or `now`;
      4. `-rate`.
    - Returns at most **3**.
  - `BoardMirror(client, clock, *, refresh_s=60.0, fresh_s=60.0, stale_max_s=900.0, detail_ttl_s=300.0)`:
    - `async refresh_once() -> bool` runs one `LOAD_QUERY` per `EQUIPMENT_TYPES` with `MAX_RESULTS:200`. It replaces that type's entries only on success, and stamps the refresh time only when every type succeeded.
    - `async run()` is an endless loop that never raises.
    - `age_s() -> float | None` and `size() -> int`.
    - `async search(q) -> SearchResult`:
      1. Forced maintenance raises `TmsUnavailable("maintenance")`.
      2. If the mirror's age is at most `fresh_s`, it ranks the mirror.
      3. Otherwise it runs a live `client.query(LoadQuery(orig_state=q.origin_state, equipment=q.equipment, max_results=50))` and ranks that.
      4. If that fails and the mirror's age is at most `stale_max_s`, it ranks the mirror with `degraded=True`.
      5. Otherwise it raises `TmsUnavailable("faults")`.
    - `async detail(load_id) -> LoadDetail` fetches live and caches. On `TmsUnavailable` it returns a cached entry up to `detail_ttl_s` old, otherwise it re-raises. `TmsUnknownLoad` propagates.

- [ ] **Step 1: Write the failing tests**

```python
def test_rank_filters_equipment_state_status_and_past()   # now = 2026-11-18 09:00 CT
def test_rank_orders_city_then_destination_then_pickup_then_rate()   # 5 hand-built Loads, assert exact id order
def test_rank_returns_at_most_three()
async def test_fresh_mirror_serves_search_without_live_query(): request count unchanged by search()
async def test_stale_mirror_triggers_live_query(): advance(61) -> one new LOAD_QUERY
async def test_live_failure_serves_stale_mirror_as_degraded(): advance(120), faults hang -> degraded is True
async def test_very_stale_and_failing_raises_unavailable(): advance(1000) -> TmsUnavailable
async def test_maintenance_blocks_search_even_when_fresh()
async def test_detail_falls_back_to_cache_within_ttl(): cached, then faults -> same LoadDetail; advance(301) -> TmsUnavailable
```
- [ ] **Step 2: Run to confirm failure.**
- [ ] **Step 3: Implement `board.py`.**
- [ ] **Step 4: Run to confirm pass.**
- [ ] **Step 5: Commit.** `feat(api): board mirror with ranked search and degraded fallback`

---

### Task 7: FMCSA verification — QCMobile, Census contacts, eligibility, cache

**Files:**
- Create: `api/src/carrier_api/fmcsa/{__init__,models,qcmobile,census,eligibility,service}.py`
- Create fixtures `api/tests/fixtures/fmcsa/{qc_eligible,qc_no_authority,qc_out_of_service,qc_empty,census_contact}.json`. Use the QCMobile response shape from spec §3 with **synthetic** values: legal name `ACME FREIGHT LLC`, `dotNumber` 1234567, email `ops@example.com`, phone `8005550123`.
- Test: `api/tests/unit/test_eligibility.py`, `api/tests/integration/test_carrier_verifier.py`

**Interfaces:**
- Produces:
  - `Eligibility(eligible, reason_code, legal_name, dot_number, snapshot)`.
  - `ContactOption(channel: Literal["email","sms"], destination, masked, source: Literal["ops_verified","fmcsa_census"])`.
  - `CarrierRecord(mc_number, dot_number, legal_name, contact_email, contact_phone, contact_source, status, block_reason)`.
  - `VerifiedCarrier(eligibility, contacts: list[ContactOption], existing_record: CarrierRecord | None)`.
  - `REASON_SAY_HINTS` (exact copy below).
  - `CarrierRepo` Protocol: `async get(mc: str) -> CarrierRecord | None`.
  - `FmcsaUnavailable`.
  - `QCMobileClient(base_url, web_key, http, retries=2, timeout_s=4.0).by_mc(mc) -> dict | None`. It returns `content[0]["carrier"]`, or `None` when `content` is empty. It raises `FmcsaUnavailable` after the retries on a network error, 5xx or 429.
  - `CensusClient(base_url, http, timeout_s=4.0).contact(dot) -> tuple[str | None, str | None]` returns `(email, phone)`. A failure gives `(None, None)` plus a warning.
  - `evaluate(carrier: dict | None, record: CarrierRecord | None) -> Eligibility` checks in this order:
    1. `record.status == "blocked"` → `BLOCKED`
    2. `carrier is None` → `NOT_FOUND`
    3. `allowedToOperate != "Y"` → `NOT_AUTHORIZED`
    4. `statusCode` present and not `"A"` → `INACTIVE`
    5. `oosDate` set → `OUT_OF_SERVICE`
    6. neither `commonAuthorityStatus` nor `contractAuthorityStatus` is `"A"` → `NO_ACTIVE_AUTHORITY`
    7. otherwise `ELIGIBLE`
  - `CarrierVerifier(qc, census, repo, clock, eligible_ttl_s=43200, failure_ttl_s=3600).verify(mc) -> VerifiedCarrier`:
    - The repo is read **fresh on every call**; a repo error counts as `None`.
    - The FMCSA carrier dict is cached per MC.
    - `FmcsaUnavailable` gives `FMCSA_UNAVAILABLE`.
    - Contacts come from an `ops_verified` record if there is one, otherwise from the Census. Email comes first, then SMS.

`REASON_SAY_HINTS` (exact copy):

| Reason | say_hint |
|---|---|
| ELIGIBLE | Thanks, I've got {legal_name}. |
| NOT_FOUND | I couldn't find that MC number with FMCSA. Could you read it to me again? |
| NOT_AUTHORIZED, NO_ACTIVE_AUTHORITY, INACTIVE | FMCSA doesn't show active operating authority for that MC, so I can't book you on a load today. Once that's updated, give us a call back. |
| OUT_OF_SERVICE | FMCSA shows that MC as out of service, so I can't book you on a load today. |
| BLOCKED | I'm not able to book loads with that MC. Someone from our team can follow up with you. |
| FMCSA_UNAVAILABLE | I can't reach FMCSA to verify right now. I'll have a rep call you back shortly. |

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("fx,reason", [("qc_eligible.json","ELIGIBLE"),("qc_no_authority.json","NO_ACTIVE_AUTHORITY"),("qc_out_of_service.json","OUT_OF_SERVICE")])
def test_evaluate_fixtures(fx, reason)
def test_evaluate_edge_rules(): allowedToOperate "N" -> NOT_AUTHORIZED; statusCode "I" -> INACTIVE; None -> NOT_FOUND; blocked record + eligible carrier -> BLOCKED
async def test_verifier_eligible_with_census_contacts(respx_mock):
    assert v.contacts == [ContactOption("email","ops@example.com","o***@example.com","fmcsa_census"), ContactOption("sms","8005550123","ending in 0123","fmcsa_census")]
async def test_verifier_prefers_ops_verified_contacts(): census route call_count == 0
async def test_verifier_fails_closed_when_fmcsa_down(): qc 503 x3 -> reason "FMCSA_UNAVAILABLE", eligible False, call_count == 3
async def test_verifier_caches_eligible_for_12h(): two verifies -> qc called once; advance(43201) -> twice
async def test_verifier_reads_blocklist_fresh_each_time(): repo flips to blocked -> second verify BLOCKED while qc call_count stays 1
async def test_unknown_mc_returns_not_found(): content [] -> NOT_FOUND
```
- [ ] **Step 2: Run to confirm failure.**
- [ ] **Step 3: Implement the modules.**
- [ ] **Step 4: Run to confirm pass.**
- [ ] **Step 5: Commit.** `feat(api): FMCSA verification with registered-contact lookup`

---

### Task 8: OTP — codes, sender, service with limits

**Files:**
- Create: `api/src/carrier_api/otp/{__init__,codes,sender,service}.py`
- Test: `api/tests/unit/test_otp.py`

**Interfaces:**
- Consumes: `ContactOption` (Task 7) and `Clock`.
- Produces:
  - `generate_code() -> str` and `hash_code(secret: bytes, call_id, mc, code) -> str`.
  - `DeliveryFailed`.
  - `OtpSender(hook_url, api_key, http, timeout_s=5.0).deliver(channel, to, code, carrier_name, ttl_minutes)`.
  - `OtpError` and its subclasses `OtpLocked`, `ResendLimit`, `McRateLimited` and `NoActiveChallenge`.
  - `SendResult(sent, channel, masked_destination, resends_left)` and `VerifyResult(verified, attempts_left, locked, expired)`.
  - `OtpService(secret, sender, clock, ttl_s=600, max_sends_per_call=2, max_attempts_per_call=3, max_sends_per_mc_per_hour=5)` with:
    - `async send(call_id, mc, contact, carrier_name) -> SendResult`. Checks run in the order locked → resend limit → MC hourly limit. A new code then **supersedes** the old one. A failed delivery **does not count** toward any limit.
    - `verify(call_id, mc, code) -> VerifyResult`:
      - No challenge raises `NoActiveChallenge`.
      - A locked call gives `(False, 0, True, False)`.
      - An expired code gives `expired=True` without using up an attempt.
      - A wrong code adds an attempt, and the 3rd wrong attempt locks the call.
    - `reset(call_id)`.
    - `challenge_row(call_id) -> dict` returns the `otp_challenges` columns: `challenge_id, call_id, mc_number, channel, destination_masked, code_hash, expires_at, attempts, status`.

- [ ] **Step 1: Write the failing tests**

```python
def test_generate_code_is_six_digits(): 1000 samples all match r"^\d{6}$"
def test_hash_differs_by_call_and_is_stable()
async def test_send_then_verify_success()
async def test_three_wrong_codes_lock_the_call(): third result locked True; then correct code -> verified False, locked True
async def test_expired_code(): advance(601) -> expired True, attempts_left unchanged
async def test_resend_supersedes_previous_code(): old code fails, new succeeds; second SendResult.resends_left == 0
async def test_third_send_raises_resend_limit()
async def test_mc_hourly_limit_across_calls(): 5 sends over 3 calls OK, 6th McRateLimited; advance(3601) -> OK
async def test_failed_delivery_does_not_count()
async def test_send_result_never_contains_code(): code not in json.dumps(asdict(result))
async def test_reset_clears_challenge_and_attempts()
async def test_sender_posts_expected_payload(respx_mock): json == {"channel":"email","to":"ops@example.com","code":"123456","carrier_name":"ACME FREIGHT LLC","ttl_minutes":10}; headers["Authorization"] == "Bearer hr-key"
async def test_sender_raises_on_500()
```
- [ ] **Step 2: Run to confirm failure.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to confirm pass.**
- [ ] **Step 5: Commit.** `feat(api): OTP issuance and verification with hard limits`

---

### Task 9: Negotiation engine (pure) and policy

**Files:**
- Create: `api/src/carrier_api/negotiation/{__init__,policy,engine}.py`
- Test: `api/tests/unit/test_negotiation.py`

**Interfaces:**
- Produces:
  - `Policy(round_pcts=(Decimal("0.40"),Decimal("0.70"),Decimal("0.90")), round_to=5)`.
  - `MAX_ROUNDS = 3`.
  - `targets(posted: int, ceiling: int | None, policy) -> tuple[int, int, int]`.
  - `LoadNegotiation(posted, ceiling, current_offer, status: Literal["open","final_offer","agreed","no_deal"], agreed_rate: int | None)`.
  - `NegotiationState(rounds_used=0, closed=False, loads: dict[str, LoadNegotiation])`.
  - `Decision(decision: Literal["agreed","counter","final_offer","no_deal","confirm_rate","ask_for_number"], rate: int | None, round: int, rounds_left: int, say_hint: str)`.
  - `evaluate(state, load_id, posted, ceiling, response: Literal["accept","counter","decline"], ask: int | None, policy) -> Decision`. It mutates `state`.

**Rules** (spec §11 as amended here):
- **Setup.** Let `C = ceiling` if `ceiling > posted`, otherwise `posted`. The first `evaluate` for a load creates `LoadNegotiation(current_offer=posted)`.
- **Terminal states.** If `state.closed`, or the load is `no_deal`, the result is always `no_deal`.
- **`accept`:** agreed at `current_offer`.
- **`decline`:** `no_deal` if the load is `final_offer` or `rounds_used == 3`, otherwise `ask_for_number`.
- **`counter` with ask X:**
  1. X `< 0.5*posted` or `> 2*C` → `confirm_rate`, with no round used.
  2. `rounds_used == 3` → `no_deal`.
  3. Otherwise `rounds_used += 1` and `k = rounds_used`. Then:
     - X ≤ `current_offer` → agreed at X.
     - k == 3 → agreed at X if X ≤ C. Otherwise `current_offer = max(current_offer, t3)`, the status becomes `final_offer`, and the decision is `final_offer`.
     - X ≤ tₖ → agreed at X.
     - Otherwise `new = max(current_offer, tₖ)` and the decision is `counter` at `new`.
- **Closing the call.** When a decision is `no_deal` with `rounds_used == 3`, set `state.closed = True`.
- **Target arithmetic.** `tₖ = min(C, max(posted, floor((posted + pctₖ*(C-posted)) / round_to) * round_to))` in `Decimal`.

**say_hints** (exact copy; `{rate}` is `spoken_money(rate)`):
- agreed: "Great, we're agreed at {rate}."
- counter: "I can do {rate} on this one." If the counter didn't move up from the previous offer, use "I'm still at {rate} on this one." instead.
- final_offer: "Best I can do on this one is {rate}."
- no_deal: the `ROUND_LIMIT` copy.
- confirm_rate: "Just to confirm, what rate did you say?"
- ask_for_number: "What number would work for you?"

- [ ] **Step 1: Write the failing tests.** The examples use P=3477 and C=4072, giving targets (3715, 3890, 4010).

```python
def test_targets_exact(): targets(3477, 4072, Policy()) == (3715, 3890, 4010)
def test_accept_pitch(): Decision("agreed", 3477, 0, 3, ...)
def test_ask_below_offer_is_accepted_as_asked(): counter 3400 -> agreed 3400, round 1
def test_ask_within_round_target(): counter 3700 -> agreed 3700
def test_three_round_path_to_agreement_under_ceiling(): 4200 -> counter 3715; 4100 -> counter 3890; 4050 -> agreed 4050 (round 3)
def test_final_offer_then_accept(): 4200, 4150, 4100 -> final_offer 4010; accept -> agreed 4010
def test_fourth_counter_is_no_deal_and_closes_call(): ... final_offer 4010; counter 4080 -> no_deal; state.closed is True
def test_implausible_ask_requests_confirmation_without_round(): 34770 -> confirm_rate, rounds_left 3; 1500 -> confirm_rate
def test_decline_asks_for_number_then_no_deal_after_final()
def test_rounds_are_shared_across_loads(): 2 counters on LD1, then a counter on LD2 -> round 3 behaviour applies
def test_missing_ceiling_holds_at_posted(): P=1000, C=None: counter 1100 -> counter 1000 "I'm still at $1,000 on this one."; 3rd -> final_offer 1000
def test_say_hints_never_leak_pricing_words(): for every Decision produced above, none of {"max","maximum","ceiling","budget","room","limit","margin","markup","cap"} appears in say_hint.lower()
@given(P=st.integers(200, 8000), extra=st.floats(0, 0.3), actions=st.lists(action_strategy, max_size=6))
def test_engine_invariants(P, extra, actions):
    # agreed rate <= C; rounds_used <= 3; offers per load non-decreasing; a counter/final_offer rate < the ask it answered and <= C
```
- [ ] **Step 2: Run to confirm failure.**
- [ ] **Step 3: Implement** `policy.py` and `engine.py`.
- [ ] **Step 4: Run to confirm pass.** This includes the hypothesis run.
- [ ] **Step 5: Commit.** `feat(api): deterministic negotiation engine with ceiling invariants`

---

### Task 10: Twin client, ordered writer, repos, schema

**Files:**
- Create: `api/src/carrier_api/twin/{__init__,columns,client,writer,repos}.py`, `twin/schema.sql`
- Test: `api/tests/integration/test_twin_client.py`, `api/tests/unit/test_twin_writer_repos.py`

**Interfaces:**
- Consumes: `Policy` (Task 9), `CarrierRecord` (Task 7), `normalize_mc` (Task 2).
- Produces:
  - `columns.py::TABLES: dict[str, tuple[str, ...]]`. It is the single source of truth for the 10 tables and columns in spec §13, including `calls.environment` and `call_summaries`. `calls` also gets two columns used to rebuild call state after a restart: `status text` (the `CallStatus` name) and `offered_load_ids jsonb`.
  - `TwinError(status, body)`.
  - `TwinClient(base_url, api_key, http, environment="production", timeout_s=5.0)` with `insert(table, values)`, `update(table, primary_key, updates)` and `sql(statement) -> list[dict]`. Datetimes are sent as ISO-8601 UTC, and dicts and lists as JSON.
  - `TwinWriter(client, clock, *, max_queue=10000, backoff_s=(1, 2, 5, 10, 30))`:
    - `enqueue_insert(table, values)` and `enqueue_update(table, pk, updates)` both raise `ValueError` for a column not in `TABLES`.
    - `async write_now(kind: Literal["insert","update"], table, values=None, pk=None, updates=None, timeout_s=1.5) -> bool`. It returns False and queues the write on a timeout or error.
    - `async run()` is a single consumer that keeps order and retries the head of the queue.
    - `queue_depth()`, `dropped()` (which counts the oldest entries dropped when the queue is full) and `async drain(timeout_s)`.
  - `TwinCarrierRepo(client).get(mc)`: `normalize_mc` first, so a non-digit MC raises `ValueError` and no SQL is sent. Then `select * from carriers where mc_number = '{mc}'` → `CarrierRecord | None`.
  - `TwinPolicyRepo(client, clock, ttl_s=30).get() -> Policy`. It reads `negotiation_policy` where `policy_id = 'default'`. A row is valid only if `0 < r1 < r2 < r3 < 1` and `round_to ∈ {1, 5, 10, 25, 50}`; otherwise, or when missing or on error, it uses `Policy()`.
  - `TwinLedgerRepo(client).load() -> dict[str, str]`: `load_id → call_id` for bookings whose status is `reserved`, `reserved_pending` or `confirmed`.

**`schema.sql`**
- One `create table if not exists` per entry in `TABLES`, with spec §13 column types. Only `int8, int4, float8, text, boolean, timestamp, uuid, jsonb` are allowed. Primary keys are as in the spec.
- `negotiation_policy` gets one seed row: `insert … ('default', 0.40, 0.70, 0.90, 5, 'system', now()) on conflict do nothing`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_insert_posts_values_with_bearer_and_env_header(respx_mock): POST {base}/twin/tables/calls/rows, json == {"values": {...}}, Authorization "Bearer k", x-twin-environment "production"
async def test_update_patches_primary_key(): PATCH body == {"primaryKey": {"call_id": "r1"}, "updates": {"outcome": "no_match"}}
async def test_sql_returns_rows()
async def test_twin_error_raises_on_400()
async def test_writer_preserves_order_and_retries_head(): insert 500,500,201 then update 200 -> observed order [insert calls, update calls]
async def test_write_now_times_out_then_queues(): slow client -> False, queue_depth()==1
async def test_writer_drops_oldest_when_full(): max_queue=2, 3 enqueues -> dropped()==1
def test_writer_rejects_unknown_column(): enqueue_insert("calls", {"bogus": 1}) raises ValueError
async def test_carrier_repo_rejects_non_digit_mc_without_sql()
async def test_policy_repo_validates_and_caches(): invalid row -> Policy(); valid row cached for 30 s (sql called once)
def test_schema_sql_matches_columns_registry(): parse twin/schema.sql create-table column names == TABLES
```
- [ ] **Step 2: Run to confirm failure.**
- [ ] **Step 3: Implement**, and write `twin/schema.sql`.
- [ ] **Step 4: Run to confirm pass.**
- [ ] **Step 5: Commit.** `feat(api): Twin REST client, ordered writer and schema`

---

### Task 11: Call store — state machine, guards, idempotency, outcomes

**Files:**
- Create: `api/src/carrier_api/calls/{__init__,outcomes,state}.py`
- Test: `api/tests/unit/test_call_store.py`

**Interfaces:**
- Consumes: `TwinWriter`, `NegotiationState`, `ContactOption`, `LoadDetail`, `DomainError`, `ErrorCode`.
- Produces:
  - `Outcome(StrEnum)` with the 13 exact values. Each member's name equals its value, e.g. `Outcome.fmcsa_failed == "fmcsa_failed"`.
  - `CallStatus(IntEnum)`: `NEW=0, CARRIER_VERIFIED=1, OTP_SENT=2, OTP_VERIFIED=3, AGREED=4, BOOKED=5, HANDED_OFF=6, CLOSED=7`.
  - `CallState` dataclass:
    - identity: `call_id, environment, run_url, started_at, status`;
    - carrier: `mc_number, dot_number, carrier_name, fmcsa_status, contacts`;
    - OTP: `otp_status ("not_started"|"sent"|"verified"|"locked")`, `otp_channel`;
    - search: `lane: dict`, `offered_load_ids: list[str]`, `load_details: dict[str, LoadDetail]` (server-only);
    - negotiation and booking: `negotiation: NegotiationState`, `agreed_load_id, agreed_rate, booking_status, booking_ref, handoff_id`;
    - result: `outcome: Outcome | None`, `tms_degraded: bool`.
  - `CallStore(writer, clock, loader: Callable[[str], Awaitable[dict | None]] | None = None, idempotency_window_s=5.0)`:
    - `get_or_create(call_id, environment, run_url) -> CallState`. The first call queues the `calls` insert `{call_id, environment, run_url, started_at, updated_at, status}`.
    - `async get_or_load(call_id, environment, run_url) -> CallState`. **Routes use this one.** It looks in memory first. If the call isn't there and a `loader` is set, it rebuilds the state from the Twin `calls` row without writing a new insert. The fields restored are `status`, `mc_number`, `dot_number`, `carrier_name`, `fmcsa_status`, `otp_status`, `offered_load_ids`, `negotiation.rounds_used` (from `counter_rounds`), `agreed_load_id`/`agreed_rate` (from `load_id`/`agreed_rate` when the status is at least `AGREED`), `booking_status`, `booking_ref` and `outcome`. Load details aren't restored; `/rate` and `/book` re-fetch them through `board.detail`. If the call isn't found anywhere, it falls back to `get_or_create`.
    - **Production loader** (wired in Task 15): call ids are checked against `^[A-Za-z0-9_-]{1,64}$`; anything else returns `None` without running SQL. Then `TwinClient.sql("select * from calls where call_id = '{id}'")`.
    - Every `record()` whose state change touches `status` or `offered_load_ids` includes them in the `calls` update.
    - `lock(call_id) -> asyncio.Lock`.
    - `recall(call_id, route, payload) -> dict | None` and `remember(call_id, route, payload, response)`. The key is `(route, json.dumps(payload, sort_keys=True))`.
    - `async record(state, event_type, *, actor="system", load_id=None, amount=None, detail=None, call_updates=None, critical=False)`. It inserts into `call_events` (uuid4 `event_id`, `ts`) and updates `calls` with the changes plus `updated_at`. When `critical` is set, the event uses `write_now`.
    - `require(state, minimum: CallStatus)`:
      - below `CARRIER_VERIFIED` → `CARRIER_NOT_VERIFIED`;
      - below `OTP_VERIFIED` → `OTP_LOCKED` if `otp_status == "locked"`, otherwise `OTP_REQUIRED`.
    - `reset_for_new_mc(state)` clears carrier, OTP, lane, offers, negotiation and agreement, and sets the status back to `NEW`.

- [ ] **Step 1: Write the failing tests**

```python
def test_get_or_create_is_idempotent_and_writes_calls_row_once()
def test_require_raises_expected_codes(): NEW vs CARRIER_VERIFIED -> CARRIER_NOT_VERIFIED; CARRIER_VERIFIED vs OTP_VERIFIED -> OTP_REQUIRED; otp_status "locked" -> OTP_LOCKED
def test_recall_within_window_and_expiry(): remember -> recall hit; advance(5.1) -> None
def test_recall_distinguishes_payloads()
async def test_lock_serializes_concurrent_handlers(): two tasks under lock append in start order
async def test_record_writes_event_and_call_update(): fake writer captured [("insert","call_events",…),("update","calls",…)]
async def test_record_critical_uses_write_now()
def test_reset_for_new_mc_clears_verification_and_rounds()
async def test_get_or_load_rehydrates_from_twin_row(): loader returns {"call_id":"r9","status":"OTP_VERIFIED","mc_number":"133655","counter_rounds":2,"offered_load_ids":["LD01164"],...} -> state.status == CallStatus.OTP_VERIFIED, negotiation.rounds_used == 2, offered_load_ids == ["LD01164"], and no calls insert was written
async def test_get_or_load_unknown_call_creates_new(): loader returns None -> status NEW and one calls insert
```
- [ ] **Step 2: Run to confirm failure.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to confirm pass.**
- [ ] **Step 5: Commit.** `feat(api): call state store with guards and idempotent replay`

---

### Task 12: Booking (with reconciliation) and mocked handoff

**Files:**
- Create: `api/src/carrier_api/booking/{__init__,service,handoff}.py`
- Test: `api/tests/integration/test_booking_service.py`, `api/tests/unit/test_handoff.py`

**Interfaces:**
- Consumes: `TmsClient.book`, the TMS errors, `LoadDetail`, `TwinWriter`, `CallState`.
- Produces:
  - `BookingOutcome(status: Literal["reserved","reserved_pending","covered","failed"], booking_ref: str | None, tms_error: str | None)`.
  - `BookingService(client, writer, clock, ledger: dict[str, str] | None = None)` with `async book(call_id, mc, detail: LoadDetail, agreed_rate: int) -> BookingOutcome`. Outcomes:
    - Same `(call_id, load_id)` as before → the cached outcome, with no TMS call.
    - Load in the ledger under another call → `covered`, with no TMS call.
    - Otherwise call `client.book(..., max_allowed=detail.max_buy or detail.rate)`:
      - success → `reserved`, and the ledger is set;
      - `TmsAlreadyBooked(after_fault=True)` → `reserved_pending`, and the ledger is set;
      - `TmsAlreadyBooked(after_fault=False)` or `TmsUnknownLoad` → `covered`;
      - `TmsBookingAmbiguous` → `reserved_pending`, and the ledger is set;
      - `TmsInvalidRate` → `failed("INVALID_RATE")`;
      - `TmsUnavailable` → `failed("TMS_UNAVAILABLE")`;
      - `CeilingGuardError` → `failed("CEILING_GUARD")`, logged as an error.
    - Every outcome is written as a critical `bookings` insert.
  - `Handoff(handoff_id, kind, rep_name)`.
  - `HandoffService(writer, clock, roster)` with `async create(state, kind: Literal["booking_confirmation","callback","verification_needed"], notes) -> Handoff`. Booking confirmations get a rep round-robin; other kinds get `rep_name=None`. It writes a critical `handoffs` insert with `status="waiting"`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_book_success_reserved(): status "reserved", ledger has load, captured bookings row status "reserved"
async def test_book_same_call_twice_is_idempotent(): fake.requests has one LOAD_BOOK
async def test_book_load_booked_by_other_call_is_covered(): no TMS request
@pytest.mark.faults(["partial"]) async def test_partial_then_already_booked_is_reserved_pending()
@pytest.mark.faults(["hang"]*20) async def test_all_faults_is_reserved_pending()
async def test_first_attempt_already_booked_is_covered()
async def test_invalid_rate_is_failed(): fake.invalid_rate_rule = lambda r,p,m: r > p -> status "failed", tms_error "INVALID_RATE"
async def test_never_books_above_ceiling(): agreed 5000 vs max_buy 4072 -> failed "CEILING_GUARD", no TMS request
async def test_missing_max_buy_uses_posted_as_ceiling()
async def test_handoff_round_robin_and_row(): reps cycle Dana -> Marcus -> Priya; callback kind has rep_name None
```
- [ ] **Step 2: Run to confirm failure.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to confirm pass.**
- [ ] **Step 5: Commit.** `feat(api): booking reconciliation and mocked senior-rep handoff`

---

### Task 13: App factory and verification routes (verify-carrier, OTP send/verify)

**Files:**
- Create: `api/src/carrier_api/{deps,models,main}.py`, `api/src/carrier_api/calls/routes.py`
- Create: `api/tests/conftest.py` (`make_test_app`)
- Test: `api/tests/integration/test_routes_verification.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `Deps` dataclass: `settings, clock, store, verifier, otp, board, tms, policy_repo, booking, handoffs, writer, carriers_writer_enabled: bool = True`.
  - `create_app(settings, deps) -> FastAPI`. It installs the error handlers and the calls router, and sets `app.state.settings` and `app.state.deps`.
  - Models in `models.py`:
    - inputs: `VerifyCarrierIn{mc_number: str}`, `OtpSendIn{channel: str}`, `OtpVerifyIn{code: str}`;
    - outputs: `VerifyCarrierOut{ok, eligible, reason_code, say_hint, carrier_name, otp_channels: list[{channel, masked}]}`, `OtpSendOut{ok, sent, channel, masked_destination, resends_left}`, `OtpVerifyOut{ok, verified, attempts_left, locked, expired, say_hint}`.
  - `tests/conftest.py::make_test_app(**overrides) -> (app, deps, fakes)` builds a real `CallStore`, `OtpService` and `HandoffService`. The verifier, OTP sender and writer are fakes; the board and TMS use the Task 4 fake TMS. Every request in the tests carries `Authorization: Bearer wf-key`.

**Every handler** first gets the state with `await store.get_or_load(...)`, using `X-Call-Environment` and `X-Call-Run-Url` sanitized with `clean_text(…, 200)`. It then runs under `store.lock(call_id)`, returns `recall()` on a replay, and calls `remember()` before returning.

**`POST /v1/calls/{call_id}/verify-carrier`**
- If `normalize_mc` fails → `VALIDATION`, say_hint "Could you repeat your MC number, digits only?"
- If the MC differs from the state's → `reset_for_new_mc` plus event `mc_changed`.
- Run `verifier.verify`. Store the MC, dot, name, `fmcsa_status` and contacts in the state.
- Write `carriers`:
  - no existing record → insert with `status="active"`, `contact_source="fmcsa_census"` and the Census contacts;
  - existing record → update `fmcsa_snapshot` and `last_verified_at` only.
- **Eligible and has contacts:** status becomes `CARRIER_VERIFIED`; the response lists the masked channels.
- **Eligible with no contacts:** `eligible=true`, `otp_channels=[]`, say_hint is `NO_CONTACT_ON_FILE`. Also a `verification_needed` handoff and outcome `otp_unavailable`.
- **Not eligible:** `ok=true, eligible=false`, with the reason's say_hint and outcome `fmcsa_failed`. For `FMCSA_UNAVAILABLE` the outcome is `fmcsa_unavailable` and a `callback` handoff is created.

**`POST …/otp/send`**
- `require(CARRIER_VERIFIED)`.
- Channel aliases: `text|sms|phone|txt` → `sms`, `email|e-mail|mail` → `email`.
- A channel with no contact → `VALIDATION`, say_hint "I can send it by {joined available channels}. Which works?"
- On success: status becomes `OTP_SENT`, an `otp_challenges` insert is written, and event `otp_sent` records `{channel, masked}`.
- Errors: `OtpLocked` → `OTP_LOCKED`; `ResendLimit` → `RESEND_LIMIT`; `McRateLimited` → `MC_RATE_LIMITED` plus outcome `otp_failed`; `DeliveryFailed` → `DELIVERY_FAILED`.

**`POST …/otp/verify`**
- Strip non-digits. If 6 digits don't remain → `VALIDATION`, say_hint "The code should be six digits. Could you read it again?", and no attempt is counted.
- `NoActiveChallenge` → `OTP_REQUIRED`, say_hint "I haven't sent a code yet. Should I text it or email it?"
- **Verified:** status becomes `OTP_VERIFIED`, with a critical `otp_verified` event.
- **Wrong:** event `otp_failed_attempt`.
- **Locked:** outcome `otp_failed`, and the say_hint is `OTP_LOCKED`.
- **Expired:** say_hint "That code expired. I can send you a new one."

- [ ] **Step 1: Write the failing tests**

```python
async def test_unauthenticated_request_is_401()
async def test_verify_eligible_returns_masked_channels_only(): otp_channels == [{"channel":"email","masked":"o***@example.com"},{"channel":"sms","masked":"ending in 0123"}] and "ops@example.com" not in r.text
async def test_verify_accepts_spoken_mc_formats(): "MC-133-655" -> verifier called with "133655"
async def test_verify_ineligible_records_outcome(): eligible False, reason "NO_ACTIVE_AUTHORITY", state.outcome == Outcome.fmcsa_failed
async def test_verify_no_contact_queues_verification_task()
async def test_otp_send_before_verify_is_carrier_not_verified()
async def test_otp_send_uses_on_file_destination(): fake sender got to == "ops@example.com"; response has only masked
async def test_otp_send_unknown_channel_is_validation()
async def test_duplicate_send_within_window_sends_once(): fake sender call count == 1, identical bodies
async def test_otp_verify_happy_path(): state.status == CallStatus.OTP_VERIFIED
async def test_otp_code_with_spaces_is_accepted(): "12 34 56"
async def test_otp_five_digit_code_is_validation_and_not_counted()
async def test_otp_three_wrong_codes_lock_and_record_outcome()
async def test_mc_change_resets_verification()
```
- [ ] **Step 2: Run to confirm failure.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to confirm pass.**
- [ ] **Step 5: Commit.** `feat(api): carrier verification and OTP routes`

---

### Task 14: Load routes — search, rate, book, handoff, complete

**Files:**
- Modify: `api/src/carrier_api/calls/routes.py`, `api/src/carrier_api/models.py`
- Test: `api/tests/integration/test_routes_loads.py`

**Interfaces:**
- Consumes: Tasks 6, 9 and 11–13.
- Produces:
  - `LoadSearchIn{origin_city?, origin_state, destination_city?, destination_state?, equipment_type, pickup_date?}`.
  - `LoadPitch{load_id, origin, destination, pickup, delivery, equipment_type, posted_rate, miles, weight_lbs, commodity, pieces, dimensions, notes}`. This is the **whitelist**: nothing else is ever serialized.
  - `LoadSearchOut{ok, loads, degraded, say_hint}`.
  - `RateIn{load_id, carrier_response, carrier_rate?}` and `RateOut{ok, decision, rate, round, rounds_left, say_hint}`.
  - `BookIn{load_id}` and `BookOut{ok, status, booking_ref, agreed_rate, say_hint}`.
  - `HandoffIn{notes?}` and `HandoffOut{ok, rep_name, handoff_id, say_hint}`.
  - `CompleteIn{summary, sentiment, classified_outcome, duration_s?}` and `CompleteOut{ok}`.

**`POST …/loads/search`**
- `require(OTP_VERIFIED)`. Normalize the inputs; failures return `VALIDATION` with these field hints:
  - state → "Which state are you picking up in?"
  - equipment → "What are you running: dry van, reefer, flatbed, step deck, or power only?"
  - date → "What date can you pick up?"
- `board.search`:
  - `TmsUnavailable` → `TMS_UNAVAILABLE`, plus a `callback` handoff, outcome `tms_unavailable` and `tms_degraded=true`.
  - No results → `ok=true, loads=[]`, say_hint "I don't have anything on that lane right now. Want me to look at other lanes out of {state}?", event `no_match` with the lane, and outcome `no_match` (later decisions overwrite it).
- For the results, fetch `board.detail` for each load concurrently, inside a 5 s deadline:
  - drop loads that are `TmsUnknownLoad` or not `OPEN`;
  - pitch the rest; if a detail fetch failed, use the `Load` fields and leave the detail fields `null`.
- Store the details in `state.load_details` and record the offered ids and the lane.
- Event `loads_offered` records `{load_ids, degraded}`. **No ceilings go in the event.**

**`POST …/rate`**
- `require(OTP_VERIFIED)`.
- If `load_id` hasn't been offered → `VALIDATION` "Which load are we talking about?"
- Response aliases: `accept|yes|ok|deal` → `accept`; `counter|counteroffer` → `counter`; `decline|no|reject|pass` → `decline`.
- A counter needs `parse_money(carrier_rate)`; a failure gives `VALIDATION` "Sorry, what rate was that?"
- The detail comes from the state or from `board.detail`; `TmsUnavailable` → `TMS_UNAVAILABLE`.
- Run `evaluate(..., policy=await policy_repo.get())`.
- Write an `offers` row (`ceiling_rate` included; this is internal Twin) and event `rate_decision` with `amount=rate`.
- `agreed` → status `AGREED` and the agreed fields set; the `calls` update carries `load_id, posted_rate, ceiling_rate, agreed_rate, counter_rounds`.
- `no_deal` with `state.negotiation.closed` → outcome `negotiation_failed` (critical).

**`POST …/book`**
- If the status isn't `AGREED`, or `load_id != agreed_load_id` → `NOT_AGREED`.
- Run `booking.book`:
  - `reserved` or `reserved_pending` → status `BOOKED`, say_hint "You're all set on that load at {rate}. Let me get you over to a senior rep to confirm."
  - `covered` → `LOAD_NOT_AVAILABLE`, the status goes back to `OTP_VERIFIED`, the agreement is cleared, and the rounds are kept.
  - `failed` → `BOOKING_FAILED`, plus a `callback` handoff and outcome `booking_failed`.

**`POST …/handoff`**
- `require` that the status is `BOOKED`; otherwise `NOT_AGREED`.
- Create a `booking_confirmation` handoff. The status becomes `HANDED_OFF`.
- The outcome is `booked_handed_off` for `reserved`, and `booked_pending_handed_off` otherwise.
- say_hint: "I'm transferring you to {rep_name} on our senior team to confirm the load and send the rate confirmation. Thanks for calling!"

**`POST …/complete`**
- Allowed in any status, and creates the state if it's missing.
- Sets the summary and sentiment.
- If `state.outcome is None`, the outcome becomes `Outcome(classified_outcome)` if that's valid, otherwise `other`.
- The status becomes `CLOSED`, and the `calls` update (with `ended_at`) is critical.

- [ ] **Step 1: Write the failing tests**

```python
PITCH_KEYS = {"load_id","origin","destination","pickup","delivery","equipment_type","posted_rate","miles","weight_lbs","commodity","pieces","dimensions","notes"}
async def test_search_requires_otp(): error code "OTP_REQUIRED"
async def test_search_returns_pitches_without_ceiling(): every set(load) == PITCH_KEYS; for each offered id str(fake_board_max_buy[id]) not in r.text; no key in the JSON tree contains "max", "ceiling" or "buy"
async def test_search_sanitizes_city_with_pipe(): origin_city "Dallas|EQTYPE:REEFER" -> ok, and no fake.requests line contains "|EQTYPE:REEFER|"
async def test_search_normalizes_spoken_equipment_and_state(): ("refrigerated","Texas") -> SearchQuery(equipment="REEFER", origin_state="TX")
async def test_search_tms_down_returns_callback_path(): maintenance on -> code "TMS_UNAVAILABLE", callback handoff created, outcome tms_unavailable
async def test_search_no_match_records_lane_demand()
async def test_rate_counter_flow_and_round_cap(): counters to final_offer, then counter -> no_deal, outcome negotiation_failed
async def test_rate_accepts_dollar_formatted_ask(): carrier_rate "$3,600" -> parsed 3600
async def test_duplicate_counter_within_window_consumes_one_round(): two identical posts -> same body, round == 1
async def test_rate_unknown_load_is_validation()
async def test_book_requires_agreement(): code "NOT_AGREED"
async def test_book_then_handoff_happy_path(): outcome booked_handed_off, rep_name in roster, status HANDED_OFF
async def test_handoff_after_negotiation_failed_is_refused()
async def test_book_covered_returns_to_search_with_rounds_kept()
async def test_complete_keeps_api_outcome_and_sets_summary()
```
- [ ] **Step 2: Run to confirm failure.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to confirm pass.** Run the whole suite: `uv run pytest -q`, which should be all green.
- [ ] **Step 5: Commit.** `feat(api): load search, negotiation, booking, handoff and completion routes`

---

### Task 15: Admin routes, real wiring, background loops

**Files:**
- Create: `api/src/carrier_api/admin/{__init__,routes}.py`
- Modify: `api/src/carrier_api/main.py`
- Test: `api/tests/integration/test_admin_and_wiring.py`

**Interfaces:**
- Produces:
  - `GET /v1/admin/health` returns:
    ```
    {"ok": true,
     "tms":   {"circuit", "forced_reason", "board_size", "board_age_s", "totals"},
     "twin":  {"queue_depth", "dropped"},
     "fmcsa": {"cache_entries"}}
    ```
  - `POST /v1/admin/tms/maintenance {enabled: bool, reason: str | None}` calls `force_open(reason or "maintenance")` or `clear_force()` and returns the health block.
  - `async health_snapshot_once(deps)` queues one `tms_health` row from `metrics.snapshot_and_reset(...)`.
  - `build_deps(settings) -> Deps` builds the real clients over one shared `httpx.AsyncClient`. It also wires the `CallStore` loader to Twin `calls` as described in Task 11.
  - `lifespan`:
    1. Load the ledger from `TwinLedgerRepo`; a failure is logged and the ledger starts empty.
    2. Start `board.run()`, `writer.run()`, and a loop that calls `health_snapshot_once` every 60 s.
    3. On shutdown, `writer.drain(3)` and close the client.
  - Module-level `app = create_app_from_env()` serves `uvicorn carrier_api.main:app`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_health_requires_admin_key(): workflow key -> 403
async def test_health_reports_circuit_board_and_queue(): keys present, circuit "closed"
async def test_maintenance_toggle_forces_search_unavailable_then_restores()
async def test_health_snapshot_enqueues_tms_health_row(): captured insert table == "tms_health" with all 12 columns
async def test_create_app_from_env_starts_against_fake_tms(monkeypatch): env points TMS at fake, Twin/FMCSA mocked; lifespan starts and stops cleanly
```
- [ ] **Step 2: Run to confirm failure.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to confirm pass.** `uv run pytest -q` should be all green.
- [ ] **Step 5: Commit.** `feat(api): admin health, maintenance switch and app wiring`

---

### Task 16: Docker, compose, single-command deploy, smoke and live tests, README

**Files:**
- Create: `api/Dockerfile`, `api/.dockerignore`, `docker-compose.yml`, `scripts/deploy.sh`, `scripts/smoke.sh`, `Makefile`, `api/tests/live/test_live_tms.py`
- Modify: `README.md`, `.env.example`

**Interfaces:**
- Produces:
  - **The image.**
    - Multi-stage: `ghcr.io/astral-sh/uv:python3.12-bookworm-slim` runs `uv sync --frozen --no-dev`, then the runtime is `python:3.12-slim`.
    - Runs as non-root user `app`, with `ENV PORT=8000`.
    - `CMD uvicorn carrier_api.main:app --host 0.0.0.0 --port ${PORT} --workers 1`.
    - `HEALTHCHECK` uses Python `urllib` with `Authorization: Bearer $HEALTHCHECK_KEY` against `/v1/admin/health`.
  - **Compose.**
    - `fake-tms` uses the same image with `command: python -m fake_tms --port 17159 --token dev-token --fault-rate 0.2 --seed 7`.
    - `api` uses `env_file: .env` with overrides `TMS_HOST=fake-tms` and `TMS_TOKEN=dev-token`, on port `8000:8000`.
  - **`scripts/deploy.sh [railway|cloudrun]`** (default `railway`):
    - `set -euo pipefail`; loads `.env`; checks the required variables; `DRY_RUN=1` prints each command instead of running it.
    - `railway`:
      1. `RW="npx -y @railway/cli@5.75.0"` with `RAILWAY_TOKEN` exported.
      2. Create service `carrier-api` if it's missing.
      3. Set these variables (allowlist): `TMS_HOST TMS_PORT TMS_TOKEN FMCSA_WEB_KEY HAPPYROBOT_API_KEY HAPPYROBOT_API_BASE OTP_SENDER_HOOK_URL OTP_SECRET WORKFLOW_API_KEYS ADMIN_API_KEYS TWIN_ENVIRONMENT SENIOR_REP_ROSTER LOG_LEVEL HEALTHCHECK_KEY`.
      4. `up` from `api/` with `--detach`.
      5. Make sure a public domain exists, and print `API URL: https://…`.
      
      Confirm the exact subcommand flags with `$RW --help` when implementing.
    - `cloudrun`: `gcloud run deploy carrier-api --source api --region ${GCP_REGION:-us-central1} --allow-unauthenticated --set-env-vars …` with the same allowlist. App-level auth still applies.
  - **`scripts/smoke.sh <base_url>`.** It prints PASS or FAIL per check and exits non-zero on any failure:
    - a request with no auth gets 401;
    - admin health gets 200 with `"ok": true`;
    - `verify-carrier` on call `smoke-<epoch>` with MC `133655` returns `"eligible": true` (this uses live FMCSA).
  - **`Makefile`:** `test`, `up`, `deploy` (`./scripts/deploy.sh railway`) and `smoke`.
  - **`tests/live/test_live_tms.py`** (`@pytest.mark.live`; skipped unless `LIVE_TMS=1`):
    - `test_live_echo_fields_parsed`: 3 fields;
    - `test_live_query_parses_board`: at least 1 `DRY_VAN` load;
    - `test_live_get_has_max_buy`: `max_buy > rate`.
  - **README:** purpose, architecture diagram (copied from spec §5), env var table, test/run/deploy commands, a security notes summary.

- [ ] **Step 1: Write `tests/live/test_live_tms.py`.** Run `LIVE_TMS=1 uv run pytest -m live -v`. Expected: 3 passed, with the adapter absorbing faults.
- [ ] **Step 2: Write the Dockerfile and compose.** Run `docker compose up --build -d`, then `bash scripts/smoke.sh http://localhost:8000`. Expected: all PASS.
- [ ] **Step 3: Write `deploy.sh`.** Run `DRY_RUN=1 bash scripts/deploy.sh railway`. Expected: the full printed command sequence, with no secrets echoed (values show as `***`).
- [ ] **Step 4: Run the whole suite.** `cd api && uv run pytest -q`: all green. `docker compose down`.
- [ ] **Step 5: Commit.** `chore: Docker image, compose, single-command deploy and smoke tests`

---

## Done when
- `cd api && uv run pytest -q` passes.
- `LIVE_TMS=1 uv run pytest -m live` passes against the real TMS.
- `docker compose up` plus `scripts/smoke.sh` passes locally.
- `DRY_RUN=1 scripts/deploy.sh railway` prints a correct sequence.

The real Railway deploy, the Twin schema application and the workflow wiring are Plan 2.
