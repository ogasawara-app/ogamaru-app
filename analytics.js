/* Browser counts only. Never read app state, memos, URLs, or referrers. */
(() => {
  'use strict';
  const COOKIE = 'ogacale_browser_v1';
  const OFF = 'ogacale_analytics_off_v1';
  const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
  const cookiePath = new URL('.', document.baseURI).pathname;
  const status = document.getElementById('analyticsStatus');
  const busy = new Set(), lastAttempt = new Map();
  let generation = 0;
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
  function standalone() {
    // iOS exposes navigator.standalone; Chromium uses the manifest display mode.
    return navigator.standalone === true || window.matchMedia('(display-mode: standalone)').matches;
  }
  async function record(kind = 'open') {
    if (disabled()) { clearId(); render(); return; }
    if (!endpoint || busy.has(kind) || navigator.onLine === false) return;
    // Installation may hide the browser before appinstalled is delivered.
    if (kind !== 'install' && document.visibilityState !== 'visible') return;
    // Background/foreground changes inside 30 minutes are not additional opens.
    if (lastAttempt.has(kind) && (kind === 'install' || Date.now() - lastAttempt.get(kind) < 30 * 60 * 1000)) return;
    busy.add(kind);
    lastAttempt.set(kind, Date.now());
    const currentGeneration = generation;
    try {
      // No identifying cookie is created/read until the collector allows this region.
      const config = await timedFetch('/config');
      if (!config.ok || config.data?.enabled !== true) { clearId(); return; }
      if (kind !== 'open' && config.data?.pwa_enabled !== true) return;
      if (currentGeneration !== generation || disabled() || navigator.onLine === false ||
          (kind !== 'install' && document.visibilityState !== 'visible')) return;
      if (kind === 'standalone' && !standalone()) return;
      const id = browserId();
      if (!id) return;
      await timedFetch('/collect', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ browser_id: id, event_id: crypto.randomUUID(),
          ...(kind === 'open' ? {} : { event_type: kind }) }) });
    } catch (_) {
      // Analytics must never block calendars, memos, startup, or offline use.
      // Do not queue offline history or retry potentially accepted events.
    } finally { busy.delete(kind); }
  }
  function recordUse() {
    void record();
    if (standalone()) void record('standalone');
  }
  window.addEventListener('storage', e => {
    if (e.key === OFF || e.key === null) {
      generation++;
      if (disabled()) clearId();
      render();
    }
  });
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') recordUse(); });
  window.addEventListener('pageshow', e => { if (e.persisted) recordUse(); });
  window.addEventListener('online', recordUse);
  window.matchMedia('(display-mode: standalone)').addEventListener('change', () => {
    if (standalone()) void record('standalone');
  });
  window.addEventListener('appinstalled', () => { void record('install'); });
  render();
  recordUse();
  if (window.ogamaruInstallObserved === true) void record('install');
})();
