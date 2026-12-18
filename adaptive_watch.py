"""Low-traffic scheduling for the single next-sailing notice (Japan time)."""
import hashlib
import json
import os
import re
import unicodedata
from http.client import HTTPException
from datetime import datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

from schedule_timing import JST, UPDATE_HOURS, update_needed, timestamp, waiting_for_retry

JMA = "https://www.jma.go.jp/bosai/forecast/data/"
DAY_START, DAY_END = 6, 21
PENDING = re.compile(
    r"未定|検討中|調整中|決まり次第|協議中|見合わせ|判断予定|判断しま|判断いた|判断する|可否を|変更.{0,10}(?:可能性|場合|おそれ)"
    r"|(?:欠航|繰り?上げ|遅延|運休).{0,8}(?:可能性|場合|おそれ)|条件付|変更を検討")
DECISION = re.compile(
    r"(?:(?:(?P<year>\d{4})年)?(?P<month>\d{1,2})[月/])?(?P<day>\d{1,2})(?:日|(?=\())(?:\(.{1,3}?\))?"
    r"|(?P<slash>\d{1,2}/\d{1,2})(?!\d)|明後日|あさって|明日|あす|本日|今日")
CLOCK = re.compile(r"(?<!\d)(午前|午後)?(\d{1,2})(?:時(?:(\d{1,2})分|半)?|:(\d{2}))(?!\d)")
ACTION = r"(?:判断|決定|発表|お知らせ|ご案内|更新|公表|決め|決ま)"


def compact(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))


def digest(summary):
    return hashlib.sha256(compact(summary).encode()).hexdigest()


def decision_clock(before, after):
    if re.match(r"(?:出港|発(?!表)|着|入港|便)", after):
        return False
    return bool(re.match(r"(?:頃|ごろ|過ぎ|以降|まで|前後|を目[安途])?(?:に|の|を|改めて|再度|最終|運航の可否を|予定|、)*" + ACTION, after)
                or re.search(ACTION + r"(?:時刻|日時|予定|は|を|:|、|本日|明日){1,6}$", before))


def has_decision(text):
    text = compact(text)
    return any(decision_clock(text[:m.start()], text[m.end():]) for m in CLOCK.finditer(text))


def decision_at(text, now):
    """Accept a decision clock, never a sailing time or an unrelated article date."""
    candidates = []
    for raw in re.split(r"[。\n!]", text):
        clause = compact(raw)
        for m in CLOCK.finditer(clause):
            before, after = clause[:m.start()], clause[m.end():]
            if not decision_clock(before, after):
                continue
            ampm, hour, minute, colon = m.groups()
            hour = int(hour)
            if ampm:
                if not 1 <= hour <= 12:
                    continue
                hour = hour % 12 + (12 if ampm == "午後" else 0)
            try:
                target = now.replace(hour=hour, minute=int(minute or colon or (30 if m[0].endswith("半") else 0)),
                                     second=0, microsecond=0)
                dates = list(DECISION.finditer(before))
                if dates and re.fullmatch(r"(?:の|、|に|\(.{1,3}\))*", before[dates[-1].end():]):
                    day = dates[-1]
                    if day["slash"]:
                        month, number = map(int, day["slash"].split("/"))
                        target = target.replace(year=now.year + (now.month == 12 and month == 1),
                                                month=month, day=number)
                    elif day["day"]:
                        month = int(day["month"] or now.month)
                        year = int(day["year"] or (now.year + (now.month == 12 and month == 1)))
                        target = target.replace(year=year, month=month, day=int(day["day"]))
                    elif day[0] in ("明日", "あす"):
                        target += timedelta(days=1)
                    elif day[0] in ("明後日", "あさって"):
                        target += timedelta(days=2)
                if now < target <= now + timedelta(days=3):
                    candidates.append(target)
            except ValueError:
                continue
    return min(candidates, default=None)


def departures():
    html = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
    block = re.search(r"const BASE_VOYAGES = \[(.*?)\n    \];", html, re.S)
    if not block:
        return set()
    return set(re.findall(r"(?:tokyoDep|chichiDep): '(\d{4}-\d{2}-\d{2})'", block[1]))


def near_departure(snapshot, now):
    days = {(now.date() + timedelta(days=i)).isoformat() for i in (1, 2)}
    view = snapshot.get("confirmed_view") or snapshot
    planned = departures()
    for row in view.get("persisted_overrides", []):
        if row.get("type") == "dep":
            planned.discard(row.get("original_date"))
            planned.add(row.get("target_date"))
    for row in view.get("cancellations", []):
        if row.get("type") == "dep":
            planned.discard(row.get("target_date"))
    return bool(days & planned)


def fresh(report, now):
    issued = timestamp(report.get("reportDatetime"))
    return issued and -timedelta(minutes=5) <= now - issued <= timedelta(hours=18)


def rough_seas(reports, now):
    """Use only the Izu and Ogasawara island forecasts, never change a sailing."""
    seen = False
    for report in reports:
        if not fresh(report, now):
            continue
        for series in report["timeSeries"]:
            for area in series["areas"]:
                if area["area"]["code"] not in ("130020", "130030", "130040"):
                    continue
                for i, date in enumerate(series["timeDefines"]):
                    start = timestamp(date)
                    if not start or not 0 <= (start.astimezone(JST).date() - now.date()).days <= 2:
                        continue
                    for key in ("waves", "winds", "weathers"):
                        entries = area.get(key, [])
                        if i >= len(entries):
                            continue
                        value = compact(entries[i])
                        if re.search(r"台風|非常に強|猛烈|暴風|大しけ", value):
                            return True
                        if key == "waves":
                            heights = re.findall(r"([0-9]+(?:\.[0-9]+)?)メートル", value)
                            seen |= bool(heights)
                            if any(float(h) >= 4 for h in heights):
                                return True
    return False if seen else None


def typhoon(report, now):
    if not fresh(report, now):
        return None
    return any("台風" in line and re.search(r"小笠原|伊豆諸島|関東の南|日本の南|東京地方", line)
               for line in re.split(r"[。\n]", report["text"]))


def weather(state, now, agent):
    for kind, parse in (("forecast", rough_seas), ("overview_forecast", typhoon)):
        try:
            req = Request(JMA + kind + "/130000.json", headers={"User-Agent": agent})
            with urlopen(req, timeout=6) as resp:
                signal = parse(json.loads(resp.read(500000)), now)
            if signal is not None:
                state[kind] = (now + timedelta(hours=12)).isoformat() if signal else None
        except (OSError, HTTPException, ValueError, TypeError, KeyError, AttributeError, OverflowError):
            # Keep previous signal up to its expiry. Weather is not a ferry source.
            print(f"JMA {kind} unavailable; use other triggers")


def plan(snapshot, state, now):
    if update_needed(snapshot, now):
        return "regular"
    # Do not consume or reset the single 8 o'clock retry, or issue an early alarm.
    if waiting_for_retry(snapshot, now):
        return None
    updated = timestamp(snapshot.get("updated_iso"))
    checked = timestamp(state.get("checked"))
    last = max(updated, checked) if checked and checked <= now else updated
    bulletin = timestamp(state.get("bulletin"))
    if bulletin and bulletin != timestamp(state.get("bulletin_checked")) and updated < bulletin <= now and now-bulletin < timedelta(hours=12):
        return "bulletin"
    decision = timestamp(state.get("decision"))
    if decision and last < decision <= now:
        return "decision"
    def active(key):
        end = timestamp(state.get(key))
        return end is not None and now < end
    # The regular slots and the explicit decision above always take priority.
    # Only a short follow-up window deserves half-hourly polling.
    follow = decision and decision <= now < decision + timedelta(hours=2)
    minute = now.hour * 60 + now.minute
    if follow:
        interval = 30
    elif not DAY_START <= now.hour < DAY_END:
        return None
    elif active("pending") and (not decision or decision <= now):
        interval = 60
    else:
        # Most timed notices cluster near noon. Save the morning check for
        # bad weather, when even a same-day cancellation is possible.
        if active("forecast") or active("overview_forecast"):
            slots = [h * 60 for h in (8, 11, 12, 13)]
        elif near_departure(snapshot, now):
            slots = [12 * 60]
        else:
            slots = []
        extra = timestamp(state.get("extra_until"))
        if extra and now < extra:
            slots.append(extra.hour * 60 + extra.minute)
        # Permit scheduler jitter, but do not chase expired or duplicate slots.
        due = max((t for t in slots if 0 <= minute - t < 60), default=None)
        if due is None:
            return None
        slot = now.replace(hour=due // 60, minute=due % 60, second=0, microsecond=0)
        if last < slot and now - last >= timedelta(minutes=30):
            return "probe"
        return None
    slot = now.replace(minute=now.minute - now.minute % interval, second=0, microsecond=0)
    if last < slot and now - last >= timedelta(minutes=interval * .75):
        return "probe"
    return None


def learn_delay(state, now, notices, dates):
    """One temporary daily slot, based only on a newly observed, dated change."""
    times = []
    for n in notices:
        if not dates.intersection(n.get("target_dates") or []):
            continue
        text = compact((n.get("title") or "") + "。" + (n.get("body") or ""))
        if (not re.search(r"おがさわら丸|おが丸", text)
                or not re.search(r"欠航|運休|早発|延発|変更|繰り?上げ|繰り?下げ|遅延", text)
                or PENDING.search(text)):
            continue
        posted = timestamp(n.get("posted_iso"))
        if posted:
            times.append(posted.astimezone(JST))
    if not times:
        return
    published = max(times)  # conservative if multiple sources disagree
    lag = now - published
    if not timedelta(hours=1) <= lag < timedelta(hours=24):
        return
    if DAY_START <= published.hour < DAY_END:
        # Round up to the next 15-minute bucket. The runner wakes at :07/:22/...
        at = published.replace(second=0, microsecond=0)
        at += timedelta(minutes=(-at.minute) % 15)
        if at.hour < DAY_END and not (at.hour in UPDATE_HOURS and at.minute < 30):
            state["extra_until"] = (at + timedelta(days=31)).isoformat()


def observe(state, now, summary, notices, confirmed_change=False):
    """Persist only timing, a comparison digest and expiry times, never prose."""
    hints = [summary] + [(n.get("title") or "") + "。" + (n.get("body") or "")
                         for n in notices if n.get("published_date") in {
                             now.date().isoformat(), (now.date()-timedelta(days=1)).isoformat()}
                         and re.search(r"おがさわら丸|おが丸|父島出港", n.get("title") or "")]
    if confirmed_change:
        hints = [summary]  # An older, tentative article must not restart the watch.
    state["digest"] = digest(summary)
    key = digest("。".join(hints))
    if state.get("hint") == key:
        return  # A relative date such as 明日 must not slide to the next day.
    state["hint"] = key
    decision = decision_at("。".join(hints), now)
    state["decision"] = decision.isoformat() if decision else None
    pending = decision or any(PENDING.search(compact(s)) for s in hints)
    state["pending"] = (now + timedelta(hours=24)).isoformat() if pending else None


def read_state(path):
    try:
        data = json.loads(path.read_text())
        if isinstance(data, dict) and all(isinstance(v, (str, type(None))) for v in data.values()):
            return data
    except (OSError, ValueError):
        pass
    return {}


def relay_stamp(now):
    # One anonymous read from the shared cache. Never accept times or URLs
    # from a bulletin as instructions to change the schedule.
    try:
        url = "https://ogacale-analytics.ogasawara-app.workers.dev/sailing"
        with urlopen(Request(url,headers={"User-Agent":"OgaCalendar/1.0"}),timeout=4) as response:
            item = json.loads(response.read(2048)).get("notice")
        if isinstance(item,dict) and isinstance(item.get("published"),int):
            stamp = datetime.fromtimestamp(item["published"]/1000, JST)
            if now-timedelta(hours=12) < stamp <= now:
                return stamp.isoformat()
    except (OSError, HTTPException, ValueError, OverflowError, AttributeError):
        pass
    return None


if __name__ == "__main__":
    snapshot = json.loads(Path("schedule_data.json").read_text())
    path = Path(os.environ["WATCH_STATE"])
    state = read_state(path)
    now = datetime.now(JST)
    if not update_needed(snapshot, now) and not waiting_for_retry(snapshot, now):
        stamp = relay_stamp(now)
        if stamp and timestamp(snapshot.get("updated_iso")) and timestamp(stamp) > timestamp(snapshot["updated_iso"]):
            state["bulletin"] = stamp
            path.write_text(json.dumps(state))
    reason = plan(snapshot, state, now)
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print("needed=" + str(bool(reason)).lower(), file=out)
    print("Check:", reason or "skip")
