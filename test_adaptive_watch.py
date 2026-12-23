import json
import os
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import adaptive_watch as watch
import ogamaru_updater as updater
from schedule_timing import JST

NOW = datetime(2026, 12, 18, 10, 7, tzinfo=JST)
NORMAL = "次のおがさわら丸の運航は、12/20(日) 父島 15時00分発、12/22(火) 東京 11時00分発 の予定です。"
EARLY = NORMAL.replace("20(日)", "19(土)")


class PortNoticeTests(unittest.TestCase):
    def train(self, text, target="2026-12-22"):
        state = {}
        note = dict(title=text, target_dates=[target], posted_iso="2026-12-18T09:40:00+09:00")
        dates = {"tokyo":{"2026-12-22"}, "chichi":{"2026-12-20"}}
        for _ in range(2):
            watch.learn_delay(state, NOW, [note,note], set.union(*dates.values()), port_dates=dates)
        return state

    def test_omitted_ship_and_port_matching(self):
        for label in ("東京発", "東京（竹芝）１１：００発", "竹芝桟橋出港", "東京港出航", "11:00東京発"):
            state = self.train("12/22 "+label+"の出港時刻変更")
            self.assertEqual(state.get("learned"),"2026-12-18T09:40:00+09:00",label)
            self.assertEqual(sum(watch.distribution(state)),16)
        self.assertIn("timing", self.train("父島15時00分発の早発","2026-12-20"))
        self.assertIn("timing", self.train("父島出港の延期","2026-12-20"))
        for label in ("東京着の変更","東京11:00発表 運航変更","父島発の変更",
                      "ははじま丸の東京発変更","東京発は変更なし","東京発は運休の可能性",
                      "東京発変更を正午に発表予定","東京発は欠航しません"):
            self.assertFalse(self.train(label),label)

    def test_shared_cancellation_with_posting_date(self):
        title = "【欠航のお知らせ（12/18（金）9:40発表）】12/22東京11:00発・12/26父島15:00発は欠航となります。"
        n = dict(title=title,body=title,is_alert=True,published_date="2026-12-18",
                 posted_iso=updater.notice_clock("",title,"2026-12-18"))
        notices, unknown, _ = updater.classify_notices([n],NOW)
        self.assertFalse(unknown)
        self.assertEqual(notices[0]["target_dates"],["2026-12-22","2026-12-26"])
        self.assertTrue(updater.confirmed_notice(notices[0],"oga",NOW))
        self.assertEqual(updater.tokyo_notice_rows(notices[0],NOW),[dict(target_date="2026-12-22",cancelled=True)])
        self.assertEqual(updater.extract_cancellations(title,NOW),[dict(target_date="2026-12-26",type="dep")])
        self.assertEqual(sum(watch.distribution(self.train(title))),16)
        for phrase in ("欠航の可能性があります","欠航しません","欠航を検討中"):
            self.assertIsNone(updater.joint_cancel_days(title.replace("欠航となります",phrase),NOW))

    def test_same_access_budget(self):
        state = self.train("東京発の時刻変更")
        for day in range(17,22):
            self.assertLessEqual(len(WatchTests().replay(day, state.copy())),len(WatchTests().replay(day, {})))


class WatchTests(unittest.TestCase):
    def replay(self, day, state):
        start = NOW.replace(day=day, hour=0, minute=0)
        snapshot = {"updated_iso": (start - timedelta(hours=6)).isoformat()}
        events = []
        for step in range(7, 1440, 15):
            now = start + timedelta(minutes=step)
            reason = watch.plan(snapshot, state, now)
            if reason:
                events.append(now.strftime("%H:%M"))
                minutes = watch.daily_minutes(snapshot,state,now)
                watch.record_check(state, now, reason, minutes)
                if reason == "regular":
                    snapshot.update(updated_iso=now.isoformat(),check_minutes=minutes)
        return events

    def test_rates_jst(self):
        self.assertEqual(self.replay(17, {}), ["06:07", "11:22", "14:07", "18:07"])
        for day in (18, 19, 20, 21):  # Chichijima on the 20th, Tokyo on the 22nd
            self.assertEqual(self.replay(day, {}), ["06:07","11:22","12:07","14:07","18:07"])
        self.assertEqual(self.replay(18, {"forecast": "2026-12-19T00:00:00+09:00"}),
                         self.replay(18, {}))
        self.assertEqual(self.replay(18, {"pending": "2026-12-19T07:07:00+09:00"}),
                         ["06:07", "08:07", "11:22", "14:07", "18:07"])

    def test_late_post_does_not_add_another_check(self):
        date = "2026-12-20"
        notice = {"target_dates":[date], "title":"おがさわら丸の運航変更",
                  "posted_iso":"2026-12-18T06:40:00Z"}
        now = NOW.replace(hour=16,minute=40)
        state = {}
        for bad in (dict(notice, posted_iso=None), dict(notice, target_dates=["2026-12-19"]),
                    dict(notice, title="別の便のご案内"),
                    dict(notice, title="おがさわら丸の運航変更の可能性"),
                    dict(notice, title="おがさわら丸の運航変更を16時に発表予定"),
                    dict(notice, title="おがさわら丸の運航変更なし"),
                    dict(notice, posted_iso="2026-12-17T15:40:00+09:00")):
            watch.learn_delay(state, now, [bad], {date})
            self.assertEqual(state, {})
        watch.learn_delay(state, now-timedelta(minutes=1), [notice], {date})
        self.assertEqual(sum(watch.distribution(state)),16)
        self.assertNotIn("extra_until",state)
        state = {}
        watch.learn_delay(state, now, [notice], {date})
        self.assertNotIn("extra_until",state)
        self.assertLessEqual(len(self.replay(19, state.copy())), 5)
        self.assertEqual(len(self.replay(17, state.copy())), 4)

    def test_publication_is_not_a_sailing_clock(self):
        day = "2026-12-18"
        self.assertIsNone(updater.notice_clock(day, "12/18 父島15:00発", day))
        self.assertIsNone(updater.notice_clock(day, "12/18 12:00発表予定", day))
        self.assertIsNone(updater.notice_clock(day, "12/17 12:00発表", day))
        self.assertEqual(updater.notice_clock(day, "変更（12/18 11:00発表）", day),
                         day+"T11:00:00+09:00")

    def test_decision_replaces_probe_instead_of_adding_followups(self):
        deadline = "2026-12-17T21:15:00+09:00"
        events = self.replay(17, {"pending":"2026-12-18T10:07:00+09:00","decision":deadline})
        self.assertEqual(events, ["06:07","11:22","14:07","18:07","21:22"])
        state = {"decision":"2026-12-18T13:00:00+09:00"}
        self.assertEqual(self.replay(18,state), ["06:07","11:22","13:07","14:07","18:07"])

    def test_decision_times(self):
        for hint, minutes in (("午後３時に判断します", 15*60), ("12月18日(金) 13時半頃に発表", 810),
                              ("明日午前9時00分にお知らせ", 1980), ("判断予定：14:15", 855)):
            self.assertEqual(watch.decision_at(hint, NOW), NOW.replace(hour=0, minute=0)+timedelta(minutes=minutes))
        for hint in (NORMAL, "午後3時出港を決定", "9時に発表", "25時に判断", "15時00分発と決定"):
            self.assertIsNone(watch.decision_at(hint, NOW))
        state = {}
        watch.observe(state, NOW, "12/20父島出港について10時15分に判断", [])
        snapshot = {"updated_iso": NOW.isoformat()}
        self.assertEqual(watch.plan(snapshot, state, NOW.replace(minute=22)), "decision")
        state["checked"] = NOW.replace(minute=22).isoformat()
        self.assertIsNone(watch.plan(snapshot, state, NOW.replace(minute=23)))
        watch.observe(state, NOW, NORMAL, [])
        self.assertIsNone(state["pending"])
        self.assertIsNone(state["decision"])

    def test_decision_is_not_a_new_departure_time(self):
        for text in ("12月20日の父島出港時刻を変更するかは13時00分に判断します。",
                     "12月20日の父島出港時刻の変更は14時00分に発表します。"):
            self.assertEqual(updater.extract_schedule_updates(text, NOW), [])
        target = watch.decision_at("12/19(土)12:30頃に発表します", NOW)
        self.assertEqual(target, NOW.replace(day=19, hour=12, minute=30))

    def test_confirmed_change_ends_watch(self):
        article = {"title":"おがさわら丸の運航について", "body":"変更の可能性があります",
                   "published_date":"2026-12-18"}
        state = {}
        watch.observe(state, NOW, NORMAL, [article])
        self.assertTrue(state["pending"])
        watch.observe(state, NOW, EARLY, [article], confirmed_change=True)
        self.assertIsNone(state["pending"])

    def test_no_sliding_or_raw_data(self):
        state = {}
        watch.observe(state, NOW, "12月20日父島出港は未定。明日9時に判断", [])
        original = dict(state)
        watch.observe(state, NOW+timedelta(days=1), "12月20日父島出港は未定。明日9時に判断", [])
        self.assertEqual(original, state)
        self.assertNotIn("出港", json.dumps(state, ensure_ascii=False))
        self.assertIsNone(watch.plan({"updated_iso": NOW.replace(day=19,hour=11,minute=22).isoformat()}, state,
                                     NOW.replace(day=19, hour=11, minute=45)))

    def test_notice_corroboration_requires_a_matching_official_move(self):
        moves = updater.extract_schedule_updates(EARLY, NOW)
        note = {"title":"おがさわら丸は12月19日父島発に変更になります",
                "target_dates":["2026-12-19","2026-12-20"]}
        self.assertFalse(updater.matches_early_notice(note, moves, NOW))
        updater.bind_early_departure(moves, EARLY, NOW.date().isoformat())
        self.assertTrue(updater.matches_early_notice(note, moves, NOW))
        for conflict in ("午後2時00分 発", "変更の可能性", "欠航"):
            self.assertFalse(updater.matches_early_notice(dict(note,body=conflict), moves, NOW))

    def test_early_notice_clock_corroborates_the_same_move_only(self):
        moves = updater.extract_schedule_updates(EARLY, NOW)
        updater.bind_early_departure(moves, EARLY, NOW.date().isoformat())
        note = dict(title="おが丸早発",target_dates=["2026-12-19","2026-12-20"],
                    body="12月19日（土） 父島発 午後３時００分 に変更")
        self.assertTrue(updater.matches_early_notice(note, moves, NOW))
        for body in ("12月19日父島発午前3時00分に変更","12月20日父島発15時00分に変更",note["body"]*2):
            self.assertFalse(updater.matches_early_notice(dict(note,body=body), moves, NOW))

    def test_paired_return_requires_same_day_and_time(self):
        html = """<div class="newsList"><p class="newsDate">2026/12/18</p><div class="newsLoop">
            <p class="newsTitle"><a href="?p=123">運航変更 12/20(日)父島15:00発は、1日早発となります（12/18 11:00発表）</a></p></div></div>"""
        item = updater.parse_ogamaru_info(html)[0]
        self.assertEqual(item["posted_iso"],"2026-12-18T11:00:00+09:00")
        notice = updater.classify_notices([item],NOW)[0][0]
        self.assertEqual(notice["target_dates"],["2026-12-20"])
        move = dict(type="dep",target_date="2026-12-19",original_date="2026-12-20",new_time="15:00")
        self.assertTrue(updater.matches_early_notice(notice,[move],NOW))
        body = ("12月20日15:00父島発⇒12月19日15:00父島発。東京着⇒12月20日15:00東京着。"
                "ははじま丸の運航変更 12月19日 14:00母島発→16:00父島着 ⇒ 12:00母島発→14:00父島着")
        tokyo, leg = updater.paired_times(body,move,NOW)
        self.assertEqual(tokyo,dict(tokyo_arrival="2026-12-20",tokyo_time="15:00"))
        self.assertEqual((leg["new_departure"],leg["new_arrival"]),("12:00","14:00"))
        for other in [body*2,body+"未定",body.replace("15:00父島発","13:00父島発")]:
            self.assertEqual(updater.paired_times(other,move,NOW),({},None))

    def test_old_relay_state_cannot_trigger_fetch(self):
        state = {"bulletin":NOW.replace(hour=11,minute=5).isoformat()}
        now = NOW.replace(hour=11,minute=7)
        self.assertIsNone(watch.plan({"updated_iso":NOW.isoformat()},state,now))
        self.assertTrue(all("livedoor" not in url for url in updater.SOURCES.values()))

    def test_fresh_publications_move_regular_checks_without_more_reads(self):
        state = {}
        self.assertEqual(sum(watch.distribution(state)),15)
        self.assertEqual(watch.choose_daytime(state,{}),(675,840))
        for i in range(35):
            when = NOW - timedelta(days=35-i) + timedelta(minutes=50)
            notice = dict(title="おがさわら丸の運航変更",posted_iso=when.isoformat(),target_dates=["day"])
            watch.learn_delay(state,when,[notice,notice],{"day"})
            before = dict(state)
            watch.learn_delay(state,when+timedelta(hours=2),[notice],{"day"})
            self.assertEqual(state,before)
            self.assertLessEqual(sum(watch.distribution(state)),32)
        ordinary=self.replay(17,state.copy())
        self.assertEqual(len(ordinary),4)
        self.assertEqual(ordinary[1],"11:07")
        self.assertLessEqual(len(self.replay(18,state.copy())),5)
        self.assertNotIn("運航",json.dumps(state,ensure_ascii=False))
        self.assertNotIn("extra_until",state)
        self.assertEqual(watch.choose_daytime({"timing":"invalid"},{}),(675,840))

    def test_useless_probe_removed_and_schedule_frozen_until_next_day(self):
        state={"timing":bytes(10 if t in (607,892) else 0 for t in watch.WAKES).hex()}
        today={"updated_iso":NOW.isoformat(),"check_minutes":[675,840]}
        self.assertEqual(watch.daily_minutes(today,state,NOW.replace(hour=13)), [675,840])
        tomorrow=NOW.replace(day=19,hour=6)
        minutes=watch.daily_minutes(today,state,tomorrow)
        self.assertEqual(minutes,[600,885])
        self.assertEqual(self.replay(19,state.copy()),["06:07","10:07","14:52","18:07"])
        # Losing the learning cache after morning publication must not move either gate.
        today.update(updated_iso=tomorrow.isoformat(),check_minutes=minutes)
        self.assertEqual(watch.daily_minutes(today,{},tomorrow.replace(hour=11)),minutes)
        self.assertEqual(updater.public_snapshot(today,tomorrow)["check_minutes"],minutes)
        self.assertNotIn("timing",updater.public_snapshot(dict(today,**state),tomorrow))

    def test_all_concentrated_distributions_obey_fixed_read_budget(self):
        for t in watch.WAKES:
            state={"timing":bytes(12*int(t==at) for at in watch.WAKES).hex()}
            ordinary=self.replay(17,state.copy())
            near=self.replay(18,state.copy())
            self.assertEqual(len(ordinary),4,t)
            self.assertEqual((ordinary[0],ordinary[-1]),("06:07","18:07"))
            self.assertTrue(set(ordinary) <= set(near))
            self.assertLessEqual(len(near),5,t)
            self.assertLessEqual(len(self.replay(18,dict(state,decision="2026-12-18T15:00:00+09:00"))),5,t)

    def test_probe_budget_and_legacy_state(self):
        state = {"pending":NOW.replace(day=19,hour=7).isoformat(),
                 "extra_until":"2027-01-15T15:45:00+09:00"}
        self.assertEqual(self.replay(18,state.copy()),["06:07","08:07","11:22","14:07","18:07"])
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"state.json"
            path.write_text(json.dumps({**state,"forecast":"old","overview_forecast":"old","obsolete":"old","digest":"value"}))
            self.assertEqual(watch.read_state(path),{"pending":state["pending"],"digest":"value"})

    def test_no_burst_on_error(self):
        for err, attempts in [(URLError("timeout"),1),
                              (HTTPError("https://example.org/",503,"busy",{"Retry-After":"600"},None),3)]:
            with patch.object(updater,"urlopen",side_effect=err) as request, patch.object(updater.time,"sleep") as sleep:
                with self.assertRaises(URLError):
                    updater.fetch_html("https://example.org/",attempts=attempts)
                self.assertEqual(request.call_count,1)
                sleep.assert_not_called()

    def test_morning_retry_and_jitter(self):
        now = NOW.replace(hour=6)
        data = {"updated_iso":now.isoformat(), "source_status":{}, "hahajima_status":{}}
        state = {"pending":NOW.replace(day=19,hour=8).isoformat()}
        self.assertIsNone(watch.plan(data, state, now.replace(hour=7)))
        self.assertEqual(watch.plan(data, state, now.replace(hour=8)), "regular")
        data.update(updated_iso=now.replace(hour=8).isoformat(), morning_retry=True)
        self.assertEqual(watch.plan(data, state, now.replace(hour=9)), "probe")
        self.assertIsNone(watch.plan(data,state,NOW))
        self.assertEqual(watch.plan(data,state,NOW.replace(hour=11,minute=22)), "regular")
        self.assertIsNone(watch.plan({"updated_iso": NOW.replace(hour=11,minute=22).isoformat()},
                                    {"checked":NOW.replace(hour=11,minute=59).isoformat(),
                                     "slot":"727","slot_day":"2026-12-18"}, NOW.replace(hour=12)))

    def test_probe_flow(self):
        with TemporaryDirectory() as tmp:
            path, cache = Path(tmp)/"data.json", Path(tmp)/"state.json"
            old = {"updated_iso": NOW.replace(hour=11,minute=22).isoformat(), "schema_version":2,
                   "persisted_overrides":updater.extract_schedule_updates(NORMAL, NOW)}
            path.write_text(json.dumps(old))
            cache.write_text(json.dumps({"digest":watch.digest(NORMAL),"slot":"727","slot_day":"2026-12-18"}))
            def run(text, hour=12):
                replies = {updater.SOURCES["ogamaru_next"]:text, updater.SOURCES["ogamaru_info"]:
                           '<article><time datetime="2026-12-18T10:45:00+09:00"></time>'
                           '<h2>おがさわら丸は12月19日父島発に変更になります</h2></article>'}
                with patch.object(updater,"fetch_html",side_effect=lambda url, **kw: replies.get(url,"")) as fetch, \
                     patch.object(updater,"datetime",wraps=datetime) as clock, \
                     patch.dict(os.environ,WATCH_STATE=str(cache), LINE_CHANNEL_ACCESS_TOKEN="", WEBHOOK_URL=""), \
                     patch.object(sys,"argv",["updater","--adaptive","--output",str(path)]):
                    clock.now.return_value = NOW.replace(hour=hour)
                    self.assertEqual(updater.main(),0)
                    self.assertEqual(sum(c.args[0]==updater.SOURCES["ogamaru_next"] for c in fetch.call_args_list),1)
                    allowed = {updater.SOURCES[k] for k in ("ogamaru_next","ogamaru_info","hahajima_status","hahajima_operator")}
                    self.assertTrue(all(c.args[0] in allowed for c in fetch.call_args_list))
                    return fetch.call_count
            for text in [NORMAL,"<p>メンテナンス中</p>"]:
                cache.write_text(json.dumps({"digest":watch.digest(NORMAL),"slot":"727","slot_day":"2026-12-18"}))
                self.assertEqual(run(text),1)
                self.assertEqual(path.read_text(),json.dumps(old))
            cache.write_text(json.dumps({"digest":watch.digest(NORMAL),"slot":"727","slot_day":"2026-12-18"}))
            self.assertEqual(run(EARLY),2)  # reuse probe, fetch news, leave Hahajima alone
            saved=json.loads(cache.read_text())
            self.assertNotIn("extra_until",saved)
            self.assertEqual(sum(watch.distribution(saved)),16)
            self.assertEqual(saved["probe_day"],"2026-12-18")
            data = json.loads(path.read_text())
            moves = data["confirmed_view"]["persisted_overrides"]
            self.assertEqual(moves,[{"original_date":"2026-12-20","target_date":"2026-12-19","type":"dep","new_time":"15:00"}])
            self.assertNotIn("次のおがさわら丸",path.read_text()+cache.read_text())
            self.assertEqual(updater.public_snapshot(data,NOW.replace(day=20))["persisted_overrides"],moves)
            self.assertFalse(updater.public_snapshot(data,NOW.replace(day=21))["persisted_overrides"])
            self.assertEqual(updater.merge_persisted_overrides(moves,old["persisted_overrides"],"2026-12-18"),
                             old["persisted_overrides"])

    def test_village_facts_until_operator_revision(self):
        old = {"type":"dep","target_date":"2026-12-20","new_time":"15:00"}
        move = dict(old, target_date="2026-12-19", original_date=old["target_date"], source="village")
        back = dict(vessel="haha",source="village",direction="back",target_dates=["2026-12-19"],new_departure="12:00")
        prior = dict(alerts=[back],persisted_overrides=[move])
        previous = dict(persisted_overrides=[old])
        view = dict(previous,alerts=[],cancellations=[],hahajima_live_rows=[])
        updater.retain_village_facts(view,prior,previous,"2026-12-18")
        self.assertEqual(view["persisted_overrides"],[move])
        self.assertEqual(view["alerts"],[back])
        self.assertEqual(previous["persisted_overrides"],[old])
        revised = dict(old,new_time="13:00")
        view.update(persisted_overrides=[revised],hahajima_live_rows=[dict(direction="back",target_date="2026-12-19",cancelled=True)])
        updater.retain_village_facts(view,prior,previous,"2026-12-19")
        self.assertEqual(view["persisted_overrides"],[revised])
        self.assertEqual(view["alerts"],[])


class SeparateSchedules(unittest.TestCase):
    def test_independent_full_day_with_delayed_and_duplicate_wakeups(self):
        from schedule_timing import due_ships
        from schedule_health import inspect_snapshot
        from collections import defaultdict
        day = NOW.replace(hour=0, minute=0)
        state = {"timing": bytes(8*int(t in (607,892)) for t in watch.WAKES).hex(),
                 "haha_timing": bytes(8*int(t in (547,772)) for t in watch.WAKES).hex()}
        sources = {v:k for k,v in updater.SOURCES.items()}
        calls = defaultdict(list)
        def fetch(url, **kwargs):
            name = sources[url]
            calls[name].append(now.strftime("%H:%M"))
            changed = now.hour >= 12
            stamp = "2026年12月18日 " + ("12:30" if changed else "06:00") + " 現在"
            clock = "13:00" if changed else "14:00"
            return {"ogamaru_next": NORMAL, "ogamaru_info": "<article><h2>乗船のご案内</h2></article>",
                    "hahajima_status": stamp+' 母島 沖港 <img alt="運航">',
                    "hahajima_operator": f"<p>{stamp}</p><table><tr><td>{clock}</td><td>母島発</td>"
                    "<td>ははじま丸</td><td>沖港</td><td>就航</td><td>時刻変更</td></tr></table>"}[name]
        with TemporaryDirectory() as tmp:
            path, cache = Path(tmp)/"data.json", Path(tmp)/"state.json"
            cache.write_text(json.dumps(state))
            data = {"updated_iso":(day-timedelta(hours=6)).isoformat()}
            path.write_text(json.dumps(data))
            with patch.object(updater, "fetch_html", side_effect=fetch), \
                 patch.object(updater, "datetime", wraps=datetime) as clock, \
                 patch.dict(os.environ, WATCH_STATE=str(cache), LINE_CHANNEL_ACCESS_TOKEN="", WEBHOOK_URL=""), \
                 patch.object(sys, "argv", ["updater","--adaptive","--output",str(path)]):
                for minute in range(7, 1440, 15):
                    if minute == 547:
                        continue  # 09:07 is late. Only one backup read at 09:22.
                    now = day + timedelta(minutes=minute)
                    due = due_ships(data, now)
                    if not watch.plan(data, watch.read_state(cache), now):
                        continue
                    clock.now.return_value = now
                    old = data.get("confirmed_view", {})
                    self.assertEqual(updater.main(), 0)
                    data = json.loads(path.read_text())
                    self.assertFalse(due_ships(data, now))
                    self.assertEqual(updater.main(), 0)
                    view = data["confirmed_view"]
                    self.assertEqual(view["pending_ships"], [])
                    for ship in ("oga","haha"):
                        key = ship + "_confirmed_iso"
                        stamp = now.isoformat() if ship in due else old[key]
                        self.assertEqual(view[key], stamp)
                        self.assertEqual(data[ship+"_checked_iso"], stamp)
                    self.assertEqual(view["confirmed_updated_iso"], min(view["oga_confirmed_iso"],view["haha_confirmed_iso"]))
                    self.assertFalse(inspect_snapshot(data,now)[0])
                    self.assertEqual(data["check_minutes"], [600,885])
                    self.assertEqual(data["haha_check_minutes"], [540,765])
                    self.assertNotIn("timing", path.read_text())
                    if now.hour >= 12:
                        self.assertEqual(view["hahajima_live_rows"][0]["departure"], "13:00")
            for name in ("ogamaru_next","ogamaru_info"):
                self.assertEqual(calls[name], ["06:07","10:07","14:52","18:07"])
            for name in ("hahajima_operator","hahajima_status"):
                self.assertEqual(calls[name], ["06:07","09:22","12:52","18:07"])
            saved = watch.read_state(cache)
            self.assertEqual(saved["timing"],state["timing"])
            self.assertEqual(sum(watch.distribution(saved,"haha")),17)
            self.assertTrue(saved["haha_learned"].endswith("12:30:00+09:00"))

    def test_haha_initial_evidence_is_weak_and_counted_once(self):
        def bins(state, ship):
            return {t:n for t,n in zip(watch.WAKES, watch.distribution(state,ship)) if n}
        state = {}
        self.assertEqual(bins(state,"haha"), {412:1,427:1,547:1})
        self.assertEqual(bins(state,"oga"), watch.SEED)
        self.assertEqual(watch.choose_daytime(state,{},"haha"), (675,840))
        for day in range(3):
            at = NOW.replace(hour=7,minute=0) - timedelta(days=3-day)
            watch.record_time(state,at,"haha",1)
            watch.record_time(state,at,"haha",1)
            self.assertEqual(bins(state,"haha"), {412:1,427:2+day,547:1})
            self.assertEqual(bins(state,"oga"), watch.SEED)
            self.assertEqual(watch.choose_daytime(state,{},"haha"),
                             (675,840) if day < 2 else (420,750))

    def test_weak_operator_evidence_and_independent_timed_notices(self):
        state = {}
        for index in range(2):
            at = NOW.replace(hour=12,minute=30) - timedelta(days=3-index)
            note = dict(title="ははじま丸の母島発時刻変更", posted_iso=at.isoformat(), target_dates=["day"])
            watch.learn_delay(state,at,[note,note],{"day"},"haha")
            if index == 0:
                self.assertEqual(watch.choose_daytime(state,{},"haha"),(675,840))
        self.assertEqual(sum(watch.distribution(state,"haha")),7)
        self.assertEqual(watch.choose_daytime(state,{},"haha"),(420,750))
        self.assertEqual(watch.choose_daytime(state,{}),(675,840))
        self.assertNotIn("learned",state)
        self.assertNotIn("timing",state)
        row = dict(target_date="2026-12-18",direction="back",departure="14:00",is_alert=True,
                   cancelled=False,published_at=NOW.isoformat())
        view = dict(pending_ships=[],hahajima_live_rows=[row],alerts=[])
        def learn(previous=None):
            watch.learn_operator(state,NOW,{"confirmed_view":view},previous or {})
            return sum(watch.distribution(state,"haha"))
        self.assertEqual(learn(),7)  # no change to planned departure
        row["departure"] = "13:00"
        self.assertEqual(learn({"hahajima_live_rows":[dict(row)]}),7)
        view["alerts"] = [dict(vessel="haha",target_dates=["2026-12-18"],direction="back",source="official_pair")]
        self.assertEqual(learn(),7)
        view["alerts"] = []
        view["pending_ships"] = ["haha"]
        self.assertEqual(learn(),7)
        view["pending_ships"] = []
        self.assertEqual(learn(),8)
        self.assertEqual(learn(),8)

    def test_haha_budget_for_every_peak_and_same_wake_decision(self):
        from schedule_timing import due_ships
        for peak in watch.WAKES:
            state={"haha_timing":bytes(10*int(t==peak) for t in watch.WAKES).hex()}
            times = watch.choose_daytime(state,{},"haha")
            self.assertLessEqual(times[1]-times[0],330)
            if peak==427:
                self.assertLess(times[0]+7,450)
            snapshot={"haha_check_minutes":list(times),"updated_iso":"2026-12-17T18:07:00+09:00"}
            reads = {"oga":0,"haha":0}
            for t in range(7,1440,15):
                now=NOW.replace(hour=t//60,minute=t%60)
                for ship in due_ships(snapshot,now):
                    snapshot[ship+"_checked_iso"]=now.isoformat()
                    reads[ship]+=1
            self.assertEqual(reads,{"oga":4,"haha":4})
        data={"updated_iso":"2026-12-18T11:22:00+09:00","haha_check_minutes":[600,765]}
        now=NOW.replace(hour=12,minute=52)
        self.assertEqual(due_ships(data,now),{"haha"})
        self.assertEqual(watch.plan(data,{"decision":"2026-12-18T12:45:00+09:00"},now),"decision")

class TimingContextTests(unittest.TestCase):
    def test_prior_only(self):
        state={}
        data={"waveAt":NOW.isoformat(),"days":[{"trips":[
            {"ship":"H","base":(NOW+timedelta(hours=2)).isoformat(),"chance":{"changed":300,"total":345}}]}]}
        watch.set_weights(state,data,NOW)
        self.assertEqual(watch.context(state,"haha",NOW),(.87,727))
        self.assertEqual(watch.context(state,"oga",NOW),(0,0))
        self.assertEqual(watch.context(state,"haha",NOW-timedelta(minutes=1)),(0,0))
        for _ in range(2):
            watch.record_time(state,NOW+timedelta(minutes=15),"haha",2)
        self.assertEqual(sum(watch.high_bins(state,"haha")),1)
        stale={}
        watch.set_weights(stale,data,NOW+timedelta(hours=19))
        self.assertFalse(stale)

    def test_gates(self):
        for ship in ("oga","haha"):
            slots=watch.choose_daytime({}, {},ship,urgency=(.97,840))
            self.assertEqual(len(set(slots)),2)
            self.assertLess(slots[1]+7,840)

    def test_extra_gate(self):
        now=NOW.replace(hour=12,minute=22)
        state={"haha_context":f"{now.date()}|90|910|{NOW.isoformat()}"}
        snapshot={"updated_iso":NOW.isoformat()}
        self.assertFalse(watch.extra_haha(snapshot,state,now))
        state["haha_high"]=bytes([4 if t==742 else 0 for t in watch.WAKES]).hex()
        self.assertTrue(watch.extra_haha(snapshot,state,now))
        state["haha_probe_day"]=now.date().isoformat()
        self.assertFalse(watch.extra_haha(snapshot,state,now))
