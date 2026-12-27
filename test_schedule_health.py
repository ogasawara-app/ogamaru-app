import copy
import unittest
import json
import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from schedule_timing import update_needed, due_ships
from schedule_health import JST, inspect_pair, inspect_snapshot, pending_publication_since


NOW = datetime(2026, 11, 30, 14, 30, tzinfo=JST)


def normal():
    return {
        "schema_version": 2, "notice_schema": 1,
        "updated_iso": (NOW - timedelta(minutes=20)).isoformat(),
        "source_status": {
            "ogamaru_next": "ok", "ogamaru_info": "ok",
            "hahajima_operator": "ok", "hahajima_status": "ok"
        },
        "hahajima_status": {"target_date": "2026-11-30", "status": "通常運航", "is_alert": "false"},
        "hahajima_live_rows": [
            {"target_date": "2026-11-30", "direction": "out", "departure": "07:30", "cancelled": False, "is_alert": False},
            {"target_date": "2026-11-30", "direction": "back", "departure": "14:00", "cancelled": False, "is_alert": False}
        ],
        "alerts": [], "unresolved_notices": [], "cancellations": [], "persisted_overrides": [],
        "parsed_override": None, "fingerprint": "test"
    }


class MorningRetryTests(unittest.TestCase):
    def setUp(self):
        self.first = normal()
        self.first['updated_iso'] = NOW.replace(hour=6, minute=2).isoformat()
        self.first['hahajima_status']['status'] = '確認不能'
        self.first['source_status']['hahajima_operator'] = 'stale_or_uncertain'
        self.first['hahajima_live_rows'] = []
        self.before = NOW.replace(hour=7, minute=59)
        self.due = NOW.replace(hour=8, minute=0)
        self.retry = NOW.replace(hour=8, minute=7)

    def test_retry_only_failed_ship_and_watch_each_clock(self):
        self.assertEqual(due_ships(self.first,self.retry), {"haha"})
        other = dict(normal(),updated_iso=self.first["updated_iso"])
        other["source_status"]["ogamaru_next"]="error"
        self.assertEqual(due_ships(other,self.retry), {"oga"})
        for ship in ("oga","haha"):
            data = dict(normal(),haha_check_minutes=[540,765])
            other = "oga" if ship == "haha" else "haha"
            data[ship+"_checked_iso"] = NOW.replace(hour=6,minute=7).isoformat()
            data[other+"_checked_iso"] = data["updated_iso"]
            errors, _ = inspect_snapshot(data, NOW)
            self.assertIn("公開:stale",errors)
            self.assertEqual(due_ships(data,NOW),{ship})
            data[ship+"_checked_iso"] = NOW.isoformat()
            self.assertIn("公開:timestamp",inspect_snapshot(data,NOW)[0])
        # The 07:07 regular slot covers an early retry without another call at 08:07.
        early = dict(self.first,haha_check_minutes=[420,750])
        self.assertEqual(due_ships(early,self.due.replace(hour=7)),{"haha"})
        early["haha_checked_iso"]=self.due.replace(hour=7,minute=7).isoformat()
        self.assertFalse(due_ships(early,self.retry))

    def test_issue_111_replay_with_late_wakeup_and_publication(self):
        first = self.first
        self.assertFalse(update_needed(first, self.before))
        self.assertTrue(update_needed(first, self.due.astimezone(timezone.utc)))
        now = self.retry + timedelta(minutes=7)
        waiting = inspect_pair(first, first, now)
        self.assertFalse(waiting['errors'])
        self.assertIn('公開:delayed', waiting['warnings'])
        self.assertTrue(update_needed(first, now))
        recovered = dict(normal(), updated_iso=now.isoformat(), morning_retry=True)
        self.assertFalse(inspect_pair(first, recovered, now, now)['errors'])
        self.assertFalse(inspect_pair(recovered, recovered, now)['errors'])
        self.assertFalse(update_needed(recovered, now + timedelta(minutes=20)))
        self.assertTrue(update_needed(recovered, self.due.replace(hour=11, minute=15)))

    def test_retry_failure_notifies_once_and_never_rearms(self):
        again = dict(self.first, updated_iso=self.retry.isoformat(), morning_retry=True)
        report = inspect_pair(self.first, again, self.retry, self.retry)
        self.assertEqual(set(report['errors']), {'リポジトリ:haha_operator','リポジトリ:haha_unknown'})
        for now in (self.retry, self.retry.replace(minute=47), self.retry.replace(hour=9, minute=59)):
            self.assertFalse(update_needed(again, now))
            self.assertIn('公開:haha_unknown', inspect_snapshot(again, now)[0])
        self.assertTrue(update_needed(again, self.due.replace(hour=11, minute=15)))
        self.assertTrue(update_needed(again, self.due + timedelta(days=1)))

    def test_only_acquisition_failures_wait(self):
        good = dict(normal(), updated_iso=self.first['updated_iso'])
        good['source_status']['hahajima_status'] = 'stale_or_uncertain'
        good['confirmed_view'] = {'pending_ships':['haha']}
        self.assertFalse(update_needed(good, self.due))
        good['hahajima_live_rows'][0].update(cancelled=True, is_alert=True, departure=None)
        good['hahajima_status'].update(status='父島発 欠航', is_alert='true')
        self.assertFalse(update_needed(good, self.due))
        rest = copy.deepcopy(self.first)
        rest['hahajima_status']['status'] = '運航なし'
        self.assertFalse(update_needed(rest, self.due))
        self.first['persisted_overrides'] = [{'type':'dep', 'target_date':'2026-11-30','new_time':'25:45'}]
        self.assertEqual(set(inspect_snapshot(self.first, self.due)[0]), {'公開:oga_time'})

    def test_retired_feed_never_triggers_morning_retry(self):
        data = dict(normal(),updated_iso=self.first['updated_iso'])
        for old in ({}, {"ogamaru_blog_feed": "error"}):
            data['source_status'].update(old)
            self.assertFalse(update_needed(data, self.due))
            self.assertFalse(inspect_snapshot(data, self.due)[0])

    def test_other_primary_feeds_retry_only_in_morning(self):
        for key in ('ogamaru_next', 'ogamaru_info'):
            first = dict(normal(), updated_iso=self.first['updated_iso'])
            first['source_status'][key] = 'error'
            self.assertFalse(inspect_snapshot(first, self.before)[0])
            self.assertTrue(update_needed(first, self.due))
            self.assertFalse(inspect_snapshot(first, self.due)[0])
            for hour in (11, 14, 18):
                later = self.due.replace(hour=hour, minute=22)
                first['updated_iso'] = later.isoformat()
                self.assertFalse(update_needed(first, later + timedelta(minutes=30)))
                self.assertTrue(inspect_snapshot(first, later)[0])

    def test_retry_never_runs_or_only_first_attempt_was_late(self):
        late = self.due + timedelta(hours=1)
        # Even an hour-long scheduling delay must not stand in for a failed retry.
        for hour, minute in [(9,8), (9,59), (10,0), (10,59), (11,14), (12,14)]:
            check = late.replace(hour=hour, minute=minute)
            errors, warnings = inspect_snapshot(self.first, check)
            self.assertFalse(errors)
            self.assertIn('公開:delayed', warnings)
        self.assertIn('公開:stale', inspect_snapshot(self.first, late.replace(hour=12,minute=15))[0])
        next_slot = dict(self.first, updated_iso=late.replace(hour=11,minute=22).isoformat())
        self.assertIn('公開:haha_unknown', inspect_snapshot(next_slot, late.replace(hour=11,minute=23))[0])
        self.assertTrue(update_needed(self.first, late))
        recovered = dict(normal(), updated_iso=late.isoformat(), morning_retry=True)
        self.assertFalse(inspect_pair(self.first, recovered, late, late)['errors'])
        self.assertIn('公開:deploy_lag', inspect_pair(self.first, recovered, late+timedelta(minutes=21), late)['errors'])
        delayed = dict(self.first, updated_iso=self.retry.isoformat())
        self.assertFalse(inspect_snapshot(delayed, late)[0])
        self.assertTrue(update_needed(delayed, late))


class HealthTests(unittest.TestCase):
    def test_normal_and_legitimate_change(self):
        data = normal()
        self.assertEqual(inspect_snapshot(data, NOW), ({}, {}))
        data["hahajima_live_rows"][0].update(departure="11:00", is_alert=True)
        data["hahajima_status"].update(status="父島発 11:00（変更情報あり）", is_alert="true")
        self.assertEqual(inspect_snapshot(data, NOW), ({}, {}))
        data["hahajima_live_rows"][0].update(departure=None, cancelled=True)
        data["hahajima_status"]["status"] = "父島発 欠航・運休"
        self.assertEqual(inspect_snapshot(data, NOW), ({}, {}))

    def test_issue_149_recovery_and_ship_names(self):
        now = datetime(2026, 12, 27, 14, 41, tzinfo=JST)
        data = normal()
        data["hahajima_status"]["target_date"] = "2026-12-27"
        for row in data["hahajima_live_rows"]:
            row["target_date"] = "2026-12-27"
        old = now.replace(hour=7, minute=43).isoformat()
        data.update(updated_iso=old, oga_checked_iso=old, haha_checked_iso=old)
        self.assertEqual(due_ships(data, now), {"oga", "haha"})
        self.assertIn("おが丸・はは丸", inspect_snapshot(data, now)[0]["公開:stale"])
        data.update(updated_iso=now.isoformat(), haha_checked_iso=now.isoformat())
        self.assertEqual(due_ships(data, now), {"oga"})
        message = inspect_snapshot(data, now)[0]["公開:stale"]
        self.assertIn("おが丸", message)
        self.assertNotIn("はは丸", message)
        data["oga_checked_iso"] = now.isoformat()
        self.assertFalse(update_needed(data, now))
        self.assertNotIn("公開:stale", inspect_snapshot(data, now)[0])

    def test_delayed_and_stale(self):
        data = normal()
        data["updated_iso"] = (NOW - timedelta(minutes=80)).isoformat()
        e, w = inspect_snapshot(data, NOW)
        self.assertFalse(e)
        self.assertIn("公開:delayed", w)
        data["updated_iso"] = (NOW - timedelta(minutes=121)).isoformat()
        self.assertIn("公開:stale", inspect_snapshot(data, NOW.replace(hour=15, minute=0))[0])
        data["updated_iso"] = NOW.replace(hour=18, minute=10).isoformat()
        self.assertNotIn("公開:stale", inspect_snapshot(data, NOW.replace(hour=3, minute=0)+timedelta(days=1))[0])

    def test_missed_previous_slot_stays_stale_during_next_grace(self):
        data = normal()
        data['updated_iso'] = NOW.replace(hour=6, minute=5).isoformat()
        for hour, minute in ((12, 15), (13, 59), (14, 0), (14, 59)):
            self.assertIn('公開:stale', inspect_snapshot(data, NOW.replace(hour=hour, minute=minute))[0])
        data['updated_iso'] = NOW.replace(hour=11, minute=22).isoformat()
        self.assertNotIn('公開:stale', inspect_snapshot(data, NOW.replace(hour=14, minute=59))[0])
        self.assertIn('公開:stale', inspect_snapshot(data, NOW.replace(hour=15, minute=0))[0])

    def test_monitor_respects_moved_slots(self):
        data = dict(normal(), check_minutes=[615,900], updated_iso=NOW.replace(hour=10,minute=22).isoformat())
        self.assertEqual(inspect_snapshot(data,NOW), ({},{}))
        self.assertIn("公開:delayed", inspect_snapshot(data,NOW.replace(hour=15))[1])
        self.assertIn("公開:stale", inspect_snapshot(data,NOW.replace(hour=16,minute=0))[0])

    def test_bad_sources_and_conflict(self):
        data = normal()
        data["source_status"].update(ogamaru_next="error: private detail", hahajima_operator="error")
        data["hahajima_status"]["status"] = "東海汽船と補助情報に相違あり（要確認）"
        e, _ = inspect_snapshot(data, NOW)
        for code in ("ogamaru_next", "haha_operator", "haha_conflict"):
            self.assertIn("公開:" + code, e)
        self.assertNotIn("private detail", str(e))

    def test_wrong_departure_and_summary(self):
        data = normal()
        data["hahajima_live_rows"][1].update(departure="26:00", is_alert=True)
        e, _ = inspect_snapshot(data, NOW)
        for code in ("bad_time", "summary_conflict", "summary_alert", "incomplete_normal"):
            self.assertIn("公開:" + code, e)

    def test_night_and_rest(self):
        data = normal()
        data["hahajima_live_rows"] = []
        data["hahajima_status"]["status"] = "運航なし"
        data["source_status"]["hahajima_operator"] = "stale_or_uncertain"
        self.assertFalse(inspect_snapshot(data, NOW)[0])
        night = NOW.replace(hour=3)
        data["updated_iso"] = night.isoformat()
        data["hahajima_status"]["status"] = "確認不能"
        self.assertFalse(inspect_snapshot(data, night)[0])
        data["updated_iso"] = NOW.isoformat()
        self.assertIn("公開:haha_unknown", inspect_snapshot(data, NOW)[0])

    def test_scheduled_rest_rows(self):
        data = normal()
        data["hahajima_status"]["status"] = "運航なし"
        data["source_status"]["hahajima_status"] = "stale_or_uncertain"
        for row in data["hahajima_live_rows"]:
            row.update(departure=None, scheduled_rest=True)
        errors, warnings = inspect_snapshot(data, NOW)
        self.assertFalse(errors)
        self.assertIn("公開:haha_secondary", warnings)
        data["hahajima_live_rows"][0]["scheduled_rest"] = False
        self.assertIn("公開:missing_time", inspect_snapshot(data, NOW)[0])
        data["hahajima_live_rows"][0].update(scheduled_rest=True, departure="07:30")
        self.assertIn("公開:rest_conflict", inspect_snapshot(data, NOW)[0])

    def test_deployment(self):
        repository = normal()
        public = copy.deepcopy(repository)
        public["updated_iso"] = (NOW - timedelta(minutes=50)).isoformat()
        self.assertIn("公開:deploy_lag", inspect_pair(public, repository, NOW, NOW - timedelta(minutes=21))["errors"])
        public["updated_iso"] = repository["updated_iso"]
        public["fingerprint"] = "different"
        self.assertIn("公開:fingerprint", inspect_pair(public, repository, NOW)["errors"])

    def test_new_data_during_deployment_is_not_an_incident(self):
        repository = normal()
        public = copy.deepcopy(repository)
        public["updated_iso"] = (NOW - timedelta(minutes=56)).isoformat()
        report = inspect_pair(public, repository, NOW, NOW - timedelta(seconds=30))
        self.assertNotIn("公開:deploy_lag", report["errors"])
        self.assertIn("公開:deploy_pending", report["warnings"])
        # Further updates must not reset the oldest unpublished commit's timer.
        report = inspect_pair(public, repository, NOW, NOW - timedelta(minutes=21))
        self.assertIn("公開:deploy_lag", report["errors"])
        public["updated_iso"] = repository["updated_iso"]
        self.assertNotIn("公開:deploy_lag", inspect_pair(public, repository, NOW)["errors"])

    def test_issue_96_recovery_waits_for_pages_without_new_stale_alarm(self):
        now = NOW.replace(hour=15, minute=46)
        old = normal()
        old['updated_iso'] = NOW.replace(hour=11, minute=46).isoformat()
        self.assertEqual(set(inspect_pair(old, old, now)['errors']),
                         {'公開:stale', 'リポジトリ:stale'})
        fresh = copy.deepcopy(old)
        fresh['updated_iso'] = NOW.replace(hour=15, minute=55).isoformat()
        committed = NOW.replace(hour=15, minute=55, second=17)
        report = inspect_pair(old, fresh, committed + timedelta(seconds=5), committed)
        self.assertEqual(report['errors'], {})
        self.assertIn('公開:deploy_pending', report['warnings'])
        report = inspect_pair(fresh, fresh, committed + timedelta(minutes=1))
        self.assertEqual(report['errors'], {})
        self.assertEqual(report['warnings'], {})
        # A real publication failure still alarms after the existing 20 minutes.
        report = inspect_pair(old, fresh, committed + timedelta(minutes=21), committed)
        self.assertIn('公開:stale', report['errors'])
        self.assertIn('公開:deploy_lag', report['errors'])
        # A recent commit is not proof of a recent acquisition.
        report = inspect_pair(old, old, now, now - timedelta(seconds=5))
        self.assertIn('リポジトリ:stale', report['errors'])
        self.assertIn('公開:stale', report['errors'])

    def test_unknown_history_does_not_hide_stale_data(self):
        repository = normal()
        public = copy.deepcopy(repository)
        public["updated_iso"] = (NOW - timedelta(minutes=121)).isoformat()
        report = inspect_pair(public, repository, NOW.replace(hour=15, minute=0))
        self.assertIn("公開:stale", report["errors"])
        self.assertIn("公開:deploy_unverified", report["warnings"])

    def test_git_history_preserves_first_unpublished_commit(self):
        repository = normal()
        public = copy.deepcopy(repository)
        public["updated_iso"] = (NOW - timedelta(minutes=60)).isoformat()
        real_check_output = subprocess.check_output
        with tempfile.TemporaryDirectory() as tmp:
            def git(*args, **kwargs):
                return subprocess.run(['git', '-C', tmp, *args], check=True,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs)
            git('init')
            git('config', 'user.name', 'Test')
            git('config', 'user.email', 'test@example.invalid')
            for minutes in (60, 25, 1):
                when = NOW - timedelta(minutes=minutes)
                Path(tmp, 'schedule_data.json').write_text(json.dumps({'updated_iso': when.isoformat()}))
                git('add', 'schedule_data.json')
                git('commit', '-m', 'snapshot', env=dict(os.environ,
                    GIT_AUTHOR_DATE=when.isoformat(), GIT_COMMITTER_DATE=when.isoformat()))
            def in_tmp(command, **kwargs):
                return real_check_output(command, cwd=tmp, **kwargs)
            with patch('schedule_health.subprocess.check_output', side_effect=in_tmp):
                since = pending_publication_since(public, repository)
                self.assertEqual(since, NOW - timedelta(minutes=25))
                self.assertIn('公開:deploy_lag', inspect_pair(public, repository, NOW, since)['errors'])
                public['updated_iso'] = (NOW - timedelta(minutes=25)).isoformat()
                since = pending_publication_since(public, repository)
                self.assertEqual(since, NOW - timedelta(minutes=1))
                self.assertNotIn('公開:deploy_lag', inspect_pair(public, repository, NOW, since)['errors'])

    def test_missing_history_is_inconclusive(self):
        public, repository = normal(), normal()
        public['updated_iso'] = (NOW - timedelta(minutes=60)).isoformat()
        with patch('schedule_health.subprocess.check_output', side_effect=OSError('no git')):
            self.assertIsNone(pending_publication_since(public, repository))

    def test_duplicate_invalid_schema_and_time(self):
        data = normal()
        data["hahajima_live_rows"].append(copy.deepcopy(data["hahajima_live_rows"][0]))
        data["persisted_overrides"] = [{"target_date":"2026-12-01","type":"dep","new_time":"99:99"}]
        e, _ = inspect_snapshot(data, NOW)
        self.assertIn("公開:duplicate_leg", e)
        self.assertIn("公開:oga_time", e)
        self.assertIn("公開:schema", inspect_snapshot(None, NOW)[0])


if __name__ == "__main__":
    unittest.main()

class PlannedReportHealthTests(unittest.TestCase):
    def test_same_normal_completeness_as_updater(self):
        from hahajima_rules import complete_hahajima_report
        for day, directions, rest, complete in [
            ('2026-12-11',['out'],False,True),('2026-12-12',['back'],False,True),
            ('2026-12-13',['out'],False,False),('2026-12-11',['back'],False,False),
            ('2026-12-13',['out','back'],True,True),('2027-05-10',['out'],False,False)]:
            with self.subTest(day=day,directions=directions):
                now=datetime.fromisoformat(day+'T15:00:00+09:00')
                data=normal();data['updated_iso']=now.isoformat()
                data['hahajima_status']['target_date']=day
                data['hahajima_live_rows']=[{'target_date':day,'direction':direction,'departure':'12:00',
                    'cancelled':False,'is_alert':False} for direction in directions]
                if rest:data['hahajima_live_rows'][-1].update(departure=None,scheduled_rest=True)
                self.assertEqual(complete_hahajima_report(data['hahajima_live_rows'],day),complete)
                errors=inspect_snapshot(data,now)[0]
                self.assertEqual('公開:incomplete_normal' not in errors,complete)
