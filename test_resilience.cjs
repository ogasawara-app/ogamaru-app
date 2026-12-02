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
  await workerTests();
}
async function workerTests(){
  const handlers={};const waits=new Map();let id=0;
  const cached=new Response('{"cached":true}');
  let mode='hang',lastSignal;
  const cache={match:async()=>cached.clone(),put:async()=>mode==='body'?new Promise(()=>{}):undefined};
  const ctx=vm.createContext({URL,Request,Response,Headers,AbortController,Promise,Error,
    self:{location:{origin:'https://example.org'},addEventListener:(type,fn)=>handlers[type]=fn},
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
