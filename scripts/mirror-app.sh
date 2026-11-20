#!/usr/bin/env bash
# Mirror the Carrier Desk app into app/ so reviewers see its code in this repo.
#
#   ./scripts/mirror-app.sh [path-to-clone]     # default: ../carrier-desk
#
# The app itself lives in its HappyRobot-managed repo (spec §15). This copies only
# the files that clone tracks, never a .env file (.env.example aside: it holds
# placeholders), and removes files the clone no longer tracks.
set -euo pipefail
source "$(dirname "$0")/lib.sh"

CLONE="$(cd "${1:-$ROOT/../carrier-desk}" && pwd)"
DEST="$ROOT/app"
[ -d "$CLONE/.git" ] || die "not a git clone: $CLONE"

rm -rf "$DEST"
mkdir -p "$DEST"
count=0
while IFS= read -r -d '' file; do
  name="$(basename "$file")"
  case "$name" in
    .env.example) ;;
    .env*) continue ;;
  esac
  mkdir -p "$DEST/$(dirname "$file")"
  cp "$CLONE/$file" "$DEST/$file"
  count=$((count + 1))
done < <(git -C "$CLONE" ls-files -z)

source_url="$(git -C "$CLONE" remote get-url origin | sed -E 's#://[^@/]*@#://#')"
commit="$(git -C "$CLONE" rev-parse --short HEAD)"
printf 'Mirror of %s at commit %s (scripts/mirror-app.sh). Edit the app there, not here.\n' \
  "$source_url" "$commit" > "$DEST/MIRROR.txt"
printf 'mirrored %d files from %s @ %s into app/\n' "$count" "$source_url" "$commit"
