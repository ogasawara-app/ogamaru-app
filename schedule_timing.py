"""Four daily fetch slots, independent of delayed GitHub schedule wake-ups."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
UPDATE_HOURS = (6, 10, 14, 18)


def timestamp(value):
    try:
        result = datetime.fromisoformat(value)
        return result if result.tzinfo is not None else None
    except (TypeError, ValueError):
        return None


def latest_slot(now):
    local = now.astimezone(JST)
    slots = [local.replace(hour=h, minute=0, second=0, microsecond=0) for h in UPDATE_HOURS]
    slots += [slot - timedelta(days=1) for slot in slots]
    return max(slot for slot in slots if slot <= local)


def update_needed(snapshot, now):
    # Use the acquisition timestamp, never the possibly older confirmed-view time.
    if not isinstance(snapshot, dict):
        raise ValueError('Schedule snapshot must be an object')
    updated = timestamp(snapshot.get('updated_iso'))
    if updated and updated > now + timedelta(minutes=5):
        raise ValueError('Schedule acquisition timestamp is in the future')
    return updated is None or updated < latest_slot(now)


def main():
    # Invalid JSON must not overwrite the last confirmed information.
    snapshot = json.loads(Path('schedule_data.json').read_text(encoding='utf-8'))
    now = datetime.now(JST)
    needed = update_needed(snapshot, now)
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
        output.write('needed=' + str(needed).lower() + '\n')
    print(f'Slot {latest_slot(now).isoformat()}: ' + ('fetch required' if needed else 'already fetched; skip'))


if __name__ == '__main__':
    main()
