import test from 'node:test';
import assert from 'node:assert/strict';
import worker, { collect, report } from './worker.mjs';
import { testDatabase } from './test-support.mjs';

const secret = 'a'.repeat(64);
const a = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const b = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const event = () => crypto.randomUUID();

test('report keeps exactly three metrics and excludes retired PWA rows without changing historical views', async () => {
  const db = testDatabase(), start = '2026-12-01T00:00:00Z', now = new Date('2026-12-17T02:00:00Z');
  await collect(db, secret, a, event(), new Date('2026-12-15T14:00:00Z'));
  await collect(db, secret, a, event(), new Date('2026-12-16T01:00:00Z'));
  await collect(db, secret, a, event(), new Date('2026-12-16T02:00:00Z'));
  await collect(db, secret, b, event(), new Date('2026-12-17T01:00:00Z'));
  const before = await report(db, start, now);
  // Seed the schema used by v86, including PWA-only dates and distinct members.
  for (const prefix of ['pwa_install:', 'pwa_standalone:']) {
    db.sqlite.prepare(`INSERT INTO period_totals
      SELECT ? || period, start_day, end_day, opens, browsers, new_browsers, returning_browsers, last_event_at
      FROM period_totals WHERE period NOT LIKE 'pwa_%'`).run(prefix);
    db.sqlite.prepare(`INSERT INTO period_members SELECT ? || period, 'retired-' || visitor_hash, is_new, expires_day
      FROM period_members WHERE period NOT LIKE 'pwa_%'`).run(prefix);
  }
  db.sqlite.exec(`INSERT INTO period_totals(period, start_day, end_day, opens, last_event_at)
    VALUES ('pwa_install:day:2026-12-12', '2026-12-12', '2026-12-12', 1, '2026-12-12T01:00:00Z')`);
  const after = await report(db, start, now);
  assert.deepEqual(after, before, 'retired counters must neither appear nor inflate normal counts');
  assert.equal(after.schema, 3);
  assert.deepEqual(Object.keys(after).sort(), ['generated_at', 'measurement_started_at', 'metric', 'periods', 'population', 'rolling', 'schema', 'timezone']);
  const day = after.periods.find(row => row.period === 'day:2026-12-16');
  assert.deepEqual([day.opens, day.browsers, day.new_browsers], [2, 1, 0]);
  for (const row of after.rolling) {
    assert.deepEqual([row.opens, row.browsers, row.new_browsers], [4, 2, 2]);
    assert.deepEqual(Object.keys(row).sort(), ['browsers', 'days', 'end_day', 'new_browsers', 'opens', 'start_day']);
  }
  for (const row of after.periods) assert.deepEqual(Object.keys(row).sort(),
    ['browsers', 'end_day', 'last_event_at', 'new_browsers', 'opens', 'period', 'start_day']);
  assert.ok(db.sqlite.prepare("SELECT COUNT(*) AS n FROM period_totals WHERE period LIKE 'pwa_%'").get().n > 0,
    'historical data is not destructively deleted');
});

test('cached clients are told PWA tracking is off; in-flight PWA events do no DB work', async () => {
  const db = testDatabase();
  let limits = 0;
  const env = { DB: db, HASH_SECRET: secret, COLLECTION_ENABLED: 'true',
    MEASUREMENT_STARTED_AT: '2026-12-01T00:00:00Z', PWA_MEASUREMENT_STARTED_AT: '2026-12-15T15:00:00Z',
    ALLOWED_ORIGIN: 'https://ogasawara-app.github.io', RATE_LIMITER: { async limit() { limits++; return { success: true }; } } };
  function req(path, body) {
    const request = new Request('https://analytics.test' + path, { method: body ? 'POST' : 'GET',
      headers: { Origin: env.ALLOWED_ORIGIN, 'Content-Type': 'application/json' },
      ...(body ? { body: JSON.stringify(body) } : {}) });
    Object.defineProperty(request, 'cf', { value: { country: 'JP' } });
    return request;
  }
  assert.deepEqual(await (await worker.fetch(req('/config'), env)).json(), { enabled: true, pwa_enabled: false });
  const oldBatch = db.batch;
  db.batch = async () => { throw Error('retired event must never access the database'); };
  for (const type of ['install', 'standalone']) {
    const body = { browser_id: a, event_id: event(), event_type: type };
    assert.equal((await worker.fetch(req('/collect', body), env)).status, 204);
    assert.equal((await worker.fetch(req('/collect', body), env)).status, 204);
  }
  assert.equal(limits, 0);
  for (const table of ['visitors', 'events', 'period_totals', 'period_members']) {
    assert.equal(db.sqlite.prepare('SELECT COUNT(*) AS n FROM ' + table).get().n, 0);
  }
  db.batch = oldBatch;
  for (const body of [{ browser_id: a, event_id: event() }, { browser_id: a, event_id: event(), event_type: 'open' }]) {
    assert.equal((await worker.fetch(req('/collect', body), env)).status, 204);
  }
  assert.equal(limits, 2);
  const current = await report(db, env.MEASUREMENT_STARTED_AT);
  assert.deepEqual([current.rolling[0].opens, current.rolling[0].browsers, current.rolling[0].new_browsers], [2, 1, 1]);
  for (const body of [
    { browser_id: a, event_id: event(), event_type: 'install', memo: 'private' },
    { browser_id: 'bad', event_id: event(), event_type: 'standalone' },
    { browser_id: a, event_id: event(), event_type: 'unknown' }
  ]) assert.equal((await worker.fetch(req('/collect', body), env)).status, 400);
});
