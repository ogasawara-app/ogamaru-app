// Real service worker, persistent browser profile, HTTP cache disabled on restart.
// Uses an isolated localhost server: it never modifies production or live data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const http = require('node:http');
const {execFileSync} = require('node:child_process');
const {chromium} = require('playwright');
const root = __dirname;
const base = process.env.OGACALE_BASE_REF || 'origin/main';
const originalHtml = execFileSync('git',['show',`${base}:index.html`],{encoding:'utf8'});
const originalSw = execFileSync('git',['show',`${base}:sw.js`],{encoding:'utf8'});
const originalCache = originalSw.match(/const CACHE_NAME = '([^']+)'/)?.[1];
assert.ok(originalCache, 'baseline cache name must be known');
const originalManifest = execFileSync('git',['show',`${base}:manifest.json`],{encoding:'utf8'});
assert.equal(fs.readFileSync(path.join(root,'manifest.json'),'utf8'),originalManifest,'PWA identity must not change');
// Use the arrival scenario's clock for every page and its cached data.
// Real-time snapshots would be rejected as future data on the offline trip page.
const now = Date.parse('2026-12-17T10:00:00+09:00');
const stamp = new Date(now-60000).toISOString();
const newer = new Date(now-30000).toISOString();
const good = JSON.parse(fs.readFileSync(path.join(root,'schedule_data.json')));
good.updated_iso=stamp;
// Use deterministic changes around the simulated Dec 17 clock, independent of the live feed.
good.haha_calendar_changes=[
  {target_date:'2026-12-16',direction:'back',departure:'10:30',cancelled:false},
  {target_date:'2026-12-19',direction:'back',departure:'12:00',cancelled:false}
];
const confirmed = {...(good.confirmed_view || good),confirmation_schema:1,
  pending_ships:[],confirmed_updated_iso:stamp,oga_confirmed_iso:stamp,haha_confirmed_iso:stamp,
  source_status:good.source_status,alerts:[],unresolved_notices:[],parsed_override:null,
  persisted_overrides:[{target_date:'2026-12-30',type:'arr',new_time:'14:30'}],
  cancellations:[{target_date:'2027-01-02',type:'dep'}],hahajima_live_rows:[]};
delete confirmed.confirmed_view;
good.confirmed_view=confirmed;
let snapshot=good, serveOld=false, brokenAsset=false, hangingAssets=false, dataFailure=false;
const fontRequests=[];
const sockets=new Set();
const server=http.createServer((req,res)=>{
  const url=new URL(req.url,'http://localhost');
  let file=decodeURIComponent(url.pathname).replace(/^\/(ogamaru-app|baseline)\//,'');
  if(!file || file.endsWith('/'))file+='index.html';
  if(file.includes('..')){res.writeHead(403).end();return;}
  res.setHeader('Cache-Control','no-store');
  if(file.endsWith('.woff2'))fontRequests.push(file);
  if(file==='schedule_data.json'){
    res.setHeader('Content-Type','application/json');
    res.writeHead(dataFailure?503:200).end(JSON.stringify(snapshot));return;
  }
  if(file.startsWith('assets/') && hangingAssets)return;
  if(file==='assets/vendor/lucide-0.460.0.min.js' && brokenAsset){res.writeHead(503).end('interrupted download');return;}
  const isBaseline=url.pathname.startsWith('/baseline/');
  let body;
  if(file==='index.html'&&(serveOld||isBaseline))body=originalHtml;
  else if(file==='sw.js'&&serveOld)body=originalSw;
  else {
    try { body=fs.readFileSync(path.join(root,file)); }
    catch (_) {res.writeHead(404).end();return;}
  }
  const types={'.html':'text/html','.js':'text/javascript','.css':'text/css','.json':'application/json','.woff2':'font/woff2','.png':'image/png','.svg':'image/svg+xml'};
  res.setHeader('Content-Type',types[path.extname(file)]||'application/octet-stream');res.end(body);
});
server.on('connection',s=>{sockets.add(s);s.on('close',()=>sockets.delete(s));});
const options={headless:true,args:['--no-sandbox'],...(process.env.OGACALE_BROWSER_EXECUTABLE ? {executablePath:process.env.OGACALE_BROWSER_EXECUTABLE} : {channel:process.env.OGACALE_BROWSER_CHANNEL ?? 'chrome'})};
if(options.channel==='')delete options.channel;
const profile=fs.mkdtempSync(path.join(os.tmpdir(),'ogacale-offline-'));
const upgradeProfile=fs.mkdtempSync(path.join(os.tmpdir(),'ogacale-upgrade-'));
let context,browser,origin;
const errors=[],visualIssues=[];
const artifacts=path.join(root,'offline-test-results');fs.mkdirSync(artifacts,{recursive:true});
async function capture(page,name){
  // Closing the memo leaves the pointer over a day cell only on the online path.
  await page.mouse.move(0,0);
  await page.evaluate(()=>document.activeElement.blur());
  await page.evaluate(()=>document.fonts.ready);
  const shot=await page.screenshot({path:path.join(artifacts,name+'.png'),animations:'disabled'});
  const detail=await page.evaluate(()=>({text:document.body.innerText,viewport:{width:innerWidth,height:innerHeight},
    elements:[...document.querySelectorAll('#view-calendar *, #lastUpdated')].filter(e=>e.getBoundingClientRect().height).map(e=>({tag:e.tagName,id:e.id,text:e.textContent.slice(0,80),class:e.className,rect:e.getBoundingClientRect().toJSON(),font:getComputedStyle(e).font,background:getComputedStyle(e).backgroundColor,color:getComputedStyle(e).color}))}));
  fs.writeFileSync(path.join(artifacts,name+'.json'),JSON.stringify(detail,null,2));
  return shot;
}
const settings={viewport:{width:390,height:844},isMobile:true,hasTouch:true};
async function persistent(dir,offline=false,legacy=false){
  const ctx=await chromium.launchPersistentContext(dir,{...options,...settings,offline});
  await ctx.clock.setFixedTime(new Date(now));
  // Analytics is not part of offline operation. All other third-party requests fail.
  await ctx.route(/^https:\/\//,r=>{
    const url=r.request().url();
    if(legacy && url.includes('cdn.tailwindcss.com/'))return r.fulfill({path:path.join(root,'assets/vendor/tailwind-3.4.17.js'),contentType:'text/javascript'});
    if(legacy && url.includes('unpkg.com/lucide@'))return r.fulfill({path:path.join(root,'assets/vendor/lucide-0.460.0.min.js'),contentType:'text/javascript'});
    if(legacy && url.includes('fonts.googleapis.com/'))return r.fulfill({body:fs.readFileSync(path.join(root,'assets/fonts/fonts-v1.css'),'utf8').replaceAll('url(./',`url(${origin}/ogamaru-app/assets/fonts/`),contentType:'text/css'});
    return r.abort();
  });
  ctx.on('page',page=>page.on('pageerror',e=>errors.push(e.message)));
  return ctx;
}
async function loaded(page){
  await page.waitForFunction(()=>typeof state!=='undefined' && state.liveData!==null);
  await page.evaluate(()=>document.fonts.ready);
}
async function controlled(page){
  await page.evaluate(()=>navigator.serviceWorker.ready);
  await page.waitForFunction(()=>navigator.serviceWorker.controller!==null);
  await page.waitForFunction(async()=>!!(await(await caches.open('ogacale-data-v1')).match(new URL('./schedule_data.json',location.href).href)));
}
async function memo(page,value,edit=false){
  await page.evaluate(()=>{state.selectedDate='2027-01-01';state.calYear=2027;state.calMonth=1;switchTab('calendar');});
  await (edit?page.locator('#memoRecord').getByRole('button',{name:'予定メモを編集'}).first():page.locator('#dayMemo')).click();
  await page.locator('#memoFullText').fill(value);await page.locator('#memoFullDone').click();
  assert.equal(await page.evaluate(()=>getMemo('2027-01-01')),value);
}
async function assertConfirmed(page,time='14:30'){
  assert.equal(await page.evaluate(()=>getDayInfo('2026-12-30').ogamaru.time),time);
  assert.equal(await page.evaluate(()=>getDayInfo('2027-01-02').ogamaru.cancelled),true);
}
async function restart(dir,offline=false){
  if(context)await context.close();
  context=await persistent(dir,offline);
  const page=await context.newPage();
  const cdp=await context.newCDPSession(page);
  await cdp.send('Network.enable');await cdp.send('Network.setCacheDisabled',{cacheDisabled:true});
  await page.goto(origin+'/ogamaru-app/index.html?restart=1',{waitUntil:'domcontentloaded'});
  await loaded(page);return page;
}
async function main(){
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));origin=`http://127.0.0.1:${server.address().port}`;
  context=await persistent(profile);
  let page=await context.newPage();
  await page.goto(origin+'/ogamaru-app/index.html',{waitUntil:'domcontentloaded'});
  await loaded(page);await controlled(page);await assertConfirmed(page);
  await memo(page,'初回に保存したメモ');
  // Closing the memo leaves the pointer over a day cell only on the online path.
  await page.mouse.move(0,0);
  await page.evaluate(()=>document.activeElement.blur());
  const online=await capture(page,'online');
  await context.setOffline(true);await page.reload({waitUntil:'domcontentloaded'});await loaded(page);
  await page.evaluate(()=>{state.selectedDate='2027-01-01';state.calYear=2027;state.calMonth=1;switchTab('calendar');});
  await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
  if(!online.equals(await capture(page,'offline')))visualIssues.push('Online/offline screenshot mismatch');
  assert.equal(await page.evaluate(()=>state.syncOK),false);await assertConfirmed(page);
  await memo(page,'圏外で編集したメモ',true);
  page=await restart(profile,true);await assertConfirmed(page);
  // The animated badge is bundled with the offline shell, even after restart.
  const trip=await context.newPage();
  await trip.goto(origin+'/ogamaru-app/index.html',{waitUntil:'domcontentloaded'});
  await loaded(trip);
  await trip.evaluate(()=>switchTab('home'));
  assert.equal(await trip.locator('#nextTypeBadge .smoke').count(),3);
  assert.equal(await trip.locator('#nextTypeBadge').innerText(),'入港');
  await trip.close();
  // The disclosure must be readable offline even if it was never opened online.
  const detailPage=await context.newPage();
  const detailResponse=await detailPage.goto(origin+'/ogamaru-app/analytics-details.html');
  assert.equal(detailResponse.status(),200);
  assert.equal(await detailPage.getByRole('heading',{name:'送信情報',exact:true}).isVisible(),true);
  assert.ok((await detailPage.locator('main').innerText()).includes('Cloudflare, Inc.'));
  await detailPage.close();
  assert.equal(await page.evaluate(()=>getMemo('2027-01-01')),'圏外で編集したメモ');
  await memo(page,'再起動後に編集したメモ',true);
  await page.locator('#dayMemo').click();await page.locator('#memoFullText').fill('削除するメモ');await page.locator('#memoFullDone').click();
  await page.locator('#memoRecord').getByRole('button',{name:'予定メモを削除'}).last().click();
  assert.equal(await page.evaluate(()=>getMemo('2027-01-01')),'再起動後に編集したメモ');
  await page.evaluate(()=>switchTab('hahajima'));
  assert.ok(await page.locator('#view-hahajima').isVisible());
  assert.match(await page.locator('[data-haha-day="2026-12-16"] .ha-past-change').innerText(),/10:30/);
  assert.match(await page.locator('[data-haha-day="2026-12-19"] .ha-change-time').innerText(),/12:00/);
  // A newer unresolved observation must retain the confirmed time and timestamp.
  snapshot={...good,updated_iso:newer,confirmed_view:{...confirmed,pending_ships:['oga']}};
  await context.setOffline(false);
  await page.waitForFunction(()=>state.syncOK);
  await assertConfirmed(page);
  assert.equal(await page.evaluate(()=>state.liveData.confirmed_updated_iso),stamp);
  snapshot={...snapshot,confirmed_view:{...confirmed,confirmed_updated_iso:newer,oga_confirmed_iso:newer,
    persisted_overrides:[{target_date:'2026-12-30',type:'arr',new_time:'15:30'}]}};
  // Hold a real cached response across reconnect. No manual refresh or timer
  // should be needed for the later confirmed departure to replace it.
  await page.evaluate(async()=>{if(scheduleSyncPromise)await scheduleSyncPromise;});
  await context.setOffline(true);
  await page.waitForFunction(()=>!navigator.onLine);
  await page.evaluate(()=>{
    const read=readScheduleResponse;
    readScheduleResponse=async()=>{
      readScheduleResponse=read;
      const result=await read();
      if(!result.online)await new Promise(resolve=>{window.releaseCachedRead=resolve;});
      return result;
    };
    window.reconnected=new Promise(resolve=>window.addEventListener('online',()=>resolve(),{once:true}));
    syncScheduleData();
  });
  await page.waitForFunction(()=>typeof window.releaseCachedRead==='function');
  await context.setOffline(false);
  await page.evaluate(async()=>{await window.reconnected;window.releaseCachedRead();});
  await page.waitForFunction(()=>state.syncOK && state.liveData.confirmed_updated_iso===state.liveData.updated_iso &&
    getDayInfo('2026-12-30').ogamaru.time==='15:30',null,{timeout:10000});
  await assertConfirmed(page,'15:30');
  console.log('PASS: reconnect during a cached read immediately refreshes the confirmed time');
  assert.equal(await page.evaluate(()=>getMemo('2027-01-01')),'再起動後に編集したメモ');
  dataFailure=true;assert.equal(await page.evaluate(async()=>{if(scheduleSyncPromise)await scheduleSyncPromise;return syncScheduleData();}),false);await assertConfirmed(page,'15:30');dataFailure=false;
  page=await restart(profile,true);await assertConfirmed(page,'15:30');
  console.log('PASS: first visit, no third-party access, offline reload, full browser restart, memo add/edit/delete, confirmed/pending/cancelled data, online recovery, HTTP 503, repeat restart');
  // Cached assets should respond immediately even if the server accepts but never answers.
  await context.setOffline(false);hangingAssets=true;
  const asset=await page.evaluate(async()=>{
    const start=performance.now();const res=await fetch('./assets/vendor/lucide-0.460.0.min.js');
    return {ok:res.ok,size:(await res.text()).length,ms:performance.now()-start};
  });
  assert.ok(asset.ok && asset.size>1000 && asset.ms<2000,JSON.stringify(asset));hangingAssets=false;
  await context.close();context=null;
  // Upgrade the actual baseline worker, keeping its data cache and localStorage.
  if(originalSw !== fs.readFileSync(path.join(root,'sw.js'),'utf8')){
    serveOld=true;snapshot=good;
    context=await persistent(upgradeProfile,false,true);
    page=await context.newPage();await page.goto(origin+'/ogamaru-app/index.html',{waitUntil:'domcontentloaded'});
    await page.evaluate(()=>navigator.serviceWorker.ready);await page.waitForFunction(()=>navigator.serviceWorker.controller!==null);
    // Seed a prior confirmed snapshot and legacy string-format memo before upgrading.
    await page.evaluate(({good,origin})=>Promise.all([
      caches.open('ogacale-data-v1').then(c=>c.put(origin+'/ogamaru-app/schedule_data.json',new Response(JSON.stringify(good),{headers:{'Content-Type':'application/json'}}))),
      Promise.resolve(localStorage.setItem('ogamaru_day_memos_v1',JSON.stringify({'2027-01-01':'旧版のメモ'})))
    ]),{good,origin});
    // Measure actual upgrade requests, not navigation or initial font loading.
    await page.evaluate(()=>document.fonts.ready);
    const expectedFonts=fs.readdirSync(path.join(root,'assets/fonts')).filter(f=>f.endsWith('.woff2')).map(f=>'assets/fonts/'+f);
    const retained=await page.evaluate(async files=>{
      const existing=[];
      for(const file of files)if(await caches.match('./'+file))existing.push(file);
      return existing;
    },expectedFonts);
    assert.ok(retained.length>0);
    fontRequests.length=0;
    serveOld=false;brokenAsset=true;
    const failed=await page.evaluate(async()=>{
      const reg=await navigator.serviceWorker.getRegistration();
      const outcome=new Promise(resolve=>reg.addEventListener('updatefound',()=>{
        const worker=reg.installing;worker.addEventListener('statechange',()=>{if(worker.state==='redundant')resolve(true);});
      },{once:true}));
      await reg.update();return outcome;
    });
    assert.equal(failed,true);
    assert.ok(await page.evaluate(name=>caches.has(name),originalCache),'Failed install keeps old shell');
    assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem('ogamaru_day_memos_v1'))['2027-01-01']),'旧版のメモ');
    brokenAsset=false;
    await page.evaluate(async()=>{
      const changed=new Promise(resolve=>navigator.serviceWorker.addEventListener('controllerchange',resolve,{once:true}));
      await(await navigator.serviceWorker.getRegistration()).update();await changed;
    });
    assert.deepEqual(fontRequests.filter(file=>retained.includes(file)),[],'No unchanged font downloads');
    page=await restart(upgradeProfile,true);await assertConfirmed(page);
    const cachedFonts=await page.evaluate(async()=>{
      const cache=await caches.open('ogacale-fonts-v1');
      return (await cache.keys()).map(req=>new URL(req.url).pathname.split('/ogamaru-app/')[1]).sort();
    });
    assert.deepEqual(cachedFonts,expectedFonts.sort());
    assert.equal(await page.evaluate(name=>caches.has(name),originalCache),false,'Replaced shell was cleaned up');
    console.log('PASS: reused',retained.length,'cached fonts, full offline font set present');
    assert.equal(await page.evaluate(()=>getMemo('2027-01-01')),'旧版のメモ');
    console.log('PASS: baseline upgrade interrupted by a missing asset keeps old worker/data/memos; retry and offline restart succeed');
    await context.close();context=null;
  } else {
    console.log('SKIP: worker upgrade test; sw.js is unchanged (offline and restart checks still ran)');
  }
  // Compare the original external resources with their exact vendored counterparts.
  // Compare normal sailing days pixel for pixel. The new badges are asserted
  // separately above after an offline restart and in the calendar layout tests.
  snapshot={...good,haha_calendar_changes:[]};browser=await chromium.launch(options);
  const visual=await browser.newContext({...settings,serviceWorkers:'block',reducedMotion:'reduce'});
  await visual.route('**/cdn.tailwindcss.com/**',r=>r.fulfill({path:path.join(root,'assets/vendor/tailwind-3.4.17.js'),contentType:'text/javascript'}));
  await visual.route('**/unpkg.com/lucide@*/**',r=>r.fulfill({path:path.join(root,'assets/vendor/lucide-0.460.0.min.js'),contentType:'text/javascript'}));
  await visual.route('**/fonts.googleapis.com/**',r=>r.fulfill({body:fs.readFileSync(path.join(root,'assets/fonts/fonts-v1.css'),'utf8').replaceAll('url(./',`url(${origin}/ogamaru-app/assets/fonts/`),contentType:'text/css'}));
  await visual.route('**/static.cloudflareinsights.com/**',r=>r.abort());
  const before=await visual.newPage(),after=await visual.newPage();
  // v103 requires the retired feed status for its "confirmed" label. Supply
  // only that baseline page with its previous status. Exercise the new page
  // and the upgrade checks above with the actual feed-free snapshot.
  if(originalCache==='ogamaru-app-v103' && !('ogamaru_blog_feed' in good.source_status)){
    const previous=JSON.parse(execFileSync('git',['show',`${base}:schedule_data.json`],{encoding:'utf8'}));
    const source_status={...good.source_status,ogamaru_blog_feed:previous.source_status.ogamaru_blog_feed};
    await before.route('**/schedule_data.json*',route=>route.fulfill({json:{
      ...good,source_status,confirmed_view:{...good.confirmed_view,source_status}
    }}));
  }
  for(const p of [before,after])await p.clock.setFixedTime(new Date(now));
  await before.goto(origin+'/baseline/index.html');await after.goto(origin+'/ogamaru-app/index.html');
  await loaded(before);await loaded(after);
  assert.equal(await after.evaluate(()=>ogaConfirmed()),true,'Operator confirmation is independent of the retired feed');
  // At 844px only the home card's flexible spacing and notice padding change.
  // Model those on v107, retaining pixel comparisons for all three tabs.
  if(originalCache==='ogamaru-app-v107'){
    await before.addStyleTag({content:`
      #view-home:not(.hidden) { height: 100%; }
      #homeTimelineCard {
        display: flex; flex-direction: column; justify-content: space-evenly;
        flex: 0 1 clamp(420px, 57dvh, 520px); gap: 8px; padding-block: 8px;
      }
      #homeTodayGroup { margin-bottom: 0; }
      #view-home #operationStatusBox { padding-block: 12px; }
    `});
  }
  for(const width of [320,390,768]){
    if(width!==320 && originalCache==='ogamaru-app-v93'){
      await before.reload();
      await loaded(before);
    }
    for(const p of [before,after])await p.setViewportSize({width,height:844});
    for(const tab of ['home','calendar','hahajima']){
      for(const p of [before,after])await p.evaluate(async tab=>{switchTab(tab);await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));},tab);
      // Model only the approved v93 -> v94 calendar changes on the old page.
      // Keep the original day cells, departure data, memo and detail markup.
      if(originalCache==='ogamaru-app-v93' && tab!=='home'){
        if(tab==='hahajima'){
          const nav=after.locator('.haha-month-nav');
          assert.equal(await nav.locator('button').count(),3);
          const box=await nav.boundingBox();
          assert.deepEqual([box.width,box.height],[111,31]);
          const controls=await after.evaluate(()=>({
            nav:document.querySelector('.haha-month-nav').outerHTML,
            styles:[...document.querySelectorAll('style')].flatMap(el=>[...el.sheet.cssRules])
              .filter(rule=>/haha-month-nav|#haha(Prev|Next)Month|^@media.*#view-hahajima h2/s.test(rule.cssText))
              .map(rule=>rule.cssText).join('\n')
          }));
          await before.evaluate(({nav,styles})=>{
            const style=document.createElement('style');
            style.textContent=styles;
            document.head.append(style);
            const select=document.querySelector('#hahaMonthSelect');
            if(select)select.outerHTML=nav;
            const legend=document.querySelector('#hahaCalendar > p');
            const row=document.querySelector('#hahaTodayBtn')?.parentElement;
            if(row){
              row.className='flex items-center justify-center gap-4 text-[11px] font-bold mb-2';
              row.replaceChildren(...legend.querySelectorAll('span'));
              for(const label of row.children)label.classList.remove('font-semibold');
            }
            legend.remove();
          },controls);
        }
        await before.addStyleTag({content:`
          #calDetailCard .text-teal-800, #hahaDetailCard .text-teal-800,
          #view-hahajima span.text-teal-800, #hahaCalendar [aria-label^="母島発"].text-teal-800 {
            color: #007d61;
          }`});
        await before.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
      }
      const a=await capture(before,`before-${width}-${tab}`),b=await capture(after,`after-${width}-${tab}`);
      if(!a.equals(b))visualIssues.push(`Appearance changed: ${width}px ${tab}`);
    }
  }
  assert.deepEqual(visualIssues,[]);
  console.log('PASS: before/after screenshot checks for three tabs at 320, 390, 768px; manifest byte-identical');
  assert.deepEqual(errors,[],'New version browser errors');
}
main().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{
  if(context)await context.close();if(browser)await browser.close();
  for(const socket of sockets)socket.destroy();await new Promise(resolve=>server.close(resolve));
  fs.rmSync(profile,{recursive:true,force:true});fs.rmSync(upgradeProfile,{recursive:true,force:true});
});
