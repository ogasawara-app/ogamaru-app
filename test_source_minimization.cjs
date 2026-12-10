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
console.log('Python-to-JavaScript minimized snapshot, changed direction, two-hour expiry, ambiguity and overnight freshness passed');
