"""Four daily fetch slots and one conditional morning retry."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
# Minute gates precede the existing :07/:22/:37/:52 runner by seven minutes.
# Daytime slots are published once for all readers, including the monitor.
DEFAULT_DAYTIME = (675, 840)  # 11:15, 14:00 JST
MORNING = range(570, 691, 15)
AFTERNOON = range(810, 931, 15)
RETRY_HOUR = 8


def timestamp(value):
    try:
        result = datetime.fromisoformat(value)
        return result if result.tzinfo is not None else None
    except (TypeError, ValueError):
        return None


def daytime(snapshot):
    pair = snapshot.get("check_minutes") if isinstance(snapshot, dict) else None
    if (isinstance(pair, list) and len(pair) == 2 and all(type(x) is int for x in pair)
            and pair[0] in MORNING and pair[1] in AFTERNOON and pair[1]-pair[0] <= 330):
        return tuple(pair)
    return DEFAULT_DAYTIME


def gates(snapshot):
    return (360, *daytime(snapshot), 1080)


def latest_slot(now, snapshot=None):
    local = now.astimezone(JST)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    minute = local.hour * 60 + local.minute
    last = max((m for m in gates(snapshot) if m <= minute), default=1080-1440)
    return midnight + timedelta(minutes=last)


def morning_window(snapshot, when):
    t = when.astimezone(JST)
    return 360 <= t.hour*60+t.minute < daytime(snapshot)[0]


def acquisition_errors(data, today, check_haha=True):
    """Shared by the fetch gate and monitor. Never use the fallback display data."""
    sources = data.get("source_status")
    h = data.get("hahajima_status")
    errors = {}
    if not isinstance(sources, dict) or not isinstance(h, dict):
        return errors  # Structural errors are handled separately by the monitor.
    for key, label in [("ogamaru_next", "おが丸の次回運航"),
                       ("ogamaru_info", "おが丸の公式お知らせ")]:
        if sources.get(key) != "ok":
            errors[key] = label + "の取得または解析ができません。"
    is_rest = (h.get("status") == "運航なし" and sources.get("hahajima_status") == "ok"
               and h.get("target_date") == today)
    if check_haha and not is_rest:
        if sources.get("hahajima_operator") != "ok":
            errors["haha_operator"] = "はは丸の運航会社情報を取得・解析できません。"
        if h.get("status") == "確認不能" or h.get("stale") is True:
            errors["haha_unknown"] = "はは丸の当日運航を確認できません。"
        if h.get("target_date") != today:
            errors["haha_date"] = "はは丸の運航状況が当日分ではありません。"
    return errors


def waiting_for_retry(snapshot, now):
    """Only today's first failed morning observation is allowed to wait."""
    updated = timestamp(snapshot.get("updated_iso"))
    if not updated or snapshot.get("morning_retry") is True:
        return False
    local = updated.astimezone(JST)
    return (local.date() == now.astimezone(JST).date() and morning_window(snapshot, local)
            and bool(acquisition_errors(snapshot, local.date().isoformat())))


def morning_retry_due(snapshot, now):
    # The learned morning slot takes over if the retry never ran.
    return (RETRY_HOUR <= now.astimezone(JST).hour and morning_window(snapshot, now)
            and waiting_for_retry(snapshot, now))


def update_needed(snapshot, now):
    # Use the acquisition timestamp, never the possibly older confirmed-view time.
    if not isinstance(snapshot, dict):
        raise ValueError('Schedule snapshot must be an object')
    updated = timestamp(snapshot.get('updated_iso'))
    if updated and updated > now + timedelta(minutes=5):
        raise ValueError('Schedule acquisition timestamp is in the future')
    if updated is None or updated < latest_slot(now, snapshot):
        return True
    return morning_retry_due(snapshot, now)


def main():
    # Invalid JSON must not overwrite the last confirmed information.
    snapshot = json.loads(Path('schedule_data.json').read_text(encoding='utf-8'))
    now = datetime.now(JST)
    needed = update_needed(snapshot, now)
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
        output.write('needed=' + str(needed).lower() + '\n')
    print(f'Slot {latest_slot(now, snapshot).isoformat()}: ' + ('fetch required' if needed else 'already fetched; skip'))


if __name__ == '__main__':
    main()
