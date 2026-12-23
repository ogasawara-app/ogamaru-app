"""Independent publication clocks on the existing runner (Japan time)."""
import hashlib
import json
import os
import re
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

from schedule_timing import (AFTERNOON, JST, MORNING, HAHA_MORNING, HAHA_AFTERNOON,
                             checked_at, daytime, due_ships, gates, timestamp, waiting_for_retry)
from hahajima_rules import planned_hahajima_times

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
# Hahajima only. One operator report (06:38) and two approximate local
# notices (~07:00, ~09:00). Each counts half as much as a timed announcement.
HAHA_SEED = {412:1, 427:1, 547:1}
# Mirror the existing :07/:22/:37/:52 runner; no new wake-ups.
WAKES = range(367, 1087, 15)
MIN_GAIN = 5  # minutes saved per announcement, not per day


def distribution(state, ship="oga"):
    counts = state.get("timing" if ship == "oga" else "haha_timing") or ""
    if isinstance(counts, str) and len(counts) == 2*len(WAKES) and re.fullmatch(r"[0-9a-f]+", counts):
        values = list(bytes.fromhex(counts))
        if 0 < sum(values) <= 32:
            return values
    seed = SEED if ship == "oga" else HAHA_SEED
    return [seed.get(t, 0) for t in WAKES]


def best_probe(bins, slots):
    """A light check has value only for reports not covered by a regular read."""
    def saved(t):
        before = max(r for r in slots if r < t)
        after = min(r for r in slots if r > t)
        return (after-t) * sum(n for at,n in bins if before < at <= t)
    candidates = [t for t in WAKES if all(abs(t-r) >= 45 for r in slots)]
    return max((saved(t), t) for t in candidates)


def set_weights(state, data, now):
    """Take a pre-publication snapshot. Only the two existing daytime gates may move."""
    stamp = timestamp(data.get("waveAt"))
    if not stamp or not timedelta(0) <= now-stamp <= timedelta(hours=18):
        return
    weights = {}
    for day in data["days"]:
        for trip in day["trips"]:
            ship = {"O":"oga","H":"haha"}.get(trip["ship"])
            at = timestamp(trip.get("known") or trip["base"])
            rate = trip.get("chance")
            if not ship or not at or not rate or not now < at <= now+timedelta(hours=72):
                continue
            a, n = rate["changed"], rate["total"]
            if type(a) is not int or type(n) is not int or not 0 <= a <= n or not 175 <= n <= 345:
                continue
            hours = (at-now).total_seconds()/3600
            score = round(100*a/n*(1 if hours<=24 else .75 if hours<=48 else .45))
            minute = int((at-now.replace(hour=0,minute=0,second=0,microsecond=0)).total_seconds()/60)
            if score > weights.get(ship,(0,))[0]:
                weights[ship]=(score,minute)
    for ship,(score,minute) in weights.items():
        state[ship+"_context"]=f"{now.date()}|{score}|{minute}|{now.isoformat()}"


def refresh_weights(state, snapshot, now):
    if not (6 <= now.hour < 9 and os.environ.get("GITHUB_EVENT_NAME")=="schedule"
            and os.environ.get("GITHUB_REF")=="refs/heads/main" and os.environ.get("GITHUB_ACTIONS")=="true"
            and Path("schedule_data.json").resolve()==Path(os.environ.get("GITHUB_WORKSPACE","/"))/"schedule_data.json"
            and any(not checked_at(snapshot,s) or checked_at(snapshot,s).astimezone(JST).date()<now.date()
                    or checked_at(snapshot,s).astimezone(JST).hour<6 for s in ("oga","haha"))):
        return
    try:
        from urllib.request import build_opener,HTTPRedirectHandler
        class Direct(HTTPRedirectHandler):
            def redirect_request(self,*args):return None
        with build_opener(Direct()).open("https://shimakoho.peachychord8.chatgpt.site/api/board",timeout=4) as r:
            if r.status==200 and r.headers.get_content_type()=="application/json":
                set_weights(state,json.loads(r.read(50001)),now)
    except Exception:
        # Optional timing hint must never interrupt acquisition.
        return


def context(state,ship,now):
    try:
        day,score,minute,at=state[ship+"_context"].split("|")
        if day==str(now.date()) and timestamp(at) and timestamp(at)<=now and 0<=int(score)<=100 and 360<int(minute)<=5000:
            return int(score)/100,int(minute)
    except (TypeError,AttributeError,KeyError,ValueError):
        pass
    return 0,0


def learn_high(state, ship, published, wake):
    risk,_=context(state,ship,published)
    if risk < .5:return
    counts=high_bins(state,ship)
    if sum(counts)>=32:counts=[v//2 for v in counts]
    counts[WAKES.index(wake)]+=1
    state[ship+"_high"]=bytes(counts).hex()


def high_bins(state,ship):
    s=state.get(ship+"_high")
    if isinstance(s,str) and len(s)==2*len(WAKES) and re.fullmatch('[0-9a-f]+',s):
        counts=list(bytes.fromhex(s))
        if sum(counts)<=32:return counts
    return [0]*len(WAKES)


def choose_daytime(state, snapshot, ship="oga", together=None, urgency=(0,0)):
    current = daytime(snapshot, ship)
    bins = [(t,n) for t,n in zip(WAKES, distribution(state, ship)) if n]
    total = sum(n for _,n in bins)
    haha = ship == "haha"
    if haha and total < 6 and urgency[0] < .5:  # three timed notices or equivalent weaker evidence
        return current
    risk,departure=urgency
    seasonal=high_bins(state,ship)
    samples=sum(seasonal)
    if risk and samples>=4:
        # Shrink the high-risk histogram towards the long-run distribution.
        share=risk*min(.5,samples/(samples+12))
        bins=[(t,(1-share)*n+share*total*h/samples)
              for t,n,h in zip(WAKES,distribution(state,ship),seasonal) if n or h]
    morning, afternoon = (HAHA_MORNING, HAHA_AFTERNOON) if haha else (MORNING, AFTERNOON)
    def cost(pair):
        slots = (367, pair[0]+7, pair[1]+7, 1087)
        wait = 0
        for t, n in bins:
            check = next(r for r in slots if r >= t)
            wait += (check-t)*n
            if risk and t<departure:
                wait += risk*n*(max(0,120-(departure-t))/120)*(check-t)
                if check>=departure:wait += risk*n*90
            # Prefer a useful check before a scheduled departure.
            if haha and any(t < departure <= check for departure in (450, 720, 840)):
                wait += 30*n
        if haha:
            return wait
        gain, _ = best_probe(bins, slots)
        return wait - (gain/2 if gain >= MIN_GAIN*total else 0)
    choices = [(a,b) for a in morning for b in afternoon if b-a <= 330]
    score, _, pair = min((cost((a,b)), abs(a-current[0])+abs(b-current[1]), (a,b))
                         for a,b in choices)
    if cost(current)-score < MIN_GAIN*total:
        return current
    if haha and together:
        # Combine adjacent wakes only when this costs Hahajima no detection time.
        for i in range(2):
            if abs(pair[i]-together[i]) == 15:
                shared = tuple(together[j] if j == i else pair[j] for j in range(2))
                if shared[1]-shared[0] <= 330 and cost(shared) == score:
                    pair = shared
    return pair


def daily_minutes(snapshot, state, now, ship="oga", together=None):
    # Freeze each plan for the whole day, including after cache eviction.
    updated = checked_at(snapshot, ship)
    start = now.replace(hour=6, minute=0, second=0, microsecond=0)
    if now >= start and (not updated or updated < start) and (state.get("timing" if ship == "oga" else "haha_timing") or context(state,ship,now)[0]):
        return list(choose_daytime(state, snapshot, ship, together, context(state,ship,now)))
    return list(daytime(snapshot, ship))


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


def extra_haha(snapshot, state, now):
    risk, departure = context(state, "haha", now)
    minute = now.hour*60+now.minute
    if risk < .7 or minute >= departure or state.get("haha_probe_day")==now.date().isoformat():
        return False
    last = checked_at(snapshot,"haha")
    if not last or now-last < timedelta(minutes=45) or waiting_for_retry(snapshot,now):
        return False
    bins = [(t,n) for t,n in zip(WAKES,high_bins(state,"haha")) if n]
    samples = sum(n for _,n in bins)
    if samples < 4:
        return False
    slots = tuple(m+7 for m in gates(snapshot,"haha"))
    gain, target = best_probe(bins,slots)
    return (gain >= 15*samples and target-7 <= minute < target+8
            and min(abs(t-minute) for t in slots)>=30)


def plan(snapshot, state, now, due=None):
    if due is None:
        due = due_ships(snapshot, now)
    if "haha" not in due and extra_haha(snapshot,state,now):
        due.add("haha")
    if "oga" in due:
        return "regular"
    # An independent Hahajima check must not consume an Ogasawara decision.
    return probe_reason(snapshot, state, now) or ("regular" if due else None)


def probe_reason(snapshot, state, now):
    day = now.date().isoformat()
    if waiting_for_retry(snapshot, now) or state.get("probe_day") == day:
        return None
    updated = checked_at(snapshot, "oga")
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
    if last < target <= now < target+timedelta(hours=1) and (near_departure(snapshot, now) or (context(state,"oga",now)[0]>=.7 and minute<context(state,"oga",now)[1])):
        return "probe"
    return None


# A port-only notice must describe a departure, not a destination, arrival or publication.
_PORT_CLOCK = r"(?:(?:午前|午後)?\d{1,2}(?::\d{2}|時(?:\d{1,2}分|半)?))?"
_PORT_OUT = r"(?:出港|出航|出発|発(?!表))"
_TOKYO_OUT = re.compile(_PORT_CLOCK + r"(?:東京(?:港)?(?:\(竹芝(?:桟橋|客船ターミナル)?\)|竹芝(?:桟橋)?)?|竹芝(?:桟橋|客船ターミナル)?)" + _PORT_CLOCK + _PORT_OUT)
_CHICHI_OUT = re.compile(_PORT_CLOCK + "父島" + _PORT_CLOCK + _PORT_OUT)


def departure_ports(text):
    return {port for port, pattern in (("tokyo", _TOKYO_OUT), ("chichi", _CHICHI_OUT))
            if pattern.search(compact(text))}


def matches_sailing(text, ship, targets, port_dates):
    if ship == "haha":
        return bool(re.search(r"ははじま丸|はは丸|父島発|母島発|父島\d{1,2}:\d{2}発", text))
    named = re.search(r"おがさわら丸|おが丸", text)
    if not named and re.search(r"ははじま丸|はは丸|母島|伊豆大島行|貨物船|貨物便|客船以外", text):
        return False
    ports = departure_ports(text)
    if ports and port_dates is not None:
        return any(targets & port_dates.get(port, set()) for port in ports)
    return bool(named or ports)


def learn_delay(state, now, notices, dates, ship="oga", port_dates=None):
    """Count each new confirmed incident once. Never add checks for late detection."""
    times = []
    for n in notices:
        if not dates.intersection(n.get("target_dates") or []):
            continue
        text = compact((n.get("title") or "") + "。" + (n.get("body") or ""))
        targets = dates.intersection(n.get("target_dates") or [])
        if (not matches_sailing(text, ship, targets, port_dates)
                or not re.search(r"欠航|運休|早発|延発|変更|繰り?上げ|繰り?下げ|遅延|延期", text)
                or PENDING.search(text) or re.search(r"発表予定|可能性|検討|未確定|(?:欠航|運休|変更)(?:は|が|し)?(?:なし|無し|ありません|ません)", text)):
            continue
        posted = timestamp(n.get("posted_iso"))
        if posted and timedelta(0) <= now-posted < timedelta(hours=24):
            times.append(posted.astimezone(JST))
    if not times:
        return
    observations = sorted(set(times)) if ship == "haha" else [max(times)]
    for posted in observations:
        record_time(state, posted, ship, weight=2 if ship == "haha" else 1)


def record_time(state, published, ship, weight):
    learned, timing = ("learned", "timing") if ship == "oga" else ("haha_learned", "haha_timing")
    # A single notice may change both ships and later appear on another page.
    previous = timestamp(state.get(learned))
    if previous and published <= previous:
        return
    state[learned] = published.isoformat()
    minute = published.hour*60 + published.minute + int(bool(published.second or published.microsecond))
    wake = ((minute+7)//15)*15+7
    if wake not in WAKES:
        return
    learn_high(state,ship,published,wake)
    counts = distribution(state, ship)
    if sum(counts)+weight>32:
        counts = [n//2 for n in counts]
    counts[WAKES.index(wake)] += weight
    state[timing] = bytes(counts).hex()


def learn_operator(state, now, data, previous):
    """A changed sailing table is weaker evidence than an explicit announcement."""
    today = now.date().isoformat()
    view = data["confirmed_view"]
    if "haha" in view["pending_ships"]:
        return
    prior = previous.get("confirmed_view") or previous
    old = {r["direction"]: r for r in prior.get("hahajima_live_rows", []) if r["target_date"] == today}
    expected = planned_hahajima_times(today) or {}
    last = checked_at(previous, "haha")
    times = set()
    for row in view["hahajima_live_rows"]:
        direction = row["direction"]
        if row["target_date"] != today or direction not in expected or row.get("scheduled_rest"):
            continue
        if not row.get("cancelled") and (not row.get("departure") or row["departure"] == expected[direction]):
            continue
        if re.search(r"条件付|未定|可能性|調整中|おがさわら丸|おが丸", row.get("remarks", "")):
            continue
        old_row = old.get(direction, {})
        if all(row.get(k) == old_row.get(k) for k in ("departure", "cancelled")):
            continue
        # Linked changes and already announced legs cannot become independent samples.
        if any(today in n.get("target_dates", []) and n.get("vessel") in ("both", "haha")
               and n.get("direction", direction) == direction and
               (n.get("source") == "official_pair" or n.get("vessel") == "both"
                or n.get("new_departure") == row.get("departure") or n.get("kind") == "cancelled")
               for v in (prior, view) for n in v.get("alerts", [])):
            continue
        at = timestamp(row.get("published_at"))
        if at and at.astimezone(JST).date() == now.date() and at <= now and (not last or at > last):
            times.add(at.astimezone(JST))
    for at in sorted(times):
        record_time(state, at, "haha", 1)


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
                    "digest", "hint", "decision", "pending", "haha_timing", "haha_learned",
                    "oga_high","haha_high","haha_probe_day","oga_context","haha_context")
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
