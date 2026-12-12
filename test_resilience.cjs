const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const html=fs.readFileSync('index.html','utf8');
const app=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(x=>x[1]).sort((a,b)=>b.length-a.length)[0];
const prefix=app.split('// 5. Event Listeners & Init')[0];
const sync=app.slice(app.indexOf('    // Reject malformed snapshots'),app.indexOf("    document.getElementById('calPrevMonth').addEventListener"));
const timers=new Map();let timerId=0;
const context=vm.createContext({console,AbortController,document:{addEventListener(){}},setTimeout(fn){timers.set(++timerId,fn);return timerId;},clearTimeout(id){timers.delete(id);}});
vm.runInContext(prefix+'\n'+sync+`\nrefreshCurrentDate=()=>{};applyCurrentScenario=()=>{getEventsList();currentNotices();hahaDisplayAlert();};globalThis.run=s=>eval(s);`,context);
const run=context.run;
const good=JSON.parse(fs.readFileSync('schedule_data.json','utf8'));
delete good.confirmed_view; // Legacy-format tests mutate the observation itself.
good.cancellations=[{target_date:'2026-12-05',type:'arr'},{target_date:'2026-12-08',type:'dep'}];
good.persisted_overrides=[{target_date:'2026-12-11',type:'arr',new_time:'14:30'}];
const respond=(data,offline=false)=>({ok:true,headers:{get:()=>offline?'1':null},json:async()=>data});
async function main(){
  context.fetch=async()=>respond(good);
  assert.equal(await run('syncScheduleData()'),true);
  const kept=run('state.liveData');
  assert.equal(run("getDayInfo('2026-12-05').ogamaru.cancelled"),true);
  assert.equal(run("getDayInfo('2026-12-08').ogamaru.cancelled"),true);
  assert.equal(run("getDayInfo('2026-12-11').ogamaru.time"),'14:30');
  const bad=[{...good,updated_iso:'2099-01-01T00:00:00Z'},{...good,cancellations:[{cancelled:'false'}]},{...good,alerts:[null]},{...good,alerts:[{target_dates:{}}]},{...good,cancellations:[null]},{...good,hahajima_live_rows:{}},{...good,hahajima_status:{status:42}},{...good,unresolved_notices:'broken'}];
  for(const data of bad){context.fetch=async()=>respond(data);assert.equal(await run('syncScheduleData()'),false);assert.equal(run('state.liveData'),kept);}
  context.fetch=async()=>{throw Error('offline');};
  assert.equal(await run('syncScheduleData()'),false);assert.equal(run('state.liveData'),kept);
  context.fetch=async()=>respond({...good,updated_iso:'2000-01-01T00:00:00Z',cancellations:[]});
  assert.equal(await run('syncScheduleData()'),false);assert.equal(run('state.liveData'),kept);
  context.fetch=async()=>respond(good,true);assert.equal(await run('syncScheduleData()'),false);assert.equal(run('dataFresh()'),false);
  // A hanging network and a hanging response body must both release the sync lock.
  for(const bodyOnly of [false,true]){
    let signal,calls=0;
    context.fetch=async(_,options)=>{signal=options.signal;calls++;return bodyOnly?{ok:true,headers:{get:()=>null},json:()=>new Promise(()=>{})}:new Promise(()=>{});};
    const pending=run('syncScheduleData()');assert.equal(run('syncScheduleData()'),pending);
    await Promise.resolve();for(const callback of [...timers.values()])callback();
    assert.equal(await pending,false);assert.equal(signal.aborted,true);assert.equal(calls,1);assert.equal(run('scheduleSyncPromise'),null);assert.equal(timers.size,0);
    context.fetch=async()=>respond(good);assert.equal(await run('syncScheduleData()'),true);
  }
  // Invalid JSON must not poison the subsequent valid download.
  context.fetch=async()=>({ok:true,json:async()=>{throw SyntaxError('truncated');}});
  assert.equal(await run('syncScheduleData()'),false);
  context.fetch=async()=>respond(good);assert.equal(await run('syncScheduleData()'),true);
  // Confirm CSS and markup are untouched by comparing separately during review.
  console.log('Snapshot corruption, rollback, offline, fetch/body timeout, deduplication and recovery passed');
  // Confirmed presentation survives a newer unresolved observation, then recovers.
  const oldTime=new Date(Date.now()-120*60000).toISOString();
  const newTime=new Date().toISOString();
  const view={confirmation_schema:1,pending_ships:['oga','haha'],confirmed_updated_iso:oldTime,oga_confirmed_iso:oldTime,haha_confirmed_iso:oldTime,
    source_status:{ogamaru_next:'ok',ogamaru_info:'ok',ogamaru_blog_feed:'ogamaru_blog_feed: ok (2 items)',hahajima_operator:'ok'},
    next_summary:'',alerts:[],unresolved_notices:[],parsed_override:null,persisted_overrides:[{target_date:'2026-12-11',type:'arr',new_time:'14:30'}],cancellations:[],
    hahajima_status:{target_date:'2026-12-09',status:'父島発 11:00（変更情報あり）',is_alert:'true'},
    hahajima_live_rows:[{target_date:'2026-12-09',direction:'out',departure:'11:00',is_alert:true,cancelled:false}]};
  run("getTodayStr=()=> '2026-12-09'");
  const pending={...good,updated_iso:newTime,next_summary:'12/14 父島出港変更・時刻未定',alerts:[{title:'運航変更あり（要確認）',target_dates:['2026-12-14']}],confirmed_view:view};
  context.fetch=async()=>respond(pending);assert.equal(await run('syncScheduleData()'),true);
  assert.equal(run('SCENARIOS.live'),null);
  assert.equal(run('currentNotices().length'),0);
  assert.equal(run("getDayInfo('2026-12-11').ogamaru.time"),'14:30');
  assert.ok(run("getDayInfo('2026-12-09').haha.out").startsWith('11:00'));
  context.oldStamp=oldTime;assert.equal(run('updateTimestampText(state.liveData)'),run('updateTimestampText({updated_iso:oldStamp})'));
  const keptView=run('state.liveData');
  context.fetch=async()=>respond({...pending,confirmed_view:{...view,alerts:'broken'}});
  assert.equal(await run('syncScheduleData()'),false);assert.equal(run('state.liveData'),keptView);
  const recovered={...view,pending_ships:[],confirmed_updated_iso:newTime,oga_confirmed_iso:newTime,haha_confirmed_iso:newTime,hahajima_live_rows:[{...view.hahajima_live_rows[0],departure:'12:00'}]};
  context.fetch=async()=>respond({...pending,confirmed_view:recovered});assert.equal(await run('syncScheduleData()'),true);
  assert.ok(run("getDayInfo('2026-12-09').haha.out").startsWith('12:00'));
  assert.notEqual(run('updateTimestampText(state.liveData)'),run('updateTimestampText({updated_iso:oldStamp})'));
  console.log('Unconfirmed updates keep prior times and timestamp; confirmed recovery resumes display');
  await workerTests();
}
async function workerTests(){
  const handlers={};const waits=new Map();let id=0;
  const cached=new Response('{"cached":true}');
  let mode='hang',lastSignal;
  const cache={match:async()=>cached.clone(),put:async()=>mode==='body'?new Promise(()=>{}):undefined};
  const ctx=vm.createContext({URL,Request,Response,Headers,AbortController,Promise,Error,
    self:{location:{origin:'https://example.org',href:'https://example.org/sw.js'},addEventListener:(type,fn)=>handlers[type]=fn},
    caches:{open:async()=>cache},setTimeout:fn=>{waits.set(++id,fn);return id;},clearTimeout:id=>waits.delete(id),
    fetch:async(req,opts)=>{lastSignal=opts.signal;if(mode==='hang')return new Promise(()=>{});if(mode==='error')throw Error('offline');if(mode==='503')return new Response('',{status:503});return new Response('fresh');}
  });
  vm.runInContext(fs.readFileSync('sw.js','utf8'),ctx);
  for(mode of ['hang','body','error','503','ok']){
    let response;handlers.fetch({request:new Request('https://example.org/schedule_data.json?t=1'),respondWith:p=>response=p});
    await new Promise(resolve=>setImmediate(resolve));
    if(['hang','body'].includes(mode))for(const fn of [...waits.values()])fn();
    const result=await response;
    assert.equal(result.status,200);assert.equal(result.headers.get('X-Ogamaru-Offline'),mode==='ok'?null:'1');
    assert.equal(await result.text(),mode==='ok'?'fresh':'{"cached":true}');assert.equal(waits.size,0);
    if(['hang','body'].includes(mode))assert.equal(lastSignal.aborted,true);
  }
  console.log('Service worker timeout, offline cache, server error and recovery passed');
}
main().catch(e=>{console.error(e);process.exitCode=1;});

async function retentionTests(){
  const entries=new Map(), handlers={};let failCopy=false;
  const schedule='https://example.org/app/schedule_data.json';
  const external='https://cdn.tailwindcss.com/3.4.17';
  const cacheFor=key=>({
    keys:async()=>[...entries.get(key).keys()].map(url=>new Request(url)),
    delete:async req=>entries.get(key).delete(typeof req==='string'?req:req.url),
    match:async req=>entries.get(key).get(typeof req==='string'?req:req.url)?.clone(),
    put:async(req,res)=>{if(failCopy&&key==='ogacale-data-v1')throw Error('quota');entries.get(key).set(typeof req==='string'?req:req.url,res.clone());}
  });
  const ctx=vm.createContext({URL,Request,Response,Headers,AbortController,setTimeout,clearTimeout,
    self:{location:{origin:'https://example.org',href:'https://example.org/sw.js'},clients:{claim:async()=>{}},addEventListener:(type,fn)=>handlers[type]=fn},
    caches:{keys:async()=>[...entries.keys()],delete:async key=>entries.delete(key),open:async key=>{if(!entries.has(key))entries.set(key,new Map());return cacheFor(key);}},
    fetch:async()=>{throw Error('offline');}
  });
  const version=fs.readFileSync('sw.js','utf8').match(/const CACHE_NAME = '([^']+)'/)[1];
  vm.runInContext(fs.readFileSync('sw.js','utf8'),ctx);
  const stamp=date=>new Response(JSON.stringify({updated_iso:date,alerts:[]}));
  const activate=()=>{let p;handlers.activate({waitUntil:x=>p=x});return p;};
  const read=()=>{let p;handlers.fetch({request:new Request(schedule+'?t=1'),respondWith:x=>p=x});return p;};
  entries.set('ogacale-data-v1',new Map([['https://example.org/app/schedule_history.csv',new Response('retired history')]]));
  entries.set('ogamaru-app-v48',new Map([[schedule,stamp('2026-12-01T00:00:00Z')]]));
  entries.set('ogamaru-app-v49',new Map([[schedule,stamp('2026-12-02T00:00:00Z')],[external,new Response('cached-css')]]));
  await activate();
  assert.equal(entries.has('ogamaru-app-v49'),false);
  assert.equal(await cacheFor('ogacale-data-v1').match('https://example.org/app/schedule_history.csv'),undefined);
  let gone;handlers.fetch({request:new Request('https://example.org/app/schedule_history.csv'),respondWith:p=>gone=p});
  assert.equal((await gone).status,410);
  let response=await read();assert.equal(response.headers.get('X-Ogamaru-Offline'),'1');assert.equal((await response.json()).updated_iso,'2026-12-02T00:00:00Z');
  assert.equal(await (await cacheFor(version).match(external)).text(),'cached-css');
  // A later application release keeps the independent data cache intact.
  vm.runInContext(fs.readFileSync('sw.js','utf8').replaceAll(version,'ogamaru-app-v999'),vm.createContext({...ctx}));
  await activate();assert.equal((await (await read()).json()).updated_iso,'2026-12-02T00:00:00Z');
  entries.set('ogamaru-app-v49',new Map([[schedule,stamp('2026-12-03T00:00:00Z')]]));failCopy=true;
  await activate();assert.equal(entries.has('ogamaru-app-v49'),true);
  failCopy=false;await activate();assert.equal((await (await read()).json()).updated_iso,'2026-12-03T00:00:00Z');
  console.log('Cache migration, newest snapshot, external styling, repeated upgrades and failed-copy recovery passed');
}
retentionTests().catch(e=>{console.error(e);process.exitCode=1;});

// Show only the data timestamp, including offline, stale and recovery states.
const statusNode={};
const statusContext=vm.createContext({document:{addEventListener(){},getElementById(){return statusNode;}},navigator:{onLine:true}});
vm.runInContext(prefix+';globalThis.run=s=>eval(s);',statusContext);
const statusRun=statusContext.run;
statusRun('state.liveData={updated_iso:new Date().toISOString()};state.syncOK=true;renderUpdateTimestamp()');
assert.ok(!statusNode.textContent.includes('（'));
statusRun('navigator.onLine=false;renderUpdateTimestamp()');assert.equal(statusNode.textContent,statusRun('updateTimestampText(state.liveData)'));
statusRun('navigator.onLine=true;state.syncOK=false;renderUpdateTimestamp()');assert.equal(statusNode.textContent,statusRun('updateTimestampText(state.liveData)'));
statusRun('state.syncOK=true;state.liveData.updated_iso=new Date(Date.now()-66*60000).toISOString();renderUpdateTimestamp()');assert.equal(statusNode.textContent,statusRun('updateTimestampText(state.liveData)'));
statusRun('state.liveData.updated_iso=new Date().toISOString();renderUpdateTimestamp()');assert.ok(!statusNode.textContent.includes('（'));
console.log('Offline, failed update, stale data and recovered timestamp states passed');
