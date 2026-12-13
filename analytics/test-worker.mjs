import test from 'node:test';
import assert from 'node:assert/strict';
import worker, { collect, periods, prune, report } from './worker.mjs';
import { testDatabase } from './test-support.mjs';

const secret = 'a'.repeat(64), token = 'b'.repeat(64);
const a = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const b = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const event = () => crypto.randomUUID();
const env = () => ({ DB: testDatabase(), HASH_SECRET: secret, REPORT_TOKEN: token,
  COLLECTION_ENABLED: 'true', MEASUREMENT_STARTED_AT: '2026-12-01T00:00:00Z',
  ALLOWED_ORIGIN: 'https://ogasawara-app.github.io', RATE_LIMITER: { async limit() { return { success: true }; } } });
function req(path, body, options = {}) {
  const { country = 'JP', headers = {}, method = body === undefined ? 'GET' : 'POST' } = options;
  const request = new Request('https://analytics.test' + path, { method,
    headers: { Origin: 'https://ogasawara-app.github.io', 'Content-Type': 'application/json', ...headers },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
  Object.defineProperty(request, 'cf', { value: { country } });
  return request;
}

test('same/different browsers, replay, daily/weekly/monthly and rolling deduplication', async () => {
  const db = testDatabase(), once = event();
  await collect(db, secret, a, once, new Date('2026-12-12T14:59:00Z'));
  await collect(db, secret, a, once, new Date('2026-12-12T14:59:01Z'));
  await collect(db, secret, a, event(), new Date('2026-12-12T15:01:00Z'));
  await collect(db, secret, b, event(), new Date('2026-12-12T15:02:00Z'));
  await collect(db, secret, a, event(), new Date('2026-12-13T01:00:00Z'));
  const data = await report(db, '2026-12-01T00:00:00Z', new Date('2026-12-13T02:00:00Z'));
  const today = data.periods.find(x => x.period === 'day:2026-12-13');
  assert.deepEqual([today.opens, today.browsers, today.new_browsers, today.returning_browsers], [3, 2, 1, 1]);
  const month = data.periods.find(x => x.period === 'month:2026-12');
  assert.deepEqual([month.opens, month.browsers, month.new_browsers, month.returning_browsers], [4, 2, 2, 0]);
  assert.equal(data.rolling[0].browsers, 2);
  assert.equal(data.rolling[0].opens, 4);
  assert.ok(!JSON.stringify(data).includes(a));
  assert.ok(!JSON.stringify(data).includes('visitor_hash'));
});

test('JST midnight, year/month/week boundaries', () => {
  assert.deepEqual(periods(new Date('2026-12-31T15:00:00Z')), [
    ['day:2027-01-01', '2027-01-01', '2027-01-01'],
    ['week:2026-12-28', '2026-12-28', '2027-01-03'],
    ['month:2027-01', '2027-01-01', '2027-01-31']]);
});

test('a browser returning across month and week boundaries remains one returning browser', async () => {
  const db = testDatabase();
  await collect(db, secret, a, event(), new Date('2027-01-31T14:59:00Z'));
  await collect(db, secret, a, event(), new Date('2027-01-31T15:01:00Z'));
  await collect(db, secret, a, event(), new Date('2027-02-01T00:00:00Z'));
  const data = await report(db, '2027-01-01T00:00:00Z', new Date('2027-02-01T01:00:00Z'));
  for (const name of ['month:2027-02', 'week:2027-02-01', 'day:2027-02-01']) {
    const row = data.periods.find(x => x.period === name);
    assert.deepEqual([row.opens, row.browsers, row.new_browsers, row.returning_browsers], [2, 1, 0, 1]);
  }
  assert.equal(data.rolling[0].browsers, 1);
  assert.equal(data.rolling[0].new_browsers, 1);
});

test('cleanup deletes identifiers but preserves historical aggregate counts', async () => {
  const db = testDatabase();
  await collect(db, secret, a, event(), new Date('2026-01-01T00:00:00Z'));
  await prune(db, new Date('2026-12-01T00:00:00Z'));
  for (const table of ['visitors', 'events', 'period_members']) assert.equal(db.sqlite.prepare('SELECT COUNT(*) AS n FROM ' + table).get().n, 0);
  assert.equal(db.sqlite.prepare('SELECT SUM(opens) AS n FROM period_totals').get().n, 3);
});

test('atomic rollback when counting fails', async () => {
  const db = testDatabase();
  db.sqlite.exec("CREATE TRIGGER fail_members BEFORE INSERT ON period_members BEGIN SELECT RAISE(ABORT, 'test'); END;");
  await assert.rejects(collect(db, secret, a, event()));
  for (const table of ['events', 'visitors', 'period_totals']) assert.equal(db.sqlite.prepare('SELECT COUNT(*) AS n FROM ' + table).get().n, 0);
});

test('API authenticates reports and rejects unknown fields, origins, countries, privacy signals and invalid IDs', async () => {
  const e = env(), body = { browser_id: a, event_id: event() };
  assert.equal((await worker.fetch(req('/collect', body), e)).status, 204);
  assert.equal((await worker.fetch(req('/report'), e)).status, 401);
  assert.equal((await worker.fetch(req('/report?token=' + token), e)).status, 400);
  assert.equal((await worker.fetch(req('/report', undefined, { headers: { Authorization: 'Bearer ' + token } }), e)).status, 401);
  assert.equal((await worker.fetch(req('/collect', { ...body, memo: 'private' }), e)).status, 400);
  assert.equal((await worker.fetch(req('/collect', { ...body, browser_id: 'bad' }), e)).status, 400);
  assert.equal((await worker.fetch(req('/collect', body, { headers: { Origin: 'https://evil.test' } }), e)).status, 403);
  for (const options of [{ country: 'DE' }, { country: '' }, { headers: { DNT: '1' } }, { headers: { 'Sec-GPC': '1' } }]) {
    assert.equal((await (await worker.fetch(req('/config', undefined, options), e)).json()).enabled, false);
    await worker.fetch(req('/collect', { ...body, event_id: event() }, options), e);
  }
  assert.equal(e.DB.sqlite.prepare('SELECT COUNT(*) AS n FROM events').get().n, 1);
  e.RATE_LIMITER = { async limit() { return { success: false }; } };
  assert.equal((await worker.fetch(req('/collect', { ...body, event_id: event() }), e)).status, 429);
  e.COLLECTION_ENABLED = 'false';
  assert.equal((await (await worker.fetch(req('/config'), e)).json()).enabled, false);
  assert.equal((await worker.fetch(req('/report', undefined, { headers: { Authorization: 'Bearer ' + token } }), e)).status, 401);
});
