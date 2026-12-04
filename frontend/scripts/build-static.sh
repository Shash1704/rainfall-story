#!/bin/sh
# Static snapshot for GitHub Pages: frontend/out/ (pages + pre-saved API responses).
# Needs the API running on :8000. Usage: sh scripts/build-static.sh [/base-path]
set -eu
cd "$(dirname "$0")/.."
BASE="${1:-/rainfall-story}"
# `instant` route config needs cacheComponents, which static export does not support:
# strip it for this build only and restore the files afterwards.
FILES=$(grep -rl "export const instant" src || true)
for f in $FILES; do cp "$f" "$f.bak"; sed -i.tmp '/export const instant/d' "$f"; rm -f "$f.tmp"; done
restore() { for f in $FILES; do mv "$f.bak" "$f"; done; }
trap restore EXIT
rm -rf out
NEXT_PUBLIC_STATIC=1 NEXT_PUBLIC_BASE_PATH="$BASE" pnpm build
# with distDir set, the export lands in .next-static/ (kept apart from the live server's .next/)
cp -R .next-static/ out/
../backend/.venv/bin/python ../backend/bin/snapshot.py out
touch out/.nojekyll
