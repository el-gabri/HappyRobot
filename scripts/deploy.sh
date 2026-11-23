#!/usr/bin/env bash
# Single-command deploy of the Carrier Sales API.
#
#   ./scripts/deploy.sh                # Railway (default)
#   ./scripts/deploy.sh cloudrun       # Google Cloud Run
#   DRY_RUN=1 ./scripts/deploy.sh      # print the commands, run nothing
#
# Railway needs RAILWAY_TOKEN (a project token) in .env; the CLI runs via npx,
# so nothing is installed globally. Secrets are passed on stdin or in a
# private temp file — never as command-line arguments, never printed.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
load_env

TARGET="${1:-railway}"
SERVICE="${SERVICE_NAME:-carrier-api}"
DRY_RUN="${DRY_RUN:-0}"

# Variables the service receives (only those that are set are sent).
ALLOWLIST=(
  TMS_HOST TMS_PORT TMS_TOKEN FMCSA_WEB_KEY HAPPYROBOT_API_KEY HAPPYROBOT_API_BASE
  OTP_SENDER_HOOK_URL OTP_SENDER_HOOK_KEY OTP_CHANNELS OTP_SECRET WORKFLOW_API_KEYS ADMIN_API_KEYS TWIN_ENVIRONMENT
  SENIOR_REP_ROSTER LOG_LEVEL HEALTHCHECK_KEY SOCRATA_APP_TOKEN
)
REQUIRED=(TMS_TOKEN FMCSA_WEB_KEY HAPPYROBOT_API_KEY OTP_SECRET WORKFLOW_API_KEYS ADMIN_API_KEYS HEALTHCHECK_KEY)

missing=()
for key in "${REQUIRED[@]}"; do [ -n "${!key:-}" ] || missing+=("$key"); done
[ ${#missing[@]} -eq 0 ] || die "missing in .env: ${missing[*]}"
[ -n "${OTP_SENDER_HOOK_URL:-}" ] && [ -n "${OTP_SENDER_HOOK_KEY:-}" ] || printf 'warning: OTP_SENDER_HOOK_URL or OTP_SENDER_HOOK_KEY is empty; verification codes cannot be sent until both are set\n' >&2

run() {
  if [ "$DRY_RUN" = "1" ]; then printf '+ %s\n' "$*"; else "$@"; fi
}

RAILWAY_CLI=(npx -y @railway/cli@5.75.0)

# KEY VALUE: the value goes in on stdin, never on the command line.
set_railway_variable() {
  if [ "$DRY_RUN" = "1" ]; then
    printf '+ printf *** | %s variable set %s --stdin --service %s --skip-deploys\n' "${RAILWAY_CLI[*]}" "$1" "$SERVICE"
  else
    printf '%s' "$2" | "${RAILWAY_CLI[@]}" variable set "$1" --stdin --service "$SERVICE" --skip-deploys >/dev/null
    printf '  set %s\n' "$1"
  fi
}

# An account or workspace token reaches every project, so the CLI must be linked to one.
# The first deploy creates the project and saves its id in .env; later deploys reuse it.
link_railway_project() {
  local environment="${RAILWAY_ENVIRONMENT:-production}" name="${RAILWAY_PROJECT_NAME:-carrier-sales}" id
  if [ -n "${RAILWAY_PROJECT_ID:-}" ]; then
    printf '==> project %s (%s)\n' "$RAILWAY_PROJECT_ID" "$environment"
    run "${RAILWAY_CLI[@]}" link --project "$RAILWAY_PROJECT_ID" --environment "$environment"
    return
  fi
  printf '==> new project %s\n' "$name"
  run "${RAILWAY_CLI[@]}" init --name "$name"
  [ "$DRY_RUN" = "1" ] && return
  id="$("${RAILWAY_CLI[@]}" status --json 2>/dev/null \
    | node -e 'let s="";process.stdin.on("data",c=>s+=c).on("end",()=>{try{console.log(JSON.parse(s).id||"")}catch{}})')"
  [ -n "$id" ] || die "created project $name, but could not read its id; put RAILWAY_PROJECT_ID in .env"
  [ -z "$(tail -c1 "$ROOT/.env")" ] || printf '\n' >> "$ROOT/.env"
  printf 'RAILWAY_PROJECT_ID=%s\n' "$id" >> "$ROOT/.env"
  printf '  saved RAILWAY_PROJECT_ID=%s in .env\n' "$id"
}

deploy_railway() {
  # Isolated npm cache: a corrupted global cache must not break deploys.
  export npm_config_cache="${npm_config_cache:-$ROOT/.cache/npm}"
  local rw=("${RAILWAY_CLI[@]}")
  cd "$ROOT"  # the CLI keys a linked project to the working directory
  if [ -n "${RAILWAY_TOKEN:-}" ]; then
    export RAILWAY_TOKEN  # project token: the project and environment come with it
  elif [ -n "${RAILWAY_API_TOKEN:-}" ]; then
    export RAILWAY_API_TOKEN
    link_railway_project
  elif [ "$DRY_RUN" != "1" ]; then
    die "set RAILWAY_TOKEN (project token: project > Settings > Tokens) or RAILWAY_API_TOKEN (account token) in .env"
  fi

  printf '==> service %s\n' "$SERVICE"
  if [ "$DRY_RUN" = "1" ] || ! "${rw[@]}" service list --json 2>/dev/null | grep -q "\"$SERVICE\""; then
    run "${rw[@]}" add --service "$SERVICE"
  fi

  printf '==> variables\n'
  local key
  for key in "${ALLOWLIST[@]}"; do
    [ -n "${!key:-}" ] || continue
    set_railway_variable "$key" "${!key}"
  done
  # The public domain targets port 8000, so the app must not listen on a port Railway picks.
  set_railway_variable PORT 8000

  printf '==> deploy (builds api/Dockerfile)\n'
  # --path-as-root: the archive's root must be api/, where the Dockerfile is.
  run "${rw[@]}" up "$ROOT/api" --path-as-root --service "$SERVICE" --detach

  printf '==> public domain\n'
  if [ "$DRY_RUN" = "1" ]; then
    run "${rw[@]}" domain --service "$SERVICE" --port 8000
    printf 'API URL: https://<generated>.up.railway.app\n'
    return
  fi
  local domains domain
  domains="$("${rw[@]}" domain list --service "$SERVICE" --json 2>/dev/null || true)"
  domain="$(printf '%s' "$domains" | grep -oE '[a-z0-9.-]+\.up\.railway\.app' | head -1 || true)"
  if [ -z "$domain" ]; then
    domain="$("${rw[@]}" domain --service "$SERVICE" --port 8000 2>&1 | grep -oE '[a-z0-9.-]+\.up\.railway\.app' | head -1 || true)"
  fi
  [ -n "$domain" ] || die "deployed, but could not read the public domain; run: railway domain --service $SERVICE"
  printf 'API URL: https://%s\n' "$domain"
  printf 'Next: ./scripts/smoke.sh https://%s\n' "$domain"
}

deploy_cloudrun() {
  command -v gcloud >/dev/null || [ "$DRY_RUN" = "1" ] || die "gcloud CLI not found"
  local region="${GCP_REGION:-us-central1}" envfile key
  envfile="$(mktemp)"
  chmod 600 "$envfile"
  # Expand now: the local variable is gone by the time the EXIT trap fires.
  trap "rm -f '$envfile'" EXIT
  for key in "${ALLOWLIST[@]}"; do
    [ -n "${!key:-}" ] || continue
    # YAML single-quoted scalar: double any single quote.
    printf "%s: '%s'\n" "$key" "${!key//\'/\'\'}" >> "$envfile"
  done
  # Cloud Run's IAM gate stays open: HappyRobot calls in with the app's own bearer keys.
  # One always-on instance with CPU between requests: call state lives in memory, and the
  # board refresh and Twin writer run in the background.
  run gcloud run deploy "$SERVICE" --source "$ROOT/api" --region "$region" \
    --allow-unauthenticated --port 8000 --env-vars-file "$envfile" \
    --min-instances 1 --max-instances 1 --no-cpu-throttling
}

case "$TARGET" in
  railway) deploy_railway ;;
  cloudrun) deploy_cloudrun ;;
  *) die "unknown target '$TARGET' (use railway or cloudrun)" ;;
esac
