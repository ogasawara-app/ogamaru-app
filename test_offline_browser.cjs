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
const now = Date.now();
const stamp = new Date(now-60000).toISOString();
const newer = new Date(now-30000).toISOString();
const good = JSON.parse(fs.readFileSync(path.join(root,'schedule_data.json')));
good.updated_iso=stamp;
const confirmed = {...(good.confirmed_view || good),confirmation_schema:1,
  pending_ships:[],confirmed_updated_iso:stamp,oga_confirmed_iso:stamp,haha_confirmed_iso:stamp,
  source_status:good.source_status,alerts:[],unresolved_notices:[],parsed_override:null,
  persisted_overrides:[{target_date:'2026-12-30',type:'arr',new_time:'14:30'}],
  cancellations:[{target_date:'2027-01-02',type:'dep'}],hahajima_live_rows:[]};
delete confirmed.confirmed_view;
good.confirmed_view=confirmed;
let snapshot=good, serveOld=false, brokenAsset=false, hangingAssets=false, dataFailure=false;
const sockets=new Set();
const server=http.createServer((req,res)=>{
  const url=new URL(req.url,'http://localhost');
  let file=decodeURIComponent(url.pathname).replace(/^\/(ogamaru-app|baseline)\//,'');
  if(!file || file.endsWith('/'))file+='index.html';
  if(file.includes('..')){res.writeHead(403).end();return;}
  res.setHeader('Cache-Control','no-store');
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
  await trip.clock.setFixedTime(new Date('2026-12-17T10:00:00+09:00'));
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
  // A newer unresolved observation must retain the confirmed time and timestamp.
  snapshot={...good,updated_iso:newer,confirmed_view:{...confirmed,pending_ships:['oga']}};
  await context.setOffline(false);
  await page.waitForFunction(()=>state.syncOK);
  await assertConfirmed(page);
  assert.equal(await page.evaluate(()=>state.liveData.confirmed_updated_iso),stamp);
  snapshot={...snapshot,confirmed_view:{...confirmed,confirmed_updated_iso:newer,oga_confirmed_iso:newer,
    persisted_overrides:[{target_date:'2026-12-30',type:'arr',new_time:'15:30'}]}};
  // The online event may still be finishing its previous read. Drain it before
  // requesting the changed fixture, rather than reusing the coalesced promise.
  assert.equal(await page.evaluate(async()=>{if(scheduleSyncPromise)await scheduleSyncPromise;return syncScheduleData();}),true);await assertConfirmed(page,'15:30');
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
    page=await restart(upgradeProfile,true);await assertConfirmed(page);
    assert.equal(await page.evaluate(()=>getMemo('2027-01-01')),'旧版のメモ');
    console.log('PASS: baseline upgrade interrupted by a missing asset keeps old worker/data/memos; retry and offline restart succeed');
    await context.close();context=null;
  } else {
    console.log('SKIP: worker upgrade test; sw.js is unchanged (offline and restart checks still ran)');
  }
  // Compare the original external resources with their exact vendored counterparts.
  snapshot=good;browser=await chromium.launch(options);
  const visual=await browser.newContext({...settings,serviceWorkers:'block',reducedMotion:'reduce'});
  await visual.route('**/cdn.tailwindcss.com/**',r=>r.fulfill({path:path.join(root,'assets/vendor/tailwind-3.4.17.js'),contentType:'text/javascript'}));
  await visual.route('**/unpkg.com/lucide@*/**',r=>r.fulfill({path:path.join(root,'assets/vendor/lucide-0.460.0.min.js'),contentType:'text/javascript'}));
  await visual.route('**/fonts.googleapis.com/**',r=>r.fulfill({body:fs.readFileSync(path.join(root,'assets/fonts/fonts-v1.css'),'utf8').replaceAll('url(./',`url(${origin}/ogamaru-app/assets/fonts/`),contentType:'text/css'}));
  await visual.route('**/static.cloudflareinsights.com/**',r=>r.abort());
  const before=await visual.newPage(),after=await visual.newPage();
  for(const p of [before,after])await p.clock.setFixedTime(new Date(now));
  await before.goto(origin+'/baseline/index.html');await after.goto(origin+'/ogamaru-app/index.html');
  await loaded(before);await loaded(after);
  for(const width of [320,390,768]){
    for(const p of [before,after])await p.setViewportSize({width,height:844});
    for(const tab of ['home','calendar','hahajima']){
      for(const p of [before,after])await p.evaluate(async tab=>{switchTab(tab);await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));},tab);
      // v90 changes home spacing, date sizes and startup controls. Compare unchanged
      // text and header, then check the intended size changes against the v89 baseline.
      if(tab==='home' && originalCache==='ogamaru-app-v89' && await after.locator('meta[name="ogacale-release"]').getAttribute('content')==='90'){
        await capture(before,`before-${width}-home`);
        await capture(after,`after-${width}-home`);
        // Chrome can dither the gradient differently depending on the content height.
        // Compare the exact styles and geometry of every header element.
        const headers=await Promise.all([before,after].map(p=>p.locator('header, header *').evaluateAll(nodes=>
          nodes.map(el=>{
            const css=getComputedStyle(el);
            return [el.outerHTML,el.getBoundingClientRect().toJSON(),css.background,css.color,css.font,css.opacity];
          })
        )));
        assert.deepEqual(headers[1],headers[0],`Header changed: ${width}px`);
        for(const selector of ['#homeTimelineCard','.nav-btn','#syncWarningNote','#homeStartupSettings .start-tab-btn']){
          assert.deepEqual(await after.locator(selector).allTextContents(),await before.locator(selector).allTextContents());
        }
        const [old,updated]=await Promise.all([before,after].map(p=>p.evaluate(()=>{
          const el=id=>document.getElementById(id);
          const size=id=>parseFloat(getComputedStyle(el(id)).fontSize);
          const footer=getComputedStyle(el('homeStartupSettings'));
          return {height:el('homeTimelineCard').offsetHeight,prev:size('prevDate'),next:size('nextDate'),
            after:size('afterDate'),footer:size('homeStartupSettings'),border:footer.borderTopWidth};
        })));
        assert.ok(updated.height>old.height && updated.next>old.next);
        for(const key of ['prev','after'])assert.ok(Math.abs(updated[key]-old[key]*.75)<.01);
        assert.ok(updated.footer<old.footer && updated.border==='0px');
        continue;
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
