const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const testUrl=process.env.OGACALE_TEST_URL || 'http://127.0.0.1:8765';
const channel=process.env.OGACALE_BROWSER_CHANNEL ?? 'chrome';
(async()=>{
  const browser=await chromium.launch({...(process.env.OGACALE_BROWSER_EXECUTABLE ? {executablePath:process.env.OGACALE_BROWSER_EXECUTABLE} : channel ? {channel} : {}),headless:true,args:['--no-sandbox']});
  try {
    // These tests use isolated browser contexts. Run the reload/idle checks
    // alongside the interaction suite without shortening either observation.
    await Promise.all([checkScreens(),checkRelease()]);
  } finally { await browser.close(); }
  async function checkScreens() {
    // Exercise the exact Python serializer output in Chrome, including the expiry boundary.
    const minimal=JSON.parse(require('node:child_process').execFileSync('python',['test_source_minimization.py'],{encoding:'utf8'}));
    const mc=await browser.newContext({viewport:{width:390,height:740},isMobile:true,hasTouch:true,serviceWorkers:'block'});
    await mc.route('**/schedule_data.json?*', route=>route.fulfill({json:minimal}));
    const mp=await mc.newPage();
    const minimalErrors=[];mp.on('pageerror',e=>minimalErrors.push(e.message));
    await mp.clock.setFixedTime(new Date('2026-11-30T14:59:00+09:00'));
    await mp.goto(testUrl+'/index.html',{waitUntil:'domcontentloaded'});
    await mp.evaluate(()=>syncScheduleData());
    assert.equal(await mp.evaluate(()=>state.liveData.notice_schema),2);
    await mp.evaluate(()=>switchTab('home'));
    let changes=await mp.locator('#hahaStatusMainText').innerText();
    assert.ok(changes.includes('父島発'));
    assert.ok(!changes.includes('母島発'));
    assert.ok(!changes.includes('保存禁止'));
    assert.equal(await mp.evaluate(()=>coveredHahaNotice(currentNotices()[0],hahaLiveStatus(),getTodayStr())),true);
    await mp.clock.setFixedTime(new Date('2026-11-30T15:00:00+09:00'));
    await mp.evaluate(()=>renderHome());
    assert.equal(await mp.evaluate(()=>currentNotices().length),0);
    assert.equal(await mp.evaluate(()=>hahaDisplayAlert().is_alert),'false');
    assert.equal(await mp.locator('#hahaStatusDivider').isVisible(),false);
    assert.deepEqual(minimalErrors,[]);
    assert.deepEqual(await mp.locator('.nav-btn').evaluateAll(nodes=>nodes.map(n=>n.dataset.tab)),['home','calendar','hahajima']);
    assert.equal(await mp.locator('#view-changes, #archiveTableContainer, [data-goto="changes"]').count(),0);
    await mp.locator('#openInfoModalBtn').click();
    assert.ok(await mp.locator('#infoModal').isVisible());
    assert.ok(!(await mp.locator('#infoModal').innerText()).includes('過去データ'));
    await mp.locator('#closeInfoModalBtn').click();
    await mp.evaluate(()=>document.fonts.ready);
    assert.ok(await mp.evaluate(()=>{
      const rect=id=>document.getElementById(id).getBoundingClientRect();
      const nav=rect('screenNav'),time=rect('syncWarningNote'),settings=rect('homeStartupSettings');
      return rect('homeTimelineCard').bottom<=nav.top && nav.bottom<=time.top &&
        time.bottom<=settings.top && settings.bottom<=innerHeight && settings.bottom>=innerHeight-24;
    }),'Home: date, navigation, timestamp, then startup settings at bottom');
    const selectedStartup=()=>mp.locator('#homeStartupSettings .start-tab-btn').evaluateAll(buttons=>
      buttons.filter(b=>getComputedStyle(b).textDecorationLine==='underline').map(b=>b.dataset.startTab));
    assert.deepEqual(await selectedStartup(),['calendar']);
    await mp.locator('#homeStartupSettings [data-start-tab="hahajima"]').click();
    assert.deepEqual(await selectedStartup(),['hahajima']);
    assert.deepEqual(await mp.evaluate(()=>[state.tab,getStartTab()]),['home','hahajima']);
    await mp.evaluate(()=>{
      sessionStorage.setItem(APP_RESUME_KEY,JSON.stringify({at:Date.now(),release:currentAppRelease(),view:{tab:'changes'}}));
    });
    await mp.reload({waitUntil:'domcontentloaded'});
    assert.equal(await mp.evaluate(()=>state.tab),'hahajima');
    for(const tab of ['home','calendar','hahajima']){
      await mp.locator('[data-tab="'+tab+'"]').click();
      assert.equal(await mp.evaluate(()=>state.tab),tab);
      assert.ok(await mp.locator('#view-'+tab).isVisible());
      assert.equal(await mp.locator('#homeStartupSettings').isVisible(),tab==='home');
      assert.equal(await mp.locator('#homeActions > #screenNav').count(),tab==='home'?1:0);
      assert.equal(await mp.locator('.nav-btn').count(),3);
      if(tab==='home')assert.deepEqual(await selectedStartup(),['hahajima']);
    }
    assert.deepEqual(minimalErrors,[]);
    // Neither calendar needs the home event list after removing the Hahajima status strip.
    assert.equal(await mp.locator('#view-hahajima #hahaLiveBanner, #hahaBannerText').count(),0);
    // Calendar refreshes must not redraw a hidden ship or reparse memos per cell.
    for (const tab of ['calendar','hahajima','home']){
      const counts=await mp.evaluate(tab=>{
        switchTab(tab);
        const read=readMemos, events=getEventsList, home=renderHome, plan=sailingPlan;
        const calls=[0,0,0,0];
        try {
          readMemos=()=>{calls[0]++;return read();};
          getEventsList=(...args)=>{calls[1]++;return events(...args);};
          sailingPlan=()=>{calls[3]++;return plan();};
          renderHome=()=>{calls[2]++;return home();};
          renderActiveTab();
          return calls;
        } finally {readMemos=read;getEventsList=events;renderHome=home;sailingPlan=plan;}
      },tab);
      assert.deepEqual(counts,{calendar:[1,0,0,1],hahajima:[1,0,0,1],home:[0,1,1,1]}[tab]);
    }
    await mp.clock.setFixedTime(new Date('2027-01-02T08:00:00+09:00'));
    await mp.evaluate(()=>{
      state.liveData={confirmation_schema:1,notice_schema:2,alerts:[],haha_calendar_changes:
        ['2027-01-01','2027-01-02'].map(target_date=>({target_date,direction:'back',departure:'10:30',cancelled:false}))};
      state.hahaMonth='2027-01';
      switchTab('hahajima');
    });
    const yesterday=mp.locator('[data-haha-day="2027-01-01"]');
    assert.equal(await yesterday.locator('.ha-change-time').count(),0);
    assert.match(await yesterday.locator('.ha-past-change').innerText(),/10:30/);
    assert.match(await mp.locator('[data-haha-day="2027-01-02"] .ha-change-time').innerText(),/10:30/);
    await yesterday.click();
    assert.match(await mp.locator('#hahaDetailCard').innerText(),/母島発 14:00 → 10:30/);
    await mc.close();
    // Long dates must leave visible space on both sides, even before web fonts load.
    const dc=await browser.newContext({viewport:{width:390,height:844},isMobile:true,serviceWorkers:'block'});
    const dp=await dc.newPage();
    await dp.goto(testUrl+'/index.html',{waitUntil:'networkidle'});
    await dp.evaluate(async()=>{switchTab('home');await document.fonts.ready;});
    for(const width of [320,360,375,390,412,430,640,768,1024]){
      await dp.setViewportSize({width,height:844});
      const failures=await dp.evaluate(()=>{
        const el=document.getElementById('nextDate'),card=document.getElementById('nextEventBox');
        const failures=[];
        for(const font of ['', 'sans-serif', 'serif']){
          el.style.fontFamily=font;
          for(let month=1;month<=12;month++)for(let day=1;day<=31;day++){
            el.textContent=month+'月'+day+'日';
            const range=document.createRange();range.selectNodeContents(el);
            const text=range.getBoundingClientRect(),box=card.getBoundingClientRect();
            if(text.left-box.left<10||box.right-text.right<10)
              failures.push({font,date:el.textContent,left:text.left-box.left,right:box.right-text.right});
          }
        }
        return failures;
      });
      assert.deepEqual(failures,[],`Home date overflow at ${width}px`);
    }
    // A moved departure adds a badge to today's card while both change rows are visible.
    await dp.evaluate(()=>{
      const date='2026-12-19';
      getTodayStr=()=>date;
      getJstTimeStr=()=>'08:30';
      state.liveData={schema_version:2,notice_schema:2,cancellations:[],
        persisted_overrides:[{target_date:date,original_date:'2026-12-20',type:'dep',new_time:'15:00'}],
        alerts:[{vessel:'haha',confirmed_ships:['haha'],target_dates:[date],is_alert:true,
          direction:'back',kind:'time_change',old_departure:'14:00',new_departure:'12:00',new_arrival:'14:00'}]};
      switchTab('home');
    });
    for(const [width,height] of [[412,820],[390,740],[375,667],[360,640],[320,568]]){
      await dp.setViewportSize({width,height});
      const fit=await dp.evaluate(async()=>{
        refreshAppViewport();
        await document.fonts.ready;
        const main=document.getElementById('mainScroll');
        const rect=id=>document.getElementById(id).getBoundingClientRect();
        const rows=['nextTimeChanged','screenNav','syncWarningNote','ogaStatusMainText','hahaStatusMainText','homeStartupSettings'].map(rect);
        return {scroll:main.scrollHeight-main.clientHeight,
          visible:rows.every((r,i)=>r.height>0 && r.bottom<=innerHeight && (!i || r.top>=rows[i-1].bottom)),
          contained:rect('operationStatusBox').bottom<=main.getBoundingClientRect().bottom};
      });
      assert.deepEqual(fit,{scroll:0,visible:true,contained:true},'Home with both changes at '+width+'x'+height);
    }
    // A confirmed change can appear as a plain sailing in the same-day operator table.
    const expiry=await dp.evaluate(()=>{
      const date=getTodayStr(), data=state.liveData;
      data.alerts[0].source='official_pair';
      data.confirmation_schema=1;
      data.source_status={hahajima_operator:'ok'};
      data.hahajima_status={target_date:date,status:'通常運航',is_alert:'false'};
      const row={target_date:date,direction:'back',departure:'12:00',status:'就航',
        is_alert:false,cancelled:false,scheduled_rest:false,remarks:''};
      data.hahajima_live_rows=[row];
      function inspect(clock){
        getJstTimeStr=()=>clock;
        renderHome();
        const day=getDayInfo(date);
        return [document.getElementById('hahaStatusDivider').getClientRects().length>0,
          day.haha.changedDirections.includes('back'),day.haha.back,
          document.getElementById('ogaStatusMainText').getClientRects().length>0];
      }
      const before=inspect('15:59'), after=inspect('16:00');
      const retained={};
      for(const patch of [{cancelled:true},{remarks:'条件付運航'},{departure:'13:00'},{scheduled_rest:true}]){
        data.hahajima_live_rows=[{...row,...patch}];
        retained[Object.keys(patch)[0]]=currentNotices().length;
      }
      data.hahajima_live_rows=[row,row];
      retained.multipleRows=currentNotices().length;
      data.hahajima_live_rows=[row];
      data.pending_ships=['haha'];
      retained.pending=currentNotices().length;
      data.pending_ships=[];
      data.alerts.push({...data.alerts[0],new_arrival:'14:30'});
      retained.conflict=currentNotices().length;
      data.alerts.pop();
      delete data.alerts[0].new_arrival;
      retained.unknownArrival=currentNotices().length;
      return {before,after,retained};
    });
    assert.deepEqual(expiry,{before:[true,true,'12:00 → 14:00',true],
      after:[false,false,'12:00 → 14:00',true],
      retained:{cancelled:1,remarks:1,departure:1,scheduled_rest:1,multipleRows:1,pending:1,conflict:2,unknownArrival:1}});
    // Check both transitions and every distinct card in one complete voyage.
    const cases=[
      ['16','10:00','明日12月17日(木)11:00入港',0],
      ['17','11:04','本日11:00入港12月17日(木)',3],
      ['17','11:05','次回出港12月20日(日)あと3日',0],
      ['18','09:00','次回出港12月20日(日)あと2日',0],
      ['19','09:00','明日12月20日(日)15:00出港',0],
      ['20','15:04','本日15:00出港12月20日(日)',3],
      ['20','15:05','次回入港12月23日(水)あと3日',0],
      ['21','09:00','次回入港12月23日(水)あと2日',0],
      ['22','09:00','明日12月23日(水)11:00入港',0]
    ];
    await dp.evaluate(()=>{state.liveData=null;state.homeEventKey=null;document.getElementById('nextDate').style.fontFamily='';});
    for(const width of [320,390,768]){
      await dp.setViewportSize({width,height:844});
      for(const [day,clock,expected,puffs] of cases){
        const result=await dp.evaluate(async ([day,clock])=>{
          getTodayStr=()=>'2026-12-'+day;
          getJstTimeStr=()=>clock;
          renderHome();
          await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
          const card=document.getElementById('nextEventBox');
          const box=card.getBoundingClientRect();
          const fits=[...card.querySelectorAll('span,svg')].filter(el=>el.getClientRects().length).every(el=>{
            const r=el.getBoundingClientRect();
            return r.left>=box.left && r.right<=box.right && r.top>=box.top && r.bottom<=box.bottom;
          });
          const ship=homeShip;
          renderHome();
          return [card.innerText.replace(/\s/g,''),card.querySelectorAll('.smoke').length,fits,ship===homeShip];
        },[day,clock]);
        assert.deepEqual(result,[expected,puffs,true,true],width+'px '+day+' '+clock);
      }
    }
    // The ship recedes in place for 4.5 seconds before moving right.
    const recession=await dp.evaluate(()=>{
      const trip=makeShip(true);
      return [1750,2875,4000,5125,6250,6500].map(ms=>{
        paintHomeShip(trip,ms);
        const matrix=trip.ship.transform.baseVal.consolidate().matrix;
        const center=new DOMPoint(22,18).matrixTransform(matrix);
        return [center.x,Number(Math.hypot(matrix.a,matrix.b).toFixed(3))];
      });
    });
    assert.deepEqual(recession.map(([,scale])=>scale),[1.26,1.102,.72,.338,.18,.18]);
    assert.ok(recession.slice(0,5).every(([x])=>Math.abs(x-28)<.001));
    assert.ok(recession.at(-1)[0]>28);
    // The last puff stays visible until the ship is gone, then fades over 0.68s.
    const farewell=await dp.evaluate(()=>{
      const trip=makeShip(true);
      const frames=[];
      const cloudX=[];
      let progress;
      const release=7200;
      for(const ms of [-50,200,400,2050,2700,3040,3200,3380,4400]){
        paintHomeShip(trip,release+ms);
        const visible=[...trip.puffs].filter(p=>Number(p.getAttribute('opacity'))>0);
        if(ms===400){
          const center=new DOMPoint(22,18).matrixTransform(trip.ship.transform.baseVal.consolidate().matrix);
          progress=(center.x-28)/24;
        }
        if(visible.length){
          const matrix=visible[0].transform.baseVal.consolidate().matrix;
          cloudX.push(matrix.e);
        }
        const opacity=visible.length ? Number(visible[0].getAttribute('opacity')) : 0;
        frames.push([Number(trip.ship.getAttribute('opacity'))>0,visible.length,Number(opacity.toFixed(3))]);
      }
      const sizeAt=ms=>{
        paintHomeShip(trip,release+ms);
        const matrix=trip.puffs[2].transform.baseVal.consolidate().matrix;
        return [matrix.a,matrix.d];
      };
      const opening=sizeAt(400);
      const size=sizeAt(700);
      for(let ms=720;ms<3380;ms+=20){
        const [w,h]=sizeAt(ms);
        if(w!==size[0] || h!==size[1])throw Error('Last puff resized at '+ms+'ms');
      }
      return {frames,cloudX,progress,opening,size,cycleMs:trip.cycleMs};
    });
    assert.ok(farewell.progress>.33 && farewell.progress<.5);
    assert.ok(farewell.cloudX.every((x,i,xs)=>!i || x<xs[i-1]));
    const drift=farewell.cloudX[0]-farewell.cloudX.at(-1);
    assert.ok(drift>4.8 && drift<5.1); // 0.20s to 3.20s after release, in SVG units
    const tailDrift=farewell.cloudX[3]-farewell.cloudX.at(-1);
    assert.ok(Math.abs(tailDrift-drift/6)<.01); // constant wind through the last 0.50s sampled
    assert.equal(farewell.cycleMs,12450);
    assert.ok(farewell.opening.every((s,i)=>s>0 && s<farewell.size[i]));
    assert.ok(Math.abs(farewell.size[0]-.363)<.001 && Math.abs(farewell.size[1]-.381)<.001);
    assert.deepEqual(farewell.frames,[
      [true,0,0],[true,1,.469],[true,1,.9], // release at 7.20s
      [true,1,.9],[false,1,.9], // still bright when the hull disappears
      [false,1,.414],[false,1,.118], // only the cloud is fading
      [false,0,0],[true,0,0] // gone at 10.58s and still clear on restart
    ]);
    await dp.emulateMedia({reducedMotion:'reduce'});
    const changed=await dp.evaluate(()=>{
      getTodayStr=()=> '2026-12-17';
      state.liveData={schema_version:2,alerts:[],cancellations:[],persisted_overrides:[{target_date:'2026-12-17',type:'arr',new_time:'12:00'}]};
      const inspect=time=>{
        getJstTimeStr=()=>time;
        renderHome();
        return document.getElementById('nextEventBox').innerText.replace(/\s/g,'');
      };
      const pending=inspect('12:04');
      const still=homeShip?.frame===0 && homeShip.ship.getAttribute('opacity')==='1';
      const following=inspect('12:05');
      state.liveData.cancellations=[{target_date:'2026-12-17',type:'arr'}];
      return [pending,still,following,inspect('10:00'),homeShip===null];
    });
    assert.deepEqual(changed,['本日12:00入港12月17日(木)時刻変更',true,'次回出港12月20日(日)あと3日','次回出港12月20日(日)あと3日',true]);
    for (const [width,height] of [[320,568],[390,740]]) {
      await dp.setViewportSize({width,height});
      const cells=await dp.evaluate(()=>{
        state.calYear=2026; state.calMonth=12; state.selectedDate='2026-12-19';
        switchTab('calendar');
        const original='2026-12-20', moved='2026-12-19';
        saveMemoEntry(moved,'example','荷物');
        const cell=date=>document.querySelector(`#calendarGrid [data-date="${date}"]`);
        const row={type:'dep',target_date:original,new_time:'13:30'};
        state.liveData={schema_version:2,alerts:[],cancellations:[],persisted_overrides:[row]};
        const departureDetail=()=>document.querySelector('#calDetailCard > div:nth-child(2) > div:first-child > span:last-child');
        state.selectedDate=original;
        renderCalendar();
        const revised=cell(original).innerText.replace(/\s/g,'');
        const changedTime=departureDetail().innerText;
        row.new_time='15:00';
        renderCalendar();
        const normal=cell(original).innerText.replace(/\s/g,'');
        const normalTime=departureDetail().innerText;
        row.original_date=original; row.target_date=moved;
        state.selectedDate=moved;
        renderCalendar();
        const btn=cell(moved),clock=btn.querySelector('.oga-dep-time');
        const detail=document.getElementById('calDetailCard').innerText;
        const movedLabel=detail.includes('出港日変更') && departureDetail().querySelector('.text-slate-400')?.innerText==='（変更前 12月20日 15:00）' &&
          departureDetail().querySelector('.text-rose-700')?.innerText==='父島 出港 15:00発';
        const badge=clock.previousElementSibling;
        const fits=badge.classList.contains('bg-rose-600') &&
          badge.getBoundingClientRect().bottom<=clock.getBoundingClientRect().top &&
          clock.getBoundingClientRect().bottom<=btn.querySelector('[data-memo-date]').getBoundingClientRect().top &&
          btn.scrollHeight<=btn.clientHeight && btn.scrollWidth<=btn.clientWidth;
        const early=btn.innerText.replace(/\s/g,'');
        const old=cell(original).innerText.replace(/\s/g,'');
        state.liveData.cancellations=[{target_date:moved,type:'dep'}];
        renderCalendar();
        return [revised,normal,early,old,fits,movedLabel,cell(moved).innerText.replace(/\s/g,''),changedTime,normalTime];
      });
      assert.deepEqual(cells,['20出港13:30','20出港','19出港15:00荷物','20',true,true,'19欠航情報荷物',
        '父島 出港 13:30発 （通常 15:00）','父島 出港（15:00発）']);
    }
    await dc.close();
    console.log('Home dates retain 10px side margins across nine widths and three font settings');
    console.log('Chrome minimized snapshot, changed-direction display and two-hour expiry passed');
    const entry=await browser.newContext({viewport:{width:390,height:740},isMobile:true,hasTouch:true});
    const ep=await entry.newPage();
    await ep.goto(testUrl+'/index.html?install=1',{waitUntil:'domcontentloaded'});
    assert.equal(await ep.evaluate(()=>state.tab),'calendar');
    assert.ok(await ep.locator('#shareInstallDialog').evaluate(el=>el.open));
    assert.equal(await ep.locator('#shareInstallAction').textContent(),'おがカレアプリを追加');
    assert.ok(!ep.url().includes('install='));
    await ep.locator('#shareInstallClose').click();
    await ep.reload({waitUntil:'domcontentloaded'});
    assert.equal(await ep.locator('#shareInstallDialog').evaluate(el=>el.open),false);
    await ep.evaluate(()=>saveStartTab('hahajima'));
    await ep.goto(testUrl+'/index.html?install=1&openExternalBrowser=1',{waitUntil:'domcontentloaded'});
    assert.equal(await ep.evaluate(()=>state.tab),'hahajima');
    // No prompt available, dismissal and prompt errors stay on the same screen.
    await ep.evaluate(()=>{window.ogamaruInstallOffer=null});
    await ep.locator('#shareInstallAction').click();
    assert.equal(await ep.evaluate(()=>state.tab),'hahajima');
    assert.ok(await ep.locator('#shareInstallDialog').evaluate(el=>el.open));
    for(const outcome of ['dismissed','error']){
      await ep.evaluate(outcome=>{window.ogamaruInstallOffer={prompt:async()=>{if(outcome==='error')throw Error('unavailable')},userChoice:Promise.resolve({outcome})}},outcome);
      await ep.locator('#shareInstallAction').click();
      assert.equal(await ep.evaluate(()=>state.tab),'hahajima');
      assert.ok(await ep.locator('#shareInstallDialog').evaluate(el=>el.open));
      assert.equal(await ep.locator('#shareInstallAction').isEnabled(),true);
    }
    // A late install offer is captured and used directly by the next user tap.
    await ep.evaluate(()=>{
      const event=new Event('beforeinstallprompt',{cancelable:true});
      event.prompt=async()=>{window.entryPrompted=true;window.promptTab=state.tab;window.promptActivation=navigator.userActivation.isActive};
      event.userChoice=Promise.resolve({outcome:'accepted'});
      window.dispatchEvent(event);
    });

    await ep.locator('#shareInstallAction').click();
    assert.equal(await ep.evaluate(()=>window.entryPrompted),true);
    assert.equal(await ep.evaluate(()=>window.promptTab),'hahajima');
    assert.equal(await ep.evaluate(()=>window.promptActivation),true);
    assert.equal(await ep.evaluate(()=>state.tab),'hahajima');
    assert.equal(await ep.locator('#shareInstallDialog').evaluate(el=>el.open),false);
    await entry.close();
    const standalone=await browser.newContext();
    await standalone.addInitScript(()=>Object.defineProperty(navigator,'standalone',{value:true}));
    const sp=await standalone.newPage();
    await sp.goto(testUrl+'/index.html?install=1',{waitUntil:'domcontentloaded'});
    assert.equal(await sp.locator('#shareInstallDialog').evaluate(el=>el.open),false);
    await standalone.close();
    // LINE browser guidance: device-specific launch links, copy fallback and dismissal.
    for (const [ua,name,scheme] of [
      ['Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36 Line/14.0.0','Chrome','intent://'],
      ['Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Line/14.0.0','Safari','x-safari-https://']
    ]) {
      const ctx=await browser.newContext({userAgent:ua,viewport:{width:390,height:740},isMobile:true,hasTouch:true});
      const p=await ctx.newPage();
      const errors=[];p.on('pageerror',e=>errors.push(e.message));
      await p.goto(testUrl+'/index.html?install=1',{waitUntil:'domcontentloaded'});
      assert.ok(await p.locator('#browserInstallDialog').evaluate(el=>el.open));
      assert.equal(await p.locator('#browserInstallOpen').textContent(),name+'で開く');
      const href=await p.locator('#browserInstallOpen').getAttribute('href');
      assert.ok(href.startsWith(scheme));
      assert.ok(href.includes('ogasawara-app.github.io/ogamaru-app/'));
      const bounds=await p.locator('#browserInstallDialog').boundingBox();
      assert.ok(bounds.y>=0 && bounds.y+bounds.height<=740);
      await p.evaluate(()=>Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async value=>{window.copiedInstallUrl=value;}}}));
      await p.locator('#browserInstallCopy').click();
      assert.equal(await p.evaluate(()=>window.copiedInstallUrl),'https://ogasawara-app.github.io/ogamaru-app/?install=1');
      assert.equal(await p.locator('#browserInstallCopyStatus').textContent(),'URLをコピーしました');
      await p.evaluate(()=>Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async()=>{throw Error('denied')}}}));
      const prompt=p.waitForEvent('dialog');
      const copying=p.locator('#browserInstallCopy').click();
      const dialog=await prompt;
      assert.equal(dialog.defaultValue(),'https://ogasawara-app.github.io/ogamaru-app/?install=1');
      await dialog.dismiss();await copying;
      await p.locator('#browserInstallClose').click();
      assert.equal(await p.locator('#browserInstallDialog').evaluate(el=>el.open),false);
      await p.locator('#openInfoModalBtn').click();
      await p.locator('#homeInstallBtn').click();await p.keyboard.press('Escape');
      assert.equal(await p.locator('#browserInstallDialog').evaluate(el=>el.open),false);
      assert.deepEqual(errors,[]);
      await ctx.close();
    }
    for(const [width,height] of [[390,740],[411,820]]){
      const page=await browser.newPage({viewport:{width,height},isMobile:true,hasTouch:true,deviceScaleFactor:1});
      await page.goto(testUrl+'/index.html',{waitUntil:'domcontentloaded'});
      await page.waitForFunction(()=>typeof switchTab==='function'&&getComputedStyle(document.querySelector('#mainScroll')).display==='block'&&getComputedStyle(document.querySelector('#appBody')).display==='flex',{},{timeout:30000});
      await page.evaluate(()=>document.fonts.ready);
      for(const [tab,year,month] of [['calendar',2026,11],['calendar',2027,1],['hahajima',2026,11],['hahajima',2027,1]]){
        await page.evaluate(({tab,year,month})=>{
          const ym=year+'-'+String(month).padStart(2,'0');
          state.calYear=year;state.calMonth=month;state.selectedDate=ym+'-01';
          state.hahaMonth=ym;state.hahaSelected=ym+'-01';
          switchTab(tab);
        },{tab,year,month});
        const result=await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>{
          const main=document.getElementById('mainScroll');
          const rect=main.getBoundingClientRect();
          const section=document.querySelector('#view-'+state.tab);
          const footer=section.lastElementChild.getBoundingClientRect();
          const field=section.querySelector('.memo-tap-field').getBoundingClientRect();
          resolve({mode:main.dataset.calendarLayout,height:main.clientHeight,scrollHeight:main.scrollHeight,footerBottom:footer.bottom,mainBottom:rect.bottom,memoHeight:field.height,cells:section.querySelectorAll(state.tab==='calendar'?'#calendarGrid > button':'[data-haha-day]').length});
        })));
        console.log(width,height,tab,year,month,JSON.stringify(result));
        assert.equal(result.mode,tab==='calendar'?'oga':'haha');
        assert.ok(result.cells>=35&&result.cells<=42);
        assert.ok(result.scrollHeight<=result.height+2,'Calendar scrolls: '+JSON.stringify(result));
        assert.ok(result.footerBottom<=result.mainBottom+2,'Footer clipped: '+JSON.stringify(result));
        assert.ok(result.memoHeight>=32);
      }
      // Day-specific reading order, compact countdown, and manually selected past events.
      for(const [offset,type,changed,browsing] of [[0,'arr',false,false],[1,'dep',true,false],[2,'arr',false,false],[-1,'dep',false,true],[0,'dep',false,true],[1,'arr',true,true]]) {
        const result=await page.evaluate(({offset,type,changed,browsing})=>{
          refreshCurrentDate();const today=state.simDate;
          const date=new Date(Date.parse(today+'T00:00:00Z')+offset*86400000).toISOString().slice(0,10);
          const original=getEventsList;
          getEventsList=()=>[{date,type,time:'23:59',label:type==='arr'?'入港':'出港',isChanged:changed}];
          state.homeEventKey=browsing?date+'_'+type:null;
          switchTab('home');
          getEventsList=original;
          const top=document.getElementById('nextEventLabel'),bottom=document.getElementById('nextCountdown');
          return {time:document.getElementById('portTime').innerText, text:document.getElementById('nextEventBox').innerText.replace(/\s/g,''),
            top:top.textContent,topHidden:top.classList.contains('hidden'),bottomHidden:bottom.classList.contains('hidden'),color:top.className,fontSize:parseFloat(getComputedStyle(top).fontSize),gap:document.getElementById('nextDate').getBoundingClientRect().top-top.getBoundingClientRect().bottom,fits:top.scrollWidth<=document.getElementById('nextEventBox').clientWidth};
        },{offset,type,changed,browsing});
        if(offset===0||offset===1){
          assert.equal(result.top,offset===0?'本日':'明日');
          assert.equal(result.time,'23:59');
          assert.equal(result.text.split('23:59').length,2);
          assert.equal(result.topHidden,false);assert.equal(result.bottomHidden,true);
          assert.ok(result.fontSize>=18);assert.ok(result.gap>=(offset===0?11:9));assert.ok(result.fits);
          assert.ok(result.color.includes(changed?'text-rose-800':offset===0?'text-[#e64a19]':type==='dep'?'text-amber-800':'text-sky-800'));
        }else if(offset===2){assert.equal(result.top,'次回');assert.equal(result.bottomHidden,false);assert.ok(result.text.endsWith('あと2日')&&!result.text.includes(':'));}
        else {assert.equal(result.topHidden,true);assert.equal(result.bottomHidden,false);assert.ok(result.text.includes('昨日')&&result.text.includes('23:59'));}
      }
      await page.evaluate(()=>{state.homeEventKey=null;renderHome();});
      const memoDate='2027-01-01';
      const fullValue='荷物を受け取る予定\n電話をする\n'+'長いメモ'.repeat(100);
      for(const [tab,kind,field] of [['calendar','oga','dayMemo'],['hahajima','haha','hahaDayMemo']]){
        await page.evaluate(({tab,memoDate})=>{
          state.selectedDate=memoDate;state.hahaSelected=memoDate;
          state.calYear=2027;state.calMonth=1;state.hahaMonth='2027-01';
          switchTab(tab);
        },{tab,memoDate});
        await page.evaluate(d=>{for(const item of getMemoEntries(d))saveMemoEntry(d,item.id,'');refreshMemoViews(d);},memoDate);
        const rows=page.locator(kind==='oga'?'#memoRecord .memo-record':'#hahaMemoRecord .memo-record');
        await page.locator('#'+field).click();
        assert.ok(await page.locator('#memoFullDialog').evaluate(el=>el.open));
        assert.equal(await page.evaluate(()=>document.activeElement.id),'memoFullText');
        await page.locator('#memoFullText').fill('買い物');
        await page.locator('#memoFullDone').click();
        assert.equal(await rows.count(),1);
        assert.equal(await page.locator('#'+field).textContent(),'タップして入力');
        await page.locator('#'+field).click();
        assert.equal(await page.locator('#memoFullText').inputValue(),'');
        await page.locator('#memoFullText').fill('電話');
        await page.locator('#memoFullDone').click();
        assert.equal(await rows.count(),2);
        await rows.first().getByRole('button',{name:'予定メモを編集'}).click();
        assert.equal(await page.locator('#memoFullText').inputValue(),'買い物');
        await page.locator('#memoFullText').fill(fullValue);
        await page.locator('#memoFullDone').click();
        await rows.last().getByRole('button',{name:'予定メモを削除'}).click();
        assert.equal(await rows.count(),1);
        assert.equal(await page.evaluate(d=>getMemo(d),memoDate),fullValue);
        const preview=page.locator('#view-'+tab+' [data-memo-date="'+memoDate+'"]');
        assert.equal(await preview.textContent(),'荷物を受け…');
        assert.ok(await preview.evaluate(el=>{const a=el.getBoundingClientRect(),b=el.closest('button').getBoundingClientRect();return a.bottom<=b.bottom+1&&a.height>0;}));
        await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
        const memoLayout=await page.locator('#mainScroll').evaluate(el=>({height:el.clientHeight,scroll:el.scrollHeight,children:[...document.querySelector('#view-'+state.tab).children].map(c=>({height:c.getBoundingClientRect().height,scroll:c.scrollHeight})),field:document.querySelector('#view-'+state.tab+' .memo-tap-field').getBoundingClientRect().height}));
        console.log('After memo edit',width,height,tab,JSON.stringify(memoLayout));
        assert.ok(memoLayout.scroll<=memoLayout.height+2,JSON.stringify(memoLayout));
      }
      assert.equal(await page.locator('#mainScroll').getAttribute('data-calendar-layout'),'haha');
      assert.equal(await page.locator('#hahajimaList, [data-haha-view], #hahaTodayBtn, #hahaMonthSelect').count(),0);
      await page.locator('#openInfoModalBtn').click();
      // Installation now lives in settings, with both manual and native paths intact.
      assert.equal(await page.locator('#view-home #homeInstallBtn').count(),0);
      const installButton=page.locator('#infoModal #homeInstallBtn');
      assert.equal((await installButton.textContent()).trim(),'アプリをホーム画面に追加する');
      await page.evaluate(()=>{window.ogamaruInstallOffer=null});
      await installButton.click();
      assert.ok(await page.locator('#homeInstallGuide').isVisible());
      assert.equal(await installButton.getAttribute('aria-expanded'),'true');
      await page.locator('#closeHomeInstallGuide').click();
      assert.equal(await installButton.getAttribute('aria-expanded'),'false');
      await page.evaluate(()=>{window.ogamaruInstallOffer={prompt:async()=>{window.settingsPrompted=navigator.userActivation.isActive},userChoice:Promise.resolve({outcome:'accepted'})}});
      await installButton.click();
      assert.equal(await page.evaluate(()=>window.settingsPrompted),true);
      assert.equal(await installButton.isEnabled(),true);
      const qr=page.locator('#shareQrCode');
      await qr.scrollIntoViewIfNeeded();
      await page.waitForFunction(()=>{const im=document.getElementById('shareQrCode');return im.complete&&im.naturalWidth===164;});
      assert.ok(await qr.isVisible());
      const qrBox=await qr.boundingBox();
      assert.ok(qrBox.width>=160 && qrBox.height>=160);
      const shareBtn=page.locator('#shareAppBtn');
      assert.ok(await shareBtn.isVisible());
      await page.evaluate(()=>{
        window.__shared=[];window.__copied=[];window.__prompted=[];
        Object.defineProperty(navigator,'share',{configurable:true,value:async data=>window.__shared.push(data)});
        Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async url=>window.__copied.push(url)}});
        window.prompt=(message,url)=>{window.__prompted.push(url);return null;};
      });
      await shareBtn.click();
      await page.waitForFunction(()=>window.__shared.length===1);
      assert.deepEqual(await page.evaluate(()=>window.__shared[0]),{title:'おがカレ',url:'https://ogasawara-app.github.io/ogamaru-app/?install=1&openExternalBrowser=1'});
      await page.evaluate(()=>{Object.defineProperty(navigator,'share',{configurable:true,value:async()=>{throw new DOMException('cancelled','AbortError');}});});
      await shareBtn.click();
      assert.equal(await page.evaluate(()=>window.__copied.length),0);
      await page.evaluate(()=>{Object.defineProperty(navigator,'share',{configurable:true,value:undefined});});
      await shareBtn.click();
      await page.waitForFunction(()=>window.__copied.length===1);
      assert.equal(await page.evaluate(()=>window.__copied[0]),'https://ogasawara-app.github.io/ogamaru-app/?install=1&openExternalBrowser=1');
      await page.evaluate(()=>{Object.defineProperty(navigator,'clipboard',{configurable:true,value:undefined});});
      await shareBtn.click();
      await page.waitForFunction(()=>window.__prompted.length===1);
      assert.equal(await page.evaluate(()=>window.__prompted[0]),'https://ogasawara-app.github.io/ogamaru-app/?install=1&openExternalBrowser=1');
      await page.evaluate(()=>{delete navigator.share;delete navigator.clipboard;});
      await page.locator('#closeInfoModalBtn').click();
      const cdp=await page.context().newCDPSession(page);
      async function swipe(selector,dx,dy=0){
        const bounds=await page.locator(selector).boundingBox();
        const x=Math.round(bounds.x+bounds.width/2),y=Math.round(bounds.y+bounds.height/2);
        await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y,id:1}]});
        for(let i=1;i<=5;i++)await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:x+dx*i/5,y:y+dy*i/5,id:1}]});
        await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
      }
      await page.evaluate(()=>{state.calYear=2026;state.calMonth=12;switchTab('calendar');});
      await swipe('#calendarGrid',-110);
      assert.equal(await page.evaluate(()=>state.tab+':'+state.calYear+'-'+state.calMonth),'calendar:2027-1');
      await swipe('#calendarGrid',110);
      assert.equal(await page.evaluate(()=>state.tab+':'+state.calYear+'-'+state.calMonth),'calendar:2026-12');
      await swipe('#calendarGrid',110);
      await swipe('#calendarGrid',110);
      assert.equal(await page.evaluate(()=>state.calMonth),11);
      await swipe('#calendarGrid',10,80);
      assert.equal(await page.evaluate(()=>state.calMonth),11);
      await page.evaluate(()=>{state.hahaMonth='2026-12';switchTab('hahajima');});
      await swipe('#hahaCalendar',-110);
      assert.equal(await page.evaluate(()=>state.tab+':'+state.hahaMonth),'hahajima:2027-01');
      await swipe('#hahaCalendar',110);
      assert.equal(await page.evaluate(()=>state.hahaMonth),'2026-12');
      await page.locator('#hahaNextMonth').click();
      assert.equal(await page.locator('#hahaMonthTitle').innerText(),'2027年1月');
      await page.locator('#hahaPrevMonth').click();
      assert.equal(await page.locator('#hahaMonthTitle').innerText(),'2026年12月');
      await page.locator('#hahaPrevMonth').click();
      assert.ok(await page.locator('#hahaPrevMonth').isDisabled());
      await page.evaluate(()=>{getTodayStr=()=> '2026-12-16'; selectHahaMonth('2027-04');});
      assert.ok(await page.locator('#hahaNextMonth').isDisabled());
      await page.locator('#hahaMonthTitle').click();
      assert.equal(await page.evaluate(()=>state.hahaSelected),'2026-12-16');
      assert.equal(await page.locator('#hahaMonthTitle').innerText(),'2026年12月');
      const originColors=sel=>page.locator(sel).evaluateAll(els=>els.map(el=>getComputedStyle(el).color));
      const teal='rgb(0, 125, 97)';
      assert.deepEqual(await originColors('#view-hahajima .haha-origin:not(#hahaCalendar *), [data-haha-day="2026-12-16"] .haha-origin'),[teal,teal,teal]);
      await page.evaluate(()=>{state.selectedDate='2026-12-16';state.calYear=2026;state.calMonth=12;switchTab('calendar');});
      assert.deepEqual(await originColors('#calDetailCard .haha-origin'),[teal,teal]);
      await page.evaluate(()=>switchTab('home'));
      await swipe('#nextEventBox',-110);
      // Freeze the date and data during interactive timeline checks.
      await page.evaluate(()=>{
        getTodayStr=()=> '2026-12-01';getJstTimeStr=()=> '07:24';
        state.homeEventKey=null;state.liveData=null;state.syncOK=false;
        renderHome();
      });
      assert.equal(await page.locator('#nextDate').textContent(),'12月1日');
      assert.equal(await page.locator('#portTime').innerText(),'15:00');
      assert.ok(!(await page.locator('#shipStatusText').textContent()).includes('本日15:00出港'));
      assert.ok(!await page.locator('#nextTimeContainer').isVisible());
      assert.ok(!await page.locator('#operationStatusBox').isVisible());
      assert.equal(await page.locator('#homeUnverified').count(),0);
      assert.equal(await page.locator('#nextTypeBadge').innerText(),'出港');
      const oldCenter=await page.locator('#nextDate').textContent();
      const next=await page.locator('#afterDate').textContent();
      await page.locator('#afterEventBox').click();
      assert.equal(await page.locator('#nextDate').textContent(),next);
      assert.equal(await page.locator('#prevDate').textContent(),oldCenter);
      assert.equal(await page.locator('#nextTypeBadge').innerText(),'入港');
      assert.equal(await page.locator('#homeReturnNext,#homeTimelineLabel').count(),0);
      const badgeSize=await page.locator('#nextTypeBadge').evaluate(el=>parseFloat(getComputedStyle(el).fontSize));
      assert.ok(badgeSize>await page.locator('#afterTypeBadge').evaluate(el=>parseFloat(getComputedStyle(el).fontSize)), `Center badge too small: ${badgeSize}px`);
      const timelineDimensions=await page.evaluate(()=>{
        const card=document.getElementById('homeTimelineCard');
        const center=document.getElementById('nextEventBox');
        const left=document.getElementById('prevEventBox');
        const right=document.getElementById('afterEventBox');
        return {cardHeight:card.getBoundingClientRect().height,centerHeight:center.getBoundingClientRect().height,sideHeight:left.getBoundingClientRect().height,cardWidth:card.clientWidth,cardScrollWidth:card.scrollWidth,sideWidth:right.clientWidth,sideScrollWidth:right.scrollWidth,dateSize:parseFloat(getComputedStyle(document.getElementById('nextDate')).fontSize)};
      });
      assert.ok(timelineDimensions.cardHeight>=420,JSON.stringify(timelineDimensions));
      const sideHeight=Math.min(137,Math.max(110,height*.16));
      assert.ok(timelineDimensions.centerHeight>=222 && Math.abs(timelineDimensions.sideHeight-sideHeight)<1,JSON.stringify(timelineDimensions));
      assert.ok(timelineDimensions.dateSize>=20&&timelineDimensions.dateSize<=56,JSON.stringify(timelineDimensions));
      assert.ok(timelineDimensions.cardScrollWidth<=timelineDimensions.cardWidth+2,JSON.stringify(timelineDimensions));
      assert.ok(timelineDimensions.sideScrollWidth<=timelineDimensions.sideWidth+2,JSON.stringify(timelineDimensions));
      await page.locator('#prevEventBox').click();
      assert.equal(await page.locator('#nextDate').textContent(),oldCenter);
      const prev=await page.locator('#prevDate').textContent();
      await page.locator('#prevEventBox').click();
      assert.equal(await page.locator('#nextDate').textContent(),prev);
      assert.equal(await page.locator('#afterDate').textContent(),oldCenter);
      await page.locator('#homeTodayReset').click();
      assert.equal(await page.locator('#nextDate').textContent(),oldCenter);
      await page.evaluate(()=>{
        state.liveData={schema_version:2,notice_schema:1,updated_iso:new Date().toISOString(),source_status:{ogamaru_next:'ok',ogamaru_info:'ok',hahajima_operator:'ok'},alerts:[],persisted_overrides:[{target_date:'2026-12-01',type:'dep',new_time:'13:00'}],hahajima_status:{target_date:'2026-12-01',status:'通常運航',is_alert:'false'}};
        state.syncOK=true;renderHome();
      });
      assert.equal(await page.locator('#portTime').innerText(),'13:00');
      assert.ok(await page.locator('#nextTimeContainer').isVisible());
      assert.ok(await page.locator('#operationStatusBox').isVisible());
      assert.equal(await page.locator('#ogaStatusDetailBtn').count(),0);
      assert.equal(await page.locator('#changesOfficialLinks').count(),0);
      await page.evaluate(()=>{state.liveData=null;state.syncOK=false;switchTab('home');});
      assert.equal(await page.evaluate(()=>state.tab),'home');
      await swipe('#homeTimelineCard',110);
      assert.equal(await page.evaluate(()=>state.tab),'home');
      // The current official holiday is a normal rest day, even with legacy false-alert data.
      await page.evaluate(()=>{
        getTodayStr=()=> '2026-12-02';
        state.homeEventKey=null;state.syncOK=true;
        state.liveData={schema_version:2,notice_schema:1,updated_iso:new Date().toISOString(),alerts:[],source_status:{hahajima_operator:'ok'},hahajima_status:{target_date:'2026-12-02',status:'父島発 変更情報あり／母島発 変更情報あり',is_alert:'true'},hahajima_live_rows:['out','back'].map(direction=>({target_date:'2026-12-02',direction,departure:null,cancelled:false,is_alert:true,status:'---',remarks:'運休日'}))};
        switchTab('home');
      });
      assert.ok(!await page.locator('#operationStatusBox').isVisible());
      assert.equal(await page.locator('#nextTypeBadge').innerText(),'入港');
      assert.equal(await page.evaluate(()=>getDayInfo('2026-12-02').haha.status),'rest');
      // Simulate an already-open app waking up just after JST midnight.
      await page.evaluate(()=>{
        state.simDate='2026-11-30';getTodayStr=()=> '2026-11-30';
        state.hahaMonth='2026-11';state.hahaSelected='2026-11-30';
        state.calYear=2026;state.calMonth=11;state.selectedDate='2026-11-30';
        switchTab('hahajima');
        getTodayStr=()=> '2026-12-01';
        document.dispatchEvent(new Event('visibilitychange'));
      });
      assert.equal(await page.locator('#hahaMonthTitle').innerText(),'2026年12月');
      assert.equal(await page.locator('[data-haha-day="2026-12-01"]').getAttribute('aria-pressed'),'true');
      await page.evaluate(()=>switchTab('calendar'));
      assert.equal(await page.locator('#calMonthTitle').textContent(),'2026年 12月');
      // Older app versions may save the stale previous month on automatic reload.
      await page.evaluate(()=>{
        const view={tab:'hahajima',calYear:2026,calMonth:11,selectedDate:'2026-12-01',hahaMonth:'2026-11',hahaSelected:'2026-11-30',hahaView:'list'};
        const originalNow=Date.now;
        Date.now=()=>Date.parse('2026-12-01T04:00:00+09:00');
        try {
          sessionStorage.setItem(APP_RESUME_KEY,JSON.stringify({at:Date.now(),release:currentAppRelease(),view}));
          switchTab(restoreUpdateView());
        } finally {Date.now=originalNow;}
      });
      assert.equal(await page.locator('#hahaMonthTitle').innerText(),'2026年12月');
      assert.equal(await page.locator('[data-haha-day="2026-12-01"]').getAttribute('aria-pressed'),'true');
      await cdp.detach();
      // Background/foreground uses the configured start screen; resize alone does not.
      for(const start of ['home','calendar','hahajima']){
        await page.evaluate(start=>{
          saveStartTab(start);switchTab(start==='home'?'calendar':'home');
          Object.defineProperty(document,'hidden',{configurable:true,value:true});
          document.dispatchEvent(new Event('visibilitychange'));
          Object.defineProperty(document,'hidden',{configurable:true,value:false});
          document.dispatchEvent(new Event('visibilitychange'));
        },start);
        assert.equal(await page.evaluate(()=>state.tab),start);
        await page.evaluate(()=>{switchTab('home');window.dispatchEvent(new Event('resize'));});
        await page.waitForTimeout(150);
        assert.equal(await page.evaluate(()=>state.tab),'home');
      }
      // Simulate a stale viewport height from before suspension and recover without a tap.
      await page.evaluate(()=>{
        saveStartTab('calendar');
        document.getElementById('appBody').style.setProperty('--app-visible-height','1200px');
        window.dispatchEvent(new Event('pagehide'));
        window.dispatchEvent(new Event('pageshow'));
      });
      await page.waitForFunction(()=>document.getElementById('appBody').getBoundingClientRect().height<=window.innerHeight+1);
      assert.equal(await page.evaluate(()=>state.tab),'calendar');
      await page.setViewportSize({width,height:height-80});
      await page.waitForFunction(()=>Math.abs(document.getElementById('appBody').getBoundingClientRect().height-window.innerHeight)<=1);
      const navBottom=await page.locator('nav').evaluate(el=>el.getBoundingClientRect().bottom);
      assert.ok(navBottom<=height-80+1,'Bottom navigation clipped after resize');
      await page.setViewportSize({width,height});
      await page.waitForFunction(()=>Math.abs(document.getElementById('appBody').getBoundingClientRect().height-window.innerHeight)<=1);
      await page.locator('#dayMemo').click();
      await page.locator('#memoFullText').fill('復帰後も入力を保持');
      const draftDate=await page.evaluate(()=>fullMemoDate);
      await page.evaluate(()=>{
        saveStartTab('home');
        Object.defineProperty(document,'hidden',{configurable:true,value:true});
        document.dispatchEvent(new Event('visibilitychange'));
        Object.defineProperty(document,'hidden',{configurable:true,value:false});
        document.dispatchEvent(new Event('visibilitychange'));
      });
      assert.equal(await page.evaluate(()=>state.tab),'home');
      assert.ok(await page.locator('#memoFullDialog').evaluate(el=>el.open));
      assert.equal(await page.locator('#memoFullText').inputValue(),'復帰後も入力を保持');
      assert.equal(await page.evaluate(()=>fullMemoDate),draftDate);
      await page.locator('#memoFullDone').click();
      assert.ok(await page.evaluate(date=>getMemo(date).includes('復帰後も入力を保持'),draftDate));
      await page.evaluate(()=>{delete document.hidden;});
      console.log('Resume: all startup tabs, stale viewport, resize, bottom navigation and draft preservation passed',width,height);
      await page.close();
    }
  }
  async function checkRelease() {
    // Simulate a new deployment without modifying the actual production site.
    const context=await browser.newContext({viewport:{width:390,height:740},isMobile:true,hasTouch:true,serviceWorkers:'block'});
    const page=await context.newPage();
    const html=require('node:fs').readFileSync('index.html','utf8');
    const release=Number(html.match(/name="ogacale-release" content="(\d+)"/)[1]);
    let served=release, navigations=0;
    await page.route(url=>url.pathname.endsWith('/index.html'),async route=>{
      const url=new URL(route.request().url());
      if(!url.searchParams.has('app-update-check'))navigations++;
      await route.fulfill({contentType:'text/html',body:html.replace('name="ogacale-release" content="'+release+'"','name="ogacale-release" content="'+served+'"')});
    });
    await page.goto(testUrl+'/index.html',{waitUntil:'domcontentloaded'});
    await page.waitForFunction(()=>typeof initAppUpdates==='function' && !appCheckPromise);
    await page.evaluate(()=>{state.calYear=2027;state.calMonth=1;state.selectedDate='2027-01-15';switchTab('calendar');});
    await page.locator('#dayMemo').click();
    await page.locator('#memoFullText').fill('更新中も残す予定');
    served=release+1;
    assert.equal(await page.evaluate(()=>checkAppRelease(true)),true);
    assert.equal(await page.evaluate(()=>pendingAppRelease),served);
    await page.waitForTimeout(3500);
    assert.equal(await page.evaluate(()=>currentAppRelease()),release);
    assert.equal(navigations,1);
    assert.ok(await page.locator('#memoFullDialog').evaluate(el=>el.open));
    await page.locator('#memoFullDone').click();
    await page.waitForFunction(n=>typeof currentAppRelease==='function'&&currentAppRelease()===n&&typeof state!=='undefined'&&state.tab==='calendar',served,{timeout:15000});
    assert.equal(await page.evaluate(()=>state.selectedDate),'2027-01-15');
    assert.equal(await page.evaluate(()=>state.calMonth),1);
    assert.equal(await page.locator('#memoRecord .memo-record-text').textContent(),'更新中も残す予定');
    assert.equal(navigations,2);
    assert.equal(await page.evaluate(()=>checkAppRelease(true)),false);
    await page.waitForTimeout(3200);
    assert.equal(navigations,2);
    console.log('Simulated deployment: memo editing protected, update applied once, selected month/date restored');
    await context.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1});
