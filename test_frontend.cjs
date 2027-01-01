const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync('index.html','utf8');
const app = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(x=>x[1]).sort((a,b)=>b.length-a.length)[0];
const prefix = app.split('// 5. Event Listeners & Init')[0];
const context = vm.createContext({console, document: {addEventListener() {}}});
vm.runInContext(prefix + `
  globalThis.run = (source) => eval(source);
`, context);
const run = context.run;
assert.equal(run('ogaConfirmed()'), false);
run(`state.liveData = {schema_version:2, updated_iso:new Date().toISOString(), source_status:{ogamaru_next:'ok',ogamaru_info:'ok',hahajima_status:'ok'},alerts:[],persisted_overrides:[]};state.syncOK=true;`);
assert.equal(run('ogaConfirmed()'), true);
run('state.liveData.source_status.ogamaru_info="error"');
assert.equal(run('ogaConfirmed()'), false);
run('state.liveData.updated_iso=new Date(Date.now()-66*60000).toISOString()');
assert.equal(run('dataFresh()'), false);
run('state.liveData.updated_iso=new Date().toISOString(); state.syncOK=false');
assert.equal(run('dataFresh()'), false);
run(`state.liveData.persisted_overrides=[{target_date:'2026-12-01',type:'dep',new_time:'13:00'}]`);
assert.equal(run(`getDayInfo('2026-12-01').ogamaru.time`),'13:00');
run(`state.liveData.persisted_overrides[0].new_time='15:00'`);
assert.equal(run(`getDayInfo('2026-12-01').ogamaru.isChanged`),false);
run(`state.liveData.cancellations=[{target_date:'2026-12-01',type:'dep'}]`);
assert.equal(run(`getDayInfo('2026-12-01').ogamaru.cancelled`),true);
assert.equal(run(`getDayInfo('2027-05-10').haha.status`),'unknown');
assert.equal(run(`escapeHtml('<img>')`),'&lt;img&gt;');
run(`state.syncOK=true;state.liveData.notice_schema=1;state.liveData.source_status.ogamaru_info='ok';state.liveData.alerts=[{target_dates:['9999-12-01']}];state.liveData.unresolved_notices=[{title:'old undated notice'}];state.liveData.cancellations=[];`);
assert.equal(run("ogaNotices(currentNotices())[0].target_dates.includes('9999-12-01')"),true);
assert.equal(run("ogaNotices(currentNotices())[0].target_dates.includes('9999-12-02')"),false);
run(`state.liveData.alerts=[{target_dates:['2000-01-01']}];`);
assert.equal(run('currentNotices().length'),0);
assert.equal(run('ogaChangeLines(null,getTodayStr(),ogaNotices(currentNotices()),[]).length'),0);
run(`state.liveData.unresolved_notices=[];`);
console.log('Schedule and dated notice assertions passed');
// Multiple date memo regressions and legacy migration.
const storage = new Map();
context.localStorage = {
  getItem: key => storage.has(key) ? storage.get(key) : null,
  setItem: (key, value) => storage.set(key, value)
};
storage.set('ogamaru_day_memos_v1',JSON.stringify({'2026-11-28':'14:30 荷物\n18:00 電話'}));
assert.equal(run("getMemo('2026-11-28')"),'14:30 荷物\n18:00 電話');
assert.equal(run("memoPreview(getMemo('2026-11-28'))"),'14:30 荷物…');
assert.equal(run("saveMemoEntry('2026-11-28','new','新規')"),true);
assert.equal(run("getMemoEntries('2026-11-28').length"),2);
assert.equal(run("saveMemoEntry('2026-11-28','legacy','変更')"),true);
assert.equal(run("getMemo('2026-11-28')"),'変更\n新規');
assert.equal(run("saveMemoEntry('2026-11-28','legacy','')"),true);
assert.equal(run("getMemo('2026-11-28')"),'新規');
assert.equal(run("saveMemoEntry('2026-11-28','new','')"),true);
assert.equal(run("getMemo('2026-11-28')"),'');
assert.equal(run("saveMemoEntry('bad','x','x')"),false);
assert.equal(run("saveMemoEntry('2026-12-01','a','a'.repeat(1100))"),true);
assert.equal(run("getMemo('2026-12-01').length"),1000);
assert.equal(run("saveMemoEntry('2026-11-29','a','<img onerror=alert(1)>')"),true);
const originalSet=context.localStorage.setItem;
context.localStorage.setItem=()=>{throw new Error('quota')};
assert.equal(run("saveMemoEntry('2026-11-29','a','未保存の下書き')"),false);
assert.equal(run("getMemo('2026-11-29')"),'<img onerror=alert(1)>');
context.localStorage.setItem=originalSet;
assert.equal(run("saveMemoEntry('2026-11-29','a','保存済み')"),true);
console.log('Multiple memo storage and migration assertions passed');
const makeNode=()=>({textContent:'',dataset:{},children:[],classList:{toggle(){},add(){},remove(){}},setAttribute(){},addEventListener(){},append(...nodes){this.children.push(...nodes)},replaceChildren(){this.children=[]}});
context.document.createElement=makeNode;
const field=makeNode(),status=makeNode(),memoRecord=makeNode(),hahaMemoRecord=makeNode();
context.document.getElementById=id=>({dayMemo:field,memoStatus:status,memoRecord})[id];
run("state.tab='calendar';state.selectedDate='2026-11-29';renderMemoEditor()");
assert.equal(field.textContent,'タップして入力');
assert.equal(memoRecord.children[0].children[0].textContent,'保存済み');
run("renderMemoEditor()");
assert.equal(memoRecord.children.length,1);
run("state.selectedDate='2026-11-28';renderMemoEditor()");
assert.equal(memoRecord.hidden,true);
run("state.simDate='2000-01-01';state.selectedDate='2000-01-01';fullMemoDate='2000-01-01';refreshCurrentDate()");
assert.equal(run('state.selectedDate'),'2000-01-01');
run("fullMemoDate=null;state.simDate='2000-01-01';refreshCurrentDate()");
assert.equal(run('state.selectedDate'),run('getTodayStr()'));
console.log('Editor refresh assertions passed');

run(`state.liveData.updated_iso=new Date().toISOString();state.syncOK=true;state.liveData.notice_schema=1;state.liveData.alerts=[];state.liveData.cancellations=[];state.liveData.unresolved_notices=[{title:'11/3-4のははじま丸の運航について',body:'おがさわら丸の運航により再変更となる場合があります'}]`);
assert.equal(run('noticeShip(state.liveData.unresolved_notices[0])'),'haha');
assert.equal(run('ogaNotices(state.liveData.unresolved_notices).length'),0);
run(`state.liveData.alerts=[{title:'ははじま丸の時刻変更',target_dates:['9999-12-01']}];state.liveData.unresolved_notices=[]`);
assert.equal(run('ogaNotices(currentNotices()).length'),0);
assert.equal(run('hahaNotices(currentNotices()).length'),1);
run(`state.liveData.alerts=[{title:'おがさわら丸・ははじま丸の変更',target_dates:['9999-12-01']}]`);
assert.equal(run('ogaNotices(currentNotices()).length'),1);
assert.equal(run('hahaNotices(currentNotices()).length'),1);
run(`state.liveData.alerts=[];state.liveData.cancellations=[{target_date:'9999-12-01',type:'dep'}]`);
assert.equal(run("explicitCancellation('9999-12-01','dep')"),true);
assert.equal(run('hahaDateKey(2026,11,3)'),'2026-11-03');
assert.ok(!html.includes('id="hahajimaList"'));
assert.ok(!html.includes('data-haha-view='));
assert.ok(!html.includes('id="hahaTodayBtn"'));
assert.ok(!html.includes('id="hahaMonthSelect"'));
assert.ok(!html.includes('運航状況は公式確認が必要です'));
assert.ok(html.includes('ogamaru_day_memos_v1'));
console.log('14 ship-alert and calendar assertions passed');

run(`state.liveData.updated_iso=new Date().toISOString();state.syncOK=true;state.liveData.source_status.hahajima_operator='ok';state.liveData.hahajima_status={target_date:getTodayStr(),status:'父島発 11:00（変更情報あり）',is_alert:'true'};state.liveData.hahajima_live_rows=[{target_date:getTodayStr(),direction:'out',departure:'11:00',is_alert:true,cancelled:false}]`);
assert.equal(run("hahaLiveStatus().is_alert"),'true');
assert.equal(run("applyHahaLive(getTodayStr(),{status:'regular',out:'7:30 → 9:30',back:'14:00 → 16:00'}).out"),'11:00発（着時刻未確認）');
assert.equal(run("applyHahaLive(getTodayStr(),{status:'regular',out:'7:30 → 9:30',back:'14:00 → 16:00'}).back"),'14:00 → 16:00');
assert.equal(run("applyHahaLive('2000-01-01',{out:'7:30 → 9:30'}).out"),'7:30 → 9:30');
run("state.liveData.hahajima_live_rows[0].cancelled=true");
assert.equal(run("applyHahaLive(getTodayStr(),{out:'7:30 → 9:30'}).out"),'欠航・運休');
run("state.syncOK=false");
assert.equal(run("hahaLiveStatus()"),null);
assert.equal(run("hahaLiveRows(getTodayStr()).length"),0);
assert.ok(!run("hahaDisplayAlert().status").includes('最新未確認'));
assert.equal(run('hahaDisplayAlert().stale'),true);
assert.ok(run("hahaDisplayAlert().status").includes('11:00'));
run("state.syncOK=true;state.liveData.updated_iso=new Date(Date.now()-66*60000).toISOString()");
assert.equal(run("hahaLiveStatus()"),null);
assert.ok(run("hahaDisplayAlert().status").includes('前回：'));
assert.equal(run("hahaLiveRows(getTodayStr()).length"),0);
run("state.liveData.hahajima_status.is_alert='false'");
assert.equal(run("hahaDisplayAlert()"),null);
run("state.liveData.hahajima_status.is_alert='true';state.liveData.updated_iso=new Date().toISOString()");
assert.ok(!run("hahaDisplayAlert().status").includes('前回：'));
run("state.syncOK=true;state.liveData.hahajima_status.target_date='2000-01-01'");
assert.equal(run("hahaDisplayAlert()"),null);
assert.equal(run("hahaLiveStatus()"),null);
console.log('8 operator live display assertions passed');

assert.equal(run("hasHahaMonth('2026-11') && hasHahaMonth('2027-04')"),true);
assert.equal(run("hasHahaMonth('2026-10') || hasHahaMonth('2027-05') || hasHahaMonth('2026-13')"),false);
assert.equal(run("hahaMonthCells(2026,11).length"),35);
assert.equal(run("hahaMonthCells(2026,11).at(-1).date"),'2026-12-05');
assert.equal(run("hahaMonthCells(2026,11).at(-1).outside"),true);
assert.equal(run("hahaMonthCells(2026,12)[0].date"),'2026-11-29');
assert.equal(run("hahaMonthCells(2026,12).at(-1).date"),'2027-01-02');
assert.equal(run("hahaMonthCells(2027,2).length"),35);
const uncertain=run("hahaLegCompactHtml(hahaDepartures({out:'11:00発（着時刻未確認）'})[0])");
assert.ok(uncertain.includes('aria-label="父島発 11:00発（着時刻未確認）"'));
assert.ok(uncertain.includes('>11:00</span>'));
assert.ok(run("hahaLegCompactHtml(hahaDepartures({back:'欠航・運休'})[0])").includes('>欠航</span>'));
const hahaField={textContent:'',dataset:{},id:'hahaDayMemo'};
const hahaStatus={textContent:'',classList:{toggle(){}}};
const hahaCalendar={innerHTML:'',querySelectorAll(){return []}};
const hahaDetailCard={innerHTML:''};
const previews=[{textContent:'',title:''},{textContent:'',title:''}];
context.document.getElementById=id=>({dayMemo:field,memoStatus:status,hahaDayMemo:hahaField,hahaMemoStatus:hahaStatus,memoRecord,hahaMemoRecord,hahaCalendar,hahaDetailCard})[id];
context.document.querySelectorAll=()=>previews;
context.document.activeElement=hahaField;
run("state.hahaSelected='2026-11-29';renderMemoEditor('haha')");
assert.equal(hahaField.textContent,'タップして入力');
assert.equal(hahaMemoRecord.children[0].children[0].textContent,'保存済み');
assert.equal(run("saveMemoEntry('2026-11-29','a','母島の予定')"),true);
run("updateMemoPreview('2026-11-29');renderMemoEditor('haha')");
assert.equal(previews[0].textContent,'母島の予定');
assert.equal(previews[1].textContent,'母島の予定');
run("state.selectedDate='2026-11-29';renderMemoEditor()");
assert.equal(memoRecord.children[0].children[0].textContent,'母島の予定');
run("state.hahaSelected='2026-11-29';renderHahaCalendar(2026,11)");
assert.ok(hahaCalendar.innerHTML.includes('data-haha-day="2026-12-05"'));
assert.ok(hahaCalendar.innerHTML.includes('data-memo-date="2026-11-29"'));
assert.ok(hahaCalendar.innerHTML.includes('母島の予定'));
assert.ok(hahaCalendar.innerHTML.includes('opacity-40'));
hahaField.textContent='古い表示';
run("renderHahaCalendar(2026,11)");
assert.equal(hahaMemoRecord.children[0].children[0].textContent,'母島の予定');
assert.equal(run("saveMemoEntry('2026-11-29','a','')"),true);
run("updateMemoPreview('2026-11-29');renderMemoEditor('haha')");
assert.equal(run("getMemo('2026-11-29')"),'');
run("renderMemoEditor()");
assert.equal(field.textContent,'タップして入力');
assert.equal(run("saveMemoEntry('2026-12-05','a','<img onerror=alert(1)>')"),true);
run("renderHahaCalendar(2026,11)");
assert.ok(hahaCalendar.innerHTML.includes('&lt;img onerror=alert(1)&gt;'));
assert.ok(!hahaCalendar.innerHTML.includes('<img onerror=alert(1)>'));
assert.ok(!html.includes('予約不要・当日窓口購入'));
assert.ok(!html.includes('以下は予定ダイヤです。'));
assert.ok(!html.includes('実際の運行は公式情報をご確認ください。'));
assert.ok(!html.includes('>前回予定</span>'));
assert.ok(!html.includes('>その次予定</span>'));
assert.ok(!html.includes('その他の対象日付きのお知らせ'));
console.log('32 UI and shared memo assertions passed');

assert.equal(run("getStartTab()"),'calendar');
assert.equal(run("saveStartTab('hahajima')"),true);
assert.equal(run("getStartTab()"),'hahajima');
assert.equal(run("saveStartTab('changes')"),false);
assert.equal(run("getStartTab()"),'hahajima');
const startupButtons=['home','calendar','hahajima'].flatMap(startTab=>['compact','modal'].map(startStyle=>({dataset:{startTab,startStyle},className:'',setAttribute(k,v){this[k]=v}})));
context.document.querySelectorAll=()=>startupButtons;
run("updateStartTabButtons()");
assert.equal(startupButtons.filter(b=>b['aria-pressed']==='true').length,2);
assert.ok(startupButtons.filter(b=>b['aria-pressed']==='true').every(b=>b.dataset.startTab==='hahajima'));
assert.ok(startupButtons.filter(b=>b.dataset.startStyle==='compact').every(b=>!b.className.includes('bg-')));
assert.ok(startupButtons.find(b=>b.dataset.startTab==='hahajima'&&b.dataset.startStyle==='modal').className.includes('bg-sky-600'));
assert.equal(run("saveStartTab('calendar')"),true);
run("updateStartTabButtons()");
assert.ok(startupButtons.filter(b=>b['aria-pressed']==='true').every(b=>b.dataset.startTab==='calendar'));
context.localStorage.setItem=()=>{throw Error('quota')};
assert.equal(run("saveStartTab('home')"),false);
assert.equal(run("getStartTab()"),'calendar');
context.localStorage.setItem=originalSet;
assert.ok(html.includes('id="homeStartupSettings"'));
assert.equal((html.match(/data-start-style="compact"/g)||[]).length,3);
console.log('Startup selector assertions passed');

const legOrder = value => JSON.stringify(run("hahaDepartures("+JSON.stringify(value)+").map(l=>[l.short,l.time])"));
assert.equal(legOrder({out:'7:30 → 9:30',back:'14:00 → 16:00'}),'[["父","7:30"],["母","14:00"]]');
assert.equal(legOrder({out:'14:00 → 16:00',back:'7:30 → 9:30'}),'[["母","7:30"],["父","14:00"]]');
assert.equal(legOrder({out:'',back:'14:00 → 16:00'}),'[["母","14:00"]]');
assert.equal(legOrder({out:'欠航・運休',back:'7:30 → 9:30'}),'[["母","7:30"],["父",null]]');
assert.equal(legOrder({out:'11:00発（着時刻未確認）',back:'7:30 → 9:30'}),'[["母","7:30"],["父","11:00"]]');
assert.equal(legOrder({out:'25:00',back:'時刻要確認'}),'[["父",null],["母",null]]');
const reversed=run("hahaDepartures({out:'14:00 → 16:00',back:'7:30 → 9:30'}).map(hahaLegCompactHtml).join('')");
assert.ok(reversed.indexOf('母島発')<reversed.indexOf('父島発'));
assert.ok(reversed.includes('>母</span>')&&reversed.includes('>父</span>'));
assert.ok(!html.includes('上段：父島発'));
assert.ok(html.includes('父＝父島発')&&html.includes('母＝母島発'));
assert.ok(html.includes('id="homeInstallBtn"'));
assert.ok(html.includes("addEventListener('beforeinstallprompt'"));
assert.ok(html.includes("addEventListener('appinstalled'"));
assert.ok(html.includes('ホーム画面に追加'));
const fakeClass=(initial=[])=>{const s=new Set(initial);return {remove(k){s.delete(k)},toggle(k,v){if(v)s.add(k);else s.delete(k)},contains(k){return s.has(k)}}};
const installPanel={classList:fakeClass()};
const installGuide={classList:fakeClass(['hidden'])};
const installBtn={disabled:false,setAttribute(k,v){this[k]=v}};
const installToast={classList:{remove(){},add(){}},textContent:''};
context.window={matchMedia:()=>({matches:false})};
context.navigator={standalone:false,userAgent:'Android Chrome'};
context.setTimeout=()=>{};
const installInstruction={textContent:''},installExtra={textContent:''};
context.document.getElementById=id=>({homeInstallPanel:installPanel,homeInstallGuide:installGuide,homeInstallBtn:installBtn,homeInstallInstruction:installInstruction,homeInstallExtra:installExtra,toast:installToast})[id];
const installEvents={};
context.window.addEventListener=(name,fn)=>{installEvents[name]=fn};
const earlyScript=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(x=>x[1]).find(s=>s.includes('Capture the browser'));
assert.ok(earlyScript);
vm.runInContext(earlyScript,context);
assert.equal(context.window.ogamaruInstallOffer,null);
assert.ok(installEvents.beforeinstallprompt);
assert.ok(installEvents.appinstalled);
assert.ok(run("installInstructions('Android','',0,false).extra").includes('ショートカットを作成'));
assert.ok(run("installInstructions('iPhone','',0,false).main").includes('共有'));
assert.ok(run("installInstructions('Macintosh','MacIntel',5,false).main").includes('共有'));

(async()=>{
  await run('handleHomeInstall()');
  assert.equal(installGuide.classList.contains('hidden'),false);
  assert.equal(installBtn['aria-expanded'],'true');
  assert.ok(installInstruction.textContent.includes('追加済みの場合'));
  assert.ok(installExtra.textContent.includes('Chrome'));
  assert.ok(installExtra.textContent.includes('ショートカットを作成'));
  await run('handleHomeInstall()');
  assert.equal(installGuide.classList.contains('hidden'),false);
  let prompted=0;
  context.mockInstallPrompt={prompt:async()=>{prompted++},userChoice:Promise.resolve({outcome:'accepted'})};
  installEvents.beforeinstallprompt({...context.mockInstallPrompt,preventDefault(){}});
  await run('handleHomeInstall()');
  assert.equal(prompted,1);
  assert.equal(run('window.ogamaruInstallOffer'),null);
  assert.equal(installBtn.disabled,false);
  assert.equal(installGuide.classList.contains('hidden'),true);
  context.mockInstallPrompt={prompt:async()=>{throw Error('unavailable')}};
  installEvents.beforeinstallprompt({...context.mockInstallPrompt,preventDefault(){}});
  await run('handleHomeInstall()');
  assert.equal(installGuide.classList.contains('hidden'),false);
  assert.equal(installBtn.disabled,false);
  context.navigator.standalone=true;
  run('updateInstallPanel()');
  assert.equal(installPanel.classList.contains('hidden'),false);
  await run('handleHomeInstall()');
  assert.equal(installGuide.classList.contains('hidden'),false);
  assert.equal(installInstruction.textContent,'アプリとして起動中です。再追加は不要です。');
  assert.ok(installExtra.textContent.includes('アプリ一覧からホーム画面へ'));
  assert.ok(!installExtra.textContent.includes('Chrome'));
  assert.ok(run("installInstructions('iPhone','',0,true).extra").includes('ホーム画面のアイコン'));
  context.mockInstallPrompt={prompt:async()=>{prompted++},userChoice:Promise.resolve({outcome:'accepted'})};
  installEvents.beforeinstallprompt({...context.mockInstallPrompt,preventDefault(){}});
  await run('handleHomeInstall()');
  assert.equal(prompted,2);
  assert.equal(installGuide.classList.contains('hidden'),true);
  context.navigator.standalone=false;
  context.mockInstallPrompt={prompt:async()=>{},userChoice:Promise.resolve({outcome:'dismissed'})};
  installEvents.beforeinstallprompt({...context.mockInstallPrompt,preventDefault(){}});
  await run('handleHomeInstall()');
  assert.equal(installGuide.classList.contains('hidden'),false);
  installEvents.beforeinstallprompt({...context.mockInstallPrompt,preventDefault(){}});
  installEvents.appinstalled();
  assert.equal(context.window.ogamaruInstallOffer,null);
  assert.ok(!html.includes('アプリとして起動済みです'));
  console.log('Direction ordering and install button assertions passed');
})().catch(e=>{console.error(e);process.exitCode=1});

const historyFixture={title:'11月29日(日)ははじま丸の母島発時刻変更について',body:'母島発14時00分を12時00分に早めて運航します。',target_dates:['2026-11-29'],url:'https://example.com/notice'};
const actualFixture={title:'11月30日(月)ははじま丸の父島発時刻変更について',body:'父島発を午前11時00分（母島着午後1時00分）に遅らせて運航いたします。折返し母島発は午後2時00分で変更はありません。',target_dates:['2026-11-30']};
context.historyFixture=historyFixture;
context.actualFixture=actualFixture;
assert.equal(run('compactNoticeChange(historyFixture)'),'ははじま丸 母島発 14:00 → 12:00');
assert.equal(run('compactNoticeChange(actualFixture)'),'ははじま丸 父島発 11:00に変更');
assert.equal(run("compactNoticeChange({title:'10月29日ははじま丸の母島発時刻変更について',body:'母島発を10時00分に早めて運航します',target_dates:['2026-10-29']})"),'ははじま丸 母島発 10:00に変更');
assert.equal(run("compactNoticeChange({title:'11/3-4のははじま丸の運航について',target_dates:['2026-11-03','2026-11-04']})"),'のははじま丸の運航');
run("actualFixture.target_dates=[getTodayStr()];state.liveData.updated_iso=new Date().toISOString();state.syncOK=true;state.liveData.hahajima_status={target_date:getTodayStr(),is_alert:'true'};state.liveData.hahajima_live_rows=[{target_date:getTodayStr(),direction:'out',departure:'11:00',is_alert:true,cancelled:false}];state.liveData.source_status.hahajima_operator='ok'");
assert.equal(run('coveredHahaNotice(actualFixture,hahaLiveStatus(),getTodayStr())'),true);
run("state.liveData.hahajima_live_rows[0].departure='12:00'");
assert.equal(run('coveredHahaNotice(actualFixture,hahaLiveStatus(),getTodayStr())'),false);
run("state.liveData.hahajima_live_rows[0].departure='11:00';state.liveData.hahajima_live_rows[0].direction='back'");
assert.equal(run('coveredHahaNotice(actualFixture,hahaLiveStatus(),getTodayStr())'),false);
assert.ok(html.includes('おがカレアプリを追加'));
assert.ok(html.includes('id="homeInstallPanel" class="text-center"'));
assert.ok(html.includes('manifest.json?v=13'));
const manifest=JSON.parse(fs.readFileSync('manifest.json','utf8'));
assert.equal(manifest.id,manifest.start_url);
for(const size of [192,512]){
  const entry=manifest.icons.find(x=>x.sizes===size+'x'+size);
  assert.ok(entry);
  const buf=fs.readFileSync(entry.src.split('?')[0]);
  assert.equal(buf.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
  assert.equal(buf.readUInt32BE(16),size);
  assert.equal(buf.readUInt32BE(20),size);
}
console.log('Compact history, matching notice and app icon assertions passed');

assert.ok(!/tourist(?:SubPanel|TokyoDep|StayNights|HahajimaConn)/.test(html));
assert.ok(html.includes('id="operationStatusBox"'));
assert.ok(html.includes('id="homeInstallBtn"'));

assert.ok(html.includes('id="mainScroll" class="flex-1 min-h-0'));
assert.ok(html.includes('<nav class="shrink-0'));

assert.equal(run("updateTimestampText({updated_iso:'2026-11-30T01:27:00Z'})"),'最終更新：11/30 10:27');
assert.equal(run("updateTimestampText({updated_iso:'2026-11-30T16:01:00Z'})"),'最終更新：12/1 01:01');
assert.equal(run("updateTimestampText(null)"),'最終更新：—');
assert.ok(!html.includes('<!-- Home Screen Install Guide -->'));
assert.ok(!html.includes('data-haha-filter='));
assert.ok(!html.includes('この端末に自動保存'));
assert.ok(!html.includes('自動保存済み'));
assert.ok(html.includes('未保存・端末の保存設定を確認'));
assert.ok(!html.includes('manualRefreshBtn'));
assert.ok(html.includes('id="syncWarningNote"'));
assert.ok(html.includes('setInterval(syncScheduleData, 2 * 60 * 1000)'));
assert.ok(html.includes('id="homeInstallBtn"'));
assert.ok(html.includes("cache: 'no-store'"));
const refreshSource=app.slice(app.indexOf('    // Reject malformed snapshots'),app.indexOf("    document.getElementById('calPrevMonth').addEventListener"));
assert.ok(!refreshSource.includes('manualRefreshBtn'));
const refreshFixture={updated_iso:'2026-11-30T01:27:00Z',source_status:{},alerts:[]};
let fetchCount=0;
const refreshContext=vm.createContext({
  AbortController,setTimeout,clearTimeout,
  state:{liveData:{updated_iso:'2026-11-30T00:17:00Z'},syncOK:false},document:{hidden:false},
  refreshCurrentDate(){},renderActiveTab(){},
  fetch:async()=>{fetchCount++;return {ok:true,json:async()=>refreshFixture,headers:{get(){return null}}}}
});
vm.runInContext(refreshSource,refreshContext);
(async()=>{
  const first=vm.runInContext('syncScheduleData()',refreshContext);
  const second=vm.runInContext('syncScheduleData()',refreshContext);
  assert.equal(first,second);
  assert.equal(await first,true);
  assert.equal(fetchCount,1);
  assert.equal(refreshContext.state.liveData.updated_iso,refreshFixture.updated_iso);
  refreshContext.fetch=async()=>{throw Error('offline')};
  assert.equal(await vm.runInContext('syncScheduleData()',refreshContext),false);
  assert.equal(refreshContext.state.liveData.updated_iso,refreshFixture.updated_iso);
  console.log('Automatic refresh and last-update display assertions passed');
})().catch(e=>{console.error(e);process.exitCode=1});

assert.ok(html.indexOf('id="calendarGrid"') < html.indexOf('id="dayMemo"'));
assert.ok(html.indexOf('id="dayMemo"') < html.indexOf('id="calDetailCard"'));
assert.ok(html.indexOf('id="hahaCalendar"') < html.indexOf('id="hahaDayMemo"'));
assert.ok(html.indexOf('id="hahaDayMemo"') < html.indexOf('id="hahaDetailCard"'));
assert.ok(hahaDetailCard.innerHTML.includes('11月30日') || hahaDetailCard.innerHTML.includes('11月29日'));
assert.ok(!hahaCalendar.innerHTML.includes('font-bold text-sm text-slate-800'));

assert.ok(html.includes('id="hahaPrevMonth"') && html.includes('id="hahaMonthTitle"') && html.includes('id="hahaNextMonth"'));
assert.equal(run("operationDateLabel(['2026-11-30'],'2026-11-30')"),'');
assert.equal(run("operationDateLabel(['2026-12-01'],'2026-11-30')"),'12/1');
assert.equal(run("operationDateLabel(['2026-12-02'],'2026-11-30')"),'12/2');
assert.equal(run("operationDateLabel(['2026-12-01'],'2026-12-01')"),'');
assert.equal(run("operationDateLabel(['2027-01-01'],'2026-12-31')"),'2027/1/1');
assert.equal(run("operationDateLabel(['2026-02-30','bad'],'2026-11-30')"),'対象日未判定');
assert.equal(run("operationDateLabel(['2026-12-01','2026-11-30','2026-11-30'],'2026-11-30')"),'11/30・12/1');
context.datedLive={target_date:'2026-11-30',status:'父島発 11:00（変更情報あり）',is_alert:'true'};
context.futureNotice={title:'12月1日ははじま丸の母島発時刻変更について',body:'母島発を12時00分に変更します',target_dates:['2026-12-01'],published_date:'2026-11-30'};
assert.equal(run("datedHahaAlert(datedLive,'2026-11-30')"),'父島発11:00に変更');
assert.equal(run("datedHahaAlert({status:'欠航',is_alert:'true'},'2026-11-30')"),'対象日未判定 欠航');
assert.equal(run("datedHahaAlert({status:'通常運航',target_date:'2026-11-30'},'2026-11-30')"),'');
assert.equal(run("hahaChangeLines(datedLive,'2026-11-30',[futureNotice]).join('|')"),'父島発11:00に変更|12/1 母島発12:00に変更');
assert.equal(run("hahaChangeLines({status:'通常運航'},'2026-11-30',[futureNotice]).join('|')"),'12/1 母島発12:00に変更');
assert.equal(run("hahaChangeLines(null,'2026-12-02',[futureNotice]).length"),0);
assert.equal(run("ogaChangeLines(null,'2026-11-30',[{title:'日付不明の変更',target_dates:[]}],[])[0]"),'対象日未判定 日付不明の変更');
assert.equal(run("ogaChangeLines(null,'2026-11-30',[],[{date:'2026-12-01',label:'出港',isChanged:true,time:'13:00'}])[0]"),'12/1 父島出港 13:00に変更');
assert.equal(run("ogaChangeLines(null,'2026-11-30',[{title:'欠航',target_dates:['2026-11-29']}],[]).length"),0);
assert.ok(html.includes('const hahaLines=hahaChangeLines(hahaDisplayAlert())'));
assert.equal(run("ogaChangeLines({target_date:'2026-12-01',type:'dep'},'2026-11-30',[],[{date:'2026-12-01',type:'dep',label:'出港',isChanged:true,time:'13:00'}]).length"),1);
assert.equal(run("ogaChangeLines({target_date:'2026-12-01',type:'dep'},'2026-11-30',[],[])[0]"),'12/1 運航時刻変更のお知らせ');
console.log('Dated ferry alerts and month buttons assertions passed');

assert.equal(run("datedHahaAlert({target_date:'2026-11-30',status:'父島発 11:00（変更情報あり）／母島発 15:00（変更情報あり）',is_alert:'true'},'2026-11-30')"),'父島発11:00に変更／母島発15:00に変更');
assert.equal(run("datedHahaAlert({target_date:'2026-11-30',status:'父島発 欠航・運休',is_alert:'true'},'2026-11-30')"),'父島発 欠航・運休');
assert.ok(html.includes('class="text-xs leading-snug"'));
assert.ok(html.includes("hahaText.className='text-xs sm:text-sm font-extrabold text-rose-800'"));

assert.equal(run("withOperationDate(['2026-11-30'],'2026-11-30','欠航')"),'欠航');
assert.equal(run("withOperationDate(['2026-11-30','2026-12-01'],'2026-11-30','欠航')"),'11/30・12/1 欠航');
assert.equal(run("ogaChangeLines(null,'2026-11-30',[],[{date:'2026-11-30',label:'出港',isChanged:true,time:'13:00'}])[0]"),'父島出港 本日13:00に変更');
assert.equal(run("ogaChangeLines(null,'2026-11-30',[],[{date:'2026-11-30',label:'入港',isChanged:true,time:'11:30'}])[0]"),'父島入港 本日11:30に変更');
assert.equal(run("ogaChangeLines(null,'2026-11-30',[],[{date:'2026-11-30',label:'出港',cancelled:true}])[0]"),'父島出港 欠航情報');

context.departureExample={out:'11:00発（着時刻未確認）',back:'14:00 → 16:00',changedDirections:['out']};
const exampleLegs=run('hahaDepartures(departureExample)');
assert.equal(exampleLegs[0].changed,true);
assert.equal(exampleLegs[1].changed,false);
const exampleDetails=run("hahaDepartures(departureExample).map(hahaLegDetailHtml)");
assert.ok(exampleDetails[0].includes('11:00に変更'));
assert.ok(exampleDetails[0].includes('text-rose-700'));
assert.ok(exampleDetails[1].includes('14:00'));
assert.ok(exampleDetails[1].includes('haha-origin'));
for(const render of ['hahaLegCompactHtml','hahaLegDetailHtml']){
  const changed=run(`hahaDepartures({back:'12:00',changedDirections:['back']}).map(${render})[0]`);
  assert.ok(changed.includes(render==='hahaLegCompactHtml'?'bg-rose-600 text-white':'text-rose-700') && !changed.includes('haha-origin'));
}
assert.ok(!exampleDetails[1].includes('16:00'));
assert.ok(!exampleDetails[1].includes('変更'));
assert.ok(!exampleDetails[1].includes('text-rose-700'));
assert.ok(run("hahaDepartures(departureExample).map(hahaLegCompactHtml)[0]").includes('bg-rose-600 text-white'));
assert.ok(run("hahaDepartures({out:'欠航・運休',changedDirections:['out']}).map(hahaLegDetailHtml)[0]").includes('欠航・運休'));
run("state.syncOK=true;state.liveData.updated_iso=new Date().toISOString();state.liveData.source_status.hahajima_operator='ok';state.liveData.hahajima_status={target_date:getTodayStr(),is_alert:'true',status:'父島発11:00に変更'};state.liveData.hahajima_live_rows=[{target_date:getTodayStr(),direction:'out',departure:'11:00',is_alert:true,cancelled:false},{target_date:getTodayStr(),direction:'back',departure:'14:00',is_alert:false,cancelled:false}]");
assert.equal(run("applyHahaLive(getTodayStr(),{out:'7:30 → 9:30',back:'14:00 → 16:00'}).changedDirections.join(',')"),'out');
console.log('Departure-only and changed-leg display assertions passed');

context.URL=URL;
// Distinct days with identical titles or missing URLs must not suppress each other.
assert.equal(run(`(()=>{
  const notice={title:'欠航',target_dates:['2026-12-01']};
  const notices=[notice,{title:'欠航',target_dates:['2026-12-02']}];
  return ogaChangeLines(null,'2026-11-30',notices,[]).length;
})()`),2);

assert.equal(manifest.name,'おがカレ');
assert.equal(manifest.short_name,'おがカレ');
assert.ok(html.includes('name="apple-mobile-web-app-title" content="おがカレ"'));
assert.ok(!html.includes('id="ogaStatusDetailBtn"'));
assert.ok(!html.includes('id="hahaStatusDetailBtn"'));
assert.ok(!html.includes('運航変更情報あり・公式確認'));
assert.ok(!html.includes('※予定表です。'));
assert.ok(!html.includes('船の位置は予定に基づく表示です。'));
console.log('Official source link, compact warnings and launcher name assertions passed');

assert.equal(run("calendarLayoutMode('calendar')"),'oga');
assert.equal(run("calendarLayoutMode('hahajima')"),'haha');
assert.equal(run("calendarLayoutMode('home')"),'');
assert.equal(run("hahaCalendarDetailLegs(departureExample).map(l=>l.origin).join(',')"),'父島');
assert.equal(run("hahaCalendarDetailLegs({out:'7:30 → 9:30',back:'14:00 → 16:00'}).length"),2);
assert.equal(run("hahaCalendarDetailLegs({out:'7:30 → 9:30',back:'欠航・運休',changedDirections:['back']}).map(l=>l.origin).join(',')"),'母島');
assert.equal(run("hahaCalendarDetailLegs({out:'7:30 → 9:30',back:'14:00 → 16:00',liveChanged:true}).length"),2);
assert.equal((html.match(/>最新は公式情報へ<\/a>/g)||[]).length,0);
assert.ok(html.includes('grid-auto-rows: minmax(48px, 1fr)'));
assert.ok(html.includes('hahaCalendarDetailLegs(h).map'));
assert.ok(html.includes('legs.map(hahaLegCompactHtml)'));
assert.ok(html.includes('overflow-y-auto'));
console.log('Calendar viewport layout and changed-only detail assertions passed');

assert.equal(run("memoPreview('買い物')"),'買い物');
assert.equal(run("memoPreview('荷物を受け取る予定')"),'荷物を受け…');
assert.equal(run("memoPreview('電話\\n買い物')"),'電話…');
assert.equal(run("memoPreview('   ')"),'');
assert.equal(run("memoPreview('abcdefghijk')"),'abcdefghij…');
assert.equal(run("memoPreview('😀😀😀😀😀😀')"),'😀😀😀😀😀…');
assert.ok(!html.includes("data-memo-done="));
assert.ok(!html.includes("data-memo-expand="));
assert.equal((html.match(/data-memo-open="(?:oga|haha)"/g)||[]).length,2);
assert.ok(html.includes('id="memoFullDialog"'));
assert.ok(html.includes('id="memoFullText"'));
console.log('Compact memo preview and editor controls assertions passed');

assert.equal(run('swipeMonthDirection(-100,10)'),1);
assert.equal(run('swipeMonthDirection(100,10)'),-1);
assert.equal(run('swipeMonthDirection(40,0)'),0);
assert.equal(run('swipeMonthDirection(100,90)'),0);
assert.equal(run('adjacentCalendarMonth(2026,12,1)'),'2027-01');
assert.equal(run('adjacentCalendarMonth(2027,1,-1)'),'2026-12');
assert.ok(!html.includes('Horizontal swipe navigation between tabs'));
assert.ok(html.includes('touch-action: pan-y pinch-zoom'));
console.log('Calendar swipe direction assertions passed');

const release=run('parseAppRelease('+JSON.stringify(html)+')');
assert.ok(release>0);
const swSource=fs.readFileSync('sw.js','utf8');
assert.equal(Number(swSource.match(/CACHE_NAME = 'ogamaru-app-v(\d+)'/)[1]),release,'Bump HTML release and service worker cache together');
assert.equal(run("parseAppRelease('<meta name=\"ogacale-release\" content=\"32\" />')"),32);
assert.equal(run("parseAppRelease('offline')"),0);
const reloadSafe={visible:true,online:true,memoOpen:false,drafts:false,settingsOpen:false,touchActive:false,idle:true};
assert.equal(run("updateReloadAllowed("+JSON.stringify(reloadSafe)+")"),true);
for(const [k,v] of Object.entries(reloadSafe)){
  assert.equal(run("updateReloadAllowed("+JSON.stringify({...reloadSafe,[k]:!v})+")"),false,k);
}
assert.ok(html.includes("updateViaCache:'none'"));
assert.ok(html.includes('manifest.json?v=13'));
assert.equal(manifest.id,'./index.html');
assert.equal(manifest.name,'おがカレ');
assert.ok(swSource.includes("url.searchParams.get('app-update-check') === '1'"));
console.log('App release marker, identity and safe reload assertions passed');

const canonical='https://ogasawara-app.github.io/ogamaru-app/';
assert.ok(html.includes('<link rel="canonical" href="'+canonical+'" />'));
assert.ok(html.includes('<title>おがカレ</title>'));
assert.ok(html.includes('<meta name="description" content="小笠原諸島'));
assert.ok(html.includes('<meta name="robots" content="noindex, follow" />'));
assert.ok(html.includes('<meta property="og:url" content="'+canonical+'" />'));
assert.ok(fs.readFileSync('sitemap.xml','utf8').includes('<loc>'+canonical+'</loc>'));
console.log('Search metadata and sitemap assertions passed');

const shareQr=fs.readFileSync('share-qr.svg','utf8');
assert.ok(html.includes('id="shareQrCode" src="./share-qr.svg"'));
assert.ok(html.indexOf('id="infoModal"')<html.indexOf('id="shareQrCode"'));
assert.ok(html.indexOf('id="shareQrCode"')<html.indexOf('<!-- Terms & Privacy -->'));
assert.ok(shareQr.includes('?install=1</desc>'));
assert.ok(swSource.includes("'./share-qr.svg'"));
console.log('Local share QR and offline cache assertions passed');

const elapsedFixture={title:'11月30日(月)ははじま丸の父島発時刻変更について',body:'11月30日(月)のははじま丸は海上模様が悪いため、父島発を午前11時00分（母島着午後1時00分）に遅らせて運航いたします。折返し母島発は午後2時00分（父島着午後4時）で変更はありません。',target_dates:['2026-11-30']};
const elapsedStatus={target_date:'2026-11-30',status:'父島発 11:00（変更情報あり）',is_alert:'true'};
const elapsedData={source_status:{hahajima_operator:'ok'},hahajima_status:elapsedStatus,alerts:[elapsedFixture],hahajima_live_rows:[{target_date:'2026-11-30',direction:'out',departure:'11:00',is_alert:true,cancelled:false,status:'就航',remarks:'海上不良に伴い運航時刻が変更になります'},{target_date:'2026-11-30',direction:'back',departure:'14:00',is_alert:false,cancelled:false}]};
context.elapsedFixture=elapsedFixture;context.elapsedStatus=elapsedStatus;context.elapsedData=elapsedData;
assert.equal(run("completedHahaNotice(elapsedFixture,elapsedData,'2026-11-30','14:59')"),null);
assert.equal(run("completedHahaNotice(elapsedFixture,elapsedData,'2026-11-30','15:00').direction"),'out');
assert.equal(run("activeHahaStatus(elapsedStatus,elapsedData,'2026-11-30','12:00').is_alert"),'true');
assert.equal(run("activeHahaStatus(elapsedStatus,elapsedData,'2026-11-30','16:07').status"),'変更情報なし');
assert.equal(run("activeHahaStatus({...elapsedStatus,status:elapsedStatus.status+'／母島発 15:00（変更情報あり）'},elapsedData,'2026-11-30','16:07').status"),'母島発 15:00（変更情報あり）');
assert.equal(run("completedHahaNotice({...elapsedFixture,body:'父島発を11時00分に変更します。'},elapsedData,'2026-11-30','16:07')"),null);
assert.equal(run("completedHahaNotice({...elapsedFixture,target_dates:['2026-12-01']},elapsedData,'2026-11-30','16:07')"),null);
assert.equal(run("completedHahaNotice(elapsedFixture,{...elapsedData,hahajima_live_rows:[{...elapsedData.hahajima_live_rows[0],departure:'12:00'}]},'2026-11-30','16:07')"),null);
assert.equal(run("completedHahaNotice(elapsedFixture,{...elapsedData,hahajima_live_rows:[{...elapsedData.hahajima_live_rows[0],cancelled:true}]},'2026-11-30','16:07')"),null);
assert.equal(run("completedHahaNotice(elapsedFixture,{...elapsedData,hahajima_live_rows:[{...elapsedData.hahajima_live_rows[0],remarks:'条件付運航'}]},'2026-11-30','16:07')"),null);
assert.equal(run("completedHahaNotice(elapsedFixture,{...elapsedData,source_status:{hahajima_operator:'error'}},'2026-11-30','16:07')"),null);
assert.ok(!html.includes('...completedHahaNotices()'));
console.log('Elapsed Hahajima notice, separate later leg and unknown arrival assertions passed');

assert.equal(run("alertStatus(activeHahaStatus(elapsedStatus,elapsedData,'2026-11-30','16:07'))"),false);
assert.equal(run("datedHahaAlert(activeHahaStatus(elapsedStatus,elapsedData,'2026-11-30','16:07'),'2026-11-30')"),'');
run("state.liveData={...elapsedData,updated_iso:new Date().toISOString(),notice_schema:1};state.syncOK=true;getTodayStr=()=> '2026-11-30';getJstTimeStr=()=> '16:07'");
assert.equal(run("hahaDisplayAlert().status"),'変更情報なし');
assert.equal(run("hahaChangeLines(hahaDisplayAlert()).length"),0);
assert.equal(run("currentNotices().length"),0);
assert.equal(run("completedHahaNotices().length"),1);
assert.equal(run("applyHahaLive('2026-11-30',{status:'regular',out:'7:30 → 9:30',back:'14:00 → 16:00'}).out"),'11:00発（着時刻未確認）');
assert.equal(run("applyHahaLive('2026-11-30',{status:'regular',out:'7:30 → 9:30',back:'14:00 → 16:00'}).changedDirections.length"),0);
assert.equal(run("Boolean(applyHahaLive('2026-11-30',{status:'regular',out:'7:30 → 9:30',back:'14:00 → 16:00'}).liveChanged)"),false);

assert.equal(run("activeHahaStatus(elapsedStatus,elapsedData,'2026-11-30','14:59').is_alert"),'true');
assert.equal(run("activeHahaStatus(elapsedStatus,elapsedData,'2026-11-30','15:00').is_alert"),'false');

assert.ok(!html.includes('hahaLiveBanner') && !html.includes('hahaBannerText'));
const hahaHeader=html.slice(html.indexOf('id="view-hahajima"'),html.indexOf('id="hahaCalendar"'));
assert.ok(hahaHeader.includes('母＝母島発') && !hahaHeader.includes('運航状況') && !hahaHeader.includes('<a '));
assert.ok(!html.includes('母＝母島発</span>　時刻順'));

 // Calendar dates follow the Japanese date across a month boundary.
run("fullMemoDate=null;pendingCalendarDates.oga=null;pendingCalendarDates.haha=null;state.tab='hahajima';state.simDate='2026-11-30';state.hahaMonth='2026-11';state.hahaSelected='2026-11-30';state.calYear=2026;state.calMonth=11;state.selectedDate='2026-11-30';getTodayStr=()=> '2026-12-01';refreshCurrentDate()");
assert.equal(run("state.hahaMonth+' '+state.hahaSelected"),'2026-12 2026-12-01');
assert.equal(run("state.calYear+'-'+state.calMonth+' '+state.selectedDate"),'2026-12 2026-12-01');
run("state.simDate='2026-12-31';state.hahaMonth='2026-11';state.hahaSelected='2026-11-15';state.calYear=2027;state.calMonth=2;state.selectedDate='2027-02-01';getTodayStr=()=> '2027-01-01';refreshCurrentDate()");
assert.equal(run("state.hahaMonth+' '+state.hahaSelected"),'2026-11 2026-11-15');
assert.equal(run("state.calYear+'-'+state.calMonth+' '+state.selectedDate"),'2027-2 2027-02-01');
run("state.simDate='2026-12-31';state.hahaMonth='2026-12';state.hahaSelected='2026-12-31';fullMemoDate='2026-12-31';refreshCurrentDate()");
assert.equal(run("state.hahaMonth+' '+state.hahaSelected"),'2026-12 2026-12-31');
run("fullMemoDate=null;refreshCurrentDate()");
assert.equal(run("state.hahaMonth+' '+state.hahaSelected"),'2027-01 2027-01-01');
run("state.simDate='2027-01-01';state.hahaMonth='2027-01';state.hahaSelected='2027-01-01';getTodayStr=()=> '2027-01-02';refreshCurrentDate()");
assert.equal(run("state.hahaSelected"),'2027-01-02');
run("state.simDate='2027-04-30';state.hahaMonth='2027-04';state.hahaSelected='2027-04-30';getTodayStr=()=> '2027-05-01';refreshCurrentDate()");
assert.equal(run("state.hahaMonth"),'2027-04');
console.log('Calendar month rollover, manual browsing and memo protection assertions passed');

const homeFixture=[{date:'2026-11-28',type:'arr',label:'入港',time:'11:00'},{date:'2026-12-01',type:'dep',label:'出港',time:'15:00'},{date:'2026-12-05',type:'arr',label:'入港',time:'11:00'},{date:'2026-12-08',type:'dep',label:'出港',time:'15:00'}];
context.homeFixture=homeFixture;
assert.equal(run("homeTimeline(homeFixture,'2026-12-01','07:24').center.date"),'2026-12-01');
assert.equal(run("homeTimeline(homeFixture,'2026-12-01','07:24','2026-12-05_arr').prev.date"),'2026-12-01');
assert.equal(run("homeTimeline(homeFixture,'2026-12-01','07:24','2026-12-05_arr').after.date"),'2026-12-08');
assert.equal(run("homeTimeline(homeFixture,'2026-12-01','07:24','2026-11-28_arr').prev"),null);
assert.equal(run("homeTimeline(homeFixture,'2026-12-01','07:24','2026-11-28_arr').after.date"),'2026-12-01');
assert.equal(run("homeTimeline(homeFixture,'2026-12-01','07:24','missing').center.date"),'2026-12-01');
assert.equal(run("homeTimeline(homeFixture,'2026-12-09','07:24').prev.date"),'2026-12-08');
// The automatic card follows the effective JST time, including a late change across midnight.
assert.equal(run("homeTimeline(homeFixture,'2026-12-01','15:04').center.type"),'dep');
assert.equal(run("homeTimeline(homeFixture,'2026-12-01','15:05').center.type"),'arr');
assert.equal(run("homeTimeline(homeFixture,'2026-12-05','11:04').center.type"),'arr');
assert.equal(run("homeTimeline(homeFixture,'2026-12-05','11:05').center.type"),'dep');
assert.equal(run("homeTimeline([{date:'2026-12-31',time:'23:58'}],'2027-01-01','00:02').center.date"),'2026-12-31');
assert.equal(run("homeTimeline([{date:'2026-12-31',time:'23:58'}],'2027-01-01','00:03').center"),null);
assert.ok(!html.includes('id="homeUnverified"'));
assert.ok(!html.includes('（要公式確認）'));
assert.ok(!html.includes('id="nextTimeNormal"'));
assert.ok(html.includes('id="nextTimeContainer" class="hidden'));
assert.ok(!html.includes('id="changesOfficialLinks"'));
const allOfficialLinks=[...html.matchAll(/<a\b[^>]*href="https:\/\/www\.(?:ogasawarakaiun|tokaikisen)\.co\.jp[^"]*"[^>]*>/g)].map(m=>m.index);
assert.equal(allOfficialLinks.length,0);
console.log('Home timeline selection, single event summary and official link placement assertions passed');

assert.ok(!html.includes('id="homeTimelineLabel"')&&!html.includes('id="homeReturnNext"'));
assert.ok(html.includes('id="homeTodayReset"'));
assert.ok(!html.includes('公式発表の記録（運航実績ではありません）'));
assert.ok(!html.includes('>過去の変更</summary>'));
assert.match(html,/#homeTimelineCard\s*\{[^}]*justify-content:\s*space-evenly;[^}]*flex:\s*0 1 clamp\(/);
console.log('Simplified home labels, history heading and responsive spacing assertions passed');

assert.ok(!html.includes('収録済みの過去の予定ダイヤです。'));

assert.match(html,/<h1\b[^>]*>おがカレ<\/h1>/);
assert.ok(html.includes('<meta property="og:title" content="おがカレ" />'));
assert.ok(html.includes('>非公式</span>'));

// Regression: 2026-12-02 official holiday rows were mistaken for time changes.
run("getTodayStr=()=> '2026-12-02';state.syncOK=true;state.liveData={updated_iso:new Date().toISOString(),notice_schema:1,alerts:[],source_status:{hahajima_operator:'ok'},hahajima_status:{target_date:'2026-12-02',status:'父島発 変更情報あり／母島発 変更情報あり',is_alert:'true'},hahajima_live_rows:['out','back'].map(direction=>({target_date:'2026-12-02',direction,departure:null,cancelled:false,is_alert:true,status:'---',remarks:'運休日'}))}");
assert.equal(run("getDayInfo('2026-12-02').haha.status"),'rest');
assert.equal(run("hahaChangeLines(hahaDisplayAlert()).length"),0);
assert.equal(run("getDayInfo('2026-12-02').haha.out"),'');
run("state.liveData.hahajima_live_rows[0].cancelled=true");
assert.equal(run("getDayInfo('2026-12-02').haha.out"),'欠航・運休');
assert.equal(run("hahaDisplayAlert().is_alert"),'true');
console.log('Scheduled holiday and real cancellation regression assertions passed');

// Home uses short event labels while calendar details keep the port name.
assert.equal(run("getEventsList().find(e=>e.type==='arr').label"),'入港');
assert.equal(run("getEventsList().find(e=>e.type==='dep').label"),'出港');
assert.equal(run("getDayInfo('2026-12-17').ogamaru.label"),'父島入港');
// Check a consecutive holiday and expired legacy alert, without suppressing actual cancellations.
run("getTodayStr=()=> '2026-12-03';state.syncOK=true;state.liveData={updated_iso:new Date().toISOString(),notice_schema:1,alerts:[],source_status:{hahajima_operator:'ok'},hahajima_status:{target_date:'2026-12-03',status:'父島発 変更情報あり／母島発 変更情報あり',is_alert:'true'},hahajima_live_rows:['out','back'].map(direction=>({target_date:'2026-12-03',direction,departure:null,cancelled:false,is_alert:true,status:'---',remarks:'運休日'}))}");
assert.equal(run("getDayInfo('2026-12-03').haha.status"),'rest');
assert.equal(run("hahaChangeLines(hahaDisplayAlert()).length"),0);
run("state.liveData.updated_iso=new Date(Date.now()-70*60000).toISOString()");
assert.equal(run("hahaChangeLines(hahaDisplayAlert()).length"),0);
run("state.liveData.hahajima_live_rows[0].cancelled=true");
assert.equal(run("hahaDisplayAlert().is_alert"),'true');
console.log('Consecutive scheduled holidays and stale legacy alert assertions passed');

assert.equal(run('appViewportHeight(820,740,1)'),740);
assert.equal(run('appViewportHeight(740,820,1)'),740);
assert.equal(run('appViewportHeight(740,0,1)'),740);
assert.equal(run('appViewportHeight(740,370,2)'),null);
console.log('Viewport dimensions and pinch zoom protection passed');

assert.equal(run("externalInstallTarget('Android Chrome','',0,false)"),null);
assert.equal(run("externalInstallTarget('iPhone Line/14','',0,true)"),null);
assert.equal(run("externalInstallTarget('iPhone Line/14','',0,false).name"),'Safari');
assert.equal(run("externalInstallTarget('Macintosh Line/14','MacIntel',5,false).name"),'Safari');
assert.ok(run("externalInstallTarget('Android Line/14','',0,false).href").includes('package=com.android.chrome'));
console.log('LINE browser target and standalone exclusions passed');

// A cached Dec 9 snapshot used decorative brackets and falsely signalled changes.
run("getTodayStr=()=> '2026-12-09';state.syncOK=true;state.liveData={updated_iso:new Date().toISOString(),notice_schema:1,alerts:[],source_status:{hahajima_operator:'ok'},hahajima_status:{target_date:'2026-12-09',status:'父島発 変更情報あり／母島発 変更情報あり',is_alert:'true'},hahajima_live_rows:['out','back'].map(direction=>({target_date:'2026-12-09',direction,departure:null,cancelled:false,is_alert:true,status:'---',remarks:'【運休日】'}))}");
assert.equal(run("getDayInfo('2026-12-09').haha.status"),'rest');
assert.equal(run("hahaDisplayAlert().is_alert"),'false');
run("state.liveData.hahajima_live_rows[0].remarks='【運休日】荒天のため運休'");
assert.equal(run("getDayInfo('2026-12-09').haha.liveChanged"),true);
assert.equal(run("hahaDisplayAlert().is_alert"),'true');
console.log('Decorated holiday and real alert preservation passed');

// Removed features must be absent from both markup and implementation.
for (const removed of ['archiveTableContainer','renderArchiveTable','view-changes','renderChanges','navChangeDot','noticeCard','compactNoticeRows','HAHAJIMA_SPECIAL','depChanged: true']) {
  assert.ok(!html.includes(removed),removed);
}
assert.deepEqual(Array.from(run('TAB_ORDER')),['home','calendar','hahajima']);
assert.equal(run("BASE_VOYAGES.some(v=>v.tokyoArr<'2026-12-01')"),false);
assert.equal(run("getDayInfo('2026-12-01').ogamaru.role"),'dep');
assert.equal(run("getDayInfo('2026-12-12').haha.status"),'post_arr');
assert.equal(run("getDayInfo('2026-11-03').haha.status"),'unknown');
console.log('Archive UI, renderer, historic overrides and changes page removed; shared calendar preserved');

// An official early departure replaces the old event without moving Hahajima.
run(`state.liveData={schema_version:2,persisted_overrides:[
 {original_date:'2026-12-20',target_date:'2026-12-19',type:'dep',new_time:'15:00'}]}`);
assert.equal(run("getDayInfo('2026-12-19').ogamaru.role"),"dep");
assert.equal(run("getDayInfo('2026-12-19').ogamaru.isChanged"),true);
assert.equal(run("getDayInfo('2026-12-20').ogamaru.role"),"none");
assert.equal(run("getDayInfo('2026-12-19').haha.status"),"regular");
assert.equal(run("getDayInfo('2026-12-20').haha.status"),"dep_conn");
assert.equal(run("getEventsList().filter(e=>e.type==='dep' && e.date==='2026-12-19' && e.isChanged).length"),1);
assert.equal(run("getEventsList().some(e=>e.date==='2026-12-20')"),false);
assert.equal(run("ogaChangeLines(null,'2026-12-18',[],getEventsList()).join()"),'12/19 父島出港 15:00に変更');
assert.equal(run("ogaChangeLines(null,'2026-12-19',[],getEventsList()).join()"),'父島出港 本日15:00に変更');
assert.equal(run("ogaChangeLines(null,'2026-12-20',[],getEventsList()).length"),0);
run("state.liveData.persisted_overrides=[]");
assert.equal(run("getDayInfo('2026-12-20').ogamaru.role"),"dep");

run(`getTodayStr=()=> '2026-12-18';state.liveData={schema_version:2,confirmation_schema:1,notice_schema:2,
 alerts:[{vessel:'haha',target_dates:['2026-12-19'],confirmed_ships:['haha'],direction:'back',old_departure:'14:00',new_departure:'12:00',kind:'time_change'}]}`);
assert.equal(run("getDayInfo('2026-12-19').haha.back"),"12:00発（着時刻未確認）");
assert.equal(run("getDayInfo('2026-12-19').haha.out"),"7:30 → 9:30");
assert.equal(run("getDayInfo('2026-12-20').haha.back"),"12:00 → 14:00");
run("getTodayStr=()=> '2026-12-19';state.liveData.hahajima_live_rows=[{target_date:'2026-12-19',direction:'back',cancelled:true}]");
assert.equal(run("getDayInfo('2026-12-19').haha.back"),"欠航・運休");

run(`getTodayStr=()=> '2026-12-18';state.liveData={schema_version:2,notice_schema:2,persisted_overrides:[
 {original_date:'2026-12-20',target_date:'2026-12-19',type:'dep',new_time:'15:00',tokyo_arrival:'2026-12-20',tokyo_time:'15:00'}],
 alerts:[{vessel:'haha',source:'official_pair',target_dates:['2026-12-19'],confirmed_ships:['haha'],direction:'back',old_departure:'14:00',new_departure:'12:00',new_arrival:'14:00',kind:'time_change'}]}`);
assert.equal(run("getDayInfo('2026-12-19').haha.back"),"12:00 → 14:00");
assert.equal(run("getJstTimeStr=()=> '14:55';getShipStatus('2026-12-20')"),"航海中（父島 → 東京）");
assert.equal(run("getJstTimeStr=()=> '15:05';getShipStatus('2026-12-20')"),"東京（竹芝）停泊中");


// The changed departure badge is confined to the Hahajima calendar.
assert.ok(!html.includes('calHahaChanges'));
assert.ok(!app.slice(app.indexOf('function renderCalendar()'),app.indexOf('function compactNoticeTitle(')).includes('hahaLegCompactHtml'));
const returnDay=run("hahaDepartures(getDayInfo('2026-12-19').haha).map(hahaLegCompactHtml)");
assert.ok(returnDay[0].includes('7:30') && returnDay[0].includes('text-sky-800') && !returnDay[0].includes('ha-change-time'));
assert.ok(returnDay[1].includes('母島発 12:00') && returnDay[1].includes('bg-rose-600 text-white rounded ha-change-time'));
assert.ok(!run("hahaDepartures(getDayInfo('2026-12-20').haha).map(hahaLegCompactHtml).join('')").includes('ha-change-time'));

// Advance changes remain actionable until the day ends. Past legs are quiet.
run(`state.liveData={confirmation_schema:1,notice_schema:2,alerts:[],haha_calendar_changes:[
 {target_date:'2027-01-01',direction:'back',departure:'10:30',cancelled:false},
 {target_date:'2027-01-02',direction:'back',departure:'10:30',cancelled:false}]};
 getTodayStr=()=> '2027-01-01'`);
assert.match(run("hahaChangeLines(null).join()"),/1\/2 母島発10:30に変更/);
assert.equal(run("getDayInfo('2027-01-02').haha.liveChanged"),true);
run("getTodayStr=()=> '2027-01-02'");
const pastLegs=run("hahaDepartures(getDayInfo('2027-01-01').haha)");
assert.equal(pastLegs[0].time,'7:30');
assert.equal(pastLegs[1].time,'10:30');
assert.equal(pastLegs[1].pastChange,'14:00');
assert.equal(run("hahaChangeLines(null).length"),1);
run("getTodayStr=()=> '2026-12-18'");

assert.doesNotMatch(html,/blog\.livedoor\.jp|workers\.dev\/sailing|readBulletin|sailingFlash/);

run(`state.liveData={schema_version:2,persisted_overrides:[],tokyo_departures:[
 {target_date:'2026-12-29',new_time:'13:30',cancelled:false}]};getJstTimeStr=()=> '11:30'`);
assert.equal(run("getDayInfo('2026-12-29').ogamaru.time"),'13:30');
assert.match(run("getShipStatus('2026-12-29')"),/停泊中/);
assert.match(run("ogaChangeLines(null,'2026-12-27',[]).join()"),/12\/29 東京発 13:30に変更/);
assert.equal(run("getEventsList().some(e=>e.date==='2026-12-30')"),false);
run("getJstTimeStr=()=> '13:30'");
assert.match(run("getShipStatus('2026-12-29')"),/航海中/);
run("state.liveData.tokyo_departures=[{target_date:'2026-12-30',original_date:'2026-12-29',new_time:'11:00',cancelled:false}]");
assert.equal(run("getDayInfo('2026-12-29').ogamaru.role"),'tokyoMoved');
assert.equal(run("getDayInfo('2026-12-30').ogamaru.role"),'tokyoDep');
assert.equal(run("getDayInfo('2026-12-30').haha.status"),'arr_conn');
assert.match(run("getShipStatus('2026-12-29')"),/延期/);
assert.match(run("ogaChangeLines(null,'2026-12-29',[]).join()"),/29日 → 12月30日 11:00/);
run("state.liveData.tokyo_departures=[{target_date:'2026-12-29',cancelled:true}]");
assert.equal(run("getDayInfo('2026-12-29').ogamaru.cancelled"),true);
assert.match(run("getShipStatus('2026-12-29')"),/欠航/);
assert.equal(run("getDayInfo('2026-12-30').ogamaru.role"),'arrPending');
assert.equal(run("getDayInfo('2027-01-02').ogamaru.time"),'15:00');
run("state.liveData.tokyo_departures=[{target_date:'2026-12-29',new_time:'11:00',cancelled:false}]");
assert.equal(run("ogaChangeLines(null,'2026-12-27',[]).length"),0);
assert.equal(run("getDayInfo('2026-12-30').ogamaru.role"),'arr');
console.log('Tokyo departure, move, cancellation and regular service passed');
