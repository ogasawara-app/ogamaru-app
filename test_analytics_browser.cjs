const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { chromium } = require('playwright');

(async () => {
  const { default: worker, report } = await import('./analytics/worker.mjs');
  const { testDatabase } = await import('./analytics/test-support.mjs');
  const requests = [], errors = [];
  const server = http.createServer((req, res) => {
    const file = new URL(req.url, 'http://localhost').pathname.replace(/^\/ogamaru-app\//, '') || 'index.html';
    if (file.includes('..')) return res.writeHead(403).end();
    try {
      const content = fs.readFileSync(path.join(__dirname, file));
      const type = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.woff2': 'font/woff2' }[path.extname(file)];
      res.writeHead(200, { 'Content-Type': type || 'application/octet-stream' }).end(content);
    } catch (_) { res.writeHead(404).end(); }
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = `http://127.0.0.1:${server.address().port}`;
  const env = { DB: testDatabase(), HASH_SECRET: 'a'.repeat(64), REPORT_TOKEN: 'b'.repeat(64),
    COLLECTION_ENABLED: 'true', MEASUREMENT_STARTED_AT: '2026-12-01T00:00:00Z',
    PWA_MEASUREMENT_STARTED_AT: '2026-12-15T15:00:00Z', ALLOWED_ORIGIN: origin,
    RATE_LIMITER: { async limit() { return { success: true }; } } };
  const channel = process.env.OGACALE_BROWSER_CHANNEL ?? 'chrome';
  const browser = await chromium.launch({ ...(process.env.OGACALE_BROWSER_EXECUTABLE ? { executablePath: process.env.OGACALE_BROWSER_EXECUTABLE } : channel ? { channel } : {}), headless: true, args: ['--no-sandbox'] });
  const url = origin + '/ogamaru-app/index.html';
  const count = () => env.DB.sqlite.prepare('SELECT COUNT(*) AS n FROM events').get().n;
  async function until(check) {
    const end = Date.now() + 8000;
    while (!check()) {
      if (Date.now() > end) throw Error('condition timed out');
      await new Promise(resolve => setTimeout(resolve, 25));
    }
  }
  async function context({ enabled = true, country = 'JP', fail = false, signal = false, dnt = false, blockedCookies = false, configGate = null, display = 'browser', legacyWorker = false } = {}) {
    const c = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, serviceWorkers: 'block' });
    if (signal) await c.addInitScript(() => Object.defineProperty(navigator, 'globalPrivacyControl', { get: () => true }));
    if (dnt) await c.addInitScript(() => Object.defineProperty(navigator, 'doNotTrack', { get: () => '1' }));
    if (blockedCookies) await c.addInitScript(() => Object.defineProperty(document, 'cookie', { get: () => '', set: () => {} }));
    if (display === 'ios') await c.addInitScript(() => Object.defineProperty(navigator, 'standalone', { get: () => true }));
    if (['standalone', 'switchable'].includes(display)) await c.addInitScript(initial => {
      let installed = initial;
      const original = window.matchMedia.bind(window), mode = new EventTarget();
      Object.defineProperty(mode, 'matches', { get: () => installed });
      window.matchMedia = query => query === '(display-mode: standalone)' ? mode : original(query);
      window.setTestStandalone = value => { installed = value; mode.dispatchEvent(new Event('change')); };
    }, display === 'standalone');
    await c.route('**/analytics-config.js', r => r.fulfill({ contentType: 'text/javascript', body: `window.OGACALE_ANALYTICS={endpoint:${JSON.stringify(enabled ? 'https://analytics.test' : '')}};` }));
    await c.route('https://**/*', async r => {
      if (!r.request().url().startsWith('https://analytics.test/')) return r.abort();
      requests.push({ url: r.request().url(), body: r.request().postData(), headers: r.request().headers() });
      if (fail) return r.abort();
      if (configGate && r.request().url().endsWith('/config')) await configGate;
      const request = new Request(r.request().url(), { method: r.request().method(), headers: r.request().headers(),
        ...(r.request().postData() ? { body: r.request().postData() } : {}) });
      Object.defineProperty(request, 'cf', { value: { country } });
      const response = await worker.fetch(request, env);
      if (legacyWorker && r.request().url().endsWith('/config')) {
        const config = await response.json();
        return r.fulfill({ status: 200, headers: Object.fromEntries(response.headers), body: JSON.stringify({ enabled: config.enabled }) });
      }
      return r.fulfill({ status: response.status, headers: Object.fromEntries(response.headers), body: await response.text() });
    });
    c.on('page', p => p.on('pageerror', e => errors.push(e.message)));
    return c;
  }
  try {
    const c = await context();
    const page = await c.newPage();
    await page.goto(url, { waitUntil: 'networkidle' });
    await until(() => count() === 1);
    assert.equal(await page.locator('dialog[open]').count(), 0, 'no startup consent dialog');
    assert.equal(await page.locator('#infoModal').isVisible(), false);
    const first = (await c.cookies()).find(x => x.name === 'ogacale_browser_v1');
    assert.ok(first && first.secure && first.sameSite === 'Lax');
    assert.equal(first.path, '/ogamaru-app/');
    assert.ok(first.expires * 1000 - Date.now() <= 181 * 86400000);
    await page.evaluate(() => localStorage.setItem('ogamaru_day_memos_v1', JSON.stringify({ '2026-12-13': 'DO-NOT-SEND-MEMO' })));
    await page.reload({ waitUntil: 'networkidle' });
    await until(() => count() === 2);
    assert.equal((await c.cookies()).find(x => x.name === 'ogacale_browser_v1').value, first.value);
    const snapshot = await report(env.DB, env.MEASUREMENT_STARTED_AT);
    assert.equal(snapshot.rolling[0].browsers, 1);
    assert.equal(snapshot.rolling[0].opens, 2);
    assert.ok(!JSON.stringify(requests).includes('DO-NOT-SEND-MEMO'));
    for (const r of requests.filter(x => x.body)) {
      assert.deepEqual(Object.keys(JSON.parse(r.body)).sort(), ['browser_id', 'event_id']);
      assert.ok(!r.headers.referer);
      assert.ok(!r.headers.cookie);
    }
    await page.locator('#openInfoModalBtn').click();
    assert.equal(await page.locator('#analyticsToggle').count(), 0);
    assert.ok(!(await page.locator('#analyticsStatus').innerText()).includes('いつでも停止'));
    assert.equal(await page.locator('#analyticsSettings details, #analyticsSettings summary').count(), 0);
    assert.equal(await page.locator('#analyticsDescription').isVisible(), true, 'disclosure is visible without expanding');
    const detailUrl = await page.getByRole('link', { name: '利用状況の計測の詳細' }).evaluate(a => a.href);
    const detailPage = await c.newPage();
    const beforeDetails = requests.length;
    assert.equal((await detailPage.goto(detailUrl)).status(), 200);
    assert.equal(await detailPage.getByRole('heading', { name: '送信情報', exact: true }).isVisible(), true);
    assert.ok((await detailPage.locator('main').innerText()).includes('Cloudflare, Inc.'));
    assert.equal(await detailPage.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    assert.equal(requests.length, beforeDetails, 'the disclosure page does not collect analytics');
    assert.equal(await detailPage.getByRole('link', { name: 'おがカレに戻る' }).first().evaluate(a => a.href), url.replace('index.html', ''));
    await detailPage.close();
    // Simulate a stop choice saved by v76/v77 before upgrading to this release.
    await page.evaluate(() => localStorage.setItem('ogacale_analytics_off_v1', '1'));
    const stopped = requests.length;
    await page.reload({ waitUntil: 'networkidle' });
    assert.equal((await c.cookies()).some(x => x.name === 'ogacale_browser_v1'), false);
    assert.equal(requests.length, stopped, 'legacy opt-out suppresses config and collection requests');
    assert.equal(await page.locator('#analyticsStatus').textContent(), 'このブラウザでの計測は停止しています。');
    assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem('ogamaru_day_memos_v1'))['2026-12-13']), 'DO-NOT-SEND-MEMO');
    await c.close();
    const second = await context();
    await (await second.newPage()).goto(url, { waitUntil: 'networkidle' });
    await until(() => count() === 3);
    assert.equal((await report(env.DB, env.MEASUREMENT_STARTED_AT)).rolling[0].browsers, 2);
    await second.close();
    for (const options of [{ enabled: false }, { signal: true }, { dnt: true }, { blockedCookies: true }, { country: 'DE' }, { country: '' }, { fail: true }]) {
      const before = count(), ctx = await context(options), p = await ctx.newPage();
      await p.goto(url, { waitUntil: 'networkidle' });
      assert.equal(count(), before, JSON.stringify(options));
      assert.equal((await ctx.cookies()).some(x => x.name === 'ogacale_browser_v1'), false);
      await p.locator('[data-tab="hahajima"]').click();
      assert.equal(await p.evaluate(() => state.tab), 'hahajima');
      await ctx.close();
    }
    let releaseConfig;
    const gate = new Promise(resolve => { releaseConfig = resolve; });
    const delayed = await context({ configGate: gate });
    const dp = await delayed.newPage(), beforeDelayed = count();
    await dp.goto(url, { waitUntil: 'domcontentloaded' });
    assert.equal((await delayed.cookies()).some(x => x.name === 'ogacale_browser_v1'), false);
    // An older tab can still save a stop choice while the new tab awaits /config.
    const legacy = await delayed.newPage();
    await legacy.route(origin + '/legacy-settings-test.html', r => r.fulfill({ contentType: 'text/html', body: '<!doctype html><title>Legacy setting test</title>' }));
    await legacy.goto(origin + '/legacy-settings-test.html');
    await legacy.evaluate(() => localStorage.setItem('ogacale_analytics_off_v1', '1'));
    await dp.waitForFunction(() => document.getElementById('analyticsStatus').textContent === 'このブラウザでの計測は停止しています。');
    releaseConfig();
    await dp.waitForLoadState('networkidle');
    assert.equal(count(), beforeDelayed, 'stop while config is in flight prevents late identification');
    assert.equal((await delayed.cookies()).some(x => x.name === 'ogacale_browser_v1'), false);
    await delayed.close();

    const pwaSnapshot = () => report(env.DB, env.MEASUREMENT_STARTED_AT, new Date(), env.PWA_MEASUREMENT_STARTED_AT);
    const baseline = (await pwaSnapshot()).rolling[0];
    // Viewing an install prompt or accepting its UI is not an installation event.
    const installContext = await context({ display: 'switchable' }), installPage = await installContext.newPage();
    await installPage.goto(url, { waitUntil: 'networkidle' });
    assert.equal((await pwaSnapshot()).rolling[0].installs, baseline.installs);
    await installPage.evaluate(() => { window.dispatchEvent(new Event('appinstalled')); window.dispatchEvent(new Event('appinstalled')); });
    await until(() => env.DB.sqlite.prepare("SELECT SUM(opens) AS n FROM period_totals WHERE period LIKE 'pwa_install:day:%'").get().n === 1);
    await installPage.waitForLoadState('networkidle');
    let current = (await pwaSnapshot()).rolling[0];
    assert.equal(current.opens, baseline.opens + 1, 'install notifications do not inflate page opens');
    assert.equal(current.installs, 1, 'duplicate notifications in one document count once');
    assert.equal(current.standalone_browsers, 0, 'installation alone is not standalone use');
    await installPage.evaluate(() => window.setTestStandalone(true));
    await until(() => env.DB.sqlite.prepare("SELECT SUM(browsers) AS n FROM period_totals WHERE period LIKE 'pwa_standalone:day:%'").get().n === 1);
    current = (await pwaSnapshot()).rolling[0];
    assert.equal(current.standalone_browsers, 1, 'display-mode transition is detected inside the open cooldown');
    assert.equal(current.opens, baseline.opens + 1);
    await installContext.close();

    for (const display of ['standalone', 'ios']) {
      const ctx = await context({ display }), p = await ctx.newPage();
      const before = (await pwaSnapshot()).rolling[0];
      await p.goto(url, { waitUntil: 'networkidle' });
      await p.reload({ waitUntil: 'networkidle' });
      const after = (await pwaSnapshot()).rolling[0];
      assert.equal(after.opens, before.opens + 2);
      assert.equal(after.standalone_browsers, before.standalone_browsers + 1, display + ': repeat launches deduplicate');
      assert.equal(after.installs, before.installs, 'existing installs are not new installations');
      await ctx.close();
    }
    for (const options of [{ signal: true }, { dnt: true }, { blockedCookies: true }, { country: 'DE' }, { fail: true }]) {
      const before = count(), ctx = await context({ ...options, display: 'ios' }), p = await ctx.newPage();
      await p.goto(url, { waitUntil: 'networkidle' });
      await p.evaluate(() => window.dispatchEvent(new Event('appinstalled')));
      await p.waitForLoadState('networkidle');
      assert.equal(count(), before, 'PWA collection respects ' + JSON.stringify(options));
      await ctx.close();
    }
    const oldServer = await context({ display: 'ios', legacyWorker: true }), oldPage = await oldServer.newPage();
    const beforeOld = (await pwaSnapshot()).rolling[0];
    await oldPage.goto(url, { waitUntil: 'networkidle' });
    await oldPage.evaluate(() => window.dispatchEvent(new Event('appinstalled')));
    await oldPage.waitForLoadState('networkidle');
    const afterOld = (await pwaSnapshot()).rolling[0];
    assert.equal(afterOld.opens, beforeOld.opens + 1);
    assert.equal(afterOld.installs, beforeOld.installs);
    assert.equal(afterOld.standalone_browsers, beforeOld.standalone_browsers);
    await oldServer.close();
    for (const r of requests.filter(x => x.body)) {
      const payload = JSON.parse(r.body);
      assert.deepEqual(Object.keys(payload).sort(), payload.event_type ? ['browser_id', 'event_id', 'event_type'] : ['browser_id', 'event_id']);
      assert.ok(!r.headers.referer && !r.headers.cookie);
    }
    assert.deepEqual(errors, []);
    console.log('Analytics browser integration passed: existing views/privacy; install notification; Android/iOS standalone launches; repeat deduplication; display-mode transition; legacy server; payload isolation.');
  } finally {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
