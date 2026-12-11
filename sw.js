// Network first; cached data is explicitly identified as unverified.
const CACHE_NAME = 'ogamaru-app-v73';
const DATA_CACHE = 'ogacale-data-v1';
const SHELL = ['./', './index.html', './manifest.json', './manifest.json?v=13', './manifest.json?v=12', './share-qr.svg', './icon.jpg', './icon-192.png', './icon-512.png', './icon-192.png?v=12', './icon-512.png?v=12'];
const EXTERNAL = ['https://cdn.tailwindcss.com/3.4.17', 'https://unpkg.com/lucide@0.460.0/dist/umd/lucide.min.js'];
self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    await Promise.allSettled(SHELL.map(url => cache.add(new Request(url,{cache:'reload'}))));
    await self.skipWaiting();
  })());
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const dataCache = await caches.open(DATA_CACHE);
    for (const request of await dataCache.keys()) {
      if (new URL(request.url).pathname.endsWith('/schedule_history.csv')) await dataCache.delete(request);
    }
    const shellCache = await caches.open(CACHE_NAME);
    const keys = (await caches.keys()).filter(key => key.startsWith('ogamaru-app-')).sort((a,b)=>Number(b.match(/v(\d+)$/)?.[1]||0)-Number(a.match(/v(\d+)$/)?.[1]||0));
    for (const key of keys) {
      const old = await caches.open(key);
      let migrated = true;
      try {
        for (const request of await old.keys()) {
          const url = new URL(request.url);
          const isData = /\/(schedule_data\.json)$/.test(url.pathname);
          if (!isData && !EXTERNAL.includes(url.href)) continue;
          const target = isData ? dataCache : shellCache;
          const cacheKey = isData ? new URL(url.pathname,url.origin).href : request;
          const saved = await old.match(request);
          if (!saved) continue;
          const existing = await target.match(cacheKey);
          if (existing) {
            if (!url.pathname.endsWith('/schedule_data.json')) continue;
            const prior = await existing.clone().json();
            const candidate = await saved.clone().json();
            if (!(Date.parse(candidate.updated_iso) > Date.parse(prior.updated_iso))) continue;
          }
          await target.put(cacheKey,saved);
        }
      } catch (_) { migrated = false; }
      // Keep the source cache if copying failed (for example storage is full).
      if (migrated && key !== CACHE_NAME) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin && !EXTERNAL.includes(url.href)) return;
  if (url.origin === self.location.origin && url.pathname.endsWith('/schedule_history.csv')) {
    event.respondWith(Promise.resolve(new Response('Gone', {status:410})));
    return;
  }
  // Never answer release verification with a cached HTML response.
  if (url.origin === self.location.origin && /\/index\.html$/.test(url.pathname) && url.searchParams.get('app-update-check') === '1') return;
  const isData = /\/(schedule_data\.json)$/.test(url.pathname);
  const key = isData ? new URL(url.pathname, url.origin).href : req;
  event.respondWith((async () => {
    const cache = await caches.open(isData ? DATA_CACHE : CACHE_NAME);
    const controller = new AbortController();
    let timer;
    try {
      const freshShell = req.mode === 'navigate' || (url.origin === self.location.origin && /\/(?:index\.html|manifest\.json)$/.test(url.pathname));
      const response = await Promise.race([
        (async()=>{
          const response = await fetch(req, {...(freshShell ? {cache:'no-store'} : {}), signal:controller.signal});
          if (response.ok || response.type === 'opaque') {
            try { await cache.put(key, response.clone()); } catch (_) {
              if (controller.signal.aborted) throw new Error('timeout');
            }
          }
          return response;
        })(),
        new Promise((_,reject)=>{timer=setTimeout(()=>{controller.abort();reject(new Error('timeout'));},10000);})
      ]);
      if (response.ok || response.type === 'opaque') return response;
      if (!isData && !(freshShell && response.status >= 500)) return response;
    } catch (_) {}
    finally { clearTimeout(timer); }
    const cached = await cache.match(key) || (req.mode === 'navigate' ? await cache.match('./index.html') : null);
    if (!cached) return new Response('Offline', {status: 503});
    if (!isData) return cached;
    const headers = new Headers(cached.headers);
    headers.set('X-Ogamaru-Offline', '1');
    return new Response(cached.body, {status: 200, headers});
  })());
});
