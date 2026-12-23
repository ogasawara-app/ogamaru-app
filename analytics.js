/* Use only a fixed tab name. Never read memo contents, dates, URLs or referrers. */
(() => {
  'use strict';
  const COOKIE = 'ogacale_browser_v1';
  const OFF = 'ogacale_analytics_off_v1';
  const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
  const cookiePath = new URL('.', document.baseURI).pathname;
  const status = document.getElementById('analyticsStatus');
  let busy = false, lastAttempt = 0, generation = 0;
  let endpoint = '';
  try {
    const url = new URL(window.OGACALE_ANALYTICS?.endpoint);
    if (url.protocol === 'https:' && !url.username && !url.password &&
        url.pathname === '/' && !url.search && !url.hash) endpoint = url.origin;
  } catch (_) {}
  let screenId=null, tracking=false;
  const names=['home','calendar','hahajima'];
  const paths=[['home','calendar','hahajima'],['home','hahajima'],['calendar','hahajima'],['hahajima','calendar']];
  // A session is one open document, split at 30 minutes of inactivity or JST midnight.
  // Observe only fixed screen names. No URLs, form values, dates or event histories.
  function startScreenCounts(names, paths, current, allowed, send) {
    let key, day, lastActive=Date.now(), previous=lastActive, lastSent=0, pendingView=false, dirty=false;
    let views, millis, visible, progress, sequence=0;
    const reset=stamp=>{
      key=crypto.randomUUID(); day=stamp; sequence=0; lastSent=0; pendingView=false; dirty=false;
      views=names.map(()=>0); millis=names.map(()=>0); visible=names.map(()=>null);
      progress=paths.map(()=>0);
    };
    function flush(now) {
      if(!dirty || !allowed() || navigator.onLine===false)return;
      const packet={session:key,seq:++sequence,views:[...views],
        seconds:millis.map(n=>Math.floor(n/1000)),steps:[...progress]};
      lastSent=now; pendingView=false; dirty=false;
      // Each later snapshot includes all prior counts, so retries cannot add views.
      Promise.resolve(send(packet)).catch(()=>{});
    }
    function sample(force=false) {
      try {
        const now=Date.now(), dt=Math.max(0,Math.min(1500,now-previous));
        previous=now;
        if(!allowed() || navigator.onLine===false){key=null;dirty=false;return;}
        const stamp=Math.floor((now+32400000)/86400000);
        if(!key || stamp!==day)reset(stamp);
        const active=document.visibilityState==='visible' && now-lastActive<60000;
        if(!active && document.visibilityState==='visible'){flush(now);return;}
        const screens=active?current():[];
        const entered=[];
        for(let i=0;i<names.length;i++){
          if(!screens.includes(names[i])) {visible[i]=null;continue;}
          if(visible[i]===null)visible[i]=now;
          if(visible[i]!==-1 && now-visible[i]>=1000) {
            visible[i]=-1; views[i]++; millis[i]+=1000; entered.push(names[i]);pendingView=true;dirty=true;
          }else if(visible[i]===-1 && dt>0){millis[i]+=dt;dirty=true;}
        }
        paths.forEach((path,i)=>{if(entered.includes(path[progress[i]]))progress[i]++;});
        if(force || (pendingView && now-lastSent>=2500) || now-lastSent>=15000)flush(now);
      }catch{ /* Analytics must not affect navigation. */ }
    }
    const resume=()=>{
      const now=Date.now();
      if(now-lastActive>=1800000)key=null;
      lastActive=now;
    };
    for(const type of ['pointerdown','keydown','scroll','touchstart'])window.addEventListener(type,resume,{passive:true,capture:true});
    document.addEventListener('visibilitychange',()=>{
      if(document.visibilityState==='visible')resume();
      sample(true);
    });
    window.addEventListener('pagehide',()=>sample(true));
    window.addEventListener('pageshow',resume);
    sample();
    setInterval(()=>{if(document.visibilityState==='visible')sample()},500);
  }
  function screens(id){
    screenId=id;
    if(tracking)return;
    tracking=true;
    startScreenCounts(names,paths,()=>{
      const tab=document.querySelector('#screenNav [data-tab].tab-active')?.dataset.tab;
      return tab?[tab]:[];
    },()=>!!screenId&&!disabled()&&window.top===window.self&&
      document.cookie.split(';').some(v=>v.trim()===COOKIE+'='+screenId),
    packet=>timedFetch('/screens',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},
      body:JSON.stringify({browser_id:screenId,...packet})}));
  }
  function privacySignal() {
    return navigator.globalPrivacyControl === true || navigator.doNotTrack === '1' || window.doNotTrack === '1';
  }
  function disabled() {
    // Preserve opt-outs chosen in earlier releases, even without an in-app toggle.
    try { return privacySignal() || localStorage.getItem(OFF) === '1'; }
    catch (_) { return true; }
  }
  function clearId() {
    try { document.cookie = `${COOKIE}=; Max-Age=0; Path=${cookiePath}; SameSite=Lax; Secure`; } catch (_) {}
  }
  function render() {
    if (!status) return;
    const off = disabled();
    status.hidden = !off;
    status.textContent = privacySignal() ? 'ブラウザの追跡拒否設定により停止しています。' :
      off ? 'このブラウザでの計測は停止しています。' :
      '';
  }
  function browserId() {
    const entry = document.cookie.split(';').map(x => x.trim()).find(x => x.startsWith(COOKIE + '='));
    const existing = entry?.slice(COOKIE.length + 1);
    if (existing && UUID.test(existing)) return existing;
    const id = crypto.randomUUID();
    document.cookie = `${COOKIE}=${id}; Max-Age=15552000; Path=${cookiePath}; SameSite=Lax; Secure`;
    // If cookies are blocked, do not generate a stream of fictitious new browsers.
    return document.cookie.split(';').some(x => x.trim() === `${COOKIE}=${id}`) ? id : null;
  }
  async function timedFetch(path, options = {}) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 4000);
    try {
      const response = await fetch(endpoint + path, { ...options, signal: controller.signal,
        credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer' });
      // Keep the timeout active while reading the configuration body, too.
      const data = path === '/config' && response.ok ? await response.json() : null;
      return { ok: response.ok, data };
    } finally { clearTimeout(timeout); }
  }
  async function record() {
    if (disabled()) { clearId(); render(); return; }
    if (!endpoint || busy || document.visibilityState !== 'visible' || navigator.onLine === false) return;
    // Background/foreground changes inside 30 minutes are not additional opens.
    if (lastAttempt && Date.now() - lastAttempt < 30 * 60 * 1000) return;
    busy = true;
    lastAttempt = Date.now();
    const currentGeneration = generation;
    try {
      // No identifying cookie is created/read until the collector allows this region.
      const config = await timedFetch('/config');
      if (!config.ok || config.data?.enabled !== true) { screenId=null; clearId(); return; }
      if (currentGeneration !== generation || disabled() || document.visibilityState !== 'visible') return;
      const id = browserId();
      if (!id) return;
      if(config.data.screens===true)screens(id);
      await timedFetch('/collect', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ browser_id: id, event_id: crypto.randomUUID() }) });
    } catch (_) {
      // Analytics must never block calendars, memos, startup, or offline use.
      // Do not queue offline history or retry potentially accepted events.
    } finally { busy = false; }
  }
  window.addEventListener('storage', e => {
    if (e.key === OFF || e.key === null) {
      generation++;screenId=null;
      if (disabled()) clearId();
      render();
    }
  });
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') void record(); });
  window.addEventListener('pageshow', e => { if (e.persisted) void record(); });
  window.addEventListener('online', () => { void record(); });
  render();
  void record();
})();
