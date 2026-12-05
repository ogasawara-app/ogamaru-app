#!/usr/bin/env bash
# Read-only checks; never fetch or publish schedule data.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
mode="${1:-all}"
case "$mode" in
  frontend|backend|all) ;;
  *) echo 'Usage: bash scripts/check.sh [frontend|backend|all]' >&2; exit 2 ;;
esac
if [[ "$mode" == frontend || "$mode" == all ]]; then
  node test_frontend.cjs
  node test_resilience.cjs
  node --check sw.js
fi
if [[ "$mode" == backend || "$mode" == all ]]; then
  python ogamaru_updater.py --test
  python -m unittest test_regressions.py test_push_schedule.py test_schedule_health.py
fi
