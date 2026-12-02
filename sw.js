// Network first; cached data is explicitly identified as unverified.
const CACHE_NAME = 'ogamaru-app-v49';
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
    for (const key of await caches.keys()) if (key.startsWith('ogamaru-app-') && key !== CACHE_NAME) await caches.delete(key);
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin && !EXTERNAL.includes(url.href)) return;
  // Never answer release verification with a cached HTML response.
  if (url.origin === self.location.origin && /\/index\.html$/.test(url.pathname) && url.searchParams.get('app-update-check') === '1') return;
  const isData = /\/(schedule_data\.json|schedule_history\.csv)$/.test(url.pathname);
  const key = isData ? new URL(url.pathname, url.origin).href : req;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE_NAME);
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
