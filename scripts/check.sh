#!/usr/bin/env bash
# Read-only checks; never fetch or publish schedule data.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
cd "$(dirname "${BASH_SOURCE[0]}")/.."
mode="${1:-all}"
case "$mode" in
  frontend|backend|browser|full|all) ;;
  *) echo 'Usage: bash scripts/check.sh [frontend|backend|browser|full|all]' >&2; exit 2 ;;
esac
if [[ "$mode" == frontend || "$mode" == all || "$mode" == full ]]; then
  node test_frontend.cjs
  node test_source_minimization.cjs
  node test_resilience.cjs
  node --check sw.js
fi
if [[ "$mode" == backend || "$mode" == all || "$mode" == full ]]; then
  python ogamaru_updater.py --test
  python -m unittest test_regressions.py test_push_schedule.py test_schedule_health.py test_schedule_timing.py test_adaptive_watch.py test_maintenance.py test_source_minimization.py
fi

if [[ "$mode" == all || "$mode" == full ]]; then
  node test_monitor.cjs
fi

if [[ "$mode" == browser || "$mode" == full ]]; then
  python scripts/check_browser.py
fi
