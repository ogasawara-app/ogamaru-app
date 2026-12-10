"""Public serialization must preserve decisions without retaining source prose."""
import copy
import json
import unittest
from datetime import datetime, timedelta
from ogamaru_updater import JST, public_snapshot, confirmed_presentation, compute_fingerprint

NOW = datetime(2026, 11, 30, 14, 59, tzinfo=JST)


def make_snapshot():
    data = {
        'schema_version': 2, 'notice_schema': 1, 'updated_iso': NOW.isoformat(),
        'updated_at': '2026-11-30 14:59 JST',
        'next_summary': '12月1日 父島出港時刻を15時00分から13時00分に変更します。',
        'source_status': {'ogamaru_next': 'ok', 'ogamaru_info': 'ok',
                          'ogamaru_blog_feed': 'ogamaru_blog_feed: ok (2 items)',
                          'hahajima_operator': 'ok', 'hahajima_status': 'ok'},
        'alerts': [{'title': '11月30日ははじま丸の父島発時刻変更について',
                    'body': '父島発を11時00分（母島着13時00分）に変更します。原文保存禁止の目印。',
                    'url': 'https://www.ogasawarakaiun.co.jp/info/?p=test',
                    'target_dates': ['2026-11-30'], 'published_date': '2026-11-30', 'is_alert': True}],
        'unresolved_notices': [],
        'persisted_overrides': [{'target_date': '2026-12-01', 'type': 'dep', 'new_time': '13:00'}],
        'parsed_override': {'target_date': '2026-12-01', 'type': 'dep', 'new_time': '13:00'},
        'cancellations': [{'target_date': '2026-12-05', 'type': 'arr'}],
        'hahajima_status': {'target_date': '2026-11-30', 'status': '父島発 11:00（変更情報あり）', 'is_alert': 'true'},
        'hahajima_live_rows': [
            {'target_date': '2026-11-30', 'direction': 'out', 'departure': '11:00', 'is_alert': True,
             'cancelled': False, 'status': '就航', 'remarks': '天候の都合により運航時刻を変更します。原文保存禁止の目印。'},
            {'target_date': '2026-11-30', 'direction': 'back', 'departure': '14:00', 'is_alert': False,
             'cancelled': False, 'status': '就航', 'remarks': ''}],
        'recent_info': [{'title': '原題保存禁止の目印', 'body': '本文保存禁止の目印'}],
        'notice_history': [{'title': '過去記事'}], 'internal_new_field': '新規内部情報',
    }
    data['confirmed_view'] = confirmed_presentation(data, {}, NOW)
    return data


class PublicSnapshotTests(unittest.TestCase):
    def test_allowlist_nested_snapshot_and_idempotence(self):
        raw = make_snapshot()
        raw['persisted_overrides'][0]['body'] = '禁止本文'
        raw['parsed_override']['title'] = '禁止原題'
        data = public_snapshot(raw, NOW)
        serialized = json.dumps(data, ensure_ascii=False)
        for text in ('保存禁止', '禁止本文', '禁止原題', '新規内部情報', 'next_summary', 'recent_info', 'notice_history', '"body"', '"title"'):
            self.assertNotIn(text, serialized)
        self.assertEqual(data, public_snapshot(data, NOW))
        self.assertEqual(data['confirmed_view']['pending_ships'], [])
        self.assertEqual(data['confirmed_view']['persisted_overrides'][0]['new_time'], '13:00')
        notice = data['confirmed_view']['alerts'][0]
        self.assertEqual((notice['new_departure'], notice['new_arrival']), ('11:00', '13:00'))
        self.assertEqual(notice['confirmed_ships'], ['haha'])
        self.assertEqual(data['confirmed_view']['cancellations'], raw['cancellations'])

    def test_pending_then_failure_then_recovery_with_minimized_previous(self):
        old = public_snapshot(make_snapshot(), NOW)
        raw = make_snapshot()
        raw['updated_iso'] = (NOW + timedelta(minutes=10)).isoformat()
        raw['next_summary'] = '12月1日 父島出港時刻変更、時刻未定。'
        raw['hahajima_live_rows'][0].update(departure=None, is_alert=True)
        raw['alerts'][0]['body'] = '父島発を11時00分（母島着13時00分）に変更する可能性があります。'
        pending = public_snapshot(confirmed_presentation(raw, old, NOW), NOW)
        self.assertEqual(pending['pending_ships'], ['oga', 'haha'])
        self.assertEqual(pending['confirmed_updated_iso'], old['updated_iso'])
        self.assertEqual(pending['hahajima_live_rows'][0]['departure'], '11:00')
        self.assertEqual(pending['alerts'], old['confirmed_view']['alerts'])
        self.assertNotIn('new_departure', public_snapshot(raw, NOW)['alerts'][0])
        failed = public_snapshot(confirmed_presentation({'updated_iso': raw['updated_iso']}, {'confirmed_view': pending}, NOW), NOW)
        self.assertEqual(failed['alerts'], pending['alerts'])
        recovered = make_snapshot()
        recovered['updated_iso'] = raw['updated_iso']
        view = public_snapshot(confirmed_presentation(recovered, {'confirmed_view': failed}, NOW), NOW)
        self.assertEqual(view['pending_ships'], [])
        self.assertEqual(view['confirmed_updated_iso'], raw['updated_iso'])

    def test_past_facts_are_pruned_without_losing_future_dates(self):
        raw = make_snapshot()
        raw['alerts'][0]['target_dates'] = ['2026-11-29', '2026-11-30']
        data = public_snapshot(raw, NOW)
        self.assertEqual(data['alerts'][0]['target_dates'], ['2026-11-30'])
        later = public_snapshot(data, NOW + timedelta(days=2))
        for snapshot in (later, later['confirmed_view']):
            self.assertEqual(snapshot['alerts'], [])
            self.assertEqual(snapshot['persisted_overrides'], [])
            self.assertIsNone(snapshot['parsed_override'])
            self.assertEqual(snapshot['hahajima_live_rows'], [])
            self.assertEqual(snapshot['hahajima_status']['status'], '確認不能')
            self.assertEqual(len(snapshot['cancellations']), 1)

    def test_ambiguity_and_condition_are_preserved(self):
        for remarks, expected in [('同時刻の複数便・異なる情報あり。原文を確認', '同時刻の複数便・異なる情報'),
                                  ('条件付運航（原文保存禁止）', '条件付運航'), ('時刻未定', '要確認')]:
            raw = make_snapshot()
            raw['hahajima_live_rows'][0]['remarks'] = remarks
            clean = public_snapshot(raw, NOW)
            self.assertEqual(clean['hahajima_live_rows'][0]['remarks'], expected)
            self.assertEqual(public_snapshot(clean, NOW), clean)

    def test_text_only_changes_do_not_change_fingerprint(self):
        raw = make_snapshot()
        before = compute_fingerprint(public_snapshot(raw, NOW))
        raw['recent_info'][0]['title'] += '追加文言'
        raw['alerts'][0]['body'] += 'ご案内申し上げます。'
        self.assertEqual(before, compute_fingerprint(public_snapshot(raw, NOW)))


if __name__ == '__main__':
    print(json.dumps(public_snapshot(make_snapshot(), NOW), ensure_ascii=False))
