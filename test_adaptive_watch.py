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
                watch.record_check(state, now, reason)
                if reason == "regular":
                    snapshot["updated_iso"] = now.isoformat()
        return events

    def test_rates_jst(self):
        self.assertEqual(self.replay(17, {}), ["06:07", "10:07", "14:07", "18:07"])
        for day in (18, 19, 20, 21):  # Chichijima on the 20th, Tokyo on the 22nd
            self.assertEqual(self.replay(day, {}), [f"{h:02}:07" for h in (6, 10, 12, 14, 18)])
        self.assertEqual(self.replay(18, {"forecast": "2026-12-19T00:00:00+09:00"}),
                         self.replay(18, {}))
        self.assertEqual(self.replay(18, {"pending": "2026-12-19T07:07:00+09:00"}),
                         ["06:07", "08:07", "10:07", "12:07", "14:07", "18:07"])

    def test_late_post_adds_one_temporary_check(self):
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
        self.assertEqual(state["extra_until"], "2027-01-18T15:45:00+09:00")
        self.assertEqual(self.replay(19, state.copy()).count("15:52"), 1)
        self.assertEqual(len(self.replay(19, state.copy())), 6)
        self.assertEqual(len(self.replay(19, dict(state, extra_until="2026-12-19T15:45:00+09:00"))), 5)

    def test_publication_is_not_a_sailing_clock(self):
        day = "2026-12-18"
        self.assertIsNone(updater.notice_clock(day, "12/18 父島15:00発", day))
        self.assertIsNone(updater.notice_clock(day, "12/18 12:00発表予定", day))
        self.assertIsNone(updater.notice_clock(day, "12/17 12:00発表", day))
        self.assertEqual(updater.notice_clock(day, "変更（12/18 11:00発表）", day),
                         day+"T11:00:00+09:00")
        feed = '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>おがさわら丸の運航変更</title><published>2026-12-18T02:30:00Z</published></entry></feed>'
        item = updater.parse_ogamaru_blog_atom(feed)[0][0]
        self.assertEqual(item["posted_iso"],"2026-12-18T02:30:00+00:00")
        self.assertNotIn("posted_iso",json.dumps(updater.public_snapshot({"alerts":[item]},NOW)))

    def test_only_follow_up_close_to_a_decision(self):
        deadline = "2026-12-17T21:15:00+09:00"
        events = self.replay(17, {"pending":"2026-12-18T10:07:00+09:00","decision":deadline})
        self.assertEqual(events, ["06:07","10:07","14:07","18:07","21:22","22:22"])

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
        self.assertIsNone(watch.plan({"updated_iso": NOW.replace(day=19).isoformat()}, state,
                                     NOW.replace(day=19, hour=11, minute=45)))

    def test_blog_corroboration_requires_a_matching_official_move(self):
        moves = updater.extract_schedule_updates(EARLY, NOW)
        note = {"title":"おがさわら丸は12月19日父島発に変更になります",
                "target_dates":["2026-12-19","2026-12-20"]}
        self.assertFalse(updater.matches_early_notice(note, moves, NOW))
        updater.bind_early_departure(moves, EARLY, NOW.date().isoformat())
        self.assertTrue(updater.matches_early_notice(note, moves, NOW))
        for conflict in ("午後2時00分 発", "変更の可能性", "欠航"):
            self.assertFalse(updater.matches_early_notice(dict(note,body=conflict), moves, NOW))

    def test_early_feed_clock_corroborates_the_same_move_only(self):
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

    def test_relay_schedules_one_confirmation(self):
        state = {"bulletin":NOW.replace(hour=11,minute=20).isoformat()}
        now = NOW.replace(hour=11,minute=22)
        self.assertEqual(watch.plan({"updated_iso":NOW.isoformat()},state,now),"bulletin")
        self.assertIsNone(watch.plan({"updated_iso":now.isoformat()},state,now))
        with patch.object(watch,"urlopen",side_effect=URLError("offline")):
            self.assertIsNone(watch.relay_stamp(now))

    def test_new_post_times_shift_one_slot_without_extra_polling(self):
        state = {}
        self.assertEqual(sum(watch.distribution(state)),15)
        self.assertEqual(watch.best_slot(state),12*60+7)
        for i in range(35):
            when = NOW - timedelta(days=35-i) + timedelta(minutes=50)
            notice = dict(title="ははじま丸の運航変更",posted_iso=when.isoformat(),target_dates=["day"])
            watch.learn_delay(state,when,[notice,notice],{"day"})
            before = dict(state)
            watch.learn_delay(state,when+timedelta(hours=2),[notice],{"day"})
            self.assertEqual(state,before)
            self.assertLessEqual(sum(watch.distribution(state)),32)
        self.assertEqual(watch.best_slot(state),11*60+7)
        self.assertEqual(self.replay(18,state.copy()),["06:07","10:07","11:07","14:07","18:07"])
        self.assertEqual(len(self.replay(17,state.copy())),4)
        self.assertNotIn("運航",json.dumps(state,ensure_ascii=False))
        self.assertNotIn("extra_until",state)
        self.assertEqual(watch.best_slot({"timing":"invalid"}),727)

    def test_shift_only_applies_tomorrow(self):
        state = {}
        watch.record_check(state, NOW.replace(hour=12), "probe")
        counts = [int(t == 787) for t in watch.WAKES]
        state["timing"] = bytes(counts).hex()
        self.assertEqual(watch.best_slot(state), 787)
        self.assertIsNone(watch.plan({"updated_iso": NOW.isoformat()}, state, NOW.replace(hour=13)))
        self.assertIn("13:07", self.replay(19, state))

    def test_probe_budget_and_legacy_state(self):
        state = {"pending":NOW.replace(day=19,hour=7).isoformat(),
                 "extra_until":"2027-01-15T15:45:00+09:00"}
        self.assertEqual(self.replay(18,state.copy()),["06:07","08:07","10:07","12:07","14:07","18:07"])
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"state.json"
            path.write_text(json.dumps({"forecast":"old","overview_forecast":"old","digest":"value"}))
            self.assertEqual(watch.read_state(path),{"digest":"value"})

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
        self.assertEqual(watch.plan(data, state, NOW), "regular")
        self.assertIsNone(watch.plan({"updated_iso": NOW.isoformat()},
                                    {"checked":NOW.replace(hour=11,minute=59).isoformat()}, NOW.replace(hour=12)))

    def test_probe_flow(self):
        with TemporaryDirectory() as tmp:
            path, cache = Path(tmp)/"data.json", Path(tmp)/"state.json"
            old = {"updated_iso": NOW.isoformat(), "schema_version":2,
                   "persisted_overrides":updater.extract_schedule_updates(NORMAL, NOW)}
            path.write_text(json.dumps(old))
            cache.write_text(json.dumps({"digest":watch.digest(NORMAL)}))
            def run(text, hour=12):
                replies = {updater.SOURCES["ogamaru_next"]:text, updater.SOURCES["ogamaru_info"]:
                           '<article><time datetime="2026-12-18T10:45:00+09:00"></time>'
                           '<h2>おがさわら丸は12月19日父島発に変更になります</h2></article>', updater.SOURCES["ogamaru_blog_feed"]:
                           '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>お知らせ</title></entry></feed>'}
                with patch.object(updater,"fetch_html",side_effect=lambda url, **kw: replies.get(url,"")) as fetch, \
                     patch.object(updater,"datetime",wraps=datetime) as clock, \
                     patch.dict(os.environ,WATCH_STATE=str(cache), LINE_CHANNEL_ACCESS_TOKEN="", WEBHOOK_URL=""), \
                     patch.object(sys,"argv",["updater","--adaptive","--output",str(path)]):
                    clock.now.return_value = NOW.replace(hour=hour)
                    self.assertEqual(updater.main(),0)
                    self.assertEqual(sum(c.args[0]==updater.SOURCES["ogamaru_next"] for c in fetch.call_args_list),1)
                    return fetch.call_count
            for text in [NORMAL,"<p>メンテナンス中</p>"]:
                cache.write_text(json.dumps({"digest":watch.digest(NORMAL)}))
                self.assertEqual(run(text),1)
                self.assertEqual(path.read_text(),json.dumps(old))
            cache.write_text(json.dumps({"digest":watch.digest(NORMAL)}))
            self.assertGreater(run(EARLY),1)
            self.assertEqual(json.loads(cache.read_text())["extra_until"], "2027-01-18T10:45:00+09:00")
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
