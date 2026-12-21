#!/usr/bin/env bash
# Retry transport/server failures without force-pushing or resolving conflicts blindly.
set -euo pipefail

git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
git add schedule_data.json
if git diff --cached --quiet; then
  echo 'Schedule unchanged; nothing to publish.'
  exit 0
fi
git commit -m 'chore: update schedule data [skip ci]'

for attempt in 1 2 3 4 5; do
  echo "Publishing schedule (attempt ${attempt}/5)"
  if git fetch origin main; then
    if ! git rebase origin/main; then
      git rebase --abort || true
      echo '::error::Could not reconcile schedule changes safely; publication stopped.'
      exit 1
    fi
    if git push origin HEAD:main; then
      if [[ "${GITHUB_EVENT_NAME:-}" == schedule && "${GITHUB_REF:-}" == refs/heads/main && -f schedule_data.json ]]; then
        python scripts/notify.py || curl -fsS --max-time 12 -X POST -H "X-Refresh: 1" https://shimakoho.peachychord8.chatgpt.site/api/live -o /dev/null || echo "::warning::Refresh delayed"
      fi
      exit 0
    fi
  fi
  if [ "$attempt" -lt 5 ]; then
    delay=$((5 * 2 ** (attempt - 1)))
    echo "::warning::Publication failed; retrying in ${delay} seconds."
    sleep "$delay"
  fi
done
echo '::error::Schedule publication failed after 5 attempts.'
exit 1
