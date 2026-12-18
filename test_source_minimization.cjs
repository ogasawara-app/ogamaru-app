const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {execFileSync} = require('node:child_process');
const data = JSON.parse(execFileSync('python', ['test_source_minimization.py'], {encoding:'utf8'}));
const app = [...fs.readFileSync('index.html','utf8').matchAll(/<script>([\s\S]*?)<\/script>/g)].map(x=>x[1]).sort((a,b)=>b.length-a.length)[0];
const prefix = app.split('// 5. Event Listeners & Init')[0];
const sync = app.slice(app.indexOf('    // Reject malformed snapshots'),app.indexOf("    document.getElementById('calPrevMonth').addEventListener"));
const ctx = vm.createContext({console,document:{addEventListener(){}},data});
vm.runInContext(prefix+'\n'+sync+`;globalThis.run=s=>eval(s);getTodayStr=()=> '2026-11-30';getJstTimeStr=()=> '14:59';state.liveData={...data,...data.confirmed_view};state.syncOK=true;`,ctx);
const run=ctx.run;
assert.equal(run('validScheduleSnapshot(data)'),true);
assert.equal(run('compactNoticeChange(currentNotices()[0])'),'ははじま丸 父島発 11:00に変更');
assert.equal(run('coveredHahaNotice(currentNotices()[0],hahaLiveStatus(),getTodayStr())'),true);
assert.deepEqual([...run("applyHahaLive('2026-11-30',{out:'7:30→9:30',back:'14:00→16:00'}).changedDirections")],['out']);
assert.equal(run("getDayInfo('2026-12-01').ogamaru.time"),'13:00');
assert.equal(run("getDayInfo('2026-12-05').ogamaru.cancelled"),true);
run("getJstTimeStr=()=> '15:00'");
assert.equal(run('currentNotices().length'),0);
assert.equal(run('hahaDisplayAlert().is_alert'),'false');
assert.equal(run("applyHahaLive('2026-11-30',{out:'7:30→9:30',back:'14:00→16:00'}).liveChanged"),undefined);
run("state.liveData.hahajima_live_rows[0].remarks='条件付運航'");
assert.equal(run('currentNotices().length'),1);
run("state.liveData.hahajima_live_rows[0].remarks='';delete state.liveData.alerts[0].new_arrival");
assert.equal(run('currentNotices().length'),1);
assert.equal(run("validScheduleSnapshot({...data,alerts:[{vessel:'haha',new_departure:42}]})"),false);
// Four daily updates: retain freshness overnight, expire exactly after the grace period.
run("state.liveData={notice_schema:2,updated_iso:'2026-11-30T18:00:00+09:00'}");
for(const [now,expected] of [['2026-12-01T05:59:00+09:00',true],['2026-12-01T06:59:59+09:00',true],['2026-12-01T07:00:00+09:00',false],['2026-12-01T10:01:00+09:00',false]]) {
  ctx.stamp=Date.parse(now);run('Date.now=()=>stamp');assert.equal(run('dataFresh()'),expected,now);
}
// Dynamic daytime minutes use the same one-hour grace as the monitor.
for(const [pair,updated,due] of [[[615,900],'10:22','16:00'],[[675,840],'06:07','12:15'],[[0,0],'06:07','12:15']]){
  ctx.pair=pair;
  ctx.updated='2026-12-01T'+updated+':00+09:00';
  run('state.liveData={notice_schema:2,check_minutes:pair,updated_iso:updated}');
  ctx.stamp=Date.parse('2026-12-01T'+due+':00+09:00')-1;
  assert.equal(run('dataFresh()'),true);
  ctx.stamp+=1;
  assert.equal(run('dataFresh()'),false);
}
console.log('Python-to-JavaScript minimized snapshot, changed direction, two-hour expiry, ambiguity and overnight freshness passed');
// A more recent check of the other vessel cannot extend freshness.
run(`state.liveData={notice_schema:2,confirmation_schema:1,check_minutes:[675,840],
  haha_check_minutes:[540,765],oga_confirmed_iso:'2026-12-01T06:07:00+09:00',
  haha_confirmed_iso:'2026-12-01T06:07:00+09:00',updated_iso:'2026-12-01T09:07:00+09:00'}`);
ctx.stamp=Date.parse('2026-12-01T10:00:00+09:00');
assert.equal(run("dataFresh('haha')"),false);
assert.equal(run("dataFresh('oga')"),true);
run("state.liveData.haha_confirmed_iso='2026-12-01T09:07:00+09:00'");
ctx.stamp=Date.parse('2026-12-01T12:15:00+09:00');
assert.equal(run("dataFresh('haha')"),true);
assert.equal(run("dataFresh('oga')"),false);
// Real parser -> repeated partial updates -> public JSON -> rendered day state.
const recoveryCases=JSON.parse(execFileSync('python',['-c',`
import json
from test_regressions import HahajimaRecoveryTests
r=HahajimaRecoveryTests()
old=r.snapshot('2026-12-13',8,[('07:30','父島発','就航',''),('---','父島行','欠航','海上不良')])
partial=r.snapshot('2026-12-13',10,[('08:00','父島発','就航','時刻変更')],old)
partial2=r.snapshot('2026-12-13',11,[('08:00','父島発','就航','時刻変更')],partial)
changed=r.snapshot('2026-12-11',8,[('11:00','父島発','就航','時刻変更')])
normal=r.snapshot('2026-12-11',10,[('12:00','父島発','就航','')],changed)
print(json.dumps({'partial':partial2,'normal':normal}))
`],{encoding:'utf8'}));
ctx.recovery=recoveryCases.partial;
ctx.stamp=Date.parse(ctx.recovery.updated_iso);
run("getTodayStr=()=> '2026-12-13';getJstTimeStr=()=> '11:00';state.liveData={...recovery,...recovery.confirmed_view};state.syncOK=true;");
assert.equal(run('validScheduleSnapshot(recovery)'),true);
assert.equal(run("getDayInfo('2026-12-13').haha.back"),'欠航・運休');
assert.equal(run("getDayInfo('2026-12-13').haha.out"),'08:00発（着時刻未確認）');
assert.equal(run('updateTimestampText(state.liveData)'),'最終更新：12/13 08:00');
ctx.recovery=recoveryCases.normal;
ctx.stamp=Date.parse(ctx.recovery.updated_iso);
run("getTodayStr=()=> '2026-12-11';state.liveData={...recovery,...recovery.confirmed_view};");
assert.equal(run('validScheduleSnapshot(recovery)'),true);
assert.equal(run("getDayInfo('2026-12-11').haha.out"),'12:00 → 14:00');
assert.equal(run('updateTimestampText(state.liveData)'),'最終更新：12/11 10:00');
console.log('Partial reports preserve the missing cancellation on screen; one-way recovery advances the displayed time');
