import test from 'node:test';
import assert from 'node:assert/strict';
import worker, { collect, prune, report } from './worker.mjs';
import { testDatabase } from './test-support.mjs';

const secret = 'a'.repeat(64);
const a = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const b = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const start = '2026-12-15T15:00:00Z'; // December 16, JST
const at = text => new Date(text);
const event = () => crypto.randomUUID();

test('PWA counters preserve existing opens, first-visit classification, and retry deduplication', async () => {
  const db = testDatabase(), install = event();
  await collect(db, secret, a, event(), at('2026-12-15T14:00:00Z'));
  await collect(db, secret, a, install, at(start), 'install');
  await collect(db, secret, a, install, at(start), 'install');
  // A standalone observation does not establish an ordinary first-visit date.
  await collect(db, secret, b, event(), at(start), 'standalone');
  for (const time of ['2026-12-16T01:00:00Z', '2026-12-16T02:00:00Z', '2026-12-17T01:00:00Z']) {
    await collect(db, secret, a, event(), at(time));
    await collect(db, secret, a, event(), at(time), 'standalone');
  }
  await collect(db, secret, b, event(), at('2026-12-17T01:00:00Z'));
  const data = await report(db, '2026-12-01T00:00:00Z', at('2026-12-17T02:00:00Z'), start);
  const day = name => data.periods.find(row => row.period === 'day:' + name);
  assert.deepEqual([day('2026-12-15').installs, day('2026-12-15').standalone_browsers], [null, null]);
  assert.deepEqual([day('2026-12-16').opens, day('2026-12-16').installs, day('2026-12-16').standalone_browsers], [2, 1, 2]);
  assert.deepEqual([day('2026-12-17').new_browsers, day('2026-12-17').returning_browsers], [1, 1]);
  for (const row of [data.periods.find(x => x.period === 'month:2026-12'), ...data.rolling]) {
    assert.equal(row.installs, 1);
    assert.equal(row.standalone_browsers, 2, 'deduplicate across days, not a daily sum');
    assert.equal(row.opens, 5);
  }
  assert.equal(data.schema, 2);
  assert.equal(data.pwa_measurement_started_at, start);
  const json = JSON.stringify(data);
  for (const forbidden of [a, b, 'visitor_hash', 'event_hash', 'pwa_install:', 'pwa_standalone:']) assert.ok(!json.includes(forbidden));
});

test('PWA-only periods do not manufacture ordinary visitors; separate install events count separately', async () => {
  const db = testDatabase();
  await collect(db, secret, a, event(), at(start), 'install');
  await collect(db, secret, a, event(), at(start), 'install');
  await collect(db, secret, a, event(), at(start), 'standalone');
  const data = await report(db, start, at('2026-12-16T01:00:00Z'), start);
  for (const row of data.periods) {
    assert.deepEqual([row.opens, row.browsers, row.installs, row.standalone_browsers], [0, 0, 2, 1]);
  }
});

test('new month/week/year, cleanup and historical PWA totals', async () => {
  const db = testDatabase();
  for (const time of ['2026-12-31T14:59:00Z', '2026-12-31T15:01:00Z', '2027-01-03T15:01:00Z']) {
    await collect(db, secret, a, event(), at(time), 'standalone');
  }
  const before = await report(db, start, at('2027-01-04T01:00:00Z'), start);
  assert.equal(before.periods.find(x => x.period === 'month:2027-01').standalone_browsers, 1);
  assert.equal(before.periods.find(x => x.period === 'week:2027-01-04').standalone_browsers, 1);
  assert.equal(before.rolling[0].standalone_browsers, 1);
  await prune(db, at('2027-08-01T00:00:00Z'));
  for (const table of ['visitors', 'events', 'period_members']) assert.equal(db.sqlite.prepare('SELECT COUNT(*) AS n FROM ' + table).get().n, 0);
  const after = await report(db, start, at('2027-08-01T00:00:00Z'), start);
  assert.deepEqual(after.periods, before.periods);
});

test('PWA counting rolls back atomically on a database failure', async () => {
  const db = testDatabase();
  db.sqlite.exec("CREATE TRIGGER fail_pwa BEFORE INSERT ON period_members BEGIN SELECT RAISE(ABORT, 'test'); END;");
  await assert.rejects(collect(db, secret, a, event(), at(start), 'install'));
  for (const table of ['events', 'visitors', 'period_totals']) assert.equal(db.sqlite.prepare('SELECT COUNT(*) AS n FROM ' + table).get().n, 0);
});

test('legacy collection stays valid; new events require capability, strict values, and existing privacy gates', async () => {
  const env = { DB: testDatabase(), HASH_SECRET: secret, COLLECTION_ENABLED: 'true',
    MEASUREMENT_STARTED_AT: '2026-12-01T00:00:00Z', PWA_MEASUREMENT_STARTED_AT: start,
    ALLOWED_ORIGIN: 'https://ogasawara-app.github.io', RATE_LIMITER: { async limit() { return { success: true }; } } };
  function req(path, body, headers = {}, country = 'JP') {
    const request = new Request('https://analytics.test' + path, { method: body ? 'POST' : 'GET',
      headers: { Origin: env.ALLOWED_ORIGIN, 'Content-Type': 'application/json', ...headers },
      ...(body ? { body: JSON.stringify(body) } : {}) });
    Object.defineProperty(request, 'cf', { value: { country } });
    return request;
  }
  const payload = type => ({ browser_id: a, event_id: event(), ...(type === undefined ? {} : { event_type: type }) });
  assert.equal((await (await worker.fetch(req('/config'), env)).json()).pwa_enabled, true);
  for (const type of [undefined, 'open', 'install', 'standalone']) assert.equal((await worker.fetch(req('/collect', payload(type)), env)).status, 204);
  for (const type of [null, '', 'accepted', 'fullscreen', {}, 1]) assert.equal((await worker.fetch(req('/collect', payload(type)), env)).status, 400);
  assert.equal((await worker.fetch(req('/collect', { ...payload('install'), memo: 'private' }), env)).status, 400);
  const count = () => env.DB.sqlite.prepare('SELECT COUNT(*) AS n FROM events').get().n;
  assert.equal(count(), 4);
  for (const type of ['install', 'standalone']) {
    await worker.fetch(req('/collect', payload(type), { DNT: '1' }), env);
    await worker.fetch(req('/collect', payload(type), { 'Sec-GPC': '1' }), env);
    await worker.fetch(req('/collect', payload(type), {}, 'DE'), env);
    assert.equal((await worker.fetch(req('/collect', payload(type), { Origin: 'https://evil.test' }), env)).status, 403);
  }
  assert.equal(count(), 4);
  delete env.PWA_MEASUREMENT_STARTED_AT;
  assert.equal((await (await worker.fetch(req('/config'), env)).json()).pwa_enabled, false);
  assert.equal((await worker.fetch(req('/collect', payload('install')), env)).status, 503);
  assert.equal((await worker.fetch(req('/collect', payload()), env)).status, 204);
});
