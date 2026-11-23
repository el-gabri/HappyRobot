#!/usr/bin/env bash
# Shared helpers for the scripts in this folder.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Load KEY=VALUE lines from .env literally (no shell evaluation, spaces kept),
# without overriding variables already set in the environment.
load_env() {
  local file="${1:-$ROOT/.env}" line key value
  [ -f "$file" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    case "$line" in ''|'#'*) continue ;; esac
    key="${line%%=*}"
    value="${line#*=}"
    key="$(printf '%s' "$key" | tr -d '[:space:]')"
    [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    value="${value%\"}"; value="${value#\"}"; value="${value%\'}"; value="${value#\'}"
    if [ -z "${!key+x}" ]; then export "$key=$value"; fi
  done < "$file"
}

die() { printf 'error: %s\n' "$*" >&2; exit 1; }

first_csv() { printf '%s' "${1%%,*}" | tr -d '[:space:]'; }
