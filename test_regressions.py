import unittest
from datetime import datetime
from ogamaru_updater import *
from hahajima_rules import planned_hahajima_directions, planned_hahajima_times

NOW = datetime(2026, 11, 28, tzinfo=JST)
class RegressionTests(unittest.TestCase):
    def test_tokyo_not_chichi(self):
        self.assertIsNone(first_time_change(extract_schedule_updates('12月1日の東京出港時刻を11時00分から13時00分に変更します。', NOW)))
    def test_multi_date(self):
        data = extract_schedule_updates('次のおがさわら丸の運航は、11/27(金) 東京 11時00分発、12/1(火) 父島 15時00分発 の予定です。', NOW)
        self.assertEqual(data, [{'target_date':'2026-12-01','type':'dep','new_time':'15:00'}])
    def test_restore(self):
        old = extract_schedule_updates('12月1日の父島出港時刻を15時00分から13時00分に変更します。', NOW)
        new = extract_schedule_updates('12月1日の父島出港時刻を13時00分から15時00分に変更します。', NOW)
        self.assertEqual(merge_persisted_overrides(old,new,'2026-11-28')[0]['new_time'],'15:00')
    def test_ambiguous(self):
        self.assertEqual(extract_schedule_updates('12月1日の父島出港時刻を13時00分に変更する可能性があります。', NOW),[])
    def test_cancel(self):
        self.assertEqual(extract_cancellations('12月1日の父島出港便は欠航です。', NOW),[{'target_date':'2026-12-01','type':'dep'}])
        self.assertEqual(extract_cancellations('12月1日の東京出港便は欠航です。', NOW),[])
        self.assertEqual(extract_cancellations('12月1日の父島出港便は欠航の可能性があります。', NOW),[])
    def test_no_service(self):
        self.assertEqual(parse_hahajima_status('<div>母島 沖港 <img alt="本日の運航なし"></div>')['status'],'運航なし')
    def test_year_boundary(self):
        self.assertEqual(extract_schedule_updates('1月2日の父島出港時刻を13時00分に変更します。', NOW)[0]['target_date'],'2027-01-02')
    def test_source_failure(self):
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        import ogamaru_updater as updater
        import sys
        with TemporaryDirectory() as tmp:
            output = Path(tmp)/'schedule.json'
            with patch.object(updater,'fetch_html',side_effect=URLError('test')), patch.object(sys,'argv',['updater','--output',str(output)]), patch.dict(os.environ, {'LINE_CHANNEL_ACCESS_TOKEN':'','WEBHOOK_URL':''}):
                self.assertEqual(updater.main(),0)
            data=json.loads(output.read_text())
            self.assertNotEqual(data['source_status']['ogamaru_next'],'ok')
            self.assertEqual(data['hahajima_status']['status'],'確認不能')
            self.assertEqual(data['persisted_overrides'],[])

class MorningAcquisitionTests(unittest.TestCase):
    def test_failed_retry_is_persisted_and_regular_fetch_resets_it(self):
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        import ogamaru_updater as updater
        from schedule_timing import update_needed
        from schedule_health import inspect_snapshot
        import sys
        with TemporaryDirectory() as tmp:
            output = Path(tmp)/'schedule.json'
            with patch.object(updater, 'fetch_html', side_effect=URLError('test')), \
                 patch.object(sys, 'argv', ['updater','--output',str(output)]), \
                 patch.dict(os.environ, {'LINE_CHANNEL_ACCESS_TOKEN':'','WEBHOOK_URL':''}), \
                 patch.object(updater, 'datetime', wraps=datetime) as clock:
                data = {}
                for hour, minute in ((6,7), (8,7), (11,22)):
                    now = datetime(2026, 12, 18, hour, minute, tzinfo=JST)
                    self.assertTrue(update_needed(data, now))
                    clock.now.return_value = now
                    self.assertEqual(updater.main(), 0)
                    data = json.loads(output.read_text())
                    self.assertEqual(data.get('morning_retry', False), hour == 8)
                    self.assertFalse(update_needed(data, now.replace(minute=47)))
                    self.assertEqual(bool(inspect_snapshot(data, now)[0]), hour != 6)
                    self.assertEqual(data['confirmed_view']['pending_ships'], ['oga','haha'])


class FetchRetryTests(unittest.TestCase):
    def test_temporary_failure_then_success(self):
        from unittest.mock import patch, MagicMock
        import ogamaru_updater as updater
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = '正常'.encode('utf-8')
        response.headers.get_content_charset.return_value = 'utf-8'
        with patch.object(updater, 'urlopen', side_effect=[URLError('temporary'), response]) as request, patch.object(updater.time, 'sleep') as sleep:
            self.assertEqual(updater.fetch_html('https://example.org/'), '正常')
            self.assertEqual(request.call_count, 2)
            sleep.assert_called_once_with(1)

    def test_permanent_http_error_not_retried(self):
        from unittest.mock import patch
        import ogamaru_updater as updater
        error = HTTPError('https://example.org/', 429, 'Too Many Requests', {}, None)
        with patch.object(updater, 'urlopen', side_effect=error) as request, patch.object(updater.time, 'sleep') as sleep:
            with self.assertRaises(HTTPError):
                updater.fetch_html('https://example.org/')
            self.assertEqual(request.call_count, 1)
            sleep.assert_not_called()

    def test_retry_exhaustion(self):
        from unittest.mock import patch
        import ogamaru_updater as updater
        with patch.object(updater, 'urlopen', side_effect=TimeoutError('test')) as request, patch.object(updater.time, 'sleep') as sleep:
            with self.assertRaises(TimeoutError):
                updater.fetch_html('https://example.org/')
            self.assertEqual(request.call_count, 3)
            self.assertEqual(sleep.call_count, 2)

class NoticeTests(unittest.TestCase):
    def item(self, title, body='', published='2026-11-09'):
        return {'title':title,'body':body,'published_date':published,'is_alert':True,'url':'https://example.org/'}
    def test_old_notice_current_summary_separate(self):
        old = self.item('台風32号による運航変更','11月10日の父島出港時刻を14時00分に変更します。')
        active, unresolved, past = classify_notices([old], NOW)
        self.assertEqual(active,[]); self.assertEqual(unresolved,[])
        self.assertEqual(past[0]['target_dates'],['2026-11-10'])
    def test_future_notice(self):
        a,u,p = classify_notices([self.item('12月1日の父島出港便は欠航です。')],NOW)
        self.assertEqual(a[0]['target_dates'],['2026-12-01']); self.assertEqual(u+p,[])
    def test_unknown_date(self):
        a,u,p = classify_notices([self.item('台風による運航変更')],NOW)
        self.assertEqual(a+p,[]); self.assertEqual(len(u),1)
    def test_open_ended(self):
        a,u,p = classify_notices([self.item('11月10日以降の運航は当面変更します')],NOW)
        self.assertEqual(a+p,[]); self.assertEqual(len(u),1)
    def test_without_publication_year(self):
        a,u,p = classify_notices([self.item('11月10日の父島出港便は欠航です。',published=None)],NOW)
        self.assertEqual(a+p,[]); self.assertEqual(len(u),1)
    def test_published_not_modified(self):
        items=[dict(self.item("11月10日の父島出港便は欠航です。",published="2026-11-09"),modified_date="2026-11-28")]
        self.assertEqual(len(classify_notices(items,NOW)[2]),1)

class RangeTests(unittest.TestCase):
    item = NoticeTests.item
    # Regression: the real screenshot's abbreviated date range and sailing hours.
    def test_abbreviated_range(self):
        a,u,p = classify_notices([self.item('11/3-4のははじま丸の運航について','ははじま丸は台風３１号の影響により、次のとおりスケジュール変更します。11月3日 父島発 07：30 ～ 母島着 09：30 ※変更なし','2026-11-01')],NOW)
        self.assertEqual(a+u,[]); self.assertEqual(p[0]['target_dates'],['2026-11-03','2026-11-04'])
    def test_month_range(self):
        a,u,p = classify_notices([self.item('11/29～12/2の運航変更')],NOW)
        self.assertEqual(a[0]['target_dates'],['2026-11-29','2026-11-30','2026-12-01','2026-12-02'])
    def test_year_range(self):
        a,u,p = classify_notices([self.item('12月31日から1月2日までの運航変更',published='2026-12-01')],NOW)
        self.assertEqual(a[0]['target_dates'],['2026-12-31','2027-01-01','2027-01-02'])
    def test_range_crossing_today(self):
        a,u,p = classify_notices([self.item('11月27日～30日の運航変更')],NOW)
        self.assertEqual(a[0]['target_dates'],['2026-11-27','2026-11-28','2026-11-29','2026-11-30'])
    def test_time_range(self):
        a,u,p = classify_notices([self.item('11月3日 父島発 07:30 ～ 09:30 に変更')],NOW)
        self.assertEqual(a+u,[]); self.assertEqual(p[0]['target_dates'],['2026-11-03'])
    def test_invalid_range(self):
        a,u,p = classify_notices([self.item('11/30-31の運航変更')],NOW)
        self.assertEqual(a+p,[]); self.assertEqual(len(u),1)
    def test_fullwidth_range(self):
        a,u,p = classify_notices([self.item('１１／３－４の運航変更')],NOW)
        self.assertEqual(a+u,[]); self.assertEqual(p[0]['target_dates'],['2026-11-03','2026-11-04'])
    def test_unbounded_range(self):
        a,u,p = classify_notices([self.item('11月10日から当面運航変更')],NOW)
        self.assertEqual(a+p,[]); self.assertEqual(len(u),1)

    def test_real_hahajima_notice_november_30(self):
        item = self.item("11/3-4のははじま丸の運航について", "ははじま丸は台風３１号の影響により、次のとおりスケジュール変更します。ただし、台風の動向、及びおがさわら丸の運航により再変更となる場合がありますのでご注意ください。11月3日　父島発 07：30　～　母島着 09：30　※変更なし　　　　  母島発 10：00　～　父島着 1...", '2026-11-01')
        a,u,p = classify_notices([item], NOW.replace(day=30))
        self.assertEqual(a+u, [])
        self.assertEqual(p[0]['target_dates'], ['2026-11-03','2026-11-04'])


class HahajimaOperatorTests(unittest.TestCase):
    now = datetime(2026,11,30,8,26,tzinfo=JST)
    def fixture(self, day=30, time='11:00', status='就航', remarks='海上不良に伴い運航時刻が変更になります'):
        return f'<h3>母島行き</h3><p>2026年11月{day}日（月）6:38 現在 運航状況</p><table><tr><td>{time}</td><td>父島発</td><td>客船 ははじま丸</td><td>沖港</td><td>{status}</td><td>{remarks}</td></tr></table>'
    def test_changed_even_when_operating(self):
        rows=parse_hahajima_operator(self.fixture(),self.now)
        self.assertEqual(len(rows),1)
        self.assertTrue(rows[0]['is_alert'])
        self.assertEqual(rows[0]['departure'],'11:00')
        self.assertEqual(rows[0]['direction'],'out')
        h=summarize_hahajima(rows,{'status':'通常運航','is_alert':'false'},True,{},self.now)
        self.assertEqual(h['is_alert'],'true')
        self.assertIn('11:00',h['status'])
    def test_dated_remarks_do_not_change_today(self):
        now = datetime(2026,12,18,14,5,tzinfo=JST)
        def parse(note, status="就航", clock="14:00"):
            html = self.fixture(time=clock,status=status,remarks=note).replace(
                "2026年11月30日（月）6:38","2026年12月18日（金）12:30").replace("父島発","父島行")
            return parse_hahajima_operator(html,now)
        future = "12/19（土）母島12:00発に変更になります。"
        for note in [future,"１２月１９日 母島発を変更","明日は欠航","1/1は運休"]:
            with self.subTest(note=note):
                rows = parse(note)
                self.assertEqual(rows[0]["departure"],"14:00")
                self.assertFalse(rows[0]["is_alert"])
                self.assertEqual(summarize_hahajima(rows,{},False,{},now)["status"],"通常運航")
        for note in ["12/18 母島発を変更", "12/17〜12/19 欠航", "本日は条件付。" + future,
                     future+"本日は時刻変更", "12/19は欠航、本日は条件付", "時刻変更"]:
            with self.subTest(note=note):
                self.assertTrue(parse(note)[0]["is_alert"])
        self.assertTrue(parse(future, "欠航")[0]["cancelled"])
        self.assertEqual(parse(future, clock="13:00")[0]["departure"],"13:00")
    def test_haha_calendar_across_new_year(self):
        now = datetime(2026, 12, 31, 19, tzinfo=JST)
        note = "1月1日・2日は海上模様悪化が見込まれるため10:30発に変更いたします。"
        html = self.fixture(time="14:00", remarks=note).replace("父島発", "父島行").replace(
            "2026年11月30日（月）6:38", "2026年12月31日（木）18:10")
        advance = []
        rows = parse_hahajima_operator(html, now, advance)
        self.assertFalse(rows[0]["is_alert"])
        self.assertEqual(rows[0]["departure"], "14:00")
        changes = haha_calendar_changes({}, {"hahajima_live_rows":rows}, advance, now)
        self.assertEqual(changes, [dict(target_date=d, direction="back", departure="10:30", cancelled=False)
                                  for d in ("2027-01-01", "2027-01-02")])
        changes[0]["remarks"] = "非公開"
        previous = public_snapshot({"haha_calendar_changes":changes}, now)
        self.assertNotIn("非公開", str(previous))
        first = now + timedelta(days=1)
        second = first + timedelta(days=1)
        saved = haha_calendar_changes(previous, {}, [], first)
        self.assertEqual(saved, previous["haha_calendar_changes"])
        changed = dict(saved[1], departure="11:00")
        def update(row):
            return haha_calendar_changes(previous, {"hahajima_live_rows":[row]}, [], second)
        self.assertEqual(update(changed), [saved[0], changed])
        self.assertEqual(update(dict(changed, departure="12:00")), [saved[0]])
        self.assertTrue(update(dict(changed, cancelled=True))[1]["cancelled"])
        conflict = dict(advance[0], departure="11:30")
        self.assertEqual(haha_calendar_changes({}, {}, advance+[conflict], now), saved[1:])
        self.assertTrue(dated_haha_change("明日は欠航です", "back", now)[0]["cancelled"])
        self.assertEqual(dated_haha_change("１月１日（金）母島１０：３０発に変更になります", "back", now)[0]["departure"], "10:30")
        for text in ("1月1日〜2日は10:30発に変更", "1月1日父島発は10:30に変更", "1月1日10:30発に変更の可能性",
                     "1月1日は欠航の場合10:30発に変更", "1月1日は25:30発に変更", "1月3日は10:30発に変更",
                     "1月1日11:00または12:00発に変更", "1月1日10:30に判断", "1月1日帰港後に変更"):
            self.assertFalse(dated_haha_change(text, "back", now), text)

    def test_old_page_not_current(self):
        self.assertEqual(parse_hahajima_operator(self.fixture(day=29),self.now),[])
        self.assertEqual(summarize_hahajima([],{'status':'通常運航'},False,{},self.now)['status'],'確認不能')
    def test_cancel_and_unknown(self):
        rows=parse_hahajima_operator(self.fixture(status='欠航',remarks='海上不良'),self.now)
        self.assertTrue(rows[0]['cancelled'])
        self.assertIsNone(rows[0]['departure'])
        self.assertEqual(parse_hahajima_operator(self.fixture(status='---',remarks=''),self.now),[])
    def test_scheduled_rest_is_not_a_change(self):
        html=self.fixture(time='---',status='---',remarks='運休日')
        rows=parse_hahajima_operator(html+html.replace('父島発','父島行'),self.now)
        self.assertEqual(len(rows),2)
        self.assertTrue(all(r['scheduled_rest'] and not r['is_alert'] and not r['cancelled'] for r in rows))
        old={'target_date':'2026-11-30','is_alert':'true','status':'父島発 変更情報あり／母島発 変更情報あり','published_at':rows[0]['published_at']}
        self.assertEqual(summarize_hahajima(rows,{},False,old,self.now)['status'],'運航なし')
        self.assertEqual(summarize_hahajima(rows,{},False,old,self.now)['is_alert'],'false')
        conflict=parse_hahajima_operator(self.fixture(time='---',status='欠航',remarks='運休日'),self.now)
        self.assertTrue(conflict[0]['is_alert'])
        self.assertTrue(conflict[0]['cancelled'])
    def test_decorated_scheduled_rest(self):
        for label in ['【運休日】', '[運休日]', '［運休日］', '【 運休日 】']:
            with self.subTest(label=label):
                html=self.fixture(time='---',status='---',remarks=label)
                rows=parse_hahajima_operator(html+html.replace('父島発','父島行'),self.now)
                self.assertEqual(len(rows),2)
                self.assertTrue(all(r['scheduled_rest'] and not r['is_alert'] for r in rows))
                old={'target_date':'2026-11-30','is_alert':'true','status':'父島発 変更情報あり／母島発 変更情報あり','published_at':rows[0]['published_at']}
                self.assertEqual(summarize_hahajima(rows,{},False,old,self.now)['is_alert'],'false')
        for status,remarks in [('欠航','【運休日】'),('---','【運休日】臨時変更'),('---','【運休日】荒天のため運休')]:
            rows=parse_hahajima_operator(self.fixture(time='---',status=status,remarks=remarks),self.now)
            self.assertTrue(rows[0]['is_alert'])
            self.assertFalse(rows[0]['scheduled_rest'])

    def test_return_direction_and_other_ship(self):
        html=self.fixture().replace('父島発','父島行')
        self.assertEqual(parse_hahajima_operator(html,self.now)[0]['direction'],'back')
        self.assertEqual(parse_hahajima_operator(html.replace('ははじま丸','あおがしま丸'),self.now),[])
    def test_old_alert_preserved_only_today(self):
        old={'status':'時刻変更','target_date':'2026-11-30','is_alert':'true'}
        self.assertTrue(summarize_hahajima([],{},False,old,self.now)['stale'])
        old['target_date']='2026-11-29'
        self.assertEqual(summarize_hahajima([],{},False,old,self.now)['status'],'確認不能')


    def test_operator_primary_without_metro(self):
        html=self.fixture(remarks='')+self.fixture(time='14:00',remarks='').replace('父島発','父島行')
        rows=parse_hahajima_operator(html,self.now)
        self.assertEqual(len(rows),2)
        self.assertEqual(summarize_hahajima(rows,{},False,{},self.now)['status'],'通常運航')
        self.assertEqual(summarize_hahajima(rows,{'status':'時刻変更','is_alert':'true'},True,{},self.now)['is_alert'],'true')
        self.assertEqual(summarize_hahajima(rows[:1],{},False,{},self.now)['status'],'確認不能')
    def test_prior_alert_not_cleared_by_same_timestamp(self):
        html=self.fixture(remarks='')+self.fixture(time='14:00',remarks='').replace('父島発','父島行')
        rows=parse_hahajima_operator(html,self.now)
        old={'target_date':'2026-11-30','is_alert':'true','published_at':rows[0]['published_at']}
        self.assertTrue(summarize_hahajima(rows,{},False,old,self.now)['stale'])
        old['published_at']='2026-11-30T06:00:00+09:00'
        self.assertEqual(summarize_hahajima(rows,{},False,old,self.now)['status'],'通常運航')

if __name__ == '__main__': unittest.main()

class ConfirmedPresentationTests(unittest.TestCase):
    now = datetime(2026,12,9,18,0,tzinfo=JST)
    def fixture(self):
        return {'updated_iso':self.now.isoformat(),'next_summary':'12/14(月) 父島 15時00分発 の予定です。',
                'source_status':{'ogamaru_next':'ok','ogamaru_info':'ok','hahajima_operator':'ok'},
                'alerts':[],'unresolved_notices':[],'cancellations':[], 'persisted_overrides':[],
                'hahajima_status':{'target_date':'2026-12-09','status':'通常運航','is_alert':'false'},
                'hahajima_live_rows':[{'direction':'out','target_date':'2026-12-09','departure':'11:00','is_alert':False,'cancelled':False},
                                      {'direction':'back','target_date':'2026-12-09','departure':'14:00','is_alert':False,'cancelled':False}]}
    def test_pending_keeps_confirmed_time_and_sailing(self):
        old=self.fixture();old['confirmed_view']=confirmed_presentation(old,{},self.now)
        new=self.fixture();new['updated_iso']=(self.now+timedelta(minutes=10)).isoformat()
        new['next_summary']='12/14 父島出港時刻を変更します。時刻未定。'
        new['hahajima_live_rows'][0].update(departure=None,is_alert=True)
        new['hahajima_status'].update(status='父島発 変更情報あり',is_alert='true')
        v=confirmed_presentation(new,old,self.now)
        self.assertEqual(v['pending_ships'],['oga','haha'])
        self.assertEqual(v['confirmed_updated_iso'],old['updated_iso'])
        self.assertEqual(v['next_summary'],old['next_summary'])
        self.assertEqual(v['hahajima_live_rows'][0]['departure'],'11:00')
        # Recovery must not remain stuck on the old timestamp.
        old2={**new,'confirmed_view':v};recovered=self.fixture();recovered['updated_iso']=new['updated_iso']
        recovered['hahajima_live_rows'][0].update(departure='12:00',is_alert=True)
        recovered['hahajima_status'].update(status='父島発 12:00（変更情報あり）',is_alert='true')
        v=confirmed_presentation(recovered,old2,self.now)
        self.assertEqual(v['pending_ships'],[])
        self.assertEqual(v['confirmed_updated_iso'],new['updated_iso'])
        self.assertEqual(v['hahajima_live_rows'][0]['departure'],'12:00')
    def test_failure_does_not_advance_confirmation(self):
        old=self.fixture();new=self.fixture();new['source_status']={};new['updated_iso']=(self.now+timedelta(minutes=10)).isoformat()
        v=confirmed_presentation(new,old,self.now)
        self.assertEqual(v['confirmed_updated_iso'],old['updated_iso'])
        self.assertEqual(v['hahajima_live_rows'],old['hahajima_live_rows'])
    def test_first_failure_has_no_false_confirmation(self):
        v=confirmed_presentation({'updated_iso':self.now.isoformat()}, {}, self.now)
        self.assertIsNone(v['confirmed_updated_iso'])
        self.assertEqual(v['alerts'],[])
    def test_confirmed_cancellation_survives_other_uncertainty(self):
        old=self.fixture();new=self.fixture();new['updated_iso']=(self.now+timedelta(minutes=10)).isoformat()
        new['unresolved_notices']=[{'title':'おがさわら丸・ははじま丸の時刻未定'}]
        new['cancellations']=[{'target_date':'2026-12-14','type':'dep'}]
        new['hahajima_live_rows'][0].update(departure=None,cancelled=True,is_alert=True)
        v=confirmed_presentation(new,old,self.now)
        self.assertEqual(v['cancellations'],new['cancellations'])
        self.assertTrue(v['hahajima_live_rows'][0]['cancelled'])
        self.assertEqual(v['confirmed_updated_iso'],old['updated_iso'])
    def test_notice_requires_new_time_not_old_time(self):
        n={'title':'12月14日おがさわら丸の運航時刻変更','target_dates':['2026-12-14'],'body':'父島出港時刻を15時00分から13時00分に変更します。'}
        self.assertTrue(confirmed_notice(n,'oga',self.now))
        n['body']='父島出港時刻は15時00分の予定でしたが変更後の時刻は未定です。'
        self.assertFalse(confirmed_notice(n,'oga',self.now))
        n={'title':'ははじま丸の変更','target_dates':['2026-12-09'],'body':'父島発を11時00分（母島着13時00分）に変更します。'}
        self.assertTrue(confirmed_notice(n,'haha',self.now))
        n['body']='父島発11時00分を変更します。新しい時刻は決まり次第掲載。'
        self.assertFalse(confirmed_notice(n,'haha',self.now))

class OneWayConfirmationTests(unittest.TestCase):
    def row(self, day, direction='out', **changes):
        return {'target_date':day, 'direction':direction, 'departure':'12:00',
                'is_alert':False, 'cancelled':False, 'scheduled_rest':False,
                'published_at':day+'T08:00:00+09:00', **changes}

    def test_one_way_and_missing_round_trip_reports(self):
        for day, direction, expected in [
            ('2026-12-11','out','通常運航'), ('2026-12-12','back','通常運航'),
            ('2026-12-11','back','確認不能'), ('2026-12-12','out','確認不能'),
            ('2026-12-13','out','確認不能'), ('2026-12-14','back','確認不能'),
            ('2026-12-09','out','確認不能'), ('2027-05-11','out','確認不能')]:
            with self.subTest(day=day,direction=direction):
                now=datetime.fromisoformat(day+'T15:00:00+09:00')
                self.assertEqual(summarize_hahajima([self.row(day,direction)],{},False,{},now)['status'],expected)

    def test_confirmed_timestamp_advances_for_both_one_way_days(self):
        for day, direction in [('2026-12-11','out'),('2026-12-12','back')]:
            now=datetime.fromisoformat(day+'T15:00:00+09:00')
            rows=[self.row(day,direction)]
            data={'updated_iso':now.isoformat(), 'source_status':{'ogamaru_next':'ok','ogamaru_info':'ok','hahajima_operator':'ok'},
                  'hahajima_live_rows':rows, 'hahajima_status':summarize_hahajima(rows,{},False,{},now)}
            view=confirmed_presentation(data,{},now)
            self.assertEqual(view['pending_ships'],[])
            self.assertEqual(view['confirmed_updated_iso'],now.isoformat())
            self.assertEqual(public_snapshot({'confirmed_view':view},now)['confirmed_view']['haha_confirmed_iso'],now.isoformat())

    def test_rest_direction_counts_but_unknown_does_not(self):
        now=datetime(2026,12,13,15,tzinfo=JST)
        rows=[self.row('2026-12-13'),self.row('2026-12-13','back',departure=None,scheduled_rest=True)]
        self.assertEqual(summarize_hahajima(rows,{},False,{},now)['status'],'通常運航')
        rows[1]['scheduled_rest']=False
        self.assertEqual(summarize_hahajima(rows,{},False,{},now)['status'],'確認不能')

    def test_one_way_does_not_hide_conflicts_or_previous_alerts(self):
        now=datetime(2026,12,11,15,tzinfo=JST)
        rows=[self.row('2026-12-11')]
        self.assertEqual(summarize_hahajima(rows,{'is_alert':'true','status':'欠航'},True,{},now)['is_alert'],'true')
        old={'target_date':'2026-12-11','is_alert':'true','status':'母島発 臨時便変更','published_at':'2026-12-11T07:00:00+09:00'}
        self.assertTrue(summarize_hahajima(rows,{},False,old,now)['stale'])
        rows[0].update(cancelled=True,is_alert=True,departure=None)
        self.assertIn('欠航',summarize_hahajima(rows,{},False,{},now)['status'])

    def test_missing_timetable_fails_closed(self):
        from unittest.mock import patch
        with patch.object(Path,'read_text',side_effect=OSError):
            self.assertIsNone(planned_hahajima_directions('2026-12-11'))

    def test_planned_directions_match_calendar_across_coverage(self):
        import subprocess
        script = r"""
const fs=require('fs'),vm=require('vm');
const html=fs.readFileSync('index.html','utf8');
const app=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(x=>x[1]).sort((a,b)=>b.length-a.length)[0];
const ctx=vm.createContext({console,document:{addEventListener(){}}});
vm.runInContext(app.split('// 5. Event Listeners & Init')[0]+`
const result={};
for(let d=new Date('2026-11-26T12:00:00Z'); d<=new Date('2027-05-02T12:00:00Z'); d.setUTCDate(d.getUTCDate()+1)){
 const day=d.toISOString().slice(0,10), h=getDayInfo(day).haha;
 result[day]=h.status==='unknown'?null:Object.fromEntries(['out','back'].filter(k=>h[k]).map(k=>[k,h[k].split(' ')[0].padStart(5,'0')]));
}
console.log(JSON.stringify(result));`,ctx);
"""
        actual=json.loads(subprocess.check_output(['node','-e',script],text=True))
        for day, directions in actual.items():
            self.assertEqual(planned_hahajima_times(day),directions,day)
            self.assertEqual(planned_hahajima_directions(day),None if directions is None else set(directions),day)

class HahajimaRecoveryTests(unittest.TestCase):
    def report(self, day, hour, entries):
        now=datetime.fromisoformat(f'{day}T{hour:02d}:00:00+09:00')
        stamp=f'{now.year}年{now.month}月{now.day}日 {hour}:00 現在 運航状況'
        html='<p>'+stamp+'</p><table>'+''.join(
            f'<tr><td>{time}</td><td>{port}</td><td>ははじま丸</td><td>沖港</td><td>{status}</td><td>{remarks}</td></tr>'
            for time,port,status,remarks in entries)+'</table>'
        return now, parse_hahajima_operator(html,now)

    def snapshot(self, day, hour, entries, previous=None):
        now, rows=self.report(day,hour,entries)
        previous=previous or {}
        prior=previous.get('confirmed_view',previous)
        h=summarize_hahajima(rows,{},False,prior.get('hahajima_status',{}),now,prior.get('hahajima_live_rows',[]))
        data={'schema_version':2,'updated_iso':now.isoformat(),
              'source_status':{'ogamaru_next':'ok','ogamaru_info':'ok','hahajima_operator':'ok','hahajima_status':'ok'},
              'hahajima_status':h,'hahajima_live_rows':rows}
        data['confirmed_view']=confirmed_presentation(data,previous,now)
        return public_snapshot(data,now)

    def test_issue_82_mixed_vessel_names_and_confirmation(self):
        day = '2026-12-13'
        old = self.snapshot(day, 8, [('07:30','父島発','就航',''),
                                     ('14:00','母島発','就航','')])
        partial = self.snapshot(day, 10, [('14:00','母島発','就航','')], old)
        self.assertEqual(partial['confirmed_view']['confirmed_updated_iso'], old['updated_iso'])
        self.assertEqual(partial['confirmed_view']['hahajima_live_rows'],
                         old['confirmed_view']['hahajima_live_rows'])
        now = datetime(2026,12,13,11,33,tzinfo=JST)
        html = ('<p>2026年12月13日 11:13 現在</p><table>'
                '<tr><td>07:30</td><td>父島発</td><td>ははじままる</td><td>沖港</td><td>就航</td></tr>'
                '<tr><td>14:00</td><td>母島発</td><td>ははじま丸</td><td>二見港</td><td>就航</td></tr>'
                '<tr><td>09:00</td><td>父島発</td><td>別の船</td><td>沖港</td><td>就航</td></tr></table>')
        rows = parse_hahajima_operator(html, now)
        self.assertEqual({r['direction']:r['departure'] for r in rows},
                         {'out':'07:30','back':'14:00'})
        self.assertEqual({r['published_at'] for r in rows}, {'2026-12-13T11:13:00+09:00'})
        data = {**partial, 'updated_iso':now.isoformat(), 'hahajima_live_rows':rows,
                'hahajima_status':summarize_hahajima(rows, {}, False, {}, now)}
        self.assertEqual(data['hahajima_status']['status'], '通常運航')
        view = confirmed_presentation(data, partial, now)
        self.assertEqual(view['pending_ships'], [])
        self.assertEqual(view['confirmed_updated_iso'], now.isoformat())
        self.assertEqual(view['haha_confirmed_iso'], now.isoformat())

    def test_partial_report_keeps_missing_cancellation_until_explicit_recovery(self):
        day='2026-12-13'
        old=self.snapshot(day,8,[('07:30','父島発','就航',''),('---','父島行','欠航','海上不良')])
        partial=self.snapshot(day,10,[('08:00','父島発','就航','時刻変更')],old)
        for data in [partial,self.snapshot(day,11,[('08:00','父島発','就航','時刻変更')],partial)]:
            v=data['confirmed_view']; rows={r['direction']:r for r in v['hahajima_live_rows']}
            self.assertTrue(rows['back']['cancelled'])
            self.assertEqual(rows['out']['departure'],'08:00')
            self.assertIn('haha',v['pending_ships'])
            self.assertEqual(v['confirmed_updated_iso'],old['updated_iso'])
        recovered=self.snapshot(day,12,[('08:00','父島発','就航','時刻変更'),('14:00','父島行','就航','')],partial)
        self.assertEqual(recovered['confirmed_view']['pending_ships'],[])
        self.assertFalse(recovered['confirmed_view']['hahajima_live_rows'][1]['cancelled'])

    def test_one_way_normal_recovery_both_directions_and_cancellation(self):
        for day,port in [('2026-12-11','父島発'),('2026-12-12','父島行')]:
            for initial in [('11:00',port,'就航','時刻変更'),('---',port,'欠航','海上不良')]:
                with self.subTest(day=day,initial=initial):
                    old=self.snapshot(day,8,[initial])
                    same=self.snapshot(day,8,[('12:00',port,'就航','')],old)
                    self.assertIn('haha',same['confirmed_view']['pending_ships'])
                    new=self.snapshot(day,10,[('12:00',port,'就航','')],same)
                    self.assertEqual(new['confirmed_view']['pending_ships'],[])
                    self.assertEqual(new['confirmed_view']['confirmed_updated_iso'],new['updated_iso'])
                    self.assertEqual(new['confirmed_view']['hahajima_status']['status'],'通常運航')

    def test_unscheduled_return_cancellation_survives_one_way_normal_report(self):
        old=self.snapshot('2026-12-11',8,[('12:00','父島発','就航',''),('---','父島行','欠航','臨時便欠航')])
        new=self.snapshot('2026-12-11',10,[('12:00','父島発','就航','')],old)
        self.assertIn('haha',new['confirmed_view']['pending_ships'])
        self.assertTrue(next(r for r in new['confirmed_view']['hahajima_live_rows'] if r['direction']=='back')['cancelled'])

    def test_incomplete_initial_report_never_advances_full_confirmation(self):
        for entry in [('08:00','父島発','就航','時刻変更'),('---','父島発','欠航','')]:
            data=self.snapshot('2026-12-13',10,[entry])
            self.assertIn('haha',data['confirmed_view']['pending_ships'])
            self.assertIsNone(data['confirmed_view']['confirmed_updated_iso'])
            self.assertTrue(data['confirmed_view']['hahajima_live_rows'][0]['is_alert'])

    def test_same_timestamp_cannot_clear_cancellation_via_other_changed_leg(self):
        old=self.snapshot('2026-12-13',8,[('07:30','父島発','就航',''),('---','父島行','欠航','')])
        new=self.snapshot('2026-12-13',8,[('08:00','父島発','就航','時刻変更'),('14:00','父島行','就航','')],old)
        self.assertIn('haha',new['confirmed_view']['pending_ships'])
        self.assertTrue(next(r for r in new['confirmed_view']['hahajima_live_rows'] if r['direction']=='back')['cancelled'])

class HahajimaPortLabelTests(unittest.TestCase):
    def test_origin_and_destination_labels(self):
        now=datetime(2026,12,12,11,40,tzinfo=JST)
        def parse(label, status='就航'):
            return parse_hahajima_operator(
                '<p>2026年12月12日（土）11:22 現在 運航状況</p><table><tr>'
                f'<td>14:00</td><td>{label}</td><td>客船 ははじま丸</td>'
                f'<td>沖港</td><td>{status}</td></tr></table>',now)
        for label in ['母島発','父島行','母島発 父島行き']:
            rows=parse(label)
            self.assertEqual(rows[0]['direction'],'back')
            self.assertEqual(summarize_hahajima(rows,{},False,{},now)['status'],'通常運航')
            self.assertTrue(parse(label,'欠航')[0]['cancelled'])
        for label in ['父島発','母島行','父島発 母島行き']:
            self.assertEqual(parse(label)[0]['direction'],'out')
        for label in ['父島発 母島発','父島行 母島行','不明']:
            self.assertEqual(parse(label),[])


class TokyoDepartureTests(unittest.TestCase):
    now = datetime(2026, 12, 28, 9, tzinfo=JST)
    normal = {"target_date":"2026-12-29", "new_time":"11:00", "cancelled":False}
    late = dict(normal, new_time="13:30")
    moved = dict(normal, original_date="2026-12-29", target_date="2026-12-30")
    cancel = {"target_date":"2026-12-29", "cancelled":True}

    def test_tokyo_legs(self):
        text = '12/29(火) 東京 11時00分発、1/2(土) 父島 15時00分発 の予定です。'
        self.assertEqual(extract_tokyo_departures(text,self.now),[self.normal])
        self.assertEqual(extract_schedule_updates(text,self.now)[0]["target_date"],"2027-01-02")
        for text in ('１２月２９日（火）東京（竹芝）１３：３０発',
                     '12月29日の東京出港時刻を11時00分から13時30分に変更します。',
                     '12/29 竹芝桟橋発を午後1時半に変更します。',
                     '12/29 東京発 11:00 → 13:30'):
            self.assertEqual(extract_tokyo_departures(text,self.now),[self.late],text)
        for text in ('12月29日東京出港便は欠航です。','12/29 東京発おがさわら丸は運休となります。'):
            self.assertEqual(extract_tokyo_departures(text,self.now),[self.cancel])
        self.assertEqual(extract_tokyo_departures('1/6 11:00 東京発', self.now)[0]["target_date"],'2027-01-06')

    def test_no_guess(self):
        for text in ('12/29 東京 15時00分着', '12/29 東京 11時00分発表',
                     '12/29 東京出港時刻を13時30分に変更する可能性があります。',
                     '12/29 東京発は欠航を検討中','12/29 東京発は10時00分に判断',
                     '12/29 東京11:00発は見合わせ','12/29 父島発 東京着',
                     '12/29 東京25:00発','12/29 東京発 13:60','12/29 東京発の出港時刻は未定'):
            self.assertEqual(extract_tokyo_departures(text,self.now),[],text)

    def test_move_and_recovery(self):
        for text in ('12月29日東京発を12月30日11:00に変更','12/29 11:00 東京発 ⇒ 12/30 11:00 東京発',
                     '次のおがさわら丸は12/30(水) 東京 11時00分発'):
            self.assertEqual(collect_tokyo(text,[],[],self.now),([self.moved],False),text)
        self.assertEqual(collect_tokyo('12/29 東京発を12/30に延期します。',[],[],self.now)[0],
                         [{"original_date":"2026-12-29","target_date":"2026-12-30","cancelled":False}])
        self.assertEqual(collect_tokyo('',[],[self.moved],self.now)[0],[self.moved])
        self.assertEqual(collect_tokyo('',[],[self.normal],self.now)[0],[])
        self.assertEqual(collect_tokyo('12/29 東京11:00発',[],[self.cancel],self.now)[0],[self.normal])
        self.assertEqual(collect_tokyo('12/29 東京11:00発。12/29 東京13:30発',[],[self.cancel],self.now),([self.cancel],True))

    def test_notice_and_confirmation(self):
        n = {"title":"12月29日おがさわら丸の時刻変更","body":"東京発時刻を13時30分に変更します。",
             "target_dates":["2026-12-29"]}
        self.assertTrue(confirmed_notice(n,'oga',self.now))
        self.assertEqual(collect_tokyo('',[n],[],self.now)[0],[self.late])
        data = {"updated_iso":self.now.isoformat(),"next_summary":"12/29 東京13:30発",
                "source_status":{"ogamaru_next":"ok","ogamaru_info":"ok"},"tokyo_departures":[self.late]}
        view = confirmed_presentation(data,{},self.now)
        self.assertNotIn('oga',view["pending_ships"])
        self.assertEqual(view["tokyo_departures"],[self.late])
        header = {"title":"12/29 東京発おがさわら丸の時刻変更","target_dates":["2026-12-29"]}
        matched = confirmed_presentation(dict(data,alerts=[header]),{},self.now)
        self.assertNotIn("oga",matched["pending_ships"])
        self.assertEqual(matched["alerts"],[])
        self.assertFalse(covered_tokyo_notice(dict(header,title="12/29 東京発は欠航の可能性"),data,self.now))
        self.assertFalse(covered_tokyo_notice(header,dict(data,next_summary="1/2 父島15:00発"),self.now))
        for summary in ('12/29 東京発は時刻未定','12/29 東京発は欠航の可能性'):
            new = dict(data,next_summary=summary,tokyo_departures=[])
            retained = confirmed_presentation(new,{"confirmed_view":view},self.now)
            self.assertIn('oga',retained["pending_ships"])
            self.assertEqual(retained["tokyo_departures"],[self.late])
        clean = public_snapshot(dict(data,tokyo_departures=[dict(self.cancel,body="原文")],confirmed_view=view),self.now)
        self.assertNotIn("原文", str(clean))
        self.assertEqual(clean["confirmed_view"]["tokyo_departures"],[self.late])
        tomorrow = public_snapshot(clean,self.now+timedelta(days=2))
        self.assertEqual(tomorrow["tokyo_departures"],[])
        self.assertEqual(tomorrow["affected_arrivals"],["2026-12-30"])
        self.assertEqual(public_snapshot(tomorrow,self.now+timedelta(days=3))["affected_arrivals"],[])
