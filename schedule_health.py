"""Read-only health checks for the published schedule and repository snapshot."""
from hahajima_rules import complete_hahajima_report

import argparse
import json
import re
import subprocess
from datetime import datetime, timedelta, date
from pathlib import Path
from urllib.request import Request, urlopen

from schedule_timing import JST, UPDATE_HOURS, timestamp

PUBLIC_URL = "https://ogasawara-app.github.io/ogamaru-app/schedule_data.json"
STALE_MINUTES = 60
DEPLOY_LAG_MINUTES = 20
TIME_RE = re.compile(r"^(?:[01]?\d|2[0-3]):[0-5]\d$")
BLOG_OK = re.compile(r"ogamaru_blog_feed(?:_http)?: ok \([1-9]\d* items\)")


def valid_date(value):
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def valid_time(value):
    return isinstance(value, str) and bool(TIME_RE.fullmatch(value))


def inspect_snapshot(data, now, prefix="公開"):
    """Return sanitized, stable codes and human-readable explanations."""
    errors, warnings = {}, {}
    def err(code, message):
        errors[prefix + ":" + code] = message
    def warn(code, message):
        warnings[prefix + ":" + code] = message
    if not isinstance(data, dict):
        err("schema", "運航データがJSONオブジェクトではありません。")
        return errors, warnings
    updated = timestamp(data.get("updated_iso"))
    if updated is None:
        err("timestamp", "最終更新日時が不正です。")
    else:
        age = (now - updated).total_seconds() / 60
        if age < -5:
            err("future_timestamp", "最終更新日時が未来になっています。")
        else:
            local = now.astimezone(JST)
            slots = [local.replace(hour=h, minute=0, second=0, microsecond=0) for h in UPDATE_HOURS]
            slots += [slot - timedelta(days=1) for slot in slots]
            due = max(slot for slot in slots if slot <= local)
            overdue = max(slot for slot in slots if slot + timedelta(minutes=STALE_MINUTES) <= local)
            # A newly due run must not hide a missed earlier update during its grace period.
            if updated < overdue:
                err("stale", "予定更新時刻から60分以上、更新を確認できません。")
            elif updated < due:
                warn("delayed", "予定された更新を待っています。")
    sources = data.get("source_status")
    rows = data.get("hahajima_live_rows")
    h = data.get("hahajima_status")
    if (data.get("schema_version") != 2 or data.get("notice_schema") not in (1, 2)
            or not isinstance(sources, dict) or not isinstance(rows, list)
            or not isinstance(h, dict)
            or any(not isinstance(data.get(k), list) for k in
                   ("alerts", "unresolved_notices", "cancellations", "persisted_overrides"))):
        err("schema", "運航データの必須項目・形式に異常があります。")
        return errors, warnings
    for key, label in [("ogamaru_next", "おが丸の次回運航"),
                       ("ogamaru_info", "おが丸の公式お知らせ")]:
        if sources.get(key) != "ok":
            err(key, label + "の取得または解析ができません。")
    if not BLOG_OK.fullmatch(str(sources.get("ogamaru_blog_feed", ""))):
        err("blog", "公式ブログの取得または解析ができません。")
    today = now.astimezone(JST).date().isoformat()
    # At night the operator may not yet have issued today's report.
    # Only flag the absence of today's sailing report during daytime.
    daytime = 8 <= now.astimezone(JST).hour < 19
    fresh_today = updated is not None and updated.astimezone(JST).date().isoformat() == today
    is_rest = h.get("status") == "運航なし" and sources.get("hahajima_status") == "ok" and h.get("target_date") == today
    if daytime and fresh_today and not is_rest:
        if sources.get("hahajima_operator") != "ok":
            err("haha_operator", "はは丸の運航会社情報を取得・解析できません。")
        if h.get("status") == "確認不能" or h.get("stale") is True:
            err("haha_unknown", "はは丸の当日運航を確認できません。")
        if h.get("target_date") != today:
            err("haha_date", "はは丸の運航状況が当日分ではありません。")
    if sources.get("hahajima_status") != "ok":
        warn("haha_secondary", "はは丸の補助情報源を確認できません。")
    if "相違あり" in str(h.get("status", "")):
        err("haha_conflict", "はは丸の運航会社と補助情報源が一致しません。")
    seen = set()
    current_rows = []
    for row in rows:
        if not isinstance(row, dict):
            err("row_schema", "はは丸の便データ形式が不正です。")
            continue
        direction = row.get("direction")
        target = row.get("target_date")
        if not valid_date(target) or direction not in ("out", "back"):
            err("row_identity", "はは丸の便の日付・方向が不正です。")
            continue
        key = (target, direction)
        if key in seen:
            err("duplicate_leg", "はは丸の同日・同方向の便が重複しています。")
        seen.add(key)
        departure = row.get("departure")
        cancelled = row.get("cancelled")
        alert = row.get("is_alert")
        if type(cancelled) is not bool or type(alert) is not bool:
            err("row_flags", "はは丸の運航フラグが不正です。")
        if departure is not None and not valid_time(departure):
            err("bad_time", "はは丸の出発時刻が不正です。")
        if cancelled is True and (departure is not None or alert is not True):
            err("cancel_conflict", "はは丸の欠航と時刻・変更情報が矛盾しています。")
        scheduled_rest = row.get("scheduled_rest") is True
        if scheduled_rest and (departure is not None or cancelled is True or alert is True):
            err("rest_conflict", "はは丸の運休日と時刻・変更情報が矛盾しています。")
        if not departure and cancelled is not True and alert is not True and not scheduled_rest:
            err("missing_time", "通常運航のはは丸に出発時刻がありません。")
        if "同時刻の複数便・異なる情報" in str(row.get("remarks", "")):
            err("ambiguous_leg", "はは丸に同時刻の複数便・相違する情報があります。")
        if target == h.get("target_date"):
            current_rows.append(row)
    if h.get("status") == "通常運航":
        if any(r.get("is_alert") is True for r in current_rows):
            err("summary_conflict", "通常運航の要約と変更便データが矛盾しています。")
        if not complete_hahajima_report(current_rows, h.get("target_date")):
            err("incomplete_normal", "通常運航と表示するための予定便の報告が揃っていません。")
    if h.get("is_alert") == "false" and any(r.get("is_alert") is True for r in current_rows):
        err("summary_alert", "はは丸の要約で変更情報が欠落しています。")
    for key in ("persisted_overrides", "cancellations", "alerts", "unresolved_notices"):
        for item in data[key]:
            if not isinstance(item, dict):
                err("item_schema", "変更情報のデータ形式が不正です。")
                continue
            if key in ("persisted_overrides", "cancellations"):
                if not valid_date(item.get("target_date")) or item.get("type") not in ("arr", "dep"):
                    err("oga_event", "おが丸の変更・欠航対象の日付または種別が不正です。")
                if key == "persisted_overrides" and not valid_time(item.get("new_time")):
                    err("oga_time", "おが丸の変更時刻が不正です。")
    override = data.get("parsed_override")
    if override is not None and (not isinstance(override, dict) or not valid_date(override.get("target_date"))
                                 or override.get("type") not in ("arr", "dep") or not valid_time(override.get("new_time"))):
        err("parsed_override", "おが丸の解析済み変更時刻が不正です。")
    return errors, warnings


def pending_publication_since(public, repository):
    """Find the first unpublished data commit, not the gap between two snapshots.

    Walk through data revisions so frequent new updates cannot reset the clock.
    Missing/shallow history is inconclusive, never proof of a deployment failure.
    """
    p = timestamp(public.get("updated_iso")) if isinstance(public, dict) else None
    r = timestamp(repository.get("updated_iso")) if isinstance(repository, dict) else None
    if not p or not r or r <= p:
        return None
    try:
        history = subprocess.check_output(
            ["git", "log", "-200", "--format=%H %cI", "--", "schedule_data.json"],
            text=True, timeout=15).splitlines()
        pending = None
        for line in history:
            sha, committed = line.split(" ", 1)
            snapshot = json.loads(subprocess.check_output(
                ["git", "show", sha + ":schedule_data.json"], text=True, timeout=10))
            updated = timestamp(snapshot.get("updated_iso"))
            when = timestamp(committed)
            if not updated or not when:
                return None
            if updated <= p:
                return pending
            pending = min(pending, when) if pending else when
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return None


def inspect_pair(public, repository, now, pending_since=None):
    errors, warnings = {}, {}
    for snapshot, prefix in [(public, "公開"), (repository, "リポジトリ")]:
        e, w = inspect_snapshot(snapshot, now, prefix)
        errors.update(e)
        warnings.update(w)
    if isinstance(public, dict) and isinstance(repository, dict):
        p = timestamp(public.get("updated_iso"))
        r = timestamp(repository.get("updated_iso"))
        if p and r and r > p:
            if pending_since and (now-pending_since).total_seconds()/60 > DEPLOY_LAG_MINUTES:
                errors["公開:deploy_lag"] = "未公開の運航データが保存されてから20分以上、公開への反映を確認できません。"
            elif pending_since:
                # A just-repaired acquisition needs time to reach Pages. Keep
                # the incident open, but do not create a new stale alarm here.
                if "リポジトリ:stale" not in errors and "公開:stale" in errors:
                    errors.pop("公開:stale")
                warnings["公開:deploy_pending"] = "運航データは公開反映待ちです（保存から20分以内）。"
            else:
                warnings["公開:deploy_unverified"] = "公開版と保存データに差がありますが、公開待ちの開始時刻を確認できません。"
        if p and r and p == r and public.get("fingerprint") != repository.get("fingerprint"):
            errors["公開:fingerprint"] = "同じ更新日時の公開データと保存データが一致しません。"
    return {"errors": errors, "warnings": warnings, "checked_at": now.astimezone(JST).isoformat()}


def fetch_public():
    # Cache-busting prevents CDN or HTTP caches from masking stalled deployment.
    request = Request(PUBLIC_URL + "?health=" + str(int(datetime.now(JST).timestamp())),
                      headers={"Cache-Control": "no-cache", "User-Agent": "Ogacale-health-monitor/1.0"})
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="health_report.json")
    args = parser.parse_args()
    now = datetime.now(JST)
    try:
        public = fetch_public()
        public_failure = False
    except Exception:
        public, public_failure = None, True
    try:
        repository = json.loads(Path("schedule_data.json").read_text(encoding="utf-8"))
    except Exception:
        repository = None
    report = inspect_pair(public, repository, now, pending_publication_since(public, repository))
    if public_failure:
        report["errors"].pop("公開:schema", None)
        report["errors"]["公開:fetch"] = "公開サイトの運航JSONを取得・解析できません。"
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
