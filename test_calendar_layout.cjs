const assert=require('node:assert/strict');
const {chromium}=require('playwright');
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox']});
  try {
    for(const [width,height] of [[390,740],[411,820]]){
      const page=await browser.newPage({viewport:{width,height},isMobile:true,hasTouch:true,deviceScaleFactor:1});
      await page.goto('http://127.0.0.1:8765/index.html',{waitUntil:'domcontentloaded'});
      await page.waitForFunction(()=>typeof switchTab==='function'&&getComputedStyle(document.querySelector('#mainScroll')).display==='block'&&getComputedStyle(document.querySelector('#appBody')).display==='flex',{},{timeout:30000});
      await page.evaluate(()=>document.fonts.ready);
      for(const [tab,year,month] of [['calendar',2026,11],['calendar',2027,1],['hahajima',2026,11],['hahajima',2027,1]]){
        await page.evaluate(({tab,year,month})=>{
          const ym=year+'-'+String(month).padStart(2,'0');
          state.calYear=year;state.calMonth=month;state.selectedDate=ym+'-01';
          state.hahaView='calendar';state.hahaMonth=ym;state.hahaSelected=ym+'-01';
          switchTab(tab);
        },{tab,year,month});
        const result=await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>{
          const main=document.getElementById('mainScroll');
          const rect=main.getBoundingClientRect();
          const section=document.querySelector('#view-'+state.tab);
          const footer=section.lastElementChild.getBoundingClientRect();
          const field=section.querySelector('textarea').getBoundingClientRect();
          resolve({mode:main.dataset.calendarLayout,height:main.clientHeight,scrollHeight:main.scrollHeight,footerBottom:footer.bottom,mainBottom:rect.bottom,memoHeight:field.height,cells:section.querySelectorAll(state.tab==='calendar'?'#calendarGrid > button':'[data-haha-day]').length});
        })));
        console.log(width,height,tab,year,month,JSON.stringify(result));
        assert.equal(result.mode,tab==='calendar'?'oga':'haha');
        assert.ok(result.cells>=35&&result.cells<=42);
        assert.ok(result.scrollHeight<=result.height+2,'Calendar scrolls: '+JSON.stringify(result));
        assert.ok(result.footerBottom<=result.mainBottom+2,'Footer clipped: '+JSON.stringify(result));
        assert.ok(result.memoHeight>=32);
      }
      await page.evaluate(()=>{state.hahaView='list';renderHahajima();});
      assert.equal(await page.locator('#mainScroll').getAttribute('data-calendar-layout'),null);
      await page.close();
    }
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});
