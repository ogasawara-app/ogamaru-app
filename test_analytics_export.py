import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from scripts.export_analytics import export, validate


def fixture():
    stamp = datetime.now(timezone.utc).isoformat()
    return {'schema': 1, 'timezone': 'Asia/Tokyo', 'generated_at': stamp,
            'measurement_started_at': '2026-12-01T00:00:00Z',
            'population': 'JP browsers with cookies available; excludes opt-out, GPC, DNT and offline-only use',
            'metric': 'browser_ids_not_people', 'periods': [],
            'rolling': [{'days': days, 'start_day': '2026-12-01', 'end_day': '2026-12-13',
                         'opens': 0, 'browsers': 0, 'new_browsers': 0, 'returning_browsers': 0} for days in (7, 30)]}


class ExportTests(unittest.TestCase):
    def test_allowlist(self):
        validate(fixture())
        for field in ('visitor_hash', 'browser_id', 'memo', 'ip'):
            bad = fixture()
            bad[field] = 'must not export'
            with self.assertRaises(ValueError):
                validate(bad)
        bad = fixture()
        bad['rolling'][0]['browser_id'] = 'must not export'
        with self.assertRaises(ValueError):
            validate(bad)

    def test_stale_and_inconsistent_counts(self):
        bad = fixture()
        bad['generated_at'] = '2020-01-01T00:00:00Z'
        with self.assertRaises(ValueError):
            validate(bad)
        bad = fixture()
        bad['rolling'][0]['browsers'] = 1
        with self.assertRaises(ValueError):
            validate(bad)

    @patch('scripts.export_analytics.request_json')
    def test_public_repository_never_receives_report(self, request):
        request.return_value = {'private': False}
        with self.assertRaises(ValueError):
            export('https://analytics.test', 'secret', 'example/reports', 'secret')
        self.assertEqual(request.call_count, 1)

    @patch('scripts.export_analytics.request_json')
    def test_private_export_preserves_sha_and_writes_only_aggregates(self, request):
        request.side_effect = [{'private': True}, fixture(), {'sha': 'existing'}, {}]
        export('https://analytics.test', 'secret', 'example/reports', 'secret')
        args = request.call_args.args
        self.assertTrue(args[0].endswith('/contents/ogacale-analytics/latest.json'))
        self.assertEqual(args[2], 'PUT')
        self.assertEqual(args[3]['sha'], 'existing')

    @patch('scripts.export_analytics.request_json')
    def test_failed_read_does_not_replace_previous_report(self, request):
        request.side_effect = [{'private': True}, RuntimeError('unavailable')]
        with self.assertRaises(RuntimeError):
            export('https://analytics.test', 'secret', 'example/reports', 'secret')
        self.assertEqual(request.call_count, 2)


if __name__ == '__main__':
    unittest.main()
