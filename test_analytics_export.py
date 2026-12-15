import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from scripts.export_analytics import export, validate, oidc_token


def fixture():
    stamp = datetime.now(timezone.utc).isoformat()
    return {'schema': 1, 'timezone': 'Asia/Tokyo', 'generated_at': stamp,
            'measurement_started_at': '2026-12-01T00:00:00Z',
            'population': 'JP browsers with cookies available; excludes opt-out, GPC, DNT and offline-only use',
            'metric': 'browser_ids_not_people', 'periods': [],
            'rolling': [{'days': days, 'start_day': '2026-12-01', 'end_day': '2026-12-13',
                         'opens': 0, 'browsers': 0, 'new_browsers': 0, 'returning_browsers': 0} for days in (7, 30)]}


class ExportTests(unittest.TestCase):
    def test_pwa_schema_and_unmeasured_history(self):
        data = fixture()
        data['schema'] = 2
        data['pwa_measurement_started_at'] = '2026-12-12T15:00:00Z'
        for row in data['rolling']:
            row.update(installs=2, standalone_browsers=1)
        data['periods'] = [{'period': 'day:2026-12-12', 'start_day': '2026-12-12', 'end_day': '2026-12-12',
                            'last_event_at': '2026-12-12T01:00:00Z', 'opens': 1, 'browsers': 1,
                            'new_browsers': 1, 'returning_browsers': 0, 'installs': None, 'standalone_browsers': None}]
        validate(data)
        data['periods'][0]['installs'] = 0
        with self.assertRaises(ValueError):
            validate(data)

    def test_pwa_rejects_identifiers_bad_counts_and_missing_fields(self):
        import copy
        data = fixture()
        data.update(schema=2, pwa_measurement_started_at='2026-12-12T15:00:00Z')
        for row in data['rolling']:
            row.update(installs=0, standalone_browsers=0)
        for value in [None, -1, True, '1', 1.5]:
            bad = copy.deepcopy(data)
            bad['rolling'][0]['installs'] = value
            with self.assertRaises(ValueError):
                validate(bad)
        bad = copy.deepcopy(data)
        bad['rolling'][0]['visitor_hash'] = 'do-not-export'
        with self.assertRaises(ValueError):
            validate(bad)
        bad = copy.deepcopy(data)
        del bad['rolling'][0]['standalone_browsers']
        with self.assertRaises(ValueError):
            validate(bad)
        data['pwa_measurement_started_at'] = None
        with self.assertRaises(ValueError):
            validate(data)
        for row in data['rolling']:
            row.update(installs=None, standalone_browsers=None)
        validate(data)

    @patch('scripts.export_analytics.request_json')
    def test_oidc_audience_and_request_credential(self, request):
        request.return_value = {'value': 'ephemeral-test-token'}
        with patch.dict('os.environ', {'ACTIONS_ID_TOKEN_REQUEST_URL': 'https://vstoken.actions.githubusercontent.com/token?api-version=2.0',
                                      'ACTIONS_ID_TOKEN_REQUEST_TOKEN': 'job-request-token'}):
            self.assertEqual(oidc_token('https://analytics.test'), 'ephemeral-test-token')
        self.assertIn('audience=https%3A%2F%2Fanalytics.test', request.call_args.args[0])
        self.assertEqual(request.call_args.args[1], 'job-request-token')

    @patch('scripts.export_analytics.request_json')
    def test_oidc_rejects_untrusted_request_destination(self, request):
        for url in ['https://evil.test/token', 'http://vstoken.actions.githubusercontent.com/token',
                    'https://vstoken.actions.githubusercontent.com.evil.test/token']:
            with patch.dict('os.environ', {'ACTIONS_ID_TOKEN_REQUEST_URL': url}):
                with self.assertRaises(ValueError):
                    oidc_token('https://analytics.test')
        request.assert_not_called()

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
