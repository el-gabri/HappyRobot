#!/usr/bin/env bash
# Look for every secret value from .env in the repository: the tracked files, all git history, and the
# deliverables' PDFs (raw bytes and extracted text). Only key names are ever printed, never values.
#   ./scripts/scan-secrets.sh
#   ENV_FILE=<file> ./scripts/scan-secrets.sh
# A hit prints "HIT <KEY> in <place>" and the script exits 1. Otherwise it prints "clean: <n> values checked".
# Values shorter than 12 characters, and the keys below that hold public settings, are not checked.
set -uo pipefail
source "$(dirname "$0")/lib.sh"

ENV_FILE="${ENV_FILE:-$ROOT/.env}"
[ -f "$ENV_FILE" ] || die "no env file at $ENV_FILE"
PUBLIC_KEYS=" TMS_HOST TMS_PORT HAPPYROBOT_API_BASE TWIN_ENVIRONMENT OTP_CHANNELS LOG_LEVEL SENIOR_REP_ROSTER CARRIER_API_URL OTP_SENDER_HOOK_URL "
MIN_LENGTH=12

# Patterns live in files in a private directory, one per key, so no value ever reaches a command line.
umask 077
work="$(mktemp -d)"
chmod 700 "$work"
trap 'rm -rf "$work"' EXIT
mkdir "$work/keys"

trim() { sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//'; }

count=0
while IFS= read -r line || [ -n "$line" ]; do
  line="${line%$'\r'}"
  case "$line" in ''|'#'*) continue ;; esac
  key="$(printf '%s' "${line%%=*}" | tr -d '[:space:]')"
  [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
  case "$PUBLIC_KEYS" in *" $key "*) continue ;; esac
  value="${line#*=}"
  value="${value%\"}"; value="${value#\"}"; value="${value%\'}"; value="${value#\'}"
  IFS=',' read -r -a parts <<< "$value"
  for part in "${parts[@]}"; do
    part="$(printf '%s' "$part" | trim)"
    [ "${#part}" -ge "$MIN_LENGTH" ] || continue
    printf '%s\n' "$part" >> "$work/keys/$key"
    count=$((count + 1))
  done
done < "$ENV_FILE"

cd "$ROOT" || die "can't enter $ROOT"
git log -p --all --no-color --no-ext-diff > "$work/history" 2>/dev/null || die "can't read the git history"

# Text of each PDF with line breaks removed, so a value the layout wrapped still matches.
pdf_text() {
  uv run --quiet --with pypdf python -c \
    'import sys; from pypdf import PdfReader; print("".join((p.extract_text() or "").replace("\n", "") for p in PdfReader(sys.argv[1]).pages))' \
    "$1"
}
pdfs=()
for pdf in docs/deliverables/*.pdf; do
  [ -e "$pdf" ] || continue
  command -v uv > /dev/null || die "uv is needed to read the text of $pdf"
  name="$(basename "$pdf")"
  pdf_text "$pdf" > "$work/$name.txt" || die "can't read the text of $pdf"
  pdfs+=("$pdf")
done

hits=0
report() { printf 'HIT %s in %s\n' "$1" "$2"; hits=$((hits + 1)); }

for patterns in "$work"/keys/*; do
  [ -e "$patterns" ] || continue
  key="$(basename "$patterns")"
  while IFS= read -r path; do
    report "$key" "$path"
  done < <(git grep -F -l -I -f "$patterns" -- . 2>/dev/null)
  if grep -q -F -f "$patterns" "$work/history"; then report "$key" "git history"; fi
  for pdf in "${pdfs[@]}"; do
    if grep -q -a -F -f "$patterns" "$pdf" || grep -q -F -f "$patterns" "$work/$(basename "$pdf").txt"; then
      report "$key" "$pdf"
    fi
  done
done

[ "$hits" -eq 0 ] || exit 1
printf 'clean: %d values checked\n' "$count"
