/* Browser counts only. Never read app state, memos, URLs, or referrers. */
(() => {
  'use strict';
  const COOKIE = 'ogacale_browser_v1';
  const OFF = 'ogacale_analytics_off_v1';
  const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
  const cookiePath = new URL('.', document.baseURI).pathname;
  const button = document.getElementById('analyticsToggle');
  const status = document.getElementById('analyticsStatus');
  let forcedOff = false, busy = false, lastAttempt = 0, generation = 0;
  let endpoint = '';
  try {
    const url = new URL(window.OGACALE_ANALYTICS?.endpoint);
    if (url.protocol === 'https:' && !url.username && !url.password &&
        url.pathname === '/' && !url.search && !url.hash) endpoint = url.origin;
  } catch (_) {}
  function privacySignal() {
    return navigator.globalPrivacyControl === true || navigator.doNotTrack === '1' || window.doNotTrack === '1';
  }
  function disabled() {
    try { return forcedOff || privacySignal() || localStorage.getItem(OFF) === '1'; }
    catch (_) { return true; }
  }
  function clearId() {
    try { document.cookie = `${COOKIE}=; Max-Age=0; Path=${cookiePath}; SameSite=Lax; Secure`; } catch (_) {}
  }
  function render() {
    if (!button || !status) return;
    const off = disabled();
    button.textContent = off ? '利用状況の計測を有効にする' : '利用状況の計測を停止する';
    button.disabled = privacySignal();
    status.textContent = privacySignal() ? 'ブラウザの追跡拒否設定により停止しています。' :
      off ? 'このブラウザでの計測は停止しています。' :
      endpoint ? '日本からのアクセスを対象に計測します。いつでも停止できます。' : '利用状況の計測はまだ開始していません。';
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
      if (!config.ok || config.data?.enabled !== true) { clearId(); return; }
      if (currentGeneration !== generation || disabled() || document.visibilityState !== 'visible') return;
      const id = browserId();
      if (!id) return;
      await timedFetch('/collect', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ browser_id: id, event_id: crypto.randomUUID() }) });
    } catch (_) {
      // Analytics must never block calendars, memos, startup, or offline use.
      // Do not queue offline history or retry potentially accepted events.
    } finally { busy = false; }
  }
  button?.addEventListener('click', () => {
    const turnOff = !disabled();
    generation++;
    forcedOff = turnOff;
    try {
      if (turnOff) localStorage.setItem(OFF, '1'); else localStorage.removeItem(OFF);
    } catch (_) { forcedOff = true; }
    if (disabled()) clearId(); else { lastAttempt = 0; void record(); }
    render();
  });
  window.addEventListener('storage', e => {
    if (e.key === OFF || e.key === null) {
      generation++; forcedOff = false;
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
