// Network first; cached data is explicitly identified as unverified.
const CACHE_NAME = 'ogamaru-app-v109';
const DATA_CACHE = 'ogacale-data-v1';
const SHELL = ['./analytics-config.js', './analytics.js', './analytics-details.html', './', './index.html', './manifest.json', './manifest.json?v=13', './manifest.json?v=12', './share-qr.svg', './icon.jpg', './icon-192.png', './icon-512.png', './icon-192.png?v=12', './icon-512.png?v=12'];
// BEGIN LOCAL ASSETS (scripts/list_offline_assets.py)
const LOCAL_ASSETS = [
  "./assets/fonts/03bf431c8dcc5a043166.woff2",
  "./assets/fonts/05eb327616e48937147a.woff2",
  "./assets/fonts/06655404559fda1bf0b9.woff2",
  "./assets/fonts/090e85801d3da6148fa1.woff2",
  "./assets/fonts/0a6dabfc0f6b4e99ae40.woff2",
  "./assets/fonts/0a97e9262a73c74d1ccc.woff2",
  "./assets/fonts/0b73a2c76f11ac2ac0a9.woff2",
  "./assets/fonts/0ea23f68111c10dfe14f.woff2",
  "./assets/fonts/0f5646c4f2bf2de36499.woff2",
  "./assets/fonts/131cb5deb5379048a292.woff2",
  "./assets/fonts/19a473d4f0504f801dd1.woff2",
  "./assets/fonts/1bb1552b93c25c28f701.woff2",
  "./assets/fonts/1eac86f14942901d579a.woff2",
  "./assets/fonts/1ec4db99d66fceb6bb0a.woff2",
  "./assets/fonts/1fab5a5d9f0de1bbb31f.woff2",
  "./assets/fonts/20351fbbe8fcc7e739c4.woff2",
  "./assets/fonts/24c222b2d60e2f62debd.woff2",
  "./assets/fonts/24ddf402156c3a8fbd0a.woff2",
  "./assets/fonts/267bedd602beebaecf5d.woff2",
  "./assets/fonts/29e6ed156850d86c0a45.woff2",
  "./assets/fonts/2c96122226f704fae0c2.woff2",
  "./assets/fonts/2d0ff572acdbd792698e.woff2",
  "./assets/fonts/2f595ba56ca48bdae2f7.woff2",
  "./assets/fonts/33073eaeb89b7ae8412f.woff2",
  "./assets/fonts/35f61456fe8cd7e45bac.woff2",
  "./assets/fonts/365a796181f81088ea02.woff2",
  "./assets/fonts/375389c31458009da30f.woff2",
  "./assets/fonts/37e0105f2fe2b27ec459.woff2",
  "./assets/fonts/380630c3cd11177bce17.woff2",
  "./assets/fonts/394d6d1d24578c9a7068.woff2",
  "./assets/fonts/3b416a05c7a5ec2e3bef.woff2",
  "./assets/fonts/3ccfc29617e515080b0d.woff2",
  "./assets/fonts/3cf72c78ccf7541b81fc.woff2",
  "./assets/fonts/3d092f87bae2a2290840.woff2",
  "./assets/fonts/4018a74149fd0d619277.woff2",
  "./assets/fonts/415cc3373aaf34cf0ba1.woff2",
  "./assets/fonts/43638a6f90cef3693489.woff2",
  "./assets/fonts/443b930d4db9f8195396.woff2",
  "./assets/fonts/46fbec3740699094a803.woff2",
  "./assets/fonts/4737d08f9ac0863564ae.woff2",
  "./assets/fonts/48e76369167d05227a73.woff2",
  "./assets/fonts/497863b400a658bdd7a8.woff2",
  "./assets/fonts/49889babb61d6002330c.woff2",
  "./assets/fonts/4b517a529f3d74d51365.woff2",
  "./assets/fonts/4f0a22629985b093a16b.woff2",
  "./assets/fonts/5631adc8c5167c582e5e.woff2",
  "./assets/fonts/57878877c510eb5e67ae.woff2",
  "./assets/fonts/58050ad2b98fc9c89fb1.woff2",
  "./assets/fonts/5aa41f6eb6b7f7df17c8.woff2",
  "./assets/fonts/5c565e991c42f2684024.woff2",
  "./assets/fonts/5cee506f9a6f1193026b.woff2",
  "./assets/fonts/61bd1e3cbcb99b082747.woff2",
  "./assets/fonts/63bc942f0cc29132e4ed.woff2",
  "./assets/fonts/679e9a18ed51e3bb3ee8.woff2",
  "./assets/fonts/68fdb73ef0fab5a8981e.woff2",
  "./assets/fonts/6990e1398f1b176370b0.woff2",
  "./assets/fonts/6b597fda95e18b4208f0.woff2",
  "./assets/fonts/6e32047cf4c747acb6a3.woff2",
  "./assets/fonts/6ee2e0f02e550e840363.woff2",
  "./assets/fonts/7017220718b4ae622e6a.woff2",
  "./assets/fonts/7117941be36a881b1c63.woff2",
  "./assets/fonts/713acf07c941f86ed866.woff2",
  "./assets/fonts/714a5a532f9dd0943d9f.woff2",
  "./assets/fonts/715ff180c2fa660e5fad.woff2",
  "./assets/fonts/7185bd48e9f999d78a9d.woff2",
  "./assets/fonts/799a4673a6dd6ff3044b.woff2",
  "./assets/fonts/7b70c656e584f40fac9d.woff2",
  "./assets/fonts/7ea142cf55cb5638580a.woff2",
  "./assets/fonts/815bbaf9c974ae58fd21.woff2",
  "./assets/fonts/8669b33bb96e998fa8b2.woff2",
  "./assets/fonts/869eb98e8da1f4a0b348.woff2",
  "./assets/fonts/88b36db1de703a066b32.woff2",
  "./assets/fonts/8aaea7d5ef196c6e292b.woff2",
  "./assets/fonts/929ea881e4ac38c5bbb8.woff2",
  "./assets/fonts/9497cb5b7968aaa55df7.woff2",
  "./assets/fonts/9648fad5d731c31e9f7b.woff2",
  "./assets/fonts/969b3475893dad42d68b.woff2",
  "./assets/fonts/97368ea66f683dc1f329.woff2",
  "./assets/fonts/98b7ce60e4ad3b206837.woff2",
  "./assets/fonts/9a7b47e2bb8dde034202.woff2",
  "./assets/fonts/9d29c1f76d49c2f057e2.woff2",
  "./assets/fonts/9e1173b12c49f8ba52cc.woff2",
  "./assets/fonts/a1def4fac7cd18c8b5bb.woff2",
  "./assets/fonts/a3b96dd5025a73fa242c.woff2",
  "./assets/fonts/a5c409e2303204870446.woff2",
  "./assets/fonts/a62a9d44832b9dc9ed15.woff2",
  "./assets/fonts/a7ce5ed63870213907d0.woff2",
  "./assets/fonts/aa4bb4255a89208fcb43.woff2",
  "./assets/fonts/acad036af4571fab43f7.woff2",
  "./assets/fonts/b1dd4234672134a91236.woff2",
  "./assets/fonts/b29ba5de0a46f0aa1d47.woff2",
  "./assets/fonts/b3dfbca305af856e1590.woff2",
  "./assets/fonts/ba08dc514bc9434244c8.woff2",
  "./assets/fonts/bbe8d0fe73344e42be25.woff2",
  "./assets/fonts/bd25931726513d368719.woff2",
  "./assets/fonts/c0c87d8ee0543e9809ca.woff2",
  "./assets/fonts/c1ab9387279da93cb1cd.woff2",
  "./assets/fonts/c25ee20cfe50138b3913.woff2",
  "./assets/fonts/c4686fdffea47967b9ff.woff2",
  "./assets/fonts/c699c8e487938d300969.woff2",
  "./assets/fonts/c87190d27684baaeca23.woff2",
  "./assets/fonts/c913b3dbb6a85929a088.woff2",
  "./assets/fonts/cb44738a4acc1abf2749.woff2",
  "./assets/fonts/cd36df33a882164a7af2.woff2",
  "./assets/fonts/cec6b1e8963fb6d2ab4a.woff2",
  "./assets/fonts/d3ee9160df5330107c81.woff2",
  "./assets/fonts/d797cd60ad425137c5b8.woff2",
  "./assets/fonts/d7c95d9600d85c59606d.woff2",
  "./assets/fonts/d911325865cc89cfa35a.woff2",
  "./assets/fonts/d9fabfc95dc2a4de3086.woff2",
  "./assets/fonts/dc3765be55dd56eb0b4f.woff2",
  "./assets/fonts/de77ac496f5017c5ca18.woff2",
  "./assets/fonts/e0b7a0438d8fae04bac3.woff2",
  "./assets/fonts/e0f8a4eaad4757e3c5db.woff2",
  "./assets/fonts/e2df1fe9081cb6f4912b.woff2",
  "./assets/fonts/e549e22fede94e3009bc.woff2",
  "./assets/fonts/e70ab80ef4f8f9a96689.woff2",
  "./assets/fonts/e761a8335b5ec6e111a7.woff2",
  "./assets/fonts/e8ae5f7fea7a7e3f78bc.woff2",
  "./assets/fonts/e9aaa6d3c4725602d68d.woff2",
  "./assets/fonts/eae49dcae81954a2294a.woff2",
  "./assets/fonts/ef37361a8e60702d25df.woff2",
  "./assets/fonts/f00b049e1118122ff505.woff2",
  "./assets/fonts/f19f4c65fc225ceb7e33.woff2",
  "./assets/fonts/f1c06efa4f277f2a2827.woff2",
  "./assets/fonts/f47a47dd2197e50ba5f0.woff2",
  "./assets/fonts/f5133bf404888e6ab2e5.woff2",
  "./assets/fonts/f612ea4b8a7b99688418.woff2",
  "./assets/fonts/fb7d1cc1498861e9e9a6.woff2",
  "./assets/fonts/fbe0d729f3b5ffb46fba.woff2",
  "./assets/fonts/fdde230514f052b0fa3e.woff2",
  "./assets/fonts/fonts-v1.css",
  "./assets/vendor/lucide-0.460.0.min.js",
  "./assets/vendor/tailwind-3.4.17.js"
];
// END LOCAL ASSETS
// Only immutable, individually named fonts survive a shell version change.
const FONT_CACHE = 'ogacale-fonts-v1';
const ASSET_URLS = new Set(LOCAL_ASSETS.map(path=>new URL(path,self.location.href).href));
const FONT_URLS = new Set([...ASSET_URLS].filter(url=>url.endsWith('.woff2')));
async function prepareFonts(signal) {
  const fonts = await caches.open(FONT_CACHE);
  const stored = new Set((await fonts.keys()).map(req=>req.url));
  const missing = [...FONT_URLS].filter(url=>!stored.has(url));
  if (!missing.length) return;
  // Older releases kept fonts in their shell. Copy before activation removes it.
  if ((await caches.keys()).some(key=>key.startsWith('ogamaru-app-') && key!==CACHE_NAME)) {
    await Promise.all(missing.map(async url=>{
      const prior = await caches.match(url);
      if (!prior?.ok) return;
      await fonts.put(url, prior);
      stored.add(url);
    }));
  }
  const downloads = missing.filter(url=>!stored.has(url));
  if (downloads.length) await fonts.addAll(downloads.map(url=>new Request(url,{cache:'reload',signal})));
}
const EXTERNAL = ['https://cdn.tailwindcss.com/3.4.17', 'https://unpkg.com/lucide@0.460.0/dist/umd/lucide.min.js'];
self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    // Installation is atomic: a missing asset must not replace a working worker.
    // Bound a stalled download so the old worker can remain usable and retry later.
    const controller = new AbortController();
    const timer = setTimeout(()=>controller.abort(), 120000);
    try {
      const shell = [...SHELL, ...LOCAL_ASSETS.filter(path=>!path.endsWith('.woff2'))];
      await Promise.all([
        prepareFonts(controller.signal),
        cache.addAll(shell.map(url=>new Request(url,{cache:'reload',signal:controller.signal})))
      ]);
    } catch (err) {
      controller.abort();
      throw err;
    } finally { clearTimeout(timer); }
    await self.skipWaiting();
  })());
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const fonts = await caches.open(FONT_CACHE);
    for (const req of await fonts.keys()) {
      if (!FONT_URLS.has(req.url)) await fonts.delete(req);
    }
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
    const cache = await caches.open(isData ? DATA_CACHE : FONT_URLS.has(url.href) ? FONT_CACHE : CACHE_NAME);
    // Vendored files have versioned/content-derived names and never change in place.
    // Serve them immediately even when the connection hangs.
    if (ASSET_URLS.has(url.href)) {
      const saved = await cache.match(key);
      if (saved) return saved;
    }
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
