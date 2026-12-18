"""Four daily fetch slots and one conditional morning retry."""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
UPDATE_HOURS = (6, 10, 14, 18)
RETRY_HOUR = 8
BLOG_OK = re.compile(r"ogamaru_blog_feed(?:_http)?: ok \([1-9]\d* items\)")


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
    if not BLOG_OK.fullmatch(str(sources.get("ogamaru_blog_feed", ""))):
        errors["blog"] = "公式ブログの取得または解析ができません。"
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
    return (local.date() == now.astimezone(JST).date() and 6 <= local.hour < 10
            and bool(acquisition_errors(snapshot, local.date().isoformat())))


def morning_retry_due(snapshot, now):
    # At 10:00 the regular acquisition takes over, even if no earlier wake-up ran.
    return RETRY_HOUR <= now.astimezone(JST).hour < 10 and waiting_for_retry(snapshot, now)


def update_needed(snapshot, now):
    # Use the acquisition timestamp, never the possibly older confirmed-view time.
    if not isinstance(snapshot, dict):
        raise ValueError('Schedule snapshot must be an object')
    updated = timestamp(snapshot.get('updated_iso'))
    if updated and updated > now + timedelta(minutes=5):
        raise ValueError('Schedule acquisition timestamp is in the future')
    if updated is None or updated < latest_slot(now):
        return True
    return morning_retry_due(snapshot, now)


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
