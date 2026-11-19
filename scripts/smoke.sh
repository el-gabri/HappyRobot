#!/usr/bin/env bash
# Smoke-test a running Carrier Sales API.
#   ./scripts/smoke.sh http://localhost:8000
#   ./scripts/smoke.sh https://<service>.up.railway.app
# Keys come from .env; nothing secret is printed. The verify step uses live FMCSA.
set -uo pipefail
source "$(dirname "$0")/lib.sh"
load_env

BASE="${1:-}"
[ -n "$BASE" ] || die "usage: smoke.sh <base_url>"
BASE="${BASE%/}"
WORKFLOW_KEY="$(first_csv "${WORKFLOW_API_KEYS:-}")"
ADMIN_KEY="$(first_csv "${ADMIN_API_KEYS:-}")"
[ -n "$WORKFLOW_KEY" ] && [ -n "$ADMIN_KEY" ] || die "WORKFLOW_API_KEYS and ADMIN_API_KEYS must be set in .env"

# Keys reach curl through private header files, never its command line (visible to `ps`).
umask 077
hdr_dir="$(mktemp -d)"
trap 'rm -rf "$hdr_dir"' EXIT
printf 'Authorization: Bearer %s\n' "$WORKFLOW_KEY" > "$hdr_dir/workflow"
printf 'Authorization: Bearer %s\n' "$ADMIN_KEY" > "$hdr_dir/admin"

failures=0
check() {
  local name="$1" ok="$2"
  if [ "$ok" = "yes" ]; then printf 'PASS  %s\n' "$name"; else printf 'FAIL  %s\n' "$name"; failures=$((failures + 1)); fi
}

call_id="smoke-$(date +%s)"

code="$(curl -s -o /dev/null -w '%{http_code}' -X POST "$BASE/v1/calls/$call_id/verify-carrier" \
  -H 'Content-Type: application/json' -d '{"mc_number":"133655"}')"
check "request without a key is rejected (401, got $code)" "$([ "$code" = "401" ] && echo yes)"

body="$(curl -s -w '\n%{http_code}' "$BASE/v1/admin/health" -H @"$hdr_dir/admin")"
code="${body##*$'\n'}"; body="${body%$'\n'*}"
check "admin health answers 200 with ok:true (got $code)" \
  "$([ "$code" = "200" ] && printf '%s' "$body" | grep -q '"ok":true' && echo yes)"

body="$(curl -s -X POST "$BASE/v1/calls/$call_id/verify-carrier" -H @"$hdr_dir/workflow" \
  -H 'Content-Type: application/json' -H 'X-Call-Environment: development' -d '{"mc_number":"133655"}')"
check "verify-carrier MC 133655 is eligible (live FMCSA)" \
  "$(printf '%s' "$body" | grep -q '"eligible":true' && echo yes)"
check "verify-carrier response contains masked contacts only" \
  "$(printf '%s' "$body" | grep -q '"masked"' && ! printf '%s' "$body" | grep -q '"destination"' && echo yes)"

if [ "$failures" -gt 0 ]; then printf '%d check(s) failed\n' "$failures"; exit 1; fi
printf 'all checks passed\n'
