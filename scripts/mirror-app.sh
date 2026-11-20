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

# Export the committed tree (not the working copy), so the mirror is exactly the commit
# named in MIRROR.txt and keeps the repo's own line endings.
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
git -C "$CLONE" -c core.autocrlf=false archive --format=tar HEAD | tar -x -C "$tmp"
find "$tmp" -name '.env*' ! -name '.env.example' -exec rm -rf {} +

rm -rf "$DEST"
mkdir -p "$DEST"
cp -a "$tmp/." "$DEST/"
count="$(find "$DEST" -type f | wc -l | tr -d ' ')"

source_url="$(git -C "$CLONE" remote get-url origin | sed -E 's#://[^@/]*@#://#')"
commit="$(git -C "$CLONE" rev-parse --short HEAD)"
printf 'Mirror of %s at commit %s (scripts/mirror-app.sh). Edit the app there, not here.\n' \
  "$source_url" "$commit" > "$DEST/MIRROR.txt"
printf 'mirrored %d files from %s @ %s into app/\n' "$count" "$source_url" "$commit"
