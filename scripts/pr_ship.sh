#!/usr/bin/env zsh
set -euo pipefail

BRANCH="${1:-docs/update-$(date +%Y%m%d-%H%M)}"
MSG="${2:-docs: update project documentation and setup notes}"

git checkout -b "$BRANCH"
git add -A
git commit -m "$MSG"
git push -u origin "$BRANCH"

echo "Now open & merge PR on GitHub for branch: $BRANCH"
