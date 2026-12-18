"""Low-traffic scheduling for the single next-sailing notice (Japan time)."""
import hashlib
import json
import os
import re
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

from schedule_timing import (AFTERNOON, JST, MORNING, daytime, gates, timestamp,
                             update_needed, waiting_for_retry)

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


# Aggregate distribution for 15 timed notices. Keys are the first possible
# scheduler wake after publication (JST minutes). No dates or article text.
SEED = {487:1, 607:1, 637:1, 667:3, 682:1, 712:3, 727:2, 772:1, 847:1, 1057:1}
# Mirror the existing :07/:22/:37/:52 runner; no new wake-ups.
WAKES = range(367, 1087, 15)
MIN_GAIN = 5  # minutes saved per announcement, not per day


def distribution(state):
    counts = state.get("timing") or ""
    if isinstance(counts, str) and len(counts) == 2*len(WAKES) and re.fullmatch(r"[0-9a-f]+", counts):
        values = list(bytes.fromhex(counts))
        if 0 < sum(values) <= 32:
            return values
    return [SEED.get(t, 0) for t in WAKES]


def best_probe(bins, slots):
    """A light check has value only for reports not covered by a regular read."""
    def saved(t):
        before = max(r for r in slots if r < t)
        after = min(r for r in slots if r > t)
        return (after-t) * sum(n for at,n in bins if before < at <= t)
    candidates = [t for t in WAKES if all(abs(t-r) >= 45 for r in slots)]
    return max((saved(t), t) for t in candidates)


def choose_daytime(state, snapshot):
    """Compare the two movable regular checks, with and without a departure probe."""
    current = daytime(snapshot)
    bins = [(t,n) for t,n in zip(WAKES, distribution(state)) if n]
    total = sum(n for _,n in bins)
    def cost(pair):
        slots = (367, pair[0]+7, pair[1]+7, 1087)
        wait = sum(n * (next(r for r in slots if r >= t)-t) for t,n in bins)
        gain, _ = best_probe(bins, slots)
        # Equal weight for the regular and pre-departure timetables.
        return 2*wait - (gain if gain >= MIN_GAIN*total else 0)
    choices = [(a,b) for a in MORNING for b in AFTERNOON if b-a <= 330]
    score, _, pair = min((cost((a,b)), abs(a-current[0])+abs(b-current[1]), (a,b))
                         for a,b in choices)
    return pair if cost(current)-score >= 2*MIN_GAIN*total else current


def daily_minutes(snapshot, state, now):
    # Pin the new pair in the first full snapshot of the operating day. The
    # same pair survives cache eviction and cannot move again mid-day.
    updated = timestamp(snapshot.get("updated_iso"))
    start = now.replace(hour=6, minute=0, second=0, microsecond=0)
    if now >= start and (not updated or updated < start) and state.get("timing"):
        return list(choose_daytime(state, snapshot))
    return list(daytime(snapshot))


def record_check(state, now, reason, minutes):
    state["checked"] = now.isoformat()
    day = now.date().isoformat()
    if state.get("slot_day") != day and now.hour >= 6:
        state["slot_day"] = day
        bins = [(t,n) for t,n in zip(WAKES, distribution(state)) if n]
        slots = tuple(m+7 for m in gates({"check_minutes":minutes}))
        gain, slot = best_probe(bins, slots)
        state["slot"] = str(slot) if gain >= MIN_GAIN*sum(n for _,n in bins) else None
    if reason != "regular":
        state["probe_day"] = day


def plan(snapshot, state, now):
    if update_needed(snapshot, now):
        return "regular"
    day = now.date().isoformat()
    if waiting_for_retry(snapshot, now) or state.get("probe_day") == day:
        return None
    updated = timestamp(snapshot.get("updated_iso"))
    checked = timestamp(state.get("checked"))
    last = max(updated, checked) if checked and checked <= now else updated
    # Reserve the one discretionary read for a known decision. A regular
    # acquisition after the deadline covers the decision without another read.
    decision = timestamp(state.get("decision"))
    if decision and last < decision <= now:
        return "decision"
    if decision and decision.date() == now.date() and now < decision:
        return None
    if not DAY_START <= now.hour < DAY_END or now-last < timedelta(minutes=30):
        return None
    minute = now.hour*60 + now.minute
    if min(abs(minute-(m+7)) for m in gates(snapshot)) < 30:
        return None
    pending = timestamp(state.get("pending"))
    if pending and now < pending and not decision:
        follow = pending - timedelta(hours=23)
        if last < follow <= now < follow+timedelta(hours=1):
            return "probe"
    slot = state.get("slot") if state.get("slot_day") == day else None
    if not slot or not re.fullmatch(r"[0-9]{3,4}", slot) or int(slot) not in WAKES:
        return None
    target = now.replace(hour=0,minute=0,second=0,microsecond=0) + timedelta(minutes=int(slot)-7)
    if last < target <= now < target+timedelta(hours=1) and near_departure(snapshot, now):
        return "probe"
    return None


def learn_delay(state, now, notices, dates):
    """Count each new confirmed incident once. Never add checks for late detection."""
    times = []
    for n in notices:
        if not dates.intersection(n.get("target_dates") or []):
            continue
        text = compact((n.get("title") or "") + "。" + (n.get("body") or ""))
        if (not re.search(r"おがさわら丸|おが丸|ははじま丸|はは丸|父島発|母島発|父島\d{1,2}:\d{2}発", text)
                or not re.search(r"欠航|運休|早発|延発|変更|繰り?上げ|繰り?下げ|遅延", text)
                or PENDING.search(text) or re.search(r"発表予定|変更(?:は)?(?:なし|ありません)", text)):
            continue
        posted = timestamp(n.get("posted_iso"))
        if posted and timedelta(0) <= now-posted < timedelta(hours=24):
            times.append(posted.astimezone(JST))
    if not times:
        return
    published = max(times)  # conservative if multiple sources disagree
    # A single notice may change both ships and later appear on another page.
    if published <= (timestamp(state.get("learned")) or now-timedelta(days=1)):
        return
    state["learned"] = published.isoformat()
    minute = published.hour*60 + published.minute + int(bool(published.second or published.microsecond))
    wake = ((minute+7)//15)*15+7
    if wake not in WAKES:
        return
    counts = distribution(state)
    if sum(counts)>=32:
        counts = [n//2 for n in counts]
    counts[WAKES.index(wake)] += 1
    state["timing"] = bytes(counts).hex()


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
            keys = ("checked", "slot_day", "slot", "probe_day", "timing", "learned",
                    "digest", "hint", "decision", "pending")
            return {key: data[key] for key in keys if key in data}
    except (OSError, ValueError):
        pass
    return {}


if __name__ == "__main__":
    snapshot = json.loads(Path("schedule_data.json").read_text())
    path = Path(os.environ["WATCH_STATE"])
    state = read_state(path)
    now = datetime.now(JST)
    reason = plan(snapshot, state, now)
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print("needed=" + str(bool(reason)).lower(), file=out)
    print("Check:", reason or "skip")
