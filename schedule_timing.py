"""Four daily slots per ship. Shared wake-ups, independent acquisition clocks."""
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
HAHA_MORNING = range(420, 691, 15)
HAHA_AFTERNOON = range(750, 931, 15)
SHIPS = ("oga", "haha")
RETRY_HOUR = 8


def timestamp(value):
    try:
        result = datetime.fromisoformat(value)
        return result if result.tzinfo is not None else None
    except (TypeError, ValueError):
        return None


def daytime(snapshot, ship="oga"):
    haha = ship == "haha"
    morning, afternoon = (HAHA_MORNING, HAHA_AFTERNOON) if haha else (MORNING, AFTERNOON)
    pair = snapshot.get("check_minutes") if isinstance(snapshot, dict) else None
    if haha and isinstance(snapshot, dict):
        pair = snapshot.get("haha_check_minutes", pair)
    if (isinstance(pair, list) and len(pair) == 2 and all(type(x) is int for x in pair)
            and pair[0] in morning and pair[1] in afternoon and pair[1]-pair[0] <= 330):
        return tuple(pair)
    return DEFAULT_DAYTIME


def gates(snapshot, ship="oga"):
    return (360, *daytime(snapshot, ship), 1080)


def checked_at(snapshot, ship):
    # Before the split both ships were always read together.
    return timestamp(snapshot.get(ship + "_checked_iso", snapshot.get("updated_iso")))


def latest_slot(now, snapshot=None, ship="oga"):
    local = now.astimezone(JST)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    minute = local.hour * 60 + local.minute
    last = max((m for m in gates(snapshot, ship) if m <= minute), default=1080-1440)
    return midnight + timedelta(minutes=last)


def morning_window(snapshot, when, ship="oga"):
    t = when.astimezone(JST)
    return 360 <= t.hour*60+t.minute < daytime(snapshot, ship)[0]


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


def retry_ships(snapshot, now):
    if snapshot.get("morning_retry") is True:
        return set()
    day = now.astimezone(JST).date()
    errors = acquisition_errors(snapshot, day.isoformat())
    failed = {"haha" if key.startswith("haha") else "oga" for key in errors}
    return {ship for ship in failed if (stamp := checked_at(snapshot, ship))
            and stamp.astimezone(JST).date() == day and morning_window(snapshot, stamp, ship)}


def waiting_for_retry(snapshot, now):
    return bool(retry_ships(snapshot, now))


def morning_retry_due(snapshot, now):
    return (now.astimezone(JST).hour >= RETRY_HOUR and
            any(morning_window(snapshot, now, ship) for ship in retry_ships(snapshot, now)))


def due_ships(snapshot, now):
    if not isinstance(snapshot, dict):
        raise ValueError('Schedule snapshot must be an object')
    due = set()
    for ship in SHIPS:
        updated = checked_at(snapshot, ship)
        if updated and updated > now + timedelta(minutes=5):
            raise ValueError('Schedule acquisition timestamp is in the future')
        if updated is None or updated < latest_slot(now, snapshot, ship):
            due.add(ship)
    if now.astimezone(JST).hour >= RETRY_HOUR:
        due.update(retry_ships(snapshot, now))
    return due


def update_needed(snapshot, now):
    return bool(due_ships(snapshot, now))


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
