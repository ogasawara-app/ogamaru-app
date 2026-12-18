"""Replay delayed, repeated and skipped GitHub wake-ups without network access."""
import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from schedule_timing import JST, latest_slot, update_needed, daytime


class ScheduleTimingTests(unittest.TestCase):
    def test_normal_day_fetches_only_four_times(self):
        now = datetime(2026, 12, 14, tzinfo=JST)
        snapshot = {'updated_iso': '2026-12-13T18:07:00+09:00'}
        fetched = []
        for hour in range(24):
            for minute in (7, 22, 37, 52):
                check = now.replace(hour=hour, minute=minute)
                if update_needed(snapshot, check):
                    fetched.append((hour, minute))
                    snapshot['updated_iso'] = check.isoformat()
        self.assertEqual(fetched, [(6, 7), (11, 22), (14, 7), (18, 7)])

    def test_daytime_gates_are_validated_and_shared(self):
        for bad in ([0, 0], [600], "secret", [600, 860], [570, 930], [None, 810], [600, 840.0]):
            self.assertEqual(daytime({"check_minutes": bad}), (675, 840))
        now = datetime(2026, 12, 14, 10, 45, tzinfo=JST)
        data = {"check_minutes":[645,900], "updated_iso":"2026-12-14T06:07:00+09:00"}
        self.assertFalse(update_needed(data, now-timedelta(seconds=1)))
        self.assertTrue(update_needed(data, now.astimezone(timezone.utc)))
        data['updated_iso']=now.isoformat()
        self.assertFalse(update_needed(data, now.replace(hour=14)))
        self.assertTrue(update_needed(data, now.replace(hour=15, minute=0)))

    def test_backup_runs_when_primary_is_missing_and_late_primary_skips(self):
        snapshot = {'updated_iso': '2026-12-14T10:07:00+09:00'}
        backup = datetime(2026, 12, 14, 14, 27, tzinfo=JST)
        self.assertTrue(update_needed(snapshot, backup))
        snapshot['updated_iso'] = backup.isoformat()
        for hour, minute in ((14, 47), (15, 54), (17, 47)):
            self.assertFalse(update_needed(snapshot, backup.replace(hour=hour, minute=minute)))
        self.assertTrue(update_needed(snapshot, backup.replace(hour=18, minute=7)))

    def test_delayed_run_catches_latest_slot_without_replaying_old_slots(self):
        now = datetime(2026, 12, 14, 15, 54, tzinfo=JST)
        snapshot = {'updated_iso': '2026-12-13T18:07:00+09:00'}
        self.assertEqual(latest_slot(now), now.replace(hour=14, minute=0))
        self.assertTrue(update_needed(snapshot, now))
        snapshot['updated_iso'] = now.isoformat()
        self.assertFalse(update_needed(snapshot, now + timedelta(minutes=1)))

    def test_utc_and_midnight_use_previous_evening(self):
        now = datetime(2026, 12, 13, 22, 7, tzinfo=timezone.utc)
        self.assertEqual(latest_slot(now).isoformat(), '2026-12-14T06:00:00+09:00')
        before = datetime(2026, 12, 14, 5, 59, tzinfo=JST)
        self.assertEqual(latest_slot(before).isoformat(), '2026-12-13T18:00:00+09:00')
        self.assertFalse(update_needed({'updated_iso': '2026-12-13T18:07:00+09:00'}, before))

    def test_pending_confirmations_do_not_cause_repeat_fetches(self):
        now = datetime(2026, 12, 14, 14, 27, tzinfo=JST)
        snapshot = {'updated_iso': '2026-12-14T14:07:00+09:00',
                    'confirmed_view': {'confirmed_updated_iso': '2026-12-13T18:07:00+09:00',
                                       'pending_ships': ['haha']},
                    'source_status': {'hahajima_operator': 'stale_or_uncertain'}}
        self.assertFalse(update_needed(snapshot, now))

    def test_missing_invalid_and_future_timestamps(self):
        now = datetime(2026, 12, 14, 14, 27, tzinfo=JST)
        for value in (None, 'bad', '2026-12-14T14:07:00'):
            self.assertTrue(update_needed({'updated_iso': value}, now))
        with self.assertRaises(ValueError):
            update_needed({'updated_iso': (now + timedelta(days=1)).isoformat()}, now)
        with self.assertRaises(ValueError):
            update_needed([], now)

    def test_cli_emits_gate_without_modifying_snapshot(self):
        script = Path(__file__).with_name('schedule_timing.py').resolve()
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = Path(tmp, 'schedule_data.json')
            output = Path(tmp, 'output')
            content = json.dumps({'updated_iso': '2000-01-01T00:00:00+09:00', 'confirmed_view': {'keep': True}})
            snapshot.write_text(content)
            result = subprocess.run(['python', str(script)], cwd=tmp, capture_output=True,
                                    env=dict(os.environ, GITHUB_OUTPUT=str(output)))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(output.read_text(), 'needed=true\n')
            self.assertEqual(snapshot.read_text(), content)
            snapshot.write_text('{invalid')
            output.write_text('')
            result = subprocess.run(['python', str(script)], cwd=tmp, capture_output=True,
                                    env=dict(os.environ, GITHUB_OUTPUT=str(output)))
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(output.read_text(), '')
            self.assertEqual(snapshot.read_text(), '{invalid')


if __name__ == '__main__':
    unittest.main()
